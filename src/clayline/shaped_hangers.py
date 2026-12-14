"""Cleats and ledges on hexagons, fish scales and wide diamonds (requested 2026-12-07).

Step 6 of docs/plan-shaped-tiles.md, section 8.  Hexagons, fish scales and
wide diamonds print standing on their left or right edge, so each layer is an
upright cut across the tile as it hangs, and the groove runs along the layers
as it does on a rectangle.  A layer's chord changes length up the print, but
every chord holds the tile's upright side: half the height of a hexagon, the
straight side of a fish scale, the flat at a wide diamond's side.  That band
is where the groove goes.  A wide diamond's band is its flat at the points,
whatever its height, so it is that flat that has to be long enough for the
hanger (requested 2026-12-07: shapes that hang on a rail, not flat tiles).
Left to Clayline, that flat is made long enough whenever the wall has room
for it (:func:`flat_for_hanger`).

- **The groove** is today's cleat or ledge back (:func:`clayline.relief_tiles._hanger`)
  for a tile as tall as the band, laid in the band: the lip at the band's
  bottom, the hook and the band of clay above it at the band's top.  On every
  layer the back runs flat from the chord's near end to the groove, round the
  groove, and flat again to the chord's far end, so the groove never leaves a
  layer or cuts a corner.
- **One rail a row:** the groove is set from the band's top, which every tile
  and part tile of a row shares, so one rail passes behind the whole row.
  Only one row reaches into each band, so rows never share a rail.
- **Cut ends:** :mod:`clayline.edge_rails` fits a shared height in the band,
  allowing a groove to run out through an edge while the rail stays inside
  the outline. Where the whole band is too short the wall gets flat backs.
  A row made flat all along hangs on no rail, and
  :func:`rail_tops` says so for it.

Tall diamonds keep flat backs: their layers run across the wall, so a groove
along the back would have no clay under it.

Tiles that change size smoothly stand at their own angle. A sloping layer
can still carry a level groove when the groove fits every chord and the
shift between layers stays within the lean limit. Its rail fits inside the
common span of the groove, which can be shorter than the tile's width.

Every length here is printed, in wall millimetres from the wall's bottom left.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np

from clayline import relief_tiles as rt
from clayline import shaped_tiles as st

FloatArray = np.ndarray

# The shapes that take a cleat or a ledge (plan, section 8); a diamond only
# when it is wide (:func:`takes_hanger`).
HANGER_SHAPES = ("hexagon", "fish_scale", "diamond")
_NAMES = {"hexagon": "hexagons", "fish_scale": "fish scales", "diamond": "wide diamonds"}
# The most part tiles a warning names before it counts the rest.
_NAMED = 4
# How much longer than the hanger's least band a wide diamond's flat is made,
# printed.  The flat is typed, so the least number named is the one most often
# typed: at exactly the least band the lip is one coil, and the coil turning
# into the groove at the flat would lie on the coil coming down the flat's end.
_FLAT_SPARE = 0.5
# The turns of a tile at its own angle standing on its left or right edge
# exactly upright (clayline.smooth_tiles.turn_angle).
_UPRIGHT = (90.0, 270.0)


def takes_hanger(job: rt.TileJob) -> bool:
    """Whether a wall's shape hangs on a rail by the band its layers share:
    hexagons, fish scales and wide diamonds.  Tall diamonds stand on a point's
    flat with their layers running across the wall, so they never do."""

    if job.shape == "diamond":
        return job.diamond_kind == "wide"
    return job.shape in HANGER_SHAPES


def band(tile: rt.Tile) -> tuple[float, float]:
    """The heights on the wall, bottom and top, inside every layer of a tile
    standing on its left or right edge: its layers are upright cuts across it.

    Each side of these outlines rises or falls steadily from one upright end to
    the other, so the tightest cut is at a corner, and the corners are enough.
    """

    points = np.asarray(tile.outline, dtype=np.float64)
    # Turned so each upright cut is a level: up the wall along it, across as the level.
    low, high = st.chords(points[:, ::-1], np.unique(points[:, 0]))
    return float(low.max()), float(high.min())


def grooves_in_band(job: rt.TileJob) -> bool:
    """Whether each tile of a wall has its groove laid in its own band: the
    hexagons, fish scales and wide diamonds that hang, and tiles that change
    size smoothly (requested 2026-12-07)."""

    return takes_hanger(job) or rt.is_smooth(job)


@dataclass(frozen=True)
class _Band:
    """The rectangle shared by the printed chords, in wall coordinates."""

    bottom: float
    top: float
    left: float
    right: float


@lru_cache(maxsize=256)
def _projected_band(tile: rt.Tile, coil: float) -> _Band | None:
    """Level room through the entire printed piece, independent of rail size.

    The chord ends vary linearly between corners. Include the final level
    the mesh actually keeps, since a short tip is left off the print.
    Cache only the outline and four dimensions across hardware edits.
    """
    from clayline.smooth_tiles import _one_chord, level_top
    from clayline.wall_outlines import balance_across

    printed = st._outline_in_print(tile)
    if not _one_chord(printed) or not _one_chord(np.asarray(tile.outline)):
        return None
    kept = level_top(printed, st._LEAST_FLAT_COILS * coil)
    if kept <= 0.0:
        return None
    levels = np.unique(np.clip(printed[:, 1], 0.0, kept))
    a, b = st.chords(printed, levels)
    c, s, start, bed = st._turn_frame(tile)
    ox, oy = start * c + bed * s, start * s - bed * c
    y0, y1 = oy + a * s - levels * c, oy + b * s - levels * c
    bottom = float(np.minimum(y0, y1).max())
    top = float(np.maximum(y0, y1).min())
    if top <= bottom:
        return None
    # At wall height y a bed level z crosses x = ox + ((y-oy)c + z)/s.
    # Keep the wood within both sloping ends at every height. As for cut
    # pieces the support must reach under the balance point for four coils.
    ends = [ox + (y - oy) * c / s for y in (bottom, top)]
    left = max(ends) + min(0.0, kept / s)
    right = min(ends) + max(0.0, kept / s)
    if right - left < 4 * coil or not left <= balance_across(tile.outline) <= right:
        return None
    return _Band(bottom, top, left, right)


def _smooth_band(job: rt.TileJob, tile: rt.Tile, grow: float) -> _Band | None:
    """Preserve an existing upright groove and fit others to the printed chords."""
    if tile.edge not in rt.HANGER_EDGES or tile.angle is None or tile.cut_from is not None:
        return None
    if tile.angle in _UPRIGHT:
        low, high = band(tile)
        if high - low >= rt._hook(job, grow).need - 1e-9:
            left, _, width, _ = tile.box
            return _Band(low, high, left, left + width)
    from clayline.wall_pattern import _turn

    c, s = _turn(tile.angle)
    if not s or abs(c / s) * job.layer_mm > st.lean_reach(job) + 1e-9:
        return None
    return _projected_band(tile, job.coil_mm)


def _groove(job: rt.TileJob, tile: rt.Tile, grow: float) -> rt._Back | None:
    """The hanger's back in its own band, or None where it does not fit."""

    if rt.is_smooth(job):
        room = _smooth_band(job, tile, grow)
        return None if room is None else rt._hanger(job, room.top - room.bottom, grow)[0]
    if tile.angle is not None and tile.angle not in _UPRIGHT:
        return None
    if tile.cut_from is not None:
        from clayline.wall_outlines import hook_layers

        whole = _whole(job, tile)
        back = _groove(job, whole, grow)
        if back is None or tile.edge_channel is not None:
            return back
        groove = back.points[1:-1].copy()
        groove[:, 0] += band(whole)[0]
        # Its layers lay as much of the groove as they reach (requested 2026-12-08).
        return back if hook_layers(job, tile.outline, tile.edge, groove) > 0 else None
    low, high = band(tile)
    back, _why = rt._hanger(job, high - low, grow)
    if tile.rail_shift and back is not None and back.seat is not None:
        return rt._placed(job, high - low, grow, back.seat + tile.rail_shift)
    return back


def _whole(job: rt.TileJob, tile: rt.Tile) -> rt.Tile:
    """The whole tile a cut piece came from, or the tile itself."""

    if tile.cut_from is None:
        return tile
    return replace(tile, outline=tile.cut_from, edge=job.stand_on, cut_from=None)


def groove_on_wall(job: rt.TileJob, tile: rt.Tile, grow: float) -> FloatArray | None:
    """The coil's middle round a tile's groove: (height up the wall, out from the
    wall) from the bottom of the groove's lip to the top of its hook, without
    the flat runs at either end.  None for a tile its hanger does not fit."""

    back = _groove(job, tile, grow)
    if back is None:
        return None
    points = back.points.copy()
    # A cut piece's groove sits where its whole tile's does, so the rail
    # behind the row lines up (requested 2026-12-07).
    if rt.is_smooth(job):
        room = _smooth_band(job, tile, grow)
        assert room is not None
        points[:, 0] += room.bottom
    else:
        points[:, 0] += band(_whole(job, tile))[0]
    return points[1:-1]


def piece_back(plan: rt.WallPlan, tile: rt.Tile) -> FloatArray | None:
    """The clay's own back up a hexagon or fish scale as it hangs, for the 3D view
    (requested 2026-12-07: each piece's groove drawn where its file lays it).

    (height up the wall, out from the wall), printed, from the piece's bottom
    to its top: flat on the wall, and round the groove :func:`level_backs`
    lays on every layer, the coil's outside half a coil nearer the wall than
    its middle (:func:`clayline.relief_tiles.back_face`).  None for a piece
    with no groove, whose back is flat on the wall.
    """

    job = plan.job
    if job.design not in rt.HANGERS:
        return None
    if tile.cut_from is not None:
        from clayline.wall_outlines import piece_groove

        groove = piece_groove(plan, tile)
    elif grooves_in_band(job):
        groove = groove_on_wall(job, tile, plan.grow)
    else:
        # A whole rectangle or level brick on a wall cut by an outline has the
        # back its file is built with: its row's, where that row's rail sits
        # lower, or the one Up the tile placed (requested 2026-12-08).
        from clayline.wall_outlines import whole_groove

        groove = whole_groove(job, tile, rt.back_for(plan, tile), plan.grow)
    if groove is None:
        return None
    half = job.coil_mm / 2.0
    _left, bottom, _width, height = tile.box
    line = np.vstack(((half, half), groove - (bottom, 0.0), (height - half, half)))
    face = rt.back_face(line, half, height)
    face[:, 0] += bottom
    return face


def level_backs(
    plan: rt.WallPlan,
    tile: rt.Tile,
    low: FloatArray,
    high: FloatArray,
    levels: FloatArray | None = None,
) -> FloatArray:
    """Each layer's back of a hexagon or fish scale, [layer, point, along or out],
    in the print frame: from the chord's near end, round the groove, to its far
    end.  ``low`` and ``high`` are where each layer's coil middle starts and
    ends.  A tile its hanger does not fit, or a flat tile, has a flat back,
    half a coil out (clayline.shaped_tiles.build_piece)."""

    job = plan.job
    half = job.coil_mm / 2.0
    count = len(low)
    if job.design not in rt.HANGERS:
        groove = None
    elif tile.cut_from is not None:
        # The outline and the shared rail height decide how far the groove runs.
        from clayline.wall_outlines import piece_groove

        groove = piece_groove(plan, tile)
    else:
        groove = groove_on_wall(job, tile, plan.grow)
    if groove is None:
        back = np.empty((count, 2, 2))
        back[:, 0, 0], back[:, 1, 0] = low, high
        back[:, :, 1] = half
        return back
    if tile.angle is not None and tile.angle not in _UPRIGHT:
        # Invert the wall height at the actual level of every layer, so the
        # lip, rail seat and hook all stay level as the tile hangs.
        assert levels is not None and rt.is_smooth(job)
        c, s, start, bed = st._turn_frame(tile)
        oy = start * s - bed * c
        profile = groove if s > 0 else groove[::-1]
        back = np.empty((count, len(profile) + 2, 2))
        x = (profile[None, :, 0] - oy + levels[:, None] * c) / s
        if (x.min(axis=1) < low - 1e-6).any() or (x.max(axis=1) > high + 1e-6).any():
            raise ValueError(f"The groove of tile {tile.name} runs out of its layers.")
        back[:, 0, 0], back[:, 0, 1] = low, half
        back[:, 1:-1, 0], back[:, 1:-1, 1] = x, profile[:, 1]
        back[:, -1, 0], back[:, -1, 1] = high, half
        return back
    _left, bottom, _width, height = tile.box
    if tile.edge == "right":
        # Standing on its right edge a tile is built from its top edge down.
        inner = np.column_stack((bottom + height - groove[::-1, 0], groove[::-1, 1]))
        on_wall = (bottom + height - high, bottom + height - low)
    elif tile.edge == "left":
        inner = np.column_stack((groove[:, 0] - bottom, groove[:, 1]))
        on_wall = (bottom + low, bottom + high)
    else:
        raise ValueError(f"Tile {tile.name} has its groove across its layers.")
    if tile.cut_from is not None:
        from clayline.wall_outlines import clipped_backs

        fold = rt._FOLD_MM
        start, end = on_wall
        taper = tile.edge_channel is not None and tile.edge_channel.taper_at is not None
        if taper or (start > groove[0, 0] - fold).any() or (end < groove[:, 0].max() + fold).any():
            # A piece the outline cut lays the groove on each layer only as far
            # as that layer reaches, and closes its ends there, so the groove
            # runs out through the cut side (requested 2026-12-08).
            laid = clipped_backs(groove, start, end, half)
            if taper and tile.edge_channel is not None:
                from clayline.edge_rails import taper_back

                if levels is None:
                    levels = np.linspace(0.0, _width, count)
                taper_back(job, tile.edge_channel, levels, start, end, groove, laid)
            if tile.edge == "right":
                laid = laid[:, ::-1].copy()
                laid[:, :, 0] = bottom + height - laid[:, :, 0]
            else:
                laid[:, :, 0] -= bottom
            return laid
    # The groove's lip and the band above it stay at least a coil of clay on
    # every layer, as the planner's band holds them (relief_tiles._hanger: a
    # coil each at the least), and this says so if it ever did not.  Read at
    # the groove's own lowest and highest places: a cleat's hook reaches
    # higher than the groove's last point, its tip.
    if (inner[:, 0].min() - low < -1e-6).any() or (high - inner[:, 0].max() < -1e-6).any():
        raise ValueError(f"The groove of tile {tile.name} runs out of its layers.")
    back = np.empty((count, len(inner) + 2, 2))
    back[:, 0, 0], back[:, 0, 1] = low, half
    back[:, 1:-1] = inner
    back[:, -1, 0], back[:, -1, 1] = high, half
    return back


def groove_breaks(
    plan: rt.WallPlan, tile: rt.Tile, low: FloatArray, high: FloatArray
) -> np.ndarray:
    """The layers of a piece the wall's outline cut after which the next layer
    stops laying its groove's lip or hook whole (requested 2026-12-08), as
    indices into ``low`` and ``high`` (:func:`level_backs`); empty for every
    other tile.  The tile maker steps the piece there within a hair, so no
    layer is printed half way between the two."""

    none = np.zeros(0, dtype=np.int64)
    if plan.job.design not in rt.HANGERS or tile.cut_from is None or len(low) < 2:
        return none
    from clayline.wall_outlines import piece_groove

    groove = piece_groove(plan, tile)
    if groove is None:
        return none
    _left, bottom, _width, height = tile.box
    if tile.edge == "right":
        start, end = bottom + height - high, bottom + height - low
    elif tile.edge == "left":
        start, end = bottom + low, bottom + high
    else:
        return none
    fold = rt._FOLD_MM
    lipped = start <= groove[0, 0] - fold
    hooked = end >= groove[:, 0].max() + fold
    return np.flatnonzero((lipped[1:] != lipped[:-1]) | (hooked[1:] != hooked[:-1]))


def shaped_hanger(
    job: rt.TileJob, shaped: st.ShapedPlan, grow: float
) -> tuple[rt._Back | None, str, float, tuple[str, ...]]:
    """The hanger on a wall of hexagons, fish scales or wide diamonds, as
    :func:`clayline.relief_tiles._hanger` answers for rectangles.

    Answers the back of a whole tile as it hangs, up from its bottom edge (what
    the 3D view draws), or None and the sentence that says why the tiles are
    made flat; the least whole tile's height the hanger needs, printed; and a
    warning for each part tile made flat on its own.  A wide diamond's band is
    its flat at the points (:func:`flat_need`), so its sentence names that.
    """

    hook = rt._hook(job, grow)
    half = job.coil_mm / 2.0
    tiles = shaped.tiles
    if not tiles:
        # The wall has a problem of its own; the hanger is worked for a tile it fits.
        back, why = rt._hanger(job, hook.need, grow)
        return back, why, hook.need, ()
    whole = [tile for tile in tiles if not tile.part] or list(tiles)
    shortest = min(whole, key=lambda tile: band(tile)[1] - band(tile)[0])
    low, high = band(shortest)
    length = high - low
    _left, bottom, _width, height = shortest.box
    # Said of a whole tile, as the page's line names it: a hexagon's band is
    # half its height, whatever its width; a fish scale's round and point take
    # the same height whatever its straight side.  A wide diamond's band is
    # its flat at the points, whatever its height, so the flat is what has to
    # be long enough; the diamond is always taller than its flat.
    whole_h = shaped.whole[1]
    if job.shape == "hexagon":
        tall = 2.0 * hook.need
    elif job.shape == "diamond":
        tall = flat_need(job, grow)
    else:
        tall = hook.need + whole_h - length
    # A rail too thin for the hook is said first, whatever the tiles' size.
    back, why = rt._hanger(job, max(length, hook.need), grow)
    if back is None:
        return None, why, tall, ()
    name = _NAMES[job.shape]
    if job.shape == "diamond" and length < tall - 1e-9:
        groove = (
            f"A {job.design}'s groove runs along the flat at each diamond's side, and on this "
            f"rail it needs that flat at least {rt._least(tall / grow)} mm long"
        )
        if job.point_flat_mm is None:
            # Left to Clayline, the flat is made that long whenever the wall
            # has room for it (relief_tiles.plan_wall), so here it has not.
            fewer = "Fewer rows or a shorter rail" if job.rows > 1 else "A shorter rail"
            why = (
                f"{groove}, more than these diamonds have room for, so they are flat for now. "
                f"{fewer} brings the {job.design} back."
            )
        else:
            why = (
                f"{groove}. These diamonds' flats are {rt._short(length / grow)} mm, so they "
                f"are flat for now. A longer Flat at the points or a shorter rail brings the "
                f"{job.design} back."
            )
        return None, why, tall, ()
    if length < hook.need - 1e-9:
        return (
            None,
            f"A {job.design} on this rail needs {name} at least {rt._least(tall / grow)} mm "
            f"tall, and these are {rt._short(whole_h / grow)} mm, so they are flat for now. "
            f"Fewer rows or a shorter rail brings the {job.design} back.",
            tall,
            (),
        )
    groove = groove_on_wall(job, shortest, grow)
    assert groove is not None
    back = _groove(job, shortest, grow)
    assert back is not None
    points = np.vstack(((half, half), groove - (bottom, 0.0), (height - half, half)))
    seat = None if back.seat is None else back.seat + low - bottom
    notes: tuple[str, ...] = ()
    flat = [tile.name for tile in tiles if _groove(job, tile, grow) is None]
    if flat:
        # A row made flat all along hangs on no rail.
        bare = [
            row + 1
            for row in sorted({tile.row for tile in tiles})
            if all(tile.name in flat for tile in tiles if tile.row == row)
        ]
        notes = (part_tiles_note(job, flat, bare),)
    return rt._Back(points, depth=back.depth, body=back.body, seat=seat), "", tall, notes


def part_tiles_note(
    job: rt.TileJob, flat: list[str], bare: list[int], *, where: str = "edge"
) -> str:
    """The note for part tiles too short for the groove: named, hung without
    one and fixed with adhesive, and the rows that so need no rail.  ``where``
    is "edge" for part tiles at the wall's edges and "outline" for pieces the
    wall's outline cut (requested 2026-12-07)."""

    if len(flat) > _NAMED:
        named = f"{', '.join(flat[:_NAMED])} and {len(flat) - _NAMED} more"
    elif len(flat) > 1:
        named = f"{', '.join(flat[:-1])} and {flat[-1]}"
    else:
        named = flat[0]
    many = len(flat) > 1
    rails = ""
    if bare:
        listed = " and ".join(str(row) for row in bare)
        rails = f" Row {listed} needs no rail."
        if len(bare) > 1:
            rails = f" Rows {listed} need no rail."
    at = (
        f"at the wall's {'edges are' if many else 'edge is'}"
        if where == "edge"
        else f"at the outline {'are' if many else 'is'}"
    )
    return (
        f"The part {'tiles' if many else 'tile'} {named} {at} too short for a {job.design}, so "
        f"{'they hang' if many else 'it hangs'} without one: fix "
        f"{'them' if many else 'it'} to the wall with adhesive.{rails}"
    )


def _listed(names: list[str]) -> str:
    """Names as a warning says them, the first few and a count of the rest."""

    if len(names) > _NAMED:
        return f"{', '.join(names[:_NAMED])} and {len(names) - _NAMED} more"
    if len(names) > 1:
        return f"{', '.join(names[:-1])} and {names[-1]}"
    return names[0]


def smooth_hanger(
    job: rt.TileJob, shaped: st.ShapedPlan, grow: float, tile_h: float
) -> tuple[rt._Back | None, str, tuple[str, ...]]:
    """Plan a level groove on each Smooth piece that can carry the rail."""

    hook = rt._hook(job, grow)
    design = job.design
    tiles = shaped.tiles
    back, why = rt._hanger(job, max(tile_h, hook.need), grow)
    if not tiles:
        # The wall has a problem of its own; the hanger is worked for a tile it fits.
        return back, why, ()
    need = rt._least(hook.need / grow)
    # What keeps the hanger on every tile: In steps only on a shape that splits
    # into four of itself (rectangles and level bricks).  Hexagons in steps
    # hang only the tiles whose band holds the groove, and triangles and
    # leaning bricks have flat backs (requested 2026-12-08), so for them In
    # steps does not keep it on every tile.
    from clayline.graded_shapes import own_path

    keeps = (
        "All the same or In steps keeps"
        if rt.grades(job) and not own_path(job)
        else "All the same keeps"
    )
    hung = [tile.name for tile in tiles if _groove(job, tile, grow) is not None]
    flat = len(tiles) - len(hung)
    if not flat:
        return back, why, ()
    room = (
        f"A level {design} on this rail needs at least {need} mm of height across "
        "the whole groove and a shift between layers within the lean limit."
    )
    if not hung:
        return (
            None,
            f"{room} None of these tiles can carry it, so these tiles are flat for now. "
            f"Try bigger tiles or a shorter rail. {keeps} the {design} on every tile.",
            (),
        )
    first = (
        f"{len(hung):,} of {len(tiles):,} tiles hang on individual short rails"
        if len(hung) > 1
        else f"One of {len(tiles):,} tiles hangs on a short rail"
    )
    rest = f"The other {flat:,} have flat backs" if flat > 1 else "The other tile has a flat back"
    note = f"{first} ({_listed(hung)}). {rest} for magnets or adhesive. {room}"
    return back, why, (note,)


def smooth_rail(plan: rt.WallPlan, tile: rt.Tile) -> tuple[float, float, float] | None:
    """The left end, length and top of a Smooth tile's own rail, in print mm."""

    if plan.job.design not in rt.HANGERS:
        return None
    room = _smooth_band(plan.job, tile, plan.grow)
    if room is None:
        return None
    back, _why = rt._hanger(plan.job, room.top - room.bottom, plan.grow)
    if back is None or back.seat is None:
        return None
    return room.left, room.right - room.left, room.bottom + back.seat


def own_rail_top(plan: rt.WallPlan, tile: rt.Tile) -> float | None:
    """Where the top edge of a tile's own short rail goes on a wall of tiles that
    change size smoothly, printed, up from the wall's bottom: its groove's seat
    laid in its band, as :func:`level_backs` lays the groove (requested
    2026-12-07).  None for a tile with a flat back."""

    job = plan.job
    if job.design not in rt.HANGERS:
        return None
    if rt.is_smooth(job):
        rail = smooth_rail(plan, tile)
        return rail[2] if rail is not None else None
    back = _groove(job, tile, plan.grow)
    if back is None or back.seat is None:
        return None
    return band(tile)[0] + back.seat


def flat_need(job: rt.TileJob, grow: float) -> float:
    """The least flat at the points a wide diamond needs for its hanger, printed:
    its groove runs along that flat, so the flat is the hanger's whole band, and
    a little more so the coil has room to turn into the groove."""

    return rt._hook(job, grow).need + _FLAT_SPARE


def flat_for_hanger(job: rt.TileJob) -> rt.TileJob | None:
    """The job with its flat at the points made as long as its hanger's groove
    needs, fired, for wide diamonds with a cleat or a ledge whose flat is left
    to Clayline, so a hanger chosen hangs on its rail rather than coming out
    flat (requested 2026-12-07).  None for every other wall: a flat typed,
    another shape, or a groove four coils already holds."""

    if job.design not in rt.HANGERS or job.shape != "diamond" or not takes_hanger(job):
        return None
    if job.point_flat_mm is not None or not 0.0 <= job.shrinkage_percent < 50.0:
        return None
    grow = 1.0 / (1.0 - job.shrinkage_percent / 100.0)
    need = flat_need(job, grow)
    # The flat a wide diamond starts with, printed (six_sided_tiles.point_flat).
    if need <= st._LEAST_FLAT_COILS * job.coil_mm + 1e-9:
        return None
    # The number the line under the rail's boxes names, rounded up to the
    # half millimetre the box steps by, so the box and the line agree.
    fired = need / grow
    return replace(job, point_flat_mm=max(math.ceil(fired * 2.0 - 1e-6) / 2.0, fired))


def rail_tops(plan: rt.WallPlan) -> list[float | None]:
    """Where each row's rail's top edge goes, printed, up from the wall's bottom:
    the band's top less what the hook keeps above the rail, the same for every
    tile of the row.  None for a row made flat all along: it hangs on no rail,
    as the warning about its part tiles says (requested 2026-12-07)."""

    job = plan.job
    tops: list[float | None] = []
    for row in range(job.rows):
        pieces = [tile for tile in plan.tiles if tile.row == row]
        holding = [tile for tile in pieces if _groove(job, tile, plan.grow) is not None]
        if not holding:
            tops.append(None)
            continue
        low, _high = band(_whole(job, holding[0]))
        back = _groove(job, holding[0], plan.grow)
        assert back is not None and back.seat is not None
        # The groove's own seat, laid in the band as level_backs lays it.
        tops.append(low + back.seat)
    return tops


__all__ = [
    "HANGER_SHAPES",
    "band",
    "flat_for_hanger",
    "flat_need",
    "groove_on_wall",
    "grooves_in_band",
    "level_backs",
    "own_rail_top",
    "part_tiles_note",
    "piece_back",
    "rail_tops",
    "shaped_hanger",
    "smooth_hanger",
    "smooth_rail",
    "takes_hanger",
]
