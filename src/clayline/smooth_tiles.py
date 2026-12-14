"""Tiles that change size smoothly: biggest at a point on the wall, smaller
further out (requested 2026-12-07, docs/plan-shaped-tiles.md, section 9.3).

The wall starts as an even grid of the smallest tiles, one centred on the
point.  Every corner of that grid is pushed out from the point, by most near
it and by none past the field's reach, so the tiles near the point grow to
the biggest size and those further out stay the smallest.  The push is

- size toward the point ``sigma(r) = 1 + (M - 1) * h(r / F)``, with
  ``h(t) = 1 - 3t^2 + 2t^3`` inside the reach and 0 beyond: flat at the point,
  so the middle tiles stay square, and with no crease at the reach;
- reach ``rho(r) = r + (M - 1) * F * H(r / F)``, with ``H(t) = t - t^3 + t^4/2``
  inside the reach and 1/2 beyond, so ``rho`` is the sum of ``sigma``;
- a corner ``q`` moves to ``P + rho(r) / r * (q - P)``.

``M`` is the biggest tile's pitch over the smallest's.  Neither the size nor
the stretch is ever under 1, so no tile is smaller than the smallest in any
direction and the grid never folds.  The ring on the wall sits where the
field ends, at ``rho(F) = F * (M + 1) / 2``.

Edges run straight between the pushed corners, so neighbours share corners
and fit exactly; each tile is its cell cut to the wall, less half a gap along
every side it shares with another tile.  Off the point's own row and column no
tile has a level or upright edge: each stands to print on one of its straight
edges at its own angle, the potter's side first, then the opposite one, then
the other two.  The edge chosen is the first on which the tile passes every
rule: four coils on the bed, the side rule, the layers at the top (those
shorter than four coils are left out, and what is left out must be no taller
than half a gap or a quarter of a coil), staying balanced, and four layers up.

A part tile at the wall's edge that fails joins the neighbour it shares its
longest side with, and is checked again.  Names are the grid's row and column,
counted so the lowest row and the leftmost column on the wall are 1: rows bend
around the big tiles, and a name pushed off the wall is missing.

Every length here is printed, in wall millimetres from the wall's bottom left.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
import shapely

from clayline import relief_tiles as rt
from clayline import shaped_tiles as st
from clayline import size_fields
from clayline.graded_tiles import MOST_TILES
from clayline.wall_pattern import _turn

# What a layer needs along it and how tall a piece must stand: four coils
# along, and four layers up (plan, section 1).
_LEAST_ALONG_COILS = 4.0
_LEAST_RISE_LAYERS = 4.0
# An edge this close to level or upright, in degrees, stands as that quarter
# turn exactly.
_SQUARE_DEG = 1e-7
# An edge whose outward side faces up within this of straight up is a top
# edge: its layers shorten toward one corner, and the top rule judges it.
_TOP_COS = math.cos(math.radians(45.0))
# Corners closer than this, in millimetres, are one corner.
_HAIR = 0.05
# A joined tile's side that bends by less than this share of a layer where
# the grid's line kinks is made straight, so the tile stands on it: the gap
# there moves by no more than that.
_BEND_LAYERS = 0.1
# A piece of a cell this small on the wall, in square millimetres, is none.
_NO_AREA = 1e-6
# A wall gone back to move its slivers (:func:`rewind`) grows pieces again
# only for this many tiles still failing at most: a few part tiles left by
# the wall's edge.  Measured 2026-12-10 on about 500 walls of bricks,
# leaning bricks and hexagons: growing never brought back a wall with more
# left failing, and it was most of the time those walls took.
_FEW_LEFT = 4
# Inside an outline (requested 2026-12-08), a cell the outline cuts in two or
# more keeps its own key for its first piece; each other piece's key is that
# far along the cell's row, a multiple of four, so a cell's other piece is
# told apart from every cell and is still odd or even with it.
_SPLIT = 1 << 20
# The most part tiles joined on one wall before giving up.
_MOST_JOINS = 10_000
# How many times a grid pushed by places is laid wider to reach the wall's edges.
_MOST_WIDENINGS = 40
# The edges a tile can stand on, each with the one opposite it.
_OPPOSITE = {"left": "right", "right": "left", "bottom": "top", "top": "bottom"}


@dataclass(frozen=True, eq=False)
class Push:
    """One place's push on a wall of places (requested 2026-12-08; docs/plan-
    size-fields-and-outline-shapes.md, section 4), on the grid of the smallest
    tiles: the place's corners made round-out, shrunk by M about its middle
    and given about that middle, counter-clockwise (one corner for a dot);
    where its middle is on the grid; and its reach F there."""

    corners: tuple[tuple[float, float], ...]
    cx: float
    cy: float
    reach: float


@dataclass(frozen=True)
class Field:
    """The push: the point, how much bigger the biggest tile is, and how far it reaches.

    On a wall of places (requested 2026-12-08) ``places`` holds each place's
    push, and the point is where the grid of the smallest tiles is centred:
    the middle of the first place on that grid.  :func:`warp` adds their
    pushes, each growing the tiles on its place ``grows`` times the smallest.
    ``reach`` is then the longest of theirs."""

    px: float
    py: float
    big: float  # M: the biggest pitch over the smallest
    reach: float  # F, measured on the grid of the smallest tiles
    pitch_u: float  # the smallest tile and its gap, across and up
    pitch_v: float
    places: tuple[Push, ...] = ()
    # Whether every place's middle lands on its spot (always, for one dot).
    landed: bool = True
    # How many times the smallest each place grows the tiles on it: ``big``,
    # or less where places push the same tiles, so that no tile is bigger
    # than the tile asked (ruled 2026-12-09).
    grows: float | None = None

    @property
    def ring(self) -> float:
        """Where the ring sits on the wall: where the field ends, pushed."""

        return self.reach * (self.big + 1.0) / 2.0


def smallest_share(job: rt.TileJob) -> float:
    """Fixed proportions used in saved walls before adaptive sizing."""

    return 0.8 if job.shape in LATTICE_SHAPES else 0.5


def fit_smallest(relief: rt.Relief, job: rt.TileJob) -> rt.WallPlan:
    """Fit a visible change in size while keeping the pieces at the edge.

    The grid changes discretely as its pitch changes. A narrower cell can
    put a cut in a better place, so a binary search would miss valid fits.
    Try a small set of pitches, using the same checks as a manual width.
    The width belongs to the plan. Leaving Auto on in the job lets the fit
    follow the next edit, and keeps the printed files and preview in sync.
    """
    if job.columns < 1:
        return rt._plan_wall(relief, job)
    width = (job.wall_width_mm + job.joint_mm) / job.columns - job.joint_mm
    least = _LEAST_ALONG_COILS * job.coil_mm * (1 - job.shrinkage_percent / 100)
    # A pointed tile's two flats need room for a full coil turn. Start
    # diamonds closer to their full width than the other shapes. On a
    # hexagonal grid, just over half pitch avoids the repeated slivers
    # that form where every second small cell meets the edge.
    if job.shape == "diamond":
        shares = (0.7, 0.74, 0.78, 0.8, 0.86, 0.9)
    elif job.shape == "hexagon":
        shares = (0.5, 0.52, 0.56, 0.62, 0.64, 0.66, 0.7, 0.75, 0.8, 0.9)
    elif job.shape == "triangle":
        shares = (0.5, 0.56, 0.6, 0.68, 0.7, 0.75, 0.8, 0.9)
    else:
        shares = (0.4, 0.48, 0.5, 0.6, 0.66, 0.7, 0.8, 0.9)
    best = None
    previous = None
    for share in shares:
        trial = max(least, share * width)
        if trial == previous or trial >= width:
            continue
        previous = trial
        plan = rt._plan_wall(relief, replace(job, smallest_mm=trial))
        if not plan.ok or (best and len(plan.left_out) >= len(best.left_out)):
            continue
        best = replace(plan, job=replace(plan.job, smallest_mm=None), smooth_smallest_mm=trial)
        if not best.left_out:
            return best
    # When no width works, use the original plan's actionable refusal.
    return best or rt._plan_wall(relief, job)


def smallest_printed(job: rt.TileJob, tile_w: float, grow: float) -> float:
    """The smallest tile's width on the wall, printed: as typed, or the share
    of the biggest a wall of its shape starts with."""

    if job.smallest_mm is None:
        return tile_w * smallest_share(job)
    return float(job.smallest_mm) * grow


def field(
    job: rt.TileJob,
    *,
    wall_w: float,
    wall_h: float,
    pitch_u: float,
    pitch_v: float,
    joint: float,
    grow: float,
) -> Field:
    """The push a job asks for.  Across and Up set the biggest tile, as for tiles
    in steps; the ring's reach is a share of the wall's width and sits where the
    pointer let it go, so the field's own reach is ``2 * ring / (M + 1)``."""

    if size_fields.many(job):
        return _places_field(
            job,
            wall_w=wall_w,
            wall_h=wall_h,
            pitch_u=pitch_u,
            pitch_v=pitch_v,
            joint=joint,
            grow=grow,
        )
    assert job.grow_point is not None
    x_share, y_share, ring_share = (float(value) for value in job.grow_point)
    smallest = smallest_printed(job, pitch_u - joint, grow)
    big = pitch_u / (smallest + joint)
    ring = ring_share * wall_w
    return Field(
        px=x_share * wall_w,
        py=y_share * wall_h,
        big=big,
        reach=2.0 * ring / (big + 1.0),
        pitch_u=pitch_u / big,
        pitch_v=pitch_v / big,
    )


def _shove(place: Push, big: float, qx: np.ndarray, qy: np.ndarray):
    """One place's push at spots ``(qx, qy)`` given from its middle on the grid:
    ``(M - 1) * (pi - c) + (M - 1) * F * H(d / F) * n``, with ``pi`` the
    nearest spot of the place, ``d`` the distance to it and ``n`` the way out
    from it (section 4).  Inside the place it is ``(M - 1) * (q - c)``, so the
    place grows M times about its middle; outside, sizes fall off as round a
    dot; for a dot, ``pi`` is its middle and this is the dot's push."""

    corners = np.asarray(place.corners, dtype=np.float64)
    near_x = np.full_like(qx, corners[0, 0])
    near_y = np.full_like(qy, corners[0, 1])
    if len(corners) >= 2:
        best = np.full_like(qx, np.inf)
        sides = len(corners) if len(corners) >= 3 else 1
        inside = np.ones(qx.shape, dtype=bool)
        for k in range(sides):
            ax, ay = corners[k]
            bx, by = corners[(k + 1) % len(corners)]
            ex, ey = bx - ax, by - ay
            along = np.clip(((qx - ax) * ex + (qy - ay) * ey) / (ex * ex + ey * ey), 0.0, 1.0)
            sx, sy = ax + along * ex, ay + along * ey
            far = (qx - sx) ** 2 + (qy - sy) ** 2
            nearer = far < best
            best = np.where(nearer, far, best)
            near_x = np.where(nearer, sx, near_x)
            near_y = np.where(nearer, sy, near_y)
            inside &= ex * (qy - ay) - ey * (qx - ax) >= 0.0
        if len(corners) >= 3:
            near_x = np.where(inside, qx, near_x)
            near_y = np.where(inside, qy, near_y)
    out_x, out_y = qx - near_x, qy - near_y
    d = np.hypot(out_x, out_y)
    t = np.minimum(d / place.reach, 1.0)
    falling = (big - 1.0) * place.reach * (t - t**3 + t**4 / 2.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        way_x = np.where(d > 0.0, out_x / d, 0.0)
        way_y = np.where(d > 0.0, out_y / d, 0.0)
    return (big - 1.0) * near_x + falling * way_x, (big - 1.0) * near_y + falling * way_y


def _pushed(places: Sequence[Push], big: float, u: np.ndarray, v: np.ndarray):
    """Every place's push at spots of the grid of the smallest tiles, added."""

    x, y = np.zeros_like(u), np.zeros_like(v)
    for place in places:
        px, py = _shove(place, big, u - place.cx, v - place.cy)
        x += px
        y += py
    return x, y


def warp(f: Field, u: np.ndarray, v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Where points of the grid of the smallest tiles land on the wall."""

    if f.places:
        # A wall of places (requested 2026-12-08): their pushes add.  Each is
        # the slope of a bowl, so their sum is, and the grid never folds.
        u = np.asarray(u, dtype=np.float64)
        v = np.asarray(v, dtype=np.float64)
        x, y = _pushed(f.places, f.big if f.grows is None else f.grows, u, v)
        return u + x, v + y
    du = np.asarray(u, dtype=np.float64) - f.px
    dv = np.asarray(v, dtype=np.float64) - f.py
    r = np.hypot(du, dv)
    t = np.minimum(r / f.reach, 1.0)
    pushed = t - t**3 + t**4 / 2.0
    with np.errstate(divide="ignore", invalid="ignore"):
        # At the point itself the size is the biggest: rho / r tends to M.
        scale = np.where(r > 0.0, 1.0 + (f.big - 1.0) * f.reach * pushed / r, f.big)
    return f.px + scale * du, f.py + scale * dv


# How near, in millimetres, each place's middle must land on its spot.
_LANDED = 1e-7
_MOST_ROUNDS = 60
# How many times a round's step is halved, at most, to make the miss shrink.
_MOST_HALVINGS = 30
# Nearer than this, in millimetres, a place's middle is on its spot; further,
# the places can't keep their spots and the wall is refused.
_CLOSE_ENOUGH = 0.01


def _places_field(
    job: rt.TileJob,
    *,
    wall_w: float,
    wall_h: float,
    pitch_u: float,
    pitch_v: float,
    joint: float,
    grow: float,
) -> Field:
    """The push of a wall of places (requested 2026-12-08; docs/plan-size-
    fields-and-outline-shapes.md, section 4).

    Places that touch or overlap are one (:func:`clayline.size_fields.places`),
    pushed as their part on the wall made round-out, with the longest Reach of
    theirs.  Each is shrunk by M about its middle onto the grid of the
    smallest tiles; its middle there is found so that, once every other
    place's push is added, it lands on its middle on the wall (Newton's way,
    a few rounds).  The grid is centred on the first place's middle.  Where
    several push the same tiles past the tile asked, each grows less than M,
    by the same share (:func:`_eased`, ruled 2026-12-09)."""

    smallest = smallest_printed(job, pitch_u - joint, grow)
    big = pitch_u / (smallest + joint)
    found, _off = size_fields.places(size_fields.fields_of(job), wall_w, wall_h, grow)
    targets = np.array([place.middle for place in found], dtype=np.float64).reshape(-1, 2)

    def pushes(grows: float) -> tuple[tuple[Push, ...], bool]:
        # Each place shrunk onto the grid about its middle by how much it
        # grows, and its reach there, as one place alone is by M.
        shapes = []
        for place in found:
            corners = (np.asarray(place.hull, dtype=np.float64) - np.array(place.middle)) / grows
            shapes.append((tuple(map(tuple, corners.tolist())), 2.0 * place.reach / (grows + 1.0)))
        centres, landed = _land(shapes, grows, targets)
        return tuple(
            Push(corners, float(c[0]), float(c[1]), reach)
            for (corners, reach), c in zip(shapes, centres, strict=True)
        ), landed

    places, landed = pushes(big)
    grows = big
    if len(places) >= 2 and landed:
        tiles = _tiles_of(
            job,
            big,
            wall_w=wall_w,
            wall_h=wall_h,
            pitch_u=pitch_u,
            pitch_v=pitch_v,
            joint=joint,
            grow=grow,
        )
        grows, places, landed = _eased(big, places, pushes, targets, wall_w, wall_h, tiles)
    return Field(
        px=float(places[0].cx),
        py=float(places[0].cy),
        big=big,
        reach=max(place.reach for place in places),
        pitch_u=pitch_u / big,
        pitch_v=pitch_v / big,
        places=places,
        landed=landed,
        grows=grows,
    )


def _land(shapes: list, big: float, targets: np.ndarray) -> tuple[np.ndarray, bool]:
    """Each place's middle on the grid of the smallest tiles, so that it lands
    on its middle on the wall once every other place's push is added; and
    whether they all land.

    Newton's way with a numeric slope, each round's step halved until the
    miss shrinks: with many places each sits in the others' pushes, and a
    whole step can throw them further off (found in the review, 2026-12-08:
    sixteen dots on a 1219 x 610 wall ended a metre from their spots, and the
    wall was planned as if they were on them)."""

    count = len(shapes)
    centres = targets.copy()
    if count == 1:
        return centres, True

    def missed_all(ats: np.ndarray) -> np.ndarray:
        # Every place's push at every other place's middle, a place at a time,
        # for many sets of middles at once (``ats``: sets by places by 2).
        out = ats - targets
        for j, (corners, reach) in enumerate(shapes):
            place = Push(corners, 0.0, 0.0, reach)
            qx = ats[:, :, 0] - ats[:, j, 0][:, None]
            qy = ats[:, :, 1] - ats[:, j, 1][:, None]
            x, y = _shove(place, big, qx.ravel(), qy.ravel())
            x, y = x.reshape(qx.shape), y.reshape(qy.shape)
            x[:, j] = 0.0
            y[:, j] = 0.0
            out[:, :, 0] += x
            out[:, :, 1] += y
        return out

    def missed(at: np.ndarray) -> np.ndarray:
        return missed_all(at[None])[0]

    def size(gap: np.ndarray) -> float:
        return float(np.sqrt(np.sum(gap * gap)))

    scale = max(1.0, float(np.abs(targets).max()))
    step = 1e-6 * scale
    gap = missed(centres)
    for _round in range(_MOST_ROUNDS):
        if np.abs(gap).max() < _LANDED:
            break
        flat = centres.ravel()
        # Each middle moved a step each way, all at once.
        moved = np.repeat(flat[None], flat.size, axis=0)
        moved[np.arange(flat.size), np.arange(flat.size)] += step
        missed_moved = missed_all(moved.reshape(flat.size, count, 2)) - gap
        slope = (missed_moved.reshape(flat.size, -1) / step).T
        try:
            change = np.linalg.solve(slope, gap.ravel())
        except np.linalg.LinAlgError:
            change = gap.ravel()
        before = size(gap)
        share = 1.0
        for _half in range(_MOST_HALVINGS):
            trial = (flat - share * change).reshape(-1, 2)
            trial_gap = missed(trial)
            if size(trial_gap) < before:
                break
            share /= 2.0
        centres, gap = trial, trial_gap
    return centres, bool(np.abs(gap).max() <= _CLOSE_ENOUGH)


# How many of the most stretched tiles found on the coarse grid are looked at
# closer, and how many times the look is halved.
_LOOKED_CLOSER = 8
_CLOSER = 12
# How many times the grid of spots is laid wider, at most, to take in every
# spot that lands on the wall.
_MOST_SPREADS = 8
# How near, as a share of what the places push, the eased push comes to the
# tile asked; and the most rounds it takes to get there.
_EASED_TO = 1e-6
_MOST_EASINGS = 60


def _tiles_of(
    job: rt.TileJob,
    big: float,
    *,
    wall_w: float,
    wall_h: float,
    pitch_u: float,
    pitch_v: float,
    joint: float,
    grow: float,
) -> tuple[tuple[np.ndarray, np.ndarray], ...]:
    """The smallest tiles of a job's shape on the grid, with their gaps,
    each kind's corners about one of them, and the corners of the smallest
    whole tile it is measured against: pushed, no line between two of a
    tile's corners may be longer than the same line of that whole tile ``M``
    times.  A rectangle; a brick, and a half brick against a whole one,
    leaning by their lean; or the cells of a hexagon, triangle or diamond
    wall (:func:`lattice`)."""

    across, up = pitch_u / big, pitch_v / big
    if job.shape in LATTICE_SHAPES:
        found = lattice(
            job,
            Field(px=0.0, py=0.0, big=big, reach=1.0, pitch_u=across, pitch_v=up),
            wall_w=wall_w,
            wall_h=wall_h,
            pitch_v=pitch_v,
            joint=joint,
            grow=grow,
        )
        if not isinstance(found, str):
            cells = [np.asarray(corners, dtype=np.float64) for corners in found.corners]
            return tuple((cell, cell) for cell in cells)
    lean = 0.0
    if job.shape == "brick" and job.brick_kind == "leaning":
        lean = math.tan(math.radians(st.lean_of(job)))

    def tile(wide: float) -> np.ndarray:
        return np.array(((0.0, 0.0), (wide, 0.0), (wide + up * lean, up), (up * lean, up)))

    whole = tile(across)
    if job.shape != "brick":
        return ((whole, whole),)
    # Bricks end their courses, and are built, as half bricks too: no bigger
    # than a whole brick, each line against the same line of a whole one.
    return ((whole, whole), (tile(across / 2.0), whole))


def _most_stretch(
    places: tuple[Push, ...],
    grows: float,
    targets: np.ndarray,
    wall_w: float,
    wall_h: float,
    tiles: tuple[tuple[np.ndarray, np.ndarray], ...],
) -> float:
    """The most the places' pushes, added, stretch a tile of the smallest
    size (each kind in ``tiles``) anywhere on the wall: the longest line
    between two of its corners once pushed, over the same line of the whole
    tile it is measured against on the grid.  That is what one place alone
    holds to ``M``.  Looked for with the tile on a grid of spots half its
    size apart, then closer round the most stretched.

    A tile, not a spot: a place drawn with many short sides (an oval) leaves
    narrow bands where the grid is stretched more, which no tile is as
    narrow as.  The grid of spots starts as the wall laid with the first
    place's middle on its spot, as the tiles' grid starts, and is laid wider
    while tiles at its edge may be on the wall: what lands on the wall is all
    of a piece, so once none at the edge does, the grid holds it all."""

    lines = []
    for kind, (_corners, whole) in enumerate(tiles):
        for j in range(len(whole)):
            for k in range(j + 1, len(whole)):
                length = math.hypot(whole[k][0] - whole[j][0], whole[k][1] - whole[j][1])
                lines.append((kind, j, k, length))
    every = np.concatenate([corners for corners, _whole in tiles])
    across = float(every[:, 0].max() - every[:, 0].min())
    up = float(every[:, 1].max() - every[:, 1].min())

    def stretched(qx: np.ndarray, qy: np.ndarray) -> np.ndarray:
        # The most stretched line of each kind of tile laid at each spot, if
        # it may be on the wall; every corner pushed at once.
        u = np.concatenate([qx + a for a, _b in every])
        v = np.concatenate([qy + b for _a, b in every])
        x, y = _pushed(places, grows, u, v)
        x, y = (u + x).reshape(len(every), -1), (v + y).reshape(len(every), -1)
        greatest = np.full(qx.shape, -np.inf)
        first = 0
        for kind, (corners, _whole) in enumerate(tiles):
            # Any of it may be on the wall: a tile pushed past the wall's
            # size can have every corner off it.
            xs, ys = x[first : first + len(corners)], y[first : first + len(corners)]
            on = (xs.min(axis=0) <= wall_w) & (xs.max(axis=0) >= 0.0)
            on &= (ys.min(axis=0) <= wall_h) & (ys.max(axis=0) >= 0.0)
            most = np.zeros(qx.shape)
            for line_kind, j, k, length in lines:
                if line_kind == kind:
                    chord = np.hypot(x[first + k] - x[first + j], y[first + k] - y[first + j])
                    most = np.maximum(most, chord / length)
            greatest = np.maximum(greatest, np.where(on, most, -np.inf))
            first += len(corners)
        return greatest

    step_u, step_v = across / 2.0, up / 2.0
    left = places[0].cx - float(targets[0, 0]) - across
    right = places[0].cx + (wall_w - float(targets[0, 0]))
    low = places[0].cy - float(targets[0, 1]) - up
    high = places[0].cy + (wall_h - float(targets[0, 1]))
    for _spread in range(_MOST_SPREADS):
        count_u = math.ceil((right - left) / step_u) + 1
        count_v = math.ceil((high - low) / step_v) + 1
        qx, qy = np.meshgrid(left + np.arange(count_u) * step_u, low + np.arange(count_v) * step_v)
        values = stretched(qx.ravel(), qy.ravel()).reshape(qx.shape)
        edge = np.concatenate((values[0], values[-1], values[:, 0], values[:, -1]))
        if not np.isfinite(edge).any():
            break
        wider_u = (right - left) / 4.0
        wider_v = (high - low) / 4.0
        left, right, low, high = left - wider_u, right + wider_u, low - wider_v, high + wider_v
    qx, qy = qx.ravel(), qy.ravel()
    values = values.ravel()
    order = np.argsort(-values, kind="stable")[:_LOOKED_CLOSER]
    order = order[np.isfinite(values[order])]
    if not len(order):
        return 1.0
    # Every one looked at closer at once: the nine spots round each, a step
    # halved each time, moving to the most stretched.
    x, y, value = qx[order], qy[order], values[order]
    nine_u = np.array((-1.0, 0.0, 1.0, -1.0, 0.0, 1.0, -1.0, 0.0, 1.0))
    nine_v = np.array((-1.0, -1.0, -1.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0))
    size_u, size_v = step_u, step_v
    for _closer in range(_CLOSER):
        size_u, size_v = size_u / 2.0, size_v / 2.0
        near_x = (x[:, None] + nine_u * size_u).ravel()
        near_y = (y[:, None] + nine_v * size_v).ravel()
        near = stretched(near_x, near_y).reshape(len(x), 9)
        j = np.argmax(near, axis=1)
        best = near[np.arange(len(x)), j]
        moved = best > value
        x = np.where(moved, x + nine_u[j] * size_u, x)
        y = np.where(moved, y + nine_v[j] * size_v, y)
        value = np.where(moved, best, value)
    return float(value.max())


def _eased(big: float, places, pushes, targets, wall_w, wall_h, tiles):
    """How much each of several places grows the tiles on it, so that no tile
    on the wall is bigger than the tile asked (ruled 2026-12-09: their
    pushes add, and with places a Reach or two apart every tile on the wall
    was bigger than the biggest asked; docs/plan-size-fields-and-outline-
    shapes.md, section 4).

    One place alone never stretches the grid more than ``M`` times, so it
    grows the tiles on it ``M`` times.  Several places add, and where they
    stretch the same tiles more, every place is eased by the same share:
    each grows the tiles on it ``g`` times the smallest, the most ``g`` for
    which no tile on the wall is stretched more than ``M`` times
    (:func:`_most_stretch`).  Each is laid on the grid as one place alone
    is, shrunk by what it grows, and every middle still lands on its spot.  Found by false position
    (Illinois) between no push at all, which stretches nothing, and the full
    one; the ``g`` kept is always one that holds.  Returns ``g``, the places
    and whether they landed."""

    def over(grows: float, found) -> float:
        most = _most_stretch(found, grows, targets, wall_w, wall_h, tiles)
        return most - big

    high, high_over = big, over(big, places)
    if high_over <= 0.0:
        return big, places, True
    low, low_over, low_places, low_landed = 1.0, 1.0 - big, None, True
    side = 0
    for _round in range(_MOST_EASINGS):
        if high - low <= _EASED_TO * (big - 1.0):
            break
        grows = high - high_over * (high - low) / (high_over - low_over)
        if not low < grows < high:
            grows = (low + high) / 2.0
        found, landed = pushes(grows)
        now = over(grows, found) if landed else math.inf
        if now <= 0.0:
            low, low_over, low_places, low_landed = grows, now, found, landed
            if side == -1:
                high_over /= 2.0
            side = -1
        else:
            high, high_over = grows, max(now, 0.0)
            if side == 1:
                low_over /= 2.0
            side = 1
    if low_places is None:
        low_places, low_landed = pushes(low)
    return low, low_places, low_landed


def size_at(f: Field, r: np.ndarray) -> np.ndarray:
    """``sigma``: how many times the smallest a tile is, ``r`` from the point on the grid."""

    t = np.minimum(np.asarray(r, dtype=np.float64) / f.reach, 1.0)
    return 1.0 + (f.big - 1.0) * (1.0 - 3.0 * t**2 + 2.0 * t**3)


# ------------------------------------------------------------ standing a tile


@dataclass(frozen=True)
class Standing:
    """How a tile stands to print: the turn from the print to the wall, in
    degrees, the quarter turn nearest it, its length along its layers and how
    tall it prints once the short layers at its top are left out."""

    angle: float
    edge: str
    length: float
    rise: float
    # The most a side steps along a layer from the one below, printed.
    step: float
    # How tall the layers left out at its top are, printed: 0 when none is.
    lost: float = 0.0


# Why a tile could not stand on any of its edges, worst first.
_WHY = ("pieces", "flat", "low", "split", "top", "side", "tip")


def turn_angle(normal: tuple[float, float]) -> float:
    """The turn of a tile standing on an edge whose outward side faces ``normal``
    on the wall: the direction its layers run, counter-clockwise from the
    wall's right, so the left edge is 90, the bottom 180, the right 270 and the
    top 0.  Within ``_SQUARE_DEG`` of a quarter turn it is that quarter turn."""

    angle = math.degrees(math.atan2(-normal[0], normal[1])) % 360.0
    quarter = round(angle / 90.0)
    if abs(angle - 90.0 * quarter) < _SQUARE_DEG:
        angle = float((90 * quarter) % 360)
    return angle


def edge_name(angle: float) -> str:
    """The quarter turn nearest a turn, by the edge it stands on."""

    return ("top", "left", "bottom", "right")[round(angle / 90.0) % 4]


def in_print(points: np.ndarray, angle: float) -> tuple[np.ndarray, float, float]:
    """Wall points as a tile at ``angle`` prints them, along then up, from its
    nearest end and the bed; and that corner's along and up before moving.

    The turn ``(cos, sin; sin, -cos)`` is its own inverse and never a mirror
    image of the tile (docs/plan-shaped-tiles.md, section 5)."""

    c, s = _turn(angle)
    along = points[:, 0] * c + points[:, 1] * s
    rise = points[:, 0] * s - points[:, 1] * c
    start, bed = float(along.min()), float(rise.min())
    return np.column_stack((along - start, rise - bed)), start, bed


def _side_kind(normal: np.ndarray) -> str:
    """The quarter-turn side an outward-facing edge is nearest."""

    nx, ny = float(normal[0]), float(normal[1])
    if abs(nx) >= abs(ny):
        return "right" if nx > 0.0 else "left"
    return "top" if ny > 0.0 else "bottom"


def top_cut(outline: np.ndarray, least: float) -> float:
    """How tall a tile prints once the layers at its top shorter than ``least``
    are left out: its own height when none is; 0 when its first layer is.

    Between two corners' heights each end of a layer runs straight, so its
    length does; at a corner's height it may jump, where a level edge of the
    outline ends, so each stretch is read just inside its two ends."""

    rise = float(outline[:, 1].max())
    heights = np.unique(np.concatenate((outline[:, 1], [0.0, rise])))
    low, high = st.chords(outline, heights)
    at = high - low
    if at[0] < least - 1e-9:
        return 0.0
    if at[-1] >= least - 1e-9:
        return rise
    for k in range(len(heights) - 2, -1, -1):
        bottom, top = float(heights[k]), float(heights[k + 1])
        inset = 1e-6 * (top - bottom)
        low, high = st.chords(outline, np.array((bottom + inset, top - inset)))
        above_bottom, below_top = (high - low).tolist()
        if above_bottom >= least - 1e-9:
            # Read on to the stretch's ends from just inside them.
            per = (below_top - above_bottom) / (top - bottom - 2.0 * inset)
            start = above_bottom - per * inset
            if per >= 0.0:
                return top
            return min(top, bottom + (least - start) / per)
        if at[k] >= least - 1e-9:
            # A level edge long enough: its layer is the last kept.
            return bottom
    return 0.0


def _sense(outline: np.ndarray) -> float:
    """1 for an outline that runs counter-clockwise, -1 for one that runs the other way."""

    area = float(np.sum(outline[:, 0] * np.roll(outline[:, 1], -1)))
    area -= float(np.sum(np.roll(outline[:, 0], -1) * outline[:, 1]))
    return 1.0 if area > 0.0 else -1.0


def level_top(outline: np.ndarray, least: float) -> float:
    """How tall a tile prints with its top level (requested 2026-12-08, docs/plan-
    size-fields-and-outline-shapes.md, section 5): every layer an edge facing
    up cuts is left out, so the top is level at that edge's lower end and no
    layer ends over the hollow of the one below; and the layers shorter than
    ``least`` are left out, as :func:`top_cut` says.  ``outline`` is the tile
    as it prints.

    An edge faces up when it is nearer level than upright, as the side rule
    reads it: a side steeper than that steps along each layer within the reach
    a layer has, so each layer's end lies on the one below."""

    kept = top_cut(outline, least)
    sense = _sense(outline)
    following = np.roll(outline, -1, axis=0)
    for a, b in zip(outline, following, strict=True):
        dx, dz = float(b[0] - a[0]), float(b[1] - a[1])
        span = math.hypot(dx, dz)
        if span < 1e-9 or max(a[1], b[1]) < 1e-6:
            continue
        if sense * -dx / span >= _TOP_COS:
            kept = min(kept, float(min(a[1], b[1])))
    return kept


def _steps(outline: np.ndarray, kept: float) -> bool:
    """Whether the part of an outline above ``kept`` steps: a side rises from
    one edge facing up to another, between the tile's two ends, so the top
    is not one slope (requested 2026-12-08).  ``outline`` is as it prints."""

    sense = _sense(outline)
    following = np.roll(outline, -1, axis=0)
    tops, sides = [], []
    for a, b in zip(outline, following, strict=True):
        dx, dz = float(b[0] - a[0]), float(b[1] - a[1])
        span = math.hypot(dx, dz)
        if span < _HAIR or max(a[1], b[1]) < 1e-6:
            continue
        (tops if sense * -dx / span >= _TOP_COS else sides).append((a, b))
    if not tops:
        return False
    first = min(min(a[0], b[0]) for a, b in tops)
    last = max(max(a[0], b[0]) for a, b in tops)
    return any(
        min(a[1], b[1]) >= kept - 1e-6
        and abs(float(b[1] - a[1])) > 1e-6
        and min(a[0], b[0]) > first + _HAIR
        and max(a[0], b[0]) < last - _HAIR
        for a, b in sides
    )


def _one_chord(outline: np.ndarray) -> bool:
    """Whether every level cuts a piece that may bend a little once: going round
    it, its outline climbs on one side and comes down on the other, and never
    dips between.  A dip thinner than a layer counts, since each corner of the
    outline gets a level of its own when the tile is built."""

    rises = np.diff(np.append(outline[:, 1], outline[0, 1]))
    ways = np.sign(rises[np.abs(rises) > 1e-6])
    if len(ways) < 2:
        return False
    return int(np.count_nonzero(ways != np.roll(ways, 1))) <= 2


def stand(
    outline: np.ndarray,
    job: rt.TileJob,
    joint: float,
    *,
    bent: bool = False,
    loose: bool = False,
    first: str | None = None,
    held: float | None = None,
) -> Standing | str:
    """The edge a tile stands on to print, the potter's side first, then the
    opposite one, then the other two, each side's longest edge first; or why
    it can stand on none of them.  ``outline`` is the tile on the wall,
    counter-clockwise; ``bent`` says it may not be quite convex, so each layer
    is checked to cut it once.

    ``loose`` is for a part tile whose shape the wall's straight edge sets:
    its top may slope further than the top rule allows, its layers left out
    however tall they are, and of the edges it can stand on, the one leaving
    out least is taken.  ``first`` is the side tried first in place of the
    potter's, for a shape whose tiles each stand on a side of their own (a
    triangle on its long side).  ``held``, for a part tile an outline cuts,
    is how far a layer's end may step in from the end of the layer below,
    printed, before its turn hangs over that layer's hollow: an edge it would
    step in further on is not stood on (requested 2026-12-08)."""

    coil, layer = job.coil_mm, job.layer_mm
    least = _LEAST_ALONG_COILS * coil
    reach = st.lean_reach(job)
    # What may be left out at the top: within the gap's own half, or a
    # quarter of a coil where there is little or no gap (plan, section 9.3).
    room = max(joint / 2.0, coil / 4.0)
    ends = np.roll(outline, -1, axis=0)
    runs = ends - outline
    lengths = np.hypot(runs[:, 0], runs[:, 1])
    side = first or job.stand_on
    order = [side, _OPPOSITE[side]] + [
        edge for edge in rt.EDGES if edge not in (side, _OPPOSITE[side])
    ]
    candidates = []
    for k in range(len(outline)):
        if lengths[k] < 1e-9:
            continue
        normal = np.array((runs[k, 1], -runs[k, 0])) / lengths[k]
        candidates.append((order.index(_side_kind(normal)), -lengths[k], k, normal))
    candidates.sort(key=lambda item: (item[0], item[1], item[2]))
    worst = None
    best: Standing | None = None
    for _rank, _length, k, normal in candidates:
        why = None
        if lengths[k] < least - 1e-9:
            why = "flat"
        angle = turn_angle((float(normal[0]), float(normal[1])))
        if why is None:
            printed, _start, _bed = in_print(outline, angle)
            # The edge stood on is the bed.
            on_bed = printed[[k, (k + 1) % len(printed)], 1]
            if not np.all(on_bed < 1e-6):
                why = "split"
        if why is None and bent and not _one_chord(printed):
            why = "split"
        if why is None:
            rise = float(printed[:, 1].max())
            # The top is level: every layer a sloping top cuts is left out
            # (requested 2026-12-08).  How far the top may slope is still the
            # top rule's: what the layers shorter than four coils would leave
            # out, within half a gap; so a top within it, straight across the
            # tile, leaves out at most the tile's length times that over four
            # coils.  More than that is a step in the top with clay beside it,
            # which leaving out would cut away: the tile can't stand this way.
            kept = level_top(printed, least)
            sloped = float(printed[:, 0].max()) * room / least
            if kept < _LEAST_RISE_LAYERS * layer - 1e-9:
                why = "low" if kept > 0.0 else "flat"
            elif not loose and (
                rise - top_cut(printed, least) > room + 1e-9 or rise - kept > sloped + 1e-9
            ):
                why = "top"
            elif loose and (rise - top_cut(printed, least) > least + 1e-9 or _steps(printed, kept)):
                # A part tile the wall's straight edge cuts may slope as far as
                # a top can, nearer level than upright, so what its short
                # layers leave out is at most four coils tall; but a piece
                # that narrows under four coils further below its top, or
                # whose top steps, is not cut by the wall's edge alone, and
                # leaving its layers out would leave a hole (requested
                # 2026-12-08).
                why = "top"
        step = 0.0
        if why is None:
            # The print turns the tile over, so its outline runs the other way.
            sense = _sense(printed)
            following = np.roll(printed, -1, axis=0)
            for a, b in zip(printed, following, strict=True):
                dx, dz = float(b[0] - a[0]), float(b[1] - a[1])
                span = math.hypot(dx, dz)
                if span < 1e-9 or (abs(dz) < 1e-9 and max(a[1], b[1]) < 1e-6):
                    continue
                facing_up = sense * -dx / span
                if facing_up >= _TOP_COS:
                    continue
                if min(a[1], b[1]) >= kept - 1e-9:
                    continue
                if abs(dz) < 1e-9:
                    step = math.inf
                    break
                step = max(step, layer * abs(dx / dz))
            if step > reach + 1e-9:
                why = "side"
        if why is None:
            kept_shape = shapely.Polygon(printed).intersection(
                shapely.box(-1.0, -1.0, float(printed[:, 0].max()) + 1.0, kept)
            )
            if kept_shape.geom_type != "Polygon" or not st._balanced(
                np.asarray(kept_shape.exterior.coords[:-1]), coil
            ):
                why = "tip"
            elif held is not None and (
                _inward(np.asarray(kept_shape.exterior.coords[:-1]), layer) > held + 1e-9
            ):
                why = "steps"
            elif held is not None and _pinched(printed, kept, coil):
                # A part tile the outline cuts, joined to the sliver beside
                # it, can pinch narrower than a coil where the two meet, with
                # no room there to lay the coil (found 2026-12-09: triangles
                # changing size smoothly in a drawn outline), so it can't
                # stand this way.
                why = "tip"
        if why is None:
            standing = Standing(
                angle=angle,
                edge=edge_name(angle),
                length=float(printed[:, 0].max()),
                rise=kept,
                step=step,
                lost=rise - kept,
            )
            if not loose:
                return standing
            if best is None or standing.lost < best.lost - 1e-9:
                best = standing
        elif worst is None:
            worst = why
    return best or worst or "flat"


def _inward(ring: np.ndarray, layer: float) -> float:
    """How far, printed, a layer's end steps in at most from the end of the
    layer below, on a tile's outline as it prints cut at its level top: as
    :func:`clayline.wall_outlines.standing` measures it on an edge."""

    top = float(ring[:, 1].max())
    levels = np.unique(np.concatenate((ring[:, 1], np.arange(0.0, top, layer / 4.0), [top])))
    low, high = st.chords(ring, levels)
    dz = np.diff(levels)
    rising = dz > 1e-9
    per_layer = layer / dz[rising]
    out_low = -np.diff(low)[rising] * per_layer
    out_high = np.diff(high)[rising] * per_layer
    return float(max(0.0, (-out_low).max(initial=0.0), (-out_high).max(initial=0.0)))


def _pinched(printed: np.ndarray, kept: float, coil: float) -> bool:
    """Whether a layer of a tile as it prints, up to the last layer kept, is
    no wider than a coil: the tile maker lays each layer's coil from one end
    to the other, and a layer that narrow has no room for it, so the tile
    can't be made (shaped_tiles.build_piece).  A piece grown of slivers along
    the wall's edge can pinch that narrow part way up while its bed and top
    are wide (found checking the second go, 2026-12-09).  Between two
    corners' heights each end of a layer runs straight, so the narrowest
    layer is at a corner's height or just inside a stretch's end."""

    heights = np.unique(np.concatenate((printed[:, 1], [0.0, kept])))
    heights = heights[heights <= kept + 1e-9]
    inset = 1e-6 * np.diff(heights)
    levels = np.concatenate((heights, heights[:-1] + inset, heights[1:] - inset))
    try:
        low, high = st.chords(printed, levels)
    except ValueError:
        return True
    return bool((high - low <= coil + 1e-6).any())


# ------------------------------------------------------------------ planning


def _clip(points: np.ndarray, a: np.ndarray, b: np.ndarray, inset: float) -> np.ndarray:
    """A convex outline less what lies within ``inset`` of the line through ``a``
    and ``b``, or beyond it: the side kept is the left of the way a to b runs."""

    if len(points) == 0:
        return points
    run = b - a
    span = math.hypot(float(run[0]), float(run[1]))
    if span < 1e-12:
        return points
    # How far each point is in from the line, less the inset.
    inside = ((points[:, 1] - a[1]) * run[0] - (points[:, 0] - a[0]) * run[1]) / span - inset
    kept = []
    count = len(points)
    for k in range(count):
        here, after = points[k], points[(k + 1) % count]
        d0, d1 = inside[k], inside[(k + 1) % count]
        if d0 >= 0.0:
            kept.append(here)
        if (d0 >= 0.0) != (d1 >= 0.0):
            kept.append(here + (after - here) * (d0 / (d0 - d1)))
    return np.asarray(kept, dtype=np.float64).reshape(-1, 2)


def _clean(outline: np.ndarray) -> np.ndarray:
    """An outline less corners a hair from the one before, or on a straight line."""

    keep: list[np.ndarray] = []
    for point in outline:
        if keep and math.hypot(*(point - keep[-1])) < _HAIR:
            continue
        keep.append(point)
    while len(keep) > 1 and math.hypot(*(keep[0] - keep[-1])) < _HAIR:
        keep.pop()
    points = np.asarray(keep, dtype=np.float64).reshape(-1, 2)
    while len(points) >= 3:
        before, after = np.roll(points, 1, axis=0), np.roll(points, -1, axis=0)
        cross = (points[:, 0] - before[:, 0]) * (after[:, 1] - points[:, 1]) - (
            points[:, 1] - before[:, 1]
        ) * (after[:, 0] - points[:, 0])
        span = np.hypot(*(after - before).T)
        # A corner less than a hair off the line through its neighbours.
        straight = np.abs(cross) <= _HAIR / 10.0 * np.maximum(span, 1e-12)
        if not straight.any():
            break
        points = np.delete(points, int(np.flatnonzero(straight)[0]), axis=0)
    return points


def _straight(points: np.ndarray, most: float, held: np.ndarray | None = None) -> np.ndarray:
    """A joined tile's outline with each side that bends by less than ``most``
    where the grid's line kinks made straight, so the tile can stand on it.
    A corner ``held`` stays: on an outline's curve, which the tile follows;
    and with any held, so does every corner the tile turns right at."""

    while len(points) > 3:
        before, after = np.roll(points, 1, axis=0), np.roll(points, -1, axis=0)
        run = after - before
        span = np.maximum(np.hypot(run[:, 0], run[:, 1]), 1e-12)
        off = (
            np.abs(
                (points[:, 0] - before[:, 0]) * run[:, 1]
                - (points[:, 1] - before[:, 1]) * run[:, 0]
            )
            / span
        )
        if held is not None:
            # Inside an outline only a corner the tile turns left at is taken
            # off, so the gap beside a side made straight only ever widens.
            cross = (points[:, 0] - before[:, 0]) * (after[:, 1] - points[:, 1]) - (
                points[:, 1] - before[:, 1]
            ) * (after[:, 0] - points[:, 0])
            off = np.where(held | (cross < 0.0), np.inf, off)
        least = int(np.argmin(off))
        if off[least] > most:
            break
        points = np.delete(points, least, axis=0)
        if held is not None:
            held = np.delete(held, least)
    return points


def _convex(points: np.ndarray) -> bool:
    """Whether a counter-clockwise outline turns left at every corner."""

    before, after = np.roll(points, 1, axis=0), np.roll(points, -1, axis=0)
    cross = (points[:, 0] - before[:, 0]) * (after[:, 1] - points[:, 1]) - (
        points[:, 1] - before[:, 1]
    ) * (after[:, 0] - points[:, 0])
    return bool((cross > 0.0).all())


# Each side of a cell, by its corners counter-clockwise from the bottom left,
# and the cell across it.
_SIDES = (((0, 1), (0, -1)), ((1, 2), (1, 0)), ((2, 3), (0, 1)), ((3, 0), (-1, 0)))


# ------------------------------------------------- the other shapes' grids

# The shapes laid on a grid of their own cells rather than of rectangles
# (requested 2026-12-08; docs/plan-size-fields-and-outline-shapes.md, section 5).
LATTICE_SHAPES = ("hexagon", "triangle", "diamond")


@dataclass(frozen=True)
class Lattice:
    """A shape's even tiling at the smallest pitch, on the grid of the smallest
    tiles: cell (i, j) is centred ``i`` steps ``across`` and ``j`` steps ``up``
    from the point, every other row moved half a step along when ``shifted``.
    Its corners are ``corners[(i + j) % 2]`` about its middle, counter-clockwise:
    each cell is a tile grown by half a gap all round, mitred, so the cells
    fit edge to edge.  ``first`` is the edge each kind of cell stands on first,
    or None for the potter's side."""

    across: float
    up: float
    shifted: bool
    corners: tuple[np.ndarray, np.ndarray]
    first: tuple[str | None, str | None] = (None, None)


def _grown(points: np.ndarray, by: float) -> np.ndarray:
    """A convex counter-clockwise outline grown by ``by`` all round, mitred."""

    if by <= 0.0:
        return np.asarray(points, dtype=np.float64)
    points = np.asarray(points, dtype=np.float64)
    count = len(points)
    lines = []
    for k in range(count):
        a, b = points[k], points[(k + 1) % count]
        run = b - a
        normal = np.array((run[1], -run[0])) / math.hypot(float(run[0]), float(run[1]))
        lines.append((a + by * normal, run))
    grown = []
    for k in range(count):
        (a, ra), (b, rb) = lines[k - 1], lines[k]
        # Where the line before meets this one.
        cross = ra[0] * rb[1] - ra[1] * rb[0]
        share = ((b[0] - a[0]) * rb[1] - (b[1] - a[1]) * rb[0]) / cross
        grown.append(a + share * ra)
    return np.asarray(grown, dtype=np.float64)


def _rising(rising: Any, low: float, high: float) -> float | None:
    """Where an increasing ``rising`` crosses zero between ``low`` and ``high``,
    or None when it doesn't."""

    if rising(low) > 0.0 or rising(high) < 0.0:
        return None
    for _ in range(200):
        middle = (low + high) / 2.0
        if rising(middle) > 0.0:
            high = middle
        else:
            low = middle
        if high - low < 1e-12 * max(1.0, high):
            break
    return (low + high) / 2.0


def lattice(
    job: rt.TileJob,
    f: Field,
    *,
    wall_w: float,
    wall_h: float,
    pitch_v: float,
    joint: float,
    grow: float,
) -> Lattice | str:
    """The even tiling of a job's shape at the smallest pitch, or what stops it.

    The biggest tiles are the shape's own at Across and Up, laid as a wall of
    them all the same lays them; the grid is that wall's, every step taken
    down by the field's ``big``, so the push makes the tile on the point the
    biggest again.  A flat cut at the points (triangles and diamonds) stays as
    typed on the smallest tiles, the least that prints unless one is typed, so
    every tile can stand on it; the tiles' slanted sides take up the rest."""

    from clayline import six_sided_tiles as six
    from clayline import triangle_tiles as tri

    big, g = f.big, joint
    if job.shape == "hexagon":
        _rows, w, h, stop = six._hexagon_rows(job, wall_w, wall_h, joint)
        if stop is not None:
            return stop

        def climb(w: float, h: float) -> float:
            angle = math.atan(h / (2.0 * w))
            return 0.75 * h + g * (1.0 / math.cos(angle) - 0.5 * math.tan(angle))

        across, up = (w + g) / big, climb(w, h) / big
        small_w = across - g
        small_h = (
            None
            if small_w <= 0.0
            else _rising(lambda hs: climb(small_w, hs) - up, 1e-9, 4.0 * up + 1.0)
        )
        if small_h is None:
            return (
                "The smallest hexagons would leave no room between their gaps. "
                "Make the smallest tile bigger."
            )
        tile = np.array(six._hexagon(0.0, 0.0, small_w, small_h))
        cell = _grown(tile, g / 2.0)
        return Lattice(across, up, True, (cell, cell))
    flat = tri.point_flat(job, grow)
    if not (math.isfinite(flat) and flat > 0.0):
        raise ValueError("The flat at the points must be more than zero.")
    if job.shape == "triangle":
        tile_h = pitch_v - g
        slope = tri._side_slope(job.columns, wall_w, g, tile_h, flat)
        if slope is None:
            return (
                "These triangles are too narrow for the flat at their points. "
                "Use fewer tiles across, or make Flat at the points narrower."
            )

        def cell_flat(slope: float) -> float:
            return flat - g * slope + g * math.hypot(1.0, slope)

        pitch = 2.0 * cell_flat(slope) + 2.0 * pitch_v * slope
        across, up = pitch / big, pitch_v / big
        small = _rising(lambda s: 2.0 * cell_flat(s) + 2.0 * up * s - across, 0.0, 1e6)
        if small is None:
            return (
                "The smallest triangles are too narrow for the flat at their points. "
                "Make the smallest tile bigger, or Flat at the points narrower."
            )
        top, bottom = cell_flat(small), cell_flat(small) + 2.0 * up * small
        pointing_up = np.array(
            (
                (-bottom / 2.0, -up / 2.0),
                (bottom / 2.0, -up / 2.0),
                (top / 2.0, up / 2.0),
                (-top / 2.0, up / 2.0),
            )
        )
        pointing_down = np.array(
            (
                (-top / 2.0, -up / 2.0),
                (top / 2.0, -up / 2.0),
                (bottom / 2.0, up / 2.0),
                (-bottom / 2.0, up / 2.0),
            )
        )
        # Each stands on its long side, as a wall of triangles all the same does.
        return Lattice(across / 2.0, up, False, (pointing_up, pointing_down), ("bottom", "top"))
    if job.diamond_kind == "wide":
        from clayline.wide_diamonds import _wide_diamond, row_climb, wide_diamond_rows

        _rows, w, h, stop = wide_diamond_rows(job, wall_w, wall_h, joint, flat)
        if stop is not None:
            return stop
        across, up = (w + g) / big, row_climb(w, h, flat, g) / big
        small_w = across - g
        small_h = (
            None
            if small_w <= 0.0
            else _rising(
                lambda hs: row_climb(small_w, hs, flat, g) - up,
                flat + 1e-9,
                4.0 * up + flat + 1.0,
            )
        )
        if small_h is None:
            return (
                "The smallest diamonds are too short for the flat at their points. "
                "Make the smallest tile bigger, or Flat at the points smaller."
            )
        cell = _grown(np.array(_wide_diamond(0.0, 0.0, small_w, small_h, flat)), g / 2.0)
        return Lattice(across, up, True, (cell, cell))
    _rows, w, h, stop = six._diamond_rows(job, wall_w, wall_h, joint, flat)
    if stop is not None:
        return stop

    def step(w: float, h: float) -> float:
        angle = math.atan2(h, w - flat)
        return w + flat + g / math.sin(angle) + g * math.tan(angle / 2.0)

    across, up = step(w, h) / big, (h + g) / 2.0 / big
    small_h = 2.0 * up - g
    small_w = (
        None
        if small_h <= 0.0
        else _rising(lambda ws: step(ws, small_h) - across, flat + 1e-9, 4.0 * across + flat)
    )
    if small_w is None:
        return (
            "The smallest diamonds are too narrow for the flat at their points. "
            "Make the smallest tile bigger, or Flat at the points smaller."
        )
    cell = _grown(np.array(six._diamond(0.0, 0.0, small_w, small_h, flat)), g / 2.0)
    return Lattice(across, up, True, (cell, cell))


class _Grid:
    """The pushed grid over the wall, and the tiles being made of its cells."""

    def __init__(
        self,
        f: Field,
        wall_w: float,
        wall_h: float,
        job: rt.TileJob,
        joint: float,
        bricks: bool = False,
        shape: Lattice | None = None,
        lean: float = 0.0,
        region: Any = None,
    ):
        self.wall_w, self.wall_h, self.job, self.joint = wall_w, wall_h, job, joint
        # Inside an outline (requested 2026-12-08; docs/plan-size-fields-and-
        # outline-shapes.md, section 6) the pushed cells are cut by the
        # outline's region instead of the wall's rectangle: each cell's piece
        # in it, by key, a piece of a cell cut in two keyed along its row
        # (``_SPLIT``) with its cell in ``origin``.
        self.region = region
        # A part tile the outline cuts never steps in past the clay below.
        self.held: float | None = None
        if region is not None:
            from clayline.tile_sag import sag_limit

            self.held = sag_limit(job.coil_mm, None)
        self.origin: dict[tuple[int, int], tuple[int, int]] = {}
        self.piece: dict[tuple[int, int], np.ndarray] = {}
        # Level bricks are laid on a grid of half bricks, a cell's side through
        # the point, so the brick the point is on is centred on it; every
        # other course is half a brick along (requested 2026-12-07).
        self.bricks = bricks
        # Hexagons, triangles and diamonds are laid on a grid of their own
        # cells, one on the point (requested 2026-12-08).
        self.shape = shape
        if shape is None:
            across = f.pitch_u / 2.0 if bricks else f.pitch_u
            shift = 0.0 if bricks else 0.5
            # A leaning grid reaches along by its lean as far as the wall is tall.
            slant = 0 if not lean else math.ceil(abs(lean) * (wall_h + f.pitch_v) / across) + 1
            self.first_i = math.floor((0.0 - f.px) / across - shift) - 1 - slant
            self.last_i = math.ceil((wall_w - f.px) / across + shift) + 1 + slant
            self.first_j = math.floor((0.0 - f.py) / f.pitch_v - 0.5) - 1
            self.last_j = math.ceil((wall_h - f.py) / f.pitch_v + 0.5) + 1
            for _widen in range(_MOST_WIDENINGS):
                ks = np.arange(self.first_i, self.last_i + 2)
                ls = np.arange(self.first_j, self.last_j + 2)
                grid_u, grid_v = np.meshgrid(
                    f.px + (ks - shift) * across, f.py + (ls - 0.5) * f.pitch_v
                )
                if lean:
                    # Leaning bricks: every joint between bricks of a course
                    # leans by ``lean`` along per millimetre up, through the
                    # point's level (requested 2026-12-08).
                    grid_u = grid_u + (grid_v - f.py) * lean
                self.u, self.v = warp(f, grid_u, grid_v)
                # Pushed by places on every side, the grid laid over the wall
                # may not reach its edges: laid wider until it does
                # (requested 2026-12-08).
                if not f.places or self._covers():
                    break
                self.first_i -= 2
                self.last_i += 2
                self.first_j -= 2
                self.last_j += 2
            keys = [
                (i, j)
                for j in range(self.first_j, self.last_j + 1)
                for i in range(self.first_i, self.last_i + 1)
            ]
        else:
            keys = self._lay_cells(f, shape)
        corners = (
            np.array((0.0, 0.0)),
            np.array((wall_w, 0.0)),
            np.array((wall_w, wall_h)),
            np.array((0.0, wall_h)),
        )
        self.wall_sides = [(corners[k], corners[(k + 1) % 4]) for k in range(4)]
        # Every cell with clay on the wall, and the tile each belongs to.
        self.owner: dict[tuple[int, int], tuple[int, int]] = {}
        self.cells: dict[tuple[int, int], frozenset[tuple[int, int]]] = {}
        self.part: dict[tuple[int, int], bool] = {}
        self.folded = False
        # Part tiles whose top is left out however tall it is.
        self.loose: set[tuple[int, int]] = set()
        for i, j in keys:
            quad = self.quad(i, j)
            on_wall = self._on_wall(quad)
            if len(on_wall) < 3 or _area(on_wall) < _NO_AREA:
                continue
            if region is not None:
                self._add_pieces(i, j, quad, on_wall)
                continue
            if not _convex(quad):
                self.folded = True
            self.owner[(i, j)] = (i, j)
            self.cells[(i, j)] = frozenset({(i, j)})
            self.part[(i, j)] = _area(on_wall) < _area(quad) - 1e-6
        if region is not None:
            self._region_sides()
        # Whether each cell is cut by the wall's edge.
        self.cell_part = dict(self.part)
        # Each brick, by the course it is in and how many bricks along it is,
        # 0 for the brick on the point's course centred on the point; and a
        # brick built as its two halves, each half's 1 (left) or 2 (right).
        self.brick_of: dict[tuple[int, int], tuple[int, int]] = {}
        self.half: dict[tuple[int, int], int] = {}
        if bricks:
            self._lay_bricks()
        self._memo: dict[tuple, _Worked] = {}
        # Whether :func:`_sound` judges the names the potter sees, each a name
        # of its own, or the brick places the grid gives; and whether a change
        # was turned down only because two bricks had one place.
        self.own_names = False
        self.shared_place = False
        self._users: dict[int, list[tuple[int, int]]] | None = None
        self._areas: dict[tuple[int, int], float] = {}
        self._cuts: dict[tuple, np.ndarray] = {}

    def _add_pieces(self, i: int, j: int, quad: np.ndarray, on_wall: np.ndarray) -> None:
        """A cell's pieces inside the outline, each a cell of the grid: the
        first keeps the cell's key, each other one is keyed along its row."""

        from clayline.wall_outlines import polygonal

        inside = polygonal(shapely.Polygon(on_wall).intersection(self.region))
        parts = [
            part
            for part in getattr(inside, "geoms", [inside])
            if part.geom_type == "Polygon" and part.area > _NO_AREA
        ]
        if not parts:
            return
        if not _convex(quad):
            self.folded = True
        parts.sort(key=lambda part: (part.bounds[1], part.bounds[0]))
        whole = _area(quad)
        for number, part in enumerate(parts):
            key = (i, j) if number == 0 else (i + _SPLIT * number, j)
            if number:
                self.origin[key] = (i, j)
            ring = shapely.orient_polygons(part, exterior_cw=False)
            self.piece[key] = np.asarray(ring.exterior.coords[:-1], dtype=np.float64)
            self.owner[key] = key
            self.cells[key] = frozenset({key})
            self.part[key] = part.area < whole - 1e-6

    def _region_sides(self) -> None:
        """Each piece's sides inside the outline, by its cell's corners, and the
        piece across each: of the cell across it, the piece or pieces that
        share some of that side with it."""

        pieces_of: dict[tuple[int, int], list[tuple[int, int]]] = {}
        for key in self.piece:
            pieces_of.setdefault(self.origin.get(key, key), []).append(key)
        shapes = {key: shapely.Polygon(points) for key, points in self.piece.items()}
        near = 1e-6 * max(self.wall_w, self.wall_h, 1.0)
        self.region_sides: dict[tuple[int, int], list] = {}
        for key in self.piece:
            i, j = self.origin.get(key, key)
            quad = self.quad(i, j)
            mine = shapes[key].buffer(near)
            found = []
            for (start, end), across in self._cell_sides(i, j):
                line = shapely.LineString((quad[start], quad[end]))
                if across is None:
                    found.append(((start, end), None))
                    continue
                touching = [
                    other
                    for other in pieces_of.get(across, ())
                    if line.intersection(mine).intersection(shapes[other].buffer(near)).length
                    > _HAIR
                ]
                if not touching:
                    found.append(((start, end), None))
                for other in touching:
                    found.append(((start, end), other))
            self.region_sides[key] = found

    def _cell(self, i: int, j: int) -> np.ndarray:
        """A cell on the wall: cut to the wall's rectangle, or inside an
        outline its piece in the outline."""

        if self.region is not None:
            return self.piece[(i, j)]
        return self._on_wall(self.quad(i, j))

    def _lay_cells(self, f: Field, shape: Lattice) -> list[tuple[int, int]]:
        """Lay a shape's cells over the wall, each corner one point on the grid
        shared by every cell that meets there, and push every corner once.
        Answers the cells, row by row from the lowest."""

        # A cell whose corners are all off the wall stays off it once pushed:
        # the push moves every point straight out from the point.  Places
        # push from several middles at once (requested 2026-12-08), so their
        # cells are pushed first and kept by where they land, laid wider
        # until the outermost cells all land off the wall.
        reach_u = max(float(np.abs(c[:, 0]).max()) for c in shape.corners)
        reach_v = max(float(np.abs(c[:, 1]).max()) for c in shape.corners)
        points: list[tuple[float, float]] = []
        near: dict[tuple[int, int], list[int]] = {}
        # Corners closer than this, on the grid, are one corner.
        same = 1e-7 * max(shape.across, shape.up)

        def corner(u: float, v: float) -> int:
            bucket = (math.floor(u / (10.0 * same)), math.floor(v / (10.0 * same)))
            for du in (-1, 0, 1):
                for dv in (-1, 0, 1):
                    for index in near.get((bucket[0] + du, bucket[1] + dv), ()):
                        if abs(points[index][0] - u) <= same and abs(points[index][1] - v) <= same:
                            return index
            points.append((u, v))
            near.setdefault(bucket, []).append(len(points) - 1)
            return len(points) - 1

        extra = 0
        for _widen in range(_MOST_WIDENINGS if f.places else 1):
            self.first_j = math.floor((0.0 - f.py - reach_v) / shape.up) - 1 - extra
            self.last_j = math.ceil((self.wall_h - f.py + reach_v) / shape.up) + 1 + extra
            self.first_i = math.floor((0.0 - f.px - reach_u) / shape.across) - 2 - extra
            self.last_i = math.ceil((self.wall_w - f.px + reach_u) / shape.across) + 2 + extra
            points.clear()
            near.clear()
            self.corner_of: dict[tuple[int, int], list[int]] = {}
            keys = []
            for j in range(self.first_j, self.last_j + 1):
                for i in range(self.first_i, self.last_i + 1):
                    along = i + (0.5 if shape.shifted and j % 2 else 0.0)
                    middle_u, middle_v = (
                        f.px + along * shape.across,
                        f.py + j * shape.up,
                    )
                    at = shape.corners[(i + j) % 2] + (middle_u, middle_v)
                    if not f.places and self._off_wall(at):
                        continue
                    self.corner_of[(i, j)] = [corner(float(u), float(v)) for u, v in at]
                    keys.append((i, j))
            base = np.asarray(points, dtype=np.float64)
            pushed_u, pushed_v = warp(f, base[:, 0], base[:, 1])
            self.points = np.column_stack((pushed_u, pushed_v))
            if not f.places or self._cells_cover(keys):
                break
            extra += 2
        if f.places:
            kept = []
            for key in keys:
                if self._off_wall(self.points[self.corner_of[key]]):
                    del self.corner_of[key]
                else:
                    kept.append(key)
            keys = kept
        # The cell across each side: the one whose side runs between the same
        # two corners the other way.
        sides: dict[tuple[int, int], tuple[int, int]] = {}
        for key, ids in self.corner_of.items():
            for k in range(len(ids)):
                sides[(ids[k], ids[(k + 1) % len(ids)])] = key
        self.across_of = {
            key: [sides.get((ids[(k + 1) % len(ids)], ids[k])) for k in range(len(ids))]
            for key, ids in self.corner_of.items()
        }
        return keys

    def _off_wall(self, at: np.ndarray) -> bool:
        """Whether points all lie beyond one side of the wall."""

        return bool(
            at[:, 0].max() < 0.0
            or at[:, 0].min() > self.wall_w
            or at[:, 1].max() < 0.0
            or at[:, 1].min() > self.wall_h
        )

    def _cells_cover(self, keys: list[tuple[int, int]]) -> bool:
        """Whether every outermost cell laid lands wholly beyond one side of
        the wall, pushed, so the cells within reach every part of it."""

        for i, j in keys:
            if i in (self.first_i, self.last_i) or j in (self.first_j, self.last_j):
                at = self.points[self.corner_of[(i, j)]]
                if not (
                    at[:, 0].max() <= 0.0
                    or at[:, 0].min() >= self.wall_w
                    or at[:, 1].max() <= 0.0
                    or at[:, 1].min() >= self.wall_h
                ):
                    return False
        return True

    def _sides(self, i: int, j: int) -> list[tuple[tuple[int, int], tuple[int, int] | None]]:
        """Each side of a cell, by its corners, and the cell across it."""

        if self.region is not None:
            return self.region_sides.get((i, j), [])
        return self._cell_sides(i, j)

    def _cell_sides(self, i: int, j: int) -> list[tuple[tuple[int, int], tuple[int, int] | None]]:
        """Each side of a grid cell, by its corners, and the grid cell across it."""

        if self.shape is None:
            return [(ends, (i + di, j + dj)) for ends, (di, dj) in _SIDES]
        across = self.across_of[(i, j)]
        count = len(across)
        return [((k, (k + 1) % count), across[k]) for k in range(count)]

    def _beside(self, i: int, j: int) -> list[tuple[int, int]]:
        """The cells that share a side with a cell."""

        return [other for _ends, other in self._sides(i, j) if other is not None]

    def first(self, cells: frozenset[tuple[int, int]]) -> str | None:
        """The edge a tile stands on first: its biggest cell's, for a shape
        whose cells each have their own; None for the potter's side."""

        if self.shape is None or self.shape.first == (None, None):
            return None
        biggest = max(sorted(cells), key=self._cell_area)
        return self.shape.first[(biggest[0] + biggest[1]) % 2]

    def _covers(self) -> bool:
        """Whether the pushed grid's outer edge goes round the whole wall; a
        grid that folds is said to, as its fold is the wall's problem."""

        ring = np.concatenate(
            (
                np.column_stack((self.u[0, :], self.v[0, :])),
                np.column_stack((self.u[1:, -1], self.v[1:, -1])),
                np.column_stack((self.u[-1, -2::-1], self.v[-1, -2::-1])),
                np.column_stack((self.u[-2:0:-1, 0], self.v[-2:0:-1, 0])),
            )
        )
        edge = shapely.Polygon(ring)
        if not edge.is_valid:
            return True
        return bool(edge.covers(shapely.box(0.0, 0.0, self.wall_w, self.wall_h)))

    def _lay_bricks(self) -> None:
        """Pair the half-brick cells into bricks: on the point's course, and
        every other course from it, a brick's left cell is odd; on the courses
        between, even.  A brick with one cell on the wall is a half brick."""

        found: dict[tuple[int, int], list[tuple[int, int]]] = {}
        for i, j in self.owner:
            odd = 1 if j % 2 == 0 else 0
            left = i if (i - odd) % 2 == 0 else i - 1
            found.setdefault(((left + odd) // 2, j), []).append((i, j))
        cells: dict[tuple[int, int], frozenset[tuple[int, int]]] = {}
        part: dict[tuple[int, int], bool] = {}
        for brick, members in found.items():
            key = min(members)
            cells[key] = frozenset(members)
            part[key] = len(members) < 2 or any(self.part[cell] for cell in members)
            self.brick_of[key] = brick
            for cell in members:
                self.owner[cell] = key
        self.cells, self.part = cells, part

    def _pair(self, members: list[tuple[int, int]], like: int) -> None:
        """Pair cells of one course into bricks as the course ``like`` is paired."""

        odd = 1 if like % 2 == 0 else 0
        found: dict[int, list[tuple[int, int]]] = {}
        for i, j in members:
            left = i if (i - odd) % 2 == 0 else i - 1
            found.setdefault(left, []).append((i, j))
        for left, group in found.items():
            key = min(group)
            self.cells[key] = frozenset(group)
            self.part[key] = len(group) < 2 or any(self.cell_part[cell] for cell in group)
            self.brick_of[key] = ((left + odd) // 2, group[0][1])
            for cell in group:
                self.owner[cell] = key

    def course_like(self, j: int, like: int) -> None:
        """Lay the bricks of course ``j``, the wall's top or bottom course,
        under (or over) the bricks of the course next to it, ``like``, so a
        thin part brick can join the brick beside it as one block rather than
        reaching under two (requested 2026-12-08).  Bricks of course ``j``
        already joined into another course keep their cells."""

        members = sorted(
            cell
            for cell in self.owner
            if cell[1] == j and all(m[1] == j for m in self.cells[self.owner[cell]])
        )
        for key in {self.owner[cell] for cell in members}:
            self._forget(key)
        self._pair(members, like)

    def split(self, key: tuple[int, int]) -> None:
        """Build a brick as its two halves, each a part tile of its own, so a
        brick that can't print whole still prints (requested 2026-12-08)."""

        brick = self.brick_of[key]
        members = sorted(self.cells[key])
        self._forget(key)
        for number, cell in enumerate(members, start=1):
            self.cells[cell] = frozenset({cell})
            self.owner[cell] = cell
            self.part[cell] = True
            self.brick_of[cell] = brick
            self.half[cell] = number

    def _forget(self, key: tuple[int, int]) -> None:
        self.cells.pop(key)
        self.part.pop(key)
        self.brick_of.pop(key, None)
        self.half.pop(key, None)
        self.loose.discard(key)

    def area(self, key: tuple[int, int]) -> float:
        """How much of the wall a tile covers, before its gap."""

        return sum(self._cell_area(cell) for cell in self.cells[key])

    def _cell_area(self, cell: tuple[int, int]) -> float:
        """How much of the wall a cell covers, before its gap, inside an
        outline its piece in the outline; worked out once."""

        if cell not in self._areas:
            self._areas[cell] = _area(self._cell(*cell))
        return self._areas[cell]

    def _cut(self, i: int, j: int, cut: tuple[bool, ...]) -> np.ndarray:
        """A cell cut to the wall, less half a gap along each side ``cut``
        marks; worked out once for each way of cutting it, as the same cell
        is cut the same way in every piece tried that holds it."""

        memo = (i, j, cut)
        if memo not in self._cuts:
            quad = self.quad(i, j)
            points = self._on_wall(quad)
            for ((start, end), _across), along in zip(self._sides(i, j), cut, strict=True):
                if along:
                    points = _clip(points, quad[start], quad[end], self.joint / 2.0)
            self._cuts[memo] = points
        return self._cuts[memo]

    def quad(self, i: int, j: int) -> np.ndarray:
        if self.origin:
            i, j = self.origin.get((i, j), (i, j))
        if self.shape is not None:
            return self.points[self.corner_of[(i, j)]]
        a, b = i - self.first_i, j - self.first_j
        return np.array(
            (
                (self.u[b, a], self.v[b, a]),
                (self.u[b, a + 1], self.v[b, a + 1]),
                (self.u[b + 1, a + 1], self.v[b + 1, a + 1]),
                (self.u[b + 1, a], self.v[b + 1, a]),
            )
        )

    def corner_ids(self, i: int, j: int) -> list[int]:
        """A cell's corners, in the order :meth:`quad` gives them, each one
        number shared by every cell that meets there: on a shape's own grid
        its corner's place in ``points``; on a grid of rectangles or bricks
        its place in the pushed grid, row by row."""

        if self.shape is not None:
            return list(self.corner_of[(i, j)])
        a, b = i - self.first_i, j - self.first_j
        n = self.u.shape[1]
        return [b * n + a, b * n + a + 1, (b + 1) * n + a + 1, (b + 1) * n + a]

    def corner_users(self) -> dict[int, list[tuple[int, int]]]:
        """Every cell laid that meets at each corner."""

        if self.shape is not None:
            laid: Any = self.corner_of
        else:
            laid = [
                (i, j)
                for j in range(self.first_j, self.last_j + 1)
                for i in range(self.first_i, self.last_i + 1)
            ]
        users: dict[int, list[tuple[int, int]]] = {}
        for cell in laid:
            for index in self.corner_ids(*cell):
                users.setdefault(index, []).append(cell)
        return users

    def corners_at(self, ids: list[int]) -> np.ndarray:
        """Where corners are on the wall."""

        if self.shape is not None:
            return self.points[ids].copy()
        return np.column_stack((self.u.ravel()[ids], self.v.ravel()[ids]))

    def move_corners(self, ids: list[int], at: np.ndarray) -> None:
        """Move corners to new places on the wall; every cell meeting at one
        moves with it."""

        if self.shape is not None:
            self.points[ids] = at
            return
        rows, columns = np.unravel_index(np.asarray(ids), self.u.shape)
        self.u[rows, columns] = at[:, 0]
        self.v[rows, columns] = at[:, 1]

    def geometry(self) -> tuple[np.ndarray, ...]:
        """A copy of where every corner is, for :meth:`set_geometry`."""

        if self.shape is not None:
            return (self.points.copy(),)
        return (self.u.copy(), self.v.copy())

    def set_geometry(self, kept: tuple[np.ndarray, ...]) -> None:
        """Put every corner where ``kept`` has it; what was worked out for
        the cells meeting at a corner that moves is worked out again."""

        moved = np.zeros(0, dtype=np.intp)
        for now, then in zip(self.geometry(), kept, strict=True):
            differs = now != then
            if differs.ndim > 1 and self.shape is not None:
                differs = differs.any(axis=1)
            moved = np.union1d(moved, np.flatnonzero(differs))
        if self.shape is not None:
            (self.points,) = kept
        else:
            self.u, self.v = kept
        users = self.users()
        self.forget({cell for index in moved.tolist() for cell in users.get(index, ())})

    def users(self) -> dict[int, list[tuple[int, int]]]:
        """:meth:`corner_users`, worked out once: the grid's cells never change."""

        if self._users is None:
            self._users = self.corner_users()
        return self._users

    def forget(self, touched: set[tuple[int, int]]) -> None:
        """Forget what was worked out for tiles holding a cell whose corners
        moved; everything else stands as it was."""

        if not touched:
            return
        self._memo = {key: done for key, done in self._memo.items() if key[0].isdisjoint(touched)}
        for cell in touched:
            self._areas.pop(cell, None)
        self._cuts = {key: cut for key, cut in self._cuts.items() if key[:2] not in touched}

    def snapshot(self) -> tuple:
        """The grid's corners and tiles as they are, for :meth:`restore`."""

        return (
            self.geometry(),
            dict(self.cells),
            dict(self.part),
            dict(self.owner),
            set(self.loose),
            dict(self.cell_part),
            dict(self.brick_of),
            dict(self.half),
        )

    def restore(self, kept: tuple) -> None:
        """Put the grid back as :meth:`snapshot` found it; the snapshot can be
        restored again."""

        geometry, cells, part, owner, loose, cell_part, brick_of, half = kept
        self.forget({cell for cell, at in cell_part.items() if self.cell_part.get(cell) != at})
        self.cells, self.part, self.owner = dict(cells), dict(part), dict(owner)
        self.loose, self.cell_part = set(loose), dict(cell_part)
        self.brick_of, self.half = dict(brick_of), dict(half)
        now = self.geometry()
        if any(not np.array_equal(a, b) for a, b in zip(now, geometry, strict=True)):
            self.set_geometry(tuple(a.copy() for a in geometry))

    def _on_wall(self, points: np.ndarray) -> np.ndarray:
        for a, b in self.wall_sides:
            points = _clip(points, a, b, 0.0)
        return points

    def outline(self, cells: frozenset[tuple[int, int]]) -> np.ndarray | None:
        """A tile made of ``cells``: each cut to the wall, less half a gap along
        every side it shares with a cell of another tile; or None when nothing
        of it is left in one piece."""

        if self.region is not None:
            return self._region_outline(cells)
        shapes = []
        for i, j in sorted(cells):
            cut = tuple(
                across in self.owner and across not in cells and self.joint > 0.0
                for _ends, across in self._sides(i, j)
            )
            points = self._cut(i, j, cut)
            if len(points) >= 3 and _area(points) > _NO_AREA:
                shapes.append(points)
        if not shapes:
            return None
        if len(shapes) == 1:
            outline = _clean(shapes[0])
        else:
            # Cells of one tile meet along the side between them, a rounding
            # apart: closed up by a hair grown and taken back.
            joined = shapely.union_all(
                [
                    shapely.Polygon(points).buffer(_HAIR / 10.0, join_style="mitre")
                    for points in shapes
                ]
            ).buffer(-_HAIR / 10.0, join_style="mitre")
            joined = joined.simplify(_HAIR / 2.0)
            if joined.geom_type != "Polygon" or len(joined.interiors):
                # Each cell less half a gap along its own sides' lines can
                # leave a sliver at the wall's edge apart from the cell it
                # joins: a shape's own cells then take the gap along each
                # side alone (requested 2026-12-08).
                return self._joined_outline(cells) if self.shape is not None else None
            joined = shapely.orient_polygons(joined, exterior_cw=False)
            outline = _straight(
                _clean(np.asarray(joined.exterior.coords[:-1], dtype=np.float64)),
                _BEND_LAYERS * self.job.layer_mm,
            )
        if len(outline) < 3 or _area(outline) < _NO_AREA:
            return None
        return outline

    def _joined_outline(self, cells: frozenset[tuple[int, int]]) -> np.ndarray | None:
        """A tile of a shape's own cells made of more than one: the cells on the
        wall put together, less half a gap along each side shared with another
        tile.  Each side takes its own strip, so where the tile's outline turns
        a corner the gap follows the side, not the line it runs on, and a
        sliver at the wall's edge joined to the cell beside it stays one piece
        (requested 2026-12-08)."""

        pieces = []
        strips = []
        for i, j in sorted(cells):
            quad = self.quad(i, j)
            points = self._on_wall(quad)
            if len(points) >= 3 and _area(points) > _NO_AREA:
                pieces.append(shapely.Polygon(points).buffer(_HAIR / 10.0, join_style="mitre"))
            for (start, end), across in self._sides(i, j):
                if across in self.owner and across not in cells and self.joint > 0.0:
                    strips.append(
                        shapely.LineString((quad[start], quad[end])).buffer(
                            self.joint / 2.0, cap_style="flat"
                        )
                    )
        if not pieces:
            return None
        joined = shapely.union_all(pieces).buffer(-_HAIR / 10.0, join_style="mitre")
        if strips:
            try:
                joined = joined.difference(shapely.make_valid(shapely.union_all(strips)))
            except shapely.errors.GEOSException:
                return None
        joined = joined.simplify(_HAIR / 2.0)
        if joined.geom_type == "MultiPolygon":
            # Crumbs a rounding wide where strips meet are not clay.
            kept = [part for part in joined.geoms if part.area > _NO_AREA * 1e3]
            if len(kept) == 1:
                joined = kept[0]
        if joined.geom_type != "Polygon" or len(joined.interiors) or joined.is_empty:
            return None
        joined = shapely.orient_polygons(joined, exterior_cw=False)
        outline = _straight(
            _clean(np.asarray(joined.exterior.coords[:-1], dtype=np.float64)),
            _BEND_LAYERS * self.job.layer_mm,
        )
        if len(outline) < 3 or _area(outline) < _NO_AREA:
            return None
        return outline

    def _region_outline(self, cells: frozenset[tuple[int, int]]) -> np.ndarray | None:
        """A tile inside an outline (requested 2026-12-08): each of its cells'
        pieces less half a gap along every side the cell shares with a cell of
        another tile, the cell's own sides as on a whole wall, then joined; or
        None when nothing of it is left in one piece."""

        from clayline.wall_outlines import polygonal

        shapes = []
        for i, j in sorted(cells):
            quad = self.quad(i, j)
            kept = quad
            for (start, end), across in self._sides(i, j):
                if across in self.owner and across not in cells and self.joint > 0.0:
                    kept = _clip(kept, quad[start], quad[end], self.joint / 2.0)
            if len(kept) < 3 or _area(kept) < _NO_AREA:
                continue
            piece = polygonal(
                shapely.Polygon(self.piece[(i, j)]).intersection(shapely.Polygon(kept))
            )
            if piece.area > _NO_AREA:
                shapes.append(piece.buffer(_HAIR / 10.0, join_style="mitre"))
        if not shapes:
            return None
        joined = shapely.union_all(shapes).buffer(-_HAIR / 10.0, join_style="mitre")
        return self._kept_in(joined, straight=len(cells) > 1)

    def _kept_in(self, joined: Any, *, straight: bool) -> np.ndarray | None:
        """A tile's outline inside an outline: cut to the outline's region once
        more, so no rounding takes it past it; a tile of more than one cell
        with its sides made straight where the grid's lines kink, as on a
        whole wall, but never along the outline, whose curve it follows."""

        from clayline.wall_outlines import polygonal

        try:
            kept = polygonal(shapely.make_valid(joined).intersection(self.region))
        except shapely.errors.GEOSException:
            return None
        if kept.geom_type == "MultiPolygon":
            parts = [part for part in kept.geoms if part.area > _NO_AREA * 1e3]
            if len(parts) == 1:
                kept = parts[0]
        if kept.geom_type != "Polygon" or len(kept.interiors) or kept.is_empty:
            return None
        kept = shapely.orient_polygons(kept, exterior_cw=False)
        points = _clean(np.asarray(kept.exterior.coords[:-1], dtype=np.float64))
        if not straight:
            return points if len(points) >= 3 and _area(points) >= _NO_AREA else None
        edge = self.region.boundary
        near = 1e-6 * max(self.wall_w, self.wall_h, 1.0)
        held = np.array(
            [edge.distance(shapely.Point(float(u), float(v))) <= near for u, v in points]
        )
        outline = _straight(points, _BEND_LAYERS * self.job.layer_mm, held)
        if len(outline) < 3 or _area(outline) < _NO_AREA:
            return None
        return outline

    def work(self, cells: frozenset[tuple[int, int]], loose: bool = False) -> _Worked:
        """A tile's outline and how it stands, with the cells around it as they are now."""

        near = tuple(
            sorted(
                {
                    other
                    for i, j in cells
                    for other in self._beside(i, j)
                    if other in self.owner and other not in cells
                }
            )
        )
        memo = (cells, near, loose)
        if memo not in self._memo:
            outline = self.outline(cells)
            if outline is None:
                self._memo[memo] = _Worked(None, "pieces")
            else:
                self._memo[memo] = _Worked(
                    outline,
                    stand(
                        outline,
                        self.job,
                        self.joint,
                        bent=len(cells) > 1 or (self.region is not None and not _convex(outline)),
                        loose=loose,
                        first=self.first(cells),
                        held=self.held if any(self.cell_part[c] for c in cells) else None,
                    ),
                )
        return self._memo[memo]

    def join(self, key: tuple[int, int], into: tuple[int, int]) -> None:
        cells = self.cells.pop(key) | self.cells[into]
        self.cells[into] = cells
        self.part[into] = True
        self.part.pop(key)
        if key in self.loose:
            self.loose.discard(key)
            self.loose.add(into)
        for cell in cells:
            self.owner[cell] = into

    def shared(self, key: tuple[int, int], other: tuple[int, int]) -> float:
        """How long a side two tiles share on the wall, before their gap."""

        if self.region is not None:
            # Inside an outline, along the two tiles' pieces in it.
            near = 1e-6 * max(self.wall_w, self.wall_h, 1.0)
            mine = shapely.union_all([shapely.Polygon(self._cell(*c)) for c in self.cells[key]])
            theirs = shapely.union_all([shapely.Polygon(self._cell(*c)) for c in self.cells[other]])
            return float(mine.boundary.intersection(theirs.buffer(near)).length)
        mine = shapely.union_all([shapely.Polygon(self.quad(*c)) for c in self.cells[key]])
        theirs = shapely.union_all([shapely.Polygon(self.quad(*c)) for c in self.cells[other]])
        wall = shapely.box(0.0, 0.0, self.wall_w, self.wall_h)
        return float(mine.intersection(theirs).intersection(wall).length)

    def neighbours(self, key: tuple[int, int]) -> list[tuple[int, int]]:
        return sorted(
            {
                self.owner[other]
                for i, j in self.cells[key]
                for other in self._beside(i, j)
                if other in self.owner and self.owner[other] != key
            }
        )


def _area(points: np.ndarray) -> float:
    x, y = points[:, 0], points[:, 1]
    return float(abs(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y)) / 2.0)


@dataclass(frozen=True)
class _Worked:
    outline: np.ndarray | None
    standing: Standing | str


def settle(
    grid: _Grid,
    failing: list[tuple[int, int]],
    fails: Any,
) -> None:
    """Join each failing part tile into a neighbour, smallest first, or build it
    with its top left level however far it slopes: the rectangles' rules for
    part tiles (plan, section 9.3, as built)."""

    failing = sorted(failing, key=lambda k: (grid.area(k), k))
    for key in failing:
        if key not in grid.cells or not fails(key):
            continue
        choices = [
            other
            for length, other in sorted(
                ((grid.shared(key, other), other) for other in grid.neighbours(key)),
                key=lambda item: (-item[0], item[1]),
            )
            if length >= 1e-6
        ]
        joined = False
        for other in choices:
            if not isinstance(grid.work(grid.cells[key] | grid.cells[other]).standing, str):
                grid.join(key, other)
                joined = True
                break
        if joined:
            continue
        best: tuple[float, tuple[int, int] | None] | None = None
        for other in [None, *choices]:
            cells = grid.cells[key] if other is None else grid.cells[key] | grid.cells[other]
            standing = grid.work(cells, loose=True).standing
            if not isinstance(standing, str) and (best is None or standing.lost < best[0] - 1e-9):
                best = (standing.lost, other)
        if best is None:
            continue
        if best[1] is None:
            grid.loose.add(key)
        else:
            grid.join(key, best[1])
            grid.loose.add(best[1])


def last_resort(
    grid: _Grid,
    failing: list[tuple[int, int]],
    fails: Any,
) -> None:
    """Join each part tile still failing with two of its neighbours at once,
    the pair sharing the longest sides first: a corner piece between two
    tiles may stand with both where it stands with neither.  Where no such
    join keeps every rule, the one leaving least out at its top, left level,
    is taken."""

    import itertools

    failing = sorted(failing, key=lambda k: (grid.area(k), k))
    for key in failing:
        if key not in grid.cells or not fails(key):
            continue
        lengths = {other: grid.shared(key, other) for other in grid.neighbours(key)}
        choices = [other for other in lengths if lengths[other] >= 1e-6]
        pairs = sorted(
            itertools.combinations(sorted(choices), 2),
            key=lambda pair: (-(lengths[pair[0]] + lengths[pair[1]]), pair),
        )
        chosen: tuple[tuple[int, int], tuple[int, int]] | None = None
        loose_pick: tuple[float, tuple[tuple[int, int], tuple[int, int]]] | None = None
        for a, b in pairs:
            cells = grid.cells[key] | grid.cells[a] | grid.cells[b]
            if not isinstance(grid.work(cells).standing, str):
                chosen = (a, b)
                break
            standing = grid.work(cells, loose=True).standing
            if not isinstance(standing, str) and (
                loose_pick is None or standing.lost < loose_pick[0] - 1e-9
            ):
                loose_pick = (standing.lost, (a, b))
        if chosen is None and loose_pick is None:
            continue
        a, b = chosen if chosen is not None else loose_pick[1]  # type: ignore[index]
        grid.join(key, a)
        grid.join(b, a)
        if chosen is None:
            grid.loose.add(a)


def again(grid: _Grid, fails: Any, most: float) -> None:
    """Part tiles still failing once every join above is done get another go
    (requested 2026-12-08: one part tile never stops the wall).

    Two things leave a part tile failing that a second look brings back.  A
    join chosen because the piece stands whole takes on "left level" from a
    member left level before, and a piece left level can fail where the same
    piece built whole stands: it is built whole again.  And a sliver that
    could join nothing when it was tried can join a neighbour the joins after
    it made bigger: each tile still failing is tried with one neighbour again
    (:func:`settle`).  Where that changes nothing, a part tile still failing
    grows into its neighbours (:func:`grow`), and the round starts again.
    Each round joins tiles or leaves fewer failing, so the rounds come to an
    end.  Joining two neighbours at once is not tried again: it costs a
    second on a brick wall and brought back no wall growing did not.

    Only a wall refused for its part tiles alone reaches here, so every wall
    that plans without it is the same.  What it makes is kept only if the
    whole wall then keeps every rule (:func:`_sound`); otherwise the wall is
    left as it was, and its words name the part tile as before."""

    if not any(grid.part[key] and fails(key) for key in grid.cells):
        return
    if any(not grid.part[key] and fails(key) for key in grid.cells):
        return
    before = (dict(grid.cells), dict(grid.part), dict(grid.owner), set(grid.loose))

    def state() -> tuple[int, frozenset[tuple[int, int]]]:
        return len(grid.cells), frozenset(grid.loose)

    while True:
        was = state()
        for key in sorted(grid.cells):
            if (
                key in grid.loose
                and fails(key)
                and not isinstance(grid.work(grid.cells[key]).standing, str)
            ):
                grid.loose.discard(key)
        stuck = [key for key in grid.cells if grid.part[key] and fails(key)]
        if not stuck:
            break
        settle(grid, stuck, fails)
        if state() == was:
            grow(grid, [key for key in grid.cells if grid.part[key] and fails(key)], fails, most)
            if state() == was:
                break
    if not any(fails(key) for key in grid.cells) and _sound(grid):
        return
    grid.cells, grid.part, grid.owner, grid.loose = before


def to_edge(grid: _Grid, fails: Any, most: float) -> None:
    """A part tile still failing, a sliver the wall's edge cuts off a cell's
    tip, goes: the cell's corners inside the wall move straight out onto the
    wall's nearest edge, so the tiles beside it reach that edge along their
    own sides and the sliver is left with nothing on the wall (found
    2026-12-09: hexagons changing size smoothly left a hexagon's flat tip at
    the wall's bottom edge on about half the places a point could go,
    refused for that one piece; one part tile never stops the wall,
    requested 2026-12-08).  On a grid of rectangles or bricks the half
    bricks along the wall's top or bottom edge, too thin to stand, go the
    same way, one after another (found 2026-12-10, :func:`_move_slivers`);
    there a wall left with more than a few tiles failing after
    (``_FEW_LEFT``) is left as it was without growing any.

    A whole tile sharing such a corner reaches the wall's edge after and is
    a part tile like the others there.  Only a wall refused for its part
    tiles alone reaches here, so every wall that plans without it is the
    same.  What it makes is kept only if every tile then prints and the
    whole wall keeps every rule (:func:`_sound`), the printer's bed
    included; otherwise the wall is left as it was, and its words name the
    part tile as before.  The tiles beside the sliver each take the part of
    it on their side, as a join with one neighbour takes a sliver whole;
    ``most`` bounds only what :func:`again` grows after."""

    if grid.region is not None:
        return
    failing = [key for key in grid.cells if grid.part[key] and fails(key)]
    if not failing or any(not grid.part[key] and fails(key) for key in grid.cells):
        return
    known = _holes(grid)
    before = grid.snapshot()
    if not _move_slivers(grid, fails, failing):
        return
    try:
        left = sum(1 for key in grid.cells if fails(key))
        if grid.shape is None and left > _FEW_LEFT:
            grid.restore(before)
            return
        if left:
            again(grid, fails, most)
        if not any(fails(key) for key in grid.cells) and _sound(grid, known):
            return
    except shapely.errors.GEOSException:
        pass
    grid.restore(before)


def _move_slivers(
    grid: _Grid, fails: Any, failing: list[tuple[int, int]], corners: bool = False
) -> bool:
    """Move the corners of each failing part tile inside the wall straight out
    onto the wall's nearest edge (:func:`to_edge`), and answer whether any
    moved.  On a shape's own grid only a tile of one cell moves, in one go.
    On a grid of rectangles or bricks a tile every cell of which the wall's
    edge cuts moves too, as a part brick's two halves along the wall's top,
    and only its corners nearer the edge than four coils: a sliver gone
    leaves the one beside it along the edge thinner, and it goes in turn,
    until none is left that can.  With ``corners``, a sliver in a corner of
    the wall that its corners moved onto the nearest edge would leave a
    sliver still has them moved onto the wall's corner instead, when that
    leaves less of it."""

    users = grid.users()
    wall_corners = np.array(
        ((0.0, 0.0), (grid.wall_w, 0.0), (grid.wall_w, grid.wall_h), (0.0, grid.wall_h))
    )

    def left_on_wall(cells: frozenset[tuple[int, int]]) -> float:
        total = 0.0
        for cell in cells:
            on_wall = grid._on_wall(grid.quad(*cell))
            if len(on_wall) >= 3:
                total += _area(on_wall)
        return total

    near = math.inf if grid.shape is not None else _LEAST_ALONG_COILS * grid.job.coil_mm
    moved = False
    queue = failing
    while True:
        moved_now = False
        for key in sorted(queue, key=lambda k: (grid.area(k), k)):
            if key not in grid.cells or not fails(key):
                continue
            cells = grid.cells[key]
            if len(cells) != 1 and (
                grid.shape is not None or not all(grid.cell_part[cell] for cell in cells)
            ):
                continue
            ids = sorted({index for cell in cells for index in grid.corner_ids(*cell)})
            at = grid.corners_at(ids)
            inside = [
                index
                for index, (u, v) in zip(ids, at, strict=True)
                if 0.0 < u < grid.wall_w
                and 0.0 < v < grid.wall_h
                and min(u, v, grid.wall_w - u, grid.wall_h - v) < near
            ]
            if not inside:
                continue
            was = grid.corners_at(inside)
            out = [
                min(
                    ((u, 0.0), v),
                    ((u, grid.wall_h), grid.wall_h - v),
                    ((0.0, v), u),
                    ((grid.wall_w, v), grid.wall_w - u),
                    key=lambda one: one[1],
                )[0]
                for u, v in was
            ]
            grid.move_corners(inside, np.asarray(out, dtype=np.float64))
            if corners and left_on_wall(cells) >= _NO_AREA:
                kept = left_on_wall(cells)
                nearest = wall_corners[
                    np.argmin(
                        np.hypot(*(was[:, None, :] - wall_corners[None]).transpose(2, 0, 1)), axis=1
                    )
                ]
                grid.move_corners(inside, nearest)
                if left_on_wall(cells) >= kept - 1e-9:
                    grid.move_corners(inside, np.asarray(out, dtype=np.float64))
            # A corner moved past a neighbouring corner folds a cell over:
            # that sliver stays as it was.
            if not all(
                shapely.Polygon(grid.quad(*other)).is_valid
                for index in inside
                for other in users[index]
            ):
                grid.move_corners(inside, was)
                continue
            touched = {other for index in inside for other in users[index]}
            grid.forget(touched)
            # A whole tile whose corner moved now reaches the wall's edge: it
            # is a part tile like the others there.
            for other in touched:
                if other in grid.owner:
                    grid.cell_part[other] = True
                    grid.part[grid.owner[other]] = True
            # Every cell that lost all its clay on the wall leaves its tile.
            for other in touched:
                if other in grid.owner:
                    on_wall = grid._on_wall(grid.quad(*other))
                    if len(on_wall) < 3 or _area(on_wall) < _NO_AREA:
                        _drop_cell(grid, other)
            moved_now = True
        moved = moved or moved_now
        if (grid.shape is not None and not corners) or not moved_now:
            break
        queue = [k for k in grid.cells if grid.part[k] and fails(k)]
    if moved:
        # The tiles beside the sliver changed shape: each is built whole if
        # it stands so, else left level.
        for key in list(grid.cells):
            if not isinstance(grid.work(grid.cells[key]).standing, str):
                grid.loose.discard(key)
            elif grid.part[key] and not isinstance(grid.work(grid.cells[key], True).standing, str):
                grid.loose.add(key)
    return moved


def _drop_cell(grid: _Grid, cell: tuple[int, int]) -> None:
    """Take a cell with nothing left on the wall out of its tile; a brick
    keeps its place in its course under the key of the cell left."""

    owner = grid.owner.pop(cell)
    grid.cell_part.pop(cell, None)
    rest = grid.cells[owner] - {cell}
    if not rest:
        grid.cells.pop(owner)
        grid.part.pop(owner)
        grid.loose.discard(owner)
        grid.brick_of.pop(owner, None)
        grid.half.pop(owner, None)
    elif owner != cell:
        grid.cells[owner] = rest
    else:
        new = min(rest)
        grid.cells.pop(owner)
        grid.cells[new] = rest
        grid.part[new] = grid.part.pop(owner)
        if owner in grid.loose:
            grid.loose.discard(owner)
            grid.loose.add(new)
        if owner in grid.brick_of:
            grid.brick_of[new] = grid.brick_of.pop(owner)
        if owner in grid.half:
            grid.half[new] = grid.half.pop(owner)
        for left in rest:
            grid.owner[left] = new


def rewind(
    grid: _Grid,
    fails: Any,
    most: float,
    early: tuple,
    fresh: tuple,
    stands: Any,
    bricks: bool,
) -> None:
    """A wall still refused for its part tiles alone goes back, its slivers
    along the wall's edge go first (:func:`_move_slivers`), and the joins
    after are made again (found 2026-12-10; one part tile never stops the
    wall, requested 2026-12-08).  Joining had already taken the slivers into
    pieces no corner could be moved out of: two neighbours at once
    (:func:`last_resort`) made long strips along the wall's edge, too long for
    the printer's bed (hexagons along the wall's bottom edge joined into one
    piece 443 mm long), and one neighbour at a time made pieces whose top
    steps once a corner beside them moved.  It goes back first to ``early``,
    the grid before joining two at once, then to ``fresh``, the grid before
    any join.  What it makes is kept only if every tile then prints and the
    whole wall keeps every rule (:func:`_sound`), with no hole excused;
    otherwise the wall is left as it was.

    A wall of rectangles or bricks with more than a few tiles failing
    (``_FEW_LEFT``) is left as it is, and so is a grid gone back to that
    still has more than a few failing once its slivers have gone; from
    ``fresh`` only one tile left failing grows.  Going on brought back no
    such wall, and took a brick wall half a second more (measured
    2026-12-10 on about 500 walls)."""

    if grid.region is not None:
        return
    if not any(grid.part[key] and fails(key) for key in grid.cells):
        return
    if any(not grid.part[key] and fails(key) for key in grid.cells):
        return
    if grid.shape is None and sum(1 for key in grid.cells if fails(key)) > _FEW_LEFT:
        return
    final = grid.snapshot()
    for back in (early, fresh):
        grid.restore(back)
        try:
            failing = [key for key in grid.cells if grid.part[key] and fails(key)]
            if not failing or not _move_slivers(grid, fails, failing, corners=True):
                continue
            if sum(1 for key in grid.cells if fails(key)) > _FEW_LEFT:
                continue
            if back is fresh:
                _join_parts(grid, fails, stands, bricks=bricks, wall_h=grid.wall_h)
            last_resort(grid, [key for key in grid.cells if grid.part[key] and fails(key)], fails)
            left = sum(1 for key in grid.cells if fails(key))
            if left > (_FEW_LEFT if back is early else 1):
                continue
            if left:
                again(grid, fails, most)
            if not any(fails(key) for key in grid.cells) and _sound(grid):
                return
        except shapely.errors.GEOSException:
            pass
    grid.restore(final)


def grow(
    grid: _Grid,
    failing: list[tuple[int, int]],
    fails: Any,
    most: float,
) -> None:
    """A part tile no join of one or two neighbours lets print joins the
    neighbour it shares the longest side with, and the bigger piece is tried
    whole and then left level; again and again, until it prints, has no
    neighbour, or would cover more of the wall than ``most``, the biggest tile
    asked with its gap (requested 2026-12-08: one part tile never stops the
    wall).  A thin sliver at a corner of the wall can be too low to print with
    any two of its neighbours, where the piece it makes with one of them can
    stand with the next.  Growing on past the biggest tile asked took the
    plan from under a second to many on walls it then refused (docs/plan-
    size-fields-and-outline-shapes.md, section 5, as built after the second
    wave), and no tile under Smoothly is meant to be bigger than the tile
    asked (ruled 2026-12-09)."""

    for key in sorted(failing, key=lambda k: (grid.area(k), k)):
        while key in grid.cells and fails(key):
            lengths = {other: grid.shared(key, other) for other in grid.neighbours(key)}
            choices = sorted(
                (other for other in lengths if lengths[other] >= 1e-6),
                key=lambda other: (-lengths[other], other),
            )
            if not choices or grid.area(key) + grid.area(choices[0]) > most + 1e-9:
                break
            into = choices[0]
            grid.join(key, into)
            key = into
            if not isinstance(grid.work(grid.cells[key]).standing, str):
                grid.loose.discard(key)
            elif not isinstance(grid.work(grid.cells[key], True).standing, str):
                grid.loose.add(key)


def _names(grid: _Grid, own: bool = True) -> dict[tuple[int, int], str]:
    """Each tile's name, by the grid's row and column, the lowest and leftmost
    holding a tile 1.  A brick is named by its course and how many bricks
    along it is, and a brick built as its halves names each half after the
    brick, -1 the left and -2 the right (requested 2026-12-08).  Inside an
    outline a cell's other piece is named after its cell, with a number on
    its end.  ``own`` gives each tile a name no other has, as the potter
    sees them; without it two bricks the grid gives one place share it."""

    keys = sorted(grid.cells)
    places = {key: grid.brick_of[key] if grid.bricks else key for key in keys}
    pieces_no: dict[tuple[int, int], int] = {}
    if grid.region is not None:
        along = _SPLIT // 2 if grid.bricks else _SPLIT
        for key in keys:
            number = (key[0] + _SPLIT // 2) // _SPLIT
            if number:
                pieces_no[key] = number
                places[key] = (places[key][0] - along * number, places[key][1])
    low_j = min(j for _i, j in keys)
    low_i = min(i for i, _j in places.values())
    high = max(max(j for _i, j in keys) - low_j, max(i for i, _j in places.values()) - low_i)
    digits = max(2, len(str(high + 1)))
    named = {}
    for key in keys:
        half = f"-{grid.half[key]}" if key in grid.half else ""
        named[key] = (
            f"r{key[1] - low_j + 1:0{digits}d}c{places[key][0] - low_i + 1:0{digits}d}{half}"
        )
    if pieces_no:
        # A second piece of a tile the outline cut in two has its name with
        # a dash and a number on its end, -2, as an outline's cut names it;
        # the next number where a brick's halves have that name.  On a brick
        # wall -1 and -2 name a brick's halves, so a second piece starts at
        # -3: the sheet read a brick's second piece, -2, as its right half
        # (found 2026-12-09).
        taken = {named[key] for key in keys if key not in pieces_no}
        for key in sorted(pieces_no):
            number = pieces_no[key] + (2 if grid.bricks else 1)
            while f"{named[key]}-{number}" in taken:
                number += 1
            named[key] = f"{named[key]}-{number}"
            taken.add(named[key])
    # Two bricks can take one brick's place in a course: a course laid again
    # brick under brick with the next (:meth:`_Grid.course_like`) pairs its
    # cells afresh, while a brick already joined into the course beside keeps
    # the place it had.  A tile's name is how the potter finds it on the sheet
    # and the name of its files, so no two tiles share one: the later tile
    # gets a dash and a number, as a second piece in an outline does (found
    # 2026-12-10: level and leaning bricks with the point near the wall's
    # side planned with two tiles of one name, and saving them wrote one
    # tile's files over the other's).
    if not own:
        return named
    first: set[str] = set()
    taken = set(named.values())
    for key in keys:
        if named[key] not in first:
            first.add(named[key])
            continue
        number = 3 if grid.bricks else 2
        while f"{named[key]}-{number}" in taken:
            number += 1
        named[key] = f"{named[key]}-{number}"
        taken.add(named[key])
    return named


def _holes(grid: _Grid) -> Any:
    """What of the wall no tile covers, with the gap round each tile: each
    tile's outline as built, grown by half a gap and what making a side
    straight moves (``_BEND_LAYERS``)."""

    bend = _BEND_LAYERS * grid.job.layer_mm
    shapes = [
        shapely.Polygon(done.outline).buffer(
            grid.joint / 2.0 + bend / 2.0 + 0.01, join_style="mitre", mitre_limit=1e3
        )
        for key in sorted(grid.cells)
        if (done := grid.work(grid.cells[key], key in grid.loose)).outline is not None
    ]
    return shapely.box(0.0, 0.0, grid.wall_w, grid.wall_h).difference(shapely.union_all(shapes))


def _sound(grid: _Grid, known: Any = None) -> bool:
    """Whether every tile of the grid keeps every rule a wall of tiles that
    change size smoothly keeps: each stands on one of its own straight edges
    with exactly that edge on the bed, within the printer's bed along and up,
    every layer it prints wider than a coil (:func:`_pinched`, so the tile
    maker can make it); a piece left level whose whole stands leaves out no
    more than a whole
    tile's top may; the tiles lie on the wall without overlapping, the gap
    between any two is the gap less what making a side straight moves
    (``_BEND_LAYERS``), and with that gap round each they leave no hole; and
    every tile has a name of its own.  ``known`` is what the wall left
    uncovered before the change being judged (:func:`_holes`): a hole within
    it is not the change's."""

    from clayline.profiles import load_profile

    job, joint = grid.job, grid.joint
    bounds = load_profile(job.profile).work_bounds
    bed = bounds.max_x - bounds.min_x - rt.BED_MARGIN_MM
    least = _LEAST_ALONG_COILS * job.coil_mm
    room = max(joint / 2.0, job.coil_mm / 4.0)
    shapes = []
    for key in sorted(grid.cells):
        done = grid.work(grid.cells[key], key in grid.loose)
        standing = done.standing
        if isinstance(standing, str) or done.outline is None:
            return False
        shape = shapely.Polygon(done.outline)
        if not (shape.is_valid and shape.exterior.is_ccw):
            return False
        # Within the printer's bed, along the layers and up: the bed's own
        # length bounds the height too, as for every tile the rules check.
        if standing.length > bed + 1e-6 or standing.rise > bed + 1e-6:
            return False
        printed, _start, _bed = in_print(done.outline, standing.angle)
        if int(np.count_nonzero(printed[:, 1] < 1e-6)) != 2:
            return False
        if _pinched(printed, standing.rise, job.coil_mm):
            return False
        if key in grid.loose:
            convex = shape.convex_hull.area <= shape.area * (1.0 + 1e-9)
            whole = stand(done.outline, job, joint, bent=not convex)
            if not isinstance(whole, str) and standing.lost > standing.length * room / least + 1e-9:
                return False
        shapes.append(shape)
    every = shapely.union_all(shapes)
    if abs(sum(shape.area for shape in shapes) - every.area) > 1e-9 * every.area:
        return False
    wall = shapely.box(0.0, 0.0, grid.wall_w, grid.wall_h)
    if every.difference(wall.buffer(1e-6, join_style="mitre")).area >= 1e-6:
        return False
    bend = _BEND_LAYERS * job.layer_mm
    grown = shapely.union_all(
        [
            shape.buffer(joint / 2.0 + bend / 2.0 + 0.01, join_style="mitre", mitre_limit=1e3)
            for shape in shapes
        ]
    )
    holes = wall.difference(grown)
    if known is not None:
        # Holes the wall had before, which the change asked about left as
        # they were, are not the change's (found 2026-12-09: a hair of a
        # hole where a joint meets the wall's edge, on walls that plan).
        holes = holes.difference(known.buffer(_HAIR, join_style="mitre"))
    if holes.area >= 1e-3:
        return False
    tree = shapely.STRtree(shapes)
    for index, shape in enumerate(shapes):
        for other in tree.query(shape.buffer(joint)):
            if other > index and shape.distance(shapes[other]) < joint - bend - 0.01:
                return False
    # Every tile has a name of its own.  Two bricks the grid gives one
    # brick's place are judged by the names that place gives, as before the
    # names the potter sees were made unique, so every wall decided before is
    # decided the same; plan_smooth asks again, with the names the potter
    # sees, only for a wall still refused (found 2026-12-10).
    named = _names(grid, own=grid.own_names)
    if len(set(named.values())) == len(named):
        return True
    grid.shared_place = True
    return False


def _pinched(printed: np.ndarray, kept: float, coil: float) -> bool:
    """Whether a layer of a tile as it prints, up to the last layer kept, is
    no wider than a coil: the tile maker lays each layer's coil from one end
    to the other, and a layer that narrow has no room for it, so the tile
    can't be made (shaped_tiles.build_piece).  A piece grown of slivers along
    the wall's edge can pinch that narrow part way up while its bed and top
    are wide (found checking the second go, 2026-12-09).  Between two
    corners' heights each end of a layer runs straight, so the narrowest
    layer is at a corner's height or just inside a stretch's end."""

    heights = np.unique(np.concatenate((printed[:, 1], [0.0, kept])))
    heights = heights[heights <= kept + 1e-9]
    inset = 1e-6 * np.diff(heights)
    levels = np.concatenate((heights, heights[:-1] + inset, heights[1:] - inset))
    try:
        low, high = st.chords(printed, levels)
    except ValueError:
        return True
    return bool((high - low <= coil + 1e-6).any())


def _finish(
    grid: _Grid,
    fails: Any,
    most: float,
    early: tuple,
    fresh: tuple,
    stands: Any,
    bricks: bool,
    too_big: Any,
) -> None:
    """The goes a wall's part tiles still failing get after their joins:
    grown again, their slivers moved onto the wall's edge, and on a plain
    wall a way back to before the joins."""

    again(grid, fails, most)
    # A sliver the wall's edge cuts off a cell's tip, still failing, goes:
    # its corners inside the wall move onto the edge (found 2026-12-09).
    to_edge(grid, fails, most)
    # Inside an outline a part tile that still fails is left out and the wall
    # plans; a plain wall still refused for its part tiles alone goes back.
    if grid.region is not None:
        return
    rewind(grid, fails, most, early, fresh, stands, bricks)
    # Joined two neighbours at a time, a row of slivers along the wall's edge
    # can become one strip that stands, but longer or taller than the printer
    # can make, and the wall was refused for that one part tile (found
    # 2026-12-10: hexagons on a 900 x 300 wall, the point by its side, joined
    # the tips along the wall's bottom edge into one piece printing 804 mm
    # tall).  Such a part tile goes back like one that can't print.  Only a
    # wall the printer's size refuses reaches here, so every wall that plans
    # without it is the same.
    if any(too_big(key) for key in grid.cells):
        rewind(grid, lambda key: fails(key) or too_big(key), most, early, fresh, stands, bricks)


def _too_big_for_printer(grid: _Grid) -> Any:
    """Whether a part tile, standing as it prints, is longer than the
    printer's bed or taller than it can reach: the sizes the wall is refused
    for (relief_tiles.plan_wall), so a wall with none such plans as before."""

    from clayline.profiles import load_profile

    bounds = load_profile(grid.job.profile).work_bounds
    bed = bounds.max_x - bounds.min_x - rt.BED_MARGIN_MM

    def too_big(key: tuple[int, int]) -> bool:
        if not grid.part[key]:
            return False
        standing = grid.work(grid.cells[key], key in grid.loose).standing
        if isinstance(standing, str):
            return False
        return standing.length > bed + 1e-6 or standing.rise > bounds.max_z + 1e-6

    return too_big


def _join_parts(grid: _Grid, fails: Any, stands: Any, *, bricks: bool, wall_h: float) -> None:
    """Join each part tile that can't print into its neighbours, and on a
    wall of bricks build a brick that can't print as its halves: the joins
    every wall makes before :func:`last_resort`."""

    if bricks:
        # A brick that can't print whole, whose two halves each can, is
        # built as its halves (requested 2026-12-08): one brick never stops
        # the wall.
        for key in sorted(grid.cells):
            members = grid.cells.get(key)
            if members is None or len(members) < 2 or not fails(key):
                continue
            if all(stands(frozenset({cell})) for cell in members):
                grid.split(key)

    # A part tile that fails joins the neighbour it shares its longest side
    # with, the next longest if that one fails too, and is checked again; the
    # smallest first, as the most likely sliver (plan, section 9.3).  A tile
    # made by joining never joins again.  Where no join lets it keep every
    # rule, the straight edge of the wall has set a top the gap can't hide:
    # its short top layers are left out as they must be, from the tile or the
    # join that leaves out least, and the potter is told how much.
    settle(grid, [key for key in grid.cells if grid.part[key] and fails(key)], fails)
    if bricks:
        # A part brick the wall's top or bottom edge cuts that still can't
        # print reaches under two bricks of the course next to it inward:
        # its course is laid brick under brick with that one, and joined
        # again, the courses nearest the point first.
        def cut_off(key: tuple[int, int]) -> bool:
            below = key[1] < 0
            for cell in grid.cells[key]:
                v = grid.quad(*cell)[:, 1]
                if (below and v.min() < -1e-9) or (not below and v.max() > wall_h + 1e-9):
                    return True
            return False

        courses = {cell[1] for cell in grid.owner}
        ordered = sorted((j for j in courses if j < 0), reverse=True)
        ordered += sorted(j for j in courses if j > 0)
        for j in ordered:
            beside = j + 1 if j < 0 else j - 1
            stuck = [
                k for k in grid.cells if k[1] == j and grid.part[k] and fails(k) and cut_off(k)
            ]
            if not stuck or beside not in courses:
                continue
            grid.course_like(j, beside)
            settle(
                grid,
                [k for k in grid.cells if k[1] == j and grid.part[k] and fails(k)],
                fails,
            )
        # Any brick still failing is built as its halves, which join or are
        # left short as part tiles are.
        for key in [k for k in sorted(grid.cells) if len(grid.cells[k]) > 1 and fails(k)]:
            if key in grid.brick_of and key not in grid.half:
                grid.split(key)
        settle(grid, [key for key in grid.cells if grid.part[key] and fails(key)], fails)


def plan_smooth(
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
    """The tiles of a wall whose sizes change smoothly, with what stops them.
    ``outline``, the region of the wall's outline, cuts the pushed tiles
    instead of the wall's rectangle (requested 2026-12-08; docs/plan-size-
    fields-and-outline-shapes.md, section 6): a part tile it cuts joins, or
    leaves its top level, as one the wall's edge cuts does, and one that can't
    print even so is left out and named, as an outline leaves one."""

    many = size_fields.many(job)
    if many:
        size_fields.check(job, wall_w, wall_h)
    else:
        point = job.grow_point
        if point is None or len(point) != 3 or not all(math.isfinite(float(v)) for v in point):
            raise ValueError(
                "A wall whose tiles change size smoothly needs its point and its Reach."
            )
        if not (0.0 <= point[0] <= 1.0 and 0.0 <= point[1] <= 1.0):
            raise ValueError("The point must be on the wall.")
        if not point[2] > 0.0:
            raise ValueError("The point's Reach must be more than zero.")
    # What changes the push, in the potter's words: places or one point, and
    # their Reach, as the page calls it (requested 2026-12-08).
    near = "near the places" if many else "near the point"
    further = "Make the Reach longer"
    tile_w, tile_h = pitch_u - joint, pitch_v - joint
    whole = (tile_w, tile_h)
    upright = job.stand_on in ("bottom", "top")
    biggest = (tile_w, tile_h) if upright else (tile_h, tile_w)
    smallest = smallest_printed(job, tile_w, grow)
    coil = job.coil_mm
    problems: list[str] = []
    # Level bricks are laid here too (requested 2026-12-07) and said as
    # bricks; the page offers them since a failing brick is built as its
    # halves or joined (requested 2026-12-08; plan, section 5).
    bricks = job.shape == "brick"
    one, kinds = ("brick", "bricks") if bricks else ("tile", "tiles")
    # Triangles and tall diamonds have flat backs, as a wall of them all the
    # same has: their slanted sides, or layers across the wall, leave no
    # groove room (requested 2026-12-08: Smoothly on every shape that can).
    flat_only = (
        job.shape == "triangle"
        or (job.shape == "diamond" and job.diamond_kind == "tall")
        or (bricks and job.brick_kind == "leaning")
    )
    problems.extend(_shape_refusals(job))

    def stopped() -> st.ShapedPlan:
        return st.ShapedPlan((), tuple(problems), (), biggest[0], biggest[1], whole, flat_only)

    if not (math.isfinite(smallest) and smallest > 0.0):
        raise ValueError("The smallest tile must be more than zero.")
    if smallest > tile_w + 1e-9:
        problems.append(
            f"The smallest {one} is {rt._over(smallest / grow)} mm, bigger than the biggest, "
            f"{rt._short(tile_w / grow)} mm. Make the smallest {one} smaller, or use fewer "
            "tiles across."
        )
    elif smallest < _LEAST_ALONG_COILS * coil - 1e-9:
        problems.append(
            f"The smallest {one} would be {rt._short(smallest / grow)} mm, too small to print "
            f"with a {coil:g} mm coil. Make the smallest {one} at least "
            f"{rt._least(_LEAST_ALONG_COILS * coil / grow)} mm."
        )
    if problems:
        return stopped()

    f = field(
        job,
        wall_w=wall_w,
        wall_h=wall_h,
        pitch_u=pitch_u,
        pitch_v=pitch_v,
        joint=joint,
        grow=grow,
    )
    if not f.landed:
        problems.append(
            "Together these places push the tiles too far for each to stay where it is. "
            "Use fewer places, shorter Reaches or a bigger smallest tile, or In steps."
        )
        return stopped()
    shape = None
    if job.shape in LATTICE_SHAPES:
        found = lattice(
            job,
            f,
            wall_w=wall_w,
            wall_h=wall_h,
            pitch_v=pitch_v,
            joint=joint,
            grow=grow,
        )
        if isinstance(found, str):
            problems.append(found)
            return stopped()
        shape = found
    lean = 0.0
    if bricks and job.brick_kind == "leaning":
        lean = math.tan(math.radians(st.lean_of(job)))
    grid = _Grid(
        f, wall_w, wall_h, job, joint, bricks=bricks, shape=shape, lean=lean, region=outline
    )
    if len(grid.cells) > MOST_TILES:
        problems.append(
            f"This wall would have {len(grid.cells):,} {kinds}, at most {MOST_TILES:,}. "
            f"Make the smallest {one} bigger, or use fewer tiles across."
        )
        return stopped()
    if grid.folded:
        problems.append(
            f"These {kinds} change size too quickly {near}. {further}, or make the smallest "
            f"{one} bigger."
        )
        return stopped()

    def fails(key: tuple[int, int]) -> bool:
        return isinstance(grid.work(grid.cells[key], key in grid.loose).standing, str)

    def stands(cells: frozenset[tuple[int, int]]) -> bool:
        return not isinstance(grid.work(cells).standing, str)

    fresh = grid.snapshot()
    _join_parts(grid, fails, stands, bricks=bricks, wall_h=wall_h)

    # A part tile that still can't print, joined with one neighbour or left
    # level, joins two of its neighbours at once (requested 2026-12-08: one
    # tile never stops the wall).  Only a wall that would be refused reaches
    # here, so every wall that plans without it is the same.  Rectangles too:
    # level tops left some rectangle walls that planned before refused, and
    # this brings most of them back (docs/plan-size-fields-and-outline-shapes.md,
    # section 5, as built).
    early = grid.snapshot()
    last_resort(grid, [key for key in grid.cells if grid.part[key] and fails(key)], fails)
    # Part tiles still failing get another go, kept only if the whole wall
    # then keeps every rule (requested 2026-12-08: one part tile never stops
    # the wall).  A piece grown for one covers no more of the wall than the
    # biggest tile asked, with its gap: for a shape of its own cells, the
    # smallest cell made as many times bigger across as the biggest tile is.
    most = pitch_u * pitch_v if shape is None else _area(shape.corners[0]) * f.big**2
    joined = grid.snapshot()
    too_big = _too_big_for_printer(grid)
    _finish(grid, fails, most, early, fresh, stands, bricks, too_big)
    if (
        outline is None
        and grid.shared_place
        and any(fails(key) or too_big(key) for key in grid.cells)
    ):
        # A plain wall turned down only because two bricks had one brick's
        # place, which names them alike, and so still refused, goes again
        # from its joins with the names the potter sees, each its own (found
        # 2026-12-10: level bricks with the point near the wall's side were
        # refused for a part brick that way).  Only a wall still refused
        # reaches here, so every wall that plans without it is the same.
        refused = grid.snapshot()
        grid.restore(joined)
        grid.own_names = True
        _finish(grid, fails, most, early, fresh, stands, bricks, too_big)
        if any(fails(key) or too_big(key) for key in grid.cells):
            grid.restore(refused)

    # Named by the grid's row and column, the lowest and leftmost holding a
    # tile 1: a row of thin part tiles all joined into the row above leaves
    # no tile of its own, and the rows are counted from the first that does.
    # A brick is named by its course and how many bricks along it is.
    keys = sorted(grid.cells)
    low_j = min(j for _i, j in keys)
    name_of = _names(grid).__getitem__

    whys: dict[str, list[tuple[int, int]]] = {}
    standings: dict[tuple[int, int], tuple[np.ndarray, Standing]] = {}
    for key in keys:
        done = grid.work(grid.cells[key], key in grid.loose)
        if isinstance(done.standing, str):
            whys.setdefault(done.standing, []).append(key)
        else:
            assert done.outline is not None
            standings[key] = (done.outline, done.standing)

    def at_edge(key: tuple[int, int]) -> bool:
        # A brick built as its halves inside the wall is a part tile but not
        # at the wall's edge: it failed as the brick did, and is told so
        # (found 2026-12-10, leaning bricks named a half in the middle of the
        # wall as a part brick at the wall's edge).
        cells = grid.cells[key]
        if any(grid.cell_part[cell] for cell in cells):
            return True
        return key in grid.brick_of and key not in grid.half and len(cells) == 1

    whole_whys = {
        why
        for why, found in whys.items()
        if any(not grid.part[k] or (outline is None and not at_edge(k)) for k in found)
    }
    failing_parts = sorted(k for found in whys.values() for k in found if grid.part[k])
    if (
        job.shape == "diamond"
        and job.diamond_kind == "tall"
        and whole_whys & {"flat", "low", "pieces"} == {"flat"}
    ):
        # A tall diamond stands on the flat at its point, which stays as
        # typed while the tile changes size; the push can leave it a hair
        # under four coils, and a wider flat, not a bigger smallest tile,
        # brings it back (found checking Smoothly on more shapes, 2026-12-08).
        problems.append(
            f"Once the {kinds} change size, the flat at some of their points is narrower "
            f"than a {coil:g} mm coil can stand on. Make Flat at the points wider."
        )
    elif whole_whys & {"flat", "low", "pieces"}:
        problems.append(
            f"The smallest {kinds} would be too small to print with a {coil:g} mm coil. "
            f"Make the smallest {one} bigger."
        )
    elif whole_whys:
        problems.append(
            f"These {kinds} change size too quickly {near}. {further}, or make the smallest "
            f"{one} bigger."
        )
    elif failing_parts and outline is None:
        problems.append(
            f"The part {one} {name_of(failing_parts[0])} at the wall's edge can't print. "
            f"Move the {'places' if many else 'point'}, or make the smallest {one} bigger."
        )
    warnings: list[str] = []
    left_out: list[str] = []
    if failing_parts and outline is not None and not problems:
        # Inside an outline a part tile it cuts that can't print, even
        # joined or with its top left level, is left out and named, as an
        # outline's cut leaves one (requested 2026-12-08).
        from clayline import wall_outlines as wo

        small = []
        for key in failing_parts:
            left_out.append(name_of(key))
            shape = shapely.union_all(
                [shapely.Polygon(grid.piece[cell]) for cell in grid.cells[key]]
            )
            if wo._too_small(shape, job):
                small.append(left_out[-1])
        said = []
        lying = [name for name in left_out if name not in small]
        for listed, why in ((small, "small"), (lying, "side")):
            if not listed:
                continue
            several = len(listed) > 1
            it, them = ("they", "them") if several else ("it", "it")
            what = (
                f"{'are' if several else 'is'} too small to print"
                if why == "small"
                else f"{'have' if several else 'has'} no side {it} can stand on to print"
            )
            said.append(
                f"The {'part ' + kinds if several else 'part ' + one} {wo._named_list(listed)} "
                f"at the outline {what}, even joined to a {one} beside {them}, so {it} "
                f"{'are' if several else 'is'} left out."
            )
        if said:
            warnings.append(rt.WallNotice(" ".join(said), "omitted"))
        if not standings:
            problems.append(
                f"No {one} inside the outline has a side it can stand on to print. Make the "
                f"smallest {one} bigger."
            )
    short = [standings[key][1].lost for key in grid.loose if key in standings]
    room = max(joint / 2.0, coil / 4.0)
    if any(lost > room + 1e-9 for lost in short):
        count = sum(1 for lost in short if lost > room + 1e-9)
        # Inside an outline its curve cuts part tiles at a slant wherever the
        # point is: moving it kept none whole on the oval, a drawn outline and
        # a wall in two parts, and nothing else asked did on every wall
        # (measured 2026-12-09), so the line says how short and stops there.
        remedy = (
            ""
            if outline is not None
            else f" Moving the {'places' if many else 'point'} keeps them whole."
        )
        warnings.append(
            rt.WallNotice(
                ("The outline" if outline is not None else "The wall's straight edge")
                + f" cuts {count:,} part "
                + (one if count == 1 else kinds)
                + " at a slant their layers can't follow, so their tops are left level: each "
                f"is up to {max(short) / grow:.1f} mm short at one corner.{remedy}",
                "corner",
            )
        )
    level = level_tops_said(
        [standing.lost for _o, standing in standings.values()], grow, one, kinds
    )
    if level is not None:
        warnings.append(rt.WallNotice(level, "level"))
    reach = st.lean_reach(job)
    if (
        bricks
        and job.brick_kind == "leaning"
        and abs(st.lean_of(job)) > st.lean_limits(job)[0] + 1e-9
    ):
        # Leaning bricks past the lean free of any warning soften the relief
        # whatever the sizes do: the lean is what to change, as a wall of
        # them all the same says (Smoothly on leaning bricks, 2026-12-08).
        warnings.append(
            "These bricks lean far enough that the relief near their slanted ends is "
            "softened as they print. A smaller lean keeps more of it."
        )
    elif any(standing.step > st._FREE_SHARE * reach + 1e-9 for _o, standing in standings.values()):
        # The fall-off is called Reach on the page, a dot's as well as a
        # place's (requested 2026-12-08; plan, section 11).
        warnings.append(
            f"Some {kinds}' sides lean far enough that the relief near them is softened as "
            "they print. A longer Reach keeps more of it."
        )
    tiles: list[rt.Tile] = []
    if not problems:
        rows: dict[int, list[tuple[int, int]]] = {}
        for key in standings:
            rows.setdefault(key[1], []).append(key)
        for j in sorted(rows):
            for column, key in enumerate(sorted(rows[j])):
                outline, standing = standings[key]
                tiles.append(
                    rt.Tile(
                        name_of(key),
                        j - low_j,
                        column,
                        tuple((float(u), float(v)) for u, v in outline),
                        standing.edge,
                        grid.part[key],
                        0,
                        angle=standing.angle,
                    )
                )
    length = max((s.length for _o, s in standings.values()), default=biggest[0])
    rise = max((s.rise for _o, s in standings.values()), default=biggest[1])
    return st.ShapedPlan(
        tiles=tuple(tiles),
        problems=tuple(problems),
        warnings=tuple(warnings),
        length=length,
        rise=rise,
        whole=whole,
        flat_only=flat_only,
        left_out=tuple(left_out),
    )


def _shape_refusals(job: rt.TileJob) -> list[str]:
    """What stops a wall of a shape whatever its sizes: the edges it prints
    standing on and the hangers its back takes, said as a wall of the shape
    all the same says them."""

    from clayline.six_sided_tiles import DIAMOND_EDGES, HEXAGON_EDGES
    from clayline.wide_diamonds import WIDE_DIAMOND_EDGES

    found = []
    if job.shape == "brick" and job.brick_kind == "leaning":
        lean = st.lean_of(job)
        if not (math.isfinite(lean) and abs(lean) < 89.0):
            raise ValueError("A lean must be less than 89 degrees from upright.")
        if job.stand_on not in ("bottom", "top"):
            found.append(
                "Leaning bricks print standing on a long side. Stand them on their bottom or "
                "top edge."
            )
        if job.design in rt.HANGERS:
            found.append(
                "Leaning bricks have flat backs: their slanted ends leave no room for a "
                f"{job.design}. Choose the flat tile."
            )
        # A lean past what a layer can step stops the wall whatever its sizes,
        # said as a wall of leaning bricks all the same says it: the reason is
        # the lean, not how quickly sizes change (2026-12-08).
        if abs(lean) > st.lean_limits(job)[1] + 1e-9:
            found.append("These bricks lean too far to print. Make the lean smaller.")
    if job.shape == "hexagon" and job.stand_on not in HEXAGON_EDGES:
        found.append(
            "Hexagons print standing on an upright side. Stand them on their left or right edge."
        )
    if job.shape == "diamond":
        if job.diamond_kind not in rt.DIAMOND_KINDS:
            kinds = ", ".join(rt.DIAMOND_KINDS)
            raise ValueError(f"unknown kind of diamond {job.diamond_kind!r}; use one of {kinds}")
        wide = job.diamond_kind == "wide"
        if job.stand_on not in (WIDE_DIAMOND_EDGES if wide else DIAMOND_EDGES):
            found.append(
                "Wide diamonds print standing on a flat. Stand them on their left or right edge."
                if wide
                else "Diamonds print standing on a flat. Stand them on their bottom or top edge."
            )
        if not wide and job.design in rt.HANGERS:
            found.append(
                "Tall diamonds print in layers that run across the wall, so a groove along "
                f"the back would have no clay under it. Wide diamonds can hang on a rail; "
                f"choose Wide for a {job.design}, or the flat tile."
            )
    if job.shape == "triangle":
        if job.design in rt.HANGERS:
            found.append(
                "Triangles have flat backs: their slanted sides leave no room for a "
                f"{job.design}. Choose the flat tile."
            )
        if job.columns < 2:
            found.append("A wall of triangles needs at least 2 across. Use more tiles across.")
    return found


def level_tops_said(
    lost: list[float], grow: float, one: str = "tile", many: str = "tiles"
) -> str | None:
    """What a wall says of the layers its sloping tops leave out (requested
    2026-12-08): how many tiles lose any, and the most at one corner, fired;
    None when none does.  ``lost`` is each tile's, printed."""

    found = [value for value in lost if value > _HAIR]
    if not found:
        return None
    count = len(found)
    return (
        "Smoothly leaves the layers a sloping top would cut out, so the gap above "
        f"{count:,} {one if count == 1 else many} is up to {max(found) / grow:.1f} mm "
        "wider at one corner."
    )


def level_tops(plan: rt.WallPlan) -> list[float]:
    """Each tile's height left out at its sloping top, printed: what its outline
    stands to less what it prints (:func:`level_top`)."""

    from clayline.shaped_tiles import printed_rise, tile_print_size

    return [tile_print_size(tile)[1] - printed_rise(plan, tile) for tile in plan.tiles]


def smooth_facts(plan: rt.WallPlan) -> dict[str, Any]:
    """What a wall of tiles that change size smoothly says beside the facts every
    wall has (requested 2026-12-07), fired.  Sizes are each tile as it stands
    to print, along its layers then up; the biggest and smallest are of the
    whole tiles, by their area, and of the part tiles only on a wall of
    nothing else.  ``layers`` is the tallest tile's."""

    from clayline.shaped_tiles import printed_rise, tile_print_size

    job = plan.job
    if plan.smooth_smallest_mm is not None:
        job = replace(job, smallest_mm=plan.smooth_smallest_mm)
    facts: dict[str, Any] = {
        "tile_sizes": job.tile_sizes,
        "grow_point": [float(value) for value in job.grow_point or ()],
        # The width the potter typed, the resolved width and the coil limit.
        "smallest_asked": plan.job.smallest_mm,
        "smallest_fired": plan.fired(smallest_printed(job, plan.tile_w, plan.grow)),
        "smallest_least_fired": plan.fired(_LEAST_ALONG_COILS * job.coil_mm),
        "parts": sum(1 for tile in plan.tiles if tile.part),
    }
    lost = [mm for mm in level_tops(plan) if mm > _HAIR]
    if lost:
        facts["level_tops"] = {"count": len(lost), "gap_fired": plan.fired(max(lost))}
    if job.shape in LATTICE_SHAPES:
        # The grid of the shape's own cells at the smallest size, fired, about
        # the point: the push alone moves it while the point or the reach is
        # dragged, so the page draws the tiles from it (requested 2026-12-08).
        f = field(
            job,
            wall_w=plan.wall_w,
            wall_h=plan.wall_h,
            pitch_u=plan.pitch_u,
            pitch_v=plan.pitch_v,
            joint=plan.joint,
            grow=plan.grow,
        )
        found = lattice(
            job,
            f,
            wall_w=plan.wall_w,
            wall_h=plan.wall_h,
            pitch_v=plan.pitch_v,
            joint=plan.joint,
            grow=plan.grow,
        )
        if not isinstance(found, str):
            facts["smooth_grid"] = {
                "across": plan.fired(found.across),
                "up": plan.fired(found.up),
                "shifted": found.shifted,
                "corners": [
                    [[plan.fired(float(u)), plan.fired(float(v))] for u, v in corners]
                    for corners in found.corners
                ],
            }
    if not plan.tiles:
        return facts
    whole = [tile for tile in plan.tiles if not tile.part] or list(plan.tiles)
    sizes = [tile_print_size(tile) for tile in whole]
    by_area = sorted(range(len(whole)), key=lambda index: sizes[index][0] * sizes[index][1])
    for key, index in (
        ("smallest_on_wall", by_area[0]),
        ("biggest_on_wall", by_area[-1]),
    ):
        length, rise = sizes[index]
        facts[key] = {
            "tile": whole[index].name,
            "size_fired": [plan.fired(length), plan.fired(rise)],
        }
    tallest = max(printed_rise(plan, tile) for tile in plan.tiles)
    facts["layers"] = max(1, round(tallest / job.layer_mm))
    return facts


__all__ = [
    "Field",
    "Standing",
    "edge_name",
    "field",
    "in_print",
    "level_top",
    "level_tops",
    "level_tops_said",
    "plan_smooth",
    "size_at",
    "smallest_printed",
    "smooth_facts",
    "stand",
    "top_cut",
    "turn_angle",
    "warp",
]
