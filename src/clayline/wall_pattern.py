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
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
from numpy.typing import NDArray

from clayline.models import Bounds, Point
from clayline.wave import (
    evaluate_curve,
    has_clay_track,
    has_wall_clay,
    modulate_ring,
    pattern_layer_is_active,
    printed_weaves,
    profile_amplitude_scale,
)
from clayline.weave_models import (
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
            wall = _placed_face(
                ring, frame, edge_x, wall_y, bounds.min_z, sliced.layer_height, tile_w, tile_h
            )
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


def _placed_face(
    ring: Ring,
    frame: WallTileFrame,
    edge_x: float,
    wall_y: float,
    low_z: float,
    layer_height: float,
    tile_w: float,
    tile_h: float,
) -> WallFace:
    """Where one ring of a tile standing on any edge, or of a one-line tile, sits on its wall."""

    along = ring.points[:, 0] - edge_x
    out = ring.points[:, 1] - wall_y
    half = frame.coil / 2.0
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
        weight = np.where(out >= frame.floor - half, 1.0, 0.0)
        for edge in (float(along.min()), float(along.max())):
            here = np.abs(along - edge) <= tolerance
            reach = float(out[here].max()) - half
            if reach > tolerance:
                weight[here] = np.clip((out[here] - half) / reach, 0.0, 1.0)
            else:
                weight[here] = 0.0
        on_face = weight >= 1.0
        room = float(out[on_face].min()) - frame.floor if on_face.any() else 0.0
        push = weight[:, np.newaxis] * np.array((0.0, 1.0))
    rise = float(ring.z) - low_z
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
        one_line=frame.one_line,
        layer_mm=layer_height,
    )


def _face(
    ring: Ring, frame: WallTileFrame, edge_x: float, wall_y: float, layer_height: float
) -> WallFace:
    up = ring.points[:, 0] - edge_x
    out = ring.points[:, 1] - wall_y
    half = frame.coil / 2.0
    # The back never comes within a coil of the face's own floor, so halfway
    # between them tells the two apart whatever the slicer's samples fall on.
    weight = np.where(out >= frame.floor - half, 1.0, 0.0)
    # The coil turns at the tile's bottom and top edges, each a straight run
    # from the back to the face.  A sample there moves by its share of the way
    # out, so the edge stays straight as the face's end moves.
    tolerance = 1e-6
    for edge in (float(up.min()), float(up.max())):
        here = np.abs(up - edge) <= tolerance
        reach = float(out[here].max()) - half
        if reach > tolerance:
            weight[here] = np.clip((out[here] - half) / reach, 0.0, 1.0)
        else:
            weight[here] = 0.0
    # The back's coil never comes nearer the face than the floor less a coil,
    # so a face may come in as far as the floor and still lie beside it.
    on_face = weight >= 1.0
    room = float(out[on_face].min()) - frame.floor if on_face.any() else 0.0
    return WallFace(
        along_mm=frame.bottom + up,
        push=weight[:, np.newaxis] * np.array((0.0, 1.0)),
        weight=weight,
        across_mm=frame.left + float(ring.z),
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
        values = np.asarray(evaluate_curve(view.wave, phases), dtype=np.float64)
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


def _most(settings: Any) -> float:
    return max(1.0, float(settings.follow_lobes), float(settings.follow_coves))


def amplitude_most(
    pattern: Pattern, inward: float | None, outward: float | None, both: float | None
) -> dict[str, list[float | None]]:
    """How far each Weave's and each Image's Amplitude can go on a wall, printed.

    ``inward`` is how far the face may be pressed in, ``outward`` how far it
    may be pushed out and ``both`` how far the two together, each as the
    wall's tile leaves room for (None where nothing limits it).  Every other
    Weave and Image keeps its own Amplitude, so the answer for one is what the
    rest leave it: the far end of its slider fills the tile (requested
    2026-12-07).  Worked out from the same sums as :func:`pattern_swing`, so
    the far end is never a depth the plan turns down.  None for a Weave or an
    Image that moves the face nowhere.  Weaves come Weave 1 first, then each
    extra weave in its place; Images in their place.
    """

    from clayline.image_relief import image_relief_range

    lift = pattern.settings.profile_top_accent if pattern.settings.profile_blend else 1.0
    phases = np.linspace(0.0, 1.0, 1441)
    reaches: list[tuple[str, float, float, float, bool]] = []
    for view in pattern.weave_views():
        values = np.asarray(evaluate_curve(view.wave, phases), dtype=np.float64)
        per = lift * _most(view.settings)
        reaches.append(
            (
                "weaves",
                float(view.settings.amplitude),
                per * max(0.0, -float(values.min())),
                per * max(0.0, float(values.max())),
                bool(view.settings.wave_on),
            )
        )
    for image in pattern.images:
        low, high = image_relief_range(image)
        per = _most(image.settings)
        reaches.append(
            (
                "images",
                float(image.amplitude),
                per * max(0.0, -low),
                per * max(0.0, high),
                bool(image.enabled) and image.amplitude > 0.0,
            )
        )
    total_in = sum(amp * down for _kind, amp, down, _up, on in reaches if on)
    total_out = sum(amp * up for _kind, amp, _down, up, on in reaches if on)
    most: dict[str, list[float | None]] = {"weaves": [], "images": []}
    for kind, amp, down, up, on in reaches:
        rest_in = total_in - (amp * down if on else 0.0)
        rest_out = total_out - (amp * up if on else 0.0)
        limits = []
        if inward is not None and down > 0.0:
            limits.append((inward - rest_in) / down)
        if outward is not None and up > 0.0:
            limits.append((outward - rest_out) / up)
        if both is not None and down + up > 0.0:
            limits.append((both - rest_in - rest_out) / (down + up))
        # Rounded down to the slider's tenth, so its far end always fits.
        tenths = math.floor(max(0.0, min(limits)) * 10.0 + 1e-9) if limits else None
        most[kind].append(None if tenths is None else tenths / 10.0)
    return most


def lays_anything(pattern: Pattern) -> bool:
    """Whether a pattern moves a wall's face or changes its clay anywhere."""

    if pattern_swing(pattern) != (0.0, 0.0):
        return True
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

    Every layer of every tile is handed to :func:`clayline.wave.modulate_ring`
    as the ring it prints as, so the picture and the print cannot differ.

    ``flow`` True answers ``(moved, multiplier)``: each point's clay
    multiplier as well, for the wall's clay count (requested 2026-12-07).
    ``layer_index`` lays only those layers, each as the layer it is:
    ``surface`` (and ``places``) then hold just those layers, in that order,
    while ``levels`` holds every layer of the tile.
    """

    count_here, count_tiles, count_up = surface.shape
    count_layers = count_here if layer_index is None else len(levels)
    index = range(count_here) if layer_index is None else [int(i) for i in layer_index]
    moved = np.zeros_like(surface)
    multiplier = np.ones_like(surface) if flow else None
    if count_up < 2 or not lays_anything(pattern):
        return (moved, multiplier) if flow else moved
    _weave_one, extras = printed_weaves(pattern)
    along = float(bottom) + up
    span = float(up[-1] - up[0])
    u = (up - up[0]) / span
    u[0], u[-1] = 0.0, 1.0
    straight_out = np.tile(np.array((0.0, 1.0)), (count_up, 1))
    whole = np.ones(count_up)
    for here, layer in enumerate(index):
        scale = _rhythm(pattern, layer, count_layers)
        extra_scales = tuple(_rhythm(extra, layer, count_layers) for extra in extras)
        profile = profile_amplitude_scale(
            float(levels[layer]), float(levels[0]), float(levels[-1]), pattern.settings
        )
        for tile in range(count_tiles):
            before = surface[here, tile]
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
                    layer_mm=layer_mm,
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
            after = modulate_ring(
                ring,
                pattern,
                layer_coordinate=float(layer),
                pattern_scale=scale,
                profile_scale=profile,
                extra_pattern_scales=extra_scales,
            )
            moved[here, tile] = after.points[:, 1] - before
            if multiplier is not None:
                multiplier[here, tile] = after.extrusion_multiplier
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
