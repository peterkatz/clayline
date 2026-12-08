"""Walls cut into tiles that are not a plain grid: bricks (requested 2026-12-07).

A wall of rectangles keeps its own path through :mod:`clayline.relief_tiles`.
Every other wall is a list of tiles, each with its own outline on the wall
and its own edge on the bed (docs/plan-shaped-tiles.md, sections 2 to 4):

- **Level bricks:** rows of rectangles, every other row moved half a tile
  along, with part bricks at the wall's straight side edges.
- **Leaning bricks:** courses of parallelograms whose end joints lean from
  upright, like the angled bricks in the dollar bill's pyramid.  Each prints
  on a long, level side; the pieces at the wall's side edges stand on their
  longer level side.

Each tile is built through one per-piece path: its outline is turned into the
print frame by its edge (the inverse of :func:`clayline.wall_pattern.wall_places`),
every level of the print is cut into one chord, and the relief is read on one
fixed grid over the tile's box, so the helpers that measure the lean still
find each sample straight above the one below.  The mesh's extents are the
tile's box, so the note's left and bottom put Weaves and Images in line from
tile to tile.

Every length here is printed, in wall millimetres from the wall's bottom left.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import Any

import numpy as np

from clayline import relief_tiles as rt

FloatArray = np.ndarray

# What a bed flat and a cut end need along their layers: four coils (plan, section 1).
_LEAST_FLAT_COILS = 4.0
# A lean starts here when none is typed, in degrees from upright.
LEAN_START_DEG = 30.0
# A lean's free share of the reach a layer has: past it the bricks are built
# with a warning, past the whole reach they are refused (plan, section 1).
_FREE_SHARE = 0.75


@dataclass(frozen=True)
class ShapedPlan:
    """What the bricks planner found: the tiles, what stops them and what to tell."""

    tiles: tuple[rt.Tile, ...]
    problems: tuple[str, ...]
    warnings: tuple[str, ...]
    # The longest tile along its layers and the tallest up the print, printed.
    length: float
    rise: float
    # A whole brick's length along its course and its height, printed.
    whole: tuple[float, float]
    # Leaning bricks have flat backs only: no hanger.
    flat_only: bool


# ------------------------------------------------------------ the lean limits


def lean_reach(job: rt.TileJob) -> float:
    """How far a layer may step to the side of the one below, printed: the
    eased reach the tile maker holds the relief to."""

    return rt._LEAN_MARGIN * job.lean_coils * job.coil_mm


def lean_limits(job: rt.TileJob) -> tuple[float, float]:
    """The lean, in degrees from upright, free of any warning, and the most built.

    Worked from the coil, the layer and Most a layer may lean: 38.7 and 46.8
    at a 5 mm coil and 1.5 mm layers.
    """

    reach = lean_reach(job)
    free = math.degrees(math.atan(_FREE_SHARE * reach / job.layer_mm))
    most = math.degrees(math.atan(reach / job.layer_mm))
    return free, most


def lean_of(job: rt.TileJob) -> float:
    """The lean asked for, in degrees: positive leans right, negative left."""

    return LEAN_START_DEG if job.brick_angle_deg is None else float(job.brick_angle_deg)


# ------------------------------------------------------------- the print frame


def print_size(edge: str, box: tuple[float, float, float, float]) -> tuple[float, float]:
    """A tile's length along its layers and its rise up the print, from its box."""

    _left, _bottom, width, height = box
    return (width, height) if edge in ("bottom", "top") else (height, width)


def to_print(edge: str, box: tuple[float, float, float, float], u: Any, v: Any) -> tuple[Any, Any]:
    """Wall places as a tile standing on ``edge`` prints them: along, then rise.

    The inverse of :func:`clayline.wall_pattern.wall_places` for the tile's
    box, so a tile is turned, never mirrored.
    """

    left, bottom, width, height = box
    if edge == "right":
        return bottom + height - v, left + width - u
    if edge == "bottom":
        return left + width - u, v - bottom
    if edge == "top":
        return u - left, bottom + height - v
    return v - bottom, u - left


def _turn_frame(tile: rt.Tile) -> tuple[float, float, float, float]:
    """A tile at its own angle: cos and sin of its turn, and how far along and
    up its corner on the bed is before the outline is moved onto it."""

    from clayline.wall_pattern import _turn

    assert tile.angle is not None
    c, s = _turn(tile.angle)
    points = np.asarray(tile.outline, dtype=np.float64)
    along = points[:, 0] * c + points[:, 1] * s
    rise = points[:, 0] * s - points[:, 1] * c
    return c, s, float(along.min()), float(rise.min())


def tile_to_print(tile: rt.Tile, u: Any, v: Any) -> tuple[Any, Any]:
    """:func:`to_print` for any tile: a quarter turn by its edge, or its own angle
    (docs/plan-shaped-tiles.md, section 5), from its own corner on the bed."""

    if tile.angle is None:
        return to_print(tile.edge, tile.box, u, v)
    c, s, start, bed = _turn_frame(tile)
    return u * c + v * s - start, u * s - v * c - bed


def tile_wall_places(tile: rt.Tile, along: Any, rise: Any) -> tuple[Any, Any]:
    """Where points of a tile as it prints sit on the wall: the inverse of
    :func:`tile_to_print`."""

    from clayline.wall_pattern import turned_places, wall_places

    if tile.angle is None:
        left, bottom, width, height = tile.box
        return wall_places(tile.edge, left, bottom, width, height, along, rise)
    c, s, start, bed = _turn_frame(tile)
    return turned_places(tile.angle, start * c + bed * s, start * s - bed * c, along, rise)


def tile_print_size(tile: rt.Tile) -> tuple[float, float]:
    """:func:`print_size` for any tile, from its outline as it stands."""

    if tile.angle is None:
        return print_size(tile.edge, tile.box)
    printed = _outline_in_print(tile)
    return float(printed[:, 0].max()), float(printed[:, 1].max())


def printed_rise(plan: rt.WallPlan, tile: rt.Tile) -> float:
    """How tall a tile prints.  A tile that changes size smoothly leaves out the
    layers at its top shorter than four coils (plan, section 9.3); every other
    tile prints its whole height."""

    _length, rise = tile_print_size(tile)
    if tile.angle is None or not rt.is_smooth(plan.job):
        return rise
    from clayline.smooth_tiles import top_cut

    return top_cut(_outline_in_print(tile), _LEAST_FLAT_COILS * plan.job.coil_mm)


def _outline_in_print(tile: rt.Tile) -> FloatArray:
    points = np.asarray(tile.outline, dtype=np.float64)
    along, rise = tile_to_print(tile, points[:, 0], points[:, 1])
    return np.column_stack((along, rise))


def chords(outline: FloatArray, levels: FloatArray) -> tuple[FloatArray, FloatArray]:
    """Where each level cuts a convex outline in the print frame: its two ends."""

    low = np.full(len(levels), np.inf)
    high = np.full(len(levels), -np.inf)
    ends = np.roll(outline, -1, axis=0)
    for (x0, z0), (x1, z1) in zip(outline, ends, strict=True):
        if abs(z1 - z0) < 1e-12:
            on = np.abs(levels - z0) <= 1e-9
            low[on] = np.minimum(low[on], min(x0, x1))
            high[on] = np.maximum(high[on], max(x0, x1))
            continue
        share = (levels - z0) / (z1 - z0)
        on = (share >= -1e-9) & (share <= 1.0 + 1e-9)
        x = x0 + np.clip(share, 0.0, 1.0) * (x1 - x0)
        low[on] = np.minimum(low[on], x[on])
        high[on] = np.maximum(high[on], x[on])
    if not (np.isfinite(low).all() and np.isfinite(high).all()):
        raise ValueError("A level of this tile cuts no clay.")
    return low, high


# ------------------------------------------------------------------ planning


def _rectangle(left: float, bottom: float, right: float, top: float) -> tuple:
    return ((left, bottom), (right, bottom), (right, top), (left, top))


def _named(rows: list[list[tuple[tuple, str, bool]]], job: rt.TileJob) -> tuple[rt.Tile, ...]:
    """Every tile with its name: the column is counted along each row, and the
    digits come from the longest row, so a row with a part brick more still
    pads its names the same (plan, section 6)."""

    longest = max((len(row) for row in rows), default=1)
    digits = max(2, len(str(max(job.rows, longest))))
    tiles = []
    for row, pieces in enumerate(rows):
        for column, (outline, edge, part) in enumerate(pieces):
            name = f"r{row + 1:0{digits}d}c{column + 1:0{digits}d}"
            tiles.append(rt.Tile(name, row, column, outline, edge, part))
    return tuple(tiles)


def _balanced(outline: FloatArray, coil: float) -> bool:
    """Whether the clay printed so far stays over the bed flat, a coil in from its
    ends, at every level (plan, section 1, Balance)."""

    rise = float(outline[:, 1].max())
    levels = np.linspace(0.0, rise, 65)
    low, high = chords(outline, levels)
    length = high - low
    middle = (high + low) / 2.0
    held = np.cumsum(length * middle) / np.cumsum(length)
    return bool(((held >= low[0] + coil - 1e-6) & (held <= high[0] - coil + 1e-6)).all())


def plan_shaped(
    job: rt.TileJob,
    *,
    wall_w: float,
    wall_h: float,
    pitch_u: float,
    pitch_v: float,
    joint: float,
    tile_w: float,
    tile_h: float,
    grow: float,
) -> ShapedPlan:
    """The tiles of a brick wall, with what stops them and what to tell the potter."""

    if job.shape == "triangle":
        from clayline.triangle_tiles import plan_triangles

        return plan_triangles(
            job, wall_w=wall_w, pitch_v=pitch_v, joint=joint, tile_h=tile_h, grow=grow
        )
    if job.shape in ("hexagon", "diamond"):
        from clayline.six_sided_tiles import plan_six_sided

        return plan_six_sided(job, wall_w=wall_w, wall_h=wall_h, joint=joint, grow=grow)
    if job.shape == "fish_scale":
        from clayline.fish_scales import plan_fish_scales

        return plan_fish_scales(
            job, wall_w=wall_w, wall_h=wall_h, pitch_u=pitch_u, joint=joint, grow=grow
        )
    if job.brick_kind not in rt.BRICK_KINDS:
        raise ValueError(
            f"unknown kind of brick {job.brick_kind!r}; use one of {', '.join(rt.BRICK_KINDS)}"
        )
    if job.brick_kind == "leaning":
        return _leaning(job, wall_w=wall_w, pitch_v=pitch_v, joint=joint, tile_h=tile_h, grow=grow)
    return _level(
        job,
        wall_w=wall_w,
        pitch_u=pitch_u,
        pitch_v=pitch_v,
        joint=joint,
        tile_w=tile_w,
        tile_h=tile_h,
        grow=grow,
    )


def _level(
    job: rt.TileJob,
    *,
    wall_w: float,
    pitch_u: float,
    pitch_v: float,
    joint: float,
    tile_w: float,
    tile_h: float,
    grow: float,
) -> ShapedPlan:
    """Running bond: every other row moved half a tile along, with part bricks at
    the wall's sides.  Each joint of a moved row sits at the middle of the brick
    below it, so each part brick is half a brick less half a gap."""

    problems: list[str] = []
    edge = job.stand_on
    half_w = pitch_u / 2.0 - joint
    rows: list[list[tuple[tuple, str, bool]]] = []
    for row in range(job.rows):
        bottom = row * pitch_v
        top = bottom + tile_h
        pieces: list[tuple[tuple, str, bool]] = []
        if row % 2 == 0:
            for column in range(job.columns):
                left = column * pitch_u
                pieces.append((_rectangle(left, bottom, left + tile_w, top), edge, False))
        else:
            pieces.append((_rectangle(0.0, bottom, half_w, top), edge, True))
            for column in range(job.columns - 1):
                left = (column + 0.5) * pitch_u
                pieces.append((_rectangle(left, bottom, left + tile_w, top), edge, False))
            pieces.append(
                (_rectangle((job.columns - 0.5) * pitch_u, bottom, wall_w, top), edge, True)
            )
        rows.append(pieces)
    if job.rows > 1:
        upright = edge in ("bottom", "top")
        least = _LEAST_FLAT_COILS * job.coil_mm if upright else 4.0 * job.layer_mm
        if half_w < least - 1e-9:
            problems.append(
                f"The part bricks at the wall's sides are {rt._short(max(half_w, 0.0) / grow)} mm "
                + (
                    f"wide, too small to print with a {job.coil_mm:g} mm coil. "
                    if upright
                    else "wide, too small to print. "
                )
                + "Use fewer tiles across."
            )
    length, rise = (tile_w, tile_h) if edge in ("bottom", "top") else (tile_h, tile_w)
    return ShapedPlan(
        tiles=_named(rows, job) if not problems else (),
        problems=tuple(problems),
        warnings=(),
        length=length,
        rise=rise,
        whole=(tile_w, tile_h),
        flat_only=False,
    )


def _leaning(
    job: rt.TileJob, *, wall_w: float, pitch_v: float, joint: float, tile_h: float, grow: float
) -> ShapedPlan:
    """Courses of parallelograms in running bond, every end joint leaning from upright.

    The gap is measured across the slanted joint, so along the course a joint
    takes ``joint / cos(lean)``.  Each joint is placed by its point at
    mid-height: even courses at whole pitches, odd ones at half pitches.  The
    pieces at the wall's sides are cut upright; one whose shorter level side
    is under four coils joins its inward neighbour (plan, section 2).
    """

    problems: list[str] = []
    warnings: list[str] = []
    coil = job.coil_mm
    lean = lean_of(job)
    if not (math.isfinite(lean) and abs(lean) < 89.0):
        raise ValueError("A lean must be less than 89 degrees from upright.")
    free, most = lean_limits(job)
    if job.stand_on not in ("bottom", "top"):
        problems.append(
            "Leaning bricks print standing on a long side. Stand them on their bottom or top edge."
        )
    if job.design in rt.HANGERS:
        problems.append(
            "Leaning bricks have flat backs: their slanted ends leave no room for a "
            f"{job.design}. Choose the flat tile."
        )
    if abs(lean) > most + 1e-9:
        problems.append("These bricks lean too far to print. Make the lean smaller.")
    elif abs(lean) > free + 1e-9:
        warnings.append(
            "These bricks lean far enough that the relief near their slanted ends is "
            "softened as they print. A smaller lean keeps more of it."
        )
    angle = math.radians(abs(lean))
    slope = math.copysign(math.tan(angle), lean) if lean else 0.0
    gap = joint / math.cos(angle)
    pitch = (wall_w + gap) / job.columns
    whole = pitch - gap
    shift = tile_h * abs(slope)
    least = _LEAST_FLAT_COILS * coil
    if whole < least - 1e-9:
        problems.append(
            f"These bricks are {rt._short(max(whole, 0.0) / grow)} mm long, too short to print "
            f"with a {coil:g} mm coil. Use fewer tiles across."
        )
    rows: list[list[tuple[tuple, str, bool]]] = []
    for row in range(job.rows):
        bottom = row * pitch_v
        top = bottom + tile_h
        if row % 2 == 0:
            joints = [k * pitch - gap / 2.0 for k in range(1, job.columns)]
        else:
            joints = [(k + 0.5) * pitch - gap / 2.0 for k in range(job.columns)]
        # A piece at a side whose shorter level side is under four coils, or a
        # sliver where a joint meets the wall's edge, joins its neighbour.
        while joints and joints[0] - gap / 2.0 - shift / 2.0 < least - 1e-9:
            joints.pop(0)
        while joints and wall_w - joints[-1] - gap / 2.0 - shift / 2.0 < least - 1e-9:
            joints.pop()
        sides: list[float | None] = [None, *joints, None]
        pieces: list[tuple[tuple, str, bool]] = []
        for left_joint, right_joint in itertools.pairwise(sides):
            lean_half = tile_h / 2.0 * slope
            if left_joint is None:
                left_low = left_high = 0.0
            else:
                left_low = left_joint + gap / 2.0 - lean_half
                left_high = left_joint + gap / 2.0 + lean_half
            if right_joint is None:
                right_low = right_high = wall_w
            else:
                right_low = right_joint - gap / 2.0 - lean_half
                right_high = right_joint - gap / 2.0 + lean_half
            outline = ((left_low, bottom), (right_low, bottom), (right_high, top), (left_high, top))
            part = left_joint is None or right_joint is None
            low_side, high_side = right_low - left_low, right_high - left_high
            if part and abs(low_side - high_side) > 1e-9:
                # A piece cut upright at the wall's side stands on its longer level side.
                edge = "bottom" if low_side > high_side else "top"
            else:
                edge = job.stand_on if job.stand_on in ("bottom", "top") else "bottom"
            pieces.append((outline, edge, part))
        rows.append(pieces)
    tiles = _named(rows, job)
    if not problems:
        tipped = [tile for tile in tiles if not _balanced(_outline_in_print(tile), coil)]
        if any(not tile.part for tile in tipped):
            problems.append(
                "These bricks would tip over while they print. "
                "Make the lean smaller, or use fewer rows."
            )
        elif tipped:
            problems.append(
                f"The brick {tipped[0].name} at the wall's side would tip over while it prints. "
                "Make the lean smaller, or use fewer tiles across."
            )
    length = max(print_size(tile.edge, tile.box)[0] for tile in tiles)
    return ShapedPlan(
        tiles=tiles if not problems else (),
        problems=tuple(problems),
        warnings=tuple(warnings),
        length=length,
        rise=tile_h,
        whole=(whole, tile_h),
        flat_only=True,
    )


# ------------------------------------------------------------------ building


def _batches(tiles: tuple[rt.Tile, ...]) -> list[list[rt.Tile]]:
    """Tiles that are the same outline and edge, only placed elsewhere."""

    found: dict[tuple, list[rt.Tile]] = {}
    for tile in tiles:
        left, bottom, _w, _h = tile.box
        shape = tuple((round(u - left, 6), round(v - bottom, 6)) for u, v in tile.outline)
        # A piece the wall's outline cut is built with its whole tile's groove,
        # so only pieces cut alike from tiles placed alike are the same.
        whole = (
            ()
            if tile.cut_from is None
            else tuple((round(u - left, 6), round(v - bottom, 6)) for u, v in tile.cut_from)
        )
        found.setdefault((tile.edge, tile.angle, shape, whole), []).append(tile)
    return list(found.values())


@dataclass(frozen=True)
class _Band:
    """The coil's middle over a batch of tiles, indexed [level, tile, place]."""

    along: FloatArray  # the fixed places along a layer, from the box's near end
    designed: FloatArray
    eased: FloatArray
    low: FloatArray  # each level's first and last place the coil's middle runs, [level]
    high: FloatArray
    step: float


def _band(plan: rt.WallPlan, tiles: list[rt.Tile], levels: FloatArray, reach: float) -> _Band:
    """:func:`clayline.relief_tiles._band` for tiles of one outline: the relief read
    on one fixed grid over the box, each level held past its own chord at its
    end values, then eased for the lean (plan, section 3, items 3 to 6)."""

    job = plan.job
    half = job.coil_mm / 2.0
    first = tiles[0]
    length, _rise = tile_print_size(first)
    low, high = chords(_outline_in_print(first), levels)
    low, high = low + half, high - half
    run = length - job.coil_mm
    spans = max(2, math.ceil(run / 1.0))
    fine = 2 * spans + 1
    dx = run / (fine - 1)
    pad = math.ceil(2.0 * job.coil_mm / dx)
    up = half + np.arange(-pad, fine + pad) * dx
    across = np.empty((len(levels), len(tiles), len(up)))
    upward = np.empty_like(across)
    for index, tile in enumerate(tiles):
        across[:, index], upward[:, index] = tile_wall_places(tile, up[None, :], levels[:, None])
    face = plan.body + plan.relief_depth * rt._sample(
        plan.heights, across / plan.wall_w, upward / plan.wall_h
    )
    centre = rt._coil_centre(face, dx, half)[:, :, pad : pad + fine : 2]
    centre = np.maximum(centre, plan.floor)
    along = half + np.arange(spans + 1) * 2.0 * dx
    for level in range(len(levels)):
        before = along < low[level] - 1e-9
        after = along > high[level] + 1e-9
        if before.any() or after.any():
            row = centre[level]
            for index in range(len(tiles)):
                start = np.interp(low[level], along, row[index])
                end = np.interp(high[level], along, row[index])
                row[index, before] = start
                row[index, after] = end
    eased = rt._ease_lean(centre, reach, 2.0 * dx)
    return _Band(along, centre, eased, low, high, 2.0 * dx)


def build_piece(plan: rt.WallPlan, tile: rt.Tile) -> rt.TileMesh:
    """One tile of a shaped wall as its file holds it: X along each layer, Y out
    from the wall, Z up the print, standing on the tile's own edge."""

    from clayline.wall_pattern import WallTileFrame, frame_note

    job = plan.job
    half = job.coil_mm / 2.0
    length, _whole_rise = tile_print_size(tile)
    # A tile that changes size smoothly leaves out the short layers at its
    # top, and its corners above them (plan, section 9.3).
    rise = printed_rise(plan, tile)
    # Every corner of a tile lies on a level, so the mesh's extents are the
    # tile's box and each side bends where its outline does (plan, section 3,
    # item 2).  A brick's corners are on its first and last level; a hexagon's
    # or a diamond's points are half way up, so the levels are the fewest
    # evenly spaced ones that meet every corner (requested 2026-12-07).  A
    # fish scale's round has corners at every height: it keeps the plain
    # spacing and gets a level for each corner below.
    corners = _outline_in_print(tile)[:, 1]
    corners = corners[corners <= rise + 1e-9] / rise
    spans = max(2, math.ceil(rise / (0.47 * job.layer_mm)))
    for even in range(spans, 4 * spans + 1):
        if np.all(np.abs(corners * even - np.round(corners * even)) < 1e-6):
            break
    else:
        even = spans
    count = even + 1
    dz = rise / (count - 1)
    levels = np.arange(count) * dz
    reach = rt._LEAN_MARGIN * job.lean_coils * job.coil_mm * dz / job.layer_mm
    band = _band(plan, [tile], levels, reach)
    designed, eased = band.designed[:, 0], band.eased[:, 0]
    low, high = band.low, band.high
    reaches = np.full(count, reach)
    # Every corner gets a level of its own, so the mesh's extents are the
    # tile's box and each corner where a side's slant changes is kept (plan,
    # section 3, item 2).  A brick's corners all lie on its first or last
    # level; a fish scale's rounds and point (requested 2026-12-07) lie
    # between, and there the relief is read between the eased levels either
    # side, so the lean is still held over each even step.
    corners = _outline_in_print(tile)[:, 1]
    corners = corners[corners <= rise + 1e-9]
    extra = np.unique(corners[np.abs(corners[:, None] - levels[None, :]).min(axis=1) > 1e-6])
    if len(extra):
        every = np.sort(np.concatenate((levels, extra)))
        below = np.clip(np.searchsorted(levels, every, side="right") - 1, 0, count - 2)
        share = ((every - levels[below]) / dz)[:, None]
        designed = designed[below] * (1.0 - share) + designed[below + 1] * share
        eased = eased[below] * (1.0 - share) + eased[below + 1] * share
        low, high = chords(_outline_in_print(tile), every)
        low, high = low + half, high - half
        reaches = reach * np.diff(every, prepend=0.0) / dz
        levels, count = every, len(every)
    inside = (band.along[None, :] >= low[:, None] - 1e-9) & (
        band.along[None, :] <= high[:, None] + 1e-9
    )
    moved = float(np.where(inside, np.abs(eased - designed), 0.0).max())
    # Every level resampled to the same count, ending exactly on its own chord.
    widest = float((high - low).max())
    places = max(2, math.ceil(widest / band.step - 1e-6) + 1)
    xs = np.linspace(low, high, places, axis=1)
    front = np.stack([np.interp(xs[level], band.along, eased[level]) for level in range(count)])
    # Where a level's end steps out past the one below, its last sample is held
    # within the reach left over by that step (plan, section 3, item 7).
    for level in range(1, count):
        for end, outward in (
            (0, low[level] < low[level - 1] - 1e-9),
            (-1, high[level] > high[level - 1] + 1e-9),
        ):
            if not outward:
                continue
            step = abs(xs[level, end] - xs[level - 1, end])
            here = float(reaches[level])
            room = math.sqrt(max(here * here - step * step, 0.0))
            below = front[level - 1, end]
            front[level, end] = min(max(front[level, end], below - room), below + room)
    kind = ("uline" if job.brackets else "line") if plan.one_line else "loop"

    def noted(points: FloatArray) -> str:
        """The note a tile's file carries.  A tile at its own angle writes where
        its built corner on the bed sits on the wall: Mesh Mode reads the
        model's own nearest end, so short top layers left out can't move it
        (plan, section 5)."""

        if tile.angle is not None:
            start = float(points[:, 0].min()) - half
            ox, oy = tile_wall_places(tile, start, 0.0)
            return frame_note(
                WallTileFrame(
                    left=float(ox),
                    bottom=float(oy),
                    wall_w=plan.wall_w,
                    wall_h=plan.wall_h,
                    floor=plan.floor,
                    coil=job.coil_mm,
                    edge=tile.edge,
                    kind=kind,
                    angle=float(tile.angle),
                )
            )
        left, bottom, _width, _height = tile.box
        return frame_note(
            WallTileFrame(
                left=left,
                bottom=bottom,
                wall_w=plan.wall_w,
                wall_h=plan.wall_h,
                floor=plan.floor,
                coil=job.coil_mm,
                edge=tile.edge,
                kind=kind,
            )
        )

    if plan.one_line:
        # Each level's line runs along its own chord, its brackets at that
        # chord's ends, stepping with the piece's side (requested 2026-12-07).
        from clayline.shaped_line_tiles import line_sheet

        vertices, faces = line_sheet(plan, xs, front, levels)
        return rt.TileMesh(
            row=tile.row,
            column=tile.column,
            name=tile.name,
            note=noted(vertices.reshape(-1, 3)),
            edge=tile.edge,
            vertices=vertices.reshape(-1, 3),
            faces=faces,
            facts={
                "size_printed": [
                    float(length),
                    float(front.max() - front.min() + job.coil_mm),
                    float(rise),
                ],
                "eased_mm": moved,
                "deepest_printed": float(front.max() + half),
            },
        )
    from clayline.shaped_hangers import grooves_in_band, level_backs

    own = rt.back_for(plan, tile)
    if own is not None and (grooves_in_band(job) or tile.cut_from is not None):
        # Each layer's own back, its groove in the band every layer of a
        # hexagon, fish scale or wide diamond shares, or of a tile that
        # changes size smoothly standing on an upright edge; flat on every
        # other such tile.  A piece the wall's outline cut runs flat along
        # each layer's own chord, round its whole tile's groove where it
        # keeps it (requested 2026-12-07).
        back = level_backs(plan, tile, low, high)
    elif own is not None:
        # Level bricks standing on their left or right edge all share one height,
        # and so the back the plan worked out for it; tiles in steps have their
        # own size's back (requested 2026-12-07).
        back = np.broadcast_to(own, (count, *own.shape))
    else:
        back = np.empty((count, 2, 2))
        back[:, 0, 0], back[:, 1, 0] = xs[:, 0], xs[:, -1]
        back[:, :, 1] = half
    nb = back.shape[1]
    ring = nb + places
    vertices = np.empty((count, ring, 3), dtype=np.float64)
    vertices[:, :nb, :2] = back
    vertices[:, nb:, 0] = xs[:, ::-1]
    vertices[:, nb:, 1] = front[:, ::-1]
    vertices[:, :, 2] = levels[:, None]

    import shapely

    for level in sorted({0, count // 2, count - 1, *np.flatnonzero(np.isin(levels, extra))}):
        outline = shapely.Polygon(vertices[level, :, :2])
        if not outline.is_valid or outline.exterior.is_ccw is False:
            raise ValueError(f"Tile {tile.name} could not be drawn cleanly.")
    here = np.arange(ring)
    after = (here + 1) % ring
    base = (np.arange(count - 1) * ring)[:, None]
    a, b = base + here, base + after
    c, d = base + ring + after, base + ring + here
    sides = np.concatenate(
        (np.stack((a, b, c), axis=2).reshape(-1, 3), np.stack((a, c, d), axis=2).reshape(-1, 3))
    )
    caps = [
        rt._cap(vertices[0, :, :2], 0, upward=False),
        rt._cap(vertices[-1, :, :2], (count - 1) * ring, upward=True),
    ]
    faces = np.concatenate((sides, *caps)).astype(np.int64)
    points = vertices.reshape(-1, 3)
    return rt.TileMesh(
        row=tile.row,
        column=tile.column,
        name=tile.name,
        note=noted(points),
        edge=tile.edge,
        vertices=points,
        faces=faces,
        facts={
            "size_printed": [float(length), float(points[:, 1].max() + half), float(rise)],
            "eased_mm": moved,
            "deepest_printed": float(points[:, 1].max() + half),
        },
    )


# --------------------------------------------------------- the wall as it prints


def _inside(tile: rt.Tile, u: FloatArray, v: FloatArray) -> np.ndarray:
    import shapely

    return shapely.contains_xy(shapely.Polygon(tile.outline), u, v)


def _box_cells(tile: rt.Tile, u: FloatArray, v: FloatArray) -> tuple[slice, slice]:
    """The rows and columns of a sample grid (``u`` across and ``v`` up, each
    rising) that a tile's box can hold: every sample inside the tile is in them,
    so a wall of many small tiles tests each only where it is."""

    left, bottom, width, height = tile.box
    return (
        slice(
            int(np.searchsorted(v, bottom, side="left")),
            int(np.searchsorted(v, bottom + height, side="right")),
        ),
        slice(
            int(np.searchsorted(u, left, side="left")),
            int(np.searchsorted(u, left + width, side="right")),
        ),
    )


def shaped_look(
    plan: rt.WallPlan,
    max_cells: int,
    pattern: Any | None,
    clay: Any | None = None,
    sag: float | None = None,
) -> dict[str, Any]:
    """:func:`clayline.relief_tiles.wall_look` for a wall of shaped tiles.

    Each tile is worked out standing on its own edge, layer by layer at the
    middle of each layer, and drawn into the picture cells inside its outline.
    ``lines`` is a full picture's mask, dimming each tile's own layer lines.

    ``clay``, a :class:`clayline.wall_clay.ClayCounter`, is filled with every
    piece's clay and print time on the way, as a wall of rectangles fills it
    (requested 2026-12-07).  It changes nothing that is returned.

    ``sag``, when given, measures every piece against it as
    :func:`clayline.relief_tiles.wall_look` does, on each level's own chord.
    """

    job = plan.job
    half = job.coil_mm / 2.0
    cell, count_u, count_v = rt._look_counts(plan, max_cells)
    u = (np.arange(count_u) + 0.5) * plan.wall_w / count_u
    v = (np.arange(count_v) + 0.5) * plan.wall_h / count_v
    grid_u, grid_v = np.meshgrid(u, v)
    surface = np.zeros((count_v, count_u), dtype=np.float64)
    lines = np.ones((count_v, count_u), dtype=np.float64)
    reach = rt._LEAN_MARGIN * job.lean_coils * job.coil_mm
    measure_lean = plan.one_line and pattern is not None
    moved = 0.0
    moved_cells = 0
    total = 0
    overstep = 0.0
    breaks = 0
    meter = None
    if sag is not None:
        from clayline.tile_sag import SagMeter

        meter = SagMeter(sag)
    if clay is not None:
        clay.start_pieces()
    for batch in _batches(plan.tiles):
        first = batch[0]
        rise = printed_rise(plan, first)
        layers = max(1, round(rise / job.layer_mm))
        levels = (np.arange(layers) + 0.5) * job.layer_mm
        band = _band(plan, batch, levels, reach)
        inside = (band.along[None, :] >= band.low[:, None] - 1e-9) & (
            band.along[None, :] <= band.high[:, None] + 1e-9
        )
        change = np.abs(band.eased - band.designed)[:, :, :] * inside[:, None, :]
        moved = max(moved, float(change.max()))
        moved_cells += int((change > 0.5).sum())
        total += int(inside.sum()) * len(batch)
        eased = band.eased
        # A one-line brick's pieces are counted below, with the pattern laid
        # here; every other piece is counted before it, pictured or not, and
        # the counter lays the wall's pattern itself.
        counted = clay is not None and measure_lean
        if clay is not None and not counted:
            clay.pieces(batch, band.along, band.low, band.high, levels, eased)
        if pattern is not None:
            from clayline.wall_pattern import wall_field

            across = np.empty_like(eased)
            upward = np.empty_like(eased)
            for index, tile in enumerate(batch):
                across[:, index], upward[:, index] = tile_wall_places(
                    tile, band.along[None, :], levels[:, None]
                )
            field = wall_field(
                pattern,
                up=band.along,
                surface=eased,
                levels=levels,
                lefts=np.zeros(len(batch)),
                bottom=0.0,
                layer_mm=job.layer_mm,
                wall_w=plan.wall_w,
                wall_h=plan.wall_h,
                places=(across, upward),
                flow=counted,
            )
            if counted:
                clay.pieces(batch, band.along, band.low, band.high, levels, eased, laid=field)
                field = field[0]
            eased = eased + field
            if measure_lean:
                # Measured on each level's own chord (requested 2026-12-07).
                from clayline.shaped_line_tiles import chord_line_breaks, held_ends

                eased = held_ends(eased, band.along, band.low, band.high)
                overstep = max(
                    overstep, rt._past_the_lean(eased, job.lean_coils * job.coil_mm, band.step)
                )
                if not job.brackets and first.edge == "left":
                    breaks = max(
                        breaks,
                        chord_line_breaks(eased, band.along, band.low, band.high, job.coil_mm),
                    )
        if meter is not None:
            # Each piece as it prints, its pattern laid, measured where both
            # layers lay clay along their own chords.
            for index, tile in enumerate(batch):
                meter.tile((tile.row, tile.column), eased[:, index, :], inside)
        outside = rt._roll(eased, rt._ball(half, band.step), over=True)
        for index, tile in enumerate(batch):
            # Only the samples under the tile's box are tested, in the same
            # order, so the picture is the one testing every sample gives.
            rows, columns = _box_cells(tile, u, v)
            under_u, under_v = grid_u[rows, columns], grid_v[rows, columns]
            hit = _inside(tile, under_u, under_v)
            if not hit.any():
                continue
            along, height = tile_to_print(tile, under_u[hit], under_v[hit])
            between = np.clip(height / job.layer_mm - 0.5, 0.0, layers - 1.0)
            layer_a = np.floor(between).astype(np.intp)
            layer_b = np.minimum(layer_a + 1, layers - 1)
            layer_part = between - layer_a
            at = np.clip((along - band.along[0]) / band.step, 0.0, len(band.along) - 1.0)
            lower = np.floor(at).astype(np.intp)
            upper = np.minimum(lower + 1, len(band.along) - 1)
            part = at - lower
            here = outside[:, index]
            shown_a = here[layer_a, lower] * (1.0 - part) + here[layer_a, upper] * part
            shown_b = here[layer_b, lower] * (1.0 - part) + here[layer_b, upper] * part
            surface[rows, columns][hit] = shown_a * (1.0 - layer_part) + shown_b * layer_part
            if cell <= job.layer_mm / 2.0:
                dim = np.abs((height / job.layer_mm) % 1.0 - 0.5) > 0.3
                block = lines[rows, columns]
                shade = block[hit]
                shade[dim] = 0.93
                block[hit] = shade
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


def shaped_joints(plan: rt.WallPlan, count_u: int, count_v: int) -> np.ndarray:
    """Which samples of a shaped wall fall in a joint: outside every tile, and
    every cell a joint's middle line crosses, so every joint shows however
    coarse the samples are (as :func:`clayline.relief_tiles._gaps` does)."""

    import shapely

    u = (np.arange(count_u) + 0.5) * plan.wall_w / count_u
    v = (np.arange(count_v) + 0.5) * plan.wall_h / count_v
    grid_u, grid_v = np.meshgrid(u, v)
    on_clay = np.zeros((count_v, count_u), dtype=bool)
    for tile in plan.tiles:
        rows, columns = _box_cells(tile, u, v)
        on_clay[rows, columns] |= _inside(tile, grid_u[rows, columns], grid_v[rows, columns])
    joint = ~on_clay
    if plan.joint <= 1e-9:
        return joint
    cell_u, cell_v = plan.wall_w / count_u, plan.wall_h / count_v
    spacing = min(cell_u, cell_v) / 2.0
    for tile in plan.tiles:
        grown = shapely.Polygon(tile.outline).buffer(plan.joint / 2.0, join_style="mitre")
        line = grown.exterior
        marks = np.linspace(0.0, line.length, max(4, math.ceil(line.length / spacing)))
        points = shapely.line_interpolate_point(line, marks)
        xs, ys = shapely.get_x(points), shapely.get_y(points)
        keep = (xs > 1e-6) & (xs < plan.wall_w - 1e-6) & (ys > 1e-6) & (ys < plan.wall_h - 1e-6)
        columns = np.clip(np.floor(xs[keep] / cell_u).astype(np.intp), 0, count_u - 1)
        rows = np.clip(np.floor(ys[keep] / cell_v).astype(np.intp), 0, count_v - 1)
        joint[rows, columns] = True
    return joint


__all__ = [
    "LEAN_START_DEG",
    "ShapedPlan",
    "build_piece",
    "chords",
    "lean_limits",
    "lean_of",
    "plan_shaped",
    "print_size",
    "printed_rise",
    "shaped_joints",
    "shaped_look",
    "tile_print_size",
    "tile_to_print",
    "tile_wall_places",
    "to_print",
]
