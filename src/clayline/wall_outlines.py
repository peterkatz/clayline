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
its row, whenever every layer of the piece holds it (:func:`piece_groove`).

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


def outline_points(
    relief: rt.Relief, job: rt.TileJob, wall_w: float, wall_h: float, grow: float
) -> tuple[FloatArray | None, str | None]:
    """The wall's outline, printed, counter-clockwise, or None and the sentence
    that says why there is none.  None and no sentence for the rectangle."""

    import shapely
    from shapely.geometry.polygon import orient

    kind = job.outline
    if kind == "rectangle":
        return None, None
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
    return np.asarray(shape.exterior.coords, dtype=np.float64)[:-1], None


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
    )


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


def holds(job: rt.TileJob, piece: rt.Tile, groove: FloatArray | None, stand_on: str) -> bool:
    """Whether every layer of a cut piece holds a whole tile's groove with at
    least a coil of clay below and above it, as the whole tile's does."""

    from clayline.shaped_hangers import band

    if groove is None or piece.edge != stand_on or piece.edge not in rt.HANGER_EDGES:
        return False
    low, high = band(piece)
    half = job.coil_mm / 2.0
    return bool(
        low + half <= float(groove[:, 0].min()) + 1e-6
        and high - half >= float(groove[:, 0].max()) - 1e-6
    )


def keeps_groove(
    job: rt.TileJob,
    tile: rt.Tile,
    own_back: Callable[[int], FloatArray | None],
    grow: float,
) -> bool:
    """Whether a tile of a cleat or ledge wall keeps its groove: a whole tile as
    its wall's own rule says, a cut piece when it holds its whole tile's groove.
    ``own_back`` answers the back a whole tile of each size is built with."""

    from clayline.shaped_hangers import _groove, takes_hanger

    if job.design not in rt.HANGERS:
        return False
    if tile.cut_from is None:
        if takes_hanger(job):
            return _groove(job, tile, grow) is not None
        return own_back(tile.size) is not None
    whole = replace(tile, outline=tile.cut_from, edge=job.stand_on, cut_from=None)
    groove = whole_groove(job, whole, own_back(tile.size), grow)
    return holds(job, tile, groove, job.stand_on)


def piece_groove(plan: rt.WallPlan, piece: rt.Tile) -> FloatArray | None:
    """The groove a cut piece keeps, (height up the wall, out from the wall),
    printed: the groove of the whole tile it was cut from, when every layer of
    the piece holds it; otherwise None, and it hangs without one."""

    if piece.cut_from is None:
        raise ValueError(f"Tile {piece.name} was not cut by the outline.")
    whole = replace(piece, outline=piece.cut_from, edge=plan.job.stand_on, cut_from=None)
    groove = whole_groove(plan.job, whole, rt.back_for(plan, whole), plan.grow)
    if not holds(plan.job, piece, groove, plan.job.stand_on):
        return None
    return groove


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


def cut_wall(
    job: rt.TileJob,
    tiles: Sequence[rt.Tile],
    outline: FloatArray,
    *,
    joint: float,
    grow: float,
    bed: tuple[float, float],
) -> Cut:
    """Every tile cut by the wall's outline (docs/plan-wall-outlines.md, sections 3 to 5)."""

    import shapely

    shape = shapely.Polygon(outline)
    scale = max(float(np.ptp(outline[:, 0])), float(np.ptp(outline[:, 1])), 1.0)
    grown = shape.buffer(1e-7 * scale)
    pieces: list[_Piece] = []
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
        for number, part in enumerate(parts):
            name = tile.name if number == 0 else f"{tile.name}-{number + 1}"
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
        cleaned = _clean(piece.shape, scale)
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
    gap = joint / 2.0 + 1e-6 * scale
    failing.sort(key=lambda piece: piece.shape.area)
    for piece in failing:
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
            merged = region.intersection(shape)
            if merged.geom_type != "Polygon" or merged.is_empty:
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
            joined.append(piece.name)
            pieces.remove(piece)
            break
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
            f"The {'pieces' if many else 'piece'} {_named_list(joined)} at the outline could "
            f"not stand to print alone, so {'they are' if many else 'it is'} joined to the "
            f"{'tiles' if many else 'tile'} beside {'them' if many else 'it'}."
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
        warnings.append(" ".join(said))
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


def grid_tiles(
    job: rt.TileJob, pitch_u: float, pitch_v: float, tile_w: float, tile_h: float
) -> tuple[rt.Tile, ...]:
    """A wall of rectangles' grid as tiles, named as the grid names them."""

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
                    job.stand_on,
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
    "Cut",
    "Standing",
    "cut_wall",
    "flat_note",
    "footprint",
    "grid_tiles",
    "holds",
    "keeps_groove",
    "outline_points",
    "oval_points",
    "piece_groove",
    "smooth_points",
    "stand",
    "standing",
    "whole_groove",
]
