"""How much clay a Tessellations wall takes, and how long its tiles take to print.

Requested 2026-12-07: the clay volume and weight of the whole relief, and the
printing time, in the sidebar.  This is the running figure the page shows
while the wall is changed; a save with print files adds up the print files
themselves (relief_tiles.print_stats and clay_totals).

Per tile, per layer, the path Mesh Mode lays is worked out from the coil's
middle the tile maker already works out for the wall picture
(relief_tiles._band, one row of tiles at a time), with the wall's Weaves and
Images laid on it as the picture lays them (wall_pattern.wall_field, here also
reading each point's clay multiplier).  Then:

    clay = sum((path * multiplier + fill) * coil * layer * flow), layer 0 at 1.1x
    time = the first layer and the ring at first-layer speed, the rest at
           print speed, plus one approach travel

with the lead-in ring laid round the first layer, and a filled interior or
bottom layers worked out from the loop's area.  Measured against real print
files (2026-12-07): hollow walls within 3%, infill 3-5% over, a solid interior
5-21% under, which is why the page says "At least" for one.

A brick wall is counted piece by piece the same way, each layer on its own
chord of the piece (clayline.shaped_tiles.shaped_look); brick walls had no
figure before (requested 2026-12-07).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

# parameter.first_layer_flow_factor, as the print files record it.
FIRST_LAYER_FLOW = 1.1
# A loop tile's Weaves and Images are laid on at most this many layers, evenly
# spread, and each tile's length and clay are scaled by what they did there.
# Against every layer this moves a wall's totals by 0.01% at most, and it is
# always done this way, so the figure never depends on which view shows.
PATTERN_LAYERS = 12
INTERIORS = ("hollow", "solid", "infill")
# Mesh Mode's own Start: a ring of 2 laps, 15 mm out.
DEFAULT_LEAD_IN = (2, 15.0)


def _number(
    value: Any,
    fallback: float,
    *,
    low: float | None = None,
    high: float | None = None,
    above: float | None = None,
) -> float:
    """``value`` as a number inside its range, or ``fallback``.  Never raises."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return fallback
    number = float(value)
    if not math.isfinite(number):
        return fallback
    if above is not None and number <= above:
        return fallback
    if low is not None and number < low:
        return fallback
    if high is not None and number > high:
        return fallback
    return number


@dataclass(frozen=True)
class ClaySettings:
    """The eight of Mesh Mode's settings the clay count takes."""

    flow: float = 1.0
    # (laps, clearance in mm), or None for the pile.
    lead_in: tuple[int, float] | None = DEFAULT_LEAD_IN
    interior: str = "hollow"
    bottom_layers: int = 0
    overlap: float = 0.2
    infill_spacing_beads: float = 3.0
    # Under Ribs, the dense layers over the bed and at the top edge
    # (requested 2026-12-08).
    infill_base_layers: int = 0
    infill_cap_layers: int = 0

    @classmethod
    def from_sent(cls, sent: Any) -> ClaySettings:
        """The plan request's ``print``, as the page sends it.

        Anything missing or unreadable is Mesh Mode's default.  A ``lead_in``
        left out is the ring; one sent as null is the pile.  Never a problem.
        """

        if not isinstance(sent, Mapping):
            return cls()
        lead_in: tuple[int, float] | None = DEFAULT_LEAD_IN
        if "lead_in" in sent:
            ring = sent["lead_in"]
            if ring is None:
                lead_in = None
            elif isinstance(ring, Mapping):
                laps = _number(ring.get("laps"), 2.0, low=1.0, high=10.0)
                clearance = _number(ring.get("clearance_mm"), 15.0, above=0.0, high=100.0)
                lead_in = (round(laps), clearance)
        interior = sent.get("interior")
        return cls(
            flow=_number(sent.get("flow_multiplier"), 1.0, above=0.0, high=10.0),
            lead_in=lead_in,
            interior=interior if interior in INTERIORS else "hollow",
            bottom_layers=int(_number(sent.get("bottom_layers"), 0.0, low=0.0, high=100_000.0)),
            overlap=_number(sent.get("overlap_fraction"), 0.2, low=0.0, high=0.95),
            infill_spacing_beads=_number(
                sent.get("infill_spacing_beads"), 3.0, above=1.0, high=1000.0
            ),
            infill_base_layers=int(
                _number(sent.get("infill_base_layers"), 0.0, low=0.0, high=100_000.0)
            ),
            infill_cap_layers=int(
                _number(sent.get("infill_cap_layers"), 0.0, low=0.0, high=100_000.0)
            ),
        )

    def for_wall(self, plan: Any) -> ClaySettings:
        """As the save asks for a tile of ``plan``: a one-line tile is one open
        line, so its interior is hollow and it has no bottom (the save's own
        one-line rule)."""

        if plan.one_line:
            return replace(self, interior="hollow", bottom_layers=0)
        return self


def _polyline(xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """Length along the last axis of a line through (xs, ys[..., i])."""

    return np.hypot(np.diff(xs), np.diff(ys, axis=-1)).sum(axis=-1)


def _weighted(xs: np.ndarray, ys: np.ndarray, w: np.ndarray) -> np.ndarray:
    """:func:`_polyline`, each piece weighted by the clay multiplier at its ends."""

    piece = np.hypot(np.diff(xs), np.diff(ys, axis=-1))
    return (piece * 0.5 * (w[..., 1:] + w[..., :-1])).sum(axis=-1)


def _hull_perimeter(points: np.ndarray) -> float:
    import shapely

    return float(shapely.MultiPoint(points).convex_hull.length)


def _ring_length(hull: float, coil: float, lead_in: tuple[int, float]) -> float:
    """The lead-in ring's length round a first layer whose middle has hull
    perimeter ``hull`` (lead_in.lay_lead_in, _lap_offset)."""

    laps, clearance = lead_in
    offsets = [clearance + coil / 2.0 + (laps - 1 - lap) * coil for lap in range(laps)]
    # The clay's outside: the middle's hull out half a coil.
    outline = hull + math.pi * coil
    return sum(outline + 2.0 * math.pi * offset for offset in offsets) + clearance + coil


def _speeds(profile_name: str) -> tuple[float, float, float]:
    """The printer's print, first-layer and travel speeds."""

    from clayline.profiles import load_profile

    profile = load_profile(profile_name)
    return (
        float(profile.speed_default),
        float(profile.first_layer_speed()),
        float(profile.speed_travel),
    )


def _on_chord(
    along: np.ndarray, low: float, high: float, *values: np.ndarray
) -> tuple[np.ndarray, list[np.ndarray]]:
    """One layer of a shaped piece cut to its own chord: the places from ``low``
    to ``high`` (its ends, then the fixed places ``along`` between them) and
    each of ``values`` [tile, place on ``along``] read there."""

    inside = (along > low + 1e-9) & (along < high - 1e-9)
    xs = np.concatenate(([low], along[inside], [high]))
    at = np.clip((xs - along[0]) / (along[1] - along[0]), 0.0, len(along) - 1.0)
    lower = np.floor(at).astype(np.intp)
    upper = np.minimum(lower + 1, len(along) - 1)
    part = at - lower
    return xs, [value[:, lower] * (1.0 - part) + value[:, upper] * part for value in values]


def _fill(
    settings: ClaySettings, loop_area: np.ndarray, path: np.ndarray, coil: float, across: float
) -> np.ndarray:
    """The fill laid inside one tile's loop on every layer, as a length of
    coil: a solid inside's close lines, Ribs' lines at their spacing, or a
    hollow tile's bottom layers.  ``loop_area`` and ``path`` are the loop's
    area and length on each layer."""

    layers = len(path)
    inner_area = np.maximum(loop_area - path * coil / 2.0, 0.0)
    inner_perimeter = np.maximum(path - 4.0 * coil, 0.0)
    if settings.interior == "solid":
        return inner_area / (0.8 * coil) + 0.5 * inner_perimeter
    if settings.interior == "infill":
        ribs = inner_area / (settings.infill_spacing_beads * coil) + 0.5 * inner_perimeter
        # Under Ribs a tile's edges close: Base layers over the bed and Roof
        # layers at its top edge are laid dense, so they count as a solid
        # inside does (requested 2026-12-08). The ramp of closer ribs under
        # the roof is not counted.
        dense = np.zeros(layers, dtype=bool)
        dense[: min(settings.infill_base_layers, layers)] = True
        if settings.infill_cap_layers:
            dense[max(0, layers - settings.infill_cap_layers) :] = True
        if not dense.any():
            return ribs
        return np.where(dense, inner_area / (0.8 * coil) + 0.5 * inner_perimeter, ribs)
    fill = np.zeros(layers)
    if settings.bottom_layers:
        floors = min(settings.bottom_layers, layers)
        fill[:floors] = loop_area[:floors] / across
    return fill


def _shoelace(xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """The area inside the loop through (xs, ys[tile]), for each tile."""

    return 0.5 * np.abs((xs * np.roll(ys, -1, axis=-1) - np.roll(xs, -1) * ys).sum(axis=-1))


class ClayCounter:
    """Counts a wall's clay and print time while its picture or numbers are
    worked out (relief_tiles.wall_look and wall_numbers, ``clay=``).

    ``wall_plan`` is the wall as it hangs; ``pattern`` its Weaves and Images,
    or None.  A fault while counting never fails the picture or the plan: the
    counter is marked failed and :meth:`totals` is None.
    """

    def __init__(self, wall_plan: Any, pattern: Any | None, settings: ClaySettings) -> None:
        self.plan = wall_plan
        self.pattern = pattern
        self.settings = settings.for_wall(wall_plan)
        self._tiles: dict[tuple[int, int], dict[str, float]] = {}
        self._frame: Any = None
        self._failed = False

    def start(self, frame: Any, levels: np.ndarray, lefts: np.ndarray) -> None:
        """Begin a count on ``frame``, the wall turned to stand on its left edge."""

        self._tiles = {}
        self._frame = None
        try:
            self._speeds = _speeds(self.plan.job.profile)
            back = np.asarray(frame.back, dtype=float)
            self._back = back
            self._back_len = (
                float(np.hypot(*np.diff(back, axis=0).T).sum()) if len(back) > 1 else 0.0
            )
            self._levels = np.asarray(levels, dtype=float)
            self._lefts = np.asarray(lefts, dtype=float)
            self._frame = frame
        except Exception:
            self._failed = True

    def start_pieces(self) -> None:
        """Begin a count on a wall of shaped tiles, worked out a batch of pieces
        at a time (:meth:`pieces`)."""

        self._tiles = {}
        self._frame = None
        try:
            self._speeds = _speeds(self.plan.job.profile)
            self._frame = self.plan
        except Exception:
            self._failed = True

    def band(
        self,
        band: int,
        up: np.ndarray,
        eased: np.ndarray,
        laid: tuple[np.ndarray, np.ndarray] | None = None,
    ) -> None:
        """Count one row of ``frame``'s tiles: ``eased`` is their coil's middle
        before the pattern, [layer, tile, place].  ``laid`` is the pattern's
        ``(moved, multiplier)`` on every layer, when the caller laid it."""

        if self._failed:
            return
        if self._frame is None:
            self._failed = True
            return
        try:
            self._count(band, up, eased, laid)
        except Exception:
            self._failed = True

    def _count(
        self,
        band: int,
        up: np.ndarray,
        eased: np.ndarray,
        laid: tuple[np.ndarray, np.ndarray] | None,
    ) -> None:
        from clayline import relief_tiles

        frame, plan, settings = self._frame, self.plan, self.settings
        job = frame.job
        coil, layer = float(job.coil_mm), float(job.layer_mm)
        levels, lefts = self._levels, self._lefts
        layers = len(levels)
        one_line = plan.one_line
        bracket = plan.bracket_printed
        back, back_len = self._back, self._back_len
        across = coil * (1.0 - settings.overlap)
        flow = np.ones_like(eased)
        sampled = False
        some = np.arange(layers)
        if laid is not None:
            moved, multiplier = laid
            eased = eased + moved
            flow = multiplier
        elif self.pattern is not None:
            from clayline.wall_pattern import wall_field

            if layers > PATTERN_LAYERS and not one_line:
                some = np.unique(np.round(np.linspace(0, layers - 1, PATTERN_LAYERS)).astype(int))
            places = None
            if plan.job.stand_on != "left":
                where, upward = relief_tiles._hung_places(plan, band, len(lefts), up, levels)
                places = (where[some], upward[some])
            # Laid tile by tile (requested 2026-12-09): each tile's own
            # pattern, and its pattern cell where the wall repeats.
            cells: dict[str, Any] = {}
            if places is None:
                names = [plan.tile_name(band, column) for column in range(len(lefts))]
                if relief_tiles.repeats_tile_by_tile(plan):
                    cells["cell_lefts"], cells["cell_bottoms"] = relief_tiles.row_cells(plan, band)
            else:
                names = relief_tiles.hung_names(plan, band, len(lefts))
                if relief_tiles.repeats_tile_by_tile(plan):
                    where, upward = relief_tiles._hung_places(
                        plan, band, len(lefts), up, levels, cell=True
                    )
                    cells["cell_places"] = (where[some], upward[some])
            moved, flow_some = wall_field(
                self.pattern,
                up=up,
                surface=eased[some],
                levels=levels,
                lefts=lefts,
                bottom=frame.tile_bottom(band),
                layer_mm=layer,
                wall_w=plan.wall_w,
                wall_h=plan.wall_h,
                places=places,
                flow=True,
                layer_index=some,
                **relief_tiles.laid_row(plan, names, self.pattern, cells),
            )
            sampled = len(some) < layers
            if sampled:
                patterned = eased[some] + moved
            else:
                eased = eased + moved
                flow = flow_some
        ring_on = self._ring_on()
        weights = np.ones(layers)
        weights[0] = FIRST_LAYER_FLOW
        for tile in range(eased.shape[1]):
            front = eased[:, tile, :]
            face_len = _polyline(up, front)
            face_clay = _weighted(up, front, flow[:, tile, :])
            if sampled:
                before = face_len[some].sum()
                face_clay = face_len * (
                    _weighted(up, patterned[:, tile, :], flow_some[:, tile, :]).sum() / before
                )
                face_len = face_len * (_polyline(up, patterned[:, tile, :]).sum() / before)
            fill = np.zeros(layers)
            if one_line:
                legs = np.zeros(layers)
                first = np.column_stack((up, front[0]))
                if bracket is not None:
                    plane = float(front.min()) - max(0.0, job.swing_in_mm) - bracket
                    legs = (front[:, 0] - plane) + (front[:, -1] - plane)
                    first = np.vstack(((up[0], plane), first, (up[-1], plane)))
                path = face_len + legs
                clay_len = face_clay + legs
            else:
                ends = np.abs(front[:, 0] - back[0, 1]) + np.abs(front[:, -1] - back[-1, 1])
                path = face_len + back_len + ends
                clay_len = face_clay + back_len + ends
                first = np.vstack((back, np.column_stack((up[::-1], front[0, ::-1]))))
                # The loop's area on each layer: shoelace over the back, then the front.
                xs = np.concatenate(
                    (
                        np.broadcast_to(back[:, 0], (layers, len(back))),
                        np.broadcast_to(up[::-1], (layers, len(up))),
                    ),
                    axis=1,
                )
                ys = np.concatenate(
                    (np.broadcast_to(back[:, 1], (layers, len(back))), front[:, ::-1]), axis=1
                )
                loop_area = 0.5 * np.abs(
                    (xs * np.roll(ys, -1, axis=1) - np.roll(xs, -1, axis=1) * ys).sum(axis=1)
                )
                fill = _fill(settings, loop_area, path, coil, across)
            self._keep(self._hung_index(band, tile), path, clay_len, fill, first, ring_on, weights)

    def _ring_on(self) -> bool:
        """Whether a tile starts from the lead-in ring.

        The ring is laid only where the first layer starts on the piece's
        outside edge (lead_in.lay_lead_in): measured, a hollow tile with
        Bottom 0, 2 or 3 gets it; Bottom 1 or a filled interior starts in
        the middle, from the pile.
        """

        settings = self.settings
        return (
            settings.lead_in is not None
            and settings.interior == "hollow"
            and settings.bottom_layers != 1
        )

    def _keep(
        self,
        key: tuple[int, int],
        path: np.ndarray,
        clay_len: np.ndarray,
        fill: np.ndarray,
        first: np.ndarray,
        ring_on: bool,
        weights: np.ndarray,
    ) -> None:
        """One tile's clay and print time, from its path, the clay along it and
        its fill on every layer, and its first layer's outline ``first``."""

        settings = self.settings
        job = self.plan.job
        coil, layer = float(job.coil_mm), float(job.layer_mm)
        speed, first_speed, travel_speed = self._speeds
        area = coil * layer * settings.flow
        ring = 0.0
        if ring_on:
            assert settings.lead_in is not None
            ring = _ring_length(_hull_perimeter(first), coil, settings.lead_in)
        clay = area * (float(((clay_len + fill) * weights).sum()) + ring * FIRST_LAYER_FLOW)
        first_len = float(path[0] + fill[0]) + ring
        rest_len = float((path[1:] + fill[1:]).sum())
        approach = (20.0 - layer) + (0.0 if ring_on else 37.5)
        seconds = first_len / first_speed + rest_len / speed + approach / travel_speed
        if not (math.isfinite(clay) and math.isfinite(seconds)):
            raise ValueError("a tile's clay could not be counted")
        self._tiles[key] = {
            "volume_mm3": clay,
            "print_seconds": seconds,
        }

    def pieces(
        self,
        tiles: Sequence[Any],
        along: np.ndarray,
        low: np.ndarray,
        high: np.ndarray,
        levels: np.ndarray,
        eased: np.ndarray,
        laid: tuple[np.ndarray, np.ndarray] | None = None,
    ) -> None:
        """Count a batch of a shaped wall's pieces, all one outline standing on
        one edge (clayline.shaped_tiles.shaped_look).

        ``eased`` is their coil's middle before the pattern, [layer, tile,
        place] at the fixed places ``along``; ``low`` and ``high`` are where
        each layer's coil middle starts and ends, its chord; ``levels`` the
        layers' middles up the print.  ``laid`` is as for :meth:`band`.
        """

        if self._failed:
            return
        if self._frame is None:
            self._failed = True
            return
        try:
            self._count_pieces(tiles, along, low, high, levels, eased, laid)
        except Exception:
            self._failed = True

    def _count_pieces(
        self,
        tiles: Sequence[Any],
        along: np.ndarray,
        low: np.ndarray,
        high: np.ndarray,
        levels: np.ndarray,
        eased: np.ndarray,
        laid: tuple[np.ndarray, np.ndarray] | None,
    ) -> None:
        from clayline import relief_tiles

        plan, settings = self.plan, self.settings
        job = plan.job
        coil, layer = float(job.coil_mm), float(job.layer_mm)
        half = coil / 2.0
        layers = len(levels)
        count = len(tiles)
        one_line = plan.one_line
        bracket = plan.bracket_printed
        # As shaped_tiles.build_piece builds the piece: a hanger's back is the
        # plan's own (level bricks on their left or right edge share one
        # height, and a batch of tiles in steps is one size); any other loop's
        # back is straight, half a coil out.
        own = relief_tiles.back_for(plan, tiles[0]) if count else None
        back = None if own is None else np.asarray(own, dtype=float)
        from clayline.shaped_hangers import grooves_in_band, level_backs

        if back is not None and (grooves_in_band(job) or tiles[0].cut_from is not None):
            # Each layer's own back, [layer, point], its groove in the band
            # every layer of a hexagon, fish scale or wide diamond shares, or
            # of a tile that changes size smoothly on an upright edge
            # (requested 2026-12-07).  A batch is one outline on one edge, so
            # one back serves it.
            back = level_backs(plan, tiles[0], low, high, levels)
        across = coil * (1.0 - settings.overlap)
        flow = np.ones_like(eased)
        sampled = False
        some = np.arange(layers)
        if laid is not None:
            moved, multiplier = laid
            eased = eased + moved
            flow = multiplier
        elif self.pattern is not None:
            from clayline.shaped_tiles import tile_wall_places
            from clayline.wall_pattern import wall_field

            if layers > PATTERN_LAYERS and not one_line:
                some = np.unique(np.round(np.linspace(0, layers - 1, PATTERN_LAYERS)).astype(int))
            # Where each sample sits on the wall as it hangs, as shaped_look
            # reads the pattern for the picture.
            on_wall = np.empty((len(some), count, len(along)))
            upward = np.empty_like(on_wall)
            for index, tile in enumerate(tiles):
                on_wall[:, index], upward[:, index] = tile_wall_places(
                    tile, along[None, :], levels[some][:, None]
                )
            from clayline.shaped_tiles import laid_pieces

            moved, flow_some = wall_field(
                self.pattern,
                up=along,
                surface=eased[some],
                levels=levels,
                lefts=np.zeros(count),
                bottom=0.0,
                layer_mm=layer,
                wall_w=plan.wall_w,
                wall_h=plan.wall_h,
                places=(on_wall, upward),
                flow=True,
                layer_index=some,
                **laid_pieces(plan, tiles, self.pattern, on_wall, upward),
            )
            sampled = len(some) < layers
            if sampled:
                patterned = eased[some] + moved
            else:
                eased = eased + moved
                flow = flow_some
        # Every layer on its own chord: its face, the face's two ends, and the
        # loop's area, for every piece of the batch at once.
        face_len = np.empty((layers, count))
        face_clay = np.empty((layers, count))
        ends_at = np.empty((layers, 2, count))
        loop_area = np.zeros((layers, count))
        firsts: list[np.ndarray] = []
        for level in range(layers):
            xs, (front, weight) = _on_chord(
                along, float(low[level]), float(high[level]), eased[level], flow[level]
            )
            face_len[level] = _polyline(xs, front)
            face_clay[level] = _weighted(xs, front, weight)
            ends_at[level, 0], ends_at[level, 1] = front[:, 0], front[:, -1]
            if level == 0:
                firsts = [np.column_stack((xs, front[tile])) for tile in range(count)]
            if not one_line:
                if back is None:
                    back_xs = np.array((xs[0], xs[-1]))
                    back_ys = np.full((count, 2), half)
                else:
                    here = back[level] if back.ndim == 3 else back
                    back_xs = here[:, 0]
                    back_ys = np.broadcast_to(here[:, 1], (count, len(here)))
                loop_area[level] = _shoelace(
                    np.concatenate((back_xs, xs[::-1])),
                    np.concatenate((back_ys, front[:, ::-1]), axis=1),
                )
        if sampled:
            plain_len = face_len[some].sum(axis=0)
            pattern_len = np.zeros(count)
            pattern_clay = np.zeros(count)
            for here, level in enumerate(some):
                xs, (front, weight) = _on_chord(
                    along,
                    float(low[level]),
                    float(high[level]),
                    patterned[here],
                    flow_some[here],
                )
                pattern_len += _polyline(xs, front)
                pattern_clay += _weighted(xs, front, weight)
            face_clay = face_len * (pattern_clay / plain_len)
            face_len = face_len * (pattern_len / plain_len)
        ring_on = self._ring_on()
        weights = np.ones(layers)
        weights[0] = FIRST_LAYER_FLOW
        for index, tile in enumerate(tiles):
            start, end = ends_at[:, 0, index], ends_at[:, 1, index]
            first = firsts[index]
            fill = np.zeros(layers)
            if one_line:
                legs = np.zeros(layers)
                if bracket is not None:
                    plane = float(eased[:, index, :].min()) - max(0.0, job.swing_in_mm) - bracket
                    legs = (start - plane) + (end - plane)
                    first = np.vstack(((first[0, 0], plane), first, (first[-1, 0], plane)))
                path = face_len[:, index] + legs
                clay_len = face_clay[:, index] + legs
            else:
                if back is None:
                    back_len = high - low
                    ends = np.abs(start - half) + np.abs(end - half)
                    back_first = np.array(((first[0, 0], half), (first[-1, 0], half)))
                elif back.ndim == 3:
                    back_len = np.hypot(*np.diff(back, axis=1).transpose(2, 0, 1)).sum(axis=1)
                    ends = np.abs(start - back[:, 0, 1]) + np.abs(end - back[:, -1, 1])
                    back_first = back[0]
                else:
                    back_len = np.full(layers, float(np.hypot(*np.diff(back, axis=0).T).sum()))
                    ends = np.abs(start - back[0, 1]) + np.abs(end - back[-1, 1])
                    back_first = back
                path = face_len[:, index] + back_len + ends
                clay_len = face_clay[:, index] + back_len + ends
                first = np.vstack((back_first, first[::-1]))
                fill = _fill(settings, loop_area[:, index], path, coil, across)
            self._keep((tile.row, tile.column), path, clay_len, fill, first, ring_on, weights)

    def _hung_index(self, band: int, tile: int) -> tuple[int, int]:
        """Which tile of the wall as it hangs is tile ``tile`` of the frame's row ``band``."""

        job = self.plan.job
        edge = job.stand_on
        if edge == "left":
            return band, tile
        if edge == "right":
            return job.rows - 1 - band, job.columns - 1 - tile
        if edge == "bottom":
            return tile, job.columns - 1 - band
        return job.rows - 1 - tile, band

    def totals(self) -> dict[str, Any] | None:
        """The wall's clay and print time, whole and per tile, or None when the
        count failed or did not reach every tile."""

        try:
            return self._totals()
        except Exception:
            return None

    def _totals(self) -> dict[str, Any] | None:
        from clayline import relief_tiles
        from clayline.emit import DEFAULT_WET_DENSITY_G_CM3

        plan = self.plan
        # Every tile in the order its files are written: the bottom row first,
        # each row from the left (relief_tiles.wall_tiles).
        keys = [(tile.row, tile.column, tile.name) for tile in relief_tiles.wall_tiles(plan)]
        if (
            self._failed
            or len(self._tiles) != len(keys)
            or any((row, column) not in self._tiles for row, column, _name in keys)
        ):
            return None

        def figures(row: int, column: int) -> dict[str, float]:
            tile = self._tiles[(row, column)]
            volume = float(tile["volume_mm3"])
            return {
                "volume_mm3": volume,
                "wet_weight_g": volume / 1000.0 * DEFAULT_WET_DENSITY_G_CM3,
                "print_seconds": float(tile["print_seconds"]),
            }

        # Each tile's figures by its name, the one way the tile card, the clay
        # line and the sheet find them (requested 2026-12-08): a row and
        # column can name another tile once an outline has cut the wall.
        per_tile = {name: figures(row, column) for row, column, name in keys}
        heaviest: dict[str, Any] | None = None
        for name, here in per_tile.items():
            # The first of two equally heavy tiles is kept.
            if heaviest is None or here["wet_weight_g"] > heaviest["wet_weight_g"]:
                heaviest = {"name": name, **here}
        return {
            "tiles": len(per_tile),
            "volume_mm3": sum(t["volume_mm3"] for t in per_tile.values()),
            "wet_weight_g": sum(t["wet_weight_g"] for t in per_tile.values()),
            "print_seconds": sum(t["print_seconds"] for t in per_tile.values()),
            "solid_inside": self.settings.interior == "solid",
            "heaviest": heaviest,
            "per_tile": per_tile,
        }


__all__ = ["DEFAULT_LEAD_IN", "PATTERN_LAYERS", "ClayCounter", "ClaySettings"]
