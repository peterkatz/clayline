"""Walls of wide diamonds (requested 2026-12-07).

The blunt diamond of :mod:`clayline.six_sided_tiles` turned a quarter: its flats
on its left and right, upright, and its points at the top and bottom.  It is the
hexagon's six-sided cell with the flat at the points, f, as its upright side in
place of a hexagon's h/2 (docs/plan-shaped-tiles.md, section 2, Diamonds), so
its rows nest as a hexagon's do:

- Each row is moved half a cell along from the one below and climbs
  (h + f)/2 + g(1/cos a - tan(a)/2), a being the slanted sides' angle from
  level, so every slanted joint is a gap wide straight across.
- The wall's left and right sides are cut through the points of the rows moved
  half a cell along, as a hexagon wall's are.  Those half diamonds stand on
  their cut side or on their flat, both at least four coils long, and are the
  same above their middle as below it, so neither way tips.
- The wall's bottom and top follow the tiles, a zigzag, as a tall diamond
  wall's sides do: cut level with the ends of the outer rows' flats, each piece
  there would stand on a flat with most of its clay off to one side of it and
  tip.  The wall is the tiles' box, so every tile's box stays on the wall.

Each prints standing on a flat, left or right, so its layers run up the wall
as a hexagon's do, and it takes a cleat or a ledge in the flat at its sides
(:mod:`clayline.shaped_hangers`, requested 2026-12-07).  Every length here is
printed, in wall millimetres from the wall's bottom left.
"""

from __future__ import annotations

import math

from clayline import relief_tiles as rt
from clayline.six_sided_tiles import _on_wall, _solve

# The edges a wide diamond prints standing on, the first being where it starts.
WIDE_DIAMOND_EDGES = ("left", "right")


def _wide_diamond(cx: float, cy: float, w: float, h: float, f: float) -> list[tuple[float, float]]:
    """A hexagon's corners with the flat ``f`` as its upright sides."""

    return [
        (cx, cy - h / 2.0),
        (cx + w / 2.0, cy - f / 2.0),
        (cx + w / 2.0, cy + f / 2.0),
        (cx, cy + h / 2.0),
        (cx - w / 2.0, cy + f / 2.0),
        (cx - w / 2.0, cy - f / 2.0),
    ]


def row_climb(w: float, h: float, f: float, joint: float) -> float:
    """How far each row's middle sits above the one below's (plan, section 2,
    Common rules): half the tile and its flat, and the gap measured straight
    across the slanted joints."""

    angle = math.atan((h - f) / w)
    return (h + f) / 2.0 + joint * (1.0 / math.cos(angle) - 0.5 * math.tan(angle))


def wide_diamond_rows(
    job: rt.TileJob, wall_w: float, wall_h: float, joint: float, flat: float
) -> tuple[list[list[tuple[tuple, str, bool]]], float, float, str | None]:
    """Rows of wide diamonds, each nesting into the one below, cut to the wall at
    its sides and following the tiles at its bottom and top."""

    columns, rows = job.columns, job.rows
    pitch = (wall_w + joint) / columns
    w = pitch - joint
    if w <= 0.0:
        return [], 0.0, 0.0, "The gaps take up the whole wall. Use fewer tiles across."

    # The wall is one whole tile and (rows - 1) climbs tall: the bottom row's
    # lower points sit on its bottom and the top row's upper points on its top.
    def over(h: float) -> float:
        return h + (rows - 1) * row_climb(w, h, flat, joint) - wall_h

    if over(flat + 1e-9) >= 0.0:
        return (
            [],
            w,
            0.0,
            "These diamonds are too short for the flat at their points. "
            "Use fewer rows, or make Flat at the points smaller.",
        )
    h = _solve(over, flat + 1e-9, 2.0 * wall_h + flat + 1.0)
    edge = job.stand_on if job.stand_on in WIDE_DIAMOND_EDGES else WIDE_DIAMOND_EDGES[0]
    climb = row_climb(w, h, flat, joint)
    found: list[list[tuple[tuple, str, bool]]] = []
    for row in range(rows):
        cy = h / 2.0 + row * climb
        if row % 2 == 0:
            middles = [w / 2.0 + k * pitch for k in range(columns)]
        else:
            # Moved half a cell along: the end ones are cut through their points.
            middles = [w / 2.0 - pitch / 2.0 + k * pitch for k in range(columns + 1)]
        pieces = []
        for cx in middles:
            cut = _on_wall(_wide_diamond(cx, cy, w, h, flat), wall_w, wall_h)
            if cut is not None:
                pieces.append((cut[0], edge, cut[1]))
        found.append(pieces)
    return found, w, h, None


__all__ = ["WIDE_DIAMOND_EDGES", "row_climb", "wide_diamond_rows"]
