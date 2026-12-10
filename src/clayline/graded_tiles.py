"""Tiles in steps: whole near a point on the wall, smaller further out
(requested 2026-12-07, docs/plan-shaped-tiles.md, section 9.2).

The wall starts as its grid of whole tiles, Across by Up.  The potter places a
point and a ring.  A tile is grown by half a gap all round into its cell; a
cell further from the point than the ring's share of its reach is split into
two by two equal cells, each shrunk back by half a gap, and so on, so a big
tile's side is exactly two small tiles and one gap, and the gap is the same
everywhere:

- the step asked at a distance ``d`` from the point is
  ``min(sizes - 1, floor(d * (sizes - 1) / reach))``, read at each cell's middle;
- the tile the point is on stays whole (a point in a gap takes the nearest
  tile, the lower one on a tie, then the left);
- no tile shares any length of side with one two or more steps smaller.  Where
  that would split the point's tile, the tiles next to it are kept bigger
  instead: a tile beside one that may not split is joined back into its
  quarter, and nothing it was joined from is split again.

Every tile is an upright rectangle on the wall's own edge, built through
:func:`clayline.shaped_tiles.build_piece` like a brick.  Its name is its big
tile's, with one suffix for each split: -1 bottom left, -2 bottom right, -3 top
left, -4 top right.  So r02c04-3-1 is the bottom-left quarter of r02c04's
top-left quarter, and a small tile sorts beside the tile it was cut from.

Level bricks come in steps too (plan, section 9.2): a brick splits into two
courses, two bricks below and a half, a whole and a half above, so each course
keeps the bond.  Where the brick beside it splits as well, the two halves
meeting at the old joint are one brick; half bricks stay only where sizes
change and at the wall's sides.  At every size the lower course has its
joints on whole bricks and the upper course half a brick along, as on the
wall of whole bricks.  Names run -1 and -2 along the bottom course and -3 to
-5 along the top; a brick across an old joint takes its left brick's -5.

The split is worked on whole numbers, a lattice of the smallest cells, and
turned into millimetres last, so tiles meet and the wall is tiled exactly.
Every length here is printed, in wall millimetres from the wall's bottom left.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from clayline import relief_tiles as rt
from clayline import shaped_tiles as st
from clayline import size_fields

# How many sizes a wall may have, the biggest included.
MOST_SIZES = 4
# The most tiles a wall may have.  The page's own limit is the same number.
MOST_TILES = 10_000
# What a layer needs along it and how tall a piece must stand: four coils
# along, and four layers up (plan, section 1).
_LEAST_ALONG_COILS = 4.0
_LEAST_RISE_LAYERS = 4.0
# A share past which the step asked moves on is rounded this close, so a
# cell's middle exactly on a ring is read the same every time.
_ON_A_RING = 1e-9


def _sizes_at(job: rt.TileJob, pitch_u: float, pitch_v: float, joint: float, depth: int):
    """A tile's width and height on the wall after ``depth`` splits, printed."""

    share = 2.0**depth
    return pitch_u / share - joint, pitch_v / share - joint


def _floors(job: rt.TileJob, width: float, height: float) -> tuple[bool, bool]:
    """Whether a tile this size has room along its layers, and stands tall enough."""

    upright = job.stand_on in ("bottom", "top")
    along, rise = (width, height) if upright else (height, width)
    return (
        along >= _LEAST_ALONG_COILS * job.coil_mm - 1e-9,
        rise >= _LEAST_RISE_LAYERS * job.layer_mm - 1e-9,
    )


def most_sizes(job: rt.TileJob, pitch_u: float, pitch_v: float, joint: float) -> int:
    """The most sizes, at most four, whose smallest still prints on the chosen edge.

    Level bricks split into courses with half bricks in them, so their half
    bricks, half as long, must print too."""

    from clayline import graded_shapes

    if graded_shapes.own_path(job):
        # Every other shape (requested 2026-12-08): the deepest step whose
        # smallest whole tiles lay and stand.
        return graded_shapes.sizes_most(job, pitch_u, pitch_v, joint)
    sizes = 1
    for depth in range(1, MOST_SIZES):
        width, height = _sizes_at(job, pitch_u, pitch_v, joint, depth)
        if not all(_floors(job, width, height)):
            break
        if _bricks(job) and not all(_floors(job, pitch_u / 2.0 ** (depth + 1) - joint, height)):
            break
        sizes = depth + 1
    return sizes


def _bricks(job: rt.TileJob) -> bool:
    """Whether a wall in steps is of level bricks."""

    return job.shape == "brick"


def _point_tile(
    job: rt.TileJob, px: float, py: float, pitch_u: float, pitch_v: float, joint: float
):
    """The big tile the point is on, as (row, column): in a gap, the nearest tile,
    the lower one on a tie, then the left."""

    width, height = pitch_u - joint, pitch_v - joint
    best: tuple[float, int, int] | None = None
    for row in range(job.rows):
        bottom = row * pitch_v
        dv = max(bottom - py, 0.0, py - (bottom + height))
        for column in range(job.columns):
            left = column * pitch_u
            du = max(left - px, 0.0, px - (left + width))
            far = math.hypot(du, dv)
            if best is None or far < best[0] - 1e-9:
                best = (far, row, column)
    assert best is not None
    return best[1], best[2]


def _blocks(mask: np.ndarray, size: int) -> np.ndarray:
    """A mask over blocks, spread back over the lattice's smallest cells."""

    return np.repeat(np.repeat(mask, size, axis=0), size, axis=1)


def split_depths(
    job: rt.TileJob,
    *,
    sizes: int,
    wall_w: float,
    wall_h: float,
    pitch_u: float,
    pitch_v: float,
    joint: float,
) -> tuple[np.ndarray, tuple[int, int]]:
    """How many times each of the smallest cells' tiles is split, and the point's tile.

    The answer is a lattice ``rows * 2**(sizes-1)`` by ``columns * 2**(sizes-1)``,
    row 0 at the bottom.  A tile split ``k`` times covers an aligned block of
    ``2**(sizes-1-k)`` cells each way, all holding ``k``.
    """

    if size_fields.many(job):
        return _split_by_places(
            job,
            sizes=sizes,
            wall_w=wall_w,
            wall_h=wall_h,
            pitch_u=pitch_u,
            pitch_v=pitch_v,
            joint=joint,
        )
    assert job.grow_point is not None
    deepest = sizes - 1
    fine = 2**deepest
    x_share, y_share, reach_share = (float(value) for value in job.grow_point)
    px, py = x_share * wall_w, y_share * wall_h
    reach = reach_share * wall_w
    point_row, point_column = _point_tile(job, px, py, pitch_u, pitch_v, joint)
    depth = np.zeros((job.rows * fine, job.columns * fine), dtype=np.int16)
    # How deep each cell may still go.  The point's tile never splits; a tile
    # joined back next to one that may not split never splits again past it.
    cap = np.full_like(depth, deepest)
    cap[
        point_row * fine : (point_row + 1) * fine, point_column * fine : (point_column + 1) * fine
    ] = 0
    if deepest == 0:
        return depth, (point_row, point_column)
    for level in range(deepest):
        block = 2 ** (deepest - level)
        across = pitch_u / 2**level
        up = pitch_v / 2**level
        rows, columns = depth.shape[0] // block, depth.shape[1] // block
        here = depth[::block, ::block] == level
        gx = np.arange(columns)[None, :]
        gy = np.arange(rows)[:, None]
        # A cell's middle is its tile's middle.
        middle_u = gx * across + (across - joint) / 2.0
        middle_v = gy * up + (up - joint) / 2.0
        far = np.hypot(middle_u - px, middle_v - py)
        asked = np.minimum(deepest, np.floor(far * deepest / reach + _ON_A_RING))
        split = here & (asked > level) & (cap[::block, ::block] > level)
        depth[_blocks(split, block)] = level + 1
    _balance(depth, cap, deepest)
    return depth, (point_row, point_column)


def _split_by_places(
    job: rt.TileJob,
    *,
    sizes: int,
    wall_w: float,
    wall_h: float,
    pitch_u: float,
    pitch_v: float,
    joint: float,
) -> tuple[np.ndarray, tuple[int, int] | None]:
    """:func:`split_depths` for any number of places of any kind (requested
    2026-12-08; docs/plan-size-fields-and-outline-shapes.md, section 2): the
    step asked at a cell's middle is the smallest any place asks, and the tile
    each dot is on and every tile whose middle is inside a place stay whole.
    The point's tile given back is the first dot's, or None with no dot."""

    sizer = size_fields.Sizer.of(job, wall_w, wall_h)
    deepest = sizes - 1
    fine = 2**deepest
    depth = np.zeros((job.rows * fine, job.columns * fine), dtype=np.int16)
    cap = np.full_like(depth, deepest)
    first = None
    for px, py in sizer.dots():
        row, column = _point_tile(job, px, py, pitch_u, pitch_v, joint)
        first = first or (row, column)
        cap[row * fine : (row + 1) * fine, column * fine : (column + 1) * fine] = 0
    middle_u = np.arange(job.columns)[None, :] * pitch_u + (pitch_u - joint) / 2.0
    middle_v = np.arange(job.rows)[:, None] * pitch_v + (pitch_v - joint) / 2.0
    held = sizer.inside(middle_u, middle_v)
    cap[_blocks(held, fine)] = 0
    if deepest == 0:
        return depth, first
    for level in range(deepest):
        block = 2 ** (deepest - level)
        across = pitch_u / 2**level
        up = pitch_v / 2**level
        rows, columns = depth.shape[0] // block, depth.shape[1] // block
        here = depth[::block, ::block] == level
        gx = np.arange(columns)[None, :]
        gy = np.arange(rows)[:, None]
        middle_u = gx * across + (across - joint) / 2.0
        middle_v = gy * up + (up - joint) / 2.0
        asked = sizer.asked(middle_u, middle_v, deepest)
        split = here & (asked > level) & (cap[::block, ::block] > level)
        depth[_blocks(split, block)] = level + 1
    _balance(depth, cap, deepest)
    return depth, first


def _balance(depth: np.ndarray, cap: np.ndarray, deepest: int) -> None:
    """Split or join tiles until none shares a side with one two steps smaller.

    The coarser of two such tiles is split while its cells may go deeper.  When
    none may, each finer tile is joined back into its quarter, and its cells
    may never go deeper than that quarter again.  Joining only ever lowers what
    a cell may reach, and splitting only ever goes deeper within it, so this
    ends.
    """

    for _turn in range(100_000):
        pairs: list[tuple[int, int, int, int]] = []
        for first, second in (
            (depth[:, :-1], depth[:, 1:]),
            (depth[:-1, :], depth[1:, :]),
        ):
            gaps = first.astype(np.int32) - second.astype(np.int32)
            ys, xs = np.nonzero(np.abs(gaps) >= 2)
            if not len(ys):
                continue
            horizontal = first.shape[1] == depth.shape[1] - 1
            for y, x in zip(ys.tolist(), xs.tolist(), strict=True):
                other = (y, x + 1) if horizontal else (y + 1, x)
                if gaps[y, x] > 0:
                    pairs.append((*other, y, x))
                else:
                    pairs.append((y, x, *other))
        if not pairs:
            return
        splits: set[tuple[int, int, int]] = set()
        for cy, cx, _fy, _fx in pairs:
            coarse = int(depth[cy, cx])
            size = 2 ** (deepest - coarse)
            top, left = cy - cy % size, cx - cx % size
            if cap[top : top + size, left : left + size].min() > coarse:
                splits.add((top, left, coarse))
        if splits:
            for top, left, coarse in splits:
                size = 2 ** (deepest - coarse)
                depth[top : top + size, left : left + size] = coarse + 1
            continue
        # Every quarter to join is read before any is joined: a tile meets
        # its neighbour along many of the smallest cells.
        joins: set[tuple[int, int, int]] = set()
        for _cy, _cx, fy, fx in pairs:
            parent = int(depth[fy, fx]) - 1
            size = 2 ** (deepest - parent)
            joins.add((fy - fy % size, fx - fx % size, parent))
        for top, left, parent in joins:
            size = 2 ** (deepest - parent)
            area = (slice(top, top + size), slice(left, left + size))
            depth[area] = np.minimum(depth[area], parent)
            cap[area] = np.minimum(cap[area], parent)
    raise RuntimeError("The tiles in steps did not settle.")


def _suffix(i: int, j: int, level: int) -> str:
    """A small tile's suffixes, one for each split: -1 bottom left, -2 bottom
    right, -3 top left, -4 top right, the first split first."""

    marks = []
    for step in range(level - 1, -1, -1):
        marks.append(f"-{1 + ((i >> step) & 1) + 2 * ((j >> step) & 1)}")
    return "".join(marks)


def big_middles(job: rt.TileJob, pitch_u: float, pitch_v: float, joint: float) -> np.ndarray:
    """The middle of every big tile of a wall in steps, before any is split, as
    (across, up) pairs in printed wall millimetres: the tiles a place keeps at
    the biggest size when it holds their middles (requested 2026-12-08)."""

    if _bricks(job):
        across, up = pitch_u / 2.0, pitch_v
        rows, columns = _brick_raster(job, 0)
        found = _bricks_at(np.zeros((rows, columns), dtype=np.int16), 0, 0)
        return np.array(
            [
                (
                    (leaf.start + leaf.end) * across / 2.0 - joint / 2.0,
                    (2 * leaf.course + 1) * up / 2.0 - joint / 2.0,
                )
                for leaf in found
            ]
        ).reshape(-1, 2)
    gu, gv = np.meshgrid(np.arange(job.columns), np.arange(job.rows))
    return np.column_stack(
        (
            (gu * pitch_u + (pitch_u - joint) / 2.0).ravel(),
            (gv * pitch_v + (pitch_v - joint) / 2.0).ravel(),
        )
    )


def leaves(depth: np.ndarray, deepest: int) -> list[tuple[int, int, int]]:
    """Every tile as (level, gx, gy): its splits, and its place counted in tiles
    of its own size from the wall's bottom left."""

    found = []
    for level in range(deepest + 1):
        block = 2 ** (deepest - level)
        gy, gx = np.nonzero(depth[::block, ::block] == level)
        found.extend((level, int(x), int(y)) for x, y in zip(gx.tolist(), gy.tolist(), strict=True))
    return found


def plan_graded(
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
    """The tiles of a wall in steps, with what stops them.  ``outline``, the
    region of the wall's outline, is read by the shapes cut to fit where
    sizes meet, which cut to it as they are laid (sizes inside outlines,
    requested 2026-12-08); rectangles and level bricks are cut after."""

    if size_fields.many(job):
        size_fields.check(job, wall_w, wall_h)
    else:
        point = job.grow_point
        if point is None or len(point) != 3 or not all(math.isfinite(float(v)) for v in point):
            raise ValueError("A wall in steps needs its point and its Reach.")
        if not (0.0 <= point[0] <= 1.0 and 0.0 <= point[1] <= 1.0):
            raise ValueError("The point must be on the wall.")
        if not point[2] > 0.0:
            raise ValueError("The point's Reach must be more than zero.")
    if job.sizes is not None and not (
        float(job.sizes).is_integer() and 1 <= int(job.sizes) <= MOST_SIZES
    ):
        raise ValueError(f"Sizes must be a whole number from 1 to {MOST_SIZES}.")
    from clayline import graded_shapes

    if graded_shapes.own_path(job):
        # Hexagons, triangles, diamonds, fish scales and leaning bricks
        # (requested 2026-12-08): laid at the biggest size, each smaller size
        # cut to its own part of the wall.
        return graded_shapes.plan(
            job,
            wall_w=wall_w,
            wall_h=wall_h,
            pitch_u=pitch_u,
            pitch_v=pitch_v,
            joint=joint,
            grow=grow,
            outline=outline,
        )
    problems: list[str] = []
    coil = job.coil_mm
    upright = job.stand_on in ("bottom", "top")
    whole = _sizes_at(job, pitch_u, pitch_v, joint, 0)
    length, rise = (whole[0], whole[1]) if upright else (whole[1], whole[0])
    sizes = most_sizes(job, pitch_u, pitch_v, joint) if job.sizes is None else int(job.sizes)
    if _bricks(job):
        return _plan_bricks(
            job,
            sizes=sizes,
            wall_w=wall_w,
            wall_h=wall_h,
            pitch_u=pitch_u,
            pitch_v=pitch_v,
            joint=joint,
            grow=grow,
            length=length,
            rise=rise,
            whole=whole,
        )
    depth, _point = split_depths(
        job,
        sizes=sizes,
        wall_w=wall_w,
        wall_h=wall_h,
        pitch_u=pitch_u,
        pitch_v=pitch_v,
        joint=joint,
    )
    deepest = sizes - 1
    found = leaves(depth, deepest)
    smallest = max((level for level, _gx, _gy in found), default=0)
    if smallest > 0:
        width, height = _sizes_at(job, pitch_u, pitch_v, joint, smallest)
        along_ok, rise_ok = _floors(job, width, height)
        fewer = "tiles across" if upright else "rows"
        if not along_ok:
            side, words = (width, "wide") if upright else (height, "tall")
            problems.append(
                f"The smallest tiles would be {rt._short(max(side, 0.0) / grow)} mm {words}, "
                f"too small to print with a {coil:g} mm coil. Use fewer sizes or fewer {fewer}."
            )
        elif not rise_ok:
            side, words = (height, "tall") if upright else (width, "wide")
            fewer = "rows" if upright else "tiles across"
            problems.append(
                f"The smallest tiles would be {rt._short(max(side, 0.0) / grow)} mm {words}, "
                f"too small to print. Use fewer sizes or fewer {fewer}."
            )
    if len(found) > MOST_TILES:
        # Only what can be changed while the wall is not drawn: the page shows
        # this in place of the wall, where the ring can't be dragged.
        problems.append(
            f"This wall would have {len(found):,} tiles, at most {MOST_TILES:,}. "
            "Use fewer sizes, or fewer tiles across or up."
        )
    tiles: tuple[rt.Tile, ...] = ()
    if not problems:
        tiles = _tiles(job, found, pitch_u, pitch_v, joint, deepest)
    return st.ShapedPlan(
        tiles=tiles,
        problems=tuple(problems),
        warnings=(),
        length=length,
        rise=rise,
        whole=whole,
        flat_only=False,
    )


def _tiles(
    job: rt.TileJob,
    found: list[tuple[int, int, int]],
    pitch_u: float,
    pitch_v: float,
    joint: float,
    deepest: int,
) -> tuple[rt.Tile, ...]:
    """Every tile with its outline and name: each row of the big grid from the
    left, a small tile beside the tile it was cut from.  Each stands on the
    edge its lower-left cell on the finest grid gives it (rt.place_edge,
    requested 2026-12-08)."""

    digits = max(2, len(str(max(job.rows, job.columns))))
    rows: list[list[tuple[str, tuple, int, str]]] = [[] for _ in range(job.rows)]
    for level, gx, gy in found:
        share = 2**level
        across, up = pitch_u / share, pitch_v / share
        left, bottom = gx * across, gy * up
        right, top = left + across - joint, bottom + up - joint
        row, column = gy >> level, gx >> level
        name = f"r{row + 1:0{digits}d}c{column + 1:0{digits}d}" + _suffix(
            gx & (share - 1), gy & (share - 1), level
        )
        outline = ((left, bottom), (right, bottom), (right, top), (left, top))
        finer = deepest - level
        edge = rt.place_edge(job, gy << finer, gx << finer)
        rows[row].append((name, outline, level, edge))
    tiles = []
    for row, pieces in enumerate(rows):
        pieces.sort(key=lambda piece: piece[0])
        for column, (name, outline, level, edge) in enumerate(pieces):
            tiles.append(rt.Tile(name, row, column, outline, edge, False, level))
    return tuple(tiles)


# ------------------------------------------------------------ level bricks
#
# Worked on whole numbers: a column is half a brick at the smallest size (a
# brick there is two columns long, its half one), a row one course at the
# smallest size.  Each raster cell holds how many times the brick over it
# was split, and the bricks at each size are read back from it.


@dataclass(frozen=True)
class BrickLeaf:
    """One brick of a wall in steps, on the raster: its splits, its course at
    its own size (0 at the wall's bottom), its first and last column, and
    the brick of its size it was cut from, counted along its course."""

    level: int
    course: int
    start: int
    end: int
    brick: int


def _brick_raster(job: rt.TileJob, deepest: int) -> tuple[int, int]:
    return job.rows * 2**deepest, job.columns * 2 ** (deepest + 1)


def _course(level: int, deepest: int) -> tuple[int, int]:
    """A brick's length and a course's height at ``level``, in raster cells."""

    return 2 ** (deepest + 1 - level), 2 ** (deepest - level)


def _bricks_at(depth: np.ndarray, level: int, deepest: int) -> list[BrickLeaf]:
    """Every brick at ``level`` over the wall as it is split now, whole or a
    half: each half of a brick is there where the raster under it is split
    at least ``level`` times, and inside the wall."""

    long, tall = _course(level, deepest)
    rows, columns = depth.shape
    half = long // 2
    courses = np.arange(rows // tall)
    offset = (courses % 2) * half
    count = -(-(columns + half) // long)
    start = np.arange(count)[None, :] * long - offset[:, None]
    lines = depth[courses * tall]
    kept = []
    for a in (start, start + half):
        inside = (a >= 0) & (a + half <= columns)
        under = np.take_along_axis(lines, np.clip(a, 0, columns - 1), axis=1)
        kept.append(inside & (under >= level))
    left, right = kept
    found = []
    for course, brick in zip(*np.nonzero(left | right), strict=True):
        first = int(start[course, brick])
        found.append(
            BrickLeaf(
                level,
                int(course),
                first if left[course, brick] else first + half,
                first + long if right[course, brick] else first + half,
                int(brick),
            )
        )
    return found


def _brick_holding(depth: np.ndarray, level: int, deepest: int, y: int, x: int) -> BrickLeaf:
    """The brick at ``level`` over raster cell (y, x), which must be inside one."""

    long, tall = _course(level, deepest)
    columns = depth.shape[1]
    half = long // 2
    course = y // tall
    offset = (course % 2) * half
    brick = (x + offset) // long
    first = brick * long - offset
    line = depth[course * tall]
    halves = [
        (a, a + half)
        for a in (first, first + half)
        if a >= 0 and a + half <= columns and (a <= x < a + half or line[a] >= level)
    ]
    return BrickLeaf(level, course, halves[0][0], halves[-1][1], brick)


def _set(array: np.ndarray, leaf: BrickLeaf, deepest: int, value: int, least: bool) -> None:
    _long, tall = _course(leaf.level, deepest)
    area = (slice(leaf.course * tall, (leaf.course + 1) * tall), slice(leaf.start, leaf.end))
    array[area] = np.minimum(array[area], value) if least else value


def brick_depths(
    job: rt.TileJob,
    *,
    sizes: int,
    wall_w: float,
    wall_h: float,
    pitch_u: float,
    pitch_v: float,
    joint: float,
) -> np.ndarray:
    """How many times the brick over each raster cell of a level brick wall in
    steps is split: rows of courses at the smallest size, columns of half a
    brick there, row 0 at the bottom."""

    deepest = sizes - 1
    rows, columns = _brick_raster(job, deepest)
    depth = np.zeros((rows, columns), dtype=np.int16)
    cap = np.full_like(depth, deepest)
    across = pitch_u / 2 ** (deepest + 1)
    up = pitch_v / 2**deepest
    if size_fields.many(job):
        # Any number of places of any kind (requested 2026-12-08): the step
        # asked is the smallest any place asks; the brick each dot is on and
        # every brick whose middle is inside a place stay whole.
        sizer = size_fields.Sizer.of(job, wall_w, wall_h)
        dots = sizer.dots()

        def ask(u: float, v: float) -> int:
            return int(sizer.asked(np.array(u), np.array(v), deepest))

    else:
        assert job.grow_point is not None
        x_share, y_share, reach_share = (float(value) for value in job.grow_point)
        reach = reach_share * wall_w
        sizer = None
        dots = [(x_share * wall_w, y_share * wall_h)]

        def ask(u: float, v: float) -> int:
            px, py = dots[0]
            far = math.hypot(u - px, v - py)
            return min(deepest, math.floor(far * deepest / reach + _ON_A_RING))

    whole = _bricks_at(depth, 0, deepest)
    _long, tall = _course(0, deepest)
    for px, py in dots:
        # The brick a dot is on never splits: in a gap the nearest, the lower
        # one on a tie, then the left.
        best: tuple[float, BrickLeaf] | None = None
        for leaf in whole:
            left, right = leaf.start * across, leaf.end * across - joint
            bottom, top = leaf.course * tall * up, (leaf.course + 1) * tall * up - joint
            far = math.hypot(max(left - px, 0.0, px - right), max(bottom - py, 0.0, py - top))
            if best is None or far < best[0] - 1e-9:
                best = (far, leaf)
        assert best is not None
        _set(cap, best[1], deepest, 0, False)
    if sizer is not None:
        for leaf in whole:
            middle_u = (leaf.start + leaf.end) * across / 2.0 - joint / 2.0
            middle_v = (2 * leaf.course + 1) * tall * up / 2.0 - joint / 2.0
            if sizer.inside(np.array(middle_u), np.array(middle_v)):
                _set(cap, leaf, deepest, 0, False)
    for level in range(deepest):
        for leaf in _bricks_at(depth, level, deepest):
            _long, tall = _course(level, deepest)
            if cap[leaf.course * tall, leaf.start : leaf.end].min() <= level:
                continue
            middle_u = (leaf.start + leaf.end) * across / 2.0 - joint / 2.0
            middle_v = (2 * leaf.course + 1) * tall * up / 2.0 - joint / 2.0
            if ask(middle_u, middle_v) > level:
                _set(depth, leaf, deepest, level + 1, False)
    _balance_bricks(depth, cap, deepest)
    return depth


def _balance_bricks(depth: np.ndarray, cap: np.ndarray, deepest: int) -> None:
    """:func:`_balance` for level bricks: no brick shares any length of side
    with one two or more sizes smaller.  The coarser is split while it may
    be; when none may, the finer is joined back into the brick it was cut
    from, which may never split past it again."""

    for _turn in range(100_000):
        pairs: list[tuple[int, int, int, int]] = []
        for horizontal in (True, False):
            first = depth[:, :-1] if horizontal else depth[:-1, :]
            second = depth[:, 1:] if horizontal else depth[1:, :]
            gaps = first.astype(np.int32) - second.astype(np.int32)
            ys, xs = np.nonzero(np.abs(gaps) >= 2)
            for y, x in zip(ys.tolist(), xs.tolist(), strict=True):
                other = (y, x + 1) if horizontal else (y + 1, x)
                if gaps[y, x] > 0:
                    pairs.append((*other, y, x))
                else:
                    pairs.append((y, x, *other))
        if not pairs:
            return
        splits: dict[tuple[int, int, int], BrickLeaf] = {}
        for cy, cx, _fy, _fx in pairs:
            coarse = int(depth[cy, cx])
            leaf = _brick_holding(depth, coarse, deepest, cy, cx)
            _long, tall = _course(coarse, deepest)
            area = cap[leaf.course * tall : (leaf.course + 1) * tall, leaf.start : leaf.end]
            if area.min() > coarse:
                splits[(coarse, leaf.course, leaf.start)] = leaf
        if splits:
            for leaf in splits.values():
                _set(depth, leaf, deepest, leaf.level + 1, False)
            continue
        joins: dict[tuple[int, int, int], BrickLeaf] = {}
        for _cy, _cx, fy, fx in pairs:
            parent = int(depth[fy, fx]) - 1
            leaf = _brick_holding(depth, parent, deepest, fy, fx)
            joins[(parent, leaf.course, leaf.start)] = leaf
        for leaf in joins.values():
            _set(depth, leaf, deepest, leaf.level, True)
            _set(cap, leaf, deepest, leaf.level, True)
    raise RuntimeError("The bricks in steps did not settle.")


def brick_leaves(depth: np.ndarray, deepest: int) -> list[BrickLeaf]:
    """Every brick of a wall in steps: each brick at its size that is split no further."""

    found = []
    for level in range(deepest + 1):
        _long, tall = _course(level, deepest)
        for leaf in _bricks_at(depth, level, deepest):
            if depth[leaf.course * tall, leaf.start] == level:
                found.append(leaf)
    return found


def _brick_names(job: rt.TileJob, depth: np.ndarray, deepest: int) -> dict[tuple, str]:
    """Every brick's name at every size, by (level, course, start): the wall of
    whole bricks names its own as it always has, and each smaller brick takes
    the name of the brick its left end was cut from, with -1 or -2 along the
    bottom course and -3, -4 or -5 along the top."""

    whole = _bricks_at(depth, 0, deepest)
    longest = max(sum(1 for leaf in whole if leaf.course == course) for course in range(job.rows))
    digits = max(2, len(str(max(job.rows, longest))))
    names: dict[tuple, str] = {}
    for course in range(job.rows):
        row = sorted((leaf for leaf in whole if leaf.course == course), key=lambda b: b.start)
        for column, leaf in enumerate(row):
            names[(0, course, leaf.start)] = f"r{course + 1:0{digits}d}c{column + 1:0{digits}d}"
    for level in range(1, deepest + 1):
        long, tall = _course(level, deepest)
        for leaf in _bricks_at(depth, level, deepest):
            parent = _brick_holding(depth, level - 1, deepest, leaf.course * tall, leaf.start)
            parent_long, _parent_tall = _course(level - 1, deepest)
            parent_left = parent.brick * parent_long - (parent.course % 2) * parent_long // 2
            left = leaf.brick * long - (leaf.course % 2) * long // 2
            step = (left - parent_left) * 2 // long
            # Bottom course: 0 and 2 half bricks along; top course: -1, 1, 3.
            suffix = {0: 1, 2: 2, -1: 3, 1: 4, 3: 5}[step]
            names[(level, leaf.course, leaf.start)] = (
                names[(level - 1, parent.course, parent.start)] + f"-{suffix}"
            )
    return names


def _brick_edge(
    job: rt.TileJob, leaf: BrickLeaf, tall: int, size: tuple[float, float], part: bool
) -> str:
    """The edge a brick in steps stands on: its place's on the finest grid of
    bricks (rt.place_edge, requested 2026-12-08), the course its bottom is in
    and the finest brick along that course its left end is in.  On a wall of
    one size that is its course and its brick along it, part bricks counted as
    the brick they were cut from.  A half brick that does not fit on its
    place's edge stands on the other edge of the pair if it fits there."""

    course = leaf.course * tall
    edge = rt.place_edge(job, course, (leaf.start + course % 2) // 2)
    if not part or not rt.alternates(job) or all(_floors(replace(job, stand_on=edge), *size)):
        return edge
    other = rt.TURNED_EDGE[edge]
    return other if all(_floors(replace(job, stand_on=other), *size)) else edge


def _plan_bricks(
    job: rt.TileJob,
    *,
    sizes: int,
    wall_w: float,
    wall_h: float,
    pitch_u: float,
    pitch_v: float,
    joint: float,
    grow: float,
    length: float,
    rise: float,
    whole: tuple[float, float],
) -> st.ShapedPlan:
    """The bricks of a level brick wall in steps, with what stops them."""

    problems: list[str] = []
    coil = job.coil_mm
    upright = job.stand_on in ("bottom", "top")
    deepest = sizes - 1
    depth = brick_depths(
        job,
        sizes=sizes,
        wall_w=wall_w,
        wall_h=wall_h,
        pitch_u=pitch_u,
        pitch_v=pitch_v,
        joint=joint,
    )
    found = brick_leaves(depth, deepest)
    across = pitch_u / 2 ** (deepest + 1)
    up = pitch_v / 2**deepest
    # Each brick's size on the wall, the shortest first: its length along its
    # course and its height.
    sized = []
    for leaf in found:
        _long, tall = _course(leaf.level, deepest)
        sized.append(((leaf.end - leaf.start) * across - joint, tall * up - joint, leaf))
    fewer = "tiles across" if upright else "rows"
    for width, height, leaf in sorted(sized, key=lambda item: (item[0], item[1])):
        along_ok, rise_ok = _floors(job, width, height)
        if along_ok and rise_ok:
            continue
        long, _tall = _course(leaf.level, deepest)
        half = leaf.end - leaf.start < long
        kind = "half bricks" if half else "smallest bricks"
        if not along_ok:
            side, words = (width, "long") if upright else (height, "tall")
            problems.append(
                f"The {kind} would be {rt._short(max(side, 0.0) / grow)} mm {words}, too small "
                f"to print with a {coil:g} mm coil. Use fewer sizes or fewer {fewer}."
            )
        else:
            side, words = (height, "tall") if upright else (width, "long")
            other = "rows" if upright else "tiles across"
            problems.append(
                f"The {kind} would be {rt._short(max(side, 0.0) / grow)} mm {words}, too small "
                f"to print. Use fewer sizes or fewer {other}."
            )
        break
    if len(found) > MOST_TILES:
        problems.append(
            f"This wall would have {len(found):,} tiles, at most {MOST_TILES:,}. "
            "Use fewer sizes, or fewer tiles across or up."
        )
    tiles: tuple[rt.Tile, ...] = ()
    if not problems:
        names = _brick_names(job, depth, deepest)
        rows: list[list[tuple[str, tuple, int, bool, str]]] = [[] for _ in range(job.rows)]
        for width, height, leaf in sized:
            long, tall = _course(leaf.level, deepest)
            left, bottom = leaf.start * across, leaf.course * tall * up
            outline = st._rectangle(left, bottom, left + width, bottom + height)
            row = leaf.course >> leaf.level
            name = names[(leaf.level, leaf.course, leaf.start)]
            part = leaf.end - leaf.start < long
            edge = _brick_edge(job, leaf, tall, (width, height), part)
            rows[row].append((name, outline, leaf.level, part, edge))
        listed = []
        for row, pieces in enumerate(rows):
            pieces.sort(key=lambda piece: piece[0])
            for column, (name, outline, level, part, edge) in enumerate(pieces):
                listed.append(rt.Tile(name, row, column, outline, edge, part, level))
        tiles = tuple(listed)
    return st.ShapedPlan(
        tiles=tiles,
        problems=tuple(problems),
        warnings=(),
        length=length,
        rise=rise,
        whole=whole,
        flat_only=False,
    )


__all__ = [
    "MOST_SIZES",
    "MOST_TILES",
    "BrickLeaf",
    "big_middles",
    "brick_depths",
    "brick_leaves",
    "leaves",
    "most_sizes",
    "plan_graded",
    "split_depths",
]
