"""Tiles whose face may sag as they print (requested 2026-12-07).

A tile prints standing on an edge, layer by layer.  Where its face, the
relief with the wall's Weaves and Images laid on it, sets a coil further from
the coil below it than the clay can hold, the coil is laid partly over
nothing and may sag or droop.  Mesh Mode's own check says so of a print file
(clayline.weave_analysis.analyze_overhang): it measures each point of a layer
from the nearest clay of the layer below, and warns where that is further
than the coil less the overlap the pattern asks of it.

This module measures the wall as it is planned, tile by tile and layer by
layer, from the coil's middle the wall's picture is drawn from, read at the
same places along each layer as the picture, a millimetre or so apart.  Each
place of a layer is measured from the nearest clay of the layer below, along
the layer and out from the wall together (requested 2026-12-08: a steep relief
showed tiles red whose every coil lies on clay).  Where the face climbs
steeply along a layer, the same place of the layer below can be many
millimetres off while the coil below runs right beside it, so comparing the
same place, as both checks did before, overstated the step there.  What is
red is clay that really hangs over nothing: read off the print files
(tests/test_tessellations_risk.py), the tiles named are those with a coil
further from the nearest clay of the layer below than a coil holds.

The clay of the layer below is all of it, as the print file lays it: the
face, the tile's own back and the coil's turns between them at the tile's
edges (found 2026-12-09: where a face presses in towards the back by more
than half the room between them, the back's coil below is nearer than the
face's, and the wall said the face stepped 8 mm where its print file, at the
same least depth, measured the coil 5 mm from the back's coil).  The back
never comes within a coil of the face, so it never saves a coil from sagging;
it only makes the number said the one the print file says.  The turns can: a
coil near a tile's end that lies on the turn below is not said to hang, as
its print file does not say it.

Read a millimetre or so apart, a step that peaks between two places is read a
hair short, so within about 2% of the limit a print file can warn where the
wall shows no red (measured 2026-12-08: a Skip layers Weave of Amplitude 4.03
to 4.08 mm on a 5 mm coil, which the print file reads at its Amplitude and the
wall a hair under the 4 mm limit).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

FloatArray = NDArray[np.float64]

# Mesh Mode's own allowance (clayline.weave_analysis._EPSILON).
_EPSILON = 1e-9
# The overlap Mesh Mode asks of each coil when no pattern is sent
# (clayline.weave_models.PatternSettings.overlap_fraction).
_OVERLAP = 0.2


def sag_limit(coil_mm: float, pattern: Any | None) -> float:
    """How far, printed, a coil may sit from the nearest clay of the coil below
    before it loses the coil under it: the coil less the overlap the pattern
    asks of it."""

    overlap = _OVERLAP if pattern is None else float(pattern.settings.overlap_fraction)
    return float(coil_mm) * (1.0 - overlap)


@dataclass(frozen=True, slots=True)
class Sag:
    """How far one tile's face moves from one layer to the next.

    ``worst`` is the most, printed, any point of a layer sits from the same
    point of the layer below.  ``first`` and ``last`` are the first and last
    layers, counted from 1 as a print file counts them, laid further from the
    layer below than the clay holds, and ``layers`` how many are; all 0 for a
    tile whose every layer holds.
    """

    worst: float
    first: int
    last: int
    layers: int

    @property
    def risky(self) -> bool:
        return self.layers > 0


class SagMeter:
    """Gathers :class:`Sag` for every tile of a wall, a row of tiles at a time."""

    def __init__(self, limit: float) -> None:
        self.limit = float(limit)
        self._tiles: dict[tuple[int, int], Sag] = {}
        # The back of the tile :meth:`loop` is measuring, else None.
        self._back: Any | None = None

    def loop(
        self,
        key: tuple[int, int],
        face: FloatArray,
        back: Any | None,
        inside: Any | None = None,
        spacing: float | None = None,
    ) -> None:
        """Measure one tile as :meth:`tile` does, from all the clay of the layer
        below: ``back`` is the rest of each layer's loop of clay, the tile's
        back as a line of (along, out) points, its coil's middle, along counted
        from the first place and the same on every layer, or a number, a flat
        back that far out along each layer's own clay.  The coil turns from
        the back's ends to the face's at the ends of each layer's clay.  None
        for a tile with no back, a one-line tile.  Taken only with
        ``spacing``, which measures from the nearest clay."""

        self._back = back
        try:
            self.tile(key, face, inside, spacing=spacing)
        finally:
            self._back = None

    def tile(
        self,
        key: tuple[int, int],
        face: FloatArray,
        inside: Any | None = None,
        spacing: float | None = None,
    ) -> None:
        """Measure one tile: ``face`` is its coil's middle as it prints, [layer,
        place], out from the wall; ``inside``, if given, says which places
        each layer lays clay at, [layer, place].  A place is compared only
        where both layers lay clay.

        ``spacing``, the places' distance apart along the layer in mm, makes
        the measure the distance from each place of a layer to the nearest
        clay of the layer below, along the layer and out from the wall
        together (requested 2026-12-08: tiles of a steep relief were shown
        red though every coil lies on clay).  Where the face climbs steeply
        along a layer, the same place of the layer below can be far off while
        the coil below runs right beside it; only clay further than the limit
        from all of the layer below hangs over nothing.  Without it the same
        place is compared."""

        face = np.asarray(face, dtype=np.float64)
        if face.shape[0] < 2:
            self._tiles[key] = Sag(0.0, 0, 0, 0)
            return
        if spacing is not None and spacing > 0.0 and face.shape[1] > 1:
            step = _nearest_below(face, inside, float(spacing), self.limit)
            if self._back is not None:
                step = np.minimum(step, _from_the_back(face, inside, float(spacing), self._back))
        else:
            step = np.abs(np.diff(face, axis=0))
        if inside is not None:
            both = np.asarray(inside[1:], dtype=bool) & np.asarray(inside[:-1], dtype=bool)
            step = np.where(both, step, 0.0)
        # The step up to each layer from the one below it, layer 2 first.
        each = step.max(axis=1)
        over = np.flatnonzero(each > self.limit + _EPSILON)
        worst = float(each.max())
        if len(over):
            self._tiles[key] = Sag(worst, int(over[0]) + 2, int(over[-1]) + 2, len(over))
        else:
            self._tiles[key] = Sag(worst, 0, 0, 0)

    def found(self) -> dict[tuple[int, int], Sag]:
        """Every tile measured, by (row, column) on the wall as it hangs."""

        return dict(self._tiles)


def _nearest_below(
    face: FloatArray, inside: Any | None, spacing: float, limit: float
) -> FloatArray:
    """For each place of each layer from the second, [layer - 1, place], how far
    its coil's middle sits from the nearest point of the layer below's line,
    along the layer and out from the wall: the layer below is a line through
    its places, joined only where both ends lay clay.

    Only clay within ``limit`` along the layer can be nearer than the limit,
    so the line's pieces are looked at that far each way; past them the same
    place's distance stands (it is never nearer than the truth)."""

    count = face.shape[1]
    lays = np.ones(face.shape, dtype=bool) if inside is None else np.asarray(inside, dtype=bool)
    along = np.arange(count, dtype=np.float64) * spacing
    above = face[1:]
    below = face[:-1]
    nearest = np.abs(above - below)
    # Each piece of the layer below's line, from place j to place j + 1.
    starts_out = below[:, :-1]
    runs_out = below[:, 1:] - starts_out
    joined = lays[:-1, :-1] & lays[:-1, 1:]
    reach = int(np.ceil(limit / spacing)) + 1
    for shift in range(-reach, reach):
        # The piece starting ``shift`` places from each place of the layer above.
        first = np.arange(count) + shift
        usable = (first >= 0) & (first < count - 1)
        if not usable.any():
            continue
        index = np.clip(first, 0, count - 2)
        start_along = along[index]
        start_out = starts_out[:, index]
        run_out = runs_out[:, index]
        here_along = along[None, :] - start_along[None, :]
        here_out = above - start_out
        # Where along the piece is nearest, clipped to its two ends.
        length2 = spacing * spacing + run_out * run_out
        t = np.clip((here_along * spacing + here_out * run_out) / length2, 0.0, 1.0)
        gap = np.hypot(here_along - t * spacing, here_out - t * run_out)
        ok = joined[:, index] & usable[None, :]
        nearest = np.where(ok, np.minimum(nearest, gap), nearest)
    return nearest


def _from_segments(
    point_along: FloatArray,
    point_out: FloatArray,
    start: tuple[Any, Any],
    end: tuple[Any, Any],
) -> FloatArray:
    """How far each point is from a straight run of clay from ``start`` to
    ``end`` (each an (along, out) pair of numbers or of arrays that broadcast
    against the points)."""

    run_along = end[0] - start[0]
    run_out = end[1] - start[1]
    here_along = point_along - start[0]
    here_out = point_out - start[1]
    length2 = run_along * run_along + run_out * run_out
    t = np.clip(
        (here_along * run_along + here_out * run_out) / np.maximum(length2, 1e-12), 0.0, 1.0
    )
    return np.hypot(here_along - t * run_along, here_out - t * run_out)


def _from_the_back(face: FloatArray, inside: Any | None, spacing: float, back: Any) -> FloatArray:
    """For each place of each layer from the second, [layer - 1, place], how far
    its coil's middle sits from the layer below's back and the coil's turns
    between that back and the face, along the layer and out from the wall
    (``back`` as :meth:`SagMeter.loop` takes it)."""

    count = face.shape[1]
    lays = np.ones(face.shape, dtype=bool) if inside is None else np.asarray(inside, dtype=bool)
    along = np.arange(count, dtype=np.float64) * spacing
    above = face[1:]
    below = face[:-1]
    point_along = np.broadcast_to(along[None, :], above.shape)
    nearest = np.full(above.shape, np.inf)
    laid = lays[:-1]
    anything = laid.any(axis=1)
    # The first and last places each layer below lays clay at: the face's
    # ends, where the coil turns to the back.
    first = np.argmax(laid, axis=1)
    last = count - 1 - np.argmax(laid[:, ::-1], axis=1)
    rows = np.arange(len(below))
    first_end = (along[first][:, None], below[rows, first][:, None])
    last_end = (along[last][:, None], below[rows, last][:, None])
    if np.ndim(back) == 0:
        out = float(back)
        back_first = (first_end[0], np.full_like(first_end[1], out))
        back_last = (last_end[0], np.full_like(last_end[1], out))
        pieces = [(back_first, back_last)]
    else:
        line = np.asarray(back, dtype=np.float64)
        if len(line) == 0:
            return nearest
        back_first = (
            np.full_like(first_end[0], line[0, 0]),
            np.full_like(first_end[1], line[0, 1]),
        )
        back_last = (
            np.full_like(last_end[0], line[-1, 0]),
            np.full_like(last_end[1], line[-1, 1]),
        )
        pieces = [
            ((line[j, 0], line[j, 1]), (line[j + 1, 0], line[j + 1, 1]))
            for j in range(len(line) - 1)
        ]
    pieces += [(first_end, back_first), (back_last, last_end)]
    for start, end in pieces:
        nearest = np.minimum(nearest, _from_segments(point_along, above, start, end))
    return np.where(anything[:, None], nearest, np.inf)


def _plain(mm: float) -> str:
    """A length to the nearest tenth."""

    return f"{np.floor(mm * 10.0 + 0.5) / 10.0:g}"


def _past(mm: float, limit: float) -> str:
    """A length that passed ``limit``, to the nearest tenth, but never written
    as the limit or less: 4.04 past 4 reads 4.1, never 4."""

    shown = np.floor(mm * 10.0 + 0.5) / 10.0
    if shown <= np.floor(limit * 10.0 + 0.5) / 10.0 + 1e-9:
        shown = np.ceil(mm * 10.0 - 1e-6) / 10.0
    return f"{shown:g}"


def what_brings_it_back(
    pattern: Any | None,
    one: bool = False,
    edges: Any = (),
    turnable: bool = False,
) -> str:
    """What, of what the wall's Weaves and Images are set to, keeps each layer on
    the one below: the settings that move the face from one layer to the next.
    ``one`` says it of one tile.  ``edges`` are the edges the tiles named
    stand on to print (none given reads as the left edge), and ``turnable``
    whether the potter chooses that edge (a wall of rectangles).

    Measured 2026-12-08 on walls through the plan:

    - Skip layers jumps the face the Weave's whole swing at each layer it
      leaves out, on every edge, whatever the Wavelength or the edge, so with
      it on only Skip layers off or a smaller Amplitude is named.
    - Twist turns the wave a share of a cycle from one layer to the next on
      tiles standing on their left or right edge, whatever the Wavelength; on
      the bottom or top edge it runs along each layer and moves nothing
      (clayline.wall_pattern: Twist is one field over the whole wall).
    - A Weave's ridges run level along the wall, so on a tile standing on its
      bottom or top edge they step from one layer to the next: a longer
      Wavelength brings it back, and so does standing it on its left or right
      edge when nothing is twisted.
    - Rotate turns a Weave's ridges on the wall (requested 2026-12-07): at 0
      they run level, as above; at 90 they run up the wall, so they step on
      tiles standing on their left or right edge and move nothing on the
      bottom or top edge; in between, they step on both.  So on the left or
      right edge Rotate nearer 0 brings a turned Weave back, on the bottom or
      top edge Rotate nearer 90, a longer Wavelength on either, and standing
      the tiles on another edge is named only when no Weave is turned.
    - A Weave that moves the face none of these ways is named only when no
      Image is on (its depth may still change up the form); with an Image
      on, the Image's Amplitude is what is named.
    """

    them = "it" if one else "them"
    if pattern is None:
        return f"A shallower relief brings {them} back."
    from clayline.wave import printed_weaves

    weave_one, extras = printed_weaves(pattern)
    weaves = [view for view in (weave_one, *extras) if view.settings.wave_on]
    images = [image for image in pattern.images if image.enabled and image.amplitude > 0.0]
    if not weaves and not images:
        # Weaves and Images that lay nothing leave the relief alone to step.
        return f"A shallower relief brings {them} back."
    standing = set(edges) or {"left"}
    upright = bool(standing & {"left", "right"})
    # Each Weave's turn on the wall, folded into a half turn: how much of its
    # swing runs up the wall (stepping on the left or right edge) and how much
    # along it (stepping on the bottom or top edge).
    turns = [
        np.radians(float(getattr(view.settings, "rotate_deg", 0.0)) % 180.0) for view in weaves
    ]
    up_the_wall = [abs(float(np.sin(turn))) > 1e-6 for turn in turns]
    along_it = [abs(float(np.cos(turn))) > 1e-6 for turn in turns]
    rotated = any(up_the_wall)
    level = any(along_it) and bool(standing & {"bottom", "top"})
    climbing = upright and rotated
    skipped = any(view.settings.layer_skip_enabled for view in weaves)
    # A whole cycle of Twist lays each layer's wave where the last one lay.
    # Twirl (requested 2026-12-10) changes Twist from layer to layer, so its
    # layers never all lie where the last one lay.
    turned = any(
        abs(float(view.settings.twist)) % 1.0 > 1e-9
        or getattr(view.settings, "twirl_mode", None) is not None
        for view in weaves
    )
    twisted = turned and upright
    said: list[str] = []
    if skipped:
        said.append("Skip layers off")
    else:
        if twisted:
            said.append("less Twist")
        if climbing:
            said.append("Rotate nearer 0")
        if level and any(up and along for up, along in zip(up_the_wall, along_it, strict=True)):
            said.append("Rotate nearer 90")
        if level or climbing:
            said.append("a longer Wavelength")
        if level and turnable and not turned and not rotated:
            said.append(f"standing {them} on the Left or Right edge")
    stepping = skipped or twisted or level or climbing
    # The Weave's Amplitude and each Image's are both called Amplitude, so
    # with both on each is said with its own.
    if weaves and (stepping or not images):
        said.append("a smaller Weave Amplitude" if images else "a smaller Amplitude")
    if images:
        said.append("a smaller Image Amplitude")
    words = said[0] if len(said) == 1 else ", ".join(said[:-1]) + " or " + said[-1]
    return f"{words[0].upper()}{words[1:]} brings {them} back."


def tile_sentence(sag: Sag, limit: float) -> str:
    """What the wall view says of one tile that may sag, in the clay's words."""

    where = (
        f"on layer {sag.first}"
        if sag.first == sag.last
        else f"between layers {sag.first} and {sag.last}"
    )
    return (
        f"Here the face steps up to {_past(sag.worst, limit)} mm from one layer to the next "
        f"{where}, more than the {_plain(limit)} mm a coil can hold on the coil below, "
        "so the clay may sag."
    )


def wall_sentence(
    count: int,
    total: int,
    worst: float,
    limit: float,
    pattern: Any | None,
    edges: Any = (),
    turnable: bool = False,
) -> str:
    """The inspector's line counting the tiles that may sag, and what brings
    them back (``edges`` and ``turnable`` as :func:`what_brings_it_back`)."""

    if count == total:
        who, one = ("Every tile", True) if total > 1 else ("This tile", True)
    else:
        who, one = f"{count} {'tile' if count == 1 else 'tiles'}", count == 1
    sags = "is likely to sag as it prints" if one else "are likely to sag as they print"
    return (
        f"{who}, shown in red, {sags}: the face steps up to {_past(worst, limit)} mm from one "
        f"layer to the next, more than the {_plain(limit)} mm a coil can hold on the coil "
        "below. " + what_brings_it_back(pattern, count == 1, edges, turnable)
    )


__all__ = [
    "Sag",
    "SagMeter",
    "sag_limit",
    "tile_sentence",
    "wall_sentence",
    "what_brings_it_back",
]
