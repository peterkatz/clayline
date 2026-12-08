"""Walls cut into triangles with the flat side alternating (requested 2026-12-07).

Each row holds triangles pointing up, then down, then up again.  Their tips
are cut flat so they can stand and be printed, which makes every tile a
trapezoid; the cut is built into the spacing, so the tiles still fit edge to
edge with no holes (docs/plan-shaped-tiles.md, section 2, Triangles):

- a tile pointing up has its long side at the bottom and its flat at the top;
  a tile pointing down is the same turned over;
- the next row puts a tile pointing down above each tile pointing up, so the
  joints between rows run straight across the wall;
- at the wall's left and right edges the sliver left over joins the end tile,
  which is squared off upright, so the wall's edges stay straight;
- every tile stands on its long side to print: tiles pointing up on their
  bottom edge, tiles pointing down on their top edge.  It is not a choice.

The spacing is worked out on cells, each tile grown by half a gap all round,
so the gap is the same straight across every joint, slanted ones included.
Every tile is then built through :func:`clayline.shaped_tiles.build_piece`:
all four corners lie on its first or last layer, and its ends only step
inward as it rises.

Every length here is printed, in wall millimetres from the wall's bottom left.
"""

from __future__ import annotations

import math

from clayline import relief_tiles as rt
from clayline import shaped_tiles as st

# The sides start at 30 degrees from upright, as an even-sided triangle's are
# before its tips are cut (plan, section 2): the rows the page picks aim here.
SIDE_START_DEG = 30.0


def point_flat(job: rt.TileJob, grow: float) -> float:
    """The flat each tip is cut to, printed: the least that prints, four coils,
    unless one is typed (fired, so it grows with the clay's shrinkage)."""

    if job.point_flat_mm is None:
        return st._LEAST_FLAT_COILS * job.coil_mm
    return float(job.point_flat_mm) * grow


def _side_slope(
    columns: int, wall_w: float, joint: float, tile_h: float, flat: float
) -> float | None:
    """How far each side runs along per millimetre up (tan of its angle from
    upright), or None when the tiles are narrower than their flats.

    The cells of a row, Across pointing one way and Across - 1 the other,
    span the wall and half a gap past each side.  A cell's flat is the
    tile's flat less a gap's share along the slanted joint, so the slope
    is found by halving, never from a hand formula.
    """

    cell_h = tile_h + joint

    def over(slope: float) -> float:
        cell_flat = flat - joint * slope + joint * math.hypot(1.0, slope)
        return (2 * columns - 1) * cell_flat + 2 * columns * cell_h * slope - (wall_w + joint)

    if over(0.0) > 1e-9:
        return None
    high = 1.0
    while over(high) < 0.0:
        high *= 2.0
        if high > 1e6:
            return None
    low = 0.0
    for _ in range(200):
        middle = (low + high) / 2.0
        if over(middle) < 0.0:
            low = middle
        else:
            high = middle
    return (low + high) / 2.0


def _shrunk(
    bottom: float, top: float, left: tuple[float, float], right: tuple[float, float], by: float
) -> tuple[tuple[float, float], ...]:
    """A cell's four corners moved in by ``by`` all round, counter-clockwise from
    the bottom left.  Each side is (its place at the cell's bottom, how far it
    runs along per millimetre up)."""

    low, high = bottom + by, top - by
    (left_x, left_slope), (right_x, right_slope) = left, right
    left_in = by * math.hypot(1.0, left_slope)
    right_in = by * math.hypot(1.0, right_slope)

    def at(side_x: float, slope: float, inward: float, height: float) -> float:
        return side_x + slope * (height - bottom) + inward

    return (
        (at(left_x, left_slope, left_in, low), low),
        (at(right_x, right_slope, -right_in, low), low),
        (at(right_x, right_slope, -right_in, high), high),
        (at(left_x, left_slope, left_in, high), high),
    )


def plan_triangles(
    job: rt.TileJob,
    *,
    wall_w: float,
    pitch_v: float,
    joint: float,
    tile_h: float,
    grow: float,
) -> st.ShapedPlan:
    """The tiles of a wall of triangles, with what stops them and what to tell."""

    problems: list[str] = []
    warnings: list[str] = []
    coil = job.coil_mm
    columns = job.columns
    flat = point_flat(job, grow)
    # A flat narrower than four coils prints as typed: clay rounds the tip,
    # and nothing about that is the potter's mistake (requested 2026-12-07).
    if job.design in rt.HANGERS:
        problems.append(
            "Triangles have flat backs: their slanted sides leave no room for a "
            f"{job.design}. Choose the flat tile."
        )
    if columns < 2:
        problems.append("A wall of triangles needs at least 2 across. Use more tiles across.")
    slope = _side_slope(columns, wall_w, joint, tile_h, flat) if columns >= 2 else None
    if slope is None:
        if columns >= 2:
            problems.append(
                "These triangles are too narrow for the flat at their points. "
                "Use fewer tiles across, or make Flat at the points narrower."
            )
        whole = max(flat, wall_w / max(columns, 1))
        return st.ShapedPlan(
            tiles=(),
            problems=tuple(problems),
            warnings=(),
            length=whole,
            rise=tile_h,
            whole=(whole, tile_h),
            flat_only=True,
        )
    # Each side steps in by this much on every layer (plan, section 1, Side rule).
    step = job.layer_mm * slope
    reach = st.lean_reach(job)
    if step > reach + 1e-9:
        problems.append("These triangles are too low for their sides to stand. Use fewer rows.")
    elif step > st._FREE_SHARE * reach + 1e-9:
        warnings.append(
            "These triangles' sides slant far enough that the relief near them is softened "
            "as they print. Fewer rows keep more of it."
        )

    half_gap = joint / 2.0
    cell_h = tile_h + joint
    run = cell_h * slope
    cell_flat = flat - joint * slope + joint * math.hypot(1.0, slope)
    cell_long = cell_flat + 2.0 * run
    pitch = cell_long + cell_flat
    rows: list[list[tuple[tuple, str, bool]]] = []
    for row in range(job.rows):
        bottom = row * pitch_v - half_gap
        top = bottom + cell_h
        # Even rows end in tiles pointing up, odd rows in tiles pointing down,
        # so a tile pointing down sits above each tile pointing up.
        ends_up = row % 2 == 0
        pieces: list[tuple[tuple, str, bool]] = []
        for index in range(2 * columns - 1):
            start = -half_gap + (index // 2) * pitch
            # Each cell's sides: where they are at the cell's bottom and how far
            # they run along per millimetre up.
            if ends_up and index % 2 == 0:
                # Pointing up: long side at the bottom.
                left, right = (start, slope), (start + cell_long, -slope)
            elif ends_up:
                # Pointing down, between two pointing up.
                left, right = (start + cell_long, -slope), (start + pitch, slope)
            elif index % 2 == 0:
                # Pointing down: long side at the top.
                left, right = (start + run, -slope), (start + cell_long - run, slope)
            else:
                # Pointing up, between two pointing down.
                left, right = (start + cell_long - run, slope), (start + pitch + run, -slope)
            part = index in (0, 2 * columns - 2)
            # The sliver at the wall's edge joins the end tile, squared off upright.
            if index == 0:
                left = (-half_gap, 0.0)
            if index == 2 * columns - 2:
                right = (wall_w + half_gap, 0.0)
            outline = _shrunk(bottom, top, left, right, half_gap)
            (x0, _), (x1, _), (x2, _), (x3, _) = outline
            edge = "bottom" if x1 - x0 >= x2 - x3 - 1e-9 else "top"
            pieces.append((outline, edge, part))
        rows.append(pieces)
    tiles = st._named(rows, job)
    if not problems:
        tipped = [tile for tile in tiles if not st._balanced(st._outline_in_print(tile), coil)]
        if tipped:
            problems.append(
                f"The triangle {tipped[0].name} would tip over while it prints. "
                "Use fewer tiles across."
            )
    length = max(st.print_size(tile.edge, tile.box)[0] for tile in tiles)
    return st.ShapedPlan(
        tiles=tiles if not problems else (),
        problems=tuple(problems),
        warnings=tuple(warnings),
        length=length,
        rise=tile_h,
        whole=(flat + 2.0 * tile_h * slope, tile_h),
        flat_only=True,
    )


def side_degrees(plan: rt.WallPlan) -> float | None:
    """A whole triangle's sides, in degrees from upright, or None for a wall
    that is not triangles or has none."""

    if plan.job.shape != "triangle" or plan.whole is None:
        return None
    long_side, height = plan.whole
    flat = point_flat(plan.job, plan.grow)
    return math.degrees(math.atan2((long_side - flat) / 2.0, height))


__all__ = ["SIDE_START_DEG", "plan_triangles", "point_flat", "side_degrees"]
