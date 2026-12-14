"""Walls of any outline: an oval, the sculpture's own footprint, or one drawn
(requested 2026-12-07, docs/plan-wall-outlines.md).

The wall's tiles are laid over its width and height exactly as for a wall of
the rectangle's outline, and then every tile is cut by the outline:

- a tile inside it is kept exactly as it was;
- a tile the outline cuts becomes a part tile, standing to print on one of its
  own straight sides: the tile's own edge first, then whichever passes
  (:func:`standing`);
- a piece no edge passes is joined to the tile beside it when the joined piece
  still prints, or is left out and named.

A cut piece remembers the whole tile it was cut from (``Tile.cut_from``), so a
cleat or ledge piece keeps that tile's groove, at the height of the rail behind
its row, as far as each of its layers reaches it, whenever the piece hangs by
it (:func:`piece_groove`).

Every length here is printed, in wall millimetres from the wall's bottom left,
unless it says fired.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from clayline import relief_tiles as rt
from clayline import shaped_tiles as st

FloatArray = np.ndarray

# The most a curve drawn as straight pieces strays from the curve, printed,
# as fish scale rounds are drawn (plan-shaped-tiles.md, section 2).
_CHORD_ERROR_MM = 0.1
# The footprint is traced on a grid at most this many cells on its long side.
_FOOTPRINT_CELLS = 400
# How far, in traced cells, the eased outline may stray from the stepped one:
# the corners of the steps along a slanted edge stand up to about a cell and a
# half off the line they trace, so easing by one cell left steps in a slanted
# edge (a sculpture faced the other way, for one).
_FOOTPRINT_EASE_CELLS = 1.5
# An eased footprint no further than this, in traced cells, from its box
# anywhere is the box itself, and Follow the relief is not offered for it: a
# plaque with corners rounded by a few millimetres is offered it.
_FOOTPRINT_BOX_CELLS = 2.0 * _FOOTPRINT_EASE_CELLS
# A part tile's last layer at a tip is a short loop whose two turns stand this
# share of a coil apart: a layer narrower than a coil cannot be laid as a loop
# (plan-shaped-tiles.md, section 1), so a tip is cut back to here.
_TIP_SPARE_COILS = 0.25
# Pieces of clay smaller than this, in square millimetres, are only the
# rounding of a cut along a tile's edge, never a piece to name.
_DUST_MM2 = 1e-3
# The shapes a drawn outline may be made of besides its line of points
# (requested 2026-12-08, docs/plan-size-fields-and-outline-shapes.md,
# section 8): an oval, a box and an even-sided polygon, each the dict a place
# for big tiles is, without its reach.
SHAPE_KINDS = ("oval", "box", "polygon")
# A polygon's sides, as Draw in Clay's Polygon takes them.
LEAST_SIDES = 3
MOST_SIDES = 12


# ----------------------------------------------------------- the outline itself


def oval_points(width: float, height: float) -> FloatArray:
    """The oval that fills a ``width`` by ``height`` wall, counter-clockwise from
    its right end, as straight pieces within :data:`_CHORD_ERROR_MM` of it."""

    radius = max(width, height) / 2.0
    ratio = max(0.0, 1.0 - _CHORD_ERROR_MM / radius) if radius > 0.0 else 0.0
    count = max(64, math.ceil(math.pi / math.acos(ratio))) if ratio < 1.0 else 64
    # A point at each end of both axes, so the oval touches all four edges.
    count = 4 * math.ceil(count / 4)
    turn = np.arange(count) * (2.0 * math.pi / count)
    return np.column_stack(
        (width / 2.0 * (1.0 + np.cos(turn)), height / 2.0 * (1.0 + np.sin(turn)))
    )


def smooth_points(points: FloatArray) -> FloatArray:
    """A closed line smoothly curved through ``points``: a uniform Catmull-Rom
    curve, each piece between two points sampled about every 2 mm and at least
    eight times.  The page draws the same curve through the same points."""

    points = np.asarray(points, dtype=np.float64)
    count = len(points)
    samples: list[FloatArray] = []
    for index in range(count):
        p0, p1, p2, p3 = (points[(index + shift) % count] for shift in (-1, 0, 1, 2))
        steps = max(8, math.ceil(float(np.hypot(*(p2 - p1))) / 2.0))
        t = (np.arange(steps) / steps)[:, None]
        samples.append(
            0.5
            * (
                2.0 * p1
                + (p2 - p0) * t
                + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t**2
                + (3.0 * p1 - p0 - 3.0 * p2 + p3) * t**3
            )
        )
    return np.concatenate(samples)


def _turned(
    u: FloatArray, v: FloatArray, centre: tuple[float, float], turn_deg: float
) -> FloatArray:
    """Points in a shape's own frame, turned counter-clockwise about its centre
    and set on the wall."""

    turn = math.radians(turn_deg)
    cos, sin = math.cos(turn), math.sin(turn)
    return np.column_stack((centre[0] + u * cos - v * sin, centre[1] + u * sin + v * cos))


def _arc_steps(radius: float, sweep: float) -> int:
    """How many straight pieces keep an arc of ``radius`` within
    :data:`_CHORD_ERROR_MM` of itself over ``sweep`` radians."""

    if radius <= _CHORD_ERROR_MM:
        return max(1, math.ceil(sweep / (math.pi / 2.0)))
    return max(1, math.ceil(sweep / (2.0 * math.acos(1.0 - _CHORD_ERROR_MM / radius))))


def rounded_corners(corners: FloatArray, share: float) -> FloatArray:
    """A closed counter-clockwise outline with no dent, every corner rounded by
    one radius: ``share`` of the largest whose arcs all fit, each arc taking at
    most half of each side beside it.  So 1 rounds a square into a circle and an
    even-sided polygon into the circle through its sides' middles."""

    corners = np.asarray(corners, dtype=np.float64)
    if share <= 0.0 or len(corners) < 3:
        return corners
    before = np.roll(corners, 1, axis=0) - corners
    after = np.roll(corners, -1, axis=0) - corners
    long_before = np.hypot(before[:, 0], before[:, 1])
    long_after = np.hypot(after[:, 0], after[:, 1])
    cos = np.einsum("ij,ij->i", before, after) / (long_before * long_after)
    angle = np.arccos(np.clip(cos, -1.0, 1.0))
    half_tan = np.tan(angle / 2.0)
    largest = float(np.min(np.minimum(long_before, long_after) / 2.0 * half_tan))
    radius = min(share, 1.0) * largest
    if radius <= 0.0:
        return corners
    out: list[FloatArray] = []
    for index, corner in enumerate(corners):
        towards_before = before[index] / long_before[index]
        towards_after = after[index] / long_after[index]
        tangent = radius / half_tan[index]
        start = corner + towards_before * tangent
        middle = towards_before + towards_after
        middle /= np.hypot(*middle)
        centre = corner + middle * (radius / math.sin(angle[index] / 2.0))
        sweep = math.pi - float(angle[index])
        first = math.atan2(start[1] - centre[1], start[0] - centre[0])
        steps = _arc_steps(radius, sweep)
        turns = first + np.arange(steps + 1) * (sweep / steps)
        out.append(
            np.column_stack(
                (centre[0] + radius * np.cos(turns), centre[1] + radius * np.sin(turns))
            )
        )
    points = np.concatenate(out)
    # Arcs that meet in the middle of a side share their end.
    ends = np.roll(points, -1, axis=0)
    apart = np.hypot(*(ends - points).T) > 1e-9 * max(float(np.ptp(points)), 1.0)
    return points[apart]


def shape_points(shape: dict[str, Any], wall_w: float, wall_h: float) -> FloatArray:
    """One shape of a drawn outline or one place for big tiles, in millimetres
    on a ``wall_w`` by ``wall_h`` wall from its bottom left, counter-clockwise,
    as straight pieces within :data:`_CHORD_ERROR_MM` of it
    (docs/plan-size-fields-and-outline-shapes.md, sections 8 and 9, as built:
    places and outline shapes share this one line).

    ``x`` and ``y`` are its middle and ``w`` and ``h`` its full size across and
    up before it is turned, as shares of the wall's width and height; ``turn``
    turns it counter-clockwise about its middle, in degrees, on the wall in
    millimetres, so a turned box stays square-cornered on a wall of any shape.
    An oval fills its ``w`` by ``h``; a box is ``w`` by ``h``; a polygon has
    ``sides`` corners on the oval of that size, its first on the right of its
    middle before turning, so it is even-sided when ``w`` and ``h`` come to
    the same millimetres.  A box's or polygon's ``round`` rounds every corner
    by that share of the largest rounding that fits (:func:`rounded_corners`).
    A ``"shape"`` (a place drawn point by point, requested 2026-12-08) has no
    ``w`` or ``h``: its ``points`` are shares of the wall from its bottom left,
    curved through with :func:`smooth_points` when ``smooth`` is set, and
    turned about ``x`` and ``y``.
    """

    kind = shape["kind"]
    centre = (float(shape["x"]) * wall_w, float(shape["y"]) * wall_h)
    turn = float(shape.get("turn", 0.0) or 0.0)
    if kind == "shape":
        drawn = np.asarray(shape.get("points") or (), dtype=np.float64).reshape(-1, 2)
        drawn = drawn * np.array((wall_w, wall_h))
        if shape.get("smooth") and len(drawn) >= 3:
            drawn = smooth_points(drawn)
        own = drawn - np.array(centre)
        points = _turned(own[:, 0], own[:, 1], centre, turn) if len(own) else drawn
        # A line drawn clockwise runs round the other way.
        if len(points) >= 3:
            x, y = points[:, 0], points[:, 1]
            if float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y)) < 0.0:
                points = points[::-1]
        return points
    across = float(shape["w"]) * wall_w / 2.0
    up = float(shape["h"]) * wall_h / 2.0
    if kind == "oval":
        radius = max(across, up)
        ratio = max(0.0, 1.0 - _CHORD_ERROR_MM / radius) if radius > 0.0 else 0.0
        count = max(64, math.ceil(math.pi / math.acos(ratio))) if ratio < 1.0 else 64
        count = 4 * math.ceil(count / 4)
        steps = np.arange(count) * (2.0 * math.pi / count)
        return _turned(across * np.cos(steps), up * np.sin(steps), centre, turn)
    if kind == "box":
        own = np.array([[-across, -up], [across, -up], [across, up], [-across, up]])
    elif kind == "polygon":
        sides = int(shape.get("sides", 6))
        steps = np.arange(sides) * (2.0 * math.pi / sides)
        own = np.column_stack((across * np.cos(steps), up * np.sin(steps)))
    else:
        raise ValueError(f"unknown outline shape {kind!r}; use one of {', '.join(SHAPE_KINDS)}")
    corners = _turned(own[:, 0], own[:, 1], centre, turn)
    return rounded_corners(corners, float(shape.get("round", 0.0) or 0.0))


def footprint(covered: np.ndarray) -> list[list[float]] | None:
    """The outline of a model's own footprint on its back, as shares of its box:
    across from the left, up from the bottom, counter-clockwise; None when the
    footprint is the box itself, or nothing.

    ``covered[row, column]`` says whether the model stands over that cell, row
    0 at the bottom.  The largest covered region is taken, its holes filled,
    and its stepped edge eased by a cell and a half.
    """

    import shapely

    covered = np.asarray(covered, dtype=bool)
    if covered.size == 0 or not covered.any() or covered.all():
        return None
    rows, columns = covered.shape
    factor = max(1, math.ceil(max(rows, columns) / _FOOTPRINT_CELLS))
    # The box's own size in traced cells: a grid padded to whole cells of
    # the trace is no wider for it.
    width = columns / factor
    height = rows / factor
    if factor > 1:
        tall = math.ceil(rows / factor) * factor
        wide = math.ceil(columns / factor) * factor
        padded = np.zeros((tall, wide), dtype=np.float64)
        padded[:rows, :columns] = covered
        shares = padded.reshape(tall // factor, factor, wide // factor, factor).mean(axis=(1, 3))
        covered = shares >= 0.5
    boxes = []
    for row in range(covered.shape[0]):
        line = np.concatenate(([False], covered[row], [False]))
        changes = np.flatnonzero(line[1:] != line[:-1])
        for start, end in zip(changes[::2], changes[1::2], strict=True):
            boxes.append(shapely.box(start, row, end, row + 1))
    if not boxes:
        return None
    region = shapely.union_all(boxes)
    parts = list(region.geoms) if region.geom_type == "MultiPolygon" else [region]
    largest = max(parts, key=lambda part: part.area)
    eased = shapely.Polygon(largest.exterior).simplify(
        _FOOTPRINT_EASE_CELLS, preserve_topology=True
    )
    if eased.is_empty or eased.area <= 0.0:
        return None
    if eased.hausdorff_distance(shapely.box(0.0, 0.0, width, height)) <= _FOOTPRINT_BOX_CELLS:
        return None
    from shapely.geometry.polygon import orient

    eased = orient(eased, 1.0)
    # A region traced on whole cells reaches the box's edge exactly; shares
    # are rounded so a file holds short numbers.
    return [
        [round(min(float(u) / width, 1.0), 6), round(min(float(v) / height, 1.0), 6)]
        for u, v in list(eased.exterior.coords)[:-1]
    ]


def _drawn_parts(
    job: rt.TileJob, wall_w: float, wall_h: float, grow: float
) -> tuple[tuple[FloatArray, ...] | None, str | None]:
    """A drawn outline with shapes (requested 2026-12-08): its line of points,
    when it has one, and every shape, joined where they overlap and cut to the
    wall.  Shapes that don't touch leave the outline in parts; a part's holes
    are filled, as an outline has no openings."""

    import shapely
    from shapely.geometry.polygon import orient

    pieces = []
    drawn = job.outline_points or ()
    if len(drawn) >= 3:
        points = np.asarray(drawn, dtype=np.float64) * grow
        if points.shape != (len(drawn), 2) or not np.isfinite(points).all():
            return None, "Clayline couldn't read the drawn outline's points. Draw it again."
        if job.outline_smooth:
            points = smooth_points(points)
        line = shapely.Polygon(points)
        if not line.is_valid:
            return None, (
                "The drawn outline crosses itself. Move a point so the line goes round once."
            )
        pieces.append(line)
    for drawn_shape in job.outline_shapes or ():
        made = shapely.Polygon(shape_points(drawn_shape, wall_w, wall_h))
        if made.is_valid and made.area > 0.0:
            pieces.append(made)
    joined = shapely.union_all(pieces).intersection(shapely.box(0.0, 0.0, wall_w, wall_h))
    parts = [
        part
        for part in getattr(joined, "geoms", [joined])
        if part.geom_type == "Polygon" and part.area > _DUST_MM2
    ]
    if not parts:
        return None, "The outline lies outside the wall. Draw it on the wall."
    # A part whose hole is filled takes in any part lying inside that hole: a
    # ring drawn in the middle of a frame of boxes is inside the outline, not
    # a part of its own.
    if len(parts) > 1:
        filled = shapely.union_all([shapely.Polygon(part.exterior) for part in parts])
        parts = [
            shapely.Polygon(part.exterior)
            for part in getattr(filled, "geoms", [filled])
            if part.geom_type == "Polygon" and part.area > _DUST_MM2
        ]
    rings = [
        np.asarray(orient(shapely.Polygon(part.exterior), 1.0).exterior.coords, dtype=np.float64)[
            :-1
        ]
        for part in parts
    ]
    rings.sort(key=lambda ring: (float(ring[:, 1].min()), float(ring[:, 0].min())))
    return tuple(rings), None


def outline_points(
    relief: rt.Relief, job: rt.TileJob, wall_w: float, wall_h: float, grow: float
) -> tuple[tuple[FloatArray, ...] | None, str | None]:
    """The wall's outline, printed, as its parts, each counter-clockwise, or
    None and the sentence that says why there is none.  None and no sentence
    for the rectangle.  Every outline is one part but a drawn one with shapes
    that don't touch (:func:`_drawn_parts`)."""

    import shapely
    from shapely.geometry.polygon import orient

    kind = job.outline
    if kind == "rectangle":
        return None, None
    if kind == "drawn" and job.outline_shapes:
        return _drawn_parts(job, wall_w, wall_h, grow)
    if kind == "oval":
        points = oval_points(wall_w, wall_h)
    elif kind == "relief":
        shares = relief.facts.get("footprint")
        if not shares:
            return None, (
                "Follow the relief follows a 3D model whose back is not a rectangle. "
                "Choose another outline for this relief."
            )
        points = np.asarray(shares, dtype=np.float64) * (wall_w, wall_h)
    elif kind == "drawn":
        drawn = job.outline_points or ()
        if len(drawn) < 3:
            return None, "A drawn outline needs at least three points. Add points on the line."
        points = np.asarray(drawn, dtype=np.float64) * grow
        if points.shape != (len(drawn), 2) or not np.isfinite(points).all():
            return None, "Clayline couldn't read the drawn outline's points. Draw it again."
        if job.outline_smooth:
            points = smooth_points(points)
    else:
        raise ValueError(f"unknown outline {kind!r}; use one of {', '.join(rt.OUTLINES)}")
    shape = shapely.Polygon(points)
    if not shape.is_valid:
        return None, "The drawn outline crosses itself. Move a point so the line goes round once."
    shape = shape.intersection(shapely.box(0.0, 0.0, wall_w, wall_h))
    if shape.geom_type == "MultiPolygon":
        shape = max(shape.geoms, key=lambda part: part.area)
    if shape.is_empty or shape.geom_type != "Polygon" or shape.area <= 0.0:
        return None, "The outline lies outside the wall. Draw it on the wall."
    shape = orient(shapely.Polygon(shape.exterior), 1.0)
    return (np.asarray(shape.exterior.coords, dtype=np.float64)[:-1],), None


def outline_region(parts: Sequence[FloatArray]) -> Any:
    """An outline's parts (:func:`outline_points`) as one region on the wall,
    for a planner that cuts its own tiles to it (sizes inside outlines,
    requested 2026-12-08)."""

    import shapely

    shapes = [shapely.Polygon(ring) for ring in parts]
    return shapes[0] if len(shapes) == 1 else shapely.MultiPolygon(shapes)


def region_key(region: Any) -> str:
    """A short name for a region, the same for the same corners, so a plan
    kept for one outline is never read for another."""

    import hashlib

    import shapely

    if region is None:
        return ""
    return hashlib.sha256(shapely.to_wkb(region, hex=False)).hexdigest()[:20]


def polygonal(shape: Any) -> Any:
    """The parts of a shape with area, as one shape: an intersection can leave
    lines and points along a shared edge."""

    import shapely

    if shape.geom_type in ("Polygon", "MultiPolygon"):
        return shape
    kept = [part for part in getattr(shape, "geoms", [shape]) if part.geom_type == "Polygon"]
    kept += [
        each
        for part in getattr(shape, "geoms", [shape])
        if part.geom_type == "MultiPolygon"
        for each in part.geoms
    ]
    if not kept:
        return shapely.Polygon()
    return kept[0] if len(kept) == 1 else shapely.MultiPolygon(kept)


# ------------------------------------------------------------------ the pieces


def _clean(shape: Any, scale: float) -> tuple[tuple[float, float], ...] | None:
    """A polygon's corners counter-clockwise from the lowest, then leftmost,
    without repeats or corners in the middle of a straight side."""

    from shapely.geometry.polygon import orient

    shape = orient(shape, 1.0)
    snap = 1e-9 * max(scale, 1.0)
    corners: list[tuple[float, float]] = []
    for u, v in list(shape.exterior.coords)[:-1]:
        here = (float(u), float(v))
        last = corners[-1] if corners else None
        if last is not None and abs(last[0] - here[0]) < snap and abs(last[1] - here[1]) < snap:
            continue
        corners.append(here)
    while (
        len(corners) > 1
        and abs(corners[0][0] - corners[-1][0]) < snap
        and abs(corners[0][1] - corners[-1][1]) < snap
    ):
        corners.pop()
    kept = []
    for index, here in enumerate(corners):
        before = corners[index - 1]
        after = corners[(index + 1) % len(corners)]
        cross = (here[0] - before[0]) * (after[1] - here[1]) - (here[1] - before[1]) * (
            after[0] - here[0]
        )
        if abs(cross) > 1e-9 * max(scale, 1.0) ** 2:
            kept.append(here)
    if len(kept) < 3:
        return None
    first = min(range(len(kept)), key=lambda index: (kept[index][1], kept[index][0]))
    return tuple(kept[first:] + kept[:first])


@dataclass(frozen=True)
class Standing:
    """How a piece stands on one edge: its outline as built (a tip narrower than
    a coil cut back), whether its slanted sides soften the relief, and whether
    a layer's end steps in by a coil or more, so its turn crosses the tile's
    hollow from front to back."""

    outline: tuple[tuple[float, float], ...]
    softened: bool
    crossing: bool = False
    # How far, printed, a layer's end steps in at most from the end of the
    # layer below: its turn sits that far from the clay under it.  The pieces
    # round an opening keep it within what Mesh Mode's last check allows
    # (requested 2026-12-08, clayline.wall_openings).
    inward: float = 0.0


def _one_chord(shape: Any, levels: FloatArray, low: float, high: float) -> bool:
    """Whether every level cuts a print-frame polygon in one stretch."""

    import shapely

    lines = shapely.linestrings(
        np.stack(
            (
                np.column_stack((np.full(len(levels), low), levels)),
                np.column_stack((np.full(len(levels), high), levels)),
            ),
            axis=1,
        )
    )
    cuts = shapely.intersection(lines, shape)
    for cut in cuts:
        if cut.is_empty:
            return False
        if cut.geom_type == "MultiLineString":
            pieces = [part for part in cut.geoms if part.length > 1e-9]
            if len(pieces) > 1:
                return False
        elif cut.geom_type == "GeometryCollection":
            pieces = [part for part in cut.geoms if part.geom_type == "LineString"]
            if len(pieces) > 1:
                return False
    return True


def standing(
    outline: Sequence[tuple[float, float]],
    edge: str,
    job: rt.TileJob,
    bed: tuple[float, float],
) -> Standing | None:
    """A piece of a wall standing on ``edge`` to print, or None when it cannot
    (docs/plan-wall-outlines.md, section 4).  ``bed`` is the longest a piece
    may be along its layers, the bed less the inch, and the tallest it may
    stand, the printer's height."""

    import shapely

    coil, layer = job.coil_mm, job.layer_mm
    points = np.asarray(outline, dtype=np.float64)
    left = float(points[:, 0].min())
    bottom = float(points[:, 1].min())
    width = float(points[:, 0].max()) - left
    height = float(points[:, 1].max()) - bottom
    box = (left, bottom, width, height)
    along, rise = st.to_print(edge, box, points[:, 0], points[:, 1])
    flat_print = np.column_stack((along, rise))
    scale = max(width, height, 1.0)
    near = 1e-7 * scale
    # The side it stands on: straight, on the bed, at least four coils long.
    ends = np.roll(flat_print, -1, axis=0)
    on_bed = (np.abs(flat_print[:, 1]) < near) & (np.abs(ends[:, 1]) < near)
    flat = float(np.abs(ends[on_bed, 0] - flat_print[on_bed, 0]).sum())
    if flat < st._LEAST_FLAT_COILS * coil - 1e-9:
        return None
    shape = shapely.Polygon(flat_print)
    convex = shape.area >= shape.convex_hull.area - 1e-9 * scale * scale
    top = float(rise.max())
    levels = np.unique(np.concatenate((rise, np.arange(0.0, top, layer / 4.0), [top])))
    if not convex:
        between = (levels[:-1] + levels[1:]) / 2.0
        if not _one_chord(shape, between, float(along.min()) - 1.0, float(along.max()) + 1.0):
            return None
    low, high = st.chords(flat_print, levels)
    # A tip narrower than a coil is cut back to where its last layer is a short loop.
    least = coil * (1.0 + _TIP_SPARE_COILS)
    if (
        job.design in rt.HANGERS
        and job.tile_sizes == "same"
        and edge in rt.HANGER_EDGES
        and job.shape in ("hexagon", "fish_scale", "diamond")
        and job.outline != "rectangle"
    ):
        # A sharply closing end above a recessed back has only one coil
        # between the front and rear paths. Leave another coil along the
        # turn for a full last loop, provided this costs at most one layer.
        def last_loop(span: float) -> float:
            short = np.flatnonzero(high - low < span)
            if not len(short) or short[0] == 0:
                return top
            k = short[0]
            before = high[k - 1] - low[k - 1]
            fraction = (before - span) / (before - high[k] + low[k])
            return float(levels[k - 1] + fraction * (levels[k] - levels[k - 1]))

        if last_loop(least) - last_loop(2.05 * coil) <= layer + 1e-9:
            least = 2.05 * coil
    narrow = (high - low) < least - 1e-9
    if narrow.any():
        first = int(np.argmax(narrow))
        if first == 0 or narrow[first:].sum() != len(narrow) - first:
            # Narrow at the bed, or a waist with clay above it.
            return None
        below = first - 1
        span_below = high[below] - low[below]
        span_here = high[first] - low[first]
        share = (span_below - least) / (span_below - span_here)
        cut_at = levels[below] + share * (levels[first] - levels[below])
        keep = shapely.box(-1.0, -1.0, float(along.max()) + 1.0, cut_at)
        trimmed = shape.intersection(keep)
        if trimmed.geom_type != "Polygon" or trimmed.is_empty:
            return None
        flat_print = np.asarray(trimmed.exterior.coords, dtype=np.float64)[:-1]
        top = cut_at
        levels = np.unique(
            np.concatenate((flat_print[:, 1], np.arange(0.0, top, layer / 4.0), [top]))
        )
        low, high = st.chords(flat_print, levels)
        if high[-1] - low[-1] <= coil + 1e-6 and _sizes_inside_outline(job):
            # Where a level side ends at a step, the layer just above it is
            # as narrow as the tip, so the cut leaves a sliver on top no wider
            # than a coil, with no room to lay the coil: the piece can't be
            # made standing so (found 2026-12-09 on a level brick in steps an
            # outline cut, which stood on its other upright edge to keep its
            # cleat and could not be drawn).  Only on the walls sizes inside
            # outlines brought (requested 2026-12-08): every wall that could
            # be made before stands its pieces as it did, and every tile of
            # those was built (a wall of leaning bricks all the same cut to a
            # relief's own outline joined a speck to a tile this would turn).
            return None
    if top < 4.0 * layer - 1e-9:
        return None
    # Each layer's ends: stepping out past the one below by no more than a
    # layer may lean.  A layer's end that steps in rests on the front and back
    # of the layer below; once it steps in by a coil its turn crosses the
    # tile's hollow between them, however far it steps, so that is said and
    # preferred against, never refused.
    dz = np.diff(levels)
    rising = dz > 1e-9
    per_layer = layer / dz[rising]
    out_low = -np.diff(low)[rising] * per_layer
    out_high = np.diff(high)[rising] * per_layer
    outward = float(max(0.0, out_low.max(initial=0.0), out_high.max(initial=0.0)))
    inward = float(max(0.0, (-out_low).max(initial=0.0), (-out_high).max(initial=0.0)))
    reach = st.lean_reach(job)
    if outward > reach + 1e-9:
        return None
    if not st._balanced(flat_print, coil):
        return None
    longest, tallest = bed
    if float(flat_print[:, 0].max() - flat_print[:, 0].min()) > longest + 1e-6:
        return None
    if top > tallest + 1e-6:
        return None
    # Back on the wall, as the tile maker reads a tile's outline.
    if edge == "right":
        u, v = left + width - flat_print[:, 1], bottom + height - flat_print[:, 0]
    elif edge == "bottom":
        u, v = left + width - flat_print[:, 0], bottom + flat_print[:, 1]
    elif edge == "top":
        u, v = left + flat_print[:, 0], bottom + height - flat_print[:, 1]
    else:
        u, v = left + flat_print[:, 1], bottom + flat_print[:, 0]
    cleaned = _clean(shapely.Polygon(np.column_stack((u, v))), scale)
    if cleaned is None:
        return None
    return Standing(
        cleaned,
        softened=outward > st._FREE_SHARE * reach + 1e-9,
        crossing=inward >= coil - 1e-9,
        inward=inward,
    )


def _sizes_inside_outline(job: rt.TileJob) -> bool:
    """Whether a wall is one sizes inside outlines brought (requested
    2026-12-08; docs/plan-size-fields-and-outline-shapes.md, section 6): in
    steps inside an outline, on any shape but rectangles, which came in steps
    inside an outline before and are built as they were."""

    return job.outline != "rectangle" and job.shape != "rectangle" and rt.is_graded(job)


def _edges(first: str) -> list[str]:
    return [first, *(edge for edge in rt.EDGES if edge != first)]


def stand(
    outline: Sequence[tuple[float, float]],
    first: str,
    job: rt.TileJob,
    bed: tuple[float, float],
) -> tuple[str, Standing] | None:
    """The edge a piece stands on, ``first`` tried first: the first that passes
    with nothing softened and no layer's turn crossing the hollow, else the
    first with nothing softened, else the first that passes at all."""

    passing = []
    for edge in _edges(first):
        found = standing(outline, edge, job, bed)
        if found is None:
            continue
        if not (found.softened or found.crossing):
            return edge, found
        passing.append((edge, found))
    for edge, found in passing:
        if not found.softened:
            return edge, found
    return passing[0] if passing else None


# ----------------------------------------------------------------- the grooves


def whole_groove(job: rt.TileJob, whole: rt.Tile, back: FloatArray | None, grow: float):
    """The coil's middle round a whole tile's groove, (height up the wall, out
    from the wall), printed, without the flat runs at either end; None for a
    tile with no groove.  ``back`` is the whole tile's back as it stands to
    print (relief_tiles.back_for), for shapes whose band is not their own."""

    from clayline.shaped_hangers import groove_on_wall, takes_hanger

    if job.design not in rt.HANGERS:
        return None
    if takes_hanger(job):
        return groove_on_wall(job, whole, grow)
    if back is None or len(back) < 3:
        return None
    _left, bottom, _width, height = whole.box
    points = np.asarray(back, dtype=np.float64)[1:-1]
    if whole.edge == "right":
        return np.column_stack((bottom + height - points[::-1, 0], points[::-1, 1]))
    if whole.edge == "left":
        return np.column_stack((bottom + points[:, 0], points[:, 1]))
    return None


# ------------------------------------------------- a groove that runs out of a piece
#
# Requested 2026-12-08 (docs/plan-size-fields-and-outline-shapes.md, section
# 12): a part tile keeps its whole tile's groove where it fits.  Each layer of
# a piece standing on its left or right edge is an upright cut across it, and
# lays the whole tile's groove as far as its own two ends reach, closing its
# ends there, so the groove runs out through the cut side.  A layer holds the
# hook when it reaches a coil past the groove's top, and holds the lip when it
# reaches a coil below the groove's bottom.
#
# Every coil must lie on the coil below it.  A layer that lays only part of the
# groove leaves the groove open behind its end, so nothing may appear in a later
# layer over that opening: once a layer, climbing from the bed, has lost the
# hook, no later layer has it, and so for the lip.  A piece whose layers would
# gain the hook as they climb stands on its other upright edge, where they lose
# it instead, when it can.  The piece hangs when the layers holding the hook and
# the lip, from the bed, reach across under its balance point and span at least
# four coils along the rail; otherwise it has a flat back for adhesive, as
# before.


def _upright_layers(
    job: rt.TileJob, outline: Sequence[tuple[float, float]], edge: str
) -> tuple[FloatArray, FloatArray, FloatArray]:
    """Each layer of a piece standing on its left or right edge, from the bed up:
    where it is across the wall, and where its coil's middle starts and ends up
    the wall, printed.  Sampled at every corner and four times a layer, so the
    layers between two samples change steadily from one to the other."""

    half = job.coil_mm / 2.0
    points = np.asarray(outline, dtype=np.float64)
    left = float(points[:, 0].min())
    bottom = float(points[:, 1].min())
    width = float(points[:, 0].max()) - left
    height = float(points[:, 1].max()) - bottom
    along, rise = st.to_print(edge, (left, bottom, width, height), points[:, 0], points[:, 1])
    top = float(rise.max())
    levels = np.unique(np.concatenate((rise, np.arange(0.0, top, job.layer_mm / 4.0), [top])))
    low, high = st.chords(np.column_stack((along, rise)), levels)
    if edge == "right":
        return left + width - levels, bottom + height - high + half, bottom + height - low - half
    return left + levels, bottom + low + half, bottom + high - half


def _marks(groove: FloatArray) -> tuple[float, float, float]:
    """Where a groove's lip ends, how high its hook reaches, and where the clay
    under its hook comes back to the wall: up the wall, the coil's middle, printed.

    ``groove`` runs from the lip to the hook (:func:`whole_groove`): its first
    point is where the coil turns out from the lip into the groove, its highest
    is the top of the hook's turn, and its last is where the coil comes back to
    the wall above the groove (a cleat's hook tip, a notch's flat top)."""

    return float(groove[0, 0]), float(groove[:, 0].max()), float(groove[-1, 0])


def _hanging(
    job: rt.TileJob,
    across: FloatArray,
    low: FloatArray,
    high: FloatArray,
    lip: FloatArray,
    hook: FloatArray,
    tip: FloatArray,
    balance: float,
) -> FloatArray:
    """How many layers from the bed hold the whole groove, for each place the
    groove could sit (``lip``, ``hook`` and ``tip`` from :func:`_marks`, one
    each per place), or 0 where the piece does not hang there.

    ``across``, ``low`` and ``high`` are its layers from :func:`_upright_layers`
    and ``balance`` where its weight sits across the wall."""

    fold = rt._FOLD_MM
    low, high = low[None, :], high[None, :]
    lip, hook, tip = lip[:, None], hook[:, None], tip[:, None]
    lipped = low <= lip - fold
    # Every layer starts below the groove, or on it under the hook: a layer
    # starting higher would turn its end through the rail.
    starts = (low <= tip + 1e-9).all(axis=1)
    hooked = high >= hook + fold
    # Once lost, the lip and the hook never come back as the layers climb.
    steady = (np.diff(lipped.astype(np.int8), axis=1) <= 0).all(axis=1) & (
        np.diff(hooked.astype(np.int8), axis=1) <= 0
    ).all(axis=1)
    both = lipped & hooked
    held = np.where(both.all(axis=1), both.shape[1], np.argmin(both, axis=1))
    last = across[np.maximum(held - 1, 0)]
    first = float(across[0])
    span = np.abs(last - first)
    nearest, furthest = np.minimum(first, last), np.maximum(first, last)
    under = (nearest <= balance + 1e-9) & (balance <= furthest + 1e-9)
    hangs = starts & steady & (held > 0) & (span >= 4.0 * job.coil_mm - 1e-9) & under
    return np.where(hangs, held, 0)


def balance_across(outline: Sequence[tuple[float, float]]) -> float:
    """Where a piece's weight sits across the wall, printed: the middle of its
    clay seen from the front."""

    import shapely

    return float(shapely.Polygon(outline).centroid.x)


def hook_layers(
    job: rt.TileJob, outline: Sequence[tuple[float, float]], edge: str, groove: FloatArray
) -> int:
    """How many layers of a piece standing on ``edge``, from the bed, hold the
    whole of its whole tile's ``groove`` (up the wall, out from it, printed);
    0 when it does not hang by it (requested 2026-12-08)."""

    if edge not in rt.HANGER_EDGES:
        return 0
    across, low, high = _upright_layers(job, outline, edge)
    lip, hook, tip = _marks(groove)
    held = _hanging(
        job,
        across,
        low,
        high,
        np.array([lip]),
        np.array([hook]),
        np.array([tip]),
        balance_across(outline),
    )
    return int(held[0])


def short_hook(job: rt.TileJob, piece: rt.Tile, groove: FloatArray) -> bool:
    """Whether a piece that hangs lays only part of its groove on some layers,
    so its hook is shorter than the piece is wide and it takes a dab of
    adhesive as well."""

    if piece.edge_channel is not None:
        # A full lip is not required for a clear passage. Report a shortened
        # hook even if the old all-or-nothing test would have returned zero.
        _across, low, high = _upright_layers(job, piece.outline, piece.edge)
        lip, hook, _tip = _marks(groove)
        return (
            not piece.edge_channel.supported
            or piece.edge_channel.taper_at is not None
            or bool(np.any(low > lip - rt._FOLD_MM) or np.any(high < hook + rt._FOLD_MM))
        )
    across, _low, _high = _upright_layers(job, piece.outline, piece.edge)
    return 0 < hook_layers(job, piece.outline, piece.edge, groove) < len(across)


def clipped_backs(groove: FloatArray, low: FloatArray, high: FloatArray, half: float) -> FloatArray:
    """Each layer's back round a groove it lays only as far as its ends reach,
    [layer, point, up the wall or out], printed: from the layer's start to its
    end, round as much of ``groove`` (up the wall, out from it, from the lip to
    the hook) as lies between.  ``low`` and ``high`` are where each layer's
    coil middle starts and ends up the wall.

    Every layer has the same points: those of the groove past a layer's end are
    laid on that end, so a layer holding the whole groove is exactly the back a
    whole tile has, its two ends flat on the wall.  A layer's end inside the
    groove closes there, the groove left open past it; one that reaches a coil
    past the hook's top, or below the lip, keeps the hook or the lip whole."""

    fold = rt._FOLD_MM
    lip, hook, _tip = _marks(groove)
    reach = 1.0 + float(np.abs(groove[:, 0]).max() + np.abs(low).max() + np.abs(high).max())
    path = np.vstack(([(-reach, half)], groove, [(reach, half)]))
    count = len(path)
    xs = path[:, 0]

    def forward(x: float) -> float:
        # The first place along the path, from its start, that reaches up to x.
        for index in range(count - 1):
            x0, x1 = xs[index], xs[index + 1]
            if x1 >= x - 1e-12:
                share = 0.0 if abs(x1 - x0) < 1e-12 else (x - x0) / (x1 - x0)
                return index + min(max(share, 0.0), 1.0)
        return float(count - 1)

    def on_band(x: float) -> float:
        # On the last run, flat on the wall above the groove.
        x0, x1 = xs[-2], xs[-1]
        return count - 2 + min(max((x - x0) / (x1 - x0), 0.0), 1.0)

    def at(place: float) -> FloatArray:
        index = min(int(place), count - 2)
        share = place - index
        return path[index] * (1.0 - share) + path[index + 1] * share

    backs = np.empty((len(low), count, 2))
    for level, (start, end) in enumerate(zip(low, high, strict=True)):
        # The lip whole a coil below the groove; otherwise the layer starts on
        # the groove, a hair past where the coil turns out of the lip.
        lipped = start <= lip - fold
        begin = forward(start if lipped else max(start, lip + fold))
        # The hook whole a coil past its top; otherwise the layer ends on the
        # groove, a hair short of the hook's top.
        hooked = end >= hook + fold
        finish = on_band(end) if hooked else forward(min(end, hook - fold))
        finish = max(finish, begin)
        backs[level, 0] = (start, half) if lipped else at(begin)
        for index in range(1, count - 1):
            backs[level, index] = at(min(max(float(index), begin), finish))
        backs[level, -1] = (end, half) if hooked else at(finish)
    return backs


def lip_room(job: rt.TileJob, piece: rt.Tile, groove: FloatArray) -> float:
    """How much further down a hanging piece's groove may reach below its lip,
    printed, its hook where it is, and the piece still hang (:func:`hook_layers`):
    what a taller rail may take of it (requested 2026-12-08).  0 for a piece
    that does not hang by ``groove``."""

    across, low, high = _upright_layers(job, piece.outline, piece.edge)
    lip, hook, tip = _marks(groove)
    fold = rt._FOLD_MM
    # The lip reaching further down loses a layer each time it passes one's start.
    drops = np.unique(np.concatenate(([0.0], lip - fold - low - 1e-9)))
    drops = drops[drops >= 0.0]
    held = _hanging(
        job,
        across,
        low,
        high,
        lip - drops,
        np.full(len(drops), hook),
        np.full(len(drops), tip),
        balance_across(piece.outline),
    )
    hanging = drops[held > 0]
    return float(hanging.max()) if len(hanging) else 0.0


def hook_run(job: rt.TileJob, piece: rt.Tile, groove: FloatArray) -> tuple[float, float] | None:
    """Span available for the wood, in printed wall coordinates.

    A cut end can clear the rail past its last complete hook.
    """

    if piece.edge_channel is not None:
        return piece.edge_channel.left, piece.edge_channel.right
    held = hook_layers(job, piece.outline, piece.edge, groove)
    if held <= 0:
        return None
    across, _low, _high = _upright_layers(job, piece.outline, piece.edge)
    ends = (float(across[0]), float(across[held - 1]))
    return min(ends), max(ends)


def rail_runs(plan: rt.WallPlan) -> list[list[tuple[float, float]] | None]:
    """Each row's rail on a cleat or ledge wall of rectangles or level bricks
    cut by its outline, printed: the stretches across the wall it runs, each
    from its left end to its right, behind the whole tiles and the layers of
    each part tile that hold the whole groove, so it stops short of the
    outline (requested 2026-12-08); None for a row that needs no rail.  A gap
    between tiles no wider than the joint does not break it."""

    rows: list[list[list[float]]] = [[] for _ in range(plan.job.rows)]
    # The rail runs on behind a tile the potter left out (requested
    # 2026-12-08): the sheet says to cut it there if the gap stays empty.
    for tile in (*plan.tiles, *plan.gap_tiles):
        if tile.cut_from is None:
            if keeps_groove(plan, tile):
                left, _bottom, width, _height = tile.box
                rows[tile.row].append([left, left + width])
            continue
        groove = piece_groove(plan, tile)
        run = None if groove is None else hook_run(plan.job, tile, groove)
        if run is not None:
            rows[tile.row].append(list(run))
    runs: list[list[tuple[float, float]] | None] = []
    for spans in rows:
        if not spans:
            runs.append(None)
            continue
        spans.sort()
        joined = [spans[0]]
        for start, end in spans[1:]:
            if start <= joined[-1][1] + plan.joint + 1e-6:
                joined[-1][1] = max(joined[-1][1], end)
            else:
                joined.append([start, end])
        runs.append([(start, end) for start, end in joined])
    return runs


def short_hooks(plan: rt.WallPlan) -> list[str]:
    """The part tiles of a cleat or ledge wall that hang by a hook shorter than
    they are wide (:func:`short_hook`), which take a dab of adhesive as well
    (requested 2026-12-08)."""

    if plan.job.design not in rt.HANGERS or plan.one_line:
        return []
    names = []
    for tile in plan.tiles:
        if tile.cut_from is None:
            continue
        groove = piece_groove(plan, tile)
        if groove is not None and short_hook(plan.job, tile, groove):
            names.append(tile.name)
    return names


def keeps_groove(plan: rt.WallPlan, tile: rt.Tile) -> bool:
    """Whether a tile of a cleat or ledge wall keeps its groove: a whole tile as
    its wall's own rule says, a cut piece when it holds its whole tile's groove
    and stays on the rail (:func:`piece_groove`)."""

    from clayline.shaped_hangers import _groove, takes_hanger

    job = plan.job
    if job.design not in rt.HANGERS:
        return False
    if tile.cut_from is None:
        if takes_hanger(job):
            return _groove(job, tile, plan.grow) is not None
        return rt.back_for(plan, tile) is not None
    return piece_groove(plan, tile) is not None


def deepest(plan: rt.WallPlan) -> float:
    """How far a wall's tiles stand out from the wall at their furthest, printed."""

    return plan.body + plan.relief_depth + max(0.0, plan.job.swing_out_mm)


def stays_on(plan: rt.WallPlan, piece: rt.Tile) -> bool:
    """Whether a cut piece of rectangles or level bricks, hung on its whole
    tile's groove, stays on a cleat's sloped hook rather than rolling forward
    off the rail: its rail's top edge far enough above its own lowest point
    for its weight (section 12 of docs/plan-size-fields-and-outline-shapes.md,
    requested 2026-12-08).  Hexagons, fish scales, wide diamonds and tiles
    that change size smoothly keep their own rule."""

    from clayline.shaped_hangers import grooves_in_band

    if piece.cut_from is None or grooves_in_band(plan.job):
        return True
    seat = rt.seat_for(plan, piece)
    whole = replace(piece, outline=piece.cut_from, cut_from=None)
    back = rt.back_for(plan, whole)
    if seat is None or back is None:
        return True
    _left, bottom, _width, height = piece.box
    up = whole.box[1] + seat - bottom
    return up >= rt.tips_below(plan.job, plan.grow, back, height, deepest(plan)) - 1e-9


def piece_groove(plan: rt.WallPlan, piece: rt.Tile) -> FloatArray | None:
    """The groove a cut piece keeps, (height up the wall, out from the wall),
    printed: the groove of the whole tile it was cut from, when the piece hangs
    by it (:func:`hook_layers`: its layers lay as much of it as they reach) and
    stays on the rail; otherwise None, and it hangs without one."""

    if piece.cut_from is None:
        raise ValueError(f"Tile {piece.name} was not cut by the outline.")
    from clayline.shaped_hangers import _UPRIGHT

    if piece.angle is not None and piece.angle not in _UPRIGHT:
        # A piece in steps standing on a slanted side of its own (requested
        # 2026-12-08): no groove along its layers runs level on the wall.
        return None
    whole = replace(piece, outline=piece.cut_from, edge=plan.job.stand_on, cut_from=None)
    groove = whole_groove(plan.job, whole, rt.back_for(plan, whole), plan.grow)
    if piece.edge_channel is not None:
        return groove
    if groove is None or hook_layers(plan.job, piece.outline, piece.edge, groove) <= 0:
        return None
    if not stays_on(plan, piece):
        return None
    return groove


def _bed(job: rt.TileJob) -> tuple[float, float]:
    """The longest a piece may be along its layers and the tallest it may stand,
    printed, as the planner gives cut_wall them."""

    from clayline.profiles import load_profile

    bounds = load_profile(job.profile).work_bounds
    return bounds.max_x - bounds.min_x - rt.BED_MARGIN_MM, bounds.max_z


def upright_choices(
    job: rt.TileJob, piece: rt.Tile, bed: tuple[float, float] | None = None
) -> list[tuple[str, tuple[tuple[float, float], ...]]]:
    """The upright edges a cut piece may stand on to keep its groove, the wall's
    own edge first, each with its outline as it stands there: the edge it
    stands on now, and the other one when it stands there with nothing softened
    and no layer's turn crossing the hollow, so a groove never costs a piece the
    print it had (requested 2026-12-08: a piece whose layers would gain the hook
    as they climb stands on its other upright edge, where they lose it
    instead)."""

    order = [job.stand_on, *(edge for edge in rt.HANGER_EDGES if edge != job.stand_on)]
    found: list[tuple[str, tuple[tuple[float, float], ...]]] = []
    for edge in order:
        if edge == piece.edge:
            found.append((edge, piece.outline))
            continue
        standing_there = standing(piece.outline, edge, job, bed or _bed(job))
        if standing_there is not None and not (standing_there.softened or standing_there.crossing):
            found.append((edge, standing_there.outline))
    return found


def restand(plan: rt.WallPlan, bed: tuple[float, float] | None = None) -> tuple[rt.Tile, ...]:
    """A cleat or ledge wall's tiles, each cut piece standing on the upright edge
    it hangs from (:func:`upright_choices`), or where cutting stood it when it
    hangs from neither (requested 2026-12-08)."""

    job = plan.job
    if job.design not in rt.HANGERS or plan.one_line:
        return plan.tiles
    tiles = []
    for piece in plan.tiles:
        if piece.cut_from is None:
            tiles.append(piece)
            continue
        whole = replace(piece, outline=piece.cut_from, edge=job.stand_on, cut_from=None)
        groove = whole_groove(job, whole, rt.back_for(plan, whole), plan.grow)
        chosen = piece
        if groove is not None:
            for edge, outline in upright_choices(job, piece, bed):
                there = replace(piece, edge=edge, outline=outline)
                if hook_layers(job, outline, edge, groove) > 0 and stays_on(plan, there):
                    chosen = there
                    break
        tiles.append(chosen)
    return tuple(tiles)


def rail_rows(
    job: rt.TileJob,
    tiles: Sequence[rt.Tile],
    grow: float,
    back: Any,
    tile_h: float,
    furthest: float,
    bed: tuple[float, float] | None = None,
) -> tuple[float | None, ...]:
    """Where each row's rail goes on a wall of rectangles or level bricks cut by
    its outline (requested 2026-12-08): the rail's top edge, up a whole tile
    from its bottom, printed, at the height that lets the most of the row's
    tiles and part tiles keep a groove, the highest of those heights; None
    for a row whose rail stays at the wall's own height, ``back.seat``.

    The rail never goes higher than the wall's own (a row the outline cuts
    from below keeps it there), nor lower than two coils of clay under the
    groove, nor so low that a whole tile would roll forward off a cleat's
    hook (relief_tiles.tips_below).  ``back`` is the whole tiles' back the
    right way up (relief_tiles._Back) and ``furthest`` how far they stand out
    from the wall, printed.  A piece counts where it hangs by the groove on
    either upright edge it may stand on (:func:`hook_layers`,
    :func:`upright_choices`) and stays on the rail (:func:`stays_on`)."""

    return placed_rows(job, tiles, grow, back, tile_h, furthest, piece_layers(job, tiles, bed))[0]


Layers = dict[str, list[tuple[FloatArray, FloatArray, FloatArray, float]]]


def piece_layers(
    job: rt.TileJob, tiles: Sequence[rt.Tile], bed: tuple[float, float] | None = None
) -> Layers:
    """Each cut piece's layers on each upright edge it may stand on
    (:func:`upright_choices`, :func:`_upright_layers`) and where its weight sits
    across the wall, by name: what does not change with the rail."""

    found: Layers = {}
    for tile in tiles:
        if tile.cut_from is None:
            continue
        found[tile.name] = [
            (*_upright_layers(job, outline, edge), balance_across(outline))
            for edge, outline in upright_choices(job, tile, bed)
        ]
    return found


def placed_rows(
    job: rt.TileJob,
    tiles: Sequence[rt.Tile],
    grow: float,
    back: Any,
    tile_h: float,
    furthest: float,
    layers: Layers,
) -> tuple[tuple[float | None, ...], set[str]]:
    """:func:`rail_rows`, from each piece's ``layers`` (:func:`piece_layers`),
    and the names of the cut pieces that hang at their row's rail so placed."""

    fold = rt._FOLD_MM
    now = float(back.seat)
    lowest = max(
        rt.seat_span(job, tile_h, grow, lip_coils=2.0)[0],
        rt.tips_below(job, grow, back.points, tile_h, furthest),
    )
    # The groove's marks up a whole tile with its rail's top edge at the wall's
    # own height; a rail placed lower moves them all down alike.
    placed = rt._placed(job, tile_h, grow, now)
    lip, hook, tip = _marks(np.asarray(placed.points, dtype=np.float64)[1:-1])
    seats: list[float | None] = []
    hanging: set[str] = set()
    for row in range(job.rows):
        pieces = [tile for tile in tiles if tile.row == row]
        if all(tile.cut_from is None for tile in pieces):
            seats.append(None)
            continue
        whole = sum(1 for tile in pieces if tile.cut_from is None)
        cut: list[tuple[str, list[tuple[FloatArray, FloatArray, FloatArray, float]], float, float]]
        cut = []
        marks: list[float] = [now, lowest]
        for tile in pieces:
            if tile.cut_from is None:
                continue
            whole_bottom = min(v for _u, v in tile.cut_from)
            shift = whole_bottom - now
            options = layers[tile.name]
            for _across, low, high, _balance in options:
                # Where a layer gains or loses the lip, the hook or its start
                # under the hook, as the rail moves.
                marks.extend(low - shift - lip + fold)
                marks.extend(high - shift - hook - fold)
                marks.extend(low - shift - tip)
            _left, bottom, _width, height = tile.box
            tipping = rt.tips_below(job, grow, back.points, height, furthest)
            least = bottom + tipping - whole_bottom
            marks.append(least)
            cut.append((tile.name, options, shift, least))
        if lowest >= now - 1e-9:
            # No room to move: the rail stays at the wall's own height.
            heights = np.array([now])
        else:
            heights = np.unique(np.round(np.asarray(marks, dtype=np.float64), 6))
            heights = heights[(heights >= lowest - 1e-9) & (heights <= now + 1e-9)]
            if not len(heights):
                # The rail's whole range within the rounding: its two ends.
                heights = np.array([lowest, now])
            # Each place a layer changes, and a hair either side of it.
            heights = np.unique(
                np.clip(np.concatenate((heights, heights - 1e-6, heights + 1e-6)), lowest, now)
            )
        counts = np.full(len(heights), whole)
        hung_each = []
        for name, options, shift, least in cut:
            hung = np.zeros(len(heights), dtype=bool)
            for across, low, high, balance in options:
                moved = heights + shift
                held = _hanging(
                    job, across, low, high, moved + lip, moved + hook, moved + tip, balance
                )
                hung |= held > 0
            hung &= heights >= least - 1e-9
            counts += hung
            hung_each.append((name, hung))
        best = int(counts.max())
        index = int(np.flatnonzero(counts == best).max())
        at = float(heights[index])
        seats.append(None if at >= now - 1e-9 else at)
        hanging.update(name for name, hung in hung_each if hung[index])
    return tuple(seats), hanging


# ------------------------------------------------------------------ the cutting


@dataclass(frozen=True)
class Cut:
    """A wall's tiles cut by its outline, and what to tell the potter."""

    tiles: tuple[rt.Tile, ...]
    problems: tuple[str, ...]
    warnings: tuple[str, ...]
    # The longest piece along its layers and the tallest as it stands, printed.
    length: float
    rise: float
    # The tiles whose pieces were left out, and those joined to a neighbour.
    left_out: tuple[str, ...]
    joined: tuple[str, ...]


@dataclass
class _Piece:
    name: str
    row: int
    order: tuple[int, int]
    size: int
    whole: tuple[tuple[float, float], ...]  # the outline of the tile it came from
    shape: Any  # the piece (a shapely polygon)
    edge: str
    outline: tuple[tuple[float, float], ...] | None = None
    cut: bool = True
    softened: bool = False


def _named_list(names: Sequence[str]) -> str:
    if len(names) > 4:
        return f"{', '.join(names[:4])} and {len(names) - 4} more"
    return rt._and(list(names))


def _too_small(shape: Any, job: rt.TileJob) -> bool:
    """Whether a piece is smaller than the least a tile can be on every edge it
    could stand on: under four coils along its layers or four layers tall."""

    left, bottom, right, top = shape.bounds
    wide, tall = right - left, top - bottom
    along, rise = st._LEAST_FLAT_COILS * job.coil_mm, 4.0 * job.layer_mm
    return not ((tall >= along and wide >= rise) or (wide >= along and tall >= rise))


def _join(
    piece: _Piece,
    pieces: list[_Piece],
    bound: Any,
    job: rt.TileJob,
    joint: float,
    bed: tuple[float, float],
    scale: float,
) -> bool:
    """Join a piece that can't stand alone to the neighbour it shares most joint
    with that stands joined, cut by ``bound`` again; whether it was joined.
    The neighbour takes the piece in."""

    import shapely

    gap = joint / 2.0 + 1e-6 * scale
    here = piece.shape.buffer(gap + 0.05, join_style="mitre")
    neighbours = [
        other
        for other in pieces
        if other is not piece
        and other.outline is not None
        and other.shape.distance(piece.shape) <= joint + 1e-6 * scale
    ]
    neighbours.sort(
        key=lambda other: (
            -here.intersection(other.shape.buffer(gap + 0.05, join_style="mitre")).area
        )
    )
    for other in neighbours:
        # The two pieces and the gap between them: grown by half a gap,
        # joined and shrunk back, then cut by the outline again.  Read from
        # the pieces, never their whole tiles, so a tile the outline cut
        # in two keeps its other piece to itself.
        region = shapely.union_all(
            [
                piece.shape.buffer(gap, join_style="mitre"),
                other.shape.buffer(gap, join_style="mitre"),
            ]
        ).buffer(-gap, join_style="mitre")
        if region.geom_type != "Polygon":
            continue
        merged = region.intersection(bound)
        # A piece that keeps a hole is never made here.
        if merged.geom_type != "Polygon" or merged.is_empty or merged.interiors:
            continue
        cleaned = _clean(merged, scale)
        found = None if cleaned is None else stand(cleaned, other.edge, job, bed)
        if found is None:
            continue
        other.edge, standing_now = found
        other.outline = standing_now.outline
        other.softened = standing_now.softened
        other.shape = merged
        other.cut = True
        return True
    return False


def prints_whole(found: Standing, shape: Any) -> bool:
    """Whether a piece stands with all of itself printed: no tip cut back."""

    import shapely

    return bool(shapely.Polygon(found.outline).area >= shape.area * (1.0 - 1e-9) - 1e-6)


def cut_wall(
    job: rt.TileJob,
    tiles: Sequence[rt.Tile],
    outline: FloatArray | Sequence[FloatArray] | Any,
    *,
    joint: float,
    grow: float,
    bed: tuple[float, float],
) -> Cut:
    """Every tile cut by the wall's outline (docs/plan-wall-outlines.md, sections 3 to 5).

    ``outline`` is one closed line, or the parts of an outline of shapes that
    don't touch (requested 2026-12-08): each tile is then cut by every part,
    and a join across the gap between two parts is never made.  It may also
    be a region with holes, a shapely polygon or several (requested
    2026-12-08: around a place a size's tiles fill a ring): a tile inside a
    hole is left out with no word, one across a hole's edge is cut, and a
    piece that would keep a hole of its own stands on no edge."""

    import shapely

    parted = False
    if isinstance(outline, np.ndarray) and outline.ndim == 2:
        rings = [outline]
        shape = shapely.Polygon(outline)
    elif hasattr(outline, "geom_type"):
        shape = outline
        rings = [
            np.asarray(part.exterior.coords, dtype=np.float64)[:-1]
            for part in getattr(outline, "geoms", [outline])
            if part.geom_type == "Polygon" and not part.is_empty
        ]
    else:
        rings = [np.asarray(ring, dtype=np.float64) for ring in outline]
        shape = shapely.MultiPolygon([shapely.Polygon(ring) for ring in rings])
        parted = len(rings) > 1
    every = np.concatenate(rings)
    scale = max(float(np.ptp(every[:, 0])), float(np.ptp(every[:, 1])), 1.0)
    grown = shape.buffer(1e-7 * scale)
    pieces: list[_Piece] = []
    # Every name on the wall, so a tile's second piece never takes another
    # tile's: level bricks in steps have a brick named with -2 beside one
    # without it (found 2026-12-09, r02c02-5 cut in two beside r02c02-5-2).
    taken = {tile.name for tile in tiles}
    for index, tile in enumerate(tiles):
        region = shapely.Polygon(tile.outline)
        if grown.contains(region):
            pieces.append(
                _Piece(
                    tile.name,
                    tile.row,
                    (index, 0),
                    tile.size,
                    tile.outline,
                    region,
                    tile.edge,
                    outline=tile.outline,
                    cut=False,
                )
            )
            continue
        inside = region.intersection(shape)
        parts = [part for part in getattr(inside, "geoms", [inside]) if part.geom_type == "Polygon"]
        parts = [part for part in parts if part.area > _DUST_MM2]
        parts.sort(key=lambda part: (part.bounds[1], part.bounds[0]))
        following = 1
        for number, part in enumerate(parts):
            name = tile.name
            if number:
                following += 1
                while f"{tile.name}-{following}" in taken:
                    following += 1
                name = f"{tile.name}-{following}"
                taken.add(name)
            pieces.append(
                _Piece(
                    name,
                    tile.row,
                    (index, number),
                    tile.size,
                    tile.outline,
                    part,
                    tile.edge,
                )
            )
    # Each cut piece on the first edge that passes.
    failing: list[_Piece] = []
    for piece in pieces:
        if not piece.cut:
            continue
        cleaned = None if piece.shape.interiors else _clean(piece.shape, scale)
        found = None if cleaned is None else stand(cleaned, piece.edge, job, bed)
        if found is None:
            failing.append(piece)
            continue
        piece.edge, standing_now = found
        piece.outline = standing_now.outline
        piece.softened = standing_now.softened
    # Smallest first, each joined to the neighbour it shares most joint with.
    left_out: list[str] = []
    # Those of them smaller than the least a tile can be; the others have no
    # side they can stand on to print.
    small: set[str] = set()
    joined: list[str] = []
    failing.sort(key=lambda piece: piece.shape.area)
    for piece in failing:
        if _join(piece, pieces, shape, job, joint, bed, scale):
            joined.append(piece.name)
            pieces.remove(piece)
        else:
            left_out.append(piece.name)
            if _too_small(piece.shape, job):
                small.add(piece.name)
            pieces.remove(piece)
    kept = [piece for piece in pieces if piece.outline is not None]
    kept.sort(key=lambda piece: piece.order)
    counted: dict[int, int] = {}
    made: list[rt.Tile] = []
    for piece in kept:
        column = counted.get(piece.row, 0)
        counted[piece.row] = column + 1
        made.append(
            rt.Tile(
                piece.name,
                piece.row,
                column,
                piece.outline,
                piece.edge,
                part=piece.cut,
                size=piece.size,
                cut_from=piece.whole if piece.cut else None,
            )
        )
    problems: list[str] = []
    warnings: list[str] = []
    if not made:
        # The clay's own reason, and what brings a piece back (requested
        # 2026-12-07): a piece with no side to stand on, such as a whole
        # circle in one tile, needs more tiles, not a bigger outline.
        problems.append(
            "No piece inside the outline has a side it can stand on to print. More tiles "
            "across and up give the pieces straight sides to stand on."
            if any(name not in small for name in left_out)
            else "No piece inside the outline is big enough to print. Make the outline bigger."
        )
    if any(piece.softened for piece in kept):
        warnings.append(
            "Some part tiles at the outline have sides that lean far enough that the relief "
            "near them is softened as they print. Smaller tiles keep more of it."
        )
    if joined:
        many = len(joined) > 1
        warnings.append(
            rt.WallNotice(
                f"The {'pieces' if many else 'piece'} {_named_list(joined)} at the outline could "
                f"not stand to print alone, so {'they are' if many else 'it is'} joined to the "
                f"{'tiles' if many else 'tile'} beside {'them' if many else 'it'}.",
                "joined",
            )
        )
    if left_out:
        said = []
        tiny = [name for name in left_out if name in small]
        lying = [name for name in left_out if name not in small]
        for names, why in ((tiny, "small"), (lying, "side")):
            if not names:
                continue
            many = len(names) > 1
            it, them = ("they", "them") if many else ("it", "it")
            what = (
                f"{'are' if many else 'is'} too small to print"
                if why == "small"
                else f"{'have' if many else 'has'} no side {it} can stand on to print"
            )
            said.append(
                f"The {'pieces' if many else 'piece'} {_named_list(names)} at the outline "
                f"{what}, even joined to a tile beside {them}, so {it} "
                f"{'are' if many else 'is'} left out."
            )
        warnings.append(rt.WallNotice(" ".join(said), "omitted"))
    if parted and made:
        # A part of an outline in parts that holds no piece (requested
        # 2026-12-08), named by where it is, as the sheet names the parts.
        for number, ring in enumerate(rings, 1):
            part = shapely.Polygon(ring)
            if any(
                part.intersection(shapely.Polygon(tile.outline)).area > _DUST_MM2 for tile in made
            ):
                continue
            warnings.append(
                f"Part {number} of the outline, {float(ring[:, 0].min()) / grow:.0f} mm across "
                f"and {float(ring[:, 1].min()) / grow:.0f} mm up from the wall's bottom left, "
                "holds no piece that prints, so nothing is made there. Make it bigger or the "
                "tiles smaller."
            )
    sizes = [st.print_size(tile.edge, tile.box) for tile in made]
    return Cut(
        tiles=tuple(made),
        problems=tuple(problems),
        warnings=tuple(warnings),
        length=max((size[0] for size in sizes), default=0.0),
        rise=max((size[1] for size in sizes), default=0.0),
        left_out=tuple(left_out),
        joined=tuple(joined),
    )


def parts_of(plan: rt.WallPlan) -> list[tuple[float, float, list[str]]]:
    """Each part of an outline in parts (requested 2026-12-08): its box's left
    and bottom, fired millimetres from the wall's bottom left, and the names of
    the tiles cut by it, in the wall's order.  Empty for an outline of one part."""

    import shapely

    if not plan.outline_parts:
        return []
    shapes = [shapely.Polygon(ring) for ring in plan.outline_parts]
    names: list[list[str]] = [[] for _ in shapes]
    for tile in plan.tiles:
        piece = shapely.Polygon(tile.outline)
        overlap = [shape.intersection(piece).area for shape in shapes]
        names[int(np.argmax(overlap))].append(tile.name)
    return [
        (
            float(plan.fired(float(ring[:, 0].min()))),
            float(plan.fired(float(ring[:, 1].min()))),
            named,
        )
        for ring, named in zip(plan.outline_parts, names, strict=True)
    ]


def grid_tiles(
    job: rt.TileJob, pitch_u: float, pitch_v: float, tile_w: float, tile_h: float
) -> tuple[rt.Tile, ...]:
    """A wall of rectangles' grid as tiles, named as the grid names them, each
    standing on the edge its place gives it (relief_tiles.place_edge)."""

    digits = max(2, len(str(max(job.rows, job.columns))))
    tiles = []
    for row in range(job.rows):
        for column in range(job.columns):
            left, bottom = column * pitch_u, row * pitch_v
            right, top = left + tile_w, bottom + tile_h
            tiles.append(
                rt.Tile(
                    f"r{row + 1:0{digits}d}c{column + 1:0{digits}d}",
                    row,
                    column,
                    ((left, bottom), (right, bottom), (right, top), (left, top)),
                    rt.place_edge(job, row, column),
                )
            )
    return tuple(tiles)


def flat_note(job: rt.TileJob, tiles: Sequence[rt.Tile], keeps: Callable[[rt.Tile], bool]) -> str:
    """The note for part tiles at the outline too short for the groove, as part
    tiles at a wall's edge get it (clayline.shaped_hangers.shaped_hanger)."""

    from clayline.shaped_hangers import part_tiles_note

    flat = [tile.name for tile in tiles if tile.part and not keeps(tile)]
    if not flat:
        return ""
    bare = [
        row + 1
        for row in sorted({tile.row for tile in tiles})
        if all(not keeps(tile) for tile in tiles if tile.row == row)
    ]
    return part_tiles_note(job, flat, bare, where="outline")


__all__ = [
    "LEAST_SIDES",
    "MOST_SIDES",
    "SHAPE_KINDS",
    "Cut",
    "Standing",
    "balance_across",
    "clipped_backs",
    "cut_wall",
    "flat_note",
    "footprint",
    "grid_tiles",
    "hook_layers",
    "hook_run",
    "keeps_groove",
    "lip_room",
    "outline_points",
    "outline_region",
    "oval_points",
    "parts_of",
    "piece_groove",
    "piece_layers",
    "placed_rows",
    "polygonal",
    "rail_rows",
    "rail_runs",
    "region_key",
    "restand",
    "rounded_corners",
    "shape_points",
    "short_hook",
    "short_hooks",
    "smooth_points",
    "stand",
    "standing",
    "stays_on",
    "upright_choices",
    "whole_groove",
]
