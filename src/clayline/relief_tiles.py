"""Relief sculpture in, wall tiles out: the engine behind Tessellations.

A relief (a mesh with one sculpted face, or a height picture) is read as
heights over a wall.  The wall is cut into a grid, and each tile is written as
a mesh for Mesh Mode: a closed shape whose every level slice is one loop, so a
tile prints as one unbroken coil.  The front of the loop carries the relief.
The back is flat, or carries a groove that hangs the tile on a rail: a French
cleat's, whose top edge is cut at 45 degrees, or a square notch that sits on a
plain strip with square edges.  A hook that does not fit the tile is left off
and the tile is made flat, with a warning that says so.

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
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np

FloatArray = np.ndarray

# How a tile hangs: a French cleat, a square ledge on a plain strip, or a flat
# back (requested 2026-12-06: more than one kind of hanger).  A one-line tile
# is a single open line of clay along the tile's face on every layer, laid
# back and forth with no break between layers (requested 2026-12-06, and
# tried as an experiment): no back, no hanger, nothing checks that it stands.
DESIGNS = ("cleat", "ledge", "flat", "line")
# The designs that hang on a rail, and so have the rail's sizes.
HANGERS = ("cleat", "ledge")
# The edge of the tile, as it hangs, that stands on the bed while it prints
# (requested 2026-12-07).  The left edge is the one every tile stood on before.
EDGES = ("left", "bottom", "right", "top")
# A hanger's groove runs along the layers, so a cleat or ledge tile stands on
# its left or right edge only: on its bottom or top the groove would be laid
# over nothing.
HANGER_EDGES = ("left", "right")
FILE_TYPES = ("obj", "stl")
# The shapes a wall is cut into (requested 2026-12-07, docs/plan-shaped-tiles.md).
# Rectangles keep their own path here; every other shape is a list of tiles
# worked out in clayline.shaped_tiles.  Only the shapes built are listed.
SHAPES = ("rectangle", "brick", "triangle", "hexagon", "diamond", "fish_scale")
# Level bricks: every other row moved half a tile along.  Leaning bricks: their
# end joints slanted, like the angled bricks in the dollar bill's pyramid.
BRICK_KINDS = ("level", "leaning")
# Tall diamonds stand on a flat at their top or bottom point; wide ones are the
# same blunt diamond turned a quarter, standing on a flat at a side (requested
# 2026-12-07).
DIAMOND_KINDS = ("tall", "wide")
# Tile sizes (requested 2026-12-07, docs/plan-shaped-tiles.md, section 9): all
# the same; in steps, the tiles near a point on the wall whole and those
# further out split into four smaller tiles, and four again; or smoothly, the
# tiles biggest at the point and smaller further out, each at its own angle.
TILE_SIZES = ("same", "steps", "smooth")
# The shapes whose tiles can come in steps: rectangles, and level bricks, which
# split into two courses that keep the bond (requested 2026-12-07; leaning
# bricks stay one size, see :func:`grades`).
GRADED_SHAPES = ("rectangle", "brick")
# The shapes whose tiles can change size smoothly.
SMOOTH_SHAPES = ("rectangle",)
# The wall's outline (requested 2026-12-07, docs/plan-wall-outlines.md): the
# rectangle every wall had before, an oval filling the wall, the sculpture's
# own footprint, or one drawn by hand.  Every tile is cut by it.
OUTLINES = ("rectangle", "oval", "relief", "drawn")
# Every tile, as it stands to print, is kept at least an inch shorter than the
# printer's bed both ways (requested 2026-12-07).
BED_MARGIN_MM = 25.4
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
# Tiles in steps add a suffix for each split, at most three of them: the
# longest ending is the 21 of "-r001c001-1-2-3.gcode".
_GRADED_STEM_BYTES = 99
# A tile an outline cuts in two or more has its second piece and on named
# with "-2" and so on: room is kept for three bytes more.
_CUT_STEM_BYTES = 3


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
    # Which of the tile's edges, as it hangs, stands on the bed (EDGES).
    stand_on: str = "left"
    # A one-line tile's brackets: at each end of every layer the line turns
    # and runs straight back this far behind the face, so the tile stands
    # while it prints.  They are wired off once it is firm.  Read for the
    # one-line tile only.
    brackets: bool = True
    bracket_mm: float = 30.0
    # The most the wall's Weaves and Images move a tile's face in towards the
    # wall and out from it, printed (clayline.wall_pattern.pattern_swing).
    swing_in_mm: float = 0.0  # printed
    swing_out_mm: float = 0.0  # printed
    # The shape of the tiles (SHAPES), and for bricks which kind (BRICK_KINDS)
    # and a leaning brick's lean in degrees from upright: positive leans right,
    # negative left, None for the 30 it starts at.  A rectangle wall never
    # reads the last two.
    shape: str = "rectangle"
    brick_kind: str = "level"
    brick_angle_deg: float | None = None
    # The flat a triangle's tips or a diamond's top and bottom points are
    # cut to, fired; None for the least that prints, four coils (requested
    # 2026-12-07: blunt diamonds, triangles with flat tips).
    point_flat_mm: float | None = None
    # For diamonds, which kind (DIAMOND_KINDS); every other shape never reads it.
    diamond_kind: str = "tall"
    # Tile sizes (TILE_SIZES), the point the biggest tiles grow around and
    # how far out the smallest start, as shares of the wall (across, up, and
    # the ring's reach as a share of the wall's width), and how many sizes,
    # 1 to 4, or None for the most that print.  Read only for tiles in steps
    # with a point placed: every other wall is built as before.
    tile_sizes: str = "same"
    grow_point: tuple[float, float, float] | None = None
    sizes: int | None = None
    # The wall's outline (OUTLINES).  A drawn one's points are (across, up)
    # pairs, fired mm from the wall's bottom left, and the line between them
    # is straight or smoothly curved.  Read only for a drawn outline.
    outline: str = "rectangle"
    outline_points: tuple[tuple[float, float], ...] | None = None
    outline_smooth: bool = False
    # Tiles that change size smoothly (requested 2026-12-07): the smallest
    # tile's width, fired, or None for half the biggest.  Read only then.
    smallest_mm: float | None = None


@dataclass(frozen=True)
class Tile:
    """One tile of a shaped wall: its name, row and column counted along its row,
    its outline on the wall (printed mm from the wall's bottom left, counter-
    clockwise), the edge it stands on to print, and whether it is a part tile
    cut at the wall's side."""

    name: str
    row: int
    column: int
    outline: tuple[tuple[float, float], ...]
    edge: str
    part: bool = False
    # On a wall of tiles in steps, how many times the tile was split from a
    # tile of the big grid: 0 for a whole one.
    size: int = 0
    # A piece the wall's outline cut: the outline of the whole tile it was
    # cut from, whose groove it keeps when it holds it.  None for a tile the
    # outline did not cut (clayline.wall_outlines).
    cut_from: tuple[tuple[float, float], ...] | None = None
    # On a wall whose tiles change size smoothly, the turn from the print to
    # the wall, in degrees: the way the layers run on the wall, counter-
    # clockwise from its right, so the left edge is 90, the bottom 180, the
    # right 270 and the top 0 (docs/plan-shaped-tiles.md, section 5).  None
    # on every other wall, whose tiles stand on ``edge`` as a quarter turn.
    angle: float | None = None

    @property
    def box(self) -> tuple[float, float, float, float]:
        """Its left, bottom, width and height on the wall."""

        us = [point[0] for point in self.outline]
        vs = [point[1] for point in self.outline]
        return min(us), min(vs), max(us) - min(us), max(vs) - min(vs)


@dataclass(frozen=True, eq=False)
class WallPlan:
    """A job worked out in printed millimetres, with what stops it, if anything.

    ``job`` is the job as it is built.  A hanger that does not fit the tiles
    is left off and they are made flat: ``design_asked`` keeps the design that
    was chosen and ``warnings`` say why it was left off.  ``hanger_needs`` is
    what the cleat or ledge asked for needs from the tiles, printed: the least
    tile height, the least tile depth and the thinnest rail it can bear on.
    None when Flat or the one-line tile was asked for.

    The sizes are the wall's as it hangs.  ``back`` is the tile's back as the
    tile is built, standing on the edge the job chose (:func:`print_frame`).
    """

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
    warnings: tuple[str, ...] = ()
    design_asked: str = ""
    hanger_needs: tuple[float, float, float] | None = None
    # A shaped wall's tiles (clayline.shaped_tiles).  Empty for rectangles,
    # which keep their grid.
    tiles: tuple[Tile, ...] = ()
    # A whole tile's width and height on the wall, printed, for a shaped wall.
    whole: tuple[float, float] | None = None
    # On a cleat or ledge wall of tiles in steps, each size's own back and rail
    # seat, the biggest first, as a wall of only that size would have them;
    # None for a size too short for the hanger, which has a flat back
    # (requested 2026-12-07: each tile hangs on a short rail of its own).
    # Empty on every other wall, whose tiles share ``back`` and ``rail_seat``.
    backs: tuple[FloatArray | None, ...] = ()
    rail_seats: tuple[float | None, ...] = ()
    # The wall's outline, printed, counter-clockwise; None for the rectangle.
    # The tiles whose pieces it left out, and those joined to a neighbour.
    outline: FloatArray | None = None
    left_out: tuple[str, ...] = ()
    joined: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.problems

    @property
    def one_line(self) -> bool:
        return self.job.design == "line"

    @property
    def bracket_printed(self) -> float | None:
        """How far a one-line tile's brackets run back behind its face, printed;
        None for any tile without them."""

        if not (self.one_line and self.job.brackets):
            return None
        return self.job.bracket_mm * self.grow

    @property
    def print_size(self) -> tuple[float, float]:
        """A tile's length along each layer and its height up the print, printed."""

        if self.job.stand_on in ("bottom", "top"):
            return self.tile_w, self.tile_h
        return self.tile_h, self.tile_w

    def fired(self, printed_mm: float) -> float:
        # Growing a size and shrinking it back leaves it a hair off, and a tile
        # exactly 123.5 mm wide must read the same whatever shrinkage is typed.
        return round(float(printed_mm) / self.grow, 9)

    def tile_left(self, column: int) -> float:
        return column * self.pitch_u

    def tile_bottom(self, row: int) -> float:
        return row * self.pitch_v

    def tile_at(self, row: int, column: int) -> Tile:
        """A shaped wall's tile at ``row`` and ``column``, counted along its row."""

        for tile in self.tiles:
            if tile.row == row and tile.column == column:
                return tile
        raise ValueError("That tile is not on this wall.")

    def tile_name(self, row: int, column: int) -> str:
        if self.tiles:
            return self.tile_at(row, column).name
        digits = max(2, len(str(max(self.job.rows, self.job.columns))))
        return f"r{row + 1:0{digits}d}c{column + 1:0{digits}d}"


@dataclass(frozen=True, eq=False)
class TileMesh:
    """One tile as its file will hold it, standing on the edge it prints on."""

    row: int
    column: int
    name: str
    vertices: FloatArray
    faces: np.ndarray
    facts: dict[str, Any]
    # Where the tile sits on its wall, as its file says it
    # (clayline.wall_pattern.frame_note).
    note: str = ""
    # The edge of the tile, as it hangs, that stands on the bed.
    edge: str = "left"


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
    # The model's own footprint on its back, for a wall that follows it
    # (requested 2026-12-07); None when it is the model's box.
    from clayline.wall_outlines import footprint

    facts["footprint"] = footprint(covered)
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


def _and(words: Sequence[str]) -> str:
    """Words said as a list: "a", "a and b", "a, b and c"."""

    if len(words) < 2:
        return "".join(words)
    return ", ".join(words[:-1]) + " and " + words[-1]


def _turned(back: _Back, height: float) -> _Back:
    """A back read the other way up a tile ``height`` tall: a tile standing on
    its right edge is built from its top edge down."""

    turned = back.points[::-1].copy()
    turned[:, 0] = height - turned[:, 0]
    return replace(back, points=turned)


def step_heights(pitch_v: float, joint: float, tiles: Sequence[Tile]) -> list[float]:
    """Each size's height on a wall of tiles in steps, printed, the biggest
    first: split once, a tile is half as tall, less the gap kept between."""

    deepest = max((tile.size for tile in tiles), default=0)
    return [pitch_v / 2.0**size - joint for size in range(deepest + 1)]


def back_for(plan: WallPlan, tile: Tile) -> FloatArray | None:
    """The back a cleat or ledge tile is built with, as it stands to print;
    None for a tile with a plain straight back, half a coil out.

    A tile in steps has its own size's back, or a straight one where its size
    is too short for the hanger; every other hanger tile shares the plan's."""

    if plan.one_line or plan.job.design not in HANGERS:
        return None
    if plan.backs:
        return plan.backs[tile.size]
    return plan.back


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


@dataclass(frozen=True)
class _Back:
    """A tile's back, printed: the coil's middle up it, bottom corner to top
    corner; how deep it is cut into the tile; the depth a tile is given when
    none is typed; and how far up the tile its rail's top edge sits."""

    points: FloatArray
    depth: float
    body: float
    seat: float | None = None


@dataclass(frozen=True)
class _Hook:
    """A hanger's sizes, printed, worked out from its rail and the coil width.

    ``groove`` is how deep the groove is cut into the tile's back and
    ``opening`` how tall it is; ``thinnest`` the thinnest rail a cleat's
    sloped hook bears on (none for a ledge); ``notch`` whether the back has a
    square notch instead, as a ledge has and as a cleat has on a rail too thin
    for its hook; and ``need`` the least tile height that holds the groove
    with a coil of clay below and above it.  ``top`` and
    ``lip`` are the bands of clay a tile tall enough gets above and below the
    groove; a shorter tile keeps its hanger with thinner bands, down to a coil
    each (requested 2026-12-07: a tile a millimetre short kept no cleat).  The
    rest are the parts the back is drawn from.
    """

    thickness: float
    rail: float
    slack: float
    groove: float
    top: float
    lip: float
    tip: float
    thinnest: float
    need: float
    opening: float
    notch: bool


def _hook(job: TileJob, grow: float) -> _Hook:
    """What a cleat or a ledge on this rail asks of its tiles, printed.

    The tile maker reads its sizes here, and so does the line on the page that
    says what the hanger needs (requested 2026-12-06), so the two always agree.
    """

    coil = job.coil_mm
    thickness = job.rail_thickness_mm * grow
    rail = job.rail_height_mm * grow
    slack = job.rail_clearance_mm * grow
    top = 2.5 * coil
    lip = 2.0 * coil
    tip = 2.0 * coil
    # A cleat's sloped face starts where its blunt tip ends, so the rail bears
    # on it only by what it is thicker than the tip.  The room left around the
    # rail is no part of that.
    thinnest = tip + 0.5 * coil if job.design == "cleat" else 0.0
    notch = job.design != "cleat" or thickness < thinnest - 1e-9
    if notch:
        # A square notch whose flat top rests on the rail's top edge: a
        # ledge's, and a cleat's on a rail too thin for its sloped hook, so a
        # cleat is never left off for its rail (requested 2026-12-07).  It is
        # cut at least a coil deep and a coil tall, so the coil can turn into
        # it and out again however small the rail; room over the rail does no
        # harm, as the tile hangs by the notch's top.
        groove = max(thickness + slack, coil)
        opening = max(rail + slack, coil)
        need = coil + opening + coil
    else:
        groove = thickness + slack
        opening = rail + slack
        need = coil + opening + (groove - tip) + coil
    return _Hook(thickness, rail, slack, groove, top, lip, tip, thinnest, need, opening, notch)


# The least a groove's lip and the band above it are laid past one coil,
# printed: a hair, far finer than any coil, so the coil's run down to the wall
# and its run back out are never one line (:func:`_hanger`).
_FOLD_MM = 0.01


def _hanger(job: TileJob, tile_h: float, grow: float) -> tuple[_Back | None, str]:
    """The back that hangs a tile ``tile_h`` tall on its rail, or why it does not fit.

    Every length is printed.  A cleat's groove hooks over a rail whose top
    edge is cut at 45 degrees; a ledge's square notch sits on a plain strip
    with square edges, and so does a cleat's on a rail too thin for its hook.
    Both have a lip below the groove, so the tile's foot stands on the wall,
    and a band of clay above it.  Answers with the back
    and no words, or with no back and a sentence for the page that says what
    keeps the hanger.
    """

    design = job.design
    coil = job.coil_mm
    half = coil / 2.0
    hook = _hook(job, grow)
    thickness = hook.thickness
    groove = hook.groove
    top = hook.top
    tip = hook.tip
    need = hook.need
    if tile_h < need - 1e-9:
        return None, (
            f"A {design} on this rail needs tiles at least {_least(need / grow)} mm tall, and "
            f"these are {_short(tile_h / grow)} mm, so they are flat for now. Fewer rows or "
            f"a shorter rail brings the {design} back."
        )
    height = max(tile_h, need)
    # The band above the groove gives way first to a tile short of the full
    # bands, down to a coil, and the lip below takes what is left.
    full = need - 2.0 * coil + hook.lip + top
    opening = hook.opening
    if height < full - 1e-9:
        spare = height - need
        # A lip or a band exactly a coil long would lay the coil's run down to
        # the wall and its run back out into the groove on one line, which
        # cannot be drawn.  A tile exactly as tall as its hanger needs takes
        # the hair they need from the room round the rail instead (requested
        # 2026-12-07: such a tile planned but could not be drawn).
        short = max(0.0, _FOLD_MM - spare)
        opening -= short
        spare += short
        top = coil + spare * (top - coil) / (top - coil + hook.lip - coil)
    body = groove + 3.0 * coil
    if not hook.notch:
        hook_top = height - top
        tip_at = hook_top - (groove - tip)
        groove_bottom = tip_at - opening
        points = _cleat_back(height, half, groove, tip, hook_top, groove_bottom)
        return _Back(points, depth=groove, body=body, seat=tip_at + (thickness - tip)), ""
    hook_bottom = height - top
    groove_bottom = hook_bottom - opening
    points = _ledge_back(height, half, groove, hook_bottom, groove_bottom)
    # The notch's top rests on the strip's top edge.
    return _Back(points, depth=groove, body=body, seat=hook_bottom), ""


def plan_wall(relief: Relief, job: TileJob) -> WallPlan:
    """Work a job out in printed millimetres and say what, if anything, stops it.

    Wide diamonds with a cleat or a ledge whose flat at the points is left to
    Clayline get the flat their groove needs, so the hanger chosen is the one
    built (requested 2026-12-07).  When the wall has no room for that flat, or
    the hanger is left off for a reason of its own, the tiles are the ones a
    flat tile has, and the warning says why.
    """

    from clayline.shaped_hangers import flat_for_hanger

    longer = flat_for_hanger(job)
    if longer is None:
        return _plan_wall(relief, job)
    hung = _plan_wall(relief, longer)
    if hung.ok and hung.job.design == job.design:
        return hung
    plain = _plan_wall(relief, job)
    if hung.ok and plain.job.design != job.design and hung.warnings and plain.warnings:
        # Left off for its own reason, such as a thin rail or a shallow tile:
        # that reason, not the flat's.  A hanger left off is said in a plan's
        # first warning (_plan_wall).
        plain = replace(plain, warnings=(hung.warnings[0], *plain.warnings[1:]))
    return plain


def _plan_wall(relief: Relief, job: TileJob) -> WallPlan:
    """:func:`plan_wall` for the job exactly as it is asked."""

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
    if job.stand_on not in EDGES:
        raise ValueError(f"unknown edge {job.stand_on!r}; use one of {', '.join(EDGES)}")
    if job.shape not in SHAPES:
        raise ValueError(f"unknown tile shape {job.shape!r}; use one of {', '.join(SHAPES)}")
    if job.tile_sizes not in TILE_SIZES:
        raise ValueError(
            f"unknown tile sizes {job.tile_sizes!r}; use one of {', '.join(TILE_SIZES)}"
        )
    if job.outline not in OUTLINES:
        raise ValueError(f"unknown outline {job.outline!r}; use one of {', '.join(OUTLINES)}")
    if job.shape == "triangle" and job.stand_on != "bottom":
        # Each triangle stands on its own long side; the wall reads as standing on its bottom edge.
        job = replace(job, stand_on="bottom")
    if (
        job.design == "line"
        and job.brackets
        and not (math.isfinite(job.bracket_mm) and job.bracket_mm > 0.0)
    ):
        raise ValueError("A bracket must be longer than zero.")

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
    # Standing on its left or right edge a tile's layers run up it and stack
    # across it; on its bottom or top edge they run across it and stack up it.
    upright = job.stand_on in ("bottom", "top")
    length, rise = (tile_w, tile_h) if upright else (tile_h, tile_w)
    shaped = None
    graded = is_graded(job)
    smooth = is_smooth(job)
    if smooth:
        from clayline.smooth_tiles import plan_smooth

        shaped = plan_smooth(
            job,
            wall_w=wall_w,
            wall_h=wall_h,
            pitch_u=pitch_u,
            pitch_v=pitch_v,
            joint=joint,
            grow=grow,
        )
        # The printer's size is checked on the longest tile as it stands.
        length, rise = shaped.length, shaped.rise
        problems.extend(shaped.problems)
    elif graded:
        from clayline.graded_tiles import plan_graded

        shaped = plan_graded(
            job,
            wall_w=wall_w,
            wall_h=wall_h,
            pitch_u=pitch_u,
            pitch_v=pitch_v,
            joint=joint,
            grow=grow,
        )
        # The printer's size is checked on the biggest tile, a whole one.
        length, rise = shaped.length, shaped.rise
        problems.extend(shaped.problems)
    elif job.shape != "rectangle":
        from clayline.shaped_tiles import plan_shaped

        shaped = plan_shaped(
            job,
            wall_w=wall_w,
            wall_h=wall_h,
            pitch_u=pitch_u,
            pitch_v=pitch_v,
            joint=joint,
            tile_w=tile_w,
            tile_h=tile_h,
            grow=grow,
        )
        # The printer's size is checked on the longest tile as it stands.
        length, rise = shaped.length, shaped.rise
        problems.extend(shaped.problems)
    elif job.outline != "rectangle":
        # A wall of rectangles cut by an outline is a list of tiles, the grid's
        # own, so each can be cut (requested 2026-12-07).
        from clayline.shaped_tiles import ShapedPlan
        from clayline.wall_outlines import grid_tiles

        shaped = ShapedPlan(
            tiles=grid_tiles(job, pitch_u, pitch_v, tile_w, tile_h),
            problems=(),
            warnings=(),
            length=length,
            rise=rise,
            whole=(tile_w, tile_h),
            flat_only=False,
        )
    # The edge is checked first: a hanger standing on an edge it cannot print
    # on is refused for that alone, never also made flat with a warning
    # (requested 2026-12-07).
    edge_refused = job.design in HANGERS and job.stand_on not in HANGER_EDGES
    if shaped is not None and shaped.flat_only and job.design in HANGERS:
        # The shape's own sentence says so; the hanger is never worked out.
        edge_refused = True
    elif edge_refused:
        problems.append(
            f"A {job.design} tile prints standing on its left or right edge, so its groove "
            "runs along the layers. Stand it on its left or right edge, or choose the flat tile."
        )

    if job.relief_depth_mm is not None:
        relief_depth = max(0.0, job.relief_depth_mm) * grow
    elif relief.depth_per_width is not None:
        relief_depth = relief.depth_per_width * wall_w
    else:
        relief_depth = PICTURE_DEPTH_COILS * coil

    # A weave's troughs and an image's dark parts press the face in towards the
    # wall.  The tile is that much deeper, so none of them reaches its back.
    swing_in = max(0.0, job.swing_in_mm)
    swing_out = max(0.0, job.swing_out_mm)
    typed_body = None if job.body_depth_mm is None else job.body_depth_mm * grow
    # The least depth of a tile with a flat back: two coils, and the swing.
    flat_least = 2.0 * coil + swing_in

    # A hanger that does not fit these tiles is left off and the tiles are
    # made flat, with a warning that says what keeps it (requested 2026-12-06:
    # build without it rather than refuse the wall).
    design_asked = job.design
    warnings: list[str] = []
    backs: tuple[FloatArray | None, ...] = ()
    rail_seats: tuple[float | None, ...] = ()
    # What the hanger asked for needs from the tiles: the least tile height
    # and the least tile depth, printed.  Worked out before a hanger that does
    # not fit is left off, so the page can say what it would take.
    hanger_needs: tuple[float, float, float] | None = None
    # On a wall cut by an outline, the line naming the tiles in steps too
    # short for the hanger, said once the cut tiles are known.
    graded_flat_later: Callable[[Sequence[Tile]], str] | None = None
    if job.design in HANGERS:
        hook = _hook(job, grow)
        # The thinnest rail is the wood's own size, never grown for shrinkage
        # (requested 2026-12-07): wall_facts gives it back as typed.
        hanger_needs = (hook.need, hook.groove + flat_least, hook.thinnest)
    back: _Back | None = None
    # Too short along its layers, a tile has no room for the coil to turn.
    too_short = (
        f"These tiles are {_short(tile_w / grow)} mm wide, too small to print "
        f"with a {coil:g} mm coil. Use fewer tiles across."
        if upright
        else f"These tiles are {_short(tile_h / grow)} mm tall, too small to print "
        f"with a {coil:g} mm coil. Use fewer rows."
    )
    if job.design == "line":
        # One line of clay on each layer, with nothing behind it: the front of
        # the clay stands one coil out from the wall where the relief is at
        # its lowest, and as far again as the Weaves and Images press it in,
        # so the back of the line never goes behind the wall.
        back = _Back(np.zeros((0, 2), dtype=np.float64), depth=0.0, body=coil)
        if length < 4.0 * coil - 1e-9:
            problems.append(too_short)
    elif job.design in HANGERS and not edge_refused:
        notes: tuple[str, ...] = ()
        from clayline.shaped_hangers import shaped_hanger, takes_hanger

        if smooth and shaped is not None:
            # Tiles that change size smoothly each stand at their own angle:
            # those on an upright edge hang on a short rail of their own and
            # the rest are flat (requested 2026-12-07; docs/plan-shaped-tiles.md,
            # section 9.3).
            from clayline.shaped_hangers import smooth_hanger

            back, why, notes = smooth_hanger(job, shaped, grow, tile_h)
        elif shaped is not None and takes_hanger(job):
            # Hung by the band every layer of a hexagon, fish scale or wide
            # diamond shares (requested 2026-12-07).

            back, why, tall, notes = shaped_hanger(job, shaped, grow)
            hanger_needs = (tall, hook.groove + flat_least, hook.thinnest)
        else:
            back, why = _hanger(job, tile_h, grow)
        if back is not None and typed_body is not None:
            least = back.depth + flat_least
            # A depth too shallow for the hanger, where a flat tile is fine.
            # One too shallow for a flat tile too stays a problem below.
            if flat_least - 1e-9 <= typed_body < least - 1e-9:
                back = None
                why = (
                    f"A {job.design} needs a tile depth of at least "
                    f"{_least(least / grow)} mm"
                    + (" with these Weaves and Images" if swing_in > 0.0 else "")
                    + f", so these tiles are flat for now. Deeper tiles bring the "
                    f"{job.design} back."
                )
        if back is not None and job.outline == "rectangle":
            # A wall cut by an outline names its part tiles too short for the
            # groove once they are cut (below).
            warnings.extend(notes)
        if back is None:
            warnings.append(why)
            job = replace(job, design="flat")
        elif graded and shaped is not None:
            # Tiles in steps each hang on a short rail of their own, as wide as
            # the tile and at its own height (requested 2026-12-07).  Each
            # size gets the back a wall of only that size would have; a size
            # too short for the hanger keeps that wall's rule and is flat,
            # said once for all of them.  The biggest is the wall's own back.
            heights = step_heights(pitch_v, joint, shaped.tiles)
            sized = [back] + [_hanger(job, height, grow)[0] for height in heights[1:]]
            short = [size for size, own in enumerate(sized) if own is None]
            if short:
                tall = _and([_short(heights[size] / grow) for size in short])
                need = _hook(job, grow).need
                design = job.design

                def graded_flat(tiles: Sequence[Tile]) -> str:
                    count = sum(1 for tile in tiles if tile.size in short)
                    return (
                        f"A {design} on this rail needs tiles at least {_least(need / grow)} mm "
                        f"tall, so the {count:,} smaller tiles, {tall} mm tall, are flat for "
                        f"now. Fewer sizes, fewer rows or a shorter rail brings the {design} "
                        "back on them."
                    )

                if job.outline == "rectangle":
                    warnings.append(graded_flat(shaped.tiles))
                else:
                    # Counted once the outline has cut the tiles, so the
                    # count is of the tiles the wall has (requested 2026-12-07).
                    graded_flat_later = graded_flat
            if job.stand_on == "right":
                sized = [
                    None if own is None else _turned(own, height)
                    for own, height in zip(sized, heights, strict=True)
                ]
            back = sized[0]
            backs = tuple(None if own is None else own.points for own in sized)
            rail_seats = tuple(None if own is None else own.seat for own in sized)
        elif job.stand_on == "right":
            # Standing on its right edge a tile is built from its top edge
            # down: the back is the same back, read the other way up it.
            back = _turned(back, tile_h)
    if back is None:
        back = _Back(
            np.array([(half, half), (max(length, 2.0 * coil) - half, half)], dtype=np.float64),
            depth=0.0,
            body=4.0 * coil,
        )
        if length < 4.0 * coil - 1e-9:
            problems.append(too_short)
    rail_seat = back.seat
    own_body = back.body + swing_in
    least_body = back.depth + flat_least
    if typed_body is None or job.design == "line":
        # A one-line tile has no depth of its own to type.
        body = own_body
    else:
        body = typed_body
        if body < least_body - 1e-9:
            problems.append(
                f"With these Weaves and Images a tile needs a depth of at least "
                f"{_least(least_body / grow)} mm."
                if swing_in > 0.0
                else f"This tile design needs a depth of at least {_least(least_body / grow)} mm."
            )
            body = least_body
    # The least the middle of the face's coil comes out from the wall.  A
    # one-line tile's is half a coil, and as far again as the Weaves and
    # Images press its line in.
    floor = half + swing_in if job.design == "line" else back.depth + half + coil

    if rise < 4.0 * job.layer_mm - 1e-9:
        problems.append(
            f"These tiles are {_short(tile_h / grow)} mm tall, too small to print. Use fewer rows."
            if upright
            else f"These tiles are {_short(tile_w / grow)} mm wide, too small to print. "
            "Use fewer tiles across."
        )

    from clayline.profiles import load_profile

    bounds = load_profile(job.profile).work_bounds
    bed_x = bounds.max_x - bounds.min_x
    bed_y = bounds.max_y - bounds.min_y
    if rise > bounds.max_z + 1e-6:
        problems.append(
            f"A tile prints standing {_over(rise)} mm tall, more than this printer's "
            f"{bounds.max_z:.0f} mm. " + ("Use more rows." if upright else "Use more tiles across.")
        )
    if length > bed_x - BED_MARGIN_MM + 1e-6:
        problems.append(
            f"A tile is {_over(length)} mm long on the bed. Keep every tile at least an inch "
            f"(25.4 mm) shorter than this printer's {bed_x:.0f} mm bed. "
            + ("Use more tiles across." if upright else "Use more rows.")
        )
    # A one-line tile's brackets run back behind its face on the bed too.
    on_bed = body + relief_depth + swing_out
    if job.design == "line" and job.brackets:
        on_bed += job.bracket_mm * grow
    if on_bed > bed_y - BED_MARGIN_MM + 1e-6:
        problems.append(
            f"A tile is {_over(on_bed)} mm deep on the bed. Keep it at least an inch "
            f"(25.4 mm) shorter than this printer's {bed_y:.0f} mm. "
            + (
                "Make the relief shallower or the brackets shorter."
                if job.design == "line" and job.brackets
                else "Make the relief shallower."
            )
        )

    outline = None
    left_out: tuple[str, ...] = ()
    joined: tuple[str, ...] = ()
    if job.outline != "rectangle" and shaped is not None:
        # Every tile cut by the wall's outline, once the whole tiles are known
        # to print and their hanger is worked out (docs/plan-wall-outlines.md).
        from clayline import wall_outlines

        outline, why = wall_outlines.outline_points(relief, job, wall_w, wall_h, grow)
        if why is not None:
            problems.append(why)
        elif not problems:
            cut = wall_outlines.cut_wall(
                job,
                shaped.tiles,
                outline,
                joint=joint,
                grow=grow,
                bed=(bed_x - BED_MARGIN_MM, bounds.max_z),
            )
            problems.extend(cut.problems)
            sizes_backs = backs

            def own_back(size: int) -> FloatArray | None:
                return sizes_backs[size] if sizes_backs else back.points

            note = (
                wall_outlines.flat_note(
                    job,
                    cut.tiles,
                    lambda tile: wall_outlines.keeps_groove(job, tile, own_back, grow),
                )
                if job.design in HANGERS
                else ""
            )
            if graded_flat_later is not None and any(
                tile.size and own_back(tile.size) is None for tile in cut.tiles
            ):
                warnings.append(graded_flat_later(cut.tiles))
            warnings.extend(cut.warnings)
            if note:
                warnings.append(note)
            shaped = replace(shaped, tiles=cut.tiles)
            left_out, joined = cut.left_out, cut.joined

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
        back=back.points,
        rail_seat=rail_seat,
        heights=heights,
        problems=tuple(problems),
        warnings=tuple(warnings) + (shaped.warnings if shaped is not None else ()),
        design_asked=design_asked,
        hanger_needs=hanger_needs,
        tiles=shaped.tiles if shaped is not None and not problems else (),
        whole=shaped.whole if shaped is not None else None,
        backs=backs,
        rail_seats=rail_seats,
        outline=outline,
        left_out=left_out,
        joined=joined,
    )


def wall_tiles(plan: WallPlan) -> tuple[Tile, ...]:
    """Every tile of a wall, bottom row first, each row from the left.

    A shaped wall's own list; for rectangles, the grid's tiles drawn the same
    way, so a caller can read any wall's outlines (requested 2026-12-07).
    """

    if plan.tiles:
        return plan.tiles
    tiles = []
    for row in range(plan.job.rows):
        for column in range(plan.job.columns):
            left, bottom = plan.tile_left(column), plan.tile_bottom(row)
            right, top = left + plan.tile_w, bottom + plan.tile_h
            tiles.append(
                Tile(
                    plan.tile_name(row, column),
                    row,
                    column,
                    ((left, bottom), (right, bottom), (right, top), (left, top)),
                    plan.job.stand_on,
                )
            )
    return tuple(tiles)


def print_frame(plan: WallPlan) -> WallPlan:
    """The wall turned so that the edge each tile stands on is every tile's left edge.

    A tile is built standing on its left edge (X up the tile, Z across the
    wall).  Turning the whole wall a quarter, half or three quarters of a turn
    first lets a tile standing on any other edge be built the same way: its
    relief leans as it prints and its layers run the way the turned wall's
    do.  Never a mirror image.  For the left edge this is the plan itself.

    Places on the turned wall from places on the wall as it hangs (``u`` from
    its left edge, ``v`` up from its bottom, ``W`` and ``H`` its size):
    right edge ``(W - u, H - v)``, bottom ``(v, W - u)``, top ``(H - v, u)``.
    """

    edge = plan.job.stand_on
    if edge == "left":
        return plan
    job = plan.job
    if edge == "right":
        return replace(
            plan,
            job=replace(job, stand_on="left"),
            heights=plan.heights[::-1, ::-1],
            problems=(),
        )
    heights = plan.heights.T[::-1] if edge == "bottom" else plan.heights.T[:, ::-1]
    return replace(
        plan,
        job=replace(job, columns=job.rows, rows=job.columns, stand_on="left"),
        wall_w=plan.wall_h,
        wall_h=plan.wall_w,
        pitch_u=plan.pitch_v,
        pitch_v=plan.pitch_u,
        tile_w=plan.tile_h,
        tile_h=plan.tile_w,
        heights=heights,
        problems=(),
    )


def _turned_place(plan: WallPlan, row: int, column: int) -> tuple[int, int]:
    """Where tile (``row``, ``column``) of a wall sits on :func:`print_frame`'s wall."""

    rows, columns = plan.job.rows, plan.job.columns
    edge = plan.job.stand_on
    if edge == "right":
        return rows - 1 - row, columns - 1 - column
    if edge == "bottom":
        return columns - 1 - column, row
    if edge == "top":
        return column, rows - 1 - row
    return row, column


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


def _ledge_back(
    tile_h: float, half: float, groove: float, hook_bottom: float, groove_bottom: float
) -> FloatArray:
    """The middle of the coil up a ledge tile's back, bottom corner to top corner.

    As :func:`_cleat_back`, with the hook's face square instead of sloped: a
    lip at the bottom, then a notch ``groove`` deep from ``groove_bottom`` up
    to ``hook_bottom``, whose flat top rests on the top edge of a plain strip,
    then the wall plane again to the top.  The coil turns round both inside
    corners of the notch on its own radius, so its outside meets them
    exactly.  ``groove`` must be more than ``half``.
    """

    points: list[tuple[float, float]] = [(half, half), (groove_bottom - half, half)]
    points += _arc((groove_bottom, groove), half, 180.0, 90.0)
    points += _arc((hook_bottom, groove), half, 90.0, 0.0)
    points.append((hook_bottom + half, half))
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
# How far past the lean a one-line tile's Weaves and Images may carry its line
# before the potter is told: the slicer's own rounding, and no more.
_LEAN_SLACK_MM = 0.05


def lean_warning(plan: WallPlan, overstep_printed: float) -> str | None:
    """The sentence that tells the potter a one-line tile's Weaves and Images step
    its line past the lean, or None when they do not (:func:`lean_overstep`)."""

    if not plan.one_line or overstep_printed <= _LEAN_SLACK_MM:
        return None
    # Rounded up to the tenth, so a step past the lean never reads as none.
    tenths = math.ceil(plan.fired(overstep_printed) * 10.0 - 1e-6) / 10.0
    return (
        f"These Weaves and Images move each tile's line up to {tenths:g} mm further to the "
        "side from one layer to the next than Most a layer may lean allows, so some of the "
        "line may be laid with little under it. Make them shallower, or their waves longer."
    )


def line_break_warning(plan: WallPlan, breaks: int) -> str | None:
    """The sentence that tells the potter a one-line tile's line breaks between
    layers, or None when it is not known to (:func:`wall_look`'s ``line_breaks``).

    Each layer of a one-line tile carries on from where the layer below
    ended.  Where the Weaves and Images move the line's end more than a coil
    from one layer to the next it starts again instead (requested 2026-12-07).
    How many layers is for each tile's print file to say: the picture reads
    an Image half a layer from where the print lays it.
    """

    if not plan.one_line or breaks <= 0:
        return None
    one = plan.job.rows * plan.job.columns == 1
    return (
        "In places the line's end moves too far from one layer to the next to carry on, so "
        + ("the tile prints" if one else "the tiles print")
        + " as separate lines there. Turn Brackets to wire off on, or choose a gentler Weave "
        "or Image, to keep " + ("it" if one else "each") + " one line."
    )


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
    """One tile's mesh, standing on the edge its job chose: X along each layer, Y out
    from the wall, Z up the print.

    On its left edge, the one every tile stood on before, X runs up the tile and
    Z along the wall.  A one-line tile is an open sheet, the middle of its one
    coil, with its brackets if it has them (:func:`_line_sheet`).
    """

    if plan.problems:
        raise ValueError(plan.problems[0])
    if plan.tiles:
        from clayline.shaped_tiles import build_piece

        return build_piece(plan, plan.tile_at(row, column))
    job = plan.job
    if not (0 <= row < job.rows and 0 <= column < job.columns):
        raise ValueError("That tile is not on this wall.")
    half = job.coil_mm / 2.0
    # Built as a tile on its left edge of the wall turned so that its own
    # edge is the left one.  For a tile on its left edge, the wall itself.
    frame = print_frame(plan)
    frame_row, frame_column = _turned_place(plan, row, column)

    levels = max(2, math.ceil(frame.tile_w / (0.47 * job.layer_mm))) + 1
    dz = frame.tile_w / (levels - 1)
    reach = _LEAN_MARGIN * job.lean_coils * job.coil_mm * dz / job.layer_mm
    up, designed, eased = _band(
        frame, frame_row, np.array([frame.tile_left(frame_column)]), np.arange(levels) * dz, reach
    )
    front = eased[:, 0, :]
    moved = float(np.abs(front - designed[:, 0, :]).max())
    from clayline.wall_pattern import WallTileFrame, frame_note

    note = frame_note(
        WallTileFrame(
            left=plan.tile_left(column),
            bottom=plan.tile_bottom(row),
            wall_w=plan.wall_w,
            wall_h=plan.wall_h,
            floor=plan.floor,
            coil=job.coil_mm,
            edge=job.stand_on,
            kind=("uline" if job.brackets else "line") if plan.one_line else "loop",
        )
    )
    if plan.one_line:
        vertices, faces = _line_sheet(plan, up, front, dz)
        return TileMesh(
            row=row,
            column=column,
            name=plan.tile_name(row, column),
            note=note,
            edge=job.stand_on,
            vertices=vertices.reshape(-1, 3),
            faces=faces,
            facts={
                # The tile as it hangs, its brackets wired off: one coil of clay
                # round the line its middle runs along.
                "size_printed": [
                    float(frame.tile_h),
                    float(front.max() - front.min() + job.coil_mm),
                    float(frame.tile_w),
                ],
                "eased_mm": moved,
                "deepest_printed": float(front.max() + half),
            },
        )

    back = frame.back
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

    return TileMesh(
        row=row,
        column=column,
        name=plan.tile_name(row, column),
        note=note,
        edge=job.stand_on,
        vertices=points,
        faces=faces,
        facts={
            "size_printed": [
                float(frame.tile_h),
                float(points[:, 1].max() + half),
                float(frame.tile_w),
            ],
            "eased_mm": moved,
            "deepest_printed": float(points[:, 1].max() + half),
        },
    )


def _line_sheet(
    plan: WallPlan, up: FloatArray, front: FloatArray, dz: float
) -> tuple[FloatArray, np.ndarray]:
    """A one-line tile's mesh: the middle of its one coil, as an open sheet.

    Mesh Mode runs the middle of the coil along the mesh, and a sheet open at
    both ends slices into one open line on every layer.  ``up`` are the
    places along a layer and ``front`` the coil's middle there, indexed
    [level, place]; levels are ``dz`` apart.  Each layer runs from the far end
    to the near one, so the sheet faces out from the wall.

    With brackets, the line turns at each end and runs straight back to one
    plane behind the tile: the face's point nearest the wall, less as far as
    the Weaves and Images can press the face in, less the bracket length.  So
    both brackets are flat upright walls with straight back edges, and
    neither is shorter than its length.  Answers the vertices, indexed
    [level, point, axis], and the triangles.
    """

    levels, count = front.shape
    bracket = plan.bracket_printed
    ring = count + (2 if bracket is not None else 0)
    vertices = np.empty((levels, ring, 3), dtype=np.float64)
    face = slice(1, -1) if bracket is not None else slice(None)
    vertices[:, face, 0] = up[::-1]
    vertices[:, face, 1] = front[:, ::-1]
    if bracket is not None:
        back = float(front.min()) - max(0.0, plan.job.swing_in_mm) - bracket
        vertices[:, 0, :2] = (up[-1], back)
        vertices[:, -1, :2] = (up[0], back)
    vertices[:, :, 2] = (np.arange(levels) * dz)[:, None]

    here = np.arange(ring - 1)
    base = (np.arange(levels - 1) * ring)[:, None]
    a = base + here
    b = base + here + 1
    c = base + ring + here + 1
    d = base + ring + here
    faces = np.concatenate(
        (np.stack((a, b, c), axis=2).reshape(-1, 3), np.stack((a, c, d), axis=2).reshape(-1, 3))
    ).astype(np.int64)
    return vertices, faces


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
        f"# millimetres, Z up: prints standing on its {tile.edge} edge",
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


# The three figures every print file's header gives (emit.py), as named here.
_PRINT_STATS = (
    ("volume_mm3", "; stats.body_volume_mm3="),
    ("wet_weight_g", "; stats.wet_weight_g="),
    ("print_seconds", "; stats.estimated_print_time_seconds="),
)
# The header is read no further than this.
_STATS_BYTES = 32 * 1024


def print_stats(gcode: Any) -> dict[str, float] | None:
    """A print file's clay and printing time, read from its header: ``volume_mm3``,
    ``wet_weight_g`` and ``print_seconds``, or None if any is missing.  Never
    raises, whatever it is handed (requested 2026-12-07)."""

    try:
        head = bytes(gcode[:_STATS_BYTES]).decode("utf-8", "replace")
        found: dict[str, float] = {}
        for line in head.splitlines():
            for key, start in _PRINT_STATS:
                if key not in found and line.startswith(start):
                    number = float(line[len(start) :].strip())
                    if math.isfinite(number) and number >= 0.0:
                        found[key] = number
        return found if len(found) == len(_PRINT_STATS) else None
    except Exception:
        return None


def clay_totals(per_tile: Mapping[str, Mapping[str, float]]) -> dict[str, Any] | None:
    """The clay and printing time of the tiles named, added up, and the heaviest
    tile (on a tie, the one named first).  None when no tile is named."""

    if not per_tile:
        return None
    heaviest: dict[str, Any] | None = None
    for name, stats in per_tile.items():
        if heaviest is None or stats["wet_weight_g"] > heaviest["wet_weight_g"]:
            heaviest = {"name": name, **{key: float(stats[key]) for key, _ in _PRINT_STATS}}
    return {
        "tiles": len(per_tile),
        **{key: float(sum(stats[key] for stats in per_tile.values())) for key, _ in _PRINT_STATS},
        "heaviest": heaviest,
    }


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
    the wall.  ``clay`` is the print files' clay and printing time added up
    (:func:`clay_totals`), or None when no print file gave them.
    """

    if file_type not in FILE_TYPES:
        raise ValueError(f"unknown file type {file_type!r}; use one of {', '.join(FILE_TYPES)}")
    if plan.problems:
        raise ValueError(plan.problems[0])
    target = Path(folder)
    target.mkdir(parents=True, exist_ok=True)
    job = plan.job
    title = plan.relief.name
    stem = file_stem(plan)
    written: list[dict[str, Any]] = []
    figures: dict[str, dict[str, float]] = {}
    places = (
        [(tile.row, tile.column) for tile in plan.tiles]
        if plan.tiles
        else [(row, column) for row in range(job.rows) for column in range(job.columns)]
    )
    total = len(places)
    for row, column in places:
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
                stats = print_stats(made[0])
                if stats is not None:
                    figures[tile.name] = stats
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
    clay = clay_totals(figures)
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
            clay=clay,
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
        "clay": clay,
    }


def _length(mm: float) -> str:
    """A length a potter reads either way: millimetres, then inches."""

    if mm >= 100.0:
        return f"{mm:,.0f} mm ({mm / 25.4:.1f} in)"
    return f"{mm:.1f} mm ({mm / 25.4:.2f} in)"


def pattern_room(plan: WallPlan) -> tuple[float | None, float | None, float | None]:
    """How far a wall's Weaves and Images may press its face in, push it out, and both.

    Printed millimetres, read from the same sums :func:`plan_wall` checks a
    tile's depth with (requested 2026-12-07: Amplitude's far end fills the
    tile).  With Tile depth typed, the face may go in until it meets the
    back's two coils and its hanger, and out until the tile is as deep as the
    printer's bed allows.  With Tile depth left to follow, or on a one-line
    tile, the tile grows with the swing, so the bed limits the two together.
    """

    from clayline.profiles import load_profile

    job = plan.job
    swing_in = max(0.0, job.swing_in_mm)
    bounds = load_profile(job.profile).work_bounds
    bed = bounds.max_y - bounds.min_y - BED_MARGIN_MM
    if job.design == "line" or job.body_depth_mm is None:
        brackets = job.bracket_mm * plan.grow if job.design == "line" and job.brackets else 0.0
        return None, None, max(0.0, bed - brackets - (plan.body - swing_in) - plan.relief_depth)
    # The back's two coils, and the hanger's groove while one is asked for.
    needs = plan.hanger_needs
    back = needs[1] - swing_in if needs is not None else 2.0 * job.coil_mm
    return (
        max(0.0, plan.body - back),
        max(0.0, bed - plan.body - plan.relief_depth),
        None,
    )


def wall_facts(plan: WallPlan) -> dict[str, Any]:
    """The sizes of a planned wall, fired and as printed, in millimetres."""

    job = plan.job
    deepest = plan.body + plan.relief_depth + max(0.0, job.swing_out_mm)
    facts: dict[str, Any] = {
        "tiles": len(plan.tiles) if plan.tiles else job.rows * job.columns,
        "columns": job.columns,
        "rows": job.rows,
        # The design built, and the one chosen: a hanger that does not fit is
        # left off, and ``warnings`` say why.
        "design": job.design,
        "design_asked": plan.design_asked or job.design,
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
        "layers": max(1, round(plan.print_size[1] / job.layer_mm)),
        "coil_mm": job.coil_mm,
        "layer_mm": job.layer_mm,
        "step_mm": job.lean_coils * job.coil_mm,
        "lean_degrees": math.degrees(math.atan(job.lean_coils * job.coil_mm / job.layer_mm)),
        "problems": list(plan.problems),
        "warnings": list(plan.warnings),
        # What the cleat or ledge chosen needs from the tiles, fired: the least
        # tile height and the least tile depth.  Said for the design asked, so
        # tiles made flat still say what would keep the hanger (requested
        # 2026-12-06).  None for a flat tile.
        "hanger_needs": (
            None
            if plan.hanger_needs is None
            else {
                "tile_height_fired": plan.fired(plan.hanger_needs[0]),
                "tile_depth_fired": plan.fired(plan.hanger_needs[1]),
                # The thinnest rail the hook can bear on, as the wood is cut:
                # a rail is never fired (requested 2026-12-07).
                "rail_thickness": plan.fired(plan.hanger_needs[2]),
            }
        ),
        # The edge of each tile, as it hangs, that stands on the bed to print.
        "stand_on": job.stand_on,
        # A one-line tile's brackets, wired off once it is firm.  None for
        # every other tile.
        "brackets": (
            {"on": bool(job.brackets), "length_fired": float(job.bracket_mm)}
            if plan.one_line
            else None
        ),
    }
    if plan.rail_seat is not None:
        pitch = plan.fired(plan.pitch_v)
        seat = plan.fired(plan.rail_seat)
        rail: dict[str, Any] = {
            "thickness": job.rail_thickness_mm,
            "height": job.rail_height_mm,
            "clearance": job.rail_clearance_mm,
        }
        if plan.backs:
            # Tiles in steps each hang on a short rail of their own
            # (requested 2026-12-07), so the list has every piece.
            rail["pieces"] = rail_pieces(plan)
        elif is_smooth(job) and plan.tiles:
            # So does each tile that changes size smoothly and stands on an
            # upright edge; the rest are flat, and the sheet counts them
            # (requested 2026-12-07).
            rail["pieces"] = rail_pieces(plan)
            rail["flat_tiles"] = len(plan.tiles) - len(rail["pieces"])
        else:
            rail["top_edges_fired"] = [row * pitch + seat for row in range(job.rows)]
        # A cleat tile is offered up with its rail in the groove, then
        # lowered: the tip of its hook, two coils thick, starts above the
        # rail's top edge and ends this far below it.  A ledge's square
        # notch goes straight on and is not lowered past the strip.
        rail["lift_fired"] = (
            max(0.0, job.rail_thickness_mm - plan.fired(2.0 * job.coil_mm))
            if job.design == "cleat"
            else 0.0
        )
        facts["rail"] = rail
    if job.shape != "rectangle":
        # Said for shaped walls only, so a wall of rectangles says what it said.
        facts["shape"] = job.shape
        facts["brick_kind"] = job.brick_kind
        facts["parts"] = sum(1 for tile in plan.tiles if tile.part)
        if plan.tiles:
            # The tallest tile as it stands, whatever its shape.
            from clayline.shaped_tiles import printed_rise

            tallest = max(printed_rise(plan, tile) for tile in plan.tiles)
            facts["layers"] = max(1, round(tallest / job.layer_mm))
        if plan.whole is not None:
            facts["tile_fired"] = [plan.fired(plan.whole[0]), plan.fired(plan.whole[1])]
            facts["tile_printed"] = [plan.whole[0], plan.whole[1]]
        if job.brick_kind == "leaning":
            from clayline.shaped_tiles import lean_of

            facts["lean_degrees_asked"] = lean_of(job)
        if job.shape in ("triangle", "diamond"):
            from clayline.triangle_tiles import point_flat

            facts["point_flat_fired"] = plan.fired(point_flat(job, plan.grow))
        if job.shape == "diamond":
            facts["diamond_kind"] = job.diamond_kind
        from clayline.shaped_hangers import flat_need, rail_tops, takes_hanger

        if "rail" in facts and plan.tiles and takes_hanger(job):
            # Each row's rail at its own band's top (requested 2026-12-07).
            # None for a row made flat all along: it needs no rail.
            facts["rail"]["top_edges_fired"] = [
                None if top is None else plan.fired(top) for top in rail_tops(plan)
            ]
        if facts["hanger_needs"] is not None and job.shape == "diamond" and takes_hanger(job):
            # A wide diamond's groove runs along its flat at the points, so
            # the page's line names the flat it needs (requested 2026-12-07).
            asked = replace(job, design=plan.design_asked or job.design)
            facts["hanger_needs"]["point_flat_fired"] = plan.fired(flat_need(asked, plan.grow))
    if job.outline != "rectangle":
        # Said for a wall cut by an outline only (requested 2026-12-07), so a
        # wall of the rectangle's outline says what it said.
        facts["outline"] = job.outline
        facts["parts"] = sum(1 for tile in plan.tiles if tile.part)
        facts["left_out"] = list(plan.left_out)
        facts["joined"] = list(plan.joined)
        if plan.tiles:
            from clayline.shaped_tiles import print_size

            tallest = max(print_size(tile.edge, tile.box)[1] for tile in plan.tiles)
            facts["layers"] = max(1, round(tallest / job.layer_mm))
        from clayline.shaped_hangers import takes_hanger

        if "rail" in facts and plan.tiles and not plan.backs and not takes_hanger(job):
            # A row whose every piece hangs without its groove needs no rail.
            from clayline.wall_outlines import keeps_groove

            hung = {
                tile.row
                for tile in plan.tiles
                if keeps_groove(job, tile, lambda _size: plan.back, plan.grow)
            }
            facts["rail"]["top_edges_fired"] = [
                top if row in hung else None
                for row, top in enumerate(facts["rail"]["top_edges_fired"])
            ]
    if is_graded(job):
        # Said for tiles in steps only (requested 2026-12-07), so every other
        # wall says what it said.  ``tile_fired`` stays the biggest tile.
        facts["tile_sizes"] = job.tile_sizes
        facts["grow_point"] = [float(value) for value in job.grow_point or ()]
        facts["sizes_asked"] = job.sizes
        # The most sizes whose smallest still prints: what Sizes follows.
        from clayline.graded_tiles import most_sizes

        facts["sizes_most"] = most_sizes(job, plan.pitch_u, plan.pitch_v, plan.joint)
        facts["sizes"] = graded_sizes(plan)
    if is_smooth(job):
        # Said for tiles that change size smoothly only (requested
        # 2026-12-07).  ``tile_fired`` stays the biggest tile asked for.
        from clayline.smooth_tiles import smooth_facts

        facts.update(smooth_facts(plan))
    return facts


def rail_pieces(plan: WallPlan) -> list[dict[str, Any]]:
    """Each short rail on a cleat or ledge wall of tiles in steps, or of tiles
    that change size smoothly, fired: one behind every tile that hangs, as
    long as the tile is wide and at its own height (requested 2026-12-07).
    The tile's name, where the rail's left end is from the wall's left edge,
    how long it is, and where its top edge is up from the wall's bottom edge;
    the bottom one first, each height from the left.  Empty on every other
    wall."""

    from clayline.shaped_hangers import own_rail_top

    smooth = is_smooth(plan.job)
    pieces = []
    for tile in plan.tiles:
        if tile.cut_from is not None:
            # A piece the wall's outline cut hangs on its whole tile's rail
            # only where it keeps that tile's groove (requested 2026-12-07).
            from clayline.wall_outlines import piece_groove

            if piece_groove(plan, tile) is None:
                continue
        left, bottom, width, _height = tile.box
        if tile.cut_from is not None:
            # A cut piece keeps its whole tile's groove where the whole tile
            # had it, so its rail is measured from the whole tile's bottom.
            bottom = min(v for _u, v in tile.cut_from)
        if smooth:
            top = own_rail_top(plan, tile)
        else:
            seat = plan.rail_seats[tile.size] if plan.rail_seats else None
            top = None if seat is None else bottom + seat
        if top is None:
            continue
        pieces.append(
            {
                "tile": tile.name,
                "left_fired": plan.fired(left),
                "width_fired": plan.fired(width),
                "top_edge_fired": plan.fired(top),
            }
        )
    pieces.sort(key=lambda piece: (round(piece["top_edge_fired"], 6), piece["left_fired"]))
    return pieces


def graded_sizes(plan: WallPlan) -> list[dict[str, Any]]:
    """Each size of tile on a wall in steps, biggest first: how many times it was
    split, how many tiles there are of it, and its size fired and as printed.
    On a cleat or ledge wall, also whether it hangs on rails of its own and how
    far up the tile each rail's top edge is, fired (None for a flat size).

    On a wall of level bricks, ``count`` holds the half bricks of that size
    too: ``halves`` says how many, and ``half_fired`` and ``half_printed`` their
    own size (requested 2026-12-07: each brick said at its own length)."""

    counts: dict[int, int] = {}
    halves: dict[int, int] = {}
    bricks = plan.job.shape == "brick"
    for tile in plan.tiles:
        counts[tile.size] = counts.get(tile.size, 0) + 1
        if bricks and tile.part:
            halves[tile.size] = halves.get(tile.size, 0) + 1
    sizes = []
    for level in sorted(counts):
        share = 2.0**level
        width = plan.pitch_u / share - plan.joint
        height = plan.pitch_v / share - plan.joint
        size: dict[str, Any] = {
            "splits": level,
            "count": counts[level],
            "tile_fired": [plan.fired(width), plan.fired(height)],
            "tile_printed": [width, height],
        }
        if bricks:
            half = plan.pitch_u / share / 2.0 - plan.joint
            size["halves"] = halves.get(level, 0)
            size["half_fired"] = [plan.fired(half), plan.fired(height)]
            size["half_printed"] = [half, height]
        if plan.rail_seats:
            seat = plan.rail_seats[level]
            size["hung"] = seat is not None
            size["rail_up_fired"] = None if seat is None else plan.fired(seat)
        sizes.append(size)
    return sizes


def _rail_rows(rail: Mapping[str, Any]) -> str:
    """The sheet's table of where the rails go: a row of tiles' rail a line, or
    on a wall of tiles in steps each tile's own short rail."""

    from html import escape

    if "pieces" in rail:
        return "".join(
            f"<tr><th>{escape(piece['tile'])}</th>"
            f"<td>{escape(_length(piece['top_edge_fired']))} up</td>"
            f"<td>{escape(_length(piece['left_fired']))} from the left, "
            f"{escape(_length(piece['width_fired']))} long</td></tr>"
            for piece in rail["pieces"]
        )
    # A row made flat all along hangs on no rail, and its line says so
    # (requested 2026-12-07).
    return "".join(
        f"<tr><th>Row {row + 1}</th><td>"
        f"{escape('Needs no rail' if edge is None else _length(edge))}</td></tr>"
        for row, edge in enumerate(rail["top_edges_fired"])
    )


def _rail_words(facts: Mapping[str, Any], wood: str) -> tuple[str, str]:
    """What one piece of wood carries, and the line before the table of where
    each goes, for the sheet's Hanging part."""

    if "pieces" not in facts["rail"]:
        return (
            f"One {wood} carries a whole row.",
            f"<p>Where the top edge of each {wood} goes, measured up from the bottom edge of "
            "the bottom row of tiles:</p>",
        )
    if "flat_tiles" in facts["rail"]:
        # Tiles that change size smoothly: only those standing on an upright
        # edge hang (requested 2026-12-07).
        hung = len(facts["rail"]["pieces"])
        flat = int(facts["rail"]["flat_tiles"])
        carries = (
            f"{hung:,} tiles hang, each on a short {wood} of its own, as long as the tile is wide."
            if hung > 1
            else f"One tile hangs, on a short {wood} of its own, as long as it is wide."
        )
        if flat:
            carries += (
                f" The other {flat:,} {'have flat backs' if flat > 1 else 'has a flat back'}, "
                "for magnets or adhesive."
            )
        where = (
            f"<p>Where each {wood} goes: its top edge measured up from the bottom edge of the "
            "wall, and its left end measured from the left edge of the wall:</p>"
        )
        return carries, where
    carries = f"Each tile hangs on a short {wood} of its own, as long as the tile is wide."
    flat = [size for size in facts.get("sizes", ()) if size.get("hung") is False]
    if flat:
        count = sum(size["count"] for size in flat)
        tall = _and([_short(size["tile_fired"][1]) for size in flat])
        carries += (
            f" The {count:,} smaller tiles, {tall} mm tall, have flat backs, for magnets "
            "or adhesive."
        )
    where = (
        f"<p>Where each {wood} goes: its top edge measured up from the bottom edge of the "
        "bottom row of tiles, and its left end measured from the left edge of the wall:</p>"
    )
    return carries, where


def tile_sheet_html(
    plan: WallPlan,
    look: dict[str, Any],
    picture: bytes,
    *,
    file_type: str = "obj",
    unprinted: Sequence[str] | None = None,
    warned: Sequence[str] = (),
    patterned: bool = False,
    clay: Mapping[str, Any] | None = None,
) -> str:
    """One page to print and keep with the tiles: the map, the sizes, how to hang them.

    ``unprinted`` is ``None`` for a wall saved without print files.  Otherwise
    it names the tiles that got none, and the sheet's printing steps start from
    the print file beside each tile.  ``warned`` names the tiles whose print
    file Mesh Mode has a warning about, so they are looked at before printing.
    ``patterned`` says the wall carries Weaves or Images: they are in the print
    files alone, and the sheet says where they are and where they are not.
    ``clay`` is the print files' clay and printing time added up
    (:func:`clay_totals`): given, the sheet lists them after the sizes.
    """

    import base64
    from html import escape

    job = plan.job
    facts = wall_facts(plan)
    name = escape(plan.relief.name)
    stem = escape(file_stem(plan))
    edge = job.stand_on
    if plan.one_line:
        standing = (
            f"<li>The tile prints standing on its {edge} edge, about {facts['layers']} layers "
            f"tall. The edge on the bed is the tile's {edge} edge on the wall. Each layer is one "
            "line of clay along the tile's face, and the next layer starts where it ended and "
            "runs back the other way, so the whole tile is one line with no break."
            + (
                " At each end of every layer the line turns and runs straight back into a "
                "bracket that holds the tile up while it prints."
                if job.brackets
                else ""
            )
            + "</li>"
        )
        # One open line has no inside to fill.
        ribs = ""
    else:
        standing = (
            f"<li>The tile prints standing on its {edge} edge, about {facts['layers']} layers "
            f"tall. The edge on the bed is the tile's {edge} edge on the wall, and each layer is "
            "one loop of clay.</li>"
        )
        ribs = (
            "<li>Hollow is enough for a small tile. For ribs inside a large one, choose Infill, "
            "then Lines.</li>"
        )
    if plan.tiles and job.outline != "rectangle":
        # Each piece the outline cut stands on a straight side of its own
        # (requested 2026-12-07), which can be any edge.
        for side in EDGES:
            other = [tile for tile in plan.tiles if tile.edge != edge and tile.edge == side]
            if other:
                turned = ", ".join(f"<b>{escape(tile.name)}</b>" for tile in other)
                standing += (
                    f"<li>These part tiles at the outline stand on their {side} edge instead, "
                    f"a straight side of their own: {turned}.</li>"
                )
    elif plan.tiles and is_smooth(job):
        # Tiles that change size smoothly each stand on one of their own
        # straight edges, a few degrees off upright or level on the wall
        # (requested 2026-12-07).
        standing = _smooth_standing(plan, facts["layers"])
    elif plan.tiles:
        # A leaning wall's pieces at its sides stand on their longer level side,
        # which can be the other edge.
        other = [tile for tile in plan.tiles if tile.edge != edge]
        if other:
            turned = ", ".join(f"<b>{escape(tile.name)}</b>" for tile in other)
            standing += (
                f"<li>These triangles point down and stand on their {other[0].edge} edge "
                f"instead, their long side: {turned}.</li>"
                if job.shape == "triangle"
                else f"<li>These part bricks stand on their {other[0].edge} edge instead, the "
                f"longer of their two level sides: {turned}.</li>"
            )
    # Only Open in Mesh Mode clears what the last model left behind there.  A
    # tile's file loaded by hand is read with all of it, so the sheet says
    # what has to be put back first.
    by_hand = (
        "<li>Mesh Mode keeps the settings of the last model it held. Before you slice a "
        "tile you loaded there yourself, set Up axis to Z up and Scale factor to 1, take out "
        "any typed height, stretch, turn or nudge, turn Print selected layers off, and "
        + (
            # One open line takes no bottom, no infill and no supports, named
            # as Mesh Mode names them (requested 2026-12-07).
            "set Bottom layers to 0 and Interior to Hollow, and turn Supports and Vase mode off"
            + (
                ". Then set the Weaves and Images as this wall has them: they land on the "
                "tile's face where the wall has them. "
                if patterned
                else ". Switch every Weave and Image off too. "
            )
            if plan.one_line
            else "set the Weaves and Images as this wall has them: they land on the tile's "
            "face where the wall has them. "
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
        places = (tile.name for tile in wall_tiles(plan))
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
    graded = is_graded(job) and bool(plan.tiles)
    smooth = is_smooth(job) and bool(plan.tiles)
    if plan.tiles and len(plan.tiles) <= 900:
        # A shaped wall's names each sit at the middle of their own tile.
        spans = []
        for tile in plan.tiles:
            us = [point[0] for point in tile.outline]
            vs = [point[1] for point in tile.outline]
            across = 100.0 * (sum(us) / len(us)) / plan.wall_w
            up = 100.0 * (sum(vs) / len(vs)) / plan.wall_h
            # Tiles in steps, or changing size smoothly, are of many sizes:
            # each name is sized to fit its own tile, as a share of the
            # wall's width on the sheet.
            fit = ""
            if graded or smooth:
                share = 100.0 * tile.box[2] / plan.wall_w / (0.62 * max(len(tile.name), 1))
                fit = f";font-size:min(.62rem,{share:.3f}cqw)"
            spans.append(
                f'<span style="left:{across:.3f}%;top:{100.0 - up:.3f}%{fit}">{tile.name}</span>'
            )
        labels = f'<div class="names shaped">{"".join(spans)}</div>'
    if plan.outline is not None:
        # The outline the tiles were cut by, drawn over the picture
        # (requested 2026-12-07).
        drawn = " ".join(f"{u:.2f},{plan.wall_h - v:.2f}" for u, v in plan.outline)
        labels = (
            f'<svg class="outline" viewBox="0 0 {plan.wall_w:.2f} {plan.wall_h:.2f}" '
            f'preserveAspectRatio="none"><polygon points="{drawn}"/></svg>' + labels
        )
    elif not plan.tiles and job.columns <= 30 and job.rows <= 30:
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
    if graded:
        # One row for each size, with how many tiles there are of it.
        one_tile = []
        for each in facts["sizes"]:
            if "halves" in each:
                # A brick wall's bricks, and its half bricks each at their
                # own length (requested 2026-12-07).
                whole, halved = each["count"] - each["halves"], each["halves"]
                if whole:
                    many = f"{whole:,} brick{'' if whole == 1 else 's'}"
                    one_tile.append((f"{many}, each fired", _size(each["tile_fired"])))
                    one_tile.append((f"{many}, each as printed", _size(each["tile_printed"])))
                if halved:
                    many = f"{halved:,} half brick{'' if halved == 1 else 's'}"
                    one_tile.append((f"{many}, each fired", _size(each["half_fired"])))
                    one_tile.append((f"{many}, each as printed", _size(each["half_printed"])))
                continue
            many = f"{each['count']:,} tile{'' if each['count'] == 1 else 's'}"
            one_tile.append((f"{many}, each fired", _size(each["tile_fired"])))
            one_tile.append((f"{many}, each as printed", _size(each["tile_printed"])))
    elif smooth:
        # Every tile its own size (requested 2026-12-07): the biggest and the
        # smallest on the wall, each as it stands to print.
        one_tile = [
            (
                f"{len(plan.tiles):,} tiles, the biggest fired",
                _standing(facts["biggest_on_wall"]),
            ),
            (
                # A small wall may be all part tiles.
                "The smallest whole tile, fired"
                if facts["parts"] < len(plan.tiles)
                else "The smallest tile, fired",
                _standing(facts["smallest_on_wall"]),
            ),
        ]
    else:
        one_tile = [
            ("One tile, fired", _size(facts["tile_fired"])),
            ("One tile, as printed", _size(facts["tile_printed"])),
        ]
    rows = [
        ("The whole piece, fired", _size(facts["wall_fired"])),
        ("The whole piece, as printed", _size(facts["wall_printed"])),
        *one_tile,
        ("Gap between tiles, fired", _length(job.joint_mm)),
        ("Relief, lowest point to highest, fired", _length(facts["relief_depth_fired"])),
        (
            "Tile depth, wall to face, fired",
            f"{_length(facts['tile_depth_fired'][0])} to {_length(facts['tile_depth_fired'][1])}",
        ),
        ("Clay shrinkage allowed for", shrink),
        ("Drawn for", f"a {job.coil_mm:g} mm coil and {job.layer_mm:g} mm layers"),
    ]
    if plan.one_line and job.brackets:
        rows.append(("Brackets, fired", f"{_length(job.bracket_mm)} back from the face"))
    sizes = "".join(f"<tr><th>{escape(a)}</th><td>{escape(b)}</td></tr>" for a, b in rows)
    # On a wall of tiles that change size smoothly only some tiles hang
    # (requested 2026-12-07).
    each = "Each tile that hangs" if "flat_tiles" in facts.get("rail", {}) else "Each tile"
    if "rail" in facts and hangs_by_a_notch(job):
        # A ledge's strip, or a cleat's rail too thin for its sloped hook: the
        # notch rests on a square top edge either way.
        wood = "strip" if job.design == "ledge" else "rail"
        rail = facts["rail"]
        heights = _rail_rows(rail)
        carries, where = _rail_words(facts, wood)
        # The notch is the strip and its clearance tall, so held flat to the
        # wall a tile goes on at one height.
        mouth = (
            f" The notch is only {rail['clearance']:g} mm taller than the {wood}, "
            f"so the {wood} goes in at one height."
            if rail["clearance"] >= 0.5
            else ""
        )
        hanging = (
            "<h2>Hanging</h2>"
            f"<p>{each} has a square notch along its back that sits on a plain {wood} of wood "
            f"{rail['thickness']:g} mm thick and {rail['height']:g} mm tall, with square edges: "
            f"no cut is needed. Fix each {wood} level. {carries}</p>"
            f"<p>Hang the bottom row first and work up. Offer a tile up so the {wood} goes into "
            f"the notch, press it flat to the wall, then let it down onto the {wood}.{mouth}</p>"
            f"{where}"
            f"<table>{heights}</table>"
        )
    elif "rail" in facts:
        rail = facts["rail"]
        heights = _rail_rows(rail)
        carries, where = _rail_words(facts, "rail")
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
            f"<p>{each} has a groove along its back for a rail {rail['thickness']:g} mm thick "
            f"and {rail['height']:g} mm tall, its top edge cut at 45 degrees. Fix each rail "
            f"level, with the cut sloping down toward the wall. {carries}</p>"
            "<p>Hang the bottom row first and work up. Offer a tile up so its rail goes into "
            f"the groove, press it flat to the wall, then lower it about {lift} mm until it "
            f"sits on the cut.{mouth}{order}</p>"
            f"{where}"
            f"<table>{heights}</table>"
        )
    elif plan.one_line:
        hanging = (
            "<h2>Hanging</h2><p>Each tile is one line of clay, open at the back. Fix it to the "
            "wall with adhesive along the back of the line.</p>"
        )
        if job.brackets:
            hanging += (
                "<p>Each tile prints with a bracket at both ends to hold it up. Once the tile is "
                "firm enough to handle, wire both brackets off close to the face.</p>"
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
    overstep = plan.fired(float(look.get("lean_overstep", 0.0)))
    if plan.one_line and overstep > _LEAN_SLACK_MM:
        eased += (
            "<p>The Weaves and Images move each tile's line after that, and carry it up to "
            f"{escape(_length(overstep))} further to the side than that from one layer to the "
            "next, so some of the line may be laid with little under it. Shallower Weaves and "
            "Images, or longer waves, step less.</p>"
        )
    # The bottom left tile; on a wall cut by an outline, the first tile of its
    # lowest row, whatever its column was.
    first = plan.tiles[0].name if plan.tiles and plan.outline is not None else plan.tile_name(0, 0)
    if smooth:
        # Rows bend around the big tiles, so the first tile of the bottom row
        # need not be at the wall's corner (requested 2026-12-07).
        opening = (
            "Rows are counted from the bottom and columns from the left, so "
            f"<b>{first}</b> is the leftmost tile of the bottom row. Each file is named for its "
            f"tile: <b>{stem}-{first}.{file_type}</b>."
        )
    else:
        opening = (
            "Row 1 is the bottom row and column 1 is the left\n"
            f"column, so <b>{first}</b> is the bottom left tile. Each file is named for its\n"
            f"place: <b>{stem}-{first}.{file_type}</b>."
        )
    # Every tile of a wall that changes size smoothly is its own size, so the
    # sheet gives one row for each (requested 2026-12-07).
    each_tile = _smooth_tile_rows(plan) if smooth else ""
    encoded = base64.b64encode(picture).decode("ascii")
    clay_part = "" if clay is None else _clay_section(plan, clay)
    shaped_css = (
        (_SHAPED_NAMES + _GRADED_NAMES if graded or smooth else _SHAPED_NAMES) if plan.tiles else ""
    )
    if plan.outline is not None:
        shaped_css += _OUTLINE_CSS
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
color:#fff;text-shadow:0 0 3px #000,0 0 2px #000;padding-bottom:2px}}{shaped_css}
table{{border-collapse:collapse}}
th{{text-align:left;font-weight:500;padding:.15rem 1.5rem .15rem 0}}
td{{padding:.15rem 0}} ol{{padding-left:1.2rem}}
@media print{{body{{background:#fff;margin:0}}}}
</style></head><body>
<h1>{name}: {facts["tiles"]} wall tiles</h1>
<p>{_layout_words(plan)} {opening}</p>
<div class="wall"><img alt="The wall as it will print" src="data:image/png;base64,{encoded}">
{labels}</div>
<h2>Sizes</h2>
<table>{sizes}</table>{each_tile}{clay_part}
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


# A shaped wall's names are placed one by one, each at its own tile's middle.
_SHAPED_NAMES = (
    "\n.names.shaped{display:block}"
    " .names.shaped span{position:absolute;transform:translate(-50%,-50%);padding:0}"
)
# Tiles in steps size each name to its tile, as a share of the wall's width.
_GRADED_NAMES = "\n.wall{container-type:inline-size}"
# The outline a wall's tiles were cut by, drawn over its picture.
_OUTLINE_CSS = (
    "\n.outline{position:absolute;inset:0;width:100%;height:100%;overflow:visible}"
    " .outline polygon{fill:none;stroke:#b0412e;stroke-width:2;"
    "vector-effect:non-scaling-stroke}"
)


def _layout_words(plan: WallPlan) -> str:
    """How the wall is cut, as the sheet opens with it."""

    job = plan.job
    if not plan.tiles:
        return f"{job.columns} across and {job.rows} up."
    if job.outline != "rectangle":
        # A wall cut by an outline (requested 2026-12-07): how it is laid,
        # then how it is cut.
        kinds = {
            "brick": "leaning bricks" if job.brick_kind == "leaning" else "bricks",
            "triangle": "triangles pointing up and down in turn",
            "hexagon": "hexagons",
            "diamond": "wide diamonds" if job.diamond_kind == "wide" else "diamonds",
            "fish_scale": "fish scales",
        }
        laid = (
            f"{job.rows} rows of {kinds[job.shape]}"
            if job.shape in kinds
            else f"{job.columns} across and {job.rows} up"
        )
        if is_graded(job):
            laid += (
                ", with the tiles further from the point split into smaller tiles (a name "
                "with -1 to -4 on its end is a quarter of the tile named before it: -1 bottom "
                "left, -2 bottom right, -3 top left, -4 top right)"
            )
        cut_to = {
            "oval": "an oval",
            "relief": "the sculpture's own outline",
            "drawn": "a drawn outline",
        }[job.outline]
        parts = sum(1 for tile in plan.tiles if tile.part)
        return (
            f"{laid}, cut to {cut_to}, with {parts} part tile{'' if parts == 1 else 's'} at the "
            "outline. Each tile keeps the name of its place on the whole wall, so a row the "
            "outline cuts short can start past column 1, and a second piece of a tile the "
            "outline cut in two has a name ending in a dash and a number, such as -2."
        )
    if is_graded(job) and job.shape == "brick":
        count = len(graded_sizes(plan))
        parts = sum(1 for tile in plan.tiles if tile.part)
        halves = f", and {parts} half bricks where sizes change and at the wall's sides"
        return (
            f"{job.rows} rows of bricks, with the bricks further from the point split into "
            f"two courses of smaller bricks, {count} size{'' if count == 1 else 's'} in all"
            + (halves if parts else "")
            + ". A name with -1 to -5 on its end was cut from the brick named before it: -1 and "
            "-2 along the bottom course, -3 to -5 along the top from the left. A -5 brick runs "
            "on across the brick to its right."
        )
    if is_graded(job):
        count = len(graded_sizes(plan))
        return (
            f"{job.columns} across and {job.rows} up, with the tiles further from the point "
            f"split into smaller tiles, {count} size{'' if count == 1 else 's'} in all. A name "
            "with -1 to -4 on its end is a quarter of the tile named before it: -1 bottom left, "
            "-2 bottom right, -3 top left, -4 top right."
        )
    if is_smooth(job):
        parts = sum(1 for tile in plan.tiles if tile.part)
        cut = f", with {parts} part tiles cut at the wall's edges" if parts else ""
        return (
            f"{len(plan.tiles):,} tiles that change size smoothly, the biggest at the point and "
            f"smaller further from it{cut}. Each tile stands to print on one of its straight "
            "edges and leans its own way on the wall. Rows bend around the big tiles. A name "
            "that is missing was pushed off the wall."
        )
    kind = "leaning bricks" if job.brick_kind == "leaning" else "bricks"
    piece = "part bricks"
    if job.shape == "triangle":
        kind, piece = "triangles pointing up and down in turn", "part triangles"
    parts = sum(1 for tile in plan.tiles if tile.part)
    cut = f", with {parts} {piece} cut at the wall's sides" if parts else ""
    if job.shape in ("hexagon", "diamond"):
        kind = f"{job.shape}s"
        cut = f", with {parts} part tiles cut at the wall's edges" if parts else ""
        if job.shape == "diamond" and job.diamond_kind == "wide":
            kind = "wide diamonds"
    if job.shape == "fish_scale":
        kind = "fish scales"
        cut = f", with {parts} part scales cut at the wall's edges" if parts else ""
    return f"{job.rows} rows of {kind}{cut}. Each row counts its own tiles from the left."


def _size(pair: list[float]) -> str:
    return f"{_length(pair[0])} wide by {_length(pair[1])} tall"


def _smooth_standing(plan: WallPlan, layers: int) -> str:
    """How the tiles of a wall that change size smoothly stand to print, as the
    sheet's printing steps say it: each on one of its own straight edges, the
    one nearest the potter's chosen side where it prints, and the tiles that
    stand nearer another side named (requested 2026-12-07)."""

    from html import escape

    job = plan.job
    edge = job.stand_on
    if plan.one_line:
        laid = (
            "Each layer is one line of clay along the tile's face, and the next layer starts "
            "where it ended and runs back the other way, so the whole tile is one line with no "
            "break."
            + (
                " At each end of every layer the line turns and runs straight back into a "
                "bracket that holds the tile up while it prints."
                if job.brackets
                else ""
            )
        )
    else:
        laid = "Each layer is one loop of clay."
    said = (
        "<li>Each tile prints standing on one of its own straight edges, the one nearest its "
        f"{edge} side on the wall, so its layers lean a little its own way on the wall. The "
        f"tallest is about {layers} layers. {laid}</li>"
    )
    others: dict[str, list[str]] = {}
    for tile in plan.tiles:
        if tile.edge != edge:
            others.setdefault(tile.edge, []).append(tile.name)
    for side in EDGES:
        if side in others:
            names = ", ".join(f"<b>{escape(name)}</b>" for name in others[side])
            said += (
                f"<li>These stand on the edge nearest their {side} side instead, which their "
                f"shape prints better on: {names}.</li>"
            )
    return said


def _smooth_tile_rows(plan: WallPlan) -> str:
    """The sheet's table of every tile on a wall whose tiles change size
    smoothly: its name, its size fired as it stands to print, and the edge it
    stands on with how far that edge lies off upright or level on the wall."""

    from html import escape

    from clayline.shaped_tiles import tile_print_size

    lines = []
    for tile in plan.tiles:
        length, rise = tile_print_size(tile)
        angle = 0.0 if tile.angle is None else float(tile.angle)
        off = abs(angle - 90.0 * round(angle / 90.0))
        way = "upright" if tile.edge in ("left", "right") else "level"
        stands = f"on the edge nearest its {tile.edge} side"
        if off >= 0.5:
            stands += f", {off:.0f}° off {way}"
        part = ", a part tile" if tile.part else ""
        lines.append(
            f"<tr><th>{escape(tile.name)}</th><td>{_length(plan.fired(length))} along its "
            f"layers by {_length(plan.fired(rise))} up, fired; stands {stands}{part}</td></tr>"
        )
    return "\n<h2>Each tile</h2>\n<table>" + "".join(lines) + "</table>"


def _standing(tile: Mapping[str, Any]) -> str:
    """A tile that leans its own way, as it stands to print, and its name."""

    length, rise = tile["size_fired"]
    return f"{_length(length)} along its layers by {_length(rise)} up, {tile['tile']}"


def _weight(grams: float) -> str:
    """A weight of wet clay a potter reads either way: kilograms, then pounds."""

    if grams >= 1000.0:
        return f"{grams / 1000.0:,.1f} kg ({grams / 453.59237:,.1f} lb)"
    return f"{grams:,.0f} g ({grams / 28.349523:,.1f} oz)"


def _volume(mm3: float) -> str:
    """A volume of clay either way: litres, then US quarts."""

    ml = mm3 / 1000.0
    if ml >= 1000.0:
        return f"{ml / 1000.0:,.1f} litres ({ml / 946.352946:,.1f} quarts)"
    return f"{ml:,.0f} ml ({ml / 29.573530:,.1f} fl oz)"


def _hours(seconds: float) -> str:
    """A printing time in whole minutes: "38 hours 20 minutes", "1 hour", "45 minutes"."""

    minutes = round(seconds / 60.0)
    if minutes < 1:
        return "less than a minute"
    hours, minutes = divmod(minutes, 60)
    parts = []
    if hours:
        parts.append(f"{hours:,} hour{'' if hours == 1 else 's'}")
    if minutes:
        parts.append(f"{minutes} minute{'' if minutes == 1 else 's'}")
    return " ".join(parts)


def _clay_section(plan: WallPlan, clay: Mapping[str, Any]) -> str:
    """The sheet's "Clay and printing time" table, from the print files' figures
    added up (requested 2026-12-07)."""

    from html import escape

    job = plan.job
    tiles = int(clay["tiles"])
    every = len(wall_tiles(plan))
    label = "Wet clay, every tile"
    if tiles < every:
        label = (
            f"Wet clay, the {tiles} tile{'' if tiles == 1 else 's'} that "
            f"{'has' if tiles == 1 else 'have'} a print file"
        )
    heaviest = clay["heaviest"]
    rows = [
        (label, f"{_weight(clay['wet_weight_g'])}, {_volume(clay['volume_mm3'])}"),
        ("Printing time, one tile after another", _hours(clay["print_seconds"])),
        (
            "The heaviest tile",
            f"{heaviest['name']}: {_weight(heaviest['wet_weight_g'])}, "
            f"{_hours(heaviest['print_seconds'])}",
        ),
    ]
    table = "".join(f"<tr><th>{escape(a)}</th><td>{escape(b)}</td></tr>" for a, b in rows)
    note = (
        "Added up from the print files, with wet clay at 1.8 g per cm³. "
        "The time between tiles is not counted."
    )
    if plan.one_line and job.brackets:
        note += " The brackets count: they are printed, then wired off."
    return f"\n<h2>Clay and printing time</h2>\n<table>{table}</table>\n<p>{note}</p>"


def is_smooth(job: TileJob) -> bool:
    """Whether a job's tiles change size smoothly: chosen, with a point placed, on
    a shape that can, on a wall no outline cuts.  Every other job is built
    exactly as before."""

    return (
        job.tile_sizes == "smooth"
        and job.grow_point is not None
        and job.shape in SMOOTH_SHAPES
        and job.outline == "rectangle"
    )


def tile_rows(plan: WallPlan) -> int:
    """How many rows a wall's tiles are named in: Up, or on a wall whose tiles
    change size smoothly the rows its tiles bend into (requested 2026-12-07),
    which are counted from the lowest on the wall."""

    if plan.tiles and is_smooth(plan.job):
        return 1 + max(tile.row for tile in plan.tiles)
    return plan.job.rows


def grades(job: TileJob) -> bool:
    """Whether a job's shape can come in steps: rectangles, and level bricks on a
    wall no outline cuts (a cut piece would lose the half brick's place in the
    bond)."""

    return job.shape in GRADED_SHAPES and (
        job.shape != "brick" or (job.brick_kind == "level" and job.outline == "rectangle")
    )


def is_graded(job: TileJob) -> bool:
    """Whether a job's tiles come in steps: chosen, with a point placed, on a shape
    that grades.  Every other job is built exactly as before."""

    return job.tile_sizes == "steps" and job.grow_point is not None and grades(job)


def file_stem(plan: WallPlan) -> str:
    """The start of every file name of a planned wall."""

    return _file_stem(
        plan.relief.name,
        graded=is_graded(plan.job) or is_smooth(plan.job),
        cut=plan.job.outline != "rectangle",
    )


def _file_stem(name: str, *, graded: bool = False, cut: bool = False) -> str:
    """A relief's name as the start of its files' names.

    Its letters are composed first, so an accent that arrived as a mark of its
    own stays on its letter.  It is kept short enough, in bytes, that every
    file named from it is one Mesh Mode will open: a little shorter on a wall
    of tiles in steps, whose names are longer.
    """

    import unicodedata

    most = (_GRADED_STEM_BYTES if graded else _STEM_BYTES) - (_CUT_STEM_BYTES if cut else 0)
    name = unicodedata.normalize("NFC", name.strip())
    kept = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in name)
    kept = "-".join(part for part in kept.split("-") if part)
    while len(kept.encode("utf-8")) > most:
        kept = kept[:-1]
    return kept.rstrip("-") or "wall"


# ------------------------------------------------------ the wall as it prints


def _look_counts(plan: WallPlan, max_cells: int) -> tuple[float, int, int]:
    """The cell ``wall_look`` draws a wall at, printed mm, and its samples across and up.

    Each count is rounded on its own, so the two together can come to a few
    more than ``max_cells``.
    """

    cell = max(0.5, math.sqrt(plan.wall_w * plan.wall_h / max_cells))
    return cell, max(8, round(plan.wall_w / cell)), max(8, round(plan.wall_h / cell))


def _on_tiles(
    places: FloatArray, pitch: float, size: float, count: int
) -> tuple[np.ndarray, FloatArray, np.ndarray]:
    """For places along one direction of a wall: the tile each is on, how far into
    that tile, and whether it is on the tile's clay rather than in the gap after it.

    Each tile has its gap after it; the last has none, for the wall ends there.
    """

    index = np.clip(np.floor(places / pitch).astype(np.intp), 0, count - 1)
    local = places - index * pitch
    return index, local, (local >= 0.0) & (local <= size)


def wall_look(
    plan: WallPlan,
    *,
    max_cells: int = 2_500_000,
    pattern: Any | None = None,
    clay: Any | None = None,
    sag: float | None = None,
) -> dict[str, Any]:
    """The whole wall as the printer will leave it: coil by coil, layer by layer.

    ``pattern`` is the wall's Weaves and Images, if it has any: each layer of
    each tile is moved by them exactly as its print file is.

    Returns ``surface`` (printed mm out from the wall, row 0 at the bottom,
    0 in the gaps between tiles), ``cell`` (printed mm per cell),
    ``eased`` (how far the lean rule moved the surface, at most, in mm) and
    ``lines``, which dims the layer lines: whole columns of the picture where
    the tiles stand on their left or right edge to print, whole rows (an
    array one column wide) where they stand on their bottom or top edge.
    ``lean_overstep`` is how far, at most, a one-line tile's Weaves and Images
    carry its line past the lean from one layer to the next, in printed mm:
    they move the line after the lean is eased.  0 for any other wall.
    ``line_breaks`` is on how many layers, at most on any one tile, a one-line
    tile without brackets standing on its left edge cannot carry its line on
    from the layer below; 0 for any other wall.

    ``clay``, a :class:`clayline.wall_clay.ClayCounter`, is filled with the
    wall's clay and print time on the way (requested 2026-12-07).  It changes
    nothing that is returned.

    ``sag``, when given, is how far, printed, a coil may sit from the same
    point of the coil below (:func:`clayline.tile_sag.sag_limit`).  Every
    tile is then measured against it, layer by layer with the pattern laid,
    and ``sag`` is returned too: a :class:`clayline.tile_sag.Sag` for each
    tile by (row, column) on the wall as it hangs (requested 2026-12-07).
    Left out, nothing is measured and nothing more is returned.
    """

    if plan.problems:
        raise ValueError(plan.problems[0])
    if plan.tiles:
        from clayline.shaped_tiles import shaped_look

        return shaped_look(plan, max_cells, pattern, clay, sag)
    if plan.job.stand_on == "left":
        return _look(plan, max_cells, pattern, None, clay, sag)
    # Worked out on the wall turned so that the edge the tiles stand on is
    # the left one, then turned back.  The pattern is read where each sample
    # sits on the wall as it hangs.
    look = _look(print_frame(plan), max_cells, pattern, plan, clay, sag)
    surface, lines = look["surface"], look["lines"]
    edge = plan.job.stand_on
    if edge == "right":
        surface, lines = surface[::-1, ::-1], lines[::-1]
    elif edge == "bottom":
        surface, lines = surface[::-1].T, lines[:, None]
    else:
        surface, lines = surface[:, ::-1].T, lines[::-1, None]
    return {
        **look,
        "surface": np.ascontiguousarray(surface),
        "lines": np.ascontiguousarray(lines),
    }


# The fewest samples a picture of a wall is drawn at: enough to work out the
# numbers that go beside a picture without drawing one (:func:`wall_numbers`).
NUMBERS_CELLS = 64
# What wall_look says about a wall beside its picture.
_LOOK_NUMBERS = ("eased", "eased_share", "lean_overstep", "line_breaks")


def lean_overstep(plan: WallPlan, pattern: Any) -> float:
    """How far, at most, a one-line tile's Weaves and Images carry its line past
    the lean from one layer to the next, in printed mm (:func:`wall_look`)."""

    if plan.problems or not plan.one_line or pattern is None:
        return 0.0
    return float(wall_look(plan, max_cells=NUMBERS_CELLS, pattern=pattern)["lean_overstep"])


def wall_numbers(
    plan: WallPlan, pattern: Any | None = None, clay: Any | None = None, sag: float | None = None
) -> dict[str, Any]:
    """What :func:`wall_look` says beside its picture, without drawing one:
    ``eased``, ``eased_share``, ``lean_overstep`` and ``line_breaks``.

    Each is worked out layer by layer at the coil's own places along the
    layer, never at the picture's, so the numbers are the same however finely
    the picture is drawn.  The 3D view's plans come without a picture
    (requested 2026-12-07) and still give the same warnings.  ``pattern``
    moves only a one-line tile's numbers, so for any other tile it is not
    laid at all.  ``clay`` is filled as :func:`wall_look` fills it, with the
    pattern the counter was made with.

    ``sag``, when given, adds :func:`wall_look`'s ``sag``: the pattern is
    then laid on every tile, as the picture lays it, so a plan without a
    picture names the same tiles (requested 2026-12-07: the 3D view's plans
    give the same warnings).  It moves none of the numbers.
    """

    look = wall_look(
        plan,
        max_cells=NUMBERS_CELLS,
        pattern=pattern if plan.one_line or sag is not None else None,
        clay=clay,
        sag=sag,
    )
    numbers: dict[str, Any] = {key: float(look[key]) for key in _LOOK_NUMBERS}
    if sag is not None:
        numbers["sag"] = look["sag"]
    return numbers


def _past_the_lean(line: FloatArray, radius: float, step: float) -> float:
    """How far, at most, any layer of ``line`` [layer, tile, place] stands past
    ``radius`` from the whole of the layer below it, measured any way across
    the layer, as :func:`_ease_lean` measures it."""

    ball = _ball(radius, step)
    worst = 0.0
    for level in range(1, line.shape[0]):
        below = line[level - 1]
        over = _roll(below, ball, over=True, beyond=_NO_CLAY)
        under = _roll(below, ball, over=False, beyond=_NO_CLAY)
        worst = max(
            worst,
            float((line[level] - over).max()),
            float((under - line[level]).max()),
        )
    return worst


def _line_breaks(line: FloatArray, coil: float) -> int:
    """On how many layers, at most on any one tile, a one-line tile's line
    [layer, tile, place] starts more than a coil from where the layer below
    ended, so it cannot carry on.

    Each layer runs back the way the layer below came (:func:`_line_sheet`):
    the first runs to the tile's first place, so every odd layer starts there
    and every even one at its last place.
    """

    if line.shape[0] < 2:
        return 0
    odd = (np.arange(1, line.shape[0]) % 2 == 1)[:, None]
    step = np.where(odd, line[1:, :, 0] - line[:-1, :, 0], line[1:, :, -1] - line[:-1, :, -1])
    return int((np.abs(step) > coil).sum(axis=0).max())


def _hung_places(
    hung: WallPlan, band: int, count: int, up: FloatArray, levels: FloatArray
) -> tuple[FloatArray, FloatArray]:
    """Where the samples of one row of tiles of :func:`print_frame`'s wall sit
    on the wall as it hangs: across it and up it, indexed [level, tile, place]."""

    from clayline.wall_pattern import wall_places

    job = hung.job
    edge = job.stand_on
    across = np.empty((len(levels), count, len(up)))
    upward = np.empty_like(across)
    for tile in range(count):
        if edge == "right":
            row, column = job.rows - 1 - band, job.columns - 1 - tile
        elif edge == "bottom":
            row, column = tile, job.columns - 1 - band
        else:
            row, column = job.rows - 1 - tile, band
        across[:, tile], upward[:, tile] = wall_places(
            edge,
            hung.tile_left(column),
            hung.tile_bottom(row),
            hung.tile_w,
            hung.tile_h,
            up[None, :],
            levels[:, None],
        )
    return across, upward


def _look(
    plan: WallPlan,
    max_cells: int,
    pattern: Any | None,
    hung: WallPlan | None,
    clay: Any | None = None,
    sag: float | None = None,
) -> dict[str, Any]:
    """:func:`wall_look` for a wall whose tiles stand on their left edges.

    ``hung`` is the wall as it hangs when ``plan`` is that wall turned
    (:func:`print_frame`), and None when ``plan`` is the wall itself.
    ``clay`` is :func:`wall_look`'s clay counter, or None, and ``sag`` its
    limit to measure every tile against, or None.
    """

    job = plan.job
    half = job.coil_mm / 2.0
    cell, count_u, count_v = _look_counts(plan, max_cells)
    u = (np.arange(count_u) + 0.5) * plan.wall_w / count_u
    v = (np.arange(count_v) + 0.5) * plan.wall_h / count_v

    # Which tile and which of its layers each column of the picture shows.
    column, local_u, in_tile_u = _on_tiles(u, plan.pitch_u, plan.tile_w, job.columns)
    layers = max(1, round(plan.tile_w / job.layer_mm))
    row, local_v, in_tile_v = _on_tiles(v, plan.pitch_v, plan.tile_h, job.rows)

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
    # A one-line tile's Weaves and Images move its line after the lean is
    # eased, so how far they carry it past the lean is measured here.
    measure_lean = plan.one_line and pattern is not None
    overstep = 0.0
    # Without brackets the ends of a one-line tile's line move with its
    # Weaves and Images too, and a layer that starts too far from where the
    # one below ended breaks the line there (requested 2026-12-07).  Only a
    # tile on its left edge is read here as its print file lays it: on any
    # other edge the picture lays each layer's pattern half a layer from the
    # print, which is too far to count its breaks by.
    measure_breaks = measure_lean and not job.brackets and hung is None
    breaks = 0
    meter = None
    if sag is not None:
        from clayline.tile_sag import SagMeter

        meter = SagMeter(sag)
    if clay is not None:
        clay.start(plan, levels, lefts)
    for band in range(job.rows):
        up, designed, eased = _band(plan, band, lefts, levels, reach)
        change = np.abs(eased - designed)
        moved = max(moved, float(change.max()))
        moved_cells += int((change > 0.5).sum())
        total += change.size
        if clay is not None and not measure_lean:
            # Every row of tiles is counted, pictured or not.  A one-line
            # tile's row is counted below, with the pattern laid here.
            clay.band(band, up, eased)
        rows_here = np.flatnonzero((row == band) & in_tile_v)
        if not len(rows_here) and not measure_lean and meter is None:
            continue
        if pattern is not None:
            from clayline.wall_pattern import wall_field

            counted = clay is not None and measure_lean
            field = wall_field(
                pattern,
                up=up,
                surface=eased,
                levels=levels,
                lefts=lefts,
                bottom=plan.tile_bottom(band),
                layer_mm=job.layer_mm,
                # An Image is laid over the wall as it hangs, whichever way the
                # wall was turned to work its tiles out.
                wall_w=plan.wall_w if hung is None else hung.wall_w,
                wall_h=plan.wall_h if hung is None else hung.wall_h,
                places=(None if hung is None else _hung_places(hung, band, len(lefts), up, levels)),
                flow=counted,
            )
            if counted:
                clay.band(band, up, eased, laid=field)
                field = field[0]
            eased = eased + field
            if measure_lean:
                overstep = max(
                    overstep,
                    _past_the_lean(eased, job.lean_coils * job.coil_mm, float(up[1] - up[0])),
                )
            if measure_breaks:
                breaks = max(breaks, _line_breaks(eased, job.coil_mm))
        if meter is not None:
            # Each tile of the row as it prints, its pattern laid, measured
            # under its own place on the wall as it hangs.
            for tile in range(len(lefts)):
                meter.tile(_hung_tile(plan, hung, band, tile), eased[:, tile, :])
        if not len(rows_here):
            continue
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
    look = {
        "surface": surface,
        "cell": float(cell),
        "lines": lines,
        "eased": moved,
        "eased_share": moved_cells / max(total, 1),
        "lean_overstep": overstep,
        "line_breaks": breaks,
    }
    if meter is not None:
        look["sag"] = meter.found()
    return look


def _hung_tile(plan: WallPlan, hung: WallPlan | None, band: int, tile: int) -> tuple[int, int]:
    """Which tile of the wall as it hangs is tile ``tile`` of ``plan``'s row ``band``:
    ``plan`` is the wall itself when ``hung`` is None, or that wall turned
    (:func:`print_frame`) to stand on the left edge (as :func:`_hung_places`)."""

    if hung is None:
        return band, tile
    job = hung.job
    edge = job.stand_on
    if edge == "right":
        return job.rows - 1 - band, job.columns - 1 - tile
    if edge == "bottom":
        return tile, job.columns - 1 - band
    return job.rows - 1 - tile, band


def _gaps(count: int, length: float, pitch: float, size: float, tiles: int) -> np.ndarray:
    """Which of ``count`` samples along one direction of a wall ``length`` long
    fall in a gap between tiles.

    Each sample sits at the middle of its cell, where ``wall_look`` reads it.
    A gap no sample's middle falls in, narrower than a cell, still gets the
    sample whose cell holds the gap's middle, so every gap shows however
    coarse the samples are.
    """

    places = (np.arange(count) + 0.5) * length / count
    _index, _local, on_clay = _on_tiles(places, pitch, size, tiles)
    gap = ~on_clay
    width = pitch - size
    if width > 1e-9 and tiles > 1:
        middles = np.arange(tiles - 1) * pitch + size + width / 2.0
        cells = np.floor(middles * count / length).astype(np.intp)
        gap[np.clip(cells, 0, count - 1)] = True
    return gap


def hung_back(plan: WallPlan, size: int = 0) -> FloatArray | None:
    """The middle of the coil up a tile's back as the tile hangs, printed; None for
    a one-line tile, which has no back of its own.

    Read from the very back :func:`build_tile` lays (``plan.back``, which
    :func:`print_frame` keeps) and turned back from the edge the tile stands
    on, so the 3D view and the tile's file can never disagree (requested
    2026-12-07: the 3D view shows the backs).  Each point is how far up the
    tile from its bottom edge, then how far out from the wall, from the
    bottom edge to the top.  A tile standing on its right edge is built from
    its top edge down; one standing on its bottom or top edge has a flat back
    laid across it, the same all the way up.

    On a cleat or ledge wall of tiles in steps, ``size`` is how many times the
    tile was split: each size has its own back, and one too short for the
    hanger a flat back up its own height (requested 2026-12-07).
    """

    if plan.one_line:
        return None
    half = plan.job.coil_mm / 2.0
    tile_h = plan.tile_h
    back = np.asarray(plan.back, dtype=np.float64)
    if plan.backs:
        tile_h = plan.pitch_v / 2.0**size - plan.joint
        own = plan.backs[size]
        if own is None:
            return np.array([(half, half), (tile_h - half, half)], dtype=np.float64)
        back = np.asarray(own, dtype=np.float64)
    edge = plan.job.stand_on
    if edge == "left":
        return back.copy()
    if edge == "right":
        hung = back[::-1].copy()
        hung[:, 0] = tile_h - hung[:, 0]
        return hung
    return np.array([(half, back[0, 1]), (tile_h - half, back[-1, 1])], dtype=np.float64)


def back_face(line: FloatArray, half: float, tile_h: float) -> FloatArray:
    """The clay's own back up a tile: the coil's outside, half a coil nearer the
    wall than :func:`hung_back`'s middle.

    Round where the coil turns away from the wall and sharp where it turns in,
    as a coil lays it, and carried out to the tile's bottom and top edges.
    Printed mm, up the tile and out from the wall, bottom edge to top.  Should
    the offset ever not come out as one clean line, the middle moved straight
    toward the wall stands in, so the 3D view is never lost for it.
    """

    import shapely

    line = np.asarray(line, dtype=np.float64)
    face = None
    try:
        moved = shapely.line_merge(
            shapely.offset_curve(shapely.LineString(line), -half, quad_segs=6, join_style="round")
        )
        if moved.geom_type == "LineString" and not moved.is_empty:
            points = np.asarray(moved.coords, dtype=np.float64)
            if points[0, 0] > points[-1, 0]:
                points = points[::-1]
            first = (line[0, 0], line[0, 1] - half)
            last = (line[-1, 0], line[-1, 1] - half)
            ends = np.array([points[0], points[-1]])
            if np.allclose(ends, [first, last], atol=1e-6):
                face = points
    except (ValueError, shapely.errors.ShapelyError):
        face = None
    if face is None:
        face = np.column_stack((line[:, 0], np.maximum(line[:, 1] - half, 0.0)))
    face = np.vstack(((0.0, face[0, 1]), face, (tile_h, face[-1, 1])))
    face[:, 1] = np.where(np.abs(face[:, 1]) < 1e-9, 0.0, face[:, 1])
    # One point where two fall together.
    keep = np.ones(len(face), dtype=bool)
    keep[1:] = np.hypot(*(face[1:] - face[:-1]).T) > 1e-9
    return face[keep]


def hangs_by_a_notch(job: TileJob) -> bool:
    """Whether the tiles hang by a square notch on a square-edged rail: a
    ledge's, or a cleat's on a rail too thin for its sloped hook."""

    if job.design not in HANGERS:
        return False
    return _hook(job, 1.0 / (1.0 - job.shrinkage_percent / 100.0)).notch


def rail_section(job: TileJob) -> FloatArray | None:
    """The end of the rail a row of tiles hangs on, as the wood is cut, in mm (a
    rail is never fired): up from its bottom edge, then out from the wall,
    going round counter-clockwise with up to the right.  None when the tiles
    hang on no rail.

    A ledge's strip is square, and so is a cleat's rail too thin for its
    sloped hook.  A cleat's rail has its top edge cut at 45 degrees, highest
    at its front, so the hook drops in behind it.
    """

    if job.design not in HANGERS:
        return None
    thick = float(job.rail_thickness_mm)
    tall = float(job.rail_height_mm)
    if hangs_by_a_notch(job):
        points = [(0.0, 0.0), (tall, 0.0), (tall, thick), (0.0, thick)]
    elif tall > thick:
        points = [(0.0, 0.0), (tall - thick, 0.0), (tall, thick), (0.0, thick)]
    else:
        # A rail no taller than it is thick is all slope.
        points = [(0.0, thick - tall), (tall, thick), (0.0, thick)]
    return np.asarray(points, dtype=np.float64)


def wall_surface(
    plan: WallPlan, *, max_cells: int = 60_000, pattern: Any | None = None
) -> dict[str, Any]:
    """The whole wall's face as a light grid of heights, for a 3D view of it as it hangs.

    The surface the wall view is drawn from (``wall_look``), drawn coarser: no
    more than ``max_cells`` samples (requested 2026-12-06).  ``pattern`` is
    the wall's Weaves and Images, if it has any.

    Returns ``heights`` (printed mm the front of the clay stands out from the
    wall, row 0 at the bottom and column 0 at the left, 0 in the gaps),
    ``joint`` (True for a sample in a gap between tiles) and ``step`` (printed
    mm from one sample to the next across, then up).  Each sample sits at the
    middle of its cell.

    So that the view can draw each tile whole, back and all (requested
    2026-12-07), it also gives ``back_line``, the middle of the coil up a
    tile's back as it hangs (:func:`hung_back`), and ``back``, the clay's own
    back there (:func:`back_face`): printed mm, up from the tile's bottom edge
    then out from the wall, the same for every tile; both None for a one-line
    tile.  A cleat or ledge wall of tiles in steps also gives ``backs``, the
    clay's own back for each size, the biggest first.
    """

    if max_cells < 64:
        raise ValueError("A wall's surface needs at least 64 samples.")
    job = plan.job
    # wall_look rounds its counts across and up each on its own, which can
    # come to a few over what it is asked for: ask for fewer until it does not.
    ask = max_cells
    while ask > 64:
        _cell, count_u, count_v = _look_counts(plan, ask)
        if count_u * count_v <= max_cells:
            break
        ask = max(64, min(ask - 1, int(ask * max_cells / (count_u * count_v))))
    look = wall_look(plan, max_cells=ask, pattern=pattern)
    surface = np.asarray(look["surface"], dtype=np.float64)
    count_v, count_u = surface.shape
    if plan.tiles:
        from clayline.shaped_tiles import shaped_joints

        joint = shaped_joints(plan, count_u, count_v)
    else:
        gap_u = _gaps(count_u, plan.wall_w, plan.pitch_u, plan.tile_w, job.columns)
        gap_v = _gaps(count_v, plan.wall_h, plan.pitch_v, plan.tile_h, job.rows)
        joint = gap_v[:, None] | gap_u[None, :]
    line = hung_back(plan)
    # A hexagon's or fish scale's hung back runs up a whole tile (requested 2026-12-07).
    tall = plan.whole[1] if job.shape in ("hexagon", "fish_scale") and plan.whole else plan.tile_h
    drawn = {
        "heights": np.where(joint, 0.0, surface),
        "joint": joint,
        "step": (float(plan.wall_w / count_u), float(plan.wall_h / count_v)),
        "back_line": line,
        "back": None if line is None else back_face(line, job.coil_mm / 2.0, tall),
    }
    if plan.backs:
        drawn["backs"] = [
            back_face(
                hung_back(plan, size), job.coil_mm / 2.0, plan.pitch_v / 2.0**size - plan.joint
            )
            for size in range(len(plan.backs))
        ]
    return drawn


def shaded(surface: FloatArray, cell: float, lines: FloatArray | None = None) -> np.ndarray:
    """A lit picture of a surface (row 0 at the bottom), as 8-bit grey with the top row first.

    ``lines`` dims whole columns of it, for the layer lines, or whole rows
    when it is one column wide.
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
        # One value a column, or a column of one value a row.
        grey = grey * (lines if lines.ndim == 2 else lines[None, :])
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
