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
from dataclasses import dataclass
from typing import Any

import numpy as np
import shapely

from clayline import relief_tiles as rt
from clayline import shaped_tiles as st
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
# The most part tiles joined on one wall before giving up.
_MOST_JOINS = 10_000
# The edges a tile can stand on, each with the one opposite it.
_OPPOSITE = {"left": "right", "right": "left", "bottom": "top", "top": "bottom"}


@dataclass(frozen=True)
class Field:
    """The push: the point, how much bigger the biggest tile is, and how far it reaches."""

    px: float
    py: float
    big: float  # M: the biggest pitch over the smallest
    reach: float  # F, measured on the grid of the smallest tiles
    pitch_u: float  # the smallest tile and its gap, across and up
    pitch_v: float

    @property
    def ring(self) -> float:
        """Where the ring sits on the wall: where the field ends, pushed."""

        return self.reach * (self.big + 1.0) / 2.0


def smallest_printed(job: rt.TileJob, tile_w: float, grow: float) -> float:
    """The smallest tile's width on the wall, printed: as typed, or half the biggest."""

    if job.smallest_mm is None:
        return tile_w / 2.0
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


def warp(f: Field, u: np.ndarray, v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Where points of the grid of the smallest tiles land on the wall."""

    du = np.asarray(u, dtype=np.float64) - f.px
    dv = np.asarray(v, dtype=np.float64) - f.py
    r = np.hypot(du, dv)
    t = np.minimum(r / f.reach, 1.0)
    pushed = t - t**3 + t**4 / 2.0
    with np.errstate(divide="ignore", invalid="ignore"):
        # At the point itself the size is the biggest: rho / r tends to M.
        scale = np.where(r > 0.0, 1.0 + (f.big - 1.0) * f.reach * pushed / r, f.big)
    return f.px + scale * du, f.py + scale * dv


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
) -> Standing | str:
    """The edge a tile stands on to print, the potter's side first, then the
    opposite one, then the other two, each side's longest edge first; or why
    it can stand on none of them.  ``outline`` is the tile on the wall,
    counter-clockwise; ``bent`` says it may not be quite convex, so each layer
    is checked to cut it once.

    ``loose`` is for a part tile whose shape the wall's straight edge sets:
    the layers at its top shorter than four coils are left out however tall
    they are, and of the edges it can stand on, the one leaving out least is
    taken."""

    coil, layer = job.coil_mm, job.layer_mm
    least = _LEAST_ALONG_COILS * coil
    reach = st.lean_reach(job)
    # What may be left out at the top: within the gap's own half, or a
    # quarter of a coil where there is little or no gap (plan, section 9.3).
    room = max(joint / 2.0, coil / 4.0)
    ends = np.roll(outline, -1, axis=0)
    runs = ends - outline
    lengths = np.hypot(runs[:, 0], runs[:, 1])
    order = [job.stand_on, _OPPOSITE[job.stand_on]] + [
        edge for edge in rt.EDGES if edge not in (job.stand_on, _OPPOSITE[job.stand_on])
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
            kept = top_cut(printed, least)
            if kept < _LEAST_RISE_LAYERS * layer - 1e-9:
                why = "low" if kept > 0.0 else "flat"
            elif rise - kept > room + 1e-9 and not loose:
                why = "top"
        step = 0.0
        if why is None:
            # The print turns the tile over, so its outline runs the other way.
            area = float(np.sum(printed[:, 0] * np.roll(printed[:, 1], -1)))
            area -= float(np.sum(np.roll(printed[:, 0], -1) * printed[:, 1]))
            sense = 1.0 if area > 0.0 else -1.0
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


def _straight(points: np.ndarray, most: float) -> np.ndarray:
    """A joined tile's outline with each side that bends by less than ``most``
    where the grid's line kinks made straight, so the tile can stand on it."""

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
        least = int(np.argmin(off))
        if off[least] > most:
            break
        points = np.delete(points, least, axis=0)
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
    ):
        self.wall_w, self.wall_h, self.job, self.joint = wall_w, wall_h, job, joint
        # Level bricks are laid on a grid of half bricks, a cell's side through
        # the point, so the brick the point is on is centred on it; every
        # other course is half a brick along (requested 2026-12-07).
        self.bricks = bricks
        across = f.pitch_u / 2.0 if bricks else f.pitch_u
        shift = 0.0 if bricks else 0.5
        self.first_i = math.floor((0.0 - f.px) / across - shift) - 1
        self.last_i = math.ceil((wall_w - f.px) / across + shift) + 1
        self.first_j = math.floor((0.0 - f.py) / f.pitch_v - 0.5) - 1
        self.last_j = math.ceil((wall_h - f.py) / f.pitch_v + 0.5) + 1
        ks = np.arange(self.first_i, self.last_i + 2)
        ls = np.arange(self.first_j, self.last_j + 2)
        grid_u, grid_v = np.meshgrid(f.px + (ks - shift) * across, f.py + (ls - 0.5) * f.pitch_v)
        self.u, self.v = warp(f, grid_u, grid_v)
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
        for j in range(self.first_j, self.last_j + 1):
            for i in range(self.first_i, self.last_i + 1):
                quad = self.quad(i, j)
                on_wall = self._on_wall(quad)
                if len(on_wall) < 3 or _area(on_wall) < _NO_AREA:
                    continue
                if not _convex(quad):
                    self.folded = True
                self.owner[(i, j)] = (i, j)
                self.cells[(i, j)] = frozenset({(i, j)})
                self.part[(i, j)] = _area(on_wall) < _area(quad) - 1e-6
        # Each brick, by the course it is in and how many bricks along it is,
        # 0 for the brick on the point's course centred on the point.
        self.brick_of: dict[tuple[int, int], tuple[int, int]] = {}
        if bricks:
            self._lay_bricks()
        self._memo: dict[tuple, _Worked] = {}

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

    def area(self, key: tuple[int, int]) -> float:
        """How much of the wall a tile covers, before its gap."""

        return sum(_area(self._on_wall(self.quad(*cell))) for cell in self.cells[key])

    def quad(self, i: int, j: int) -> np.ndarray:
        a, b = i - self.first_i, j - self.first_j
        return np.array(
            (
                (self.u[b, a], self.v[b, a]),
                (self.u[b, a + 1], self.v[b, a + 1]),
                (self.u[b + 1, a + 1], self.v[b + 1, a + 1]),
                (self.u[b + 1, a], self.v[b + 1, a]),
            )
        )

    def _on_wall(self, points: np.ndarray) -> np.ndarray:
        for a, b in self.wall_sides:
            points = _clip(points, a, b, 0.0)
        return points

    def outline(self, cells: frozenset[tuple[int, int]]) -> np.ndarray | None:
        """A tile made of ``cells``: each cut to the wall, less half a gap along
        every side it shares with a cell of another tile; or None when nothing
        of it is left in one piece."""

        shapes = []
        for i, j in sorted(cells):
            quad = self.quad(i, j)
            points = self._on_wall(quad)
            for (start, end), (di, dj) in _SIDES:
                across = (i + di, j + dj)
                if across in self.owner and across not in cells and self.joint > 0.0:
                    points = _clip(points, quad[start], quad[end], self.joint / 2.0)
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
                return None
            joined = shapely.orient_polygons(joined, exterior_cw=False)
            outline = _straight(
                _clean(np.asarray(joined.exterior.coords[:-1], dtype=np.float64)),
                _BEND_LAYERS * self.job.layer_mm,
            )
        if len(outline) < 3 or _area(outline) < _NO_AREA:
            return None
        return outline

    def work(self, cells: frozenset[tuple[int, int]], loose: bool = False) -> _Worked:
        """A tile's outline and how it stands, with the cells around it as they are now."""

        near = tuple(
            sorted(
                {
                    (i + di, j + dj)
                    for i, j in cells
                    for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1))
                    if (i + di, j + dj) in self.owner and (i + di, j + dj) not in cells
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
                    stand(outline, self.job, self.joint, bent=len(cells) > 1, loose=loose),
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

        mine = shapely.union_all([shapely.Polygon(self.quad(*c)) for c in self.cells[key]])
        theirs = shapely.union_all([shapely.Polygon(self.quad(*c)) for c in self.cells[other]])
        wall = shapely.box(0.0, 0.0, self.wall_w, self.wall_h)
        return float(mine.intersection(theirs).intersection(wall).length)

    def neighbours(self, key: tuple[int, int]) -> list[tuple[int, int]]:
        return sorted(
            {
                self.owner[(i + di, j + dj)]
                for i, j in self.cells[key]
                for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1))
                if (i + di, j + dj) in self.owner and self.owner[(i + di, j + dj)] != key
            }
        )


def _area(points: np.ndarray) -> float:
    x, y = points[:, 0], points[:, 1]
    return float(abs(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y)) / 2.0)


@dataclass(frozen=True)
class _Worked:
    outline: np.ndarray | None
    standing: Standing | str


def plan_smooth(
    job: rt.TileJob,
    *,
    wall_w: float,
    wall_h: float,
    pitch_u: float,
    pitch_v: float,
    joint: float,
    grow: float,
) -> st.ShapedPlan:
    """The tiles of a wall whose sizes change smoothly, with what stops them."""

    point = job.grow_point
    if point is None or len(point) != 3 or not all(math.isfinite(float(v)) for v in point):
        raise ValueError("A wall whose tiles change size smoothly needs its point and its ring.")
    if not (0.0 <= point[0] <= 1.0 and 0.0 <= point[1] <= 1.0):
        raise ValueError("The point must be on the wall.")
    if not point[2] > 0.0:
        raise ValueError("The ring must reach out from the point.")
    tile_w, tile_h = pitch_u - joint, pitch_v - joint
    whole = (tile_w, tile_h)
    upright = job.stand_on in ("bottom", "top")
    biggest = (tile_w, tile_h) if upright else (tile_h, tile_w)
    smallest = smallest_printed(job, tile_w, grow)
    coil = job.coil_mm
    problems: list[str] = []
    # Level bricks are laid here too (requested 2026-12-07) and said as
    # bricks, but the page does not offer them yet: most walls a probe tried
    # are refused (plan, section 9.3).
    bricks = job.shape == "brick"
    one, many = ("brick", "bricks") if bricks else ("tile", "tiles")

    def stopped() -> st.ShapedPlan:
        return st.ShapedPlan((), tuple(problems), (), biggest[0], biggest[1], whole, False)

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
        job, wall_w=wall_w, wall_h=wall_h, pitch_u=pitch_u, pitch_v=pitch_v, joint=joint, grow=grow
    )
    grid = _Grid(f, wall_w, wall_h, job, joint, bricks=bricks)
    if len(grid.cells) > MOST_TILES:
        problems.append(
            f"This wall would have {len(grid.cells):,} {many}, at most {MOST_TILES:,}. "
            f"Make the smallest {one} bigger, or use fewer tiles across."
        )
        return stopped()
    if grid.folded:
        problems.append(
            f"These {many} change size too quickly near the point. Drag the ring further "
            f"out, or make the smallest {one} bigger."
        )
        return stopped()

    def fails(key: tuple[int, int]) -> bool:
        return isinstance(grid.work(grid.cells[key], key in grid.loose).standing, str)

    # A part tile that fails joins the neighbour it shares its longest side
    # with, the next longest if that one fails too, and is checked again; the
    # smallest first, as the most likely sliver (plan, section 9.3).  A tile
    # made by joining never joins again.  Where no join lets it keep every
    # rule, the straight edge of the wall has set a top the gap can't hide:
    # its short top layers are left out as they must be, from the tile or the
    # join that leaves out least, and the potter is told how much.
    failing = [key for key in grid.cells if grid.part[key] and fails(key)]
    failing.sort(key=lambda k: (grid.area(k), k))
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

    # Named by the grid's row and column, the lowest and leftmost holding a
    # tile 1: a row of thin part tiles all joined into the row above leaves
    # no tile of its own, and the rows are counted from the first that does.
    # A brick is named by its course and how many bricks along it is.
    keys = sorted(grid.cells)
    places = {key: grid.brick_of[key] if bricks else key for key in keys}
    low_j = min(j for _i, j in keys)
    low_i = min(i for i, _j in places.values())
    high = max(max(j for _i, j in keys) - low_j, max(i for i, _j in places.values()) - low_i)
    digits = max(2, len(str(high + 1)))

    def name_of(key: tuple[int, int]) -> str:
        return f"r{key[1] - low_j + 1:0{digits}d}c{places[key][0] - low_i + 1:0{digits}d}"

    whys: dict[str, list[tuple[int, int]]] = {}
    standings: dict[tuple[int, int], tuple[np.ndarray, Standing]] = {}
    for key in keys:
        done = grid.work(grid.cells[key], key in grid.loose)
        if isinstance(done.standing, str):
            whys.setdefault(done.standing, []).append(key)
        else:
            assert done.outline is not None
            standings[key] = (done.outline, done.standing)
    whole_whys = {why for why, found in whys.items() if any(not grid.part[k] for k in found)}
    failing_parts = sorted(k for found in whys.values() for k in found if grid.part[k])
    if whole_whys & {"flat", "low", "pieces"}:
        problems.append(
            f"The smallest {many} would be too small to print with a {coil:g} mm coil. "
            f"Make the smallest {one} bigger."
        )
    elif whole_whys:
        problems.append(
            f"These {many} change size too quickly near the point. Drag the ring further "
            f"out, or make the smallest {one} bigger."
        )
    elif failing_parts:
        problems.append(
            f"The part {one} {name_of(failing_parts[0])} at the wall's edge can't print. "
            f"Move the point, or make the smallest {one} bigger."
        )
    warnings: list[str] = []
    short = [standings[key][1].lost for key in grid.loose if key in standings]
    room = max(joint / 2.0, coil / 4.0)
    if any(lost > room + 1e-9 for lost in short):
        count = sum(1 for lost in short if lost > room + 1e-9)
        warnings.append(
            f"The wall's straight edge cuts {count:,} part "
            + (one if count == 1 else many)
            + " at a slant their layers can't follow, so the last layers, shorter than "
            f"four coils, are left out: each is up to {max(short) / grow:.1f} mm short "
            "at one corner. Moving the point keeps them whole."
        )
    reach = st.lean_reach(job)
    if any(standing.step > st._FREE_SHARE * reach + 1e-9 for _o, standing in standings.values()):
        warnings.append(
            f"Some {many}' sides lean far enough that the relief near them is softened as "
            "they print. Dragging the ring further out keeps more of it."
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
        flat_only=False,
    )


def smooth_facts(plan: rt.WallPlan) -> dict[str, Any]:
    """What a wall of tiles that change size smoothly says beside the facts every
    wall has (requested 2026-12-07), fired.  Sizes are each tile as it stands
    to print, along its layers then up; the biggest and smallest are of the
    whole tiles, by their area, and of the part tiles only on a wall of
    nothing else.  ``layers`` is the tallest tile's."""

    from clayline.shaped_tiles import printed_rise, tile_print_size

    job = plan.job
    facts: dict[str, Any] = {
        "tile_sizes": job.tile_sizes,
        "grow_point": [float(value) for value in job.grow_point or ()],
        # As typed, or None for half the biggest; then what it is, and the
        # least that still prints with this coil.
        "smallest_asked": None if job.smallest_mm is None else float(job.smallest_mm),
        "smallest_fired": plan.fired(smallest_printed(job, plan.tile_w, plan.grow)),
        "smallest_least_fired": plan.fired(_LEAST_ALONG_COILS * job.coil_mm),
        "parts": sum(1 for tile in plan.tiles if tile.part),
    }
    if not plan.tiles:
        return facts
    whole = [tile for tile in plan.tiles if not tile.part] or list(plan.tiles)
    sizes = [tile_print_size(tile) for tile in whole]
    by_area = sorted(range(len(whole)), key=lambda index: sizes[index][0] * sizes[index][1])
    for key, index in (("smallest_on_wall", by_area[0]), ("biggest_on_wall", by_area[-1])):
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
    "plan_smooth",
    "size_at",
    "smallest_printed",
    "smooth_facts",
    "stand",
    "top_cut",
    "turn_angle",
    "warp",
]
