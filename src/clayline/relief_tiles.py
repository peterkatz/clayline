"""Relief sculpture in, wall tiles out: the engine behind Tessellations.

A relief (a mesh with one sculpted face, or a height picture) is read as
heights over a wall.  The wall is cut into a grid, and each tile is written as
a mesh for Mesh Mode: a closed shape whose every level slice is one loop, so a
tile prints as one unbroken coil.  The front of the loop carries the relief.
The back is flat, or carries the groove for a French cleat rail.

Frames.  The wall: ``u`` to the right, ``v`` up, ``d`` out of the wall toward
the viewer.  A tile's file: X is the wall's ``v``, Y is ``d`` and Z is ``u``,
so the layers stack along the wall's width and the cleat groove is the same on
every layer.  A tile prints standing on its left edge and is turned a quarter
turn to hang.

Sizes.  The potter gives fired sizes.  The files hold printed (wet) sizes:
fired / (1 - shrinkage).  Coil width and layer height belong to the printer
and are never scaled.  The wall's size is the clay's own, from the outer edge
of the first tile to the outer edge of the last: the gaps lie between tiles
and there is none around them.

The coil.  Mesh Mode runs the middle of the coil along the mesh, so the clay
stands half a coil outside it.  Every face of a tile's mesh is therefore drawn
half a coil inside the clay it stands for, and a set of files is made for one
coil width.
"""

from __future__ import annotations

import math
import struct
import zlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

FloatArray = np.ndarray

DESIGNS = ("cleat", "flat")
FILE_TYPES = ("obj", "stl")
MAX_FIELD_CELLS = 4_000_000
# A model is never read coarser than this, however large its faces are drawn.
LEAST_FIELD_CELLS = 1_000_000
# A picture has no depth of its own; this many coil widths stands in until the
# potter gives one.
PICTURE_DEPTH_COILS = 3.0
_SMALL_SPAN = 48
# The longest start of a file name, in bytes: Mesh Mode opens names of up to
# 120, and the longest ending a tile adds is the 15 of "-r001c001.gcode".
_STEM_BYTES = 105


@dataclass(frozen=True, eq=False)
class Relief:
    """Heights over the wall: 0 at the lowest point, 1 at the highest.

    ``heights[row, column]`` has row 0 at the bottom of the wall and column 0
    at its left.  Each value is the height at the middle of its cell.
    """

    heights: FloatArray
    aspect: float
    depth_per_width: float | None
    source: str
    name: str
    facts: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class TileJob:
    """What the potter chose.  Lengths are fired sizes unless they say printed."""

    wall_width_mm: float
    columns: int
    rows: int
    design: str = "cleat"
    joint_mm: float = 3.0
    shrinkage_percent: float = 0.0
    relief_depth_mm: float | None = None
    body_depth_mm: float | None = None
    coil_mm: float = 5.0  # printed
    layer_mm: float = 1.5  # printed
    lean_coils: float = 0.4
    rail_thickness_mm: float = 19.0
    rail_height_mm: float = 38.0
    rail_clearance_mm: float = 2.0
    profile: str = "potterbot-xl"
    # The most the wall's Weaves and Images move a tile's face in towards the
    # wall and out from it, printed (clayline.wall_pattern.pattern_swing).
    swing_in_mm: float = 0.0  # printed
    swing_out_mm: float = 0.0  # printed


@dataclass(frozen=True, eq=False)
class WallPlan:
    """A job worked out in printed millimetres, with what stops it, if anything."""

    job: TileJob
    relief: Relief
    grow: float
    wall_w: float
    wall_h: float
    pitch_u: float
    pitch_v: float
    joint: float
    tile_w: float
    tile_h: float
    relief_depth: float
    body: float
    floor: float
    back: FloatArray
    rail_seat: float | None
    heights: FloatArray
    problems: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.problems

    def fired(self, printed_mm: float) -> float:
        # Growing a size and shrinking it back leaves it a hair off, and a tile
        # exactly 123.5 mm wide must read the same whatever shrinkage is typed.
        return round(float(printed_mm) / self.grow, 9)

    def tile_left(self, column: int) -> float:
        return column * self.pitch_u

    def tile_bottom(self, row: int) -> float:
        return row * self.pitch_v

    def tile_name(self, row: int, column: int) -> str:
        digits = max(2, len(str(max(self.job.rows, self.job.columns))))
        return f"r{row + 1:0{digits}d}c{column + 1:0{digits}d}"


@dataclass(frozen=True, eq=False)
class TileMesh:
    """One tile as its file will hold it, standing on its left edge."""

    row: int
    column: int
    name: str
    vertices: FloatArray
    faces: np.ndarray
    facts: dict[str, Any]
    # Where the tile sits on its wall, as its file says it
    # (clayline.wall_pattern.frame_note).
    note: str = ""


# ------------------------------------------------------------ reading a relief


def relief_from_mesh(
    path: str | Path,
    *,
    flip: bool = False,
    turns: int = 0,
    max_cells: int = MAX_FIELD_CELLS,
) -> Relief:
    """Read a relief sculpture's mesh as heights over its own back.

    The thinnest way through the model is taken as its depth, and its flat
    side as its back.  ``flip`` faces it the other way; ``turns`` are quarter
    turns to the left as the viewer sees them.
    """

    source = Path(path).expanduser().resolve()
    triangles = _mesh_triangles(source)
    wall, facts = _stand_on_wall(triangles, flip=flip, turns=turns)
    width = float(wall[:, :, 0].max())
    height = float(wall[:, :, 1].max())
    if width <= 0.0 or height <= 0.0:
        raise ValueError("This model is flat on its edge: there is no face to read a relief from.")

    # As fine as the model's own triangles, and never coarse: a model drawn
    # with a few large faces still has narrow shapes on it, and a cell takes
    # its height from its middle alone.  A small wall averages it back down.
    edges = np.linalg.norm(wall[:, 1, :2] - wall[:, 0, :2], axis=1)
    detail = float(np.median(edges[edges > 0.0])) if np.any(edges > 0.0) else width
    cells = (width / (detail / 4.0)) * (height / (detail / 4.0))
    cells = min(float(max_cells), max(cells, float(LEAST_FIELD_CELLS)))
    columns = max(16, round(math.sqrt(cells * width / height)))
    rows = max(16, round(columns * height / width))

    highest = _highest(wall, columns, rows, width, height)
    covered = np.isfinite(highest)
    # A back is flat when most of the model's own outline lies on it, whatever
    # shape that outline has.
    outline = float(covered.mean()) * width * height
    facts["flat_back"] = bool(facts.pop("flat_area") > 0.5 * outline)
    # Outside the model's own outline there is only the wall.
    highest = np.where(covered, highest, 0.0)
    low = float(highest.min())
    high = float(highest.max())
    span = high - low
    if span <= 1e-9 * width:
        raise ValueError(
            "This model is flat: nothing on it stands out from the rest, "
            "so there is no relief to read."
        )
    heights = ((highest - low) / span).astype(np.float32)
    heights.setflags(write=False)
    facts.update(
        {
            "triangles": len(triangles),
            "cells": [int(columns), int(rows)],
            "covered": float(covered.mean()),
            "size_as_modelled": [width, height, high],
            "under_lowest_as_modelled": low,
        }
    )
    return Relief(
        heights=heights,
        aspect=height / width,
        depth_per_width=span / width,
        source="mesh",
        name=source.stem,
        facts=facts,
    )


def relief_from_image(data: bytes, *, name: str = "picture") -> Relief:
    """Read a picture as heights: its darkest is the lowest, its lightest the highest."""

    import base64

    from clayline.image_relief import MAX_SOURCE_BYTES, SOURCE_TOO_LARGE, _source_data

    if len(data) > MAX_SOURCE_BYTES:
        raise ValueError(SOURCE_TOO_LARGE)
    if not data:
        raise ValueError("That picture is empty.")
    # Read here and now, past the shelf Mesh Mode keeps its own Images on: a
    # relief is read once, and would push a pattern's pictures off it.
    signed, alpha = _source_data.__wrapped__(None, base64.b64encode(data).decode("ascii"))
    # ``signed`` runs -1 (black) to 1 (white) and is already faded by ``alpha``.
    level = (np.asarray(signed, dtype=np.float64) + np.asarray(alpha, dtype=np.float64)) / 2.0
    level = level[::-1]
    while level.size > MAX_FIELD_CELLS:
        if min(level.shape) < 2:
            # One pixel across cannot be halved, and is no relief.
            raise ValueError("That picture is too narrow to read as a relief.")
        level = _shrunk(level, 2)
    low = float(level.min())
    span = float(level.max()) - low
    heights = (
        ((level - low) / span).astype(np.float32)
        if span > 0.0
        else np.zeros(level.shape, dtype=np.float32)
    )
    heights.setflags(write=False)
    rows, columns = heights.shape
    return Relief(
        heights=heights,
        aspect=rows / columns,
        depth_per_width=None,
        source="image",
        name=name,
        facts={"cells": [int(columns), int(rows)]},
    )


def blank_relief(aspect: float, *, name: str = "wall") -> Relief:
    """A flat relief, ``aspect`` times as tall as it is wide: a wall with nothing on it yet.

    Its tiles are plain until the wall is given Weaves or Images.
    """

    if not (math.isfinite(aspect) and aspect > 0.0):
        raise ValueError("A wall needs a width and a height of more than zero.")
    return Relief(
        heights=np.zeros((8, 8), dtype=np.float64),
        aspect=float(aspect),
        depth_per_width=0.0,
        source="blank",
        name=name,
    )


def _mesh_triangles(source: Path) -> FloatArray:
    import trimesh

    from clayline.mesh import MAX_TRIANGLES, SUPPORTED_MESH_FORMATS

    if not source.is_file():
        raise ValueError(f"mesh file does not exist: {source}")
    kind = source.suffix.lower().removeprefix(".")
    if kind not in SUPPORTED_MESH_FORMATS:
        choices = ", ".join(sorted(SUPPORTED_MESH_FORMATS))
        raise ValueError(f"unsupported mesh format '.{kind}'; use {choices}")
    try:
        scene = trimesh.load_scene(source, process=False)
        for geometry in scene.geometry.values():
            geometry.visual = trimesh.visual.color.ColorVisuals(mesh=geometry)
        parts = [part for part in scene.dump() if isinstance(part, trimesh.Trimesh)]
        blocks = [
            np.asarray(part.vertices, dtype=np.float64)[np.asarray(part.faces, dtype=np.int64)]
            for part in parts
            if len(part.faces)
        ]
    except Exception as exc:
        raise ValueError(f"could not parse {source.name} as {kind.upper()}: {exc}") from exc
    if not blocks:
        raise ValueError(f"mesh contains no triangle faces: {source}")
    triangles = np.concatenate(blocks)
    if len(triangles) > MAX_TRIANGLES:
        raise ValueError(
            f"mesh has {len(triangles):,} triangles; Clayline accepts up to {MAX_TRIANGLES:,}."
        )
    if not np.isfinite(triangles).all():
        raise ValueError("mesh contains NaN or infinite vertex coordinates")
    return triangles


# Which model axis becomes the wall's u, v and d, and its sign, for a relief
# that is thinnest along the keyed axis and faces its + (True) or - side.
# Every row is a turn of the model, never a mirror image.
_WALL_AXES: dict[tuple[int, bool], tuple[tuple[int, float], ...]] = {
    (2, True): ((0, 1.0), (1, 1.0), (2, 1.0)),
    (2, False): ((0, -1.0), (1, 1.0), (2, -1.0)),
    (1, True): ((0, -1.0), (2, 1.0), (1, 1.0)),
    (1, False): ((0, 1.0), (2, 1.0), (1, -1.0)),
    (0, True): ((1, 1.0), (2, 1.0), (0, 1.0)),
    (0, False): ((1, -1.0), (2, 1.0), (0, -1.0)),
}


def _stand_on_wall(
    triangles: FloatArray, *, flip: bool, turns: int
) -> tuple[FloatArray, dict[str, Any]]:
    """Turn the model so its back is the wall: u right, v up, d toward the viewer."""

    points = triangles.reshape(-1, 3)
    low = points.min(axis=0)
    high = points.max(axis=0)
    extent = high - low
    if float(extent.max()) <= 0.0:
        raise ValueError("This model has no size.")
    axis = int(np.argmin(extent))
    edge_a = triangles[:, 1] - triangles[:, 0]
    edge_b = triangles[:, 2] - triangles[:, 0]
    area = 0.5 * np.linalg.norm(np.cross(edge_a, edge_b), axis=1)
    near = 1e-4 * float(extent.max())
    depth = triangles[:, :, axis]
    flat_low = float(area[np.abs(depth - low[axis]).max(axis=1) <= near].sum())
    flat_high = float(area[np.abs(depth - high[axis]).max(axis=1) <= near].sum())
    # The flatter side is the back, so the relief faces the other one.
    faces_plus = flat_low >= flat_high
    if flip:
        faces_plus = not faces_plus
    (iu, su), (iv, sv), (idp, sd) = _WALL_AXES[(axis, faces_plus)]
    wall = np.stack(
        (su * triangles[:, :, iu], sv * triangles[:, :, iv], sd * triangles[:, :, idp]), axis=2
    )
    for _ in range(int(turns) % 4):
        wall = np.stack((-wall[:, :, 1], wall[:, :, 0], wall[:, :, 2]), axis=2)
    wall -= wall.reshape(-1, 3).min(axis=0)
    facts = {
        "thin_axis": "xyz"[axis],
        "faces_plus": bool(faces_plus),
        # How much of the flatter side lies flat, for the reader to hold
        # against the model's outline once it has one.
        "flat_area": max(flat_low, flat_high),
    }
    return wall, facts


def _highest(wall: FloatArray, columns: int, rows: int, width: float, height: float) -> FloatArray:
    """The highest surface over the middle of each cell; ``-inf`` where there is none."""

    x = wall[:, :, 0] * (columns / width) - 0.5
    y = wall[:, :, 1] * (rows / height) - 0.5
    z = wall[:, :, 2]
    i0 = np.maximum(np.ceil(x.min(axis=1) - 1e-9), 0).astype(np.int64)
    i1 = np.minimum(np.floor(x.max(axis=1) + 1e-9), columns - 1).astype(np.int64)
    j0 = np.maximum(np.ceil(y.min(axis=1) - 1e-9), 0).astype(np.int64)
    j1 = np.minimum(np.floor(y.max(axis=1) + 1e-9), rows - 1).astype(np.int64)
    den = (y[:, 1] - y[:, 2]) * (x[:, 0] - x[:, 2]) + (x[:, 2] - x[:, 1]) * (y[:, 0] - y[:, 2])
    usable = (i1 >= i0) & (j1 >= j0) & (np.abs(den) > 1e-12)
    span = np.maximum(i1 - i0, j1 - j0) + 1
    out = np.full(rows * columns, -np.inf)

    def splat(pick: np.ndarray, px: np.ndarray, py: np.ndarray, *, alone: bool = False) -> None:
        def corner(values: np.ndarray, k: int) -> np.ndarray:
            return values[pick, k][:, None, None]

        x0, x1, x2 = (corner(x, k) for k in range(3))
        y0, y1, y2 = (corner(y, k) for k in range(3))
        scale = 1.0 / den[pick][:, None, None]
        a = ((y1 - y2) * (px - x2) + (x2 - x1) * (py - y2)) * scale
        b = ((y2 - y0) * (px - x2) + (x0 - x2) * (py - y2)) * scale
        c = 1.0 - a - b
        inside = (
            (a >= -1e-7)
            & (b >= -1e-7)
            & (c >= -1e-7)
            & (px <= i1[pick][:, None, None])
            & (py <= j1[pick][:, None, None])
        )
        level = a * corner(z, 0) + b * corner(z, 1) + c * corner(z, 2)
        cell = np.broadcast_to(py * columns + px, inside.shape)[inside]
        if alone:
            # One triangle names each cell once, so the plain way is the quick one.
            out[cell] = np.maximum(out[cell], level[inside])
        else:
            np.maximum.at(out, cell, level[inside])

    previous = 0
    for size in (1, 2, 4, 8, 16, _SMALL_SPAN):
        group = np.flatnonzero(usable & (span <= size) & (span > previous))
        previous = size
        step = max(1, 1_500_000 // (size * size))
        reach = np.arange(size)
        for start in range(0, len(group), step):
            pick = group[start : start + step]
            splat(
                pick,
                i0[pick][:, None, None] + reach[None, None, :],
                j0[pick][:, None, None] + reach[None, :, None],
            )
    for one in np.flatnonzero(usable & (span > _SMALL_SPAN)):
        pick = np.array([one])
        splat(
            pick,
            np.arange(i0[one], i1[one] + 1)[None, None, :],
            np.arange(j0[one], j1[one] + 1)[None, :, None],
            alone=True,
        )
    return out.reshape(rows, columns)


def _shrunk(grid: FloatArray, factor: int) -> FloatArray:
    """The grid at 1/``factor`` the detail, each new cell the mean of the old ones."""

    rows = (grid.shape[0] // factor) * factor
    columns = (grid.shape[1] // factor) * factor
    if rows < factor or columns < factor:
        return grid
    cut = grid[:rows, :columns]
    return cut.reshape(rows // factor, factor, columns // factor, factor).mean(axis=(1, 3))


def _sample(grid: FloatArray, across: FloatArray, up: FloatArray) -> FloatArray:
    """Heights at fractions ``across`` and ``up`` of the wall, blended between cells."""

    rows, columns = grid.shape
    x = np.clip(across * columns - 0.5, 0.0, columns - 1.0)
    y = np.clip(up * rows - 0.5, 0.0, rows - 1.0)
    x0 = np.floor(x).astype(np.intp)
    y0 = np.floor(y).astype(np.intp)
    x1 = np.minimum(x0 + 1, columns - 1)
    y1 = np.minimum(y0 + 1, rows - 1)
    fx = x - x0
    fy = y - y0
    lower = grid[y0, x0] * (1.0 - fx) + grid[y0, x1] * fx
    upper = grid[y1, x0] * (1.0 - fx) + grid[y1, x1] * fx
    return lower * (1.0 - fy) + upper * fy


# ------------------------------------------------------------ planning a wall


def grid_for_tile_size(
    wall_width_mm: float,
    wall_height_mm: float,
    tile_width_mm: float,
    tile_height_mm: float,
    joint_mm: float = 0.0,
) -> tuple[int, int]:
    """The whole number of tiles across and up that comes nearest a wanted tile size.

    A wall of n tiles has n - 1 gaps, so it is one gap short of n tiles each
    with a gap beside it.
    """

    if min(wall_width_mm, wall_height_mm, tile_width_mm, tile_height_mm) <= 0.0:
        raise ValueError("Sizes must be more than zero.")
    if joint_mm < 0.0:
        raise ValueError("The gap between tiles cannot be less than zero.")
    return (
        max(1, round((wall_width_mm + joint_mm) / (tile_width_mm + joint_mm))),
        max(1, round((wall_height_mm + joint_mm) / (tile_height_mm + joint_mm))),
    )


def _least(mm: float) -> str:
    """A least size as a sentence names it: rounded up to the half millimetre
    the page's boxes step by, so the number named is one that is taken."""

    return f"{math.ceil(mm * 2.0 - 1e-6) / 2.0:g}"


def _short(mm: float) -> str:
    """A size that fell short, rounded down the same way, so it never reads as enough."""

    return f"{math.floor(max(mm, 0.0) * 2.0 + 1e-6) / 2.0:g}"


def _over(mm: float) -> str:
    """A size that is too large, rounded up, so it never reads as one that fits."""

    return f"{math.ceil(mm - 1e-6):.0f}"


def plan_wall(relief: Relief, job: TileJob) -> WallPlan:
    """Work a job out in printed millimetres and say what, if anything, stops it."""

    if job.design not in DESIGNS:
        raise ValueError(f"unknown tile design {job.design!r}; use one of {', '.join(DESIGNS)}")
    if job.columns < 1 or job.rows < 1:
        raise ValueError("A wall needs at least one tile across and one up.")
    if not (math.isfinite(job.wall_width_mm) and job.wall_width_mm > 0.0):
        raise ValueError("The wall's width must be more than zero.")
    if not 0.0 <= job.shrinkage_percent < 50.0:
        raise ValueError("Shrinkage must be from 0 to under 50 percent.")
    if job.joint_mm < 0.0:
        raise ValueError("The gap between tiles cannot be less than zero.")
    if job.coil_mm <= 0.0 or job.layer_mm <= 0.0 or job.lean_coils <= 0.0:
        raise ValueError("Coil width, layer height and lean must be more than zero.")

    coil = job.coil_mm
    half = coil / 2.0
    grow = 1.0 / (1.0 - job.shrinkage_percent / 100.0)
    wall_w = job.wall_width_mm * grow
    wall_h = wall_w * relief.aspect
    joint = job.joint_mm * grow
    # The wall's size is the clay's, outer edge to outer edge: n tiles and the
    # n - 1 gaps between them.
    pitch_u = (wall_w + joint) / job.columns
    pitch_v = (wall_h + joint) / job.rows
    tile_w = pitch_u - joint
    tile_h = pitch_v - joint
    problems: list[str] = []

    if job.relief_depth_mm is not None:
        relief_depth = max(0.0, job.relief_depth_mm) * grow
    elif relief.depth_per_width is not None:
        relief_depth = relief.depth_per_width * wall_w
    else:
        relief_depth = PICTURE_DEPTH_COILS * coil

    rail_seat: float | None = None
    if job.design == "cleat":
        thickness = job.rail_thickness_mm * grow
        rail = job.rail_height_mm * grow
        slack = job.rail_clearance_mm * grow
        groove = thickness + slack
        tip = 2.0 * coil
        top = 2.5 * coil
        lip = 2.0 * coil
        # The hook's sloped face starts where its blunt tip ends, so the rail
        # bears on it only by what it is thicker than the tip.  The room left
        # around the rail is no part of that.
        if thickness - tip < 0.5 * coil - 1e-9:
            problems.append(
                f"The cleat tile needs a rail at least {_least(2.5 * coil / grow)} mm thick "
                "at this coil width."
            )
        groove = max(groove, tip + 0.5 * coil)
        need = lip + rail + slack + (groove - tip) + top
        if tile_h < need - 1e-9:
            problems.append(
                f"A cleat tile for this rail needs to be at least {_least(need / grow)} mm tall; "
                f"these are {_short(tile_h / grow)} mm. Use fewer rows, a smaller rail, "
                "or the flat tile."
            )
        hook_top = max(tile_h, need) - top
        tip_at = hook_top - (groove - tip)
        groove_bottom = tip_at - rail - slack
        back = _cleat_back(max(tile_h, need), half, groove, tip, hook_top, groove_bottom)
        back_depth = groove
        rail_seat = tip_at + (thickness - tip)
        own_body = groove + 3.0 * coil
    else:
        back = np.array([(half, half), (max(tile_h, 2.0 * coil) - half, half)], dtype=np.float64)
        back_depth = 0.0
        own_body = 4.0 * coil
        if tile_h < 4.0 * coil - 1e-9:
            problems.append(
                f"These tiles are {_short(tile_h / grow)} mm tall, too small to print "
                f"with a {coil:g} mm coil. Use fewer rows."
            )
    # A weave's troughs and an image's dark parts press the face in towards the
    # wall.  The tile is that much deeper, so none of them reaches its back.
    swing_in = max(0.0, job.swing_in_mm)
    swing_out = max(0.0, job.swing_out_mm)
    own_body += swing_in
    least_body = back_depth + 2.0 * coil + swing_in
    if job.body_depth_mm is None:
        body = own_body
    else:
        body = job.body_depth_mm * grow
        if body < least_body - 1e-9:
            problems.append(
                f"With these Weaves and Images a tile needs a depth of at least "
                f"{_least(least_body / grow)} mm."
                if swing_in > 0.0
                else f"This tile design needs a depth of at least {_least(least_body / grow)} mm."
            )
            body = least_body
    floor = back_depth + half + coil

    if tile_w < 4.0 * job.layer_mm - 1e-9:
        problems.append(
            f"These tiles are {_short(tile_w / grow)} mm wide, too small to print. "
            "Use fewer tiles across."
        )

    from clayline.profiles import load_profile

    bounds = load_profile(job.profile).work_bounds
    bed_x = bounds.max_x - bounds.min_x
    bed_y = bounds.max_y - bounds.min_y
    if tile_w > bounds.max_z + 1e-6:
        problems.append(
            f"A tile prints standing {_over(tile_w)} mm tall, more than this printer's "
            f"{bounds.max_z:.0f} mm. Use more tiles across."
        )
    if tile_h > bed_x + 1e-6:
        problems.append(
            f"A tile is {_over(tile_h)} mm long on the bed, more than this printer's "
            f"{bed_x:.0f} mm. Use more rows."
        )
    if body + relief_depth + swing_out > bed_y + 1e-6:
        problems.append(
            f"A tile is {_over(body + relief_depth + swing_out)} mm deep on the bed, more "
            f"than this printer's {bed_y:.0f} mm. Make the relief shallower."
        )

    # No finer than the tiles are sampled, so a small wall reads means, not single cells.
    heights = np.asarray(relief.heights, dtype=np.float64)
    cell = wall_w / heights.shape[1]
    while cell < 0.2 and min(heights.shape) >= 64:
        heights = _shrunk(heights, 2)
        cell = wall_w / heights.shape[1]

    return WallPlan(
        job=job,
        relief=relief,
        grow=grow,
        wall_w=wall_w,
        wall_h=wall_h,
        pitch_u=pitch_u,
        pitch_v=pitch_v,
        joint=joint,
        tile_w=tile_w,
        tile_h=tile_h,
        relief_depth=relief_depth,
        body=body,
        floor=floor,
        back=back,
        rail_seat=rail_seat,
        heights=heights,
        problems=tuple(problems),
    )


def _arc(centre: tuple[float, float], radius: float, start: float, end: float) -> list:
    """Points round ``centre`` from ``start`` to ``end`` degrees, both ends included."""

    count = max(2, math.ceil(abs(end - start) / 15.0) + 1)
    return [
        (
            centre[0] + radius * math.cos(math.radians(angle)),
            centre[1] + radius * math.sin(math.radians(angle)),
        )
        for angle in np.linspace(start, end, count)
    ]


def _cleat_back(
    tile_h: float, half: float, groove: float, tip: float, hook_top: float, groove_bottom: float
) -> FloatArray:
    """The middle of the coil up a cleat tile's back, bottom corner to top corner.

    X runs up the tile and Y out from the wall.  The clay's own outside is the
    wall plane (Y 0); a lip at the bottom; a groove ``groove`` deep for the
    rail; and above it the hook, whose face slopes at 45 degrees from a blunt
    tip ``tip`` thick up to the top of the groove at ``hook_top``.  The coil
    turns round both inside corners of the groove on its own radius, so its
    outside meets them exactly, and the tip is blunt so the coil never lies
    on itself.
    """

    tip_at = hook_top - (groove - tip)
    points: list[tuple[float, float]] = [(half, half), (groove_bottom - half, half)]
    points += _arc((groove_bottom, groove), half, 180.0, 90.0)
    points += _arc((hook_top, groove), half, 90.0, -45.0)
    points.append((tip_at + half, tip - (math.sqrt(2.0) - 1.0) * half))
    points.append((tip_at + half, half))
    points.append((tile_h - half, half))
    return np.asarray(points, dtype=np.float64)


# ------------------------------------------------- from design to coil centre


def _ball(radius: float, step: float) -> tuple[tuple[float, float], ...]:
    """A round section of ``radius`` as shifts along a row (in samples) and the rise at each."""

    if radius <= 0.0:
        return ((0.0, 0.0),)
    count = max(3, math.ceil(radius / step))
    out = []
    for k in range(-count, count + 1):
        reach = radius * k / count
        out.append((reach / step, math.sqrt(max(radius * radius - reach * reach, 0.0))))
    return tuple(out)


def _roll(
    values: FloatArray,
    ball: tuple[tuple[float, float], ...],
    *,
    over: bool,
    beyond: float | None = None,
) -> FloatArray:
    """Roll ``ball`` along the last axis: over the values (the outside of a coil
    whose middle they are) or under them (the middle of a coil that stays below).

    Past either end the values carry on level, or stand at ``beyond`` if given.
    """

    count = values.shape[-1]
    pad = math.ceil(max(abs(shift) for shift, _ in ball)) + 1
    widths = [(0, 0)] * (values.ndim - 1) + [(pad, pad)]
    if beyond is None:
        padded = np.pad(values, widths, mode="edge")
    else:
        padded = np.pad(values, widths, mode="constant", constant_values=beyond)
    out: FloatArray | None = None
    for shift, rise in ball:
        whole = math.floor(shift)
        part = shift - whole
        here = padded[..., pad + whole : pad + whole + count]
        if part > 1e-9:
            after = padded[..., pad + whole + 1 : pad + whole + 1 + count]
            here = here + (after - here) * part
        if over:
            here = here + rise
            out = here if out is None else np.maximum(out, here)
        else:
            here = here - rise
            out = here if out is None else np.minimum(out, here)
    assert out is not None
    return out


def _coil_centre(face: FloatArray, step: float, half: float) -> FloatArray:
    """Where the middle of the coil runs so that its outside makes ``face``.

    Along the last axis (up the tile, within one layer).  The coil is rolled
    under the face, so raised shapes print at their true size instead of half
    a coil fat on each side.  A ridge too thin for the coil to get under would
    vanish that way; those are put back, and print one coil wide.
    """

    ball = _ball(half, step)
    under = _roll(face, ball, over=False)
    reachable = _roll(under, ball, over=True)
    # Everything the coil reaches part of, it keeps whole: flood ``reachable``
    # up to ``face`` without ever flowing down.
    kept = reachable.copy()
    last = kept.shape[-1] - 1
    for j in range(1, last + 1):
        np.minimum(face[..., j], np.maximum(kept[..., j], kept[..., j - 1]), out=kept[..., j])
    for j in range(last - 1, -1, -1):
        np.minimum(face[..., j], np.maximum(kept[..., j], kept[..., j + 1]), out=kept[..., j])
    return under + (face - kept)


# Past a tile's top and bottom edges there is no clay: the loop turns back there.
_NO_CLAY = -1.0e6
# The lean is held inside its limit.  The slicer cuts the mesh between the
# levels it was eased at and joins its samples with straight lines, which
# bridge the bottom of a narrow valley; measured on sliced tiles, that adds up
# to a quarter of the reach.
_LEAN_MARGIN = 0.8


def _ease_lean(centre: FloatArray, radius: float, step: float) -> FloatArray:
    """Ease the surface until every layer's coil has the layer below within reach.

    The first axis is the levels up the print, the last runs up the tile inside
    one level, and ``radius`` is how far a level's line may sit from the line
    below it, measured any way across the layer.  A point of a new layer that
    is further than that from the whole of the layer below has no clay under
    it, whether it has stepped out over the air or back over the hollow.

    A wall that leans too far is eased about its own middle: filled under at
    twice the lean, then cut back at the lean, so a cliff becomes a ramp that
    crosses it at mid-height.  A last pass in print order holds each level to
    the one below exactly.
    """

    levels = centre.shape[0]
    if radius <= 0.0 or levels < 2:
        return centre.copy()
    ball = _ball(radius, step)

    def held(
        values: FloatArray, reach: tuple[tuple[float, float], ...], *, over: bool
    ) -> FloatArray:
        out = values.copy()
        for below, order in ((-1, range(1, levels)), (1, range(levels - 2, -1, -1))):
            for i in order:
                limit = _roll(out[i + below], reach, over=over, beyond=_NO_CLAY)
                if over:
                    np.minimum(out[i], limit, out=out[i])
                else:
                    np.maximum(out[i], limit, out=out[i])
        return out

    out = held(held(centre, _ball(2.0 * radius, step), over=False), ball, over=True)
    for i in range(1, levels):
        np.clip(
            out[i],
            _roll(out[i - 1], ball, over=False, beyond=_NO_CLAY),
            _roll(out[i - 1], ball, over=True, beyond=_NO_CLAY),
            out=out[i],
        )
    return out


def _band(
    plan: WallPlan, row: int, lefts: FloatArray, levels: FloatArray, radius: float
) -> tuple[FloatArray, FloatArray, FloatArray]:
    """The coil's middle across one row of tiles.

    ``lefts`` are the left edges of the tiles wanted and ``levels`` the heights
    up the print, from a tile's left edge, at which to work it out; ``radius``
    is how far one level's line may sit from the one below.  Returns the
    positions up the tile from its bottom edge, then the middle of the coil as
    designed and as eased for the lean, both indexed [level, tile, position].
    Each tile is eased on its own, as it prints.
    """

    job = plan.job
    half = job.coil_mm / 2.0
    run = plan.tile_h - job.coil_mm
    spans = max(2, math.ceil(run / 1.0))
    fine = 2 * spans + 1
    dx = run / (fine - 1)
    pad = math.ceil(2.0 * job.coil_mm / dx)
    up = plan.tile_bottom(row) + half + np.arange(-pad, fine + pad) * dx
    across = lefts[None, :] + levels[:, None]
    face = plan.body + plan.relief_depth * _sample(
        plan.heights, (across / plan.wall_w)[:, :, None], (up / plan.wall_h)[None, None, :]
    )
    centre = _coil_centre(face, dx, half)[:, :, pad : pad + fine : 2]
    centre = np.maximum(centre, plan.floor)
    eased = _ease_lean(centre, radius, 2.0 * dx)
    return half + np.arange(spans + 1) * 2.0 * dx, centre, eased


# ------------------------------------------------------------- building tiles


def build_tile(plan: WallPlan, row: int, column: int) -> TileMesh:
    """One tile's mesh, standing on its left edge: X up the tile, Y out, Z along the wall."""

    if plan.problems:
        raise ValueError(plan.problems[0])
    job = plan.job
    if not (0 <= row < job.rows and 0 <= column < job.columns):
        raise ValueError("That tile is not on this wall.")
    half = job.coil_mm / 2.0

    levels = max(2, math.ceil(plan.tile_w / (0.47 * job.layer_mm))) + 1
    dz = plan.tile_w / (levels - 1)
    reach = _LEAN_MARGIN * job.lean_coils * job.coil_mm * dz / job.layer_mm
    up, designed, eased = _band(
        plan, row, np.array([plan.tile_left(column)]), np.arange(levels) * dz, reach
    )
    front = eased[:, 0, :]
    moved = float(np.abs(front - designed[:, 0, :]).max())

    back = plan.back
    front_x = up[::-1]
    ring = len(back) + len(front_x)
    vertices = np.empty((levels, ring, 3), dtype=np.float64)
    vertices[:, : len(back), 0] = back[:, 0]
    vertices[:, : len(back), 1] = back[:, 1]
    vertices[:, len(back) :, 0] = front_x
    vertices[:, len(back) :, 1] = front[:, ::-1]
    vertices[:, :, 2] = (np.arange(levels) * dz)[:, None]

    import shapely

    for level in (0, levels // 2, levels - 1):
        outline = shapely.Polygon(vertices[level, :, :2])
        if not outline.is_valid or outline.exterior.is_ccw is False:
            raise ValueError(f"Tile {plan.tile_name(row, column)} could not be drawn cleanly.")

    here = np.arange(ring)
    after = (here + 1) % ring
    base = (np.arange(levels - 1) * ring)[:, None]
    a = base + here
    b = base + after
    c = base + ring + after
    d = base + ring + here
    sides = np.concatenate(
        (np.stack((a, b, c), axis=2).reshape(-1, 3), np.stack((a, c, d), axis=2).reshape(-1, 3))
    )
    caps = [
        _cap(vertices[0, :, :2], 0, upward=False),
        _cap(vertices[-1, :, :2], (levels - 1) * ring, upward=True),
    ]
    faces = np.concatenate((sides, *caps)).astype(np.int64)
    points = vertices.reshape(-1, 3)
    from clayline.wall_pattern import WallTileFrame, frame_note

    return TileMesh(
        row=row,
        column=column,
        name=plan.tile_name(row, column),
        note=frame_note(
            WallTileFrame(
                left=plan.tile_left(column),
                bottom=plan.tile_bottom(row),
                wall_w=plan.wall_w,
                wall_h=plan.wall_h,
                floor=plan.floor,
                coil=job.coil_mm,
            )
        ),
        vertices=points,
        faces=faces,
        facts={
            "size_printed": [
                float(plan.tile_h),
                float(points[:, 1].max() + half),
                float(plan.tile_w),
            ],
            "eased_mm": moved,
            "deepest_printed": float(points[:, 1].max() + half),
        },
    )


def _cap(outline: FloatArray, base: int, *, upward: bool) -> np.ndarray:
    """A flat end over one outline, facing out, using only the outline's own points."""

    import shapely

    index = {(float(px), float(py)): base + k for k, (px, py) in enumerate(outline)}
    faces: list[tuple[int, int, int]] = []
    for triangle in shapely.constrained_delaunay_triangles(shapely.Polygon(outline)).geoms:
        corners = list(triangle.exterior.coords)[:3]
        ids = [index[(float(px), float(py))] for px, py in corners]
        (x0, y0), (x1, y1), (x2, y2) = corners
        turns_left = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0) > 0.0
        if turns_left != upward:
            ids.reverse()
        faces.append((ids[0], ids[1], ids[2]))
    return np.asarray(faces, dtype=np.int64).reshape(-1, 3)


# --------------------------------------------------------------- writing files


def obj_text(tile: TileMesh, *, title: str) -> str:
    safe = " ".join(str(title).split()) or "a wall"
    lines = [
        f"# Clayline wall tile {tile.name} of {safe}",
        "# millimetres, Z up: prints standing on its left edge",
    ]
    if tile.note:
        # Where the tile sits on its wall, so Mesh Mode lays Weaves and Images
        # on its face in line with its neighbours.
        lines.append(f"# {tile.note}")
    lines.append(f"o tile-{tile.name}")
    lines.extend(f"v {x:.4f} {y:.4f} {z:.4f}" for x, y, z in tile.vertices.tolist())
    lines.extend(f"f {a + 1} {b + 1} {c + 1}" for a, b, c in tile.faces.tolist())
    return "\n".join(lines) + "\n"


def stl_bytes(tile: TileMesh, *, title: str) -> bytes:
    corners = tile.vertices[tile.faces].astype(np.float32)
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    length = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, length, out=np.zeros_like(normals), where=length > 0.0)
    records = np.zeros(len(corners), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    records["n"] = normals
    records["v"] = corners
    # An STL has room for 80 letters and no more.  They say where the tile sits
    # on its wall, which Mesh Mode reads; a tile with no such note says its name.
    words = tile.note or f"Clayline wall tile {tile.name} of {title}"
    header = words.encode("ascii", "replace")[:80]
    return header.ljust(80, b" ") + struct.pack("<I", len(corners)) + records.tobytes()


def export_tiles(
    plan: WallPlan,
    folder: str | Path,
    *,
    file_type: str = "obj",
    progress: Callable[[int, int], None] | None = None,
    print_file: Callable[[TileMesh, str, bytes], tuple[bytes, int] | None] | None = None,
    pattern: Any | None = None,
) -> dict[str, Any]:
    """Write every tile of the wall into ``folder``, with a sheet that maps them.

    ``print_file``, when given, is asked for each tile's print file as soon as
    the tile's own file is written: it is handed the tile, that file's name and
    its bytes, and answers with the print file and how many warnings it
    carries, or ``None`` for a tile that has none.  A print file is written
    beside the tile's file under the same name, ending ``.gcode``.  This module
    does not slice; the caller does.

    ``pattern`` is the wall's Weaves and Images, if it has any.  They are laid
    as the coil is laid, so they are in the print files alone: a tile's own
    file is the plain tile.  The picture shows them, and the sheet says so.

    Returns the folder, the tiles written (name, row, column, file, print file,
    its warnings and facts), and the names of the sheet and of the picture of
    the wall.
    """

    if file_type not in FILE_TYPES:
        raise ValueError(f"unknown file type {file_type!r}; use one of {', '.join(FILE_TYPES)}")
    if plan.problems:
        raise ValueError(plan.problems[0])
    target = Path(folder)
    target.mkdir(parents=True, exist_ok=True)
    job = plan.job
    title = plan.relief.name
    stem = _file_stem(title)
    written: list[dict[str, Any]] = []
    total = job.rows * job.columns
    for row in range(job.rows):
        for column in range(job.columns):
            tile = build_tile(plan, row, column)
            path = target / f"{stem}-{tile.name}.{file_type}"
            if file_type == "obj":
                content = obj_text(tile, title=title).encode("utf-8")
            else:
                content = stl_bytes(tile, title=title)
            path.write_bytes(content)
            printed, warnings = None, 0
            if print_file is not None:
                made = print_file(tile, path.name, content)
                if made is not None:
                    printed = f"{path.stem}.gcode"
                    (target / printed).write_bytes(made[0])
                    warnings = int(made[1])
            written.append(
                {
                    "name": tile.name,
                    "row": row,
                    "column": column,
                    "file": path.name,
                    "print_file": printed,
                    "print_warnings": warnings,
                    **tile.facts,
                }
            )
            if progress is not None:
                progress(len(written), total)
    look = wall_look(plan, pattern=pattern)
    picture = png_bytes(shaded(look["surface"], look["cell"], look["lines"]))
    picture_name = f"{stem}-wall.png"
    sheet_name = f"{stem}-tile-sheet.html"
    (target / picture_name).write_bytes(picture)
    (target / sheet_name).write_text(
        tile_sheet_html(
            plan,
            look,
            picture,
            file_type=file_type,
            unprinted=(
                None
                if print_file is None
                else [tile["name"] for tile in written if tile["print_file"] is None]
            ),
            warned=[tile["name"] for tile in written if tile["print_warnings"]],
            patterned=pattern is not None,
        ),
        encoding="utf-8",
    )
    return {
        "folder": str(target),
        "tiles": written,
        "sheet": sheet_name,
        "picture": picture_name,
        "eased_mm": look["eased"],
        "eased_share": look["eased_share"],
    }


def _length(mm: float) -> str:
    """A length a potter reads either way: millimetres, then inches."""

    if mm >= 100.0:
        return f"{mm:,.0f} mm ({mm / 25.4:.1f} in)"
    return f"{mm:.1f} mm ({mm / 25.4:.2f} in)"


def wall_facts(plan: WallPlan) -> dict[str, Any]:
    """The sizes of a planned wall, fired and as printed, in millimetres."""

    job = plan.job
    deepest = plan.body + plan.relief_depth + max(0.0, job.swing_out_mm)
    facts: dict[str, Any] = {
        "tiles": job.rows * job.columns,
        "columns": job.columns,
        "rows": job.rows,
        "design": job.design,
        "shrinkage_percent": job.shrinkage_percent,
        "wall_fired": [plan.fired(plan.wall_w), plan.fired(plan.wall_h)],
        "wall_printed": [plan.wall_w, plan.wall_h],
        "tile_fired": [plan.fired(plan.tile_w), plan.fired(plan.tile_h)],
        "tile_printed": [plan.tile_w, plan.tile_h],
        "joint_fired": job.joint_mm,
        "relief_depth_fired": plan.fired(plan.relief_depth),
        "relief_depth_printed": plan.relief_depth,
        "tile_depth_fired": [plan.fired(plan.body), plan.fired(deepest)],
        "tile_depth_printed": [plan.body, deepest],
        "layers": max(1, round(plan.tile_w / job.layer_mm)),
        "coil_mm": job.coil_mm,
        "layer_mm": job.layer_mm,
        "step_mm": job.lean_coils * job.coil_mm,
        "lean_degrees": math.degrees(math.atan(job.lean_coils * job.coil_mm / job.layer_mm)),
        "problems": list(plan.problems),
    }
    if plan.rail_seat is not None:
        pitch = plan.fired(plan.pitch_v)
        seat = plan.fired(plan.rail_seat)
        facts["rail"] = {
            "thickness": job.rail_thickness_mm,
            "height": job.rail_height_mm,
            "clearance": job.rail_clearance_mm,
            "top_edges_fired": [row * pitch + seat for row in range(job.rows)],
            # A tile is offered up with its rail in the groove, then lowered:
            # the tip of its hook, two coils thick, starts above the rail's
            # top edge and ends this far below it.
            "lift_fired": max(0.0, job.rail_thickness_mm - plan.fired(2.0 * job.coil_mm)),
        }
    return facts


def tile_sheet_html(
    plan: WallPlan,
    look: dict[str, Any],
    picture: bytes,
    *,
    file_type: str = "obj",
    unprinted: Sequence[str] | None = None,
    warned: Sequence[str] = (),
    patterned: bool = False,
) -> str:
    """One page to print and keep with the tiles: the map, the sizes, how to hang them.

    ``unprinted`` is ``None`` for a wall saved without print files.  Otherwise
    it names the tiles that got none, and the sheet's printing steps start from
    the print file beside each tile.  ``warned`` names the tiles whose print
    file Mesh Mode has a warning about, so they are looked at before printing.
    ``patterned`` says the wall carries Weaves or Images: they are in the print
    files alone, and the sheet says where they are and where they are not.
    """

    import base64
    from html import escape

    job = plan.job
    facts = wall_facts(plan)
    name = escape(plan.relief.name)
    stem = escape(_file_stem(plan.relief.name))
    standing = (
        f"<li>The tile prints standing on its left edge, about {facts['layers']} layers tall. "
        "The edge on the bed is the tile's left edge on the wall, and each layer is one loop "
        "of clay.</li>"
    )
    ribs = (
        "<li>Hollow is enough for a small tile. For ribs inside a large one, choose Infill, "
        "then Lines.</li>"
    )
    # Only Open in Mesh Mode clears what the last model left behind there.  A
    # tile's file loaded by hand is read with all of it, so the sheet says
    # what has to be put back first.
    by_hand = (
        "<li>Mesh Mode keeps the settings of the last model it held. Before you slice a "
        "tile you loaded there yourself, set Up axis to Z up and Scale factor to 1, take out "
        "any typed height, stretch, turn or nudge, turn Print selected layers off, and "
        + (
            "turn Vase mode off. Then set the Weaves and Images as this wall has them: they "
            "land on the tile's face where the wall has them. "
            if patterned
            else "switch every Weave and Image off. "
        )
        + "While this wall is still open in Tessellations, pick the "
        "tile and choose Open in Mesh Mode instead: that does all of it for you.</li>"
    )
    no_print_files = unprinted is None or len(unprinted) >= facts["tiles"]
    # A Weave or an Image is laid as the coil is laid, never drawn into a model.
    laid = ""
    if patterned and no_print_files:
        laid = (
            "<li>This wall has Weaves and Images. They are laid as the coil is laid, so they "
            f"are not in these files: a tile's {file_type} file is the plain tile. To print "
            "them, save the wall again with Print files on, or pick a tile in Tessellations and "
            "choose Open in Mesh Mode while the wall's Weaves and Images are on.</li>"
        )
    elif patterned:
        laid = (
            "<li>This wall's Weaves and Images are laid as the coil is laid, so they are in "
            f"the print files. A tile's {file_type} file is the plain tile.</li>"
        )
    if no_print_files:
        printing = (
            "<li>Open the tile's file in Mesh Mode and leave its size alone.</li>"
            f"{laid}{by_hand}"
            f"<li>Keep Coil width at {job.coil_mm:g} mm. The files are drawn for that coil, "
            f"so the clay lands on the tile's true size. Keep Layer height at {job.layer_mm:g} mm "
            "too: the steep edges were eased for it.</li>"
            f"{standing}{ribs}"
        )
    else:
        missing = ""
        if unprinted:
            names = ", ".join(f"<b>{escape(tile)}</b>" for tile in unprinted)
            missing = (
                f"<li>This tile has no print file: {names}. Open its {file_type} file in "
                "Mesh Mode to see why.</li>"
                if len(unprinted) == 1
                else f"<li>These tiles have no print file: {names}. Open one's {file_type} "
                "file in Mesh Mode to see why.</li>"
            )
        if warned:
            names = ", ".join(f"<b>{escape(tile)}</b>" for tile in warned)
            missing += (
                f"<li>Mesh Mode has a warning about this tile's print file: {names}. Open its "
                f"{file_type} file in Mesh Mode, slice it and read the warning before you "
                "print it.</li>"
                if len(warned) == 1
                else f"<li>Mesh Mode has a warning about these tiles' print files: {names}. "
                f"Open each one's {file_type} file in Mesh Mode, slice it and read the warning "
                "before you print it.</li>"
            )
        # The example is a tile that has its print file.
        without = set(unprinted)
        places = (
            plan.tile_name(row, column) for row in range(job.rows) for column in range(job.columns)
        )
        example = next(place for place in places if place not in without)
        printing = (
            "<li>Each tile's print file sits beside it, with the same name ending in .gcode: "
            f"<b>{stem}-{example}.gcode</b>. That is the file to print.</li>"
            f"{laid}{missing}{standing}"
            f"<li>To print a tile another way, open its {file_type} file in Mesh Mode and leave "
            f"its size alone. Keep Coil width at {job.coil_mm:g} mm, the coil the files are "
            "drawn for, so the clay lands on the tile's true size. Keep Layer height at "
            f"{job.layer_mm:g} mm too: the steep edges were eased for it.</li>"
            f"{by_hand}{ribs}"
        )
    labels = ""
    if job.columns <= 30 and job.rows <= 30:
        cells = "".join(
            f"<span>{plan.tile_name(row, column)}</span>"
            for row in range(job.rows - 1, -1, -1)
            for column in range(job.columns)
        )
        # Each name sits on its own tile: the gaps between tiles are the grid's own.
        labels = (
            f'<div class="names" style="grid-template-columns:repeat({job.columns},1fr);'
            f"grid-template-rows:repeat({job.rows},1fr);"
            f"column-gap:{100.0 * plan.joint / plan.wall_w:.4f}%;"
            f'row-gap:{100.0 * plan.joint / plan.wall_h:.4f}%">{cells}</div>'
        )
    shrink = (
        f"{job.shrinkage_percent:g}%"
        if job.shrinkage_percent > 0.0
        else "none yet: the fired piece will come out smaller by your clay's shrinkage"
    )
    rows = [
        ("The whole piece, fired", _size(facts["wall_fired"])),
        ("The whole piece, as printed", _size(facts["wall_printed"])),
        ("One tile, fired", _size(facts["tile_fired"])),
        ("One tile, as printed", _size(facts["tile_printed"])),
        ("Gap between tiles, fired", _length(job.joint_mm)),
        ("Relief, lowest point to highest, fired", _length(facts["relief_depth_fired"])),
        (
            "Tile depth, wall to face, fired",
            f"{_length(facts['tile_depth_fired'][0])} to {_length(facts['tile_depth_fired'][1])}",
        ),
        ("Clay shrinkage allowed for", shrink),
        ("Drawn for", f"a {job.coil_mm:g} mm coil and {job.layer_mm:g} mm layers"),
    ]
    sizes = "".join(f"<tr><th>{escape(a)}</th><td>{escape(b)}</td></tr>" for a, b in rows)
    if "rail" in facts:
        rail = facts["rail"]
        heights = "".join(
            f"<tr><th>Row {row + 1}</th><td>{escape(_length(edge))}</td></tr>"
            for row, edge in enumerate(rail["top_edges_fired"])
        )
        lift = math.ceil(rail["lift_fired"])
        # The groove's mouth is the rail and its clearance tall, so held flat
        # to the wall a tile goes on at one height.
        mouth = (
            f" The groove is only {rail['clearance']:g} mm taller than the rail, "
            "so the rail goes in at one height."
            if rail["clearance"] >= 0.5
            else ""
        )
        # With a gap narrower than the lift, a row in place blocks the one under it.
        order = (
            " A tile cannot go on under a row that is already up, and to take one down, "
            "the tiles above it come off first."
            if facts["joint_fired"] < lift
            else ""
        )
        hanging = (
            "<h2>Hanging</h2>"
            f"<p>Each tile has a groove along its back for a rail {rail['thickness']:g} mm thick "
            f"and {rail['height']:g} mm tall, its top edge cut at 45 degrees. Fix each rail "
            "level, with the cut sloping down toward the wall. One rail carries a whole row.</p>"
            "<p>Hang the bottom row first and work up. Offer a tile up so its rail goes into "
            f"the groove, press it flat to the wall, then lower it about {lift} mm until it "
            f"sits on the cut.{mouth}{order}</p>"
            "<p>Where the top edge of each rail goes, measured up from the bottom edge of the "
            "bottom row of tiles:</p>"
            f"<table>{heights}</table>"
        )
    else:
        hanging = (
            "<h2>Hanging</h2><p>These tiles have flat backs, for magnets or adhesive. "
            "Each is hollow, so fix to the back wall of the tile.</p>"
        )
    # Told as the page tells it: the share of the wall, and the most it moved as fired.
    share = 100.0 * look["eased_share"]
    most = plan.fired(look["eased"])
    eased = (
        f"<p>On this wall that changed {'less than 1%' if share < 1.0 else f'about {share:.0f}%'} "
        f"of the surface, by up to {escape(_length(most))} after firing. The picture above "
        "shows the wall after it. A shallower relief needs less of it.</p>"
        if most > 0.5
        else "<p>Nothing on this wall needed it.</p>"
    )
    encoded = base64.b64encode(picture).decode("ascii")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>{name}: wall tiles</title>
<style>
body{{font:15px/1.5 -apple-system,"Helvetica Neue",Arial,sans-serif;color:#2b2622;
background:#f6f1e7;margin:2rem auto;max-width:1100px;padding:0 1.25rem}}
h1{{font-size:1.6rem;margin:0 0 .25rem}} h2{{font-size:1.1rem;margin:1.6rem 0 .4rem}}
.wall{{position:relative;margin:1rem 0;border:1px solid #cdbfa8}}
.wall img{{display:block;width:100%;height:auto}}
.names{{position:absolute;inset:0;display:grid}}
.names span{{display:flex;align-items:flex-end;justify-content:center;font-size:.62rem;
color:#fff;text-shadow:0 0 3px #000,0 0 2px #000;padding-bottom:2px}}
table{{border-collapse:collapse}}
th{{text-align:left;font-weight:500;padding:.15rem 1.5rem .15rem 0}}
td{{padding:.15rem 0}} ol{{padding-left:1.2rem}}
@media print{{body{{background:#fff;margin:0}}}}
</style></head><body>
<h1>{name}: {facts["tiles"]} wall tiles</h1>
<p>{job.columns} across and {job.rows} up. Row 1 is the bottom row and column 1 is the left
column, so <b>{plan.tile_name(0, 0)}</b> is the bottom left tile. Each file is named for its
place: <b>{stem}-{plan.tile_name(0, 0)}.{file_type}</b>.</p>
<div class="wall"><img alt="The wall as it will print" src="data:image/png;base64,{encoded}">
{labels}</div>
<h2>Sizes</h2>
<table>{sizes}</table>
<h2>Printing a tile</h2>
<ol>
{printing}
</ol>
{hanging}
<h2>Steep edges</h2>
<p>A layer of clay can sit at most {facts["step_mm"]:g} mm to the side of the layer below it.
Where the relief climbs faster than that from one layer to the next, it has been eased into
a slope, so no coil is laid over nothing.</p>
{eased}
</body></html>
"""


def _size(pair: list[float]) -> str:
    return f"{_length(pair[0])} wide by {_length(pair[1])} tall"


def _file_stem(name: str) -> str:
    """A relief's name as the start of its files' names.

    Its letters are composed first, so an accent that arrived as a mark of its
    own stays on its letter.  It is kept short enough, in bytes, that every
    file named from it is one Mesh Mode will open.
    """

    import unicodedata

    name = unicodedata.normalize("NFC", name.strip())
    kept = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in name)
    kept = "-".join(part for part in kept.split("-") if part)
    while len(kept.encode("utf-8")) > _STEM_BYTES:
        kept = kept[:-1]
    return kept.rstrip("-") or "wall"


# ------------------------------------------------------ the wall as it prints


def wall_look(
    plan: WallPlan, *, max_cells: int = 2_500_000, pattern: Any | None = None
) -> dict[str, Any]:
    """The whole wall as the printer will leave it: coil by coil, layer by layer.

    ``pattern`` is the wall's Weaves and Images, if it has any: each layer of
    each tile is moved by them exactly as its print file is.

    Returns ``surface`` (printed mm out from the wall, row 0 at the bottom,
    0 in the gaps between tiles), ``cell`` (printed mm per cell) and
    ``eased`` (how far the lean rule moved the surface, at most, in mm).
    """

    if plan.problems:
        raise ValueError(plan.problems[0])
    job = plan.job
    half = job.coil_mm / 2.0
    cell = max(0.5, math.sqrt(plan.wall_w * plan.wall_h / max_cells))
    count_u = max(8, round(plan.wall_w / cell))
    count_v = max(8, round(plan.wall_h / cell))
    u = (np.arange(count_u) + 0.5) * plan.wall_w / count_u
    v = (np.arange(count_v) + 0.5) * plan.wall_h / count_v

    # Which tile and which of its layers each column of the picture shows.
    # Each tile has its gap after it; the last has none, for the wall ends there.
    column = np.clip(np.floor(u / plan.pitch_u).astype(np.intp), 0, job.columns - 1)
    local_u = u - column * plan.pitch_u
    layers = max(1, round(plan.tile_w / job.layer_mm))
    in_tile_u = (local_u >= 0.0) & (local_u <= plan.tile_w)
    row = np.clip(np.floor(v / plan.pitch_v).astype(np.intp), 0, job.rows - 1)
    local_v = v - row * plan.pitch_v
    in_tile_v = (local_v >= 0.0) & (local_v <= plan.tile_h)

    lefts = np.arange(job.columns) * plan.pitch_u
    levels = (np.arange(layers) + 0.5) * job.layer_mm
    # Read between one layer's middle and the next, so the picture is lit as a
    # surface and the layers are drawn on it as lines.
    between = np.clip(local_u / job.layer_mm - 0.5, 0.0, layers - 1.0)
    layer_a = np.floor(between).astype(np.intp)
    layer_b = np.minimum(layer_a + 1, layers - 1)
    layer_part = (between - layer_a)[:, None]
    surface = np.zeros((count_v, count_u), dtype=np.float64)
    moved = 0.0
    moved_cells = 0
    total = 0
    reach = _LEAN_MARGIN * job.lean_coils * job.coil_mm
    for band in range(job.rows):
        up, designed, eased = _band(plan, band, lefts, levels, reach)
        change = np.abs(eased - designed)
        moved = max(moved, float(change.max()))
        moved_cells += int((change > 0.5).sum())
        total += change.size
        rows_here = np.flatnonzero((row == band) & in_tile_v)
        if not len(rows_here):
            continue
        if pattern is not None:
            from clayline.wall_pattern import wall_field

            eased = eased + wall_field(
                pattern,
                up=up,
                surface=eased,
                levels=levels,
                lefts=lefts,
                bottom=plan.tile_bottom(band),
                layer_mm=job.layer_mm,
                wall_w=plan.wall_w,
                wall_h=plan.wall_h,
            )
        outside = _roll(eased, _ball(half, float(up[1] - up[0])), over=True)
        # Between the coil's first and last pass the outside is read off; the
        # coil's own round ends carry it to the tile's edges.
        at = np.clip((local_v[rows_here] - up[0]) / (up[1] - up[0]), 0.0, len(up) - 1.0)
        lower = np.floor(at).astype(np.intp)
        upper = np.minimum(lower + 1, len(up) - 1)
        part = at - lower
        shown = outside[layer_a, column] * (1.0 - layer_part) + outside[layer_b, column] * (
            layer_part
        )
        strip = shown[:, lower] * (1.0 - part) + shown[:, upper] * part
        surface[rows_here] = np.where(in_tile_u[:, None], strip, 0.0).T
    lines = np.ones(count_u)
    if cell <= job.layer_mm / 2.0:
        lines[in_tile_u & (np.abs((local_u / job.layer_mm) % 1.0 - 0.5) > 0.3)] = 0.93
    return {
        "surface": surface,
        "cell": float(cell),
        "lines": lines,
        "eased": moved,
        "eased_share": moved_cells / max(total, 1),
    }


def shaded(surface: FloatArray, cell: float, lines: FloatArray | None = None) -> np.ndarray:
    """A lit picture of a surface (row 0 at the bottom), as 8-bit grey with the top row first.

    ``lines`` dims whole columns of it, for the layer lines.
    """

    rise_v, rise_u = np.gradient(surface, cell)
    light = np.array([-0.45, 0.55, 0.70])
    light = light / np.linalg.norm(light)
    lit = (-rise_u * light[0] - rise_v * light[1] + light[2]) / np.sqrt(
        rise_u * rise_u + rise_v * rise_v + 1.0
    )
    span = float(surface.max() - surface.min()) or 1.0
    tone = 0.62 + 0.38 * (surface - surface.min()) / span
    grey = (np.clip(lit, 0.0, 1.0) * 0.82 + 0.18) * tone
    if lines is not None:
        grey = grey * lines[None, :]
    return np.clip(255.0 * grey, 0, 255).astype(np.uint8)[::-1]


def png_bytes(grey: np.ndarray) -> bytes:
    """An 8-bit grey picture as a PNG file."""

    height, width = grey.shape
    raw = np.concatenate((np.zeros((height, 1), dtype=np.uint8), grey), axis=1).tobytes()

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    head = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", head)
        + chunk(b"IDAT", zlib.compress(raw, 6))
        + chunk(b"IEND", b"")
    )
