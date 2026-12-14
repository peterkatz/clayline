"""Carry a level rail through the cut ends of a row of shaped tiles.

A rail needs clearance for its cross section. A tile needs more clay above
and below the rail to hang by itself. Keep those tests separate: a trimmed
hook can still clear the same piece of wood as the tile next to it.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace

import numpy as np

from clayline import relief_tiles as rt
from clayline import shaped_hangers as sh
from clayline import shaped_tiles as st
from clayline import wall_outlines as wo


@dataclass(frozen=True)
class _End:
    tile: rt.Tile
    across: np.ndarray
    low: np.ndarray
    high: np.ndarray
    balance: float

    def channel(
        self, plan: rt.WallPlan, top: float, marks: tuple[float, float, float]
    ) -> rt.EdgeChannel | None:
        job = plan.job
        coil = job.coil_mm
        half = coil / 2
        lip, hook, tip = marks
        low, high = self.low, self.high
        # Work from the edge standing on the bed. The wood can continue only
        # as far as the entire rail is behind the outline. Never bridge a
        # bite out of the edge, or lay a fresh lip over an open groove.
        covered = (low - half <= top - job.rail_height_mm * plan.grow) & (high + half >= top)
        count = int(np.logical_and.accumulate(covered).sum())
        if count < 2:
            return None
        start, end = float(self.across[0]), float(self.across[count - 1])
        if abs(end - start) < coil:
            return None
        lipped = low <= lip - rt._FOLD_MM
        hooked = high >= hook + rt._FOLD_MM
        regains = np.flatnonzero((lipped[1:] & ~lipped[:-1]) | (hooked[1:] & ~hooked[:-1]))
        # On a pointed end the lower cut can climb right through the return
        # of the hook. Recess the back before that happens, so the end of
        # a layer never crosses the wood. Do the same for a top falling
        # through the lip faster than the next coil can follow it.
        run = np.abs(self.across - start)
        rising = low >= tip - rt._FOLD_MM
        falling = high <= lip + rt._FOLD_MM
        # On a nearly vertical cut the short end of the loop can move
        # several coils between layers. Thin the back *before* that happens
        # so the end of the next loop stays over the face or back below it.
        ahead = run + job.layer_mm
        fast = np.maximum(np.interp(ahead, run, low) - low, high - np.interp(ahead, run, high))
        steep = fast > 0.7 * coil
        turn = np.flatnonzero(rising | steep)
        refill = float(run[count - 1] + job.layer_mm)
        if steep.any():
            refill = max(refill, float(run[np.flatnonzero(steep)[-1]] + job.layer_mm))
        taper = None
        if falling.any() and not rising.any():
            last_lip = np.flatnonzero(falling)[0]
            if high[last_lip] - low[last_lip] < coil:
                # The end of the groove meets a pointed corner. Fill the
                # back in past the wood before the loop becomes too short.
                taper = refill
            elif steep.any():
                # Until the cut reaches the lip the middle of the loop
                # already lies in the recess. Keep the hook for that run.
                taper = float(run[last_lip])
        elif len(turn):
            taper = float(run[turn[0]])
        if len(regains):
            # A small piece joined to a neighbour can briefly cross the lip
            # again past the end of the wood. Recess the back before that
            # point instead of restarting the lip over empty space.
            if regains[0] < count:
                return None
            limit = float(run[regains[0]] - job.layer_mm)
            taper = limit if taper is None else min(limit, taper)
        # There must still be room for the hook at the inside of this piece.
        if taper is not None and taper * _slope(job) < rt._hook(job, plan.grow).groove:
            return None
        # As for hook_layers, only a continuous run from the bed beneath
        # the balance point, at least four coils long, counts as support.
        full = lipped & hooked & covered
        if taper is not None:
            full &= (taper - run) * _slope(job) >= rt._hook(job, plan.grow).groove
        held = int(np.logical_and.accumulate(full).sum())
        span = float(run[held - 1]) if held else 0.0
        supported = span >= max(4 * coil, abs(self.balance - start))
        return rt.EdgeChannel(min(start, end), max(start, end), taper, refill, supported)


def _slope(job: rt.TileJob) -> float:
    """Change of depth per mm up the print, within the coil's lean limit."""

    return min(0.18, 0.85 * job.lean_coils) * job.coil_mm / job.layer_mm


def _row(plan: rt.WallPlan, tiles: list[rt.Tile]) -> list[rt.Tile]:
    """Choose one height inside the upright band shared by the whole row."""

    job = plan.job
    ends: dict[str, list[_End]] = {}
    bed = wo._bed(job)
    for tile in tiles:
        if tile.cut_from is None:
            continue
        # Stand on the inside of either end of the row. The first edge the
        # layout found can make the lip grow back as the layers climb.
        for edge, outline in wo.upright_choices(job, tile, bed):
            across, low, high = wo._upright_layers(job, outline, edge)
            upright = replace(tile, edge=edge, outline=outline)
            ends.setdefault(tile.name, []).append(
                _End(upright, across, low, high, wo.balance_across(outline))
            )
    if not ends:
        return tiles
    bands = [sh.band(sh._whole(job, tile)) for tile in tiles]
    bottom = max(low for low, _ in bands)
    height = min(high for _, high in bands) - bottom
    back, _ = rt._hanger(job, height, plan.grow)
    if back is None or back.seat is None:
        return tiles
    # A shaped row shares both edges of its band. A row with unmatched
    # bands has no common translation of all its existing grooves.
    if any(abs(low - bottom) + abs(high - bottom - height) > 1e-5 for low, high in bands):
        return tiles
    first, last = rt.seat_span(job, height, plan.grow, lip_coils=1.25)
    last -= job.coil_mm / 4
    first = max(first, rt.tips_below(job, plan.grow, back.points, height, wo.deepest(plan)))
    shifts = [0.0]
    if first < last:
        shifts.extend(np.linspace(first - back.seat, last - back.seat, 9).tolist())
    initial = wo._marks(back.points[1:-1] + np.array([bottom, 0.0]))
    best: tuple[int, float] = (-1, -1.0)
    chosen: dict[str, rt.Tile] = {}
    move = 0.0
    for shift in shifts:
        marks = (initial[0] + shift, initial[1] + shift, initial[2] + shift)
        candidates = {}
        channels = []
        for name, choices in ends.items():
            best_end = (-1, -1.0)
            selected = None
            for edge in choices:
                channel = edge.channel(plan, bottom + back.seat + shift, marks)
                if channel is None:
                    continue
                quality = (int(channel.supported), channel.right - channel.left)
                if quality > best_end:
                    candidates[name] = replace(edge.tile, edge_channel=channel)
                    selected, best_end = channel, quality
            if selected is not None:
                channels.append(selected)
        # Preserve usable hooks first, then extend the rail. Ties keep the
        # standard height so an untouched row doesn't drift.
        score = (
            sum(channel.supported for channel in channels),
            sum(channel.right - channel.left for channel in channels),
        )
        if score > best:
            best, chosen, move = score, candidates, shift
    return [replace(chosen.get(t.name, t), rail_shift=move) for t in tiles]


def fit(plan: rt.WallPlan) -> rt.WallPlan:
    """Apply an outline's cut once, before the preview, sheet and export split."""

    job = plan.job
    if (
        job.tile_sizes != "same"
        or not sh.takes_hanger(job)
        or job.outline == "rectangle"
        or job.design not in rt.HANGERS
        or not plan.ok
    ):
        return plan
    rows: dict[int, list[rt.Tile]] = defaultdict(list)
    for tile in (*plan.tiles, *plan.gap_tiles):
        rows[tile.row].append(tile)
    fitted = {t.name: t for row in rows.values() for t in _row(plan, row)}
    return replace(
        plan,
        tiles=tuple(fitted[t.name] for t in plan.tiles),
        gap_tiles=tuple(fitted[t.name] for t in plan.gap_tiles),
    )


def tallest(plan: rt.WallPlan, maximum: float) -> float:
    """Re-fit the shared height when quoting a taller rail on cut hexagons.

    Testing only the existing lip underestimates the available space on a
    curved edge. Hold the layout and print directions fixed.
    """

    target = {t.name for t in plan.tiles if t.cut_from and wo.keeps_groove(plan, t)}
    rows: dict[int, list[rt.Tile]] = defaultdict(list)
    for tile in (*plan.tiles, *plan.gap_tiles):
        rows[tile.row].append(replace(tile, rail_shift=0.0, edge_channel=None))
    cuts = [row for row in rows.values() if any(t.name in target for t in row)]

    def fits(height: float) -> bool:
        trial = replace(plan, job=replace(plan.job, rail_height_mm=height))
        return all(
            wo.keeps_groove(trial, t) for row in cuts for t in _row(trial, row) if t.name in target
        )

    low = plan.job.rail_height_mm
    high = max(low, maximum)
    if fits(high):
        return high
    while high - low > 0.08:
        middle = (low + high) * 0.5
        if fits(middle):
            low = middle
        else:
            high = middle
    return low


def taper_back(
    job: rt.TileJob,
    channel: rt.EdgeChannel,
    levels: np.ndarray,
    low: np.ndarray,
    high: np.ndarray,
    groove: np.ndarray,
    backs: np.ndarray,
) -> None:
    """Trim each coil at a sloping plane on the last layers of an edge tile.

    Intersect both flanks of the groove with the plane. Simply shortening
    the tip of a 45 degree hook would put the next coil over the hollow.
    Past the rail, let the back thicken again to keep a loop at the tip.
    """

    top = channel.taper_at
    if top is None:
        return
    depth = float(groove[:, 1].max())
    slope = _slope(job)
    plane = depth - (top - levels) * slope
    for k in np.flatnonzero(plane > job.coil_mm / 2 + 1e-8):
        path = backs[k]
        z = plane[k]
        if levels[k] >= top:
            path[:, 0] = np.linspace(low[k], high[k], len(path))
            # Do not grow back into the rail. Where the outline still
            # covers the wood the channel must stay at least its full depth.
            clear = max(top, channel.refill_at)
            path[:, 1] = max(job.coil_mm / 2, depth - max(0.0, levels[k] - clear) * slope)
            continue
        inside = np.flatnonzero(path[:, 1] >= z)
        if not len(inside):
            path[:, 0] = np.linspace(low[k], high[k], len(path))
            path[:, 1] = z
            continue
        first, last = int(inside[0]), int(inside[-1])
        if first:
            a, b = path[first - 1], path[first]
            path[:first] = a + (b - a) * ((z - a[1]) / (b[1] - a[1]))
            path[0] = [low[k], z]
        if last < len(path) - 1:
            a, b = path[last], path[last + 1]
            path[last + 1 :] = a + (b - a) * ((z - a[1]) / (b[1] - a[1]))
            path[-1] = [high[k], z]


def sections(
    plan: rt.WallPlan, tile: rt.Tile, columns: int
) -> list[tuple[float, list[list[float]]]]:
    """Vertical cuts through a trimmed back for the wall viewer, in fired mm.

    A single profile extruded over the bounding box would fill in a corner
    or close a groove that runs out of the piece. Use the same clipped coil
    paths as the tile file, including the retreat at a tapered end.
    """

    left, bottom, width, height = tile.box
    half = plan.job.coil_mm / 2
    outline = np.asarray(tile.outline)
    pitch = plan.wall_w / columns
    sample = (np.arange(int(left / pitch), int((left + width) / pitch) + 1) + 0.5) * pitch
    sample = sample[(sample > left) & (sample < left + width)]
    # Keep every bend of the outline. Do not make two strips at the same
    # single-precision x in the viewer.
    across = np.unique(np.concatenate((outline[:, 0], sample)))
    _, keep = np.unique((across / plan.grow).astype(np.float32), return_index=True)
    across = across[keep]
    low, high = st.chords(outline[:, ::-1], across)
    if tile.edge == "right":
        top = bottom + height
        lines = sh.level_backs(
            plan, tile, top - high + half, top - low - half, left + width - across
        )[:, ::-1].copy()
        lines[:, :, 0] = top - lines[:, :, 0]
    else:
        lines = sh.level_backs(plan, tile, low - bottom + half, high - bottom - half, across - left)
        lines[:, :, 0] += bottom
    result = []
    for x, lo, hi, line in zip(across, low, high, lines, strict=True):
        face = rt.back_face(line - (lo, 0.0), half, hi - lo)
        face[:, 0] += lo
        face = np.round(face / plan.grow, 6)
        distinct = np.any(np.diff(face.astype(np.float32), axis=0) != 0, axis=1)
        result.append((float(x / plan.grow), face[np.r_[True, distinct]].tolist()))
    return result
