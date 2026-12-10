"""Every tile shape in steps (requested 2026-12-08;
docs/plan-size-fields-and-outline-shapes.md, sections 3 and 11).

Rectangles and level bricks split into four of themselves
(:mod:`clayline.graded_tiles`).  Hexagons, triangles and leaning bricks don't,
so:

1. The shape's wall is laid at the biggest size, Across and Up, exactly as a
   wall of them all the same lays it, and each big tile is given the step
   asked at its middle: the smallest step any place asks, the big tile each
   dot is on and every big tile whose middle is inside a place staying the
   biggest (section 2's rule).  No big tile sits beside one two or more steps
   smaller: the coarser goes a step smaller while it may, or else the finer
   goes back a step and stays there (the balance rectangles keep).
2. The big tiles asked to stay biggest stay whole.  For each smaller step the
   big tiles asked for it, with the joints between them, are one region; the
   same shape's lattice is laid at a half, a quarter or an eighth of the
   pitch, lined up with the big lattice so that every big tile's middle is a
   small tile's middle (a hexagon twice the size is one small hexagon and six
   halves), and cut by the region as an outline cuts tiles
   (:func:`clayline.wall_outlines.cut_wall`).  Around a place the region is a
   ring: pieces inside its hole are dropped, pieces across its edge are cut.
3. Leaning bricks split exactly, as level bricks do: their small lattice is
   two courses of half-height bricks to a course, with the same lean, every
   joint of the big bricks running on through both, so the only pieces cut
   are the half bricks where sizes change.
4. A piece that can't stand on an edge of its box, printing whole with no
   layer's turn crossing its hollow, stands on a straight side of its own at
   that side's angle, as a tile that changes size smoothly does, its top
   level.  Inside the wall nothing is ever left out: a piece that can't stand
   even so joins a neighbour, of its own size first, else of another, or else
   another piece that can't stand alone, the joint between them filled (and,
   where a sliver comes to its point beside a third tile's gap, the free
   joint past the point too, so the pair's side runs on straight).  Only when
   no neighbour takes it whole may it stand alone with a tip thinner than
   half a coil cut back, as a shape's own tips are cut flat.  One that can't
   stand even so stops the wall with the clay's reason.  At the wall's own
   edge such a sliver is left out, as an outline leaves one.

Diamonds stay one size: with their points cut flat, a small diamond beside a
big one's slanted side is cut to a sliver that, joined to the one beside it,
leaves a level ledge a layer would step in or out from over air; measured
again once joins ran straight, tall diamonds planned on no wall and wide ones
on 2 of 120, each leaving pieces out (plan, section 3, as built).  Fish
scales stay one size too: a small scale's round never lies along a big
scale's, and every wall measured left dozens of pieces out.

A small tile is named after the big tile its middle is in, with a letter, read
left to right and bottom to top: r02c03a, r02c03b, ... after z come aa, ab.

Every length here is printed, in wall millimetres from the wall's bottom left.
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from clayline import relief_tiles as rt
from clayline import shaped_tiles as st
from clayline import size_fields

FloatArray = np.ndarray

# A joint is this much wider while the big tiles of a step are joined into
# one region, so a hairline left between two cells by rounding closes too.
_HAIR = 1e-6
# A mitred corner may reach this many half gaps out before it is cut square.
_MITRE = 10.0
# Two big tiles are neighbours when they share at least this much joint.
_SHARED_MM = 1e-3
# Two corners of a piece nearer than this, in millimetres, are one.
_SPECK_MM = 1e-2


# What a wall in steps says when the sides of some pieces cut to fit lean far
# enough to soften the relief near them as they print.
SOFTENED = (
    "Some pieces where the tile sizes meet have sides that lean far enough that the "
    "relief near them is softened as they print. Fewer sizes keep more of it."
)
# Inside an outline (2026-12-09) it names the outline too.  Measured on 34
# walls that say it, one size fewer kept more of the relief on 32 and as much
# on 2; smaller tiles kept less on 8, so only fewer sizes is offered.
SOFTENED_OUTLINED = (
    "Some pieces where the tile sizes meet or at the outline have sides that lean far enough "
    "that the relief near them is softened as they print. Fewer sizes keep more of it."
)
# With one size laid no sizes meet and there is none fewer: the pieces are the
# outline's, and where it cuts them sets how far they lean (2026-12-09).  A
# relief's own outline can't be moved, so the tiles are what is offered.
SOFTENED_AT_OUTLINE = (
    "Some pieces at the outline have sides that lean far enough that the relief near them "
    "is softened as they print. Other numbers Across or Up change where the outline cuts them."
)


def own_path(job: rt.TileJob) -> bool:
    """Whether a wall in steps is laid here: every shape but rectangles and
    level bricks, which split into four of themselves."""

    return job.shape != "rectangle" and not (job.shape == "brick" and job.brick_kind == "level")


@dataclass(frozen=True)
class Small:
    """One tile of a step's lattice, laid whole: its outline counter-
    clockwise, the edge it stands on, and its place in the lattice, ``j``
    rows up and ``i`` along, counted from the lattice's own start."""

    outline: tuple[tuple[float, float], ...]
    edge: str
    j: int
    i: int


@dataclass(frozen=True)
class _Big:
    """What :func:`clayline.smooth_tiles.lattice` reads of a field: how many
    times the biggest pitch is the one laid."""

    big: float


def _offset(points: FloatArray, by: float) -> FloatArray:
    """A convex counter-clockwise outline moved out by ``by`` all round (in,
    when ``by`` is less than zero), mitred: each side kept parallel."""

    points = np.asarray(points, dtype=np.float64)
    count = len(points)
    lines = []
    for k in range(count):
        a, b = points[k], points[(k + 1) % count]
        run = b - a
        normal = np.array((run[1], -run[0])) / math.hypot(float(run[0]), float(run[1]))
        lines.append((a + by * normal, run))
    moved = []
    for k in range(count):
        (a, ra), (b, rb) = lines[k - 1], lines[k]
        cross = ra[0] * rb[1] - ra[1] * rb[0]
        share = ((b[0] - a[0]) * rb[1] - (b[1] - a[1]) * rb[0]) / cross
        moved.append(a + share * ra)
    return np.asarray(moved, dtype=np.float64)


def _ccw(points: FloatArray) -> FloatArray:
    x, y = points[:, 0], points[:, 1]
    area = float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))
    return points if area > 0.0 else points[::-1]


def _tuple(points: FloatArray) -> tuple[tuple[float, float], ...]:
    return tuple((float(u), float(v)) for u, v in points)


def _span(bounds: tuple[float, float, float, float], start: float, step: float, axis: int):
    """The lattice indices whose middles fall within a box grown by two steps."""

    low, high = (bounds[0], bounds[2]) if axis == 0 else (bounds[1], bounds[3])
    return range(math.floor((low - start) / step) - 2, math.ceil((high - start) / step) + 3)


def lattice_at(
    job: rt.TileJob,
    level: int,
    bounds: tuple[float, float, float, float],
    *,
    wall_w: float,
    wall_h: float,
    pitch_u: float,
    pitch_v: float,
    joint: float,
    grow: float,
) -> list[Small] | str:
    """The shape's tiles ``level`` steps smaller than the biggest, laid whole
    over ``bounds`` (left, bottom, right, top), lined up with the big lattice;
    or the sentence that says why tiles that small can't be laid.  At level 0
    it is the big lattice itself, uncut."""

    if job.shape == "brick":
        return _leaning_at(job, level, bounds, wall_w=wall_w, pitch_v=pitch_v, joint=joint)
    from clayline import smooth_tiles as sm

    grid = sm.lattice(
        job,
        _Big(2.0**level),  # type: ignore[arg-type]
        wall_w=wall_w,
        wall_h=wall_h,
        pitch_v=pitch_v,
        joint=joint,
        grow=grow,
    )
    if isinstance(grid, str):
        return grid
    x0, y0 = _start(job, grid, wall_w=wall_w, wall_h=wall_h, joint=joint)
    tiles = [_ccw(_offset(cell, -joint / 2.0)) for cell in grid.corners]
    laid = []
    for j in _span(bounds, y0, grid.up, 1):
        moved = (j % 2) * grid.across / 2.0 if grid.shifted else 0.0
        for i in _span(bounds, x0 + moved, grid.across, 0):
            kind = (i + j) % 2
            middle = np.array((x0 + moved + i * grid.across, y0 + j * grid.up))
            edge = grid.first[kind] or job.stand_on
            laid.append(Small(_tuple(tiles[kind] + middle), edge, j, i))
    return laid


def _start(
    job: rt.TileJob, grid: Any, *, wall_w: float, wall_h: float, joint: float
) -> tuple[float, float]:
    """Where cell (0, 0) of a hexagon or triangle lattice sits: the middle of
    the big wall's first tile, so every big tile's middle is a small tile's
    middle at every step."""

    from clayline import six_sided_tiles as six

    if job.shape == "hexagon":
        _rows, w, h, _stop = six._hexagon_rows(job, wall_w, wall_h, joint)
        return w / 2.0, h / 4.0
    if job.shape == "triangle":
        # The bottom left small cell pointing up starts where the big one does,
        # half a gap past the wall's bottom left corner, as a big triangle's
        # four smaller ones would.
        bottom = float(grid.corners[0][1, 0] - grid.corners[0][0, 0])
        return -joint / 2.0 + bottom / 2.0, -joint / 2.0 + grid.up / 2.0
    raise ValueError(f"{job.shape} tiles don't come in steps.")


def _leaning_at(
    job: rt.TileJob,
    level: int,
    bounds: tuple[float, float, float, float],
    *,
    wall_w: float,
    pitch_v: float,
    joint: float,
) -> list[Small] | str:
    """Leaning bricks ``level`` steps smaller: each course of big bricks is
    2**level courses of bricks a 2**level-th as long, the lower course's
    joints on the big joints and each course above half a brick along from
    the one below, as level bricks split.  Every joint leans by the same
    lean and is placed as the big joints are, by where it crosses the big
    course's middle height, so each big joint runs on straight through every
    small course it crosses."""

    lean = st.lean_of(job)
    angle = math.radians(abs(lean))
    slope = math.copysign(math.tan(angle), lean) if lean else 0.0
    gap = joint / math.cos(angle)
    pitch = (wall_w + gap) / job.columns
    share = 2**level
    along = pitch / share
    up = pitch_v / share
    tall = up - joint
    edge = job.stand_on if job.stand_on in ("bottom", "top") else "bottom"
    laid = []
    lowest = math.floor(bounds[1] / up) - 1
    highest = math.ceil(bounds[3] / up) + 1
    for j in range(max(lowest, 0), highest + 1):
        bottom = j * up
        top = bottom + tall
        row = j // share
        middle = row * pitch_v + (pitch_v - joint) / 2.0
        # The big course's joints sit at whole pitches on even courses and
        # half pitches on odd ones; each small course below the big course's
        # top is half a small brick along from the one under it.
        start = (row % 2) * pitch / 2.0 + (j % 2) * along / 2.0
        # How far a joint leans from the middle height to this course's bottom and top.
        low_lean = (bottom - middle) * slope
        high_lean = (top - middle) * slope
        reach = abs(slope) * pitch_v
        first = math.floor((bounds[0] - reach - start) / along) - 2
        last = math.ceil((bounds[2] + reach - start) / along) + 2
        for i in range(first, last + 1):
            left = start + i * along
            right = start + (i + 1) * along - gap
            outline = (
                (left + low_lean, bottom),
                (right + low_lean, bottom),
                (right + high_lean, top),
                (left + high_lean, top),
            )
            laid.append(Small(outline, edge, j, i))
    return laid


# ------------------------------------------------------------ the big tiles' steps


def middle_of(outline: Any) -> tuple[float, float]:
    """A tile's middle: the middle of its area."""

    import shapely

    found = shapely.Polygon(outline).centroid
    return float(found.x), float(found.y)


def neighbours(tiles: Any, joint: float) -> list[set[int]]:
    """Which tiles share a length of joint with each tile, by number."""

    import shapely

    by = joint / 2.0 + _SHARED_MM
    found: list[set[int]] = [set() for _ in tiles]
    if not found:
        # A wall that stops before any tile is laid has none.
        return found
    grown = [shapely.Polygon(tile.outline).buffer(by, join_style="mitre") for tile in tiles]
    tree = shapely.STRtree(grown)
    for a, b in zip(*tree.query(grown, predicate="intersects"), strict=True):
        a, b = int(a), int(b)
        if a >= b:
            continue
        # Sharing a side, the overlap is a strip as long as the side and two
        # shared widths wide; meeting at a corner, a speck.
        if grown[a].intersection(grown[b]).area > 2.0 * _SHARED_MM * max(joint, 1.0) * 1.0:
            found[a].add(b)
            found[b].add(a)
    return found


def big_steps(
    job: rt.TileJob, tiles: Any, deepest: int, wall_w: float, wall_h: float, joint: float
) -> list[int]:
    """How many steps smaller each big tile is: section 2's rule at its middle,
    then the balance."""

    import shapely

    sizer = size_fields.Sizer.of(job, wall_w, wall_h)
    shapes = [shapely.Polygon(tile.outline) for tile in tiles]
    middles = np.array([middle_of(tile.outline) for tile in tiles]).reshape(-1, 2)
    asked = sizer.asked(middles[:, 0], middles[:, 1], deepest).astype(int)
    cap = np.full(len(tiles), deepest, dtype=int)
    for px, py in sizer.dots():
        # The big tile a dot is on stays the biggest: in a gap the nearest,
        # the lower one on a tie, then the left.
        spot = shapely.Point(px, py)
        far = [shape.distance(spot) for shape in shapes]
        best = min(
            range(len(tiles)), key=lambda k: (round(far[k], 9), tiles[k].row, tiles[k].column)
        )
        cap[best] = 0
    held = sizer.inside(middles[:, 0], middles[:, 1])
    cap[held] = 0
    steps = np.minimum(asked, cap)
    _balance(steps, cap, neighbours(tiles, joint))
    return [int(step) for step in steps]


def _balance(steps: np.ndarray, cap: np.ndarray, around: list[set[int]]) -> None:
    """No big tile beside one two or more steps smaller: the coarser goes a
    step smaller while it may; when none may, the finer goes back a step and
    may never go smaller than that again.  Steps only ever go one way within
    what each tile may reach, so this ends."""

    for _turn in range(100_000):
        pairs = [
            (a, b) if steps[a] < steps[b] else (b, a)
            for a, near in enumerate(around)
            for b in near
            if a < b and abs(int(steps[a]) - int(steps[b])) >= 2
        ]
        if not pairs:
            return
        coarse = {a for a, _b in pairs if cap[a] > steps[a]}
        if coarse:
            for a in coarse:
                steps[a] += 1
            continue
        for b in {b for _a, b in pairs}:
            steps[b] -= 1
            cap[b] = min(cap[b], steps[b])
    raise RuntimeError("The tiles in steps did not settle.")


def region(tiles: Any, joint: float, wall: Any) -> Any:
    """The big tiles given and the joints between them, as one region on the
    wall: each grown by half a gap into its cell, joined, and shrunk back."""

    import shapely

    by = joint / 2.0 + _HAIR
    cells = [
        shapely.Polygon(tile.outline).buffer(by, join_style="mitre", mitre_limit=_MITRE)
        for tile in tiles
    ]
    joined = shapely.union_all(cells).buffer(-by, join_style="mitre", mitre_limit=_MITRE)
    return joined.intersection(wall)


# ------------------------------------------------------------------ the pieces


def letters(number: int) -> str:
    """A small tile's letter after its big tile's name: a to z, then aa, ab ..."""

    found = ""
    number += 1
    while number:
        number, left = divmod(number - 1, 26)
        found = chr(ord("a") + left) + found
    return found


@dataclass
class _Laid:
    """A piece being made, with where it came from: its step, its big tile's
    number (-1 for a small tile until it is named), and its place in its
    step's lattice."""

    piece: Any  # a wall_outlines._Piece
    step: int
    big: int
    j: int = 0
    i: int = 0
    keep: rt.Tile | None = None  # a big tile kept whole, as the big wall made it


def plan_stepped(
    job: rt.TileJob,
    *,
    sizes: int,
    wall_w: float,
    wall_h: float,
    pitch_u: float,
    pitch_v: float,
    joint: float,
    tile_w: float,
    tile_h: float,
    grow: float,
    bed: tuple[float, float],
    outline: Any = None,
) -> st.ShapedPlan:
    """The tiles of a wall in steps of any shape but rectangles and level bricks,
    with what stops them (module docstring).

    ``outline``, a region on the wall (:func:`clayline.wall_outlines.outline_region`),
    cuts every size as it is laid (sizes inside outlines, requested
    2026-12-08; plan, section 6): each step's part of the wall is cut by it,
    and so is each big tile kept whole, so a piece the outline cuts stands,
    joins or is left out by the same rules as a piece cut where sizes meet,
    the outline being the wall's own edge."""

    import shapely

    from clayline import wall_outlines as wo

    big = st.plan_shaped(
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
    if big.problems or not big.tiles:
        return big
    deepest = sizes - 1
    steps = big_steps(job, big.tiles, deepest, wall_w, wall_h, joint)
    wall = shapely.box(0.0, 0.0, wall_w, wall_h)
    # The wall's own footprint: a zigzag where a shape's tiles follow its sides.
    footprint = region(big.tiles, joint, wall)
    scale = max(wall_w, wall_h, 1.0)
    # The outline's region, by a name of its own: the small tiles' outlines
    # below are called ``outline`` too.
    cut_to = outline
    within = None
    held = None
    if cut_to is not None:
        from clayline.tile_sag import sag_limit

        held = sag_limit(job.coil_mm, None)
        # Inside an outline its edge is the wall's own edge.
        footprint = wo.polygonal(footprint.intersection(cut_to))
        within = cut_to.buffer(1e-7 * scale)
        shapely.prepare(within)
    laid: list[_Laid] = []
    problems: list[str] = []
    for number, (tile, step) in enumerate(zip(big.tiles, steps, strict=True)):
        if step != 0:
            continue
        whole = shapely.Polygon(tile.outline)
        if within is None or within.contains(whole):
            piece = wo._Piece(
                tile.name,
                tile.row,
                (number, 0),
                0,
                tile.outline,
                whole,
                tile.edge,
                outline=tile.outline,
                cut=False,
            )
            laid.append(_Laid(piece, 0, number, keep=tile))
            continue
        # A big tile the outline cuts: each part a piece, a second part named
        # with -2 and so on, as an outline's cut names them.
        inside = wo.polygonal(whole.intersection(cut_to))
        parts = [part for part in getattr(inside, "geoms", [inside]) if part.area > wo._DUST_MM2]
        parts.sort(key=lambda part: (part.bounds[1], part.bounds[0]))
        for count, part in enumerate(parts):
            piece = wo._Piece(
                tile.name if count == 0 else f"{tile.name}-{count + 1}",
                tile.row,
                (number, count),
                0,
                tile.outline,
                part,
                tile.edge,
                outline=None,
                cut=True,
            )
            laid.append(_Laid(piece, 0, number, keep=tile))
    for step in range(1, deepest + 1):
        mine = [tile for tile, asked in zip(big.tiles, steps, strict=True) if asked == step]
        if not mine:
            continue
        area = region(mine, joint, wall)
        if cut_to is not None:
            area = wo.polygonal(area.intersection(cut_to))
            if area.is_empty:
                continue
        small = lattice_at(
            job,
            step,
            area.bounds,
            wall_w=wall_w,
            wall_h=wall_h,
            pitch_u=pitch_u,
            pitch_v=pitch_v,
            joint=joint,
            grow=grow,
        )
        if isinstance(small, str):
            problems.append(small)
            continue
        shapely.prepare(area)
        grown = area.buffer(1e-7 * scale)
        shapely.prepare(grown)
        outlines = [shapely.Polygon(each.outline) for each in small]
        touching = shapely.intersects(area, outlines)
        for each, outline, near in zip(small, outlines, touching, strict=True):
            if not near:
                continue
            if grown.contains(outline):
                parts = [outline]
                cut = False
            else:
                inside = outline.intersection(area)
                parts = [
                    part
                    for part in getattr(inside, "geoms", [inside])
                    if part.geom_type == "Polygon" and part.area > wo._DUST_MM2
                ]
                cut = True
            for part in parts:
                piece = wo._Piece(
                    "",
                    0,
                    (len(big.tiles), len(laid)),
                    step,
                    each.outline,
                    part,
                    each.edge,
                    outline=each.outline if not cut else None,
                    cut=cut,
                )
                laid.append(_Laid(piece, step, -1, each.j, each.i))
    if problems:
        return replace(big, tiles=(), problems=tuple(problems), warnings=())
    pieces = [each.piece for each in laid]
    # The wall's own edge: the outside of its footprint, never a hole in it.
    edge_line = shapely.MultiLineString(
        [part.exterior for part in getattr(footprint, "geoms", [footprint])]
    )
    angles: dict[int, tuple[float, float]] = {}
    failing = []
    for each in laid:
        piece = each.piece
        if not piece.cut:
            continue
        found = _stands(piece.shape, piece.edge, job, bed, joint, scale, edge_line, held=held)
        if found is None:
            failing.append(each)
            continue
        _stood(piece, found, angles)
    # Smallest first, each joined to a neighbour of its own size if one can
    # take it, else of another; inside the wall nothing is left out.
    stuck: list[_Laid] = []
    dropped: list[_Laid] = []
    # The pieces standing with their top left level however far it slopes.
    loose: set[int] = set()
    failing.sort(key=lambda each: each.piece.shape.area)
    for each in failing:
        if each.piece.outline is not None:
            # A piece beside it was joined to it, and the two stand together.
            continue
        laid.remove(each)
        took = _joined(
            each,
            pieces,
            footprint,
            edge_line,
            job,
            joint,
            bed,
            scale,
            angles,
            held=held,
            loose=loose if held is not None else None,
        )
        if took is not None:
            pieces.remove(each.piece)
            for other in stuck:
                if other.piece is took:
                    # A piece that couldn't stand stands joined to this one.
                    stuck.remove(other)
                    laid.append(other)
                    break
        elif (
            alone := _stands(
                each.piece.shape,
                each.piece.edge,
                job,
                bed,
                joint,
                scale,
                edge_line,
                thin=True,
                held=held,
            )
        ) is not None:
            # No neighbour takes it whole, but it stands alone with only a tip
            # thinner than half a coil cut back, as a shape's own tips are cut
            # flat: no coil could lay that tip anyway.
            _stood(each.piece, alone, angles)
            laid.append(each)
        elif (
            held is not None
            and _touches(each.piece.shape, edge_line)
            and (level := _loose_stand(each.piece.shape, job, bed, joint, scale, edge_line, held))
            is not None
        ):
            # Inside an outline a piece it cuts at a slant its layers can't
            # follow stands at its own angle, its top left level, as a part
            # tile the wall's straight edge cuts does when the wall changes
            # size smoothly (requested 2026-12-08; plan, section 6).
            _stood(each.piece, level, angles)
            loose.add(id(each.piece))
            laid.append(each)
        elif _touches(each.piece.shape, edge_line):
            # At the wall's own edge a sliver too small to print, even joined,
            # is left out, as an outline leaves one: a notch in the edge.
            pieces.remove(each.piece)
            dropped.append(each)
        else:
            stuck.append(each)
    if cut_to is not None:
        # Inside an outline a piece that couldn't stand joins a neighbour
        # that stood since it was tried, the pieces the outline cuts with
        # their tops left level among them.
        for each in list(stuck):
            took = _joined(
                each,
                pieces,
                footprint,
                edge_line,
                job,
                joint,
                bed,
                scale,
                angles,
                held=held,
                loose=loose,
            )
            if took is not None:
                stuck.remove(each)
                pieces.remove(each.piece)
        # A piece that can't stand beside one left out at the outline leaves,
        # left out too, a bigger notch in the outline, never a hole: it is
        # left out as the outline leaves one.
        reach = joint + 1e-6 * scale
        moved = True
        while moved and stuck and dropped:
            moved = False
            for each in list(stuck):
                if any(each.piece.shape.distance(gone.piece.shape) <= reach for gone in dropped):
                    stuck.remove(each)
                    pieces.remove(each.piece)
                    dropped.append(each)
                    moved = True
    wall_size = (wall_w, wall_h)
    return _made(
        job,
        big,
        laid,
        stuck,
        steps,
        joint,
        grow,
        scale,
        angles,
        dropped,
        wall_size,
        outlined=cut_to is not None,
        loose=loose,
    )


def _stands(
    shape: Any,
    first: str,
    job: rt.TileJob,
    bed: tuple[float, float],
    joint: float,
    scale: float,
    edge_line: Any,
    *,
    thin: bool = False,
    held: float | None = None,
) -> tuple[str, tuple[tuple[float, float], ...], bool, tuple[float, float] | None] | None:
    """How a piece stands to print: its edge, its outline as it prints, whether
    any of it is softened, and its own angle with the height its level top
    leaves out (None on an edge of its box); or None.  Inside the wall
    nothing of it may be cut back, which would leave a hole; on the wall's own
    edge a tip is cut back as at an outline, and with ``thin`` a tip thinner
    than half a coil anywhere, the last thing tried, once no neighbour takes
    the piece whole.  A piece that can't stand so on
    an edge of its box stands on a straight side of its own at that side's
    angle, as a tile that changes size smoothly does: its top level, only
    the layers a sloping top would cut left out, the gap above it that much
    wider at one corner."""

    from clayline import smooth_tiles as sm
    from clayline import wall_outlines as wo

    if shape.geom_type != "Polygon" or shape.interiors:
        return None
    cleaned = wo._clean(_tidy(shape, scale), scale)
    if cleaned is None:
        return None
    if held is not None:
        # Inside an outline (requested 2026-12-08): no layer's end steps in
        # further than the clay below holds a coil, ``held``, printed, the
        # most Mesh Mode's own last check allows; each edge is tried, as
        # :func:`clayline.wall_outlines.stand` orders them, for one that
        # prints so.
        found = _held_stand(shape, cleaned, first, job, bed, edge_line, held, thin=thin)
    else:
        found = wo.stand(cleaned, first, job, bed)
    # Never with a layer's turn crossing the tile's hollow from front to back,
    # over air: the edge :func:`clayline.wall_outlines.stand` found is the
    # best there is, so a piece that would print so stands another way or
    # joins a neighbour.
    if (
        found is not None
        and not found[1].crossing
        and (
            wo.prints_whole(found[1], shape)
            or _cut_back_fine(shape, found[1].outline, edge_line, job.coil_mm, thin=thin)
        )
    ):
        return found[0], found[1].outline, found[1].softened, None
    convex = shape.convex_hull.area <= shape.area * (1.0 + 1e-9) + 1e-9
    own = sm.stand(np.asarray(cleaned, dtype=np.float64), job, joint, bent=not convex)
    # As a tile that changes size smoothly stands: its top level, the layers a
    # sloping top would cut left out within what the top rule allows.
    if (
        isinstance(own, sm.Standing)
        and own.length <= bed[0] + 1e-6
        and own.rise <= bed[1] + 1e-6
        and (held is None or _steps_in(cleaned, own, job) <= held + 1e-9)
    ):
        # Inside an outline a piece standing so can step out past the layer
        # below as far as a tile changing size smoothly does, holding the
        # relief near its side back, and is said as Smoothly says it; a wall
        # in steps with no outline is as it was (found 2026-12-09: a piece an
        # oval cut, standing so, softened the relief by 6.7 mm and the wall
        # said nothing).
        softened = held is not None and own.step > st.lean_reach(job) * st._FREE_SHARE + 1e-9
        return own.edge, cleaned, softened, (float(own.angle), float(own.lost))
    return None


def _level_kept(cleaned: Any, own: Any) -> tuple[np.ndarray, Any]:
    """A piece standing at its own angle as it prints, along then up from the
    bed, cut at its level top; and that kept part back on the wall."""

    import shapely

    from clayline import smooth_tiles as sm
    from clayline.wall_pattern import _turn

    points = np.asarray(cleaned, dtype=np.float64)
    printed, start, bed = sm.in_print(points, float(own.angle))
    kept = shapely.Polygon(printed).intersection(
        shapely.box(-1.0, -1.0, float(printed[:, 0].max()) + 1.0, float(own.rise))
    )
    if kept.geom_type != "Polygon" or kept.is_empty:
        return printed, None
    ring = np.asarray(kept.exterior.coords[:-1], dtype=np.float64)
    along, rise = ring[:, 0] + start, ring[:, 1] + bed
    c, s = _turn(float(own.angle))
    return ring, shapely.Polygon(np.column_stack((along * c + rise * s, along * s - rise * c)))


def _steps_in(cleaned: Any, own: Any, job: rt.TileJob) -> float:
    """How far, printed, a layer's end of a piece standing at its own angle
    steps in at most from the end of the layer below, as
    :func:`clayline.wall_outlines.standing` measures it on an edge."""

    ring, _wall = _level_kept(cleaned, own)
    layer = job.layer_mm
    top = float(ring[:, 1].max())
    levels = np.unique(np.concatenate((ring[:, 1], np.arange(0.0, top, layer / 4.0), [top])))
    low, high = st.chords(ring, levels)
    dz = np.diff(levels)
    rising = dz > 1e-9
    per_layer = layer / dz[rising]
    out_low = -np.diff(low)[rising] * per_layer
    out_high = np.diff(high)[rising] * per_layer
    return float(max(0.0, (-out_low).max(initial=0.0), (-out_high).max(initial=0.0)))


def _loose_stand(
    shape: Any,
    job: rt.TileJob,
    bed: tuple[float, float],
    joint: float,
    scale: float,
    edge_line: Any,
    held: float,
) -> tuple[str, Any, bool, tuple[float, float]] | None:
    """A piece the outline cuts at a slant its layers can't follow, standing at
    its own angle with its top left level however far the slant runs, as a
    part tile the wall's straight edge cuts does when the wall changes size
    smoothly: only where everything left out reaches the outline, a notch in
    it, and every layer's end lies on the clay below; or None."""

    from clayline import smooth_tiles as sm
    from clayline import wall_outlines as wo

    if shape.geom_type != "Polygon" or shape.interiors:
        return None
    cleaned = wo._clean(_tidy(shape, scale), scale)
    if cleaned is None:
        return None
    convex = shape.convex_hull.area <= shape.area * (1.0 + 1e-9) + 1e-9
    own = sm.stand(np.asarray(cleaned, dtype=np.float64), job, joint, bent=not convex, loose=True)
    if not isinstance(own, sm.Standing):
        return None
    if own.length > bed[0] + 1e-6 or own.rise > bed[1] + 1e-6:
        return None
    _ring, kept = _level_kept(cleaned, own)
    if kept is None or not _cut_back_fine(
        shape, tuple(kept.exterior.coords[:-1]), edge_line, job.coil_mm
    ):
        return None
    if _steps_in(cleaned, own, job) > held + 1e-9:
        return None
    # Its side can step out past the layer below and hold the relief near it
    # back, said as on a piece held to the top rule (_stands).
    softened = own.step > st.lean_reach(job) * st._FREE_SHARE + 1e-9
    return own.edge, cleaned, softened, (float(own.angle), float(own.lost))


def _held_stand(
    shape: Any,
    cleaned: Any,
    first: str,
    job: rt.TileJob,
    bed: tuple[float, float],
    edge_line: Any,
    held: float,
    *,
    thin: bool,
) -> tuple[str, Any] | None:
    """The edge a piece inside an outline stands on, ``first`` tried first: the
    first whose every layer's end lies on the clay below, no further in than
    ``held``, and that prints whole or leaves out only what :func:`_cut_back_fine`
    allows; one with nothing softened before one softened; or None."""

    from clayline import wall_outlines as wo

    softened = None
    for edge in wo._edges(first):
        found = wo.standing(cleaned, edge, job, bed)
        if found is None or found.crossing or found.inward > held + 1e-9:
            continue
        if not (
            wo.prints_whole(found, shape)
            or _cut_back_fine(shape, found.outline, edge_line, job.coil_mm, thin=thin)
        ):
            continue
        if not found.softened:
            return edge, found
        if softened is None:
            softened = (edge, found)
    return softened


def _stood(piece: Any, found: tuple, angles: dict[int, tuple[float, float]]) -> None:
    """Set how a piece stands, and its own angle and the height its level top
    leaves out where it stands on a slanted side of its own."""

    piece.edge, piece.outline, piece.softened, own = found
    if own is None:
        angles.pop(id(piece), None)
    else:
        angles[id(piece)] = own


def _joined(
    each: _Laid,
    pieces: list[Any],
    footprint: Any,
    edge_line: Any,
    job: rt.TileJob,
    joint: float,
    bed: tuple[float, float],
    scale: float,
    angles: dict[int, tuple[float, float]],
    *,
    held: float | None = None,
    loose: set[int] | None = None,
) -> Any | None:
    """Join a piece that can't stand alone to the neighbour it shares most joint
    with, of its own size first, that stands whole joined (on an edge of its
    box or at its own angle, :func:`_stands`); the neighbour that took it, or
    None.  The neighbour takes the piece in; it may be a piece that can't stand alone
    either, the two standing together."""

    piece = each.piece
    gap = joint / 2.0 + 1e-6 * scale
    here = piece.shape.buffer(gap + 0.05, join_style="mitre")
    near = [
        other
        for other in pieces
        if other is not piece and other.shape.distance(piece.shape) <= joint + 1e-6 * scale
    ]
    near.sort(
        key=lambda other: (
            other.size != each.step,
            -here.intersection(other.shape.buffer(gap + 0.05, join_style="mitre")).area,
        )
    )
    # Each neighbour is tried with the joint between the two closed; only when
    # none stands so is each tried again taking in the free joint around the
    # pair as well (:func:`_merged`).
    for filled in (False, True):
        for other in near:
            merged = _merged(piece, other, pieces, footprint, joint, scale, filled=filled)
            if merged is None:
                continue
            found = _stands(merged, other.edge, job, bed, joint, scale, edge_line, held=held)
            if found is None:
                continue
            _stood(other, found, angles)
            other.shape = merged
            other.cut = True
            if loose is not None:
                loose.discard(id(other))
            return other
    if held is None or loose is None:
        return None
    # Inside an outline, a pair the outline cuts at a slant its layers can't
    # follow stands with its top left level, as a piece the outline cuts does.
    for other in near:
        merged = _merged(piece, other, pieces, footprint, joint, scale, filled=False)
        if merged is None or not _touches(merged, edge_line):
            continue
        found = _loose_stand(merged, job, bed, joint, scale, edge_line, held)
        if found is None:
            continue
        _stood(other, found, angles)
        other.shape = merged
        other.cut = True
        loose.add(id(other))
        return other
    return None


def _merged(
    piece: Any,
    other: Any,
    pieces: list[Any],
    footprint: Any,
    joint: float,
    scale: float,
    *,
    filled: bool,
) -> Any | None:
    """Two pieces as one, the joint between them filled and a gap kept from
    every other piece; or None when they don't make one outline.

    First the joint between the two is closed, even where their sides don't
    lie quite parallel and it widens a little along them.  Where a sliver
    comes to its point beside the gap of a third tile, that closing leaves
    the narrowing joint past the point open, a fold in the outline that no
    layer can cross once; ``filled`` takes in, instead, everything within the
    pair's outline drawn taut (its convex hull) that is no nearer than a gap
    to any other piece, so the pair's side runs on along that gap, straight."""

    import shapely

    both = shapely.union_all([piece.shape, other.shape])
    if filled:
        region = both.convex_hull
    else:
        close = 0.75 * joint + 1e-6 * scale
        region = both.buffer(close, join_style="mitre").buffer(-close, join_style="mitre")
    # The joint between the two is filled, and no more: what filling it would
    # bring nearer than a gap to any other piece stays open.  Taken in taut,
    # a gap is kept along each third piece's sides, straight, so the pair's
    # outline has no rounded corner either.
    beside = [
        third.shape.buffer(
            joint * (1.0 - 1e-6),
            **({"join_style": "mitre", "mitre_limit": _MITRE} if filled else {}),
        )
        for third in pieces
        if third is not piece
        and third is not other
        and third.shape.distance(region) < joint + 1e-6 * scale
    ]
    if beside:
        try:
            region = region.difference(shapely.union_all(beside))
        except shapely.errors.GEOSException:
            # Closing the joint can fold the pair's outline over itself where
            # two corners meet at a hair's width, and the cut then fails: the
            # fold is undone first (found 2026-12-09 on hexagons in steps,
            # 12 across, inside an outline of two parts, which could not be
            # planned at all).  Only a pair that failed so takes this.
            region = shapely.make_valid(region).difference(shapely.union_all(beside))
        if region.geom_type == "MultiPolygon":
            # Specks of joint cut off from the two are left as joint.
            biggest = max(region.geoms, key=lambda part: part.area)
            if biggest.area >= both.area * (1.0 - 1e-9):
                region = biggest
    if region.geom_type != "Polygon":
        return None
    try:
        merged = region.intersection(footprint)
    except shapely.errors.GEOSException:
        # As above: a fold in the closed joint, undone first.
        merged = shapely.make_valid(region).intersection(footprint)
    if merged.geom_type != "Polygon" or merged.is_empty or merged.interiors:
        return None
    if filled and not merged.buffer(1e-6 * scale).contains(both):
        return None
    return _tidy(merged, scale)


def _tidy(shape: Any, scale: float) -> Any:
    """A piece without corners a hair apart.  The cuts and joins that make a
    piece can leave two corners a few millionths of a millimetre apart, and
    :func:`clayline.wall_outlines._clean`, reading each against its two
    neighbours, would take both for corners in the middle of a side and drop
    a real corner with them; or, where a cut meets the wall's edge, a bevel
    a thousandth of a millimetre long that no tile can be drawn with.  Two
    corners nearer than a hundredth of a millimetre are one."""

    import shapely

    tidied = shapely.remove_repeated_points(shape, max(1e-6 * scale, _SPECK_MM))
    if tidied.geom_type != "Polygon" or tidied.is_empty or not tidied.is_valid:
        return shape
    return tidied


def _cut_back_fine(
    shape: Any, outline: Any, edge_line: Any, coil: float, *, thin: bool = False
) -> bool:
    """Whether all a piece standing on an edge of its box leaves unprinted may be
    left: every part cut back reaches the wall's own edge, a notch in it, or,
    with ``thin``, is thinner than half a coil, a tip cut flat as the shape's
    own tips are, which no coil could lay anyway; never a hole mid-wall."""

    import shapely

    from clayline import wall_outlines as wo

    # The printed outline grown by a hair first, so the rounding along the
    # sides the two share never joins a tip cut back mid-wall to the wall's
    # edge as one part.
    scale = max(shape.bounds[2] - shape.bounds[0], shape.bounds[3] - shape.bounds[1], 1.0)
    printed = shapely.Polygon(outline).buffer(1e-6 * scale, join_style="mitre")
    lost = shape.difference(printed)
    return all(
        part.area <= wo._DUST_MM2
        or part.distance(edge_line) <= _SHARED_MM
        or (thin and part.buffer(-coil / 4.0).is_empty)
        for part in getattr(lost, "geoms", [lost])
    )


def _touches(shape: Any, edge_line: Any) -> bool:
    """Whether a piece reaches the wall's own edge, along a side or at a corner:
    left out, it leaves a notch in the edge rather than a hole."""

    return bool(shape.distance(edge_line) <= _SHARED_MM)


def _made(
    job: rt.TileJob,
    big: st.ShapedPlan,
    laid: list[_Laid],
    stuck: list[_Laid],
    steps: list[int],
    joint: float,
    grow: float,
    scale: float,
    angles: dict[int, tuple[float, float]],
    dropped: list[_Laid],
    wall: tuple[float, float],
    *,
    outlined: bool = False,
    loose: set[int] | None = None,
) -> st.ShapedPlan:
    """Every piece named and made a tile, with what stops the wall.  ``wall``
    is the wall's width and height.  ``outlined``: the wall is cut to an
    outline, whose edge is the wall's own, so a piece left out there is named
    and said as an outline's cut says it."""

    import shapely

    from clayline import wall_outlines as wo
    from clayline.graded_tiles import MOST_TILES

    # Each small piece belongs to the big tile its area is most in.
    cells = [
        shapely.Polygon(tile.outline).buffer(joint / 2.0 + _HAIR, join_style="mitre")
        for tile in big.tiles
    ]
    tree = shapely.STRtree(cells)
    every = laid + stuck
    if outlined:
        # Inside an outline a piece left out there is named, as an outline's
        # cut names it (requested 2026-12-08).
        every = every + dropped
    for each in every:
        if each.big >= 0:
            continue
        near = tree.query(each.piece.shape, predicate="intersects")
        each.big = int(
            max(near, key=lambda k: (cells[int(k)].intersection(each.piece.shape).area, -int(k)))
        )
    mine: dict[int, list[_Laid]] = {}
    for each in every:
        if each.keep is None:
            mine.setdefault(each.big, []).append(each)
    for number, pieces in mine.items():
        pieces.sort(key=lambda each: (each.j, each.i, each.piece.order))
        for count, each in enumerate(pieces):
            each.piece.name = big.tiles[number].name + letters(count)
    problems: list[str] = []
    warnings = list(big.warnings)
    if stuck:
        names = [each.piece.name for each in sorted(stuck, key=lambda each: each.piece.name)]
        many = len(names) > 1
        said = (
            f"The {'pieces' if many else 'piece'} {wo._named_list(names)} where the tile sizes "
            f"meet can't stand to print on any edge, even joined to a tile beside "
            f"{'them' if many else 'it'}"
        )
        said += f". {_move(job)}, or use fewer sizes."
        problems.append(said)
    rows: dict[int, list[tuple[tuple[int, int, int], rt.Tile]]] = {}
    lost: list[float] = []
    short: list[float] = []
    for each in laid:
        piece = each.piece
        whole = big.tiles[each.big]
        own = angles.get(id(piece))
        angle = None if own is None else own[0]
        if own is not None and loose and id(piece) in loose:
            short.append(own[1])
        elif own is not None:
            lost.append(own[1])
        if each.keep is not None and not piece.cut:
            tile = each.keep
        elif each.keep is not None:
            # A big tile a piece joined, or one the outline cut: still the
            # biggest size, a second part named with -2 and so on.
            tile = rt.Tile(
                piece.name,
                whole.row,
                0,
                _on_wall(piece.outline, wall),
                piece.edge,
                True,
                0,
                whole.outline,
                angle,
            )
        else:
            outline = piece.outline if piece.cut else wo._clean(piece.shape, scale)
            tile = rt.Tile(
                piece.name,
                whole.row,
                0,
                _on_wall(outline, wall),
                piece.edge,
                piece.cut,
                each.step,
                piece.whole if piece.cut else None,
                angle,
            )
        order = (whole.column, 0 if each.keep is not None else 1, 0)
        rows.setdefault(whole.row, []).append((order, tile))
    tiles: list[rt.Tile] = []
    for row in sorted(rows):
        listed = rows[row]
        # Within a big tile, its small tiles in the order of their letters.
        listed.sort(key=lambda item: (item[0], len(item[1].name), item[1].name))
        for column, (_order, tile) in enumerate(listed):
            tiles.append(replace(tile, column=column))
    if len(tiles) > MOST_TILES:
        problems.append(
            f"This wall would have {len(tiles):,} tiles, at most {MOST_TILES:,}. "
            "Use fewer sizes, or fewer tiles across or up."
        )
    if any(each.piece.softened for each in laid if each.piece.cut):
        if outlined and len({tile.size for tile in tiles}) == 1:
            warnings.append(SOFTENED_AT_OUTLINE)
        else:
            warnings.append(SOFTENED_OUTLINED if outlined else SOFTENED)
    if dropped and outlined:
        # The outline is the wall's edge: said as an outline's cut says it.
        names = [each.piece.name for each in dropped]
        tiny = [each.piece.name for each in dropped if wo._too_small(each.piece.shape, job)]
        lying = [name for name in names if name not in tiny]
        said = []
        for listed, why in ((tiny, "small"), (lying, "side")):
            if not listed:
                continue
            many = len(listed) > 1
            it, them = ("they", "them") if many else ("it", "it")
            what = (
                f"{'are' if many else 'is'} too small to print"
                if why == "small"
                else f"{'have' if many else 'has'} no side {it} can stand on to print"
            )
            said.append(
                f"The {'pieces' if many else 'piece'} {wo._named_list(listed)} at the outline "
                f"{what}, even joined to a tile beside {them}, so {it} "
                f"{'are' if many else 'is'} left out."
            )
        warnings.append(" ".join(said))
    elif dropped:
        many = len(dropped) > 1
        warnings.append(
            f"{len(dropped)} {'slivers' if many else 'sliver'} at the wall's edge, where the "
            f"tile sizes meet, {'are' if many else 'is'} too small to print, even joined to a "
            f"tile beside {'them' if many else 'it'}, so {'they are' if many else 'it is'} "
            f"left out, {'each ' if many else ''}a small notch in the wall's edge. "
            f"{_move(job)}, or use fewer sizes."
        )
    level = _level_tops_said(lost, grow, outlined=outlined)
    if level is not None:
        warnings.append(level)
    room = max(joint / 2.0, job.coil_mm / 4.0)
    if any(value > room + 1e-9 for value in short):
        # As a wall that changes size smoothly says it of its part tiles inside
        # an outline: moving the dot, or fewer sizes, kept none whole, and
        # nothing else asked did on every wall (measured 2026-12-09), so the
        # line says how short and stops there.
        count = sum(1 for value in short if value > room + 1e-9)
        warnings.append(
            f"The outline cuts {count:,} {'piece' if count == 1 else 'pieces'} at a slant "
            f"{'its' if count == 1 else 'their'} layers can't follow, so "
            f"{'its top is' if count == 1 else 'their tops are'} left level: each is up to "
            f"{max(short) / grow:.1f} mm short at one corner."
        )
    sizes = [st.tile_print_size(tile) for tile in tiles]
    return st.ShapedPlan(
        tiles=tuple(tiles) if not problems else (),
        problems=tuple(problems),
        warnings=tuple(warnings),
        length=max((size[0] for size in sizes), default=big.length),
        rise=max((size[1] for size in sizes), default=big.rise),
        whole=big.whole,
        flat_only=big.flat_only,
        left_out=tuple(each.piece.name for each in dropped) if outlined else (),
    )


def _on_wall(outline: Any, wall: tuple[float, float]) -> tuple[tuple[float, float], ...]:
    """A piece's corners kept on the wall.  A small tile is taken whole when it
    lies within its size's part of the wall to a hair, so a corner on the
    wall's edge may sit a few millionths of a millimetre past it; a tile is
    placed on its wall by its box, which must not start off it."""

    wide, tall = wall
    return tuple((min(max(float(u), 0.0), wide), min(max(float(v), 0.0), tall)) for u, v in outline)


def _move(job: rt.TileJob) -> str:
    """What moves the tiles in steps: the places, or the one dot."""

    return "Move the places" if job.grow_fields else "Move the dot"


def _level_tops_said(lost: list[float], grow: float, *, outlined: bool = False) -> str | None:
    """What a wall in steps says of the layers left out at the level tops of
    its pieces standing on a slanted side of their own, as Smoothly says it;
    None when none is as much as a tenth of a millimetre, fired.  ``lost`` is
    each such piece's, printed.  Inside an outline the pieces may be the
    outline's as well."""

    found = [value / grow for value in lost if value / grow >= 0.05]
    if not found:
        return None
    count = len(found)
    where = (
        "where the tile sizes meet or at the outline" if outlined else "where the tile sizes meet"
    )
    return (
        f"{count:,} {'piece' if count == 1 else 'pieces'} {where} "
        f"{'stands' if count == 1 else 'stand'} on a slanted side of "
        f"{'its' if count == 1 else 'their'} own with the top level, leaving out the "
        f"layers a sloping top would cut, so the gap above {'it' if count == 1 else 'them'} "
        f"is up to {max(found):.1f} mm wider at one corner."
    )


def most_sizes(
    job: rt.TileJob,
    *,
    wall_w: float,
    wall_h: float,
    pitch_u: float,
    pitch_v: float,
    joint: float,
    grow: float,
    bed: tuple[float, float],
) -> int:
    """The most sizes, at most four, whose smallest whole tiles still lay and
    stand to print on their own edge."""

    from clayline import wall_outlines as wo
    from clayline.graded_tiles import MOST_SIZES

    sizes = 1
    for level in range(1, MOST_SIZES):
        if (
            _stands_at(
                job,
                level,
                wall_w=wall_w,
                wall_h=wall_h,
                pitch_u=pitch_u,
                pitch_v=pitch_v,
                joint=joint,
                grow=grow,
                bed=bed,
                stand=wo.stand,
            )
            is not None
        ):
            break
        sizes = level + 1
    return sizes


def _stands_at(job: rt.TileJob, level: int, *, stand: Any, bed: Any, **wall: Any) -> str | None:
    """Why the whole tiles ``level`` steps smaller can't print, or None when
    each kind of them stands."""

    middle = (wall["wall_w"] / 2.0, wall["wall_h"] / 2.0)
    box = (middle[0] - 1.0, middle[1] - 1.0, middle[0] + 1.0, middle[1] + 1.0)
    small = lattice_at(job, level, box, **wall)
    if isinstance(small, str):
        return small
    seen: set[tuple] = set()
    for each in small:
        left = min(u for u, _v in each.outline)
        bottom = min(v for _u, v in each.outline)
        key = (
            each.edge,
            tuple((round(u - left, 6), round(v - bottom, 6)) for u, v in each.outline),
        )
        if key in seen:
            continue
        seen.add(key)
        if stand(each.outline, each.edge, job, bed) is None:
            return "stand"
    return None


def _noun(job: rt.TileJob) -> str:
    if job.shape == "brick":
        return "leaning bricks"
    return {"hexagon": "hexagons", "triangle": "triangles"}[job.shape]


def bed_of(job: rt.TileJob) -> tuple[float, float]:
    """The longest a piece may be along its layers, the bed less the inch, and
    the tallest it may stand, the printer's height."""

    from clayline.profiles import load_profile

    bounds = load_profile(job.profile).work_bounds
    return bounds.max_x - bounds.min_x - rt.BED_MARGIN_MM, bounds.max_z


def wall_of(job: rt.TileJob, pitch_u: float, pitch_v: float, joint: float) -> dict[str, float]:
    """The wall's own numbers from a tile's pitch, printed, as :func:`lattice_at` reads them."""

    return {
        "wall_w": pitch_u * job.columns - joint,
        "wall_h": pitch_v * job.rows - joint,
        "pitch_u": pitch_u,
        "pitch_v": pitch_v,
        "joint": joint,
        "grow": 1.0 / (1.0 - job.shrinkage_percent / 100.0),
    }


def sizes_most(
    job: rt.TileJob, pitch_u: float, pitch_v: float, joint: float, outline: Any = None
) -> int:
    """The most sizes as the facts give it, from a tile's pitch: with Sizes on
    auto the number the wall was planned with (:func:`_auto`), inside its
    outline when it has one, so the page draws the same steps; with a number
    typed, :func:`most_sizes`."""

    wall = wall_of(job, pitch_u, pitch_v, joint)
    if job.sizes is None:
        return _auto(job, bed_of(job), wall, outline)[0]
    return most_sizes(job, bed=bed_of(job), **wall)


# The walls Sizes on auto last planned, by job and wall, so the facts read the
# number of sizes the plan just used without planning the wall again.
# A plan and a save may ask at once, so the list is read and written under a lock.
_AUTO_PLANNED: dict[str, tuple[int, st.ShapedPlan]] = {}
_AUTO_KEPT = 8
_AUTO_LOCK = threading.Lock()


def _auto(
    job: rt.TileJob, bed: tuple[float, float], wall: dict[str, float], outline: Any = None
) -> tuple[int, Any]:
    """Sizes on auto: the most sizes that print, and the wall planned with them.
    That is :func:`most_sizes`, the most whose smallest whole tiles stand, or
    fewer while the pieces where the sizes meet can't all stand even joined
    (found 2026-12-09: two rows of hexagons on a tall wall planned in two sizes
    but stopped in three, the most their whole tiles allow); down to two, below
    which the wall at the most says why it stops.  ``outline`` is the region
    the wall is cut to, or None."""

    from clayline.wall_outlines import region_key

    key = repr((job, bed, sorted((name, round(value, 6)) for name, value in wall.items())))
    if outline is not None:
        # A relief's own outline comes with the relief, not the job.
        key += region_key(outline)
    with _AUTO_LOCK:
        found = _AUTO_PLANNED.get(key)
    if found is not None:
        return found
    most = most_sizes(job, bed=bed, **wall)
    tiles = {"tile_w": wall["pitch_u"] - wall["joint"], "tile_h": wall["pitch_v"] - wall["joint"]}
    first = None
    for sizes in range(most, 0, -1):
        planned = plan_stepped(job, sizes=sizes, bed=bed, outline=outline, **tiles, **wall)
        if first is None:
            first = (sizes, planned)
        if not planned.problems or sizes <= 2:
            break
    found = (sizes, planned) if not planned.problems else first
    assert found is not None
    with _AUTO_LOCK:
        while len(_AUTO_PLANNED) >= _AUTO_KEPT:
            _AUTO_PLANNED.pop(next(iter(_AUTO_PLANNED)))
        _AUTO_PLANNED[key] = found
    return found


def stepped_hanger(
    job: rt.TileJob, shaped: st.ShapedPlan, grow: float, big: st.ShapedPlan
) -> tuple[Any, str, float, tuple[str, ...]]:
    """The hanger on a wall of hexagons in steps, hung by the band their layers
    share: each tile whose band holds the groove
    hangs on a short rail of its own, as tiles in steps do, and the rest are
    flat with the reason (requested 2026-12-08).  Answers what
    :func:`clayline.shaped_hangers.shaped_hanger` answers for the wall of big
    tiles ``big``, with the note naming the tiles in steps made flat."""

    from clayline import shaped_hangers as sh

    back, why, tall, _notes = sh.shaped_hanger(job, big, grow)
    if back is None or not shaped.tiles:
        # The big tiles can't hang either: the same reason as all the same.
        return back, why, tall, ()
    flat = [tile for tile in shaped.tiles if sh._groove(job, tile, grow) is None]
    if not flat:
        return back, why, tall, ()
    need = rt._least(rt._hook(job, grow).need / grow)
    leaning = [tile.name for tile in flat if tile.angle is not None]
    short = [tile.name for tile in flat if tile.angle is None]
    said = []
    if short:
        many = len(short) > 1
        said.append(
            f"{'The tiles' if many else 'The tile'} {sh._listed(short)} "
            f"{'are' if many else 'is'} too short for it on this rail, which needs at least "
            f"{need} mm of height all the way across."
        )
    if leaning:
        many = len(leaning) > 1
        said.append(
            f"{'The pieces' if many else 'The piece'} {sh._listed(leaning)} "
            f"{'stand' if many else 'stands'} to print on a slanted side, so the groove, laid "
            "alike in every layer, would not run level on "
            f"{'them' if many else 'it'}."
        )
    note = (
        f"Each tile that has room for a {job.design} hangs on a short rail of its own. "
        + " ".join(said)
        + f" {'They are' if len(flat) > 1 else 'It is'} flat for now, for magnets or adhesive. "
        f"Fewer sizes or a shorter rail keeps the {job.design} on more tiles."
    )
    return back, why, tall, (note,)


def _big_of(plan_: rt.WallPlan) -> st.ShapedPlan:
    """The big tiles a planned wall in steps was laid from."""

    return st.plan_shaped(
        plan_.job,
        wall_w=plan_.wall_w,
        wall_h=plan_.wall_h,
        pitch_u=plan_.pitch_u,
        pitch_v=plan_.pitch_v,
        joint=plan_.joint,
        tile_w=plan_.pitch_u - plan_.joint,
        tile_h=plan_.pitch_v - plan_.joint,
        grow=plan_.grow,
    )


def big_middles(plan_: rt.WallPlan) -> FloatArray:
    """The middle of every big tile, before any is laid smaller, as (across,
    up) pairs in printed wall millimetres: a place keeps the big tiles whose
    middles it holds at the biggest size."""

    big = _big_of(plan_)
    return np.array([middle_of(tile.outline) for tile in big.tiles]).reshape(-1, 2)


def big_facts(plan_: rt.WallPlan) -> dict[str, Any]:
    """What the page needs to work out the steps while a place moves: every big
    tile's outline and middle, fired, its row and column, and the tiles beside
    it by number (``around``)."""

    big = _big_of(plan_)
    around = neighbours(big.tiles, plan_.joint)
    fired = plan_.fired
    return {
        "tiles": [
            {
                "outline": [[fired(float(u)), fired(float(v))] for u, v in tile.outline],
                "middle": [fired(value) for value in middle_of(tile.outline)],
                "row": tile.row,
                "column": tile.column,
                "around": sorted(near),
            }
            for tile, near in zip(big.tiles, around, strict=True)
        ]
    }


def sizes_of(plan_: rt.WallPlan) -> list[tuple[int, float, float]]:
    """Each size on a wall in steps, biggest first: its step and its whole
    tile's width and height, printed, from the widest and tallest whole tile
    of that size (any piece of it when none is whole)."""

    found: dict[int, list[rt.Tile]] = {}
    for tile in plan_.tiles:
        found.setdefault(tile.size, []).append(tile)
    sizes = []
    for step in sorted(found):
        tiles = [tile for tile in found[step] if tile.cut_from is None and not tile.part]
        tiles = tiles or found[step]
        sizes.append((step, max(tile.box[2] for tile in tiles), max(tile.box[3] for tile in tiles)))
    return sizes


def plan(
    job: rt.TileJob,
    *,
    wall_w: float,
    wall_h: float,
    pitch_u: float,
    pitch_v: float,
    joint: float,
    grow: float,
    outline: Any = None,
) -> st.ShapedPlan:
    """The tiles of a wall in steps of this module's shapes, with what stops
    them; cut to ``outline``, a region on the wall, when it has one."""

    bed = bed_of(job)
    wall = {
        "wall_w": wall_w,
        "wall_h": wall_h,
        "pitch_u": pitch_u,
        "pitch_v": pitch_v,
        "joint": joint,
        "grow": grow,
    }
    if job.sizes is None:
        return _auto(job, bed, wall, outline)[1]
    most = most_sizes(job, bed=bed, **wall)
    sizes = int(job.sizes)
    if sizes > most:
        from clayline.shaped_hangers import takes_hanger

        steps = sizes - 1
        return st.ShapedPlan(
            tiles=(),
            problems=(
                f"The smallest {_noun(job)}, {steps} {'size' if steps == 1 else 'sizes'} "
                f"smaller than the biggest, would be too small to stand and print with a "
                f"{job.coil_mm:g} mm coil. Use fewer sizes, or fewer tiles across or up.",
            ),
            warnings=(),
            length=pitch_u,
            rise=pitch_v,
            whole=(pitch_u - joint, pitch_v - joint),
            flat_only=not takes_hanger(job),
        )
    return plan_stepped(
        job,
        sizes=sizes,
        tile_w=pitch_u - joint,
        tile_h=pitch_v - joint,
        bed=bed,
        outline=outline,
        **wall,
    )
