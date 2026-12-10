"""Openings in a wall, and tiles left out (requested 2026-12-08: real walls have
switches, sockets, mirrors and windows in them, and openings can turn a
covering into a screen; docs/plan-size-fields-and-outline-shapes.md, section
13.6).

**Openings.**  Each opening is a box, an oval or an even-sided polygon, with
its left, bottom, width, height and turn in fired millimetres from the wall's
bottom left, its sides and its round.  An opening never stretches: a socket
does not grow when the wall is retyped.  The wall is its outline less its
openings; openings that overlap join, and one that reaches the outline's edge
makes a notch there.

Tiles an opening does not touch are kept exactly as they were.  A tile an
opening cuts keeps what is left of it; a piece that keeps a hole, or that
stands on no edge, is split along the opening's sides carried out to the
tile's edges, into the fewest pieces that each stand, with no layer's turn
crossing the tile's hollow when it has one (:func:`cut`).  A strip too thin to
stand joins the tile beside it across the joint; where none can take it, the
wall stops and says how far to move the opening.

**Tiles left out.**  One point per gap, in shares of the wall's width and
height: the tile within half a joint of it is left out, after every cut and
join (:func:`leave_out`).  It keeps its name and no tile is renumbered.

Every length here is printed, in wall millimetres from the wall's bottom left,
unless it says fired.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

from clayline import relief_tiles as rt

FloatArray = np.ndarray

# The kinds an opening may be, as the Outline view's Box, Ring and Polygon make them.
OPENING_KINDS = ("box", "oval", "polygon")
# A polygon's sides, as Draw in Clay's Polygon takes them.
LEAST_SIDES = 3
MOST_SIDES = 12
# How many times a piece is split again when a piece of it still keeps a hole
# or stands on no edge (two openings in one tile).
_SPLIT_DEPTH = 3
# Where the opening's sides carried out to a tile's edges leave a piece that
# still stands on no edge (a turned polygon, openings that overlap), the
# piece is cut again through the corners of the openings beside it, up to
# this many times, trying at most this many ways of standing a piece.
_SEARCH_DEPTH = 4
_SEARCH_TRIES = 800
# Pieces of clay smaller than this, in square millimetres, are only rounding.
_DUST_MM2 = 1e-3
# Two corners of a piece nearer than this, in millimetres, are one.
_SPECK_MM = 1e-2
# How many strips joined to a neighbour the warnings name, one sentence each.
_NAMED = 4

NO_WALL = "This opening leaves no wall. Make it smaller."
NO_WALL_MANY = "These openings leave no wall. Make them smaller."
INSIDE_OPENING = "This place is inside an opening."
GAP_GONE = "A tile you left out is gone: the opening covers its place now."
GAP_OUTSIDE = "A tile you left out is gone: the outline leaves its place off the wall now."
ALL_LEFT_OUT = "Every tile is left out. Put one back to save the wall."


# ------------------------------------------------------------------ an opening


def shape_of(opening: Mapping[str, Any]) -> dict[str, Any]:
    """An opening as the outline shapes' dict (clayline.wall_outlines.shape_points)
    on a wall one millimetre wide and tall: its middle and its size before it is
    turned, in fired millimetres.  A polygon's width and height are those of the
    oval its corners lie on, as a polygon of the outline's shapes."""

    left, bottom = float(opening["left"]), float(opening["bottom"])
    width, height = float(opening["width"]), float(opening["height"])
    shape: dict[str, Any] = {
        "kind": opening["kind"],
        "x": left + width / 2.0,
        "y": bottom + height / 2.0,
        "w": width,
        "h": height,
        "turn": float(opening.get("turn", 0.0) or 0.0),
    }
    if opening["kind"] != "oval":
        shape["round"] = float(opening.get("round", 0.0) or 0.0)
    if opening["kind"] == "polygon":
        shape["sides"] = int(opening.get("sides", 6))
    return shape


def opening_points(opening: Mapping[str, Any], grow: float) -> FloatArray:
    """An opening's corners, printed, counter-clockwise: the outline shapes'
    own line (clayline.wall_outlines.shape_points), grown for the shrinkage."""

    from clayline.wall_outlines import shape_points

    return shape_points(shape_of(opening), grow, grow)


def read(sent: Any) -> tuple[dict[str, Any], ...] | None:
    """Openings as a job carries them, each with only the keys its kind reads;
    None for none.  Raises ValueError for one Clayline can't read."""

    if sent is None:
        return None
    if not isinstance(sent, list | tuple):
        raise ValueError("openings must be a list")
    made: list[dict[str, Any]] = []
    for item in sent:
        if not isinstance(item, Mapping) or item.get("kind") not in OPENING_KINDS:
            raise ValueError("an opening must be a box, an oval or a polygon")
        kind = item["kind"]
        numbers: dict[str, float] = {}
        for key in ("left", "bottom", "width", "height", "turn", "round"):
            value = item.get(key, 0.0 if key in ("turn", "round") else None)
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise ValueError(f"an opening's {key} must be a number")
            if not math.isfinite(float(value)):
                raise ValueError(f"an opening's {key} must be a number")
            numbers[key] = float(value)
        if not (numbers["width"] > 0.0 and numbers["height"] > 0.0):
            raise ValueError("an opening needs some size")
        opening: dict[str, Any] = {"kind": kind, **numbers}
        if kind == "oval":
            del opening["round"]
        else:
            opening["round"] = min(max(opening["round"], 0.0), 1.0)
        if kind == "polygon":
            sides = item.get("sides", 6)
            if (
                isinstance(sides, bool)
                or not isinstance(sides, int | float)
                or sides != int(sides)
                or not LEAST_SIDES <= sides <= MOST_SIDES
            ):
                raise ValueError("a polygon has three to twelve sides")
            opening["sides"] = int(sides)
        made.append(opening)
    return tuple(made) or None


def read_gaps(sent: Any) -> tuple[tuple[float, float], ...] | None:
    """Tiles left out as a job carries them: one (across, up) point each, in
    shares of the wall's width and height; None for none.  Raises ValueError
    for a point Clayline can't read."""

    if sent is None:
        return None
    if not isinstance(sent, list | tuple):
        raise ValueError("gaps must be a list")
    points = []
    for item in sent:
        if not (isinstance(item, list | tuple) and len(item) == 2):
            raise ValueError("a gap is a point")
        pair = []
        for value in item:
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise ValueError("a gap is a point")
            if not math.isfinite(float(value)):
                raise ValueError("a gap is a point")
            pair.append(float(value))
        points.append((pair[0], pair[1]))
    return tuple(points) or None


def opens(job: rt.TileJob) -> bool:
    """Whether a job has openings."""

    return bool(job.openings)


def cuts(job: rt.TileJob) -> bool:
    """Whether a wall's tiles are cut: by an outline that is not the rectangle,
    or by openings (requested 2026-12-08)."""

    return job.outline != "rectangle" or opens(job)


# --------------------------------------------------------- the openings joined


@dataclass(frozen=True)
class Hole:
    """Openings joined where they overlap, printed: the shape as made (it may
    reach past the wall), and the numbers of the openings in it, from 1."""

    shape: Any
    members: tuple[int, ...]

    @property
    def number(self) -> int:
        return self.members[0]


def holes(job: rt.TileJob, grow: float) -> list[Hole]:
    """A job's openings joined where they overlap, in the order of their first
    member."""

    import shapely

    shapes = []
    for opening in job.openings or ():
        made = shapely.Polygon(opening_points(opening, grow))
        if not made.is_valid:
            made = made.buffer(0)
        shapes.append(made)
    if not shapes:
        return []
    joined = shapely.union_all(shapes)
    parts = [part for part in getattr(joined, "geoms", [joined]) if part.geom_type == "Polygon"]
    found = []
    for part in parts:
        members = tuple(
            number
            for number, made in enumerate(shapes, 1)
            if made.intersection(part).area > _DUST_MM2
        )
        if members:
            found.append(Hole(part, members))
    found.sort(key=lambda hole: hole.members)
    return found


def reach(job: rt.TileJob, wall_w: float, wall_h: float, grow: float, within: Any = None) -> bool:
    """Whether any of a job's openings reaches the wall's box, printed: one that
    lies wholly past its edge cuts nothing, so the wall is planned, deepened
    and hung as it is with none, and only the words beside the opening say
    where it is (found 2026-12-09: an opening past the wall's right edge made
    the rails stop short of it).  ``within``, when given, is the region on
    the wall the openings must reach instead, such as an outline the tiles
    were cut to as they were laid."""

    import shapely

    if not job.openings:
        return False
    box = shapely.box(0.0, 0.0, wall_w, wall_h) if within is None else within
    return any(hole.shape.intersection(box).area > _DUST_MM2 for hole in holes(job, grow))


def _past(shape: Any, wall_w: float, wall_h: float, number: int) -> str:
    """Where an opening that misses the wall lies, in the words beside it."""

    left, bottom, right, top = shape.bounds
    if left >= wall_w:
        return f"Opening {number} is past the wall's right edge now. Move it, or widen the wall."
    if bottom >= wall_h:
        return (
            f"Opening {number} is past the wall's top edge now. Move it, or make the wall taller."
        )
    if right <= 0.0:
        return f"Opening {number} is past the wall's left edge. Move it onto the wall."
    if top <= 0.0:
        return f"Opening {number} is past the wall's bottom edge. Move it onto the wall."
    return f"Opening {number} lies outside the outline, so it cuts nothing. Move it onto the wall."


@dataclass(frozen=True)
class Opened:
    """A wall's outline less its openings, and what to say about them."""

    region: Any  # the wall left, a shapely polygon or several
    holes: tuple[Hole, ...]  # the joined openings that reach the wall
    problems: tuple[str, ...]
    warnings: tuple[str, ...]
    # Each opening's own words, by its number from 1: what is said beside it.
    says: dict[int, str] = field(default_factory=dict)
    # The wall before its openings were cut, a shapely polygon or several.
    outer: Any = None


def opened(job: rt.TileJob, wall: Any, wall_w: float, wall_h: float, grow: float) -> Opened:
    """The wall left once its openings are cut from ``wall`` (its outline, a
    shapely polygon or several, printed), with the refusals and words said."""

    import shapely

    everything = holes(job, grow)
    box = shapely.box(0.0, 0.0, wall_w, wall_h)
    says: dict[int, str] = {}
    warnings: list[str] = []
    for number, opening in enumerate(job.openings or (), 1):
        made = shapely.Polygon(opening_points(opening, grow))
        if not made.is_valid:
            made = made.buffer(0)
        if made.intersection(box).area <= _DUST_MM2 or made.intersection(wall).area <= _DUST_MM2:
            words = _past(made, wall_w, wall_h, number)
            says[number] = words
            warnings.append(words)
    reaching = tuple(hole for hole in everything if hole.shape.intersection(wall).area > _DUST_MM2)
    if not reaching:
        return Opened(wall, (), (), tuple(warnings), says, wall)
    left = wall.difference(shapely.union_all([hole.shape for hole in reaching]))
    problems: list[str] = []
    if left.is_empty or left.area <= _DUST_MM2:
        many = len(job.openings or ()) > 1
        problems.append(NO_WALL_MANY if many else NO_WALL)
        for hole in reaching:
            for number in hole.members:
                says[number] = NO_WALL
    return Opened(left, reaching, tuple(problems), tuple(warnings), says, wall)


# ------------------------------------------------------------- standing a piece


def _tidy(shape: Any, scale: float) -> Any:
    """A piece without corners a hair apart (clayline.graded_shapes._tidy)."""

    import shapely

    tidied = shapely.remove_repeated_points(shape, max(1e-6 * scale, _SPECK_MM))
    if tidied.geom_type != "Polygon" or tidied.is_empty or not tidied.is_valid:
        return shape
    return tidied


# How a piece stands: its edge, its outline as it prints, whether any of it is
# softened, its own angle with the height its level top leaves out (None on an
# edge of its box), and whether a layer's turn crosses it from front to back.
Stood = tuple[str, tuple[tuple[float, float], ...], bool, "tuple[float, float] | None", bool]


def _stands(
    shape: Any,
    first: str,
    job: rt.TileJob,
    bed: tuple[float, float],
    joint: float,
    scale: float,
    edge_line: Any,
    hollow: bool,
    *,
    thin: bool = False,
) -> Stood | None:
    """How a piece stands to print (``Stood``), or None.

    On an edge of its box first, ``first`` tried first: with no layer's turn
    crossing it from front to back if it can, and never so on a tile with a
    hollow (requested 2026-12-08: every piece round an opening prints, none
    over air), then with nothing softened.  A tip it cuts back may only reach the
    wall's own edge or an opening, or with ``thin`` be thinner than half a
    coil anywhere, the last thing tried once no neighbour takes the piece
    whole, as a piece cut to fit where tile sizes meet may
    (clayline.graded_shapes._stands).  Failing every edge of its box, it
    stands on a straight side of its own at that side's angle, as such a
    piece does."""

    from clayline import smooth_tiles as sm
    from clayline import tile_sag
    from clayline import wall_outlines as wo
    from clayline.graded_shapes import _cut_back_fine

    if shape.geom_type != "Polygon" or shape.interiors or shape.is_empty:
        return None
    tidied = _tidy(shape, scale)
    cleaned = wo._clean(tidied, scale)
    if cleaned is None:
        return None
    # A layer's end that steps in further than a coil may sit from the clay
    # below lays the middle of its turn over the tile's hollow, and Mesh
    # Mode's last check warns of it (measured 2026-12-09: a piece round a
    # turned opening on hexagons stepped in 4.12 mm a layer, past 4.0 mm), so
    # it counts as crossing, as a step of a whole coil does.
    over = tile_sag.sag_limit(job.coil_mm, None)
    found: list[tuple[tuple[bool, bool, int], str, wo.Standing, bool]] = []
    for order, edge in enumerate(wo._edges(first)):
        standing = wo.standing(cleaned, edge, job, bed)
        if standing is None:
            continue
        crossing = standing.crossing or standing.inward > over + 1e-9
        if hollow and crossing:
            continue
        if not (
            wo.prints_whole(standing, tidied)
            or _cut_back_fine(tidied, standing.outline, edge_line, job.coil_mm, thin=thin)
        ):
            continue
        found.append(((crossing, standing.softened, order), edge, standing, crossing))
    if found:
        _key, edge, standing, crossing = min(found, key=lambda item: item[0])
        return edge, standing.outline, standing.softened, None, crossing
    convex = tidied.convex_hull.area <= tidied.area * (1.0 + 1e-9) + 1e-9
    own = sm.stand(np.asarray(cleaned, dtype=np.float64), job, joint, bent=not convex)
    # Its level top may leave out no more than a part tile's of a wall that
    # changes size smoothly may (clayline.smooth_tiles: half a joint, or a
    # quarter of a coil), and the wall says how much (:func:`cut`).
    if (
        isinstance(own, sm.Standing)
        and own.length <= bed[0] + 1e-6
        and own.rise <= bed[1] + 1e-6
        and own.lost <= max(joint / 2.0, job.coil_mm / 4.0) + 1e-9
    ):
        return own.edge, cleaned, False, (float(own.angle), float(own.lost)), False
    return None


# ----------------------------------------------------------- splitting a piece


def _lines(hole: Any) -> tuple[float, float, float, float]:
    """Where an opening's sides are carried out to a tile's edges: two upright
    lines and two level ones, through the points of its outline furthest
    towards each corner of the wall.  For a box these are its sides; for a
    round opening the points where its edge runs at half a right angle, so a
    piece beside it steps along its curve no more than a layer a layer."""

    points = np.asarray(hole.exterior.coords, dtype=np.float64)[:-1]

    def furthest(direction: tuple[float, float]) -> FloatArray:
        reach = points @ np.asarray(direction, dtype=np.float64)
        most = float(reach.max())
        near = points[reach >= most - 1e-6 * max(1.0, abs(most))]
        # Along a side that runs the corner's way, its middle.
        return near.mean(axis=0)

    top_left, top_right = furthest((-1.0, 1.0)), furthest((1.0, 1.0))
    bottom_right, bottom_left = furthest((1.0, -1.0)), furthest((-1.0, -1.0))
    left = (top_left[0] + bottom_left[0]) / 2.0
    right = (top_right[0] + bottom_right[0]) / 2.0
    bottom = (bottom_left[1] + bottom_right[1]) / 2.0
    top = (top_left[1] + top_right[1]) / 2.0
    return left, right, bottom, top


def _polygons(shape: Any) -> list[Any]:
    return [
        part
        for part in getattr(shape, "geoms", [shape])
        if part.geom_type == "Polygon" and part.area > _DUST_MM2
    ]


def _splits(piece: Any, hole: Any, hollow: bool) -> list[list[Any]]:
    """The ways a piece may be split along one opening's sides carried out to
    its edges, fewest pieces first: with no hollow to cross, the pinwheel's
    two L pieces, either hand; then full-height strips either side of the
    opening with blocks above and below, and full-width bands above and below
    with blocks either side (requested 2026-12-08)."""

    import shapely

    left, right, bottom, top = _lines(hole)
    x0, y0, x1, y1 = piece.bounds
    x0, y0, x1, y1 = x0 - 1.0, y0 - 1.0, x1 + 1.0, y1 + 1.0
    found: list[list[Any]] = []
    if not hollow:
        for one in (
            shapely.union_all([shapely.box(x0, y0, left, y1), shapely.box(x0, y0, right, bottom)]),
            shapely.union_all([shapely.box(right, y0, x1, y1), shapely.box(left, y0, x1, bottom)]),
        ):
            first = piece.intersection(one)
            found.append(_polygons(first) + _polygons(piece.difference(one)))
    tall = []
    for low, high in ((x0, left), (left, right), (right, x1)):
        if high > low:
            tall.extend(_polygons(piece.intersection(shapely.box(low, y0, high, y1))))
    wide = []
    for low, high in ((y0, bottom), (bottom, top), (top, y1)):
        if high > low:
            wide.extend(_polygons(piece.intersection(shapely.box(x0, low, x1, high))))
    found.extend([tall, wide])
    # A split that changes nothing is no split.
    found = [split for split in found if len(split) > 1]
    found.sort(key=len)
    return found


# ------------------------------------------------------------------ the cutting


@dataclass
class _Bit:
    """A piece being made: where it came from, its shape, and how it stands."""

    tile: rt.Tile  # the tile it is of
    order: tuple[int, int]
    shape: Any
    edge: str
    near: int  # the number of the opening it lies beside, 0 for none
    outline: tuple[tuple[float, float], ...] | None = None
    angle: tuple[float, float] | None = None
    softened: bool = False
    kept: bool = False  # a tile no opening touched, kept as it was
    took: bool = False  # a tile that took in a strip


@dataclass(frozen=True)
class Cut:
    """A wall's tiles cut by its openings, and what to tell the potter."""

    tiles: tuple[rt.Tile, ...]
    problems: tuple[str, ...]
    warnings: tuple[str, ...]
    # The tiles split so no piece keeps a hole or stands on no edge, the
    # strips joined to a tile beside them (each strip's tile and the tile it
    # joined), and the tiles wholly inside an opening.
    split: tuple[str, ...] = ()
    joined: tuple[tuple[str, str], ...] = ()
    covered: tuple[str, ...] = ()
    # The tiles a crumb too small to print was left out of.
    crumbs: tuple[str, ...] = ()
    softened: bool = False
    says: dict[int, str] = field(default_factory=dict)


def hollow(job: rt.TileJob, body: float) -> bool:
    """Whether a wall's tiles have a hollow a layer's turn could cross from front
    to back: hollow inside, and more than two coils from the wall to the face,
    so the face's coil and the back's do not touch (a one-line tile, Ribs or
    Solid, or a flat tile two coils deep, has none; a cleat's or ledge's
    groove leaves one behind its band)."""

    if job.design == "line" or job.interior != "hollow":
        return False
    return body > 2.0 * job.coil_mm + 1e-6


def _score(found: list[tuple[Any, Stood | None]]) -> tuple[int, float, int, int]:
    """How good a way of making a piece is, the least best: fewest pieces that
    stand on no edge, then the least of them, then fewest with a layer's turn
    crossing the tile (Mesh Mode's own last check warns on such a piece of a
    tile with no hollow where it narrows past an opening: measured
    2026-12-09), then fewest pieces."""

    failing = [shape for shape, stood in found if stood is None]
    crossing = sum(1 for _shape, stood in found if stood is not None and stood[4])
    return len(failing), sum(shape.area for shape in failing), crossing, len(found)


def cut(
    job: rt.TileJob,
    tiles: Sequence[rt.Tile],
    walls: Opened,
    *,
    joint: float,
    grow: float,
    bed: tuple[float, float],
    hollow: bool,
) -> Cut:
    """Every tile cut by the wall's openings (requested 2026-12-08, module
    docstring).  Tiles no opening touches come back exactly as they were."""

    import shapely

    reaching = walls.holes
    union = shapely.union_all([hole.shape for hole in reaching])
    edge_line = walls.region.boundary
    every = np.concatenate([np.asarray(tile.outline, dtype=np.float64) for tile in tiles])
    scale = max(float(np.ptp(every[:, 0])), float(np.ptp(every[:, 1])), 1.0)
    reach = 1e-7 * scale

    def beside(shape: Any) -> int:
        nearest = min(reaching, key=lambda hole: hole.shape.distance(shape))
        return nearest.number

    known: dict[tuple[Any, ...], Any] = {}
    tries = [0]
    # The way the layers of the tile being cut run, in degrees from the wall's
    # right: a tile that stands at its own angle (Smoothly, a piece where tile
    # sizes meet) is cut along and across its own layers, so each piece's top
    # stays level with the edge it stands on.
    frame = [0.0]

    def turned(shape: Any, back: bool = False) -> Any:
        from shapely import affinity

        if not frame[0]:
            return shape
        return affinity.rotate(shape, frame[0] if back else -frame[0], origin=(0.0, 0.0))

    def key(shape: Any) -> tuple[Any, ...]:
        return (tuple(np.round(shape.bounds, 4)), round(float(shape.area), 3))

    def stood(shape: Any, first: str) -> Stood | None:
        found = ("stood", key(shape), first)
        if found not in known:
            tries[0] += 1
            known[found] = _stands(shape, first, job, bed, joint, scale, edge_line, hollow)
        return known[found]

    def near_holes(shape: Any) -> list[Hole]:
        return sorted(
            (hole for hole in reaching if hole.shape.distance(shape) <= reach + 1e-9),
            key=lambda hole: -hole.shape.buffer(reach).intersection(shape.envelope).area,
        )

    def resolve(shape: Any, first: str, depth: int) -> list[tuple[Any, Stood | None]]:
        # The best way to make a piece: whole, or split, and its parts again.
        here = stood(shape, first)
        if here is not None and not here[4]:
            return [(shape, here)]
        best: list[tuple[Any, Stood | None]] = [(shape, here)]
        if depth <= 0:
            return best
        for hole in near_holes(shape):
            for split in framed_splits(shape, hole):
                found: list[tuple[Any, Stood | None]] = []
                for part in split:
                    found.extend(resolve(part, first, depth - 1))
                if _score(found) < _score(best):
                    best = found
                if _score(best)[:3] == (0, 0.0, 0):
                    return best
        return best

    def framed_splits(shape: Any, hole: Hole) -> list[list[Any]]:
        splits = _splits(turned(shape), turned(hole.shape), hollow)
        if not frame[0]:
            return splits
        return [[turned(part, back=True) for part in split] for split in splits]

    def lines_for(shape: Any) -> list[tuple[int, float]]:
        # Upright and level lines through the corners of the openings beside
        # a piece, their furthest points and where their edge runs at half a
        # right angle, each at least a coil inside the piece; along and across
        # the tile's own layers for a tile at its own angle.
        x0, y0, x1, y1 = turned(shape).bounds
        found: list[list[float]] = [[], []]
        for hole in near_holes(shape):
            seen = turned(hole.shape)
            left, right, bottom, top = _lines(seen)
            hx0, hy0, hx1, hy1 = seen.bounds
            found[0] += [left, right, hx0, hx1]
            found[1] += [bottom, top, hy0, hy1]
            simple = seen.simplify(job.coil_mm, preserve_topology=True)
            for across, up in np.asarray(simple.exterior.coords, dtype=np.float64)[:-1]:
                found[0].append(float(across))
                found[1].append(float(up))
        lines: list[tuple[int, float]] = []
        for axis, (low, high) in enumerate(((x0, x1), (y0, y1))):
            kept: list[float] = []
            for value in found[axis]:
                if low + job.coil_mm < value < high - job.coil_mm and all(
                    abs(value - other) > 0.5 for other in kept
                ):
                    kept.append(value)
            lines += [(axis, value) for value in kept]
        return lines

    def cut_at(shape: Any, axis: int, value: float) -> list[Any]:
        if frame[0]:
            return [turned(part, back=True) for part in cut_at_frame(turned(shape), axis, value)]
        return cut_at_frame(shape, axis, value)

    def cut_at_frame(shape: Any, axis: int, value: float) -> list[Any]:
        x0, y0, x1, y1 = shape.bounds
        x0, y0, x1, y1 = x0 - 1.0, y0 - 1.0, x1 + 1.0, y1 + 1.0
        halves = (
            (shapely.box(x0, y0, value, y1), shapely.box(value, y0, x1, y1))
            if axis == 0
            else (shapely.box(x0, y0, x1, value), shapely.box(x0, value, x1, y1))
        )
        parts: list[Any] = []
        for half in halves:
            parts.extend(_polygons(shape.intersection(half)))
        return parts

    def search(shape: Any, first: str, depth: int) -> list[tuple[Any, Stood | None]]:
        # The fewest pieces a piece makes, each standing with no layer's turn
        # crossing it, cut along upright and level lines through the corners
        # of the openings beside it (requested 2026-12-08: a piece that would
        # keep a hole or stands on no edge is split along the opening's
        # sides carried out to the tile's edges).
        here = stood(shape, first)
        if here is not None and not here[4]:
            return [(shape, here)]
        found_key = ("search", key(shape), first, depth, frame[0])
        if found_key in known:
            return known[found_key]
        best: list[tuple[Any, Stood | None]] = [(shape, here)]
        if depth > 0 and tries[0] < _SEARCH_TRIES:
            for axis, value in lines_for(shape):
                parts = cut_at(shape, axis, value)
                if len(parts) < 2:
                    continue
                made: list[tuple[Any, Stood | None]] = []
                for part in parts:
                    made.extend(search(part, first, depth - 1))
                if _score(made) < _score(best):
                    best = made
                if tries[0] >= _SEARCH_TRIES:
                    break
        known[found_key] = best
        return best

    def options(shape: Any, first: str) -> list[list[tuple[Any, Stood | None]]]:
        # Every way to make a piece cut by an opening, the best first: whole
        # when it stands, else each split with its parts made their best way.
        here = stood(shape, first)
        if here is not None and not here[4]:
            return [[(shape, here)]]
        found = [[(shape, here)]]
        for hole in near_holes(shape):
            for split in framed_splits(shape, hole):
                made: list[tuple[Any, Stood | None]] = []
                for part in split:
                    made.extend(resolve(part, first, _SPLIT_DEPTH - 1))
                found.append(made)
                # The split as it is too, its parts not cut again, so a strip
                # the whole height of the tile beside an opening may join the
                # tile across the joint whole (found 2026-12-09: a round
                # opening 0.5 to 10 mm from a joint was refused, its strip cut
                # into a short piece that sticks out of the tile it joins).
                plain = [(part, stood(part, first)) for part in split]
                if len(plain) != len(made):
                    found.append(plain)
        found.sort(key=_score)
        if _score(found[0])[:3] != (0, 0.0, 0):
            # The sides carried straight out leave a piece standing on no
            # edge: cut it again through the openings' corners.
            tries[0] = 0
            found.append(search(shape, first, _SEARCH_DEPTH))
            found.sort(key=_score)
        return found

    bits: list[_Bit] = []
    covered: list[str] = []
    # Each piece an opening left of a tile, with every way it may be made.
    units: list[tuple[int, int, list[list[tuple[Any, Stood | None]]]]] = []
    for index, tile in enumerate(tiles):
        region = shapely.Polygon(tile.outline)
        if region.distance(union) > reach or region.intersection(union).area <= _DUST_MM2:
            bits.append(_Bit(tile, (index, 0), region, tile.edge, 0, tile.outline, kept=True))
            continue
        left = _polygons(region.difference(union))
        if not left:
            covered.append(tile.name)
            continue
        for number, part in enumerate(left):
            frame[0] = float(tile.angle or 0.0)
            units.append((index, number, options(part, tile.edge)))

    def laid(index: int, number: int, way: list[tuple[Any, Stood | None]]) -> list[_Bit]:
        tile = tiles[index]
        made = []
        for shape, standing in way:
            bit = _Bit(tile, (index, number), shape, tile.edge, beside(shape))
            if standing is not None:
                bit.edge, bit.outline, bit.softened, bit.angle = standing[:4]
            made.append(bit)
        return made

    for index, number, ways in units:
        bits.extend(laid(index, number, ways[0]))

    # A piece that stands on no edge joins the tile beside it it shares most
    # joint with, the smallest first: a strip between an opening and a joint
    # joins the tile across the joint.  Each way of making the piece it came
    # from is tried, the best first, until every such piece of it joins.
    joined: list[tuple[str, str]] = []
    besides: list[int] = []
    stuck: list[_Bit] = []
    split: set[str] = set()
    order = sorted(
        units,
        key=lambda unit: sum(shape.area for shape, standing in unit[2][0] if standing is None),
    )
    for index, number, ways in order:
        mine = [bit for bit in bits if bit.order == (index, number) and not bit.kept]
        if all(bit.outline is not None for bit in mine):
            if len(mine) > 1:
                split.add(tiles[index].name)
            continue
        others = [bit for bit in bits if bit.order != (index, number) or bit.kept]
        done = None
        for way in ways:
            own = laid(index, number, way)
            tried = _join_all(own, others, walls.region, job, joint, bed, scale, edge_line, hollow)
            if tried is not None:
                done = (own, *tried)
                break
        if done is None:
            stuck.extend(bit for bit in mine if bit.outline is None)
            continue
        own, changes, took = done
        bits = [changes.get(id(bit), bit) for bit in others] + [
            bit for bit in own if bit.outline is not None
        ]
        for strip, other in took:
            joined.append((strip.tile.name, other.tile.name))
            besides.append(strip.near)
        if sum(1 for bit in own if bit.outline is not None) > 1:
            split.add(tiles[index].name)

    # A piece no neighbour takes whole may still stand alone with only a tip
    # thinner than half a coil cut back, as a piece cut to fit where tile
    # sizes meet may: no coil could lay that tip anyway (measured 2026-12-09:
    # every piece left standing on no edge round a box opening on hexagons
    # was a sliver above or below the opening whose one edge to stand on
    # narrows to such a tip at the tile's corner).
    for bit in list(stuck):
        alone = _stands(bit.shape, bit.edge, job, bed, joint, scale, edge_line, hollow, thin=True)
        if alone is None:
            continue
        # A tip, no bigger than a coil's square: never a strip cut back
        # mid-wall, which would leave a gap wider than a joint.
        printed = shapely.Polygon(alone[1]).buffer(1e-6 * scale, join_style="mitre")
        if any(
            part.area > job.coil_mm * job.coil_mm and part.distance(edge_line) > 1e-6 * scale
            for part in _polygons(bit.shape.difference(printed))
        ):
            continue
        bit.edge, bit.outline, bit.softened, bit.angle = alone[:4]
        stuck.remove(bit)
    for index, number, _ways in units:
        mine = [bit for bit in bits if bit.order == (index, number) and not bit.kept]
        if len(mine) > 1 and all(bit.outline is not None for bit in mine):
            split.add(tiles[index].name)

    # A crumb of clay under four coils every way, which no neighbour takes,
    # is left out, as an outline leaves out a piece too small to print;
    # where no neighbour takes a bigger piece, the wall stops, once an opening.
    problems: list[str] = []
    says: dict[int, str] = {}
    crumbs: list[str] = []
    # Crumbs that don't reach an opening, where a split cuts a tile's point
    # off a coil or so from it: the opening is not bigger there, the wall is
    # bare (found 2026-12-09: two hexagons' bottom points left out 6 mm
    # below a round opening were said to make the opening bigger).
    apart: list[str] = []
    least = 4.0 * job.coil_mm
    for bit in stuck:
        left, bottom, right, top = bit.shape.bounds
        if max(right - left, top - bottom) < least:
            crumbs.append(bit.tile.name)
            if bit.shape.distance(union) > reach + 1e-6 * scale:
                apart.append(bit.tile.name)
            if bit in bits:
                bits.remove(bit)
            continue
        if bit.near not in says:
            # How far the opening is from the wall's own edge beside the
            # piece, when the piece reaches that edge: only a strip between
            # the two is one moving the opening in can thicken.
            to_edge = None
            hole = next((one for one in reaching if one.number == bit.near), None)
            if hole is not None and walls.outer is not None:
                edge_here = walls.outer.boundary.intersection(bit.shape.buffer(joint))
                if not edge_here.is_empty:
                    to_edge = float(hole.shape.distance(edge_here))
            words = _stuck_words(bit, job, bed, grow, joint, to_edge)
            says[bit.near] = words.replace(f"Opening {bit.near}", "This opening", 1)
            problems.append(words)
        if bit in bits:
            bits.remove(bit)

    # Each tile's pieces named: the first, from the bottom left, keeps its
    # name, the rest are -2, -3 ... as an outline names the pieces it cuts,
    # skipping a name another piece of the wall already has (an outline may
    # have made a -2 of the same tile), so no print file overwrites another.
    made: list[tuple[tuple[int, int], rt.Tile]] = []
    by_tile: dict[int, list[_Bit]] = {}
    for bit in bits:
        if bit.outline is not None:
            by_tile.setdefault(bit.order[0], []).append(bit)
    taken = {tile.name for tile in tiles}
    named: dict[int, str] = {}
    # A piece's corners on the wall's own edges lie exactly on them: a piece
    # turned to stand and back may come out a hair past (found 2026-12-09:
    # a strip joined to the tile at the wall's left, stood on its bottom,
    # came back a hair below the wall and its print file was refused).
    least_x, least_y, most_x, most_y = (
        walls.outer if walls.outer is not None else walls.region
    ).bounds
    for index, own in sorted(by_tile.items()):
        own.sort(key=lambda bit: (bit.shape.bounds[1], bit.shape.bounds[0]))
        suffix = 1
        for number, bit in enumerate(own):
            tile = bit.tile
            if bit.kept and not bit.took:
                made.append(((index, number), tile))
                continue
            name = tile.name
            if number:
                suffix += 1
                while f"{tile.name}-{suffix}" in taken:
                    suffix += 1
                name = f"{tile.name}-{suffix}"
                taken.add(name)
            assert bit.outline is not None
            named[id(bit)] = name
            made.append(
                (
                    (index, number),
                    rt.Tile(
                        name,
                        tile.row,
                        tile.column,
                        tuple(
                            (min(max(x, least_x), most_x), min(max(y, least_y), most_y))
                            for x, y in bit.outline
                        ),
                        bit.edge,
                        part=True,
                        size=tile.size,
                        cut_from=tile.cut_from if tile.cut_from is not None else tile.outline,
                        angle=None if bit.angle is None else bit.angle[0],
                    ),
                )
            )
    made.sort(key=lambda item: item[0])
    warnings: list[str] = []
    # Said where a strip joins another tile across a joint; a piece taken
    # back into its own tile is only its tile cut another way.
    across = [
        (near, name) for near, (strip, name) in zip(besides, joined, strict=True) if strip != name
    ]
    if across:
        sentences = list(
            dict.fromkeys(
                f"The strip beside opening {near} joins tile {name}." for near, name in across
            )
        )
        if len(sentences) > _NAMED:
            rest = len(sentences) - _NAMED
            sentences = [
                *sentences[:_NAMED],
                f"{rest} more {'strips' if rest > 1 else 'strip'} beside the openings "
                f"{'join' if rest > 1 else 'joins'} the tiles beside them.",
            ]
        warnings.append(" ".join(sentences))
    beside_crumbs = list(crumbs)
    for name in apart:
        beside_crumbs.remove(name)
    if beside_crumbs:
        names = list(dict.fromkeys(beside_crumbs))
        many = len(names) > 1
        listed = ", ".join(names[:-1]) + f" and {names[-1]}" if many else names[0]
        if len(names) > _NAMED:
            listed = f"{', '.join(names[:_NAMED])} and {len(names) - _NAMED} more"
        warnings.append(
            f"A piece of {'tiles' if many else 'tile'} {listed} beside the "
            f"{'openings' if len(reaching) > 1 else 'opening'} is too small to print, even "
            f"joined to a tile beside it, so {'each is' if many else 'it is'} left out: the "
            f"{'openings are' if len(reaching) > 1 else 'opening is'} that much bigger there."
        )
    if apart:
        names = list(dict.fromkeys(apart))
        many = len(names) > 1
        listed = ", ".join(names[:-1]) + f" and {names[-1]}" if many else names[0]
        if len(names) > _NAMED:
            listed = f"{', '.join(names[:_NAMED])} and {len(names) - _NAMED} more"
        warnings.append(
            f"A piece of {'tiles' if many else 'tile'} {listed} near the "
            f"{'openings' if len(reaching) > 1 else 'opening'} is too small to print, even "
            f"joined to a tile beside it, so {'each is' if many else 'it is'} left out and the "
            f"wall is bare there."
        )
    # A sliver of a piece by an opening too narrow for a coil, a tip or a
    # strip along the opening, prints cut back, as at an outline, so the
    # opening is that much bigger there: said, with the most it is, as a
    # crumb left out is (found 2026-12-09: on hexagons a round opening's
    # piece lost 21 mm² unsaid, and a box's lost a strip 2.5 mm wide along
    # 50 mm of its side).  Only a tip thinner than half a coil and no bigger
    # than a coil's square, which no coil could lay, is not said, as a
    # shape's own tips are not.  How much bigger is how far the clay not
    # printed reaches from the opening, not from the printed piece: along a
    # thin wedge where an opening's curve meets a joint the second is the
    # wedge's length (found 2026-12-09: a round said 14.5 mm, its edge moved
    # out 5.4 mm at most).
    # A piece the openings made can lose a tip away from them too, where a
    # line through an opening's corner cuts a tile into a narrow piece with
    # a pointed end: said by how far the bare clay reaches from the printed
    # piece (found 2026-12-09: a box 6 mm from the left edge of a hexagon
    # wall left 16.6 mm² bare at the wall's edge, unsaid).
    slivers: dict[str, float] = {}
    tips: dict[str, float] = {}
    coil = job.coil_mm
    for bit in bits:
        if bit.outline is None or bit.angle is not None or id(bit) not in named:
            continue
        printed = shapely.Polygon(bit.outline).buffer(1e-6 * scale, join_style="mitre")
        for part in _polygons(bit.shape.difference(printed)):
            if part.buffer(-coil / 4.0).is_empty and part.area <= coil * coil:
                continue
            name = named[id(bit)]
            corners = np.asarray(part.exterior.coords, dtype=np.float64)
            if part.distance(union) > reach + 1e-6 * scale:
                far = max(printed.distance(shapely.Point(point)) for point in corners)
                tips[name] = max(tips.get(name, 0.0), far / grow)
                continue
            far = max(union.distance(shapely.Point(point)) for point in corners)
            slivers[name] = max(slivers.get(name, 0.0), far / grow)
    if slivers:
        names = list(slivers)
        many = len(names) > 1
        if len(names) > _NAMED:
            listed = f"{', '.join(names[:_NAMED])} and {len(names) - _NAMED} more"
        else:
            listed = ", ".join(names[:-1]) + f" and {names[-1]}" if many else names[0]
        openings = "openings are" if len(reaching) > 1 else "opening is"
        warnings.append(
            f"{'Slivers' if many else 'A sliver'} of {'tiles' if many else 'tile'} {listed} by "
            f"the {'openings' if len(reaching) > 1 else 'opening'} {'are' if many else 'is'} too "
            f"narrow for a coil and {'are' if many else 'is'} not printed, so the {openings} up "
            f"to {max(slivers.values()):.1f} mm bigger there."
        )
    if tips:
        names = list(tips)
        many = len(names) > 1
        if len(names) > _NAMED:
            listed = f"{', '.join(names[:_NAMED])} and {len(names) - _NAMED} more"
        else:
            listed = ", ".join(names[:-1]) + f" and {names[-1]}" if many else names[0]
        warnings.append(
            f"{'Tips' if many else 'A tip'} of {'tiles' if many else 'tile'} {listed} "
            f"{'are' if many else 'is'} too narrow for a coil and {'are' if many else 'is'} not "
            f"printed, so the wall is bare there for up to {max(tips.values()):.1f} mm."
        )
    # Pieces standing on a slanted side of their own leave out the layers a
    # sloping top would cut, as pieces where tile sizes meet do.
    lost = [bit.angle[1] / grow for bit in bits if bit.angle is not None and not bit.kept]
    lost = [value for value in lost if value >= 0.05]
    if lost:
        count = len(lost)
        warnings.append(
            f"{count:,} {'piece' if count == 1 else 'pieces'} at the openings "
            f"{'stands' if count == 1 else 'stand'} on a slanted side of "
            f"{'its' if count == 1 else 'their'} own with the top level, leaving out the "
            f"layers a sloping top would cut, so the gap above {'it' if count == 1 else 'them'} "
            f"is up to {max(lost):.1f} mm wider at one corner."
        )
    return Cut(
        tiles=recounted([tile for _key, tile in made]),
        problems=tuple(problems),
        warnings=tuple(warnings),
        split=tuple(sorted(split, key=lambda name: [tile.name for tile in tiles].index(name))),
        joined=tuple((strip, name) for strip, name in joined if strip != name),
        covered=tuple(covered),
        crumbs=tuple(dict.fromkeys(crumbs)),
        softened=any(bit.softened for bit in bits if not bit.kept),
        says=says,
    )


def _join_all(
    own: list[_Bit],
    others: list[_Bit],
    bound: Any,
    job: rt.TileJob,
    joint: float,
    bed: tuple[float, float],
    scale: float,
    edge_line: Any,
    hollow: bool,
) -> tuple[dict[int, _Bit], list[tuple[_Bit, _Bit]]] | None:
    """Every piece of ``own`` that stands on no edge joined to a neighbour, the
    smallest first, without changing anything: the neighbours as they would
    be, by the id of each one as it is now, and each strip with the piece that
    took it; or None when one of them joins none."""

    changes: dict[int, _Bit] = {}
    took: list[tuple[_Bit, _Bit]] = []
    pool = [bit for bit in own if bit.outline is not None] + others
    for bit in sorted((bit for bit in own if bit.outline is None), key=lambda bit: bit.shape.area):
        seen = [(original, changes.get(id(original), original)) for original in pool]
        offer = _join(
            bit, [now for _original, now in seen], bound, job, joint, bed, scale, edge_line, hollow
        )
        if offer is None:
            return None
        other, found, merged = offer
        original = next(original for original, now in seen if now is other)
        after = replace(other, shape=merged, took=True)
        after.edge, after.outline, after.softened, after.angle = found[:4]
        changes[id(original)] = after
        took.append((bit, after))
    # Pieces of ``own`` that took a strip are changed in place: they are new.
    for bit in own:
        if id(bit) in changes:
            changed = changes.pop(id(bit))
            bit.shape, bit.edge, bit.outline = changed.shape, changed.edge, changed.outline
            bit.softened, bit.angle, bit.took = changed.softened, changed.angle, True
    return changes, took


def _join(
    bit: _Bit,
    bits: list[_Bit],
    bound: Any,
    job: rt.TileJob,
    joint: float,
    bed: tuple[float, float],
    scale: float,
    edge_line: Any,
    hollow: bool,
) -> tuple[_Bit, Stood, Any] | None:
    """How a piece that can't stand alone joins the neighbour it shares most
    joint with that stands joined (as clayline.wall_outlines._join does at an
    outline, here by this module's own standing rule), standing on an edge of
    its box before any that stands on a slanted side of its own: the
    neighbour, how the two stand together and their shape; or None.  Nothing
    is changed."""

    import shapely

    gap = joint / 2.0 + 1e-6 * scale
    here = bit.shape.buffer(gap + 0.05, join_style="mitre")
    near = [
        other
        for other in bits
        if other is not bit
        and other.outline is not None
        and other.shape.distance(bit.shape) <= joint + 1e-6 * scale
    ]
    near.sort(
        key=lambda other: (
            -here.intersection(other.shape.buffer(gap + 0.05, join_style="mitre")).area
        )
    )
    slanted = None
    for other in near:
        region = shapely.union_all(
            [
                bit.shape.buffer(gap, join_style="mitre"),
                other.shape.buffer(gap, join_style="mitre"),
            ]
        ).buffer(-gap, join_style="mitre")
        if not region.is_valid:
            # Mitred corners grown and shrunk again can cross themselves by a
            # hair, which the cut below can't read (found 2026-12-09: a wall
            # stopped with an error); the shape mended, else this neighbour
            # is passed over.
            region = shapely.make_valid(region)
        if region.geom_type != "Polygon":
            continue
        try:
            merged = region.intersection(bound)
        except shapely.errors.GEOSException:
            continue
        if merged.geom_type != "Polygon" or merged.is_empty or merged.interiors:
            continue
        found = _stands(merged, other.edge, job, bed, joint, scale, edge_line, hollow)
        if found is None:
            continue
        if found[3] is None and not found[4]:
            return other, found, merged
        if slanted is None:
            slanted = (other, found, merged)
    return slanted


def _least_width(length: float, job: rt.TileJob, bed: tuple[float, float]) -> float | None:
    """The narrowest strip this long that stands to print on some edge, printed,
    to a tenth of a millimetre; None when none up to its length does."""

    import shapely

    from clayline import wall_outlines as wo

    def stands(width: float) -> bool:
        box = shapely.box(0.0, 0.0, width, length)
        cleaned = wo._clean(box, max(width, length, 1.0))
        return cleaned is not None and any(
            wo.standing(cleaned, edge, job, bed) is not None for edge in rt.EDGES
        )

    high = max(length, 1.0)
    if not stands(high):
        return None
    low = 0.0
    while high - low > 0.1:
        middle = (low + high) / 2.0
        if stands(middle):
            high = middle
        else:
            low = middle
    return high


# How the words for a piece that can't stand end, and how they end with In
# steps offered (with_steps_offered).
STUCK_END = "even joined to a tile beside it. Move the opening."
STEPS_END = (
    "even joined to a tile beside it. Move the opening, or choose In steps under Tile sizes."
)
# How the words for a curved strip between an opening and the wall's edge
# end, and how they end with In steps offered.
EDGE_END = "move it further in, or out to the edge to make a notch."
EDGE_STEPS_END = (
    "move it further in, or out to the edge to make a notch, or choose In steps under Tile sizes."
)


def _stuck_words(
    bit: _Bit,
    job: rt.TileJob,
    bed: tuple[float, float],
    grow: float,
    joint: float,
    to_edge: float | None,
) -> str:
    """Why a piece beside an opening stops the wall, and what brings it back:
    a strip too thin to print between the opening and the wall's own edge
    (``to_edge`` apart beside it, None when the piece doesn't reach that
    edge) says how far to move the opening.  Anywhere else moving it in
    by so much is not known to help (measured 2026-12-09: strips by a joint
    on a wall that changes size smoothly refused moved up to 20 mm any way),
    so the words say only to move it."""

    left, bottom, right, top = bit.shape.bounds
    wide, tall = right - left, top - bottom
    thin, long = min(wide, tall), max(wide, tall)
    least = _least_width(long, job, bed)
    by_edge = to_edge is not None and to_edge <= thin + joint / 2.0 + 1e-6
    if by_edge and least is not None and thin < least:
        move = max(1, math.ceil((least - thin) / grow))
        return (
            f"Opening {bit.near} leaves a strip too thin to print between it and the edge: "
            f"move it {move} mm in, or out to the edge to make a notch."
        )
    if by_edge and thin < 4.0 * job.coil_mm:
        # A strip that curves, between a round opening and the wall's edge,
        # needs more room than a straight one, and how much is not known
        # without planning the wall again: the words say which way, as the
        # plan's words for a strip by the edge do (found 2026-12-09: a 40 mm
        # round 1 to 10 mm from the wall's edge was told only to move, and
        # planned 15 mm in, or out over the edge as a notch).
        return (
            f"Opening {bit.near} leaves a strip too thin to print between it and the edge: "
            f"{EDGE_END}"
        )
    # Only moving the opening is sure to bring the wall back: more tiles
    # across and up left the same opening refused on every count tried
    # (measured 2026-12-09, 6 x 4 to 10 x 8 tiles changing size smoothly).
    return (
        f"Opening {bit.near} leaves a piece of tile {bit.tile.name} that can't stand to print "
        f"on any edge, {STUCK_END}"
    )


def with_steps_offered(plan: rt.WallPlan, plans: Any) -> rt.WallPlan:
    """A wall of tiles that change size smoothly stopped only by pieces at its
    openings that can't stand, with In steps offered beside each opening and
    in the list when the same wall in steps plans (``plans`` says whether a
    job plans); else the plan as it was."""

    offered = {STUCK_END: STEPS_END, EDGE_END: EDGE_STEPS_END}

    def offer(line: str) -> str:
        for end, steps in offered.items():
            if line.endswith(end):
                return line[: -len(end)] + steps
        return line

    if not plan.problems or not all(line.endswith(tuple(offered)) for line in plan.problems):
        return plan
    # Only on a shape that comes in steps, as the page offers it.
    if not rt.grades(plan.job):
        return plan
    if not plans(replace(plan.job, tile_sizes="steps")):
        return plan
    return replace(
        plan,
        problems=tuple(offer(line) for line in plan.problems),
        opening_says=tuple((number, offer(words)) for number, words in plan.opening_says),
    )


def recounted(tiles: Sequence[rt.Tile]) -> tuple[rt.Tile, ...]:
    """Tiles with each row's columns counted again from the left, in their own
    order: the page picks a tile by its place in its row."""

    counted: dict[int, int] = {}
    out = []
    for tile in tiles:
        column = counted.get(tile.row, 0)
        counted[tile.row] = column + 1
        out.append(tile if tile.column == column else replace(tile, column=column))
    return tuple(out)


# ---------------------------------------------------------------- tiles left out


@dataclass(frozen=True)
class LeftOut:
    """A wall's tiles with the potter's gaps taken out."""

    tiles: tuple[rt.Tile, ...]
    # The tiles left out, in the order of the gap points that left them out,
    # and each one's place in the job's list (the page puts it back by it).
    gaps: tuple[rt.Tile, ...]
    numbers: tuple[int, ...]
    # The gap points no tile holds any more, by their place in the job's list.
    gone: tuple[int, ...]
    # Every gap point each tile left out holds, by its place in the job's
    # list, the first first: two tiles left out side by side are one tile
    # once the wall has half as many, and Put it back takes both points.
    held: tuple[tuple[int, ...], ...] = ()


def leave_out(
    tiles: Sequence[rt.Tile],
    gaps: Sequence[tuple[float, float]],
    wall_w: float,
    wall_h: float,
    joint: float,
) -> LeftOut:
    """The tiles each gap leaves out: the one within half a joint of its point,
    the nearest (requested 2026-12-08).  A tile is left out once, and holds
    every point that falls in it (two tiles left out side by side are one
    tile once the wall has half as many columns, and both come back when it
    has as many again); a point no tile holds is gone.  The tiles left keep
    their names; each row's columns are counted again, as the page picks a
    tile by its place in its row."""

    import shapely

    shapes = [shapely.Polygon(tile.outline) for tile in tiles]
    held: dict[int, list[int]] = {}
    gone: list[int] = []
    for number, (across, up) in enumerate(gaps):
        point = shapely.Point(across * wall_w, up * wall_h)
        reach = joint / 2.0 + 1e-6 * max(wall_w, wall_h, 1.0)
        near = [
            (shape.distance(point), index)
            for index, shape in enumerate(shapes)
            if shape.distance(point) <= reach
        ]
        if not near:
            gone.append(number)
            continue
        held.setdefault(min(near)[1], []).append(number)
    order = list(held.items())
    return LeftOut(
        tiles=recounted([tile for index, tile in enumerate(tiles) if index not in held]),
        gaps=tuple(tiles[index] for index, _numbers in order),
        numbers=tuple(numbers[0] for _index, numbers in order),
        gone=tuple(gone),
        held=tuple(tuple(numbers) for _index, numbers in order),
    )


def gap_point(tile: rt.Tile, wall_w: float, wall_h: float) -> tuple[float, float]:
    """The point that leaves a tile out: its outline's point on surface, which
    lies inside it even when its middle does not, in shares of the wall."""

    import shapely

    point = shapely.Polygon(tile.outline).point_on_surface()
    return float(point.x) / wall_w, float(point.y) / wall_h


def opening_box(opening: Mapping[str, Any]) -> tuple[float, float, float, float]:
    """An opening's left, bottom, width and height as the hole in the fired
    wall, after any turn: what to measure on the real wall."""

    points = opening_points(opening, 1.0)
    left, bottom = float(points[:, 0].min()), float(points[:, 1].min())
    return (
        left,
        bottom,
        float(points[:, 0].max()) - left,
        float(points[:, 1].max()) - bottom,
    )


# ------------------------------------------------------- what the wall says


def facts(plan: rt.WallPlan) -> dict[str, Any]:
    """What a wall with openings or tiles left out says beside its other facts
    (requested 2026-12-08): each opening's box in the fired wall, after any
    turn, and its words; the tiles split round them, the strips joined and
    the tiles they cover; the tiles left out and the gap points gone."""

    job = plan.job
    out: dict[str, Any] = {}
    if job.openings:
        says = dict(plan.opening_says)
        listed = []
        for number, opening in enumerate(job.openings, 1):
            left, bottom, width, height = opening_box(opening)
            one = {
                "number": number,
                "kind": opening["kind"],
                "left_fired": left,
                "bottom_fired": bottom,
                "width_fired": width,
                "height_fired": height,
            }
            if number in says:
                one["says"] = says[number]
            listed.append(one)
        out["openings"] = {
            "listed": listed,
            "holes": len(plan.holes),
            "split": list(plan.opening_split),
            "joined": [list(pair) for pair in plan.opening_joined],
            "covered": list(plan.opening_covered),
        }
    if job.gaps:
        gaps: dict[str, Any] = {
            "left_out": [tile.name for tile in plan.gap_tiles],
            "gone": list(plan.gaps_gone),
        }
        if plan.gaps_gone:
            gaps["says"] = gone_words(plan)
        out["gaps"] = gaps
    return out


def gone_words(plan: rt.WallPlan) -> str:
    """What is said of tiles left out whose places no tile holds now: an
    opening covers one, or the outline leaves it off the wall (requested
    2026-12-08: a warning must be true of the wall)."""

    import shapely

    job = plan.job
    if not plan.holes or not job.gaps:
        return GAP_OUTSIDE
    near = shapely.union_all([shapely.Polygon(ring) for ring, _numbers in plan.holes])
    # A crumb left out beside an opening is the opening's too.
    reach = plan.joint / 2.0 + 4.0 * job.coil_mm
    for number in plan.gaps_gone:
        across, up = job.gaps[number]
        if near.distance(shapely.Point(across * plan.wall_w, up * plan.wall_h)) <= reach:
            return GAP_GONE
    return GAP_OUTSIDE


def mark_places(plan: rt.WallPlan, places: list[dict[str, Any]]) -> None:
    """Each place of the tile sizes whose middle lies in an opening says so
    (requested 2026-12-08): the tiles it would keep biggest are not there."""

    import shapely

    if not plan.holes:
        return
    near = shapely.union_all([shapely.Polygon(ring) for ring, _numbers in plan.holes])
    for place in places:
        across, up = place["middle_fired"]
        if near.contains(shapely.Point(across * plan.grow, up * plan.grow)):
            place["says"] = INSIDE_OPENING


def at_openings(plan: rt.WallPlan) -> set[str]:
    """The names of the pieces an opening cut: each lies along one of them."""

    import shapely

    if not plan.holes:
        return set()
    near = shapely.union_all([shapely.Polygon(ring) for ring, _numbers in plan.holes])
    reach = plan.joint / 2.0 + plan.job.coil_mm
    return {
        tile.name
        for tile in plan.tiles
        if tile.cut_from is not None and shapely.Polygon(tile.outline).distance(near) <= reach
    }


def flat_notes(plan: rt.WallPlan, keeps: Any) -> str:
    """The note for part tiles too short for the groove on a wall with
    openings (requested 2026-12-08): the pieces an opening cut named "at the
    openings", never "at the outline"; the rest at the outline when the wall
    has one, else at the wall's edges, as a wall without openings names them;
    the rows that need no rail said once, last.  ``keeps`` says whether a
    tile keeps its groove (clayline.wall_outlines.keeps_groove)."""

    from clayline.shaped_hangers import part_tiles_note

    job, tiles = plan.job, plan.tiles
    flat = [tile for tile in tiles if tile.part and not keeps(tile)]
    if not flat:
        return ""
    bare = [
        row + 1
        for row in sorted({tile.row for tile in tiles})
        if all(not keeps(tile) for tile in tiles if tile.row == row)
    ]
    named = at_openings(plan)
    groups = [
        (
            [tile.name for tile in flat if tile.name not in named],
            "outline" if job.outline != "rectangle" else "edge",
        ),
        ([tile.name for tile in flat if tile.name in named], "openings"),
    ]
    groups = [(names, where) for names, where in groups if names]
    if len(groups) == 1:
        names, where = groups[0]
        words = part_tiles_note(job, names, bare, where="outline" if where == "openings" else where)
        if where == "openings":
            words = words.replace(" at the outline ", " at the openings ", 1)
        return words
    # Both kinds in one sentence: "The part tiles at the outline (r01c02 and
    # r01c05) and at the openings (r02c04) are too short ...".
    (rest, where), (opened, _openings) = groups
    at = "at the wall's edges" if where == "edge" else "at the outline"
    rails = ""
    if bare:
        listed = " and ".join(str(row) for row in bare)
        rails = (
            f" Rows {listed} need no rail." if len(bare) > 1 else f" Row {listed} needs no rail."
        )
    return (
        f"The part tiles {at} ({_listed(rest)}) and at the openings ({_listed(opened)}) are "
        f"too short for a {job.design}, so they hang without one: fix them to the wall with "
        f"adhesive.{rails}"
    )


def _listed(names: list[str]) -> str:
    """Names as a warning says them, the first few and a count of the rest."""

    from clayline.shaped_hangers import _listed as listed

    return listed(names)


def layout_words(plan: rt.WallPlan) -> str:
    """The sheet's opening words about the openings and the tiles left out,
    after how the wall is laid; empty for a wall with neither."""

    job = plan.job
    words = []
    if job.openings and plan.holes:
        count = len(job.openings)
        pieces = len(at_openings(plan))
        words.append(
            f"{'One opening cuts' if count == 1 else f'{count} openings cut'} the wall, with "
            f"{pieces} part tile{'' if pieces == 1 else 's'} at the "
            f"{'opening' if count == 1 else 'openings'}. A second piece of a tile an opening "
            "cut has a name ending in a dash and a number, such as -2."
        )
    if job.gaps and plan.gap_tiles:
        count = len(plan.gap_tiles)
        words.append(
            "1 tile is left out. It keeps its name, so no other tile is named again."
            if count == 1
            else f"{count} tiles are left out. Each keeps its name, so no other tile is "
            "named again."
        )
    return " ".join(words)


def sheet_section(plan: rt.WallPlan, wall: Mapping[str, Any]) -> str:
    """The sheet's Openings table, each opening's place and size in the fired
    wall in millimetres and inches, and its list of the tiles left out, each
    with what a piece made to fill its gap would need (requested 2026-12-08).
    ``wall`` is the wall's facts (clayline.relief_tiles.wall_facts)."""

    from html import escape

    job = plan.job
    html = ""
    listed = wall.get("openings", {}).get("listed", [])
    if listed:
        rows = "".join(
            f"<tr><th>Opening {one['number']}</th>"
            f"<td>{escape(rt._length(one['left_fired']))}</td>"
            f"<td>{escape(rt._length(one['bottom_fired']))}</td>"
            f"<td>{escape(rt._length(one['width_fired']))}</td>"
            f"<td>{escape(rt._length(one['height_fired']))}</td></tr>"
            for one in listed
        )
        through = ""
        rail = wall.get("rail")
        if rail and "runs_fired" not in rail and "pieces" not in rail:
            through = (
                "<p>Each row's rail runs the whole width of the wall, so it shows through the "
                "openings and any gaps: cut it short there, or paint it to match.</p>"
            )
        html += (
            "\n<h2>Openings</h2>\n<p>Each opening is measured on the fired wall from the wall's "
            "bottom left corner to the bottom left corner of the opening, as if a box were drawn "
            "round it. "
            "Mark them on the wall before you fix the rails or the first tile.</p>"
            '\n<table class="tiles"><tr class="head"><th>Opening</th><th>From the left</th>'
            "<th>From the bottom</th><th>Width</th><th>Height</th></tr>"
            f"{rows}</table>{through}"
        )
    if job.gaps and plan.gap_tiles:
        depth = rt.stand_off(plan)["stands_out"]
        rail = wall.get("rail") or {}
        edges = rail.get("top_edges_fired") or []
        items = []
        for tile in plan.gap_tiles:
            _left, bottom, width, height = tile.box
            size = rt._size([plan.fired(width), plan.fired(height)])
            line = (
                f"<li><b>{escape(tile.name)}</b>: {escape(size)} fired, standing "
                f"{escape(rt._length(depth))} out from the wall"
            )
            top = edges[tile.row] if tile.row < len(edges) else None
            if top is not None and "pieces" not in rail:
                groove = top - plan.fired(bottom)
                line += (
                    f", its groove's top {escape(rt._length(groove))} up from its bottom. "
                    f"The rail shows through the gap at {escape(tile.name)}: cut it there if "
                    "the gap stays empty."
                )
            else:
                line += "."
            items.append(line + "</li>")
        html += (
            "\n<h2>Tiles left out</h2>\n<p>These tiles have no file and no clay counted. "
            "Each keeps its name and its place, should you fill the gap later with something "
            "of your own:</p>\n<ul>" + "".join(items) + "</ul>"
        )
    return html


def standing_words(plan: rt.WallPlan) -> str:
    """The sheet's lines naming the pieces at the openings that stand on
    another edge, or on a slanted side of their own (requested 2026-12-08)."""

    from html import escape

    job = plan.job
    named = at_openings(plan)
    pieces = [tile for tile in plan.tiles if tile.name in named]
    words = ""
    for side in rt.EDGES:
        other = [
            tile
            for tile in pieces
            if tile.angle is None and tile.edge != job.stand_on and tile.edge == side
        ]
        if other:
            turned = ", ".join(f"<b>{escape(tile.name)}</b>" for tile in other)
            words += (
                f"<li>These part tiles at the openings stand on their {side} edge instead, "
                f"a straight side of their own: {turned}.</li>"
            )
    slanted = [tile for tile in pieces if tile.angle is not None]
    if slanted:
        turned = ", ".join(f"<b>{escape(tile.name)}</b>" for tile in slanted)
        words += (
            "<li>These part tiles at the openings stand on a slanted side of their own, so "
            f"their layers lean their own way on the wall and their top is level: {turned}.</li>"
        )
    return words


__all__ = [
    "ALL_LEFT_OUT",
    "GAP_GONE",
    "GAP_OUTSIDE",
    "INSIDE_OPENING",
    "LEAST_SIDES",
    "MOST_SIDES",
    "NO_WALL",
    "OPENING_KINDS",
    "Cut",
    "Hole",
    "LeftOut",
    "Opened",
    "at_openings",
    "cut",
    "cuts",
    "facts",
    "flat_notes",
    "gap_point",
    "gone_words",
    "holes",
    "hollow",
    "layout_words",
    "leave_out",
    "mark_places",
    "opened",
    "opening_box",
    "opening_points",
    "opens",
    "read",
    "read_gaps",
    "recounted",
    "shape_of",
    "sheet_section",
    "standing_words",
    "with_steps_offered",
]
