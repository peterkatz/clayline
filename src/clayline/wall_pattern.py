"""Weaves and Images on a wall of tiles.

A wall tile from Tessellations prints standing on its left edge: the coil
runs up the wall and the layers step across it.  Each tile's file carries a
short note of where the tile sits on its wall.  With it, Mesh Mode lays any
Weave or Image on the tile's face alone, read at the wall's own coordinates,
so the pattern runs on from one tile to the next and the back, the groove and
the edges stay as they were drawn.

This module writes and reads that note, seats a sliced tile on its wall, says
how far a pattern can move a face, and works a pattern out over a whole wall
for its picture, through the very function that shapes the print.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Any

import numpy as np
from numpy.typing import NDArray

from clayline.models import Bounds, Point
from clayline.wave import (
    evaluate_curve,
    evaluate_wave,
    has_clay_track,
    has_wall_clay,
    layer_skip_scale,
    lean_phase,
    modulate_ring,
    pattern_layer_is_active,
    printed_weaves,
    profile_amplitude_scale,
    shortest_wavelength,
    stretch_turns,
    swell_factor,
    twirl_turns,
    wall_band_values,
    wall_design_phase,
    wall_design_swell,
    wall_design_twirl,
    wall_design_xy,
)
from clayline.weave_models import (
    _WALL_LAYER_TIE,
    FormWarningCode,
    Pattern,
    Ring,
    RingProvenance,
    SlicedForm,
    WallFace,
)

FloatArray = NDArray[np.float64]

# The note's first word, and its version.  It is the whole of a binary STL's
# 80-byte heading, and a comment line near the top of an OBJ.
_NOTE = "clayline-wall-tile/1"
_NOTE_LINE = re.compile(rb"clayline-wall-tile/1((?: +-?[0-9]+(?:\.[0-9]+)?){6})(?=[ \r\n\x00]|$)")
# The second version also says which edge the tile stands on to print and
# whether it is a loop of clay or a one-line tile (with brackets or without).
# It is written only for a tile the first version cannot describe, so every
# tile that stands on its left edge as a loop carries the first version still.
_NOTE_2 = "clayline-wall-tile/2"
_NOTE_LINE_2 = re.compile(
    rb"clayline-wall-tile/2 ([lbrt]) (loop|line|uline)"
    rb"((?: +-?[0-9]+(?:\.[0-9]+)?){6})(?=[ \r\n\x00]|$)"
)
# The third version is for a tile standing at any angle (requested 2026-12-07,
# docs/plan-shaped-tiles.md, section 5): its kind, then the turn from the
# print to the wall in degrees, counter-clockwise, never a mirror image, then
# where the print's corner on the bed sits on the wall, and the rest as the
# first version has them.  A tile whose corner on the bed lies off its wall
# can only carry this one.
_NOTE_3 = "clayline-wall-tile/3"
_NOTE_LINE_3 = re.compile(
    rb"clayline-wall-tile/3 (loop|line|uline)"
    rb"((?: +-?[0-9]+(?:\.[0-9]+)?){7})(?=[ \r\n\x00]|$)"
)
_EDGE_LETTERS = {"left": "l", "bottom": "b", "right": "r", "top": "t"}
_EDGES_BY_LETTER = {letter: edge for edge, letter in _EDGE_LETTERS.items()}
# A loop of clay with a back; a one-line tile; a one-line tile with brackets.
_KINDS = ("loop", "line", "uline")
# An STL's heading holds no more.
_NOTE_BYTES = 80
# No wall is a hundred metres across, and no coil a hand's width.
_MOST_WALL_MM = 100_000.0
_MOST_COIL_MM = 100.0


@dataclass(frozen=True, slots=True)
class WallTileFrame:
    """Where one tile sits on its wall, in printed millimetres.

    ``left`` and ``bottom`` are the tile's own left and bottom edges, from the
    wall's.  ``floor`` is how far out from the wall the middle of the face's
    coil is at the least: nearer than that is the tile's back.  ``coil`` is
    the coil width the tile is drawn for.

    ``edge`` is the tile's edge, as it hangs, that stands on the bed while it
    prints.  ``kind`` is "loop" for a tile that is a loop of clay with a back,
    "line" for a one-line tile and "uline" for a one-line tile with brackets.
    A one-line tile has no back, so its ``floor`` may be under a coil.
    """

    left: float
    bottom: float
    wall_w: float
    wall_h: float
    floor: float
    coil: float
    edge: str = "left"
    kind: str = "loop"
    # A tile standing at its own angle (the third version of the note): the
    # turn from the print to the wall, in degrees, the way its layers run on
    # the wall counter-clockwise from the wall's right.  ``left`` and
    # ``bottom`` are then where the print's corner on the bed sits on the
    # wall, which may be off it.  None for a tile on one of its four edges.
    angle: float | None = None

    def __post_init__(self) -> None:
        numbers = (self.left, self.bottom, self.wall_w, self.wall_h, self.floor, self.coil)
        if not all(math.isfinite(value) for value in numbers):
            raise ValueError("a wall tile's place on its wall must be finite")
        if not (0.0 < self.wall_w <= _MOST_WALL_MM and 0.0 < self.wall_h <= _MOST_WALL_MM):
            raise ValueError("a wall tile's wall needs a size")
        if self.angle is not None:
            if not (math.isfinite(self.angle) and 0.0 <= self.angle < 360.0):
                raise ValueError("a wall tile's turn is from 0 to under 360 degrees")
            # The corner on the bed of a tile turned on its wall is off the
            # wall by less than the tile, and no tile is bigger than its wall.
            if not (
                -self.wall_w <= self.left <= 2.0 * self.wall_w
                and -self.wall_h <= self.bottom <= 2.0 * self.wall_h
            ):
                raise ValueError("a wall tile must sit on its wall")
        elif not (0.0 <= self.left < self.wall_w and 0.0 <= self.bottom < self.wall_h):
            raise ValueError("a wall tile must sit on its wall")
        if self.edge not in _EDGE_LETTERS or self.kind not in _KINDS:
            raise ValueError("a wall tile stands on one of its four edges, as a loop or a line")
        least_floor = 0.0 if self.one_line else self.coil
        if not (0.0 < self.coil <= _MOST_COIL_MM and least_floor <= self.floor <= _MOST_WALL_MM):
            raise ValueError("a wall tile's face must stand off its back")

    @property
    def one_line(self) -> bool:
        return self.kind != "loop"

    @property
    def plain(self) -> bool:
        """Whether the first version of the note says all there is to say."""

        return self.edge == "left" and self.kind == "loop" and self.angle is None


def _number(value: float, places: int = 3) -> str:
    text = f"{value:.{places}f}"
    if places:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in {"", "-0"} else text


def frame_note(frame: WallTileFrame) -> str:
    """The note a tile's file carries: at most 80 plain characters.

    A tile on its left edge that is a loop of clay carries the first version,
    as every tile did before.  Any other carries the second, which is cut to
    fewer places after the point when a very large wall would take it past
    80 characters: an STL's heading holds no more.
    """

    numbers = (frame.left, frame.bottom, frame.wall_w, frame.wall_h, frame.floor, frame.coil)
    if frame.plain:
        return " ".join((_NOTE, *(_number(value) for value in numbers)))
    if frame.angle is not None:
        # The turn keeps its places whatever the lengths give up: half a
        # degree moves a big tile's far end by more than a millimetre.
        turn = _number(frame.angle)
        for places in (3, 2, 1, 0):
            note = " ".join((_NOTE_3, frame.kind, turn, *(_number(v, places) for v in numbers)))
            if len(note) <= _NOTE_BYTES:
                break
        return note
    words = (_NOTE_2, _EDGE_LETTERS[frame.edge], frame.kind)
    for places in (3, 2, 1, 0):
        note = " ".join((*words, *(_number(value, places) for value in numbers)))
        if len(note) <= _NOTE_BYTES:
            break
    return note


def read_frame(body: bytes, filename: str) -> WallTileFrame | None:
    """The note in a tile's file, or None for any other model.

    A binary STL holds it as its heading; an OBJ as a comment among its first
    lines.  A note that does not add up is no note: the model is then read as
    any other is.
    """

    name = filename.lower()
    if name.endswith(".stl"):
        head = body[:80]
    elif name.endswith(".obj"):
        head = body[:2048]
    else:
        return None
    found = _NOTE_LINE.search(head)
    if found is not None:
        try:
            return WallTileFrame(*(float(value) for value in found.group(1).split()))
        except ValueError:
            return None
    found = _NOTE_LINE_3.search(head)
    if found is not None:
        try:
            angle, *numbers = (float(value) for value in found.group(2).split())
            angle %= 360.0
            return WallTileFrame(
                *numbers,
                edge=("top", "left", "bottom", "right")[round(angle / 90.0) % 4],
                kind=found.group(1).decode("ascii"),
                angle=angle,
            )
        except ValueError:
            return None
    found = _NOTE_LINE_2.search(head)
    if found is None:
        return None
    try:
        return WallTileFrame(
            *(float(value) for value in found.group(3).split()),
            edge=_EDGES_BY_LETTER[found.group(1).decode("ascii")],
            kind=found.group(2).decode("ascii"),
        )
    except ValueError:
        return None


def seat_on_wall(sliced: SlicedForm, frame: WallTileFrame, bounds: Bounds) -> SlicedForm:
    """The same sliced tile with every ring knowing its place on the wall.

    ``bounds`` are the placed model's own, so the tile may stand anywhere on
    the bed: its bottom edge and the wall's plane are read off the model, half
    a coil inside its lowest X and Y.
    """

    half = frame.coil / 2.0
    edge_x = bounds.min_x - half
    wall_y = bounds.min_y - half
    if frame.plain:
        layers = tuple(
            replace(
                layer,
                rings=tuple(
                    replace(ring, wall=_face(ring, frame, edge_x, wall_y, sliced.layer_height))
                    for ring in layer.rings
                ),
            )
            for layer in sliced.layers
        )
        return replace(sliced, layers=layers)

    # A tile standing on another edge, or a one-line tile.  Its own length
    # along a layer and its height up the print are read off the model: the
    # coil's middle runs half a coil inside both ends of every layer.
    length = bounds.max_x - bounds.min_x + frame.coil
    rise = bounds.max_z - bounds.min_z
    upright = frame.edge in ("bottom", "top")
    tile_w, tile_h = (length, rise) if upright else (rise, length)
    lines: set[Any] = set()
    seated = []
    for layer in sliced.layers:
        rings = []
        for ring in layer.rings:
            if frame.one_line and not ring.closed:
                ring = _running_back(ring)
                lines.add(ring.provenance)
            wall = _placed_face(ring, frame, edge_x, wall_y, sliced.layer_height, tile_w, tile_h)
            rings.append(replace(ring, wall=wall))
        seated.append(replace(layer, rings=tuple(rings)))
    # Every layer of a one-line tile is open by design: it is not worth a
    # warning on each of them.
    warnings = tuple(
        warning
        for warning in sliced.warnings
        if not (
            warning.code is FormWarningCode.OPEN_RING
            and warning.ring is not None
            and warning.ring in lines
        )
    )
    return replace(sliced, layers=tuple(seated), warnings=warnings)


def wall_places(
    edge: str,
    left: float,
    bottom: float,
    tile_w: float,
    tile_h: float,
    along: FloatArray,
    rise: FloatArray,
) -> tuple[FloatArray, FloatArray]:
    """Where points of a tile standing on ``edge`` sit on the wall as it hangs.

    ``along`` is how far along a layer a point is and ``rise`` how far up the
    print, both from the tile's own corner on the bed; ``left`` and ``bottom``
    are the tile's own edges on the wall and ``tile_w`` and ``tile_h`` its
    size there.  Answers the points' places across the wall and up it.  Each
    edge is a turn of the tile, never a mirror image.
    """

    if edge == "right":
        return left + tile_w - rise, bottom + tile_h - along
    if edge == "bottom":
        return left + tile_w - along, bottom + rise
    if edge == "top":
        return left + along, bottom + tile_h - rise
    return left + rise, bottom + along


def _turn(angle: float) -> tuple[float, float]:
    """cos and sin of a turn in degrees, exact at the quarter turns."""

    quarter = round(angle / 90.0)
    if abs(angle - 90.0 * quarter) < 1e-12:
        return ((1.0, 0.0), (0.0, 1.0), (-1.0, 0.0), (0.0, -1.0))[quarter % 4]
    rad = math.radians(angle)
    return math.cos(rad), math.sin(rad)


def turned_places(
    angle: float, ox: float, oy: float, along: FloatArray, rise: FloatArray
) -> tuple[FloatArray, FloatArray]:
    """Where points of a tile standing at ``angle`` sit on the wall as it hangs.

    ``along`` and ``rise`` are measured from the print's corner on the bed,
    which sits at ``ox``, ``oy`` on the wall.  The turn is
    ``u = ox + along cos + rise sin``, ``v = oy + along sin - rise cos``: its
    determinant is -1, as every edge of :func:`wall_places` has, so the tile
    is turned, never mirrored, and 0, 90, 180 and 270 degrees are its top,
    left, bottom and right edges (docs/plan-shaped-tiles.md, section 5).
    """

    c, s = _turn(angle)
    return ox + along * c + rise * s, oy + along * s - rise * c


def _running_back(ring: Ring) -> Ring:
    """An open ring of a one-line tile, running from the tile's far end to its near one.

    The slicer may start each layer's open line at either end.  Run every one
    the same way, which is the way a loop tile's face runs, so the outward
    side of each is out from the wall.
    """

    if ring.points[0, 0] >= ring.points[-1, 0]:
        return ring
    return replace(
        ring,
        points=ring.points[::-1],
        # An open line's outward side is the right of the way it runs.
        outward_normals=-ring.outward_normals[::-1],
        surface_height_mm=(
            None if ring.surface_height_mm is None else ring.surface_height_mm[::-1]
        ),
    )


def coil_middle(index: int, layer_height: float) -> float:
    """How far up the print the middle of layer ``index``'s coil is, from the
    edge the tile stands on: where the picture of the wall reads each layer,
    and so where its print file reads its Weaves and Images too."""

    return (float(index) + 0.5) * layer_height


def _cut_side(along: FloatArray, out: FloatArray, corner: int, frame: WallTileFrame) -> list[int]:
    """Samples from a cut edge's corner down to the back, crossing the seam if needed."""

    if along[0] != along[-1] or out[0] != out[-1]:
        return []
    count = len(along) - 1  # a loop repeats the seam
    for direction in (-1, 1):
        previous = corner
        run = []
        for _ in range(count):
            i = (previous + direction) % count
            # Only follow a steep descent within the coil at the edge.
            # A slope in the relief never reaches the back.
            if abs(along[i] - along[corner]) > frame.coil / 2.0:
                break
            if out[previous] - out[i] <= abs(along[i] - along[previous]):
                break
            run.append(i)
            if out[i] <= frame.floor - frame.coil:
                return run
            previous = i
    return []


def _loop_face(
    along: FloatArray, out: FloatArray, frame: WallTileFrame
) -> tuple[FloatArray, float]:
    """Each sample's share of the face movement and the face's least clearance."""

    half = frame.coil / 2.0
    # The back stays at least a coil behind the face's floor. Halfway
    # between them separates the two except where they meet at the sides.
    weight = np.where(out >= frame.floor - half, 1.0, 0.0)
    turning = np.zeros(len(along), dtype=bool)
    for edge in (float(along.min()), float(along.max())):
        here = np.abs(along - edge) <= 1e-6
        base = half
        # Where a groove runs out of a cut tile, its last step can leave
        # the back slightly short of the face. Only the corner then lies
        # exactly at the end. Include the tilted side in the turn.
        if out[here].min() >= frame.floor - half:
            side = _cut_side(along, out, int(np.argmax(here)), frame)
            if side:
                here[side] = True
                here[-1] = here[0]
                base = float(out[side[-1]])
        # The side turns back from the face. Taper its movement to zero
        # at the back so the groove stays put.
        turning |= here
        reach = float(out[here].max()) - base
        if reach > 1e-6:
            weight[here] = np.clip((out[here] - base) / reach, 0.0, 1.0)
        else:
            weight[here] = 0.0
    # The sample nearest a corner can fall just short of the face by up to
    # one sample spacing. Read the clearance on the face alone.
    on_face = (weight >= 1.0) & ~turning
    room = float(out[on_face].min()) - frame.floor if on_face.any() else 0.0
    return weight, room


def _placed_face(
    ring: Ring,
    frame: WallTileFrame,
    edge_x: float,
    wall_y: float,
    layer_height: float,
    tile_w: float,
    tile_h: float,
) -> WallFace:
    """Where one ring of a tile standing on any edge, or of a one-line tile, sits on its wall."""

    along = ring.points[:, 0] - edge_x
    out = ring.points[:, 1] - wall_y
    tolerance = 1e-6
    room = 0.0
    if frame.one_line:
        # A one-line tile's whole line is its face.  A bracket carries no
        # pattern and no pattern's clay: each runs straight back from one end
        # of the face, and a sample on it moves by its share of the way from
        # the bracket's back edge to the face, so the bracket stays a straight
        # wall on its own line as the face's end moves.
        weight = np.ones(len(along))
        share = np.ones(len(along))
        if frame.kind == "uline":
            for end in (float(along.min()), float(along.max())):
                here = np.abs(along - end) <= tolerance
                if int(here.sum()) < 2:
                    continue
                weight[here] = 0.0
                low = float(out[here].min())
                reach = float(out[here].max()) - low
                share[here] = np.clip((out[here] - low) / reach, 0.0, 1.0) if reach > 0.0 else 0.0
        push = share[:, np.newaxis] * np.array((0.0, 1.0))
    else:
        weight, room = _loop_face(along, out, frame)
        push = weight[:, np.newaxis] * np.array((0.0, 1.0))
    # Every layer is read at its coil's middle, as the picture of the wall
    # reads it, never at the plane it is sliced at, which is the layer's top:
    # read there, a tile standing on its right edge counted its Twist and
    # Rotate one layer off the tiles beside it, and every tile laid its Images
    # half a layer off the picture (found 2026-12-10).
    rise = coil_middle(ring.provenance.layer_index, layer_height)
    if frame.angle is not None:
        across, up_wall = turned_places(
            frame.angle, frame.left, frame.bottom, along, np.full(len(along), rise)
        )
    else:
        across, up_wall = wall_places(
            frame.edge, frame.left, frame.bottom, tile_w, tile_h, along, np.full(len(along), rise)
        )
    # The layers between the wall's left edge and each sample, less this
    # layer's own count, as a tile on its left edge has them: so the twist of a
    # Weave is one field over the whole wall, whichever edge each tile stood
    # on and whichever way its layers ran.
    offsets = (across - rise) / layer_height
    # A tile at its own angle has every sample's place changing along its
    # layer both ways (plan, section 5).
    each = frame.edge in ("bottom", "top") or frame.angle is not None
    return WallFace(
        along_mm=up_wall,
        push=push,
        weight=weight,
        across_mm=float(across.mean()) if each else float(across[0]),
        layer_offset=float(offsets.mean()) if each else float(offsets[0]),
        wall_w=frame.wall_w,
        wall_h=frame.wall_h,
        room_mm=room,
        across_each_mm=across if each else None,
        layer_offset_each=offsets if each else None,
        project_across=frame.angle is not None,
        one_line=frame.one_line,
        layer_mm=layer_height,
    )


def _face(
    ring: Ring, frame: WallTileFrame, edge_x: float, wall_y: float, layer_height: float
) -> WallFace:
    up = ring.points[:, 0] - edge_x
    out = ring.points[:, 1] - wall_y
    weight, room = _loop_face(up, out, frame)
    return WallFace(
        along_mm=frame.bottom + up,
        push=weight[:, np.newaxis] * np.array((0.0, 1.0)),
        weight=weight,
        # Read at the coil's middle, as _placed_face reads it.
        across_mm=frame.left + coil_middle(ring.provenance.layer_index, layer_height),
        layer_offset=frame.left / layer_height,
        wall_w=frame.wall_w,
        wall_h=frame.wall_h,
        room_mm=room,
        layer_mm=layer_height,
    )


def on_a_wall(sliced: SlicedForm) -> bool:
    """Whether this sliced form is a wall tile seated on its wall."""

    return any(ring.wall is not None for layer in sliced.layers for ring in layer.rings)


def face_room(sliced: SlicedForm) -> float:
    """How far a wall tile's face can move in towards the wall, at the least.

    A tile is drawn that much deeper than its plainest form for the Weaves and
    Images its wall was planned with.  A pattern that moves the face in
    further would press its coil into the coil of the tile's own back.

    A one-line tile has no back, so nothing limits it: the answer is then
    infinite.
    """

    walls = [ring.wall for layer in sliced.layers for ring in layer.rings if ring.wall is not None]
    rooms = [wall.room_mm for wall in walls if not wall.one_line]
    if walls and not rooms:
        return math.inf
    return max(0.0, min(rooms)) if rooms else 0.0


def pattern_swing(pattern: Pattern) -> tuple[float, float]:
    """The most a pattern can move a wall's face in towards the wall, and out from it.

    Both in millimetres as printed, every Weave and Image that prints added
    up as if their deepest and highest points all fell on one spot.  A tile
    is given that much more depth, so no trough ever reaches its back.
    """

    from clayline.image_relief import image_relief_range

    weave_one, extras = printed_weaves(pattern)
    lift = pattern.settings.profile_top_accent if pattern.settings.profile_blend else 1.0
    phases = np.linspace(0.0, 1.0, 1441)
    inward = outward = 0.0
    weaves = ((weave_one, pattern.settings.amplitude), *((e, e.settings.amplitude) for e in extras))
    for view, amplitude in weaves:
        values = np.asarray(evaluate_wave(view, phases), dtype=np.float64)
        reach = amplitude * lift * _most(view.settings)
        outward += reach * max(0.0, float(values.max()))
        inward += reach * max(0.0, -float(values.min()))
    for image in pattern.images:
        if not image.enabled or image.amplitude <= 0.0:
            continue
        low, high = image_relief_range(image)
        reach = image.amplitude * _most(image.settings)
        outward += reach * max(0.0, high)
        inward += reach * max(0.0, -low)
    return inward, outward


def pressed(pattern: Pattern, share: float) -> Pattern:
    """``pattern`` with every Weave's and Image's Amplitude times ``share``.

    How a wall's Weaves and Images are pressed to stand out no further than
    the potter typed (requested 2026-12-08: Stands out at most).  The face
    moves in and out in proportion to the Amplitudes, so the deepest press
    and highest push are ``share`` of what they were.  A share of 1 is the
    pattern itself.
    """

    if share == 1.0:
        return pattern
    share = max(0.0, float(share))
    return replace(
        pattern,
        settings=replace(pattern.settings, amplitude=pattern.settings.amplitude * share),
        extra_weaves=tuple(
            replace(extra, amplitude=extra.amplitude * share) for extra in pattern.extra_weaves
        ),
        images=tuple(replace(image, amplitude=image.amplitude * share) for image in pattern.images),
    )


def _most(settings: Any) -> float:
    return max(1.0, float(settings.follow_lobes), float(settings.follow_coves))


# How near the measure of a wall's swing (wall_swing) comes to the real
# deepest press and highest push, in printed millimetres: never short of
# them, and never more than this over beyond the allowances wall_swing lists
# (Skip layers, fades, Wave depth on the relief's curves and the rise to the
# rim at their fullest, an Image at its darkest and lightest in its box).
# Those allowances can read well over.  A face with no curves, such as a
# blank wall's, takes Wave depth on curves at 1, as it is laid there.
SWING_TOLERANCE_MM = 0.02
# How far across past the wall, or a tile's own samples, the measure reads, in
# layers.  A layer's Weaves count it a few tenths of a layer from where its
# Images read it, and Vase mode's climb carries it up to one layer further.
_SWING_MARGIN_LAYERS = 3.0
# The most pieces of the wall the measure starts from, and the most it ever
# holds at once: past that it stops splitting and answers what it has, which
# is never short of the real depth.
_SWING_START_CELLS = 20_000
_SWING_MOST_CELLS = 400_000
_SWING_MOST_ROUNDS = 48


@dataclass(frozen=True)
class _SwingTerm:
    """One Weave or one Image as the measure reads it.

    ``factor`` is the least and the most one unit of its Amplitude is scaled
    by anywhere on the wall: Skip layers and fades (0 to 1), Wave depth on the
    relief's curves, and a weave's rise to the rim.  A weave's phase is
    ``alpha * up + beta * across + gamma`` (``across`` counted as layers times
    the layer height); an Image moves the face by between ``share[0]`` and
    ``share[1]`` of its Amplitude inside ``box`` (across from, across to, up
    from, up to: None for all of the wall) and not at all outside it.
    """

    kind: str
    on: bool
    amplitude: float
    factor: tuple[float, float]
    curve: tuple[Any, ...] = ()
    # The weave's Sharpness, read with its curve (clayline.wave.evaluate_wave).
    sharp: float = 0.0
    nodes: Any = None
    values: Any = None
    alpha: float = 0.0
    beta: float = 0.0
    gamma: float = 0.0
    share: tuple[float, float] = (0.0, 0.0)
    box: tuple[float, float, float, float] | None = None
    # A leaned or stretched weave's own settings and the wall it is read on:
    # its phase is then read point by point (_shaped_term_phase), not as the
    # straight line alpha, beta and gamma make (requested 2026-12-10).
    shaped: Any = None
    wall: tuple[float, float, float] = (0.0, 0.0, 0.0)


def _shaped_term_phase(term: _SwingTerm, up: Any, across: Any, *, lean: bool = True) -> Any:
    """A leaned or stretched weave's phase at heights ``up`` and places ``across`` a wall.

    As :func:`clayline.wave.shaped_phase` lays it on a wall tile: Stretch on
    the height up the wall (turned by Rotate), Twist across it, Lean last.
    """

    own = term.shaped
    wall_w, wall_h, layer_mm = term.wall
    up = np.asarray(up, dtype=np.float64)
    across = np.asarray(across, dtype=np.float64)
    if own.rotate_design and own.rotate_deg:
        # Swing counts layers from zero. The physical wall coordinates used
        # by a rotated weave are half a coil further across at the same point.
        x, y = wall_design_xy(own.rotate_deg, across + 0.5 * layer_mm, up, wall_w, wall_h)
        return wall_design_phase(own, x, y, wall_w, wall_h, layer_mm, lean=lean)
    twist = _across_turn(own, across, wall_w, layer_mm)
    return _wall_phase(own, up, across, wall_w, wall_h, twist, lean=lean)


def _wall_phase(
    own: Any, up: Any, across: Any, wall_w: float, wall_h: float, twist: Any, *, lean: bool = True
) -> Any:
    """The wall part of shaped_phase, with Twist calculated by the caller.

    Bounds use distances across the wall. The preview counts layers including
    their offsets, preserving the order of operations in ring_phase.
    """

    if own.rotate_deg == 0.0:
        height = up
    else:
        turn = math.radians(own.rotate_deg)
        height = (
            0.5 * wall_h
            + (up - 0.5 * wall_h) * math.cos(turn)
            - (across - 0.5 * wall_w) * math.sin(turn)
        )
    if own.stretch_mode is None:
        run = height / own.wavelength
    else:
        run = (wall_h / own.wavelength) * stretch_turns(own, height / wall_h)
    phase = run + twist
    return lean_phase(own, phase) if lean and own.wave_lean != 0.0 else phase


def _across_turn(own: Any, across: Any, wall_w: float, layer_mm: float) -> Any:
    """Twist's turn so far across a wall, with Twirl's (requested 2026-12-10),
    which runs over the layers across the whole wall as a tile lays it."""

    if own.twirl_mode is None:
        return across * own.twist / layer_mm
    return across * own.twist / layer_mm + twirl_turns(own, across / layer_mm, wall_w / layer_mm)


def _across_turn_span(own: Any, left: Any, width: float, wall_w: float, layer_mm: float) -> Any:
    """The least and the most of :func:`_across_turn` over ``left`` to
    ``left + width``: Twist's at the two sides, Twirl's at the two sides or
    where a Cyclic Twirl turns back, added up, so never too narrow."""

    twists = [(left + dx) * own.twist / layer_mm for dx in (0.0, width)]
    start, end = np.minimum(*twists), np.maximum(*twists)
    if own.twirl_mode is None:
        return start, end
    turned = own.rotate_design and own.rotate_deg != 0.0
    layers = wall_w / layer_mm
    if turned:
        layers = max(1.0, layers)
    a = np.asarray(left, dtype=np.float64) / layer_mm
    b = a + width / layer_mm
    bend = wall_design_twirl if turned else twirl_turns
    ends = [np.asarray(bend(own, x, layers), dtype=np.float64) for x in (a, b)]
    low, high = np.minimum(*ends), np.maximum(*ends)
    if own.twirl_mode == "cyclic":
        # Its turns come back to nothing every 1 / R of the way and are most
        # half-way between.
        steps = 2.0 * own.twirl_repeats / layers
        first = np.ceil((a if turned else np.maximum(a, 0.0)) * steps)
        last = np.floor(b * steps)
        found = first <= last
        both = found & (last > first)
        even = both | (found & (first % 2.0 == 0.0))
        odd = both | (found & (first % 2.0 == 1.0))
        peak = layers * own.twirl_amount / (math.pi * own.twirl_repeats)
        low = np.where(even, np.minimum(low, 0.0), low)
        high = np.where(even, np.maximum(high, 0.0), high)
        low = np.where(odd, np.minimum(low, peak), low)
        high = np.where(odd, np.maximum(high, peak), high)
    return start + low, end + high


def _shaped_term_span(
    term: _SwingTerm, left: Any, bottom: Any, width: float, height: float
) -> tuple[Any, Any]:
    """The least and the most phase a leaned or stretched weave reaches on each piece.

    Stretch and Lean only ever move the phase forward, so the height up the
    wall and its stretched run are least and most at the piece's corners, and
    Twist's part at its two sides across; Lean keeps the order.
    """

    own = term.shaped
    wall_w, wall_h, layer_mm = term.wall
    if own.rotate_design and own.rotate_deg:
        # Enclose the piece in the turned frame before taking the extent of
        # each axis. Stretch is monotone. Twirl can peak between the corners.
        angle = math.radians(own.rotate_deg)
        c, s = abs(math.cos(angle)), abs(math.sin(angle))
        x, y = wall_design_xy(
            own.rotate_deg,
            left + 0.5 * (width + layer_mm),
            bottom + 0.5 * height,
            wall_w,
            wall_h,
        )
        dx, dy = 0.5 * (c * width + s * height), 0.5 * (c * height + s * width)
        least, most = _across_turn_span(own, x - dx - 0.5 * layer_mm, 2 * dx, wall_w, layer_mm)
        if own.stretch_mode is None:
            start = (y - dy) / own.wavelength + least
            end = (y + dy) / own.wavelength + most
        else:
            count = wall_h / own.wavelength
            start = count * stretch_turns(own, (y - dy) / wall_h) + least
            end = count * stretch_turns(own, (y + dy) / wall_h) + most
    else:
        corners = [
            _shaped_term_phase(term, bottom + dy, left + dx, lean=False)
            - _across_turn(own, left + dx, wall_w, layer_mm)
            for dx in (0.0, width)
            for dy in (0.0, height)
        ]
        least, most = _across_turn_span(own, left, width, wall_w, layer_mm)
        start = np.minimum.reduce(corners) + least
        end = np.maximum.reduce(corners) + most
    if own.wave_lean != 0.0:
        start, end = lean_phase(own, start), lean_phase(own, end)
    return start, end


@dataclass(frozen=True)
class _SwingMeasure:
    """A wall's measured swing, with the pieces it was measured on.

    ``low`` holds, for each term and each piece of the wall, the least one unit
    of the term's Amplitude moves the face there; ``high`` the most.  Each is
    one partition of the measured region, so with any Amplitudes the least of
    ``amplitudes @ low`` is never above the real deepest press, nor the most
    of ``amplitudes @ high`` below the real highest push.
    """

    inward: float
    outward: float
    terms: tuple[_SwingTerm, ...]
    low: Any
    high: Any


def _times(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    products = (a[0] * b[0], a[0] * b[1], a[1] * b[0], a[1] * b[1])
    return min(products), max(products)


def _depth_on_curves(settings: Any, curves: bool = True) -> tuple[float, float]:
    """The least and the most Wave depth on the relief's curves scales a weave by.

    A face with no curves lays every Weave and Image at 1, whatever Wave
    depth on curves is set to (clayline.wave.wall_face_has_curves).
    """

    if not curves:
        return 1.0, 1.0
    lobes, coves = float(settings.follow_lobes), float(settings.follow_coves)
    return min(1.0, lobes, coves), max(1.0, lobes, coves)


def _swing_terms(
    pattern: Pattern, wall_w: float, wall_h: float, layer_mm: float, curves: bool = True
) -> tuple[_SwingTerm, ...]:
    """Every Weave (Weave 1 first, then each extra weave in its place) and
    every Image, as :func:`clayline.wave.modulate_ring` moves a wall's face
    with them.  ``curves`` is whether the face has curves for Wave depth on
    curves to follow."""

    from clayline.image_relief import image_relief_range, single_image_height_mm

    settings = pattern.settings
    rise = (0.0, float(settings.profile_top_accent)) if settings.profile_blend else (1.0, 1.0)
    middle_up, middle_across = 0.5 * wall_h, 0.5 * wall_w
    terms: list[_SwingTerm] = []
    for view in pattern.weave_views():
        own = view.settings
        # A weave switched off prints nothing: its Amplitude counts as none
        # (_amplitudes), and its own wave gives its slider's far end.
        curve = view.wave
        faded = bool(own.fade_in_layers or own.fade_out_layers)
        sometimes = own.layer_skip_enabled or faded
        factor = _times(
            _times(rise, (0.0 if sometimes else 1.0, 1.0)), _depth_on_curves(own, curves)
        )
        turn = math.radians(own.rotate_deg)
        nonlinear = (
            own.wave_lean != 0.0 or own.stretch_mode is not None or own.twirl_mode is not None
        )
        wavelength = float(shortest_wavelength(own, wall=True))
        if own.rotate_deg == 0.0:
            alpha, beta, gamma = 1.0 / wavelength, own.twist / layer_mm, 0.0
        elif own.rotate_design:
            c, s = math.cos(turn), math.sin(turn)
            alpha = c / wavelength + s * own.twist / layer_mm
            beta = -s / wavelength + c * own.twist / layer_mm
            gamma = (
                middle_up / wavelength
                + own.twist * (middle_across / layer_mm - 0.5)
                - alpha * middle_up
                - beta * (middle_across - 0.5 * layer_mm)
            )
            if nonlinear:
                # These slopes only size the pieces for a varying phase.
                # Opposing rates might cancel at the centre but not elsewhere.
                bend = abs(own.twirl_amount) if own.twirl_mode is not None else 0.0
                lateral = (abs(own.twist) + bend) / layer_mm
                alpha = abs(c) / wavelength + abs(s) * lateral
                beta = abs(s) / wavelength + abs(c) * lateral
            if own.swell_mode is not None:
                factor = _times(factor, (1.0 - abs(own.swell_amount), 1.0))
        else:
            alpha = math.cos(turn) / wavelength
            beta = -math.sin(turn) / wavelength + own.twist / layer_mm
            gamma = (
                middle_up * (1.0 - math.cos(turn)) + middle_across * math.sin(turn)
            ) / wavelength
        terms.append(
            _SwingTerm(
                kind="weaves",
                on=bool(own.wave_on),
                amplitude=float(own.amplitude),
                factor=factor,
                curve=tuple(curve),
                sharp=float(own.wave_sharp),
                nodes=np.array([point.u for point in curve], dtype=np.float64),
                values=np.array([point.value for point in curve], dtype=np.float64),
                alpha=alpha,
                beta=beta,
                gamma=gamma,
                # Twirl's turn across the wall bends, so it is measured the
                # way a leaned or stretched weave is (requested 2026-12-10).
                shaped=own if nonlinear else None,
                wall=(float(wall_w), float(wall_h), float(layer_mm)),
            )
        )
    for image in pattern.images:
        low, high = image_relief_range(image)
        own = image.settings
        sometimes = own.layer_skip_enabled or bool(own.fade_in_layers or own.fade_out_layers)
        factor = _times((0.0 if sometimes else 1.0, 1.0), _depth_on_curves(own, curves))
        box = None
        if image.placement != "repeat" and (image.source_id or image.data_base64):
            # The Image's own box on the wall, as clayline.image_relief.
            # evaluate_image places it, as the least rectangle holding it.
            height = single_image_height_mm(image)
            c, s = (
                math.cos(math.radians(image.rotation_deg)),
                math.sin(math.radians(image.rotation_deg)),
            )
            lean = math.tan(math.radians(image.skew_deg)) if image.skew_deg else 0.0
            across, up = [], []
            for u, v in ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)):
                a, b = (u - 0.5) * image.width_mm, (v - 0.5) * height
                x, vertical = c * a - s * b, s * a + c * b
                x -= lean * vertical
                across.append(x + (image.offset_around_deg / 360.0 + 0.5) * wall_w)
                up.append(vertical + image.offset_height_mm + middle_up)
            # A layer's Image is read a little across from where its Weaves
            # count it, so the box is taken that much larger.
            margin = _SWING_MARGIN_LAYERS * layer_mm
            box = (min(across) - margin, max(across) + margin, min(up), max(up))
        terms.append(
            _SwingTerm(
                kind="images",
                on=bool(image.enabled) and image.amplitude > 0.0,
                amplitude=float(image.amplitude),
                factor=factor,
                share=(min(0.0, low), max(0.0, high)),
                box=box,
            )
        )
    return tuple(terms)


def _curve_span(term: _SwingTerm, start: FloatArray, end: FloatArray) -> tuple[Any, Any]:
    """The least and the most a weave's wave is between two phases.

    The wave is a shape-keeping cubic through its points, so between two of
    them it never goes past either: the least and the most are at the two
    ends or at a point between them.  Sharpened, each piece still keeps
    inside its two ends (clayline.wave._curve), so the same holds.
    """

    ends = np.asarray(evaluate_curve(term.curve, np.concatenate((start, end)), sharp=term.sharp))
    low = np.minimum(ends[: len(start)], ends[len(start) :])
    high = np.maximum(ends[: len(start)], ends[len(start) :])
    for node, value in zip(term.nodes, term.values, strict=True):
        inside = node + np.ceil(start - node) <= end
        low = np.where(inside & (value < low), value, low)
        high = np.where(inside & (value > high), value, high)
    whole = end - start >= 1.0
    if whole.any():
        low[whole] = float(term.values.min())
        high[whole] = float(term.values.max())
    return low, high


def _unit_bounds(factor: tuple[float, float], low: Any, high: Any, *, most: bool) -> Any:
    """The least (or the most) one unit of Amplitude gives, the factor anywhere in its span."""

    products = (factor[0] * low, factor[0] * high, factor[1] * low, factor[1] * high)
    return np.maximum.reduce(products) if most else np.minimum.reduce(products)


def _piece_units(
    terms: tuple[_SwingTerm, ...],
    left: FloatArray,
    bottom: FloatArray,
    width: float,
    height: float,
    *,
    most: bool,
) -> FloatArray:
    """For each term, the least (or most) one unit of it moves the face on each piece.

    Pieces span ``width`` across and ``height`` up from their ``left`` and
    ``bottom``.
    """

    units = np.zeros((len(terms), len(left)), dtype=np.float64)
    for row, term in enumerate(terms):
        if term.kind == "weaves" and term.shaped is not None:
            low, high = _curve_span(term, *_shaped_term_span(term, left, bottom, width, height))
            units[row] = _unit_bounds(term.factor, low, high, most=most)
        elif term.kind == "weaves":
            middle = term.alpha * (bottom + 0.5 * height) + term.beta * (left + 0.5 * width)
            middle = middle + term.gamma
            reach = 0.5 * (abs(term.alpha) * height + abs(term.beta) * width)
            low, high = _curve_span(term, middle - reach, middle + reach)
            units[row] = _unit_bounds(term.factor, low, high, most=most)
        else:
            value = _times(term.factor, term.share)[1 if most else 0]
            if term.box is None:
                units[row] = value
            else:
                a0, a1, u0, u1 = term.box
                inside = (left <= a1) & (left + width >= a0) & (bottom <= u1)
                inside &= bottom + height >= u0
                units[row] = np.where(inside, value, 0.0)
    return units


def _point_units(
    terms: tuple[_SwingTerm, ...], across: FloatArray, up: FloatArray, *, most: bool
) -> FloatArray:
    """The same at single points: what the measure's bound is there."""

    units = np.zeros((len(terms), len(across)), dtype=np.float64)
    for row, term in enumerate(terms):
        if term.kind == "weaves":
            if term.shaped is not None:
                phase = _shaped_term_phase(term, up, across)
            else:
                phase = term.alpha * up + term.beta * across + term.gamma
            wave = np.asarray(evaluate_curve(term.curve, phase, sharp=term.sharp), dtype=np.float64)
            units[row] = _unit_bounds(term.factor, wave, wave, most=most)
        else:
            value = _times(term.factor, term.share)[1 if most else 0]
            if term.box is None:
                units[row] = value
            else:
                a0, a1, u0, u1 = term.box
                inside = (across >= a0) & (across <= a1) & (up >= u0) & (up <= u1)
                units[row] = np.where(inside, value, 0.0)
    return units


def _extreme(
    terms: tuple[_SwingTerm, ...],
    amplitudes: FloatArray,
    region: tuple[float, float, float, float],
    *,
    most: bool,
) -> tuple[float, FloatArray]:
    """The least (or the most) the pattern's bound reaches on ``region``, and its pieces.

    Splits the region into pieces, bounds each from its span of every wave's
    phase, and keeps splitting only the pieces that could still hold the
    answer, until the answer is known to within SWING_TOLERANCE_MM.  The
    answer is never short of the bound's own extreme.  The pieces answered
    are given back, each term's unit bounds on each.
    """

    sign = 1.0 if most else -1.0
    a0, a1, u0, u1 = region
    span_across, span_up = max(a1 - a0, 1e-9), max(u1 - u0, 1e-9)
    steep_up = max((abs(t.alpha) for t in terms if t.kind == "weaves"), default=0.0)
    steep_across = max((abs(t.beta) for t in terms if t.kind == "weaves"), default=0.0)
    # Start from pieces a quarter of a wave long each way, or fewer, larger
    # ones on a large wall.
    width = min(span_across, 0.25 / steep_across) if steep_across > 0.0 else span_across
    height = min(span_up, 0.25 / steep_up) if steep_up > 0.0 else span_up
    grow = math.sqrt(max(1.0, (span_across / width) * (span_up / height) / _SWING_START_CELLS))
    columns = max(1, math.ceil(span_across / (width * grow)))
    rows = max(1, math.ceil(span_up / (height * grow)))
    width, height = span_across / columns, span_up / rows
    left, bottom = np.meshgrid(
        a0 + width * np.arange(columns, dtype=np.float64),
        u0 + height * np.arange(rows, dtype=np.float64),
    )
    left, bottom = left.ravel(), bottom.ravel()
    # How much of each term's span one unit of size across, and up, spreads.
    spread_across = sum(
        abs(a) * max(abs(t.factor[0]), abs(t.factor[1])) * abs(t.beta)
        for a, t in zip(amplitudes, terms, strict=True)
        if t.kind == "weaves"
    )
    spread_up = sum(
        abs(a) * max(abs(t.factor[0]), abs(t.factor[1])) * abs(t.alpha)
        for a, t in zip(amplitudes, terms, strict=True)
        if t.kind == "weaves"
    )
    best = -math.inf
    answered: list[FloatArray] = []
    for round_ in range(_SWING_MOST_ROUNDS):
        units = _piece_units(terms, left, bottom, width, height, most=most)
        bound = sign * (amplitudes @ units)
        seen = sign * (
            amplitudes @ _point_units(terms, left + 0.5 * width, bottom + 0.5 * height, most=most)
        )
        best = max(best, float(seen.max()))
        settled = bound <= best + SWING_TOLERANCE_MM
        answered.append(units[:, settled])
        left, bottom = left[~settled], bottom[~settled]
        if not len(left):
            break
        if round_ == _SWING_MOST_ROUNDS - 1 or 2 * len(left) > _SWING_MOST_CELLS:
            answered.append(units[:, ~settled])
            break
        # Split each piece left in two, the way its waves change the most.
        if spread_across * width >= spread_up * height:
            width *= 0.5
            left, bottom = np.concatenate((left, left + width)), np.concatenate((bottom, bottom))
        else:
            height *= 0.5
            left, bottom = np.concatenate((left, left)), np.concatenate((bottom, bottom + height))
    pieces = np.concatenate(answered, axis=1)
    return float(sign * (sign * (amplitudes @ pieces)).max()), pieces


def _swing_region(
    wall_w: float,
    wall_h: float,
    layer_mm: float,
    region: tuple[float, float, float, float] | None,
    reach: bool = False,
) -> tuple[float, float, float, float]:
    margin = _SWING_MARGIN_LAYERS * layer_mm
    # The whole wall.  A tile standing on its bottom or top edge is sliced in
    # whole layers, and its last layer goes on when half a layer or more is
    # left (clayline.slice_form), so it may sit up to half a layer past the
    # wall's edge, and its face is read there (tried 2026-12-08: a tile
    # 42.77 mm tall in the top row of tiles that change size smoothly laid its
    # face 0.73 mm above the wall).  So the wall is read half a layer past its
    # top and bottom too.
    edge = 0.5 * layer_mm
    whole = (-margin, wall_w + margin, -edge, wall_h + edge)
    if region is None:
        return whole
    # A tile's own samples: up the wall each is read where it is, and across
    # as far past them as the wall itself is read.  Never further than the
    # wall is read: a tile at the wall's edge would read its own margin past
    # the wall's, where no tile lays anything, and find a depth the wall was
    # never planned for.
    a0, a1, u0, u1 = region
    if reach:
        # Tiles read in a frame smaller than themselves, one cell of a wall
        # whose pattern is the same on every tile (requested 2026-12-08):
        # read wherever they are, as far past them as the wall is read.
        return (a0 - margin, a1 + margin, u0 - edge, u1 + edge)
    return (
        max(a0 - margin, whole[0]),
        min(a1 + margin, whole[1]),
        max(u0, whole[2]),
        min(u1, whole[3]),
    )


def _amplitudes(terms: tuple[_SwingTerm, ...]) -> FloatArray:
    return np.array([t.amplitude if t.on else 0.0 for t in terms], dtype=np.float64)


@lru_cache(maxsize=8)
def _measure(
    pattern: Pattern,
    wall_w: float,
    wall_h: float,
    layer_mm: float,
    region: tuple[float, float, float, float] | None,
    curves: bool = True,
    reach: bool = False,
) -> _SwingMeasure:
    terms = _swing_terms(pattern, wall_w, wall_h, layer_mm, curves)
    amplitudes = _amplitudes(terms)
    read = _swing_region(wall_w, wall_h, layer_mm, region, reach)
    lowest, low = _extreme(terms, amplitudes, read, most=False)
    highest, high = _extreme(terms, amplitudes, read, most=True)
    return _SwingMeasure(
        inward=max(0.0, -lowest),
        outward=max(0.0, highest),
        terms=terms,
        low=low,
        high=high,
    )


def wall_swing(
    pattern: Pattern,
    *,
    wall_w: float,
    wall_h: float,
    layer_mm: float,
    region: tuple[float, float, float, float] | None = None,
    curves: bool = True,
    reach: bool = False,
) -> tuple[float, float]:
    """How far a pattern really moves a wall's face in towards the wall, and out from it.

    Measured over the whole wall, or ``region`` of it (across from, across
    to, up from, up to, printed millimetres from the wall's bottom left), on
    the face as :func:`clayline.wave.modulate_ring` lays it on every tile and
    layer there: each weave's Rotate, Twist and wavelength, read at its place
    on the wall, so two weaves' troughs add up only where they meet on this
    wall (requested 2026-12-08: the shallowest wall covering possible).
    Skip layers, fades, Wave depth on the relief's curves and the rise to the
    rim are each taken at their fullest where that presses further, and an
    Image at its darkest and lightest anywhere inside its own box.  With
    ``curves`` False, for a face with no curves such as a blank wall's, Wave
    depth on curves is taken at 1, as the face is laid (requested 2026-12-08:
    the shallowest wall covering possible).  The answer is never short of the
    real deepest press and highest push, and over by at most
    SWING_TOLERANCE_MM beyond those allowances; it is no more than
    :func:`pattern_swing`, which adds the extremes as if all fell on one spot.
    Both in printed millimetres.  ``reach`` reads ``region`` wherever it is,
    even past the wall: the tiles of a wall whose pattern is the same on every
    tile are each read in one cell of it (requested 2026-12-08).
    """

    found = _measure(
        pattern, float(wall_w), float(wall_h), float(layer_mm), region, bool(curves), bool(reach)
    )
    return found.inward, found.outward


def tile_swing(pattern: Pattern, sliced: SlicedForm) -> tuple[float, float]:
    """:func:`wall_swing` over the part of its wall one seated tile covers.

    The answer is never more than the whole wall's by over SWING_TOLERANCE_MM,
    so a tile planned for its wall's swing is never refused for its own.  A
    tile whose face has no curves on any layer, as on a blank wall, takes Wave
    depth on curves at 1, as its face is laid and as its wall was planned.
    The Weaves and Images laid the same on every tile (marked ``wall_cell``)
    are measured over the tile's place in its pattern cell, the others over
    its place on the wall, the two added (requested 2026-12-09).
    """

    from clayline.same_pattern import marks_any, split_laid

    if not marks_any(pattern):
        return _face_swing(pattern, sliced, cell=False)
    across, same = split_laid(pattern)
    inward, outward = _face_swing(same, sliced, cell=True)
    if lays_anything(across):
        more_in, more_out = _face_swing(across, sliced, cell=False)
        inward, outward = inward + more_in, outward + more_out
    return inward, outward


def _face_swing(pattern: Pattern, sliced: SlicedForm, cell: bool) -> tuple[float, float]:
    """:func:`tile_swing` read on each ring's face, or with ``cell`` on its
    face in its pattern cell where it has one.  Wave depth on curves is read
    off the tile's own face either way."""

    from clayline.wave import wall_face_has_curves

    across: list[float] = []
    up: list[float] = []
    sizes = None
    curves = False
    for layer in sliced.layers:
        for ring in layer.rings:
            wall = ring.wall
            if wall is None:
                continue
            curves = curves or wall_face_has_curves(ring)
            if cell and wall.cell is not None:
                wall = wall.cell
            sizes = (wall.wall_w, wall.wall_h, wall.layer_mm or sliced.layer_height)
            offsets = np.atleast_1d(
                wall.layer_offset if wall.layer_offset_each is None else wall.layer_offset_each
            )
            counted = (offsets + float(ring.provenance.layer_index)) * sizes[2]
            places = np.atleast_1d(
                wall.across_mm if wall.across_each_mm is None else wall.across_each_mm
            )
            across.extend((float(counted.min()), float(counted.max())))
            across.extend((float(places.min()), float(places.max())))
            up.extend((float(np.min(wall.along_mm)), float(np.max(wall.along_mm))))
    if sizes is None:
        return 0.0, 0.0
    region = (min(across), max(across), min(up), max(up))
    return wall_swing(
        pattern,
        wall_w=sizes[0],
        wall_h=sizes[1],
        layer_mm=sizes[2],
        region=region,
        curves=curves,
    )


def amplitude_most(
    pattern: Pattern,
    inward: float | None,
    outward: float | None,
    both: float | None,
    *,
    wall_w: float,
    wall_h: float,
    layer_mm: float,
    curves: bool = True,
    region: tuple[float, float, float, float] | None = None,
    reach: bool = False,
) -> dict[str, list[float | None]]:
    """How far each Weave's and each Image's Amplitude can go on a wall, printed.

    ``inward`` is how far the face may be pressed in, ``outward`` how far it
    may be pushed out and ``both`` how far the two together, each as the
    wall's tile leaves room for (None where nothing limits it).  Every other
    Weave and Image keeps its own Amplitude, so the answer for one is what the
    rest leave it: the far end of its slider fills the tile (requested
    2026-12-07).  Worked out on the pieces :func:`wall_swing` measured this
    wall on, less the measure's own tolerance, so the far end is never a depth
    the plan turns down.  ``curves`` is as the plan measured the wall with.
    None for a Weave or an Image that moves the face nowhere.  Weaves come
    Weave 1 first, then each extra weave in its place; Images in their place.
    ``region`` and ``reach`` are :func:`wall_swing`'s.
    """

    found = _measure(
        pattern, float(wall_w), float(wall_h), float(layer_mm), region, bool(curves), bool(reach)
    )
    amplitudes = _amplitudes(found.terms)
    low, high = found.low, found.high
    total_low, total_high = amplitudes @ low, amplitudes @ high
    most: dict[str, list[float | None]] = {"weaves": [], "images": []}
    for row, term in enumerate(found.terms):
        own_low, own_high = low[row], high[row]
        rest_low = total_low - amplitudes[row] * own_low
        rest_high = total_high - amplitudes[row] * own_high
        down, up = own_low < 0.0, own_high > 0.0
        limits = []
        if inward is not None and down.any():
            room = inward - SWING_TOLERANCE_MM
            limits.append(float(np.min((room + rest_low[down]) / -own_low[down])))
        if outward is not None and up.any():
            room = outward - SWING_TOLERANCE_MM
            limits.append(float(np.min((room - rest_high[up]) / own_high[up])))
        if both is not None and (down.any() or up.any()):
            limits.append(
                _most_together(
                    both - 2.0 * SWING_TOLERANCE_MM, own_low, rest_low, own_high, rest_high
                )
            )
        # Rounded down to the slider's tenth, so its far end always fits.
        tenths = math.floor(max(0.0, min(limits)) * 10.0 + 1e-9) if limits else None
        most[term.kind].append(None if tenths is None else tenths / 10.0)
    return most


def _most_together(
    room: float, own_low: Any, rest_low: Any, own_high: Any, rest_high: Any
) -> float:
    """The largest Amplitude at which the deepest press and the highest push
    together fit ``room``.  Both grow with the Amplitude past where they fit,
    so the answer is found by halving."""

    def needs(amplitude: float) -> float:
        deepest = max(0.0, float(np.max(-(rest_low + amplitude * own_low))))
        highest = max(0.0, float(np.max(rest_high + amplitude * own_high)))
        return deepest + highest

    if needs(0.0) > room:
        return 0.0
    fits, too_far = 0.0, 1.0
    while needs(too_far) <= room:
        fits, too_far = too_far, 2.0 * too_far
        if too_far > 1e6:
            return fits
    for _ in range(60):
        middle = 0.5 * (fits + too_far)
        fits, too_far = (middle, too_far) if needs(middle) <= room else (fits, middle)
    return fits


def lays_anything(pattern: Pattern) -> bool:
    """Whether a pattern moves a wall's face or changes its clay anywhere."""

    return pattern_swing(pattern) != (0.0, 0.0) or _changes_flow(pattern)


def _changes_flow(pattern: Pattern) -> bool:
    weave_one, extras = printed_weaves(pattern)
    if any(has_clay_track(view) or has_wall_clay(view) for view in (weave_one, *extras)):
        return True
    flat = {1.0}
    return any(
        image.enabled
        and bool(image.source_id or image.data_base64)
        and (
            {point.value for point in image.extrusion} != flat
            or image.flow_lobes != 1.0
            or image.flow_coves != 1.0
        )
        for image in pattern.images
    )


def _direct_depth(settings: Any, projected: bool) -> bool:
    """Whether depth can be evaluated at the wall coordinates alone."""

    return (
        settings.follow_lobes == settings.follow_coves == 1.0
        and (
            (projected and settings.wall_rhythm)
            or not (
                settings.layer_skip_enabled or settings.fade_in_layers or settings.fade_out_layers
            )
        )
        and not settings.profile_blend
        and not settings.z_blend
    )


def _preview_depth(
    moved: FloatArray,
    surface: FloatArray,
    weaves: tuple[Pattern, ...],
    images: tuple[Any, ...],
    up: FloatArray,
    levels: FloatArray,
    layers: NDArray[np.intp],
    lefts: FloatArray,
    bottom: float,
    layer_mm: float,
    wall_w: float,
    wall_h: float,
    places: tuple[FloatArray, FloatArray] | None,
    projected: bool,
) -> bool:
    """Lay independent samples together, without constructing thousands of rings.

    Use the same wave and image samplers as modulate_ring. Keep each addition
    to the original surface in print order, including its rounding. Neither
    the picture nor the clay estimate consumes extra print corner points.
    """

    from clayline.image_relief import evaluate_image

    if not all(_direct_depth(w.settings, projected) for w in weaves) or not all(
        _direct_depth(image.settings, projected) for image in images
    ):
        return False
    # Limit temporary image and phase arrays even for very wide walls.
    batch = max(1, 65536 // (surface.shape[1] * surface.shape[2]))
    for start in range(0, len(layers), batch):
        rows = slice(start, start + batch)
        layer = layers[rows, None, None]
        heights = levels[layer]
        if places is None:
            along = bottom + up
            across = lefts[None, :, None] + heights
            offsets = lefts[None, :, None] / layer_mm
        else:
            across, along = places[0][rows], places[1][rows]
            offsets = (across - heights) / layer_mm
        turns = offsets + layer
        result = surface[rows].copy()
        for weave in weaves:
            own = weave.settings
            if not own.wave_on or not own.amplitude:
                continue
            turned = own.rotate_design and own.rotate_deg != 0.0
            if turned:
                x, y = wall_design_xy(own.rotate_deg, across, along, wall_w, wall_h)
                phase = wall_design_phase(own, x, y, wall_w, wall_h, layer_mm)
            else:
                twist = turns * own.twist
                if own.twirl_mode:
                    twist = twist + twirl_turns(own, turns, wall_w / layer_mm)
                phase = _wall_phase(own, along, turns * layer_mm, wall_w, wall_h, twist)
            wave = evaluate_wave(weave, phase)
            depth = own.amplitude
            if own.swell_mode and turned:
                depth = depth * wall_design_swell(own, x, y, wall_w, wall_h)
            elif own.swell_mode:
                if own.swell_axis == "up":
                    # WallFace.wall_layer counts the coil middle, not its edge.
                    x = across if places is None else across.mean(axis=2, keepdims=True)
                    n = max(1, round(wall_w / layer_mm))
                    at = (np.clip(np.floor(x / layer_mm + _WALL_LAYER_TIE), 0, n - 1) + 0.5) / n
                    if places is not None:
                        # Match ring_curvature_scales: a slanted or horizontal
                        # layer samples different places across the same wall.
                        crosses = np.ptp(across, axis=2, keepdims=True) > 0.0
                        if crosses.any():
                            at = np.where(crosses, across / wall_w, at)
                else:
                    at = along / wall_h
                depth = depth * swell_factor(own, at)
            if own.wall_rhythm:
                depth = depth * wall_band_values(own, across, wall_w, layer_mm)
            result += depth * wave
        if images:
            displacement = np.zeros_like(result)
            for image in images:
                relief, footprint = evaluate_image(
                    image,
                    across / wall_w - 0.5,
                    along - 0.5 * wall_h,
                    wall_w,
                    wall_w,
                    joins_round=False,
                )
                depth = image.amplitude
                if image.wall_rhythm:
                    depth = depth * wall_band_values(image.settings, across, wall_w, layer_mm)
                displacement += depth * relief * footprint
            result += displacement
        moved[rows] = result - surface[rows]
    return True


def wall_field(
    pattern: Pattern,
    *,
    up: FloatArray,
    surface: FloatArray,
    levels: FloatArray,
    lefts: FloatArray,
    bottom: float,
    layer_mm: float,
    wall_w: float,
    wall_h: float,
    places: tuple[FloatArray, FloatArray] | None = None,
    flow: bool = False,
    layer_index: Any = None,
    patterns: Any = None,
    face_lifts: list[float] | None = None,
    cell_size: tuple[float, float] | None = None,
    cell_lefts: Any = None,
    cell_bottoms: Any = None,
    cell_places: tuple[FloatArray, FloatArray] | None = None,
    project_across: Sequence[bool] | None = None,
) -> Any:
    """How far a pattern moves the face of one row of tiles out from the wall.

    ``surface`` is the middle of the coil before the pattern, indexed [layer
    of a tile, tile across the row, position up the tile]; the answer has its
    shape, in printed millimetres.  ``up`` are those positions from a tile's
    bottom edge, ``levels`` the layers' heights from its left edge, ``lefts``
    the tiles' left edges on the wall and ``bottom`` the row's bottom edge.

    For tiles standing on another edge, worked out on the wall turned so that
    edge is the left one (clayline.relief_tiles.print_frame), ``places`` are
    where every one of those samples sits on the wall as it hangs: across it
    and up it, each with ``surface``'s shape.  The pattern is read there.

    Independent samples can be evaluated together for the picture.
    When variable flow or per-ring rhythm or curvature is needed, each layer goes through
    :func:`clayline.wave.modulate_ring` as the ring it prints as.

    ``flow`` True answers ``(moved, multiplier)``: each point's clay
    multiplier as well, for the wall's clay count (requested 2026-12-07).
    ``layer_index`` lays only those layers, each as the layer it is:
    ``surface`` (and ``places``) then hold just those layers, in that order,
    while ``levels`` holds every layer of the tile.

    A wall whose Weaves and Images are laid tile by tile (requested
    2026-12-09, clayline.same_pattern) hands ``patterns``, each tile's own,
    and with ``cell_size`` each tile's place in its pattern cell: its left
    edge and bottom (``cell_lefts``, ``cell_bottoms``), or with ``places`` its
    samples' places there (``cell_places``).  A Weave or Image laid the same on
    every tile reads the cell, the others the wall.
    """

    count_here, count_tiles, count_up = surface.shape
    count_layers = count_here if layer_index is None else len(levels)
    index = range(count_here) if layer_index is None else [int(i) for i in layer_index]
    moved = np.zeros_like(surface)
    multiplier = np.ones_like(surface) if flow else None
    own = None if patterns is None else list(patterns)
    if count_up < 2 or (
        not lays_anything(pattern)
        if own is None
        else not any(lays_anything(each) for each in {id(p): p for p in own}.values())
    ):
        return (moved, multiplier) if flow else moved
    kinds = {id(pattern): pattern} if own is None else {id(each): each for each in own}
    if len(kinds) == 1 and face_lifts is None and count_tiles:
        # Tile repeat can be paused. Read the placement the planner chose,
        # and use a batch only when every effect reads the same coordinates.
        common = next(iter(kinds.values()))
        first, rest = printed_weaves(common)
        weaves = (first, *rest)
        images = tuple(i for i in common.images if i.enabled)
        in_cell = {w.settings.wall_cell for w in weaves} | {i.wall_cell for i in images}
        use_cell = in_cell == {True} and cell_size is not None
        if (
            len(in_cell) == 1
            and (not use_cell or cell_places is not None)
            and (not flow or not _changes_flow(common))
            and _preview_depth(
                moved,
                surface,
                weaves,
                images,
                up,
                levels,
                np.asarray(index, dtype=np.intp),
                lefts,
                bottom,
                layer_mm,
                cell_size[0] if use_cell else wall_w,
                cell_size[1] if use_cell else wall_h,
                cell_places if use_cell else places,
                not use_cell and project_across is not None and all(project_across),
            )
        ):
            return (moved, multiplier) if flow else moved
    # Each pattern's rhythm, extra weaves and profile, worked out once a layer.
    _weave_one, extras = printed_weaves(pattern)
    along = float(bottom) + up
    span = float(up[-1] - up[0])
    u = (up - up[0]) / span
    u[0], u[-1] = 0.0, 1.0
    straight_out = np.tile(np.array((0.0, 1.0)), (count_up, 1))
    whole = np.ones(count_up)
    for here, layer in enumerate(index):
        each_kind = {}
        for key, kind in kinds.items():
            kind_extras = extras if kind is pattern else printed_weaves(kind)[1]
            each_kind[key] = (
                _rhythm(kind, layer, count_layers),
                tuple(_rhythm(extra, layer, count_layers) for extra in kind_extras),
                profile_amplitude_scale(
                    float(levels[layer]), float(levels[0]), float(levels[-1]), kind.settings
                ),
                kind_extras,
            )
        for tile in range(count_tiles):
            laid = pattern if own is None else own[tile]
            scale, extra_scales, profile, laid_extras = each_kind[id(laid)]
            before = surface[here, tile]
            cell = None
            if cell_size is not None and cell_places is None:
                cell_left = float(cell_lefts[tile])
                cell = WallFace(
                    along_mm=float(cell_bottoms[tile]) + up,
                    push=straight_out,
                    weight=whole,
                    across_mm=float(cell_left + levels[layer]),
                    layer_offset=cell_left / layer_mm,
                    wall_w=cell_size[0],
                    wall_h=cell_size[1],
                    layer_mm=layer_mm,
                )
            elif cell_size is not None and cell_places is not None:
                cell_across = cell_places[0][here, tile]
                cell_offsets = (cell_across - float(levels[layer])) / layer_mm
                cell = WallFace(
                    along_mm=cell_places[1][here, tile],
                    push=straight_out,
                    weight=whole,
                    across_mm=float(cell_across.mean()),
                    layer_offset=float(cell_offsets.mean()),
                    wall_w=cell_size[0],
                    wall_h=cell_size[1],
                    across_each_mm=cell_across,
                    layer_offset_each=cell_offsets,
                    layer_mm=layer_mm,
                )
            if places is None:
                face = WallFace(
                    along_mm=along,
                    push=straight_out,
                    weight=whole,
                    across_mm=float(lefts[tile] + levels[layer]),
                    layer_offset=float(lefts[tile]) / layer_mm,
                    wall_w=wall_w,
                    wall_h=wall_h,
                    layer_mm=layer_mm,
                    cell=cell,
                )
            else:
                across_here = places[0][here, tile]
                offsets = (across_here - float(levels[layer])) / layer_mm
                face = WallFace(
                    along_mm=places[1][here, tile],
                    push=straight_out,
                    weight=whole,
                    across_mm=float(across_here.mean()),
                    layer_offset=float(offsets.mean()),
                    wall_w=wall_w,
                    wall_h=wall_h,
                    across_each_mm=across_here,
                    layer_offset_each=offsets,
                    project_across=project_across is not None and project_across[tile],
                    layer_mm=layer_mm,
                    cell=cell,
                )
            ring = Ring(
                provenance=RingProvenance(layer, 0),
                z=float(levels[layer]),
                points=np.column_stack((up, before)),
                outward_normals=straight_out,
                u=u,
                closed=False,
                is_hole=False,
                circumference=span,
                signed_area=0.0,
                centroid=Point(0.0, 0.0),
                layer_count=count_layers,
                wall=face,
            )
            # A weave whose Skip layers run along the wall counts this layer
            # from the wall's edge, as its print file does (requested
            # 2026-12-10).
            if laid.settings.wall_rhythm:
                scale = layer_skip_scale(ring, laid.settings, layer, count_layers)
            if any(extra.settings.wall_rhythm for extra in laid_extras):
                extra_scales = tuple(
                    layer_skip_scale(ring, extra.settings, layer, count_layers)
                    if extra.settings.wall_rhythm
                    else extra_scale
                    for extra, extra_scale in zip(laid_extras, extra_scales, strict=True)
                )
            after = modulate_ring(
                ring,
                laid,
                layer_coordinate=float(layer),
                pattern_scale=scale,
                profile_scale=profile,
                extra_pattern_scales=extra_scales,
                include_corners=False,
            )
            moved[here, tile] = after.points[:, 1] - before
            if multiplier is not None:
                multiplier[here, tile] = after.extrusion_multiplier
    if face_lifts is not None:
        moved += np.asarray(face_lifts)[None, :, None]
    return (moved, multiplier) if flow else moved


def _rhythm(weave: Pattern, layer: int, count: int) -> float:
    """A weave's Skip layers on one layer of a tile, as a layered wall counts them."""

    if not weave.settings.layer_skip_enabled:
        return 1.0
    return 1.0 if pattern_layer_is_active(weave.settings, layer, count) else 0.0


__all__ = [
    "WallTileFrame",
    "face_room",
    "frame_note",
    "lays_anything",
    "on_a_wall",
    "pattern_swing",
    "read_frame",
    "seat_on_wall",
    "turned_places",
    "wall_field",
    "wall_places",
]
