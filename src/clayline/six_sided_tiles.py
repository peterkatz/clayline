"""Walls of hexagons and of blunt diamonds (requested 2026-12-07).

Step 3 of docs/plan-shaped-tiles.md, section 2.  Both shapes are the same
six-sided cell: a pointed hexagon has upright sides, and a blunt diamond is a
diamond whose top and bottom points are cut flat ("diamond shaped (with
flatish ends so that they could print)", the owner's words).

- **Hexagons:** pointed at the top and bottom, each row nesting into the one
  below.  The wall's bottom and top are cut level with the ends of the outer
  rows' upright sides, and its left and right sides through the points of the
  rows moved half a tile along, so the part tiles are five-sided pieces and
  half hexagons, with no small fillers.  Each prints standing on an upright
  side, left or right.
- **Diamonds:** tall, a flat at the top and bottom points.  Each band of
  diamonds sits one cell apart; the next band is moved half a cell along and
  climbs half a diamond.  The wall's bottom and top are cut through the outer
  bands' side points, so those pieces are trapezoids.  The left and right
  sides follow the tiles, a zigzag, because a half diamond would tip.  Each
  prints standing on a flat, bottom or top.

Every gap is measured straight across its joint: the lattice is worked out on
cells, each a tile grown by half a gap all round with mitred corners.
Hexagons and wide diamonds take a cleat or a ledge in their upright sides
(:mod:`clayline.shaped_hangers`).  Tall diamonds have flat backs: their layers
run across the wall, so a groove along the back would have no clay under it.
The one-line tile takes them all (:mod:`clayline.shaped_line_tiles`).

Every length here is printed, in wall millimetres from the wall's bottom left.
"""

from __future__ import annotations

import math

import numpy as np

from clayline import relief_tiles as rt
from clayline import shaped_tiles as st

# The edges each shape prints standing on, the first being where it starts.
HEXAGON_EDGES = ("left", "right")
DIAMOND_EDGES = ("bottom", "top")
_NAMES = {"hexagon": "hexagons", "diamond": "diamonds"}


def point_flat(job: rt.TileJob, grow: float) -> float:
    """A diamond's flat at its points, printed: as typed, or the least that prints."""

    if job.point_flat_mm is None:
        return st._LEAST_FLAT_COILS * job.coil_mm
    return float(job.point_flat_mm) * grow


def _solve(rising, low: float, high: float) -> float:
    """Where an increasing ``rising`` crosses zero between ``low`` and ``high``."""

    for _ in range(200):
        middle = (low + high) / 2.0
        if rising(middle) > 0.0:
            high = middle
        else:
            low = middle
        if high - low < 1e-12 * max(1.0, high):
            break
    return (low + high) / 2.0


def _hexagon(cx: float, cy: float, w: float, h: float) -> list[tuple[float, float]]:
    return [
        (cx, cy - h / 2.0),
        (cx + w / 2.0, cy - h / 4.0),
        (cx + w / 2.0, cy + h / 4.0),
        (cx, cy + h / 2.0),
        (cx - w / 2.0, cy + h / 4.0),
        (cx - w / 2.0, cy - h / 4.0),
    ]


def _diamond(cx: float, cy: float, w: float, h: float, f: float) -> list[tuple[float, float]]:
    return [
        (cx - w / 2.0, cy),
        (cx - f / 2.0, cy - h / 2.0),
        (cx + f / 2.0, cy - h / 2.0),
        (cx + w / 2.0, cy),
        (cx + f / 2.0, cy + h / 2.0),
        (cx - f / 2.0, cy + h / 2.0),
    ]


def _on_wall(
    outline: list[tuple[float, float]], wall_w: float, wall_h: float
) -> tuple[tuple[tuple[float, float], ...], bool] | None:
    """The part of a tile inside the wall: its corners counter-clockwise from the
    lowest, then leftmost, and whether the wall's edge cut it; None when none
    of it is on the wall."""

    import shapely
    from shapely.geometry.polygon import orient

    whole = shapely.Polygon(outline)
    piece = whole.intersection(shapely.box(0.0, 0.0, wall_w, wall_h))
    if piece.is_empty or piece.geom_type != "Polygon" or piece.area < 1e-6:
        return None
    piece = orient(piece, 1.0)
    snap = 1e-7 * max(wall_w, wall_h, 1.0)
    corners: list[tuple[float, float]] = []
    for u, v in list(piece.exterior.coords)[:-1]:
        u = 0.0 if abs(u) < snap else wall_w if abs(u - wall_w) < snap else float(u)
        v = 0.0 if abs(v) < snap else wall_h if abs(v - wall_h) < snap else float(v)
        if corners and abs(corners[-1][0] - u) < snap and abs(corners[-1][1] - v) < snap:
            continue
        corners.append((u, v))
    if (
        len(corners) > 1
        and abs(corners[0][0] - corners[-1][0]) < snap
        and abs(corners[0][1] - corners[-1][1]) < snap
    ):
        corners.pop()
    # Corners in the middle of a straight side are left out.
    kept = []
    for index, here in enumerate(corners):
        before = corners[index - 1]
        after = corners[(index + 1) % len(corners)]
        cross = (here[0] - before[0]) * (after[1] - here[1]) - (here[1] - before[1]) * (
            after[0] - here[0]
        )
        if abs(cross) > 1e-9 * max(wall_w, wall_h, 1.0) ** 2:
            kept.append(here)
    first = min(range(len(kept)), key=lambda index: (kept[index][1], kept[index][0]))
    kept = kept[first:] + kept[:first]
    return tuple(kept), piece.area < whole.area - 1e-6


def _hexagon_rows(
    job: rt.TileJob, wall_w: float, wall_h: float, joint: float
) -> tuple[list[list[tuple[tuple, str, bool]]], float, float, str | None]:
    """Rows of pointed hexagons, each nesting into the one below, cut to the wall."""

    columns, rows = job.columns, job.rows
    pitch = (wall_w + joint) / columns
    w = pitch - joint
    if w <= 0.0:
        return [], 0.0, 0.0, "The gaps take up the whole wall. Use fewer tiles across."

    def climb(h: float) -> float:
        # A cell's climb from row to row: three quarters of a tile and, for
        # the gap measured across the slanted joints, g(1/cos a - tan(a)/2)
        # (plan, section 2, Common rules).
        angle = math.atan(h / (2.0 * w))
        return 0.75 * h + joint * (1.0 / math.cos(angle) - 0.5 * math.tan(angle))

    # The wall is (rows - 1) climbs and half a tile tall: its bottom and top
    # are cut level with the ends of the outer rows' upright sides.
    def over(h: float) -> float:
        return h / 2.0 + (rows - 1) * climb(h) - wall_h

    if over(1e-9) >= 0.0:
        return [], w, 0.0, "The gaps take up the whole wall. Use fewer rows."
    h = _solve(over, 1e-9, 2.0 * wall_h + 1.0)
    edge = job.stand_on if job.stand_on in HEXAGON_EDGES else HEXAGON_EDGES[0]
    found: list[list[tuple[tuple, str, bool]]] = []
    for row in range(rows):
        cy = h / 4.0 + row * climb(h)
        if row % 2 == 0:
            middles = [w / 2.0 + k * pitch for k in range(columns)]
        else:
            # Moved half a cell along: the end ones are cut through their points.
            middles = [w / 2.0 - pitch / 2.0 + k * pitch for k in range(columns + 1)]
        pieces = []
        for cx in middles:
            cut = _on_wall(_hexagon(cx, cy, w, h), wall_w, wall_h)
            if cut is not None:
                pieces.append((cut[0], edge, cut[1]))
        found.append(pieces)
    return found, w, h, None


def _diamond_rows(
    job: rt.TileJob, wall_w: float, wall_h: float, joint: float, flat: float
) -> tuple[list[list[tuple[tuple, str, bool]]], float, float, str | None]:
    """Bands of blunt diamonds, each moved half a cell along from the one below."""

    columns, rows = job.columns, job.rows
    if rows < 2:
        return (
            [],
            0.0,
            0.0,
            "Diamonds need at least two rows: the top and bottom rows are cut in half "
            "to keep the wall's edges straight. Use more rows.",
        )
    # The wall's bottom and top are cut through the outer bands' side points,
    # so it is (rows - 1) climbs tall, each half a cell.
    h = 2.0 * wall_h / (rows - 1) - joint
    if h <= 0.0:
        return [], 0.0, 0.0, "The gaps take up the whole wall. Use fewer rows."

    def pitch(w: float) -> float:
        # A cell is a tile grown by half a gap all round, mitred: wider at the
        # side points by g/sin(a), and longer at the flat by g tan(a/2).
        angle = math.atan2(h, w - flat)
        return w + flat + joint / math.sin(angle) + joint * math.tan(angle / 2.0)

    if columns == 1:
        w = wall_w
    else:

        def over(w: float) -> float:
            return (columns - 1) * pitch(w) + w - wall_w

        if over(flat + 1e-9) >= 0.0:
            return (
                [],
                0.0,
                h,
                "These diamonds are too narrow for the flat at their points. "
                "Use fewer tiles across, or make Flat at the points smaller.",
            )
        w = _solve(over, flat + 1e-9, wall_w)
    if w <= flat + 1e-9:
        return (
            [],
            w,
            h,
            "The flat at the points is as wide as the diamonds. Make Flat at the points "
            "smaller, or use fewer tiles across.",
        )
    step = pitch(w)
    edge = job.stand_on if job.stand_on in DIAMOND_EDGES else DIAMOND_EDGES[0]
    climb = (h + joint) / 2.0
    found: list[list[tuple[tuple, str, bool]]] = []
    for row in range(rows):
        cy = row * climb
        if row % 2 == 0:
            middles = [w / 2.0 + k * step for k in range(columns)]
        else:
            middles = [w / 2.0 + step / 2.0 + k * step for k in range(columns - 1)]
        pieces = []
        for cx in middles:
            cut = _on_wall(_diamond(cx, cy, w, h, flat), wall_w, wall_h)
            if cut is not None:
                pieces.append((cut[0], edge, cut[1]))
        found.append(pieces)
    return found, w, h, None


def plan_six_sided(
    job: rt.TileJob, *, wall_w: float, wall_h: float, joint: float, grow: float
) -> st.ShapedPlan:
    """The tiles of a wall of hexagons or diamonds, with what stops them and what to tell."""

    problems: list[str] = []
    warnings: list[str] = []
    coil, layer = job.coil_mm, job.layer_mm
    # Flats and ends narrower than four coils print as they are: clay rounds
    # them, and nothing about that is the potter's mistake (requested 2026-12-07).
    hexagons = job.shape == "hexagon"
    name = _NAMES[job.shape]
    edges = HEXAGON_EDGES if hexagons else DIAMOND_EDGES
    # Wide diamonds, the tall ones turned a quarter (requested 2026-12-07),
    # stand on the flat at a side: clayline.wide_diamonds.
    if not hexagons and job.diamond_kind not in rt.DIAMOND_KINDS:
        kinds = ", ".join(rt.DIAMOND_KINDS)
        raise ValueError(f"unknown kind of diamond {job.diamond_kind!r}; use one of {kinds}")
    wide = not hexagons and job.diamond_kind == "wide"
    if wide:
        from clayline.wide_diamonds import WIDE_DIAMOND_EDGES

        edges = WIDE_DIAMOND_EDGES
    if job.stand_on not in edges:
        problems.append(
            "Hexagons print standing on an upright side. Stand them on their left or right edge."
            if hexagons
            else "Wide diamonds print standing on a flat. Stand them on their left or right edge."
            if wide
            else "Diamonds print standing on a flat. Stand them on their bottom or top edge."
        )
    if job.design in rt.HANGERS and not (hexagons or wide):
        # Hexagons and wide diamonds take a cleat or a ledge in their upright
        # sides (requested 2026-12-07, clayline.shaped_hangers).  A tall
        # diamond's layers run across the wall: said with the clay's reason.
        problems.append(
            "Tall diamonds print in layers that run across the wall, so a groove along "
            f"the back would have no clay under it. Wide diamonds can hang on a rail; "
            f"choose Wide for a {job.design}, or the flat tile."
        )
    flat = 0.0
    if hexagons:
        rows, w, h, stop = _hexagon_rows(job, wall_w, wall_h, joint)
    else:
        flat = point_flat(job, grow)
        if not (math.isfinite(flat) and flat > 0.0):
            raise ValueError("The flat at the points must be more than zero.")
        if wide:
            from clayline.wide_diamonds import wide_diamond_rows

            rows, w, h, stop = wide_diamond_rows(job, wall_w, wall_h, joint, flat)
        else:
            rows, w, h, stop = _diamond_rows(job, wall_w, wall_h, joint, flat)
    if stop is not None:
        problems.append(stop)
        return st.ShapedPlan(
            tiles=(),
            problems=tuple(problems),
            warnings=(),
            length=max(w, h, 0.0),
            rise=max(w, h, 0.0),
            whole=(max(w, 0.0), max(h, 0.0)),
            flat_only=True,
        )
    tiles = st._named(rows, job)
    reach = st.lean_reach(job)
    free = st._FREE_SHARE * reach
    steepest = 0.0
    thin = None
    tipped = None
    for batch in st._batches(tiles):
        first = batch[0]
        outline = st._outline_in_print(first)
        rise = float(outline[:, 1].max())
        ends = np.roll(outline, -1, axis=0)
        dz = np.abs(ends[:, 1] - outline[:, 1])
        dx = np.abs(ends[:, 0] - outline[:, 0])
        sloped = dz > 1e-9
        if sloped.any():
            steepest = max(steepest, float((dx[sloped] / dz[sloped]).max()) * layer)
        if rise < 4.0 * layer - 1e-9:
            thin = thin or (first, rise)
        if not st._balanced(outline, coil):
            tipped = tipped or first
    if steepest > reach + 1e-9:
        problems.append(
            f"These {name} are too tall for their sides to stand. "
            "Use more rows, or fewer tiles across."
            if hexagons or wide
            else "These diamonds are too wide for their sides to stand. "
            "Use more tiles across, or fewer rows."
        )
    elif steepest > free + 1e-9:
        warnings.append(
            f"These {name}' slanted sides lean far enough that the relief near them is "
            "softened as they print. "
            + ("More rows keep more of it." if hexagons or wide else "Fewer rows keep more of it.")
        )
    if thin is not None:
        piece, rise = thin
        problems.append(
            f"The part tile {piece.name} at the wall's edge is {rt._short(rise / grow)} mm across, "
            "too small to print. Use fewer tiles across, or fewer rows."
        )
    if tipped is not None and not problems:
        problems.append(
            f"The tile {tipped.name} would tip over while it prints. "
            "Use fewer tiles across, or fewer rows."
        )
    sizes = [st.print_size(tile.edge, tile.box) for tile in tiles]
    return st.ShapedPlan(
        tiles=tiles if not problems else (),
        problems=tuple(problems),
        warnings=tuple(warnings),
        length=max(size[0] for size in sizes),
        rise=max(size[1] for size in sizes),
        whole=(w, h),
        flat_only=not (hexagons or wide),
    )


__all__ = ["DIAMOND_EDGES", "HEXAGON_EDGES", "plan_six_sided", "point_flat"]
