"""Walls cut into fish scales (requested 2026-12-07, docs/plan-shaped-tiles.md).

A fish scale has a shallow rounded bottom, short straight sides and a pointed
top.  The round's ends are held at the steepest slant a side may take with no
warning (38.7 degrees from level at a 5 mm coil and 1.5 mm layers), so a true
half circle, which leans too far to print, is never asked for.  The top is
two rounds, each the bottom of a scale in the row above, meeting at a point.

- **Tiling:** scales sit one cell apart along a row; the next row moves half
  a cell along and climbs a straight side and a round's depth, so each row
  nests into the one below with no holes, for any length of straight side.
- **Gaps:** the cells tile; each scale is its cell shrunk by half the gap all
  round, so its rounds are the cell's rounds moved in by half a gap.
- **Straight wall edges:** the bottom row is cut level with the lower ends of
  its straight sides, the top row level with the upper ends of its, and the
  moved rows through the middle of their end scales, which leaves half scales
  at the wall's sides.  No filler pieces appear.
- **Printing:** every scale and piece stands on its left or right edge, the
  edge chosen.  Each layer is then one straight cut across the scale, one
  chord, and its ends step at most the free slant per layer.  Each piece is
  checked: one chord on every layer, and that it stays balanced as it rises.
  A short straight side prints as it is: clay rounds it.

Hangers on fish scales come later: they are flat only.  The one-line tile
takes them (:mod:`clayline.shaped_line_tiles`).

Every length here is printed, in wall millimetres from the wall's bottom left.
"""

from __future__ import annotations

import math

import numpy as np
import shapely
from shapely.geometry.polygon import orient

from clayline import relief_tiles as rt
from clayline import shaped_tiles as st

FloatArray = np.ndarray

# The most a round may stray from its true curve between two outline corners.
_ROUND_ERROR_MM = 0.1
# The edges a fish scale stands on: one of its straight sides.
SCALE_EDGES = ("left", "right")


def scale_round(job: rt.TileJob) -> float:
    """The slant of a round's ends from level, in radians: the free lean.

    38.7 degrees at a 5 mm coil and 1.5 mm layers.  At taller layers it is
    less, so the rounds flatten and never warn (plan, section 2, Fish scales).
    """

    free, _most = st.lean_limits(job)
    return math.radians(free)


def _arc(
    centre: tuple[float, float], radius: float, x0: float, x1: float
) -> list[tuple[float, float]]:
    """The lower part of a circle from x0 to x1 as straight pieces, none further
    than the round error from the circle: every round of a scale is the bottom
    of a circle, its own or the scale's above."""

    cx, cy = centre
    step = 2.0 * math.acos(max(-1.0, 1.0 - _ROUND_ERROR_MM / radius))
    a0 = math.asin(max(-1.0, min(1.0, (x0 - cx) / radius)))
    a1 = math.asin(max(-1.0, min(1.0, (x1 - cx) / radius)))
    count = max(1, math.ceil(abs(a1 - a0) / step))
    angles = [a0 + (a1 - a0) * k / count for k in range(count + 1)]
    return [(cx + radius * math.sin(a), cy - radius * math.cos(a)) for a in angles]


def _scale_outline(
    half_cell: float, side_cell: float, round_angle: float, gap: float
) -> FloatArray:
    """One whole scale, counter-clockwise, with its cell's middle at x = 0 and the
    lower ends of its cell's straight sides at y = 0.

    The cell's rounds have radius ``half_cell / sin(round)``; the scale is the
    cell shrunk by half the gap, so its bottom round is the cell's less half a
    gap and each top round, the bottom of a cell above, more half a gap.
    """

    e = gap / 2.0
    radius = half_cell / math.sin(round_angle)
    dip = half_cell * math.tan(round_angle / 2.0)
    half = half_cell - e
    low_r, high_r = radius - e, radius + e
    low_centre = (0.0, radius - dip)
    side_low = low_centre[1] - math.sqrt(low_r * low_r - half * half)
    side_high = side_cell + radius - math.sqrt(high_r * high_r - e * e)
    point = side_cell + radius - math.sqrt(high_r * high_r - half_cell * half_cell)
    bottom = _arc(low_centre, low_r, -half, half)
    right = _arc((half_cell, side_cell + radius), high_r, half, 0.0)
    left = _arc((-half_cell, side_cell + radius), high_r, 0.0, -half)
    bottom[0] = (-half, side_low)
    bottom[-1] = (half, side_low)
    right[0] = (half, side_high)
    right[-1] = (0.0, point)
    left[0] = (0.0, point)
    left[-1] = (-half, side_high)
    return np.asarray(bottom + right + left[1:], dtype=np.float64)


def _clipped(
    outline: FloatArray, left: float, bottom: float, right: float, top: float
) -> FloatArray:
    """The part of a scale inside a box, counter-clockwise, with no repeated corner."""

    piece = shapely.Polygon(outline).intersection(shapely.box(left, bottom, right, top))
    if not isinstance(piece, shapely.Polygon) or piece.is_empty:
        raise ValueError("A fish scale was cut into more than one piece.")
    ring = np.asarray(orient(piece, 1.0).exterior.coords, dtype=np.float64)[:-1]
    keep = np.ones(len(ring), dtype=bool)
    for index in range(len(ring)):
        if np.abs(ring[index] - ring[index - 1]).max() < 1e-9:
            keep[index] = False
    ring = ring[keep]
    # Corners on a straight run add nothing but levels to the print.
    before, after = np.roll(ring, 1, axis=0), np.roll(ring, -1, axis=0)
    cross = (ring[:, 0] - before[:, 0]) * (after[:, 1] - ring[:, 1]) - (
        ring[:, 1] - before[:, 1]
    ) * (after[:, 0] - ring[:, 0])
    straight = (np.abs(cross) < 1e-9) & (
        (np.abs(ring[:, 0] - before[:, 0]) < 1e-9) | (np.abs(ring[:, 1] - before[:, 1]) < 1e-9)
    )
    return ring[~straight]


def one_chord(outline: FloatArray) -> bool:
    """Whether every level of an outline in the print frame cuts it once: two
    sides cross each level between its corners (plan, section 1)."""

    rises = np.unique(np.round(outline[:, 1], 9))
    ends = np.roll(outline, -1, axis=0)
    for z in (rises[1:] + rises[:-1]) / 2.0:
        crossing = ((outline[:, 1] < z) & (ends[:, 1] > z)) | (
            (outline[:, 1] > z) & (ends[:, 1] < z)
        )
        if int(crossing.sum()) != 2:
            return False
    return True


def side_step(outline: FloatArray, layer: float) -> float:
    """The most one layer's end steps to the side of the one below, printed."""

    ends = np.roll(outline, -1, axis=0)
    dz = np.abs(ends[:, 1] - outline[:, 1])
    dx = np.abs(ends[:, 0] - outline[:, 0])
    sloped = dz > 1e-9
    return float((dx[sloped] / dz[sloped]).max() * layer) if sloped.any() else 0.0


def plan_fish_scales(
    job: rt.TileJob,
    *,
    wall_w: float,
    wall_h: float,
    pitch_u: float,
    joint: float,
    grow: float,
) -> st.ShapedPlan:
    """The pieces of a fish-scale wall, with what stops them and what to tell."""

    problems: list[str] = []
    coil = job.coil_mm
    least = 4.0 * coil
    edge = job.stand_on if job.stand_on in SCALE_EDGES else "left"
    if job.stand_on not in SCALE_EDGES:
        problems.append(
            "Fish scales print standing on a straight side. Stand them on their left or right edge."
        )
    # A cleat or a ledge goes in the straight sides (requested 2026-12-07,
    # clayline.shaped_hangers), and the one-line tile lays one line a layer.
    round_angle = scale_round(job)
    e = joint / 2.0
    half_cell = pitch_u / 2.0
    dip = half_cell * math.tan(round_angle / 2.0)
    rows = job.rows
    # The wall is the rows' straight sides and the rounds they nest by.
    side_cell = (wall_h + joint - (rows - 1) * dip) / rows
    climb = side_cell + dip
    whole_w = 2.0 * (half_cell - e)
    # The moved rows' half scales: half a scale less half a gap, as part bricks are.
    half_w = half_cell - joint if rows > 1 else math.inf
    narrow = half_w < 4.0 * job.layer_mm - 1e-9
    # A short straight side prints as it is: clay rounds it, and nothing
    # about that is the potter's mistake (requested 2026-12-07).
    if whole_w < least - 1e-9 or narrow:
        if whole_w < least - 1e-9:
            problems.append(
                f"These fish scales are {rt._short(max(whole_w, 0.0) / grow)} mm wide, too small "
                f"to print with a {coil:g} mm coil. Use fewer tiles across."
            )
        else:
            problems.append(
                f"The part scales at the wall's sides are {rt._short(max(half_w, 0.0) / grow)} mm "
                "wide, too small to print. Use fewer tiles across."
            )
        # The printer's checks read a size the potter's sentence already covers.
        return st.ShapedPlan(
            tiles=(),
            problems=tuple(problems),
            warnings=(),
            length=max(side_cell - joint + 2.0 * dip, least),
            rise=max(whole_w, least),
            whole=(max(whole_w, 0.0), 0.0),
            flat_only=True,
        )
    scale = _scale_outline(half_cell, side_cell, round_angle, joint)
    whole_h = float(scale[:, 1].max() - scale[:, 1].min())
    # Each kind of piece is cut once, in the scale's own place, then moved.
    kinds: dict[tuple[bool, bool, int], FloatArray] = {}

    def piece(bottom_row: bool, top_row: bool, side: int) -> FloatArray:
        key = (bottom_row, top_row, side)
        if key not in kinds:
            low = e if bottom_row else -np.inf
            high = side_cell - e if top_row else np.inf
            left = e if side > 0 else -np.inf
            right = -e if side < 0 else np.inf
            if not (bottom_row or top_row or side):
                kinds[key] = scale
            else:
                big = 10.0 * (half_cell + side_cell + 1.0)
                kinds[key] = _clipped(
                    scale,
                    max(left, -big),
                    max(low, -big),
                    min(right, big),
                    min(high, big),
                )
        return kinds[key]

    laid: list[list[tuple[tuple, str, bool]]] = []
    for row in range(rows):
        base = -e + row * climb
        bottom_row, top_row = row == 0, row == rows - 1
        if row % 2 == 0:
            middles = [-e + half_cell + 2.0 * k * half_cell for k in range(job.columns)]
            sides = [0] * job.columns
        else:
            middles = [-e + 2.0 * k * half_cell for k in range(job.columns + 1)]
            sides = [1] + [0] * (job.columns - 1) + [-1]
        pieces: list[tuple[tuple, str, bool]] = []
        for middle, side in zip(middles, sides, strict=True):
            shape = piece(bottom_row, top_row, side)
            outline = tuple((float(u + middle), float(v + base)) for u, v in shape)
            part = bottom_row or top_row or side != 0
            pieces.append((outline, edge, part))
        laid.append(pieces)
    tiles = st._named(laid, job)
    if not problems:
        problems.extend(_checks(job, tiles, grow))
    lengths = [st.print_size(tile.edge, tile.box) for tile in tiles]
    return st.ShapedPlan(
        tiles=tiles if not problems else (),
        problems=tuple(problems),
        warnings=(),
        length=max(length for length, _rise in lengths),
        rise=max(rise for _length, rise in lengths),
        whole=(whole_w, whole_h),
        flat_only=False,
    )


def _checks(job: rt.TileJob, tiles: tuple[rt.Tile, ...], grow: float) -> list[str]:
    """Every kind of piece checked once as it stands to print (plan, section 1):
    its rise, one chord on every layer, the side's step and its balance."""

    coil, layer = job.coil_mm, job.layer_mm
    problems: list[str] = []
    seen: set[tuple] = set()
    reach = st.lean_reach(job)
    for tile in tiles:
        left, bottom, _w, _h = tile.box
        key = (
            tile.edge,
            tuple((round(u - left, 6), round(v - bottom, 6)) for u, v in tile.outline),
        )
        if key in seen:
            continue
        seen.add(key)
        outline = st._outline_in_print(tile)
        _length, rise = st.print_size(tile.edge, tile.box)
        if rise < 4.0 * layer - 1e-9:
            problems.append(
                f"The part scales at the wall's sides are {rt._short(rise / grow)} mm wide, "
                "too small to print. Use fewer tiles across."
            )
        elif not one_chord(outline):
            problems.append(f"The fish scale {tile.name} can't print as one loop on every layer.")
        elif side_step(outline, layer) > reach + 1e-9:
            problems.append(f"The fish scale {tile.name} leans too far to print. Use fewer rows.")
        elif not st._balanced(outline, coil):
            problems.append(
                f"The fish scale {tile.name} would tip over while it prints. Use fewer rows."
            )
        if problems:
            break
    return problems


__all__ = ["SCALE_EDGES", "one_chord", "plan_fish_scales", "scale_round", "side_step"]
