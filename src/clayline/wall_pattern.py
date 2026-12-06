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
from clayline.weave_models import Pattern, Ring, RingProvenance, SlicedForm, WallFace

FloatArray = NDArray[np.float64]

# The note's first word, and its version.  It is the whole of a binary STL's
# 80-byte heading, and a comment line near the top of an OBJ.
_NOTE = "clayline-wall-tile/1"
_NOTE_LINE = re.compile(rb"clayline-wall-tile/1((?: +-?[0-9]+(?:\.[0-9]+)?){6})(?=[ \r\n\x00]|$)")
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
    """

    left: float
    bottom: float
    wall_w: float
    wall_h: float
    floor: float
    coil: float

    def __post_init__(self) -> None:
        numbers = (self.left, self.bottom, self.wall_w, self.wall_h, self.floor, self.coil)
        if not all(math.isfinite(value) for value in numbers):
            raise ValueError("a wall tile's place on its wall must be finite")
        if not (0.0 < self.wall_w <= _MOST_WALL_MM and 0.0 < self.wall_h <= _MOST_WALL_MM):
            raise ValueError("a wall tile's wall needs a size")
        if not (0.0 <= self.left < self.wall_w and 0.0 <= self.bottom < self.wall_h):
            raise ValueError("a wall tile must sit on its wall")
        if not (0.0 < self.coil <= _MOST_COIL_MM and self.coil <= self.floor <= _MOST_WALL_MM):
            raise ValueError("a wall tile's face must stand off its back")


def _number(value: float) -> str:
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text in {"", "-0"} else text


def frame_note(frame: WallTileFrame) -> str:
    """The note a tile's file carries: at most 80 plain characters."""

    numbers = (frame.left, frame.bottom, frame.wall_w, frame.wall_h, frame.floor, frame.coil)
    return " ".join((_NOTE, *(_number(value) for value in numbers)))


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
    if found is None:
        return None
    try:
        return WallTileFrame(*(float(value) for value in found.group(1).split()))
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
    )


def on_a_wall(sliced: SlicedForm) -> bool:
    """Whether this sliced form is a wall tile seated on its wall."""

    return any(ring.wall is not None for layer in sliced.layers for ring in layer.rings)


def face_room(sliced: SlicedForm) -> float:
    """How far a wall tile's face can move in towards the wall, at the least.

    A tile is drawn that much deeper than its plainest form for the Weaves and
    Images its wall was planned with.  A pattern that moves the face in
    further would press its coil into the coil of the tile's own back.
    """

    rooms = [
        ring.wall.room_mm
        for layer in sliced.layers
        for ring in layer.rings
        if ring.wall is not None
    ]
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
) -> FloatArray:
    """How far a pattern moves the face of one row of tiles out from the wall.

    ``surface`` is the middle of the coil before the pattern, indexed [layer
    of a tile, tile across the row, position up the tile]; the answer has its
    shape, in printed millimetres.  ``up`` are those positions from a tile's
    bottom edge, ``levels`` the layers' heights from its left edge, ``lefts``
    the tiles' left edges on the wall and ``bottom`` the row's bottom edge.

    Every layer of every tile is handed to :func:`clayline.wave.modulate_ring`
    as the ring it prints as, so the picture and the print cannot differ.
    """

    count_layers, count_tiles, count_up = surface.shape
    moved = np.zeros_like(surface)
    if count_up < 2 or not lays_anything(pattern):
        return moved
    _weave_one, extras = printed_weaves(pattern)
    along = float(bottom) + up
    span = float(up[-1] - up[0])
    u = (up - up[0]) / span
    u[0], u[-1] = 0.0, 1.0
    straight_out = np.tile(np.array((0.0, 1.0)), (count_up, 1))
    whole = np.ones(count_up)
    for layer in range(count_layers):
        scale = _rhythm(pattern, layer, count_layers)
        extra_scales = tuple(_rhythm(extra, layer, count_layers) for extra in extras)
        profile = profile_amplitude_scale(
            float(levels[layer]), float(levels[0]), float(levels[-1]), pattern.settings
        )
        for tile in range(count_tiles):
            before = surface[layer, tile]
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
                wall=WallFace(
                    along_mm=along,
                    push=straight_out,
                    weight=whole,
                    across_mm=float(lefts[tile] + levels[layer]),
                    layer_offset=float(lefts[tile]) / layer_mm,
                    wall_w=wall_w,
                    wall_h=wall_h,
                ),
            )
            after = modulate_ring(
                ring,
                pattern,
                layer_coordinate=float(layer),
                pattern_scale=scale,
                profile_scale=profile,
                extra_pattern_scales=extra_scales,
            )
            moved[layer, tile] = after.points[:, 1] - before
    return moved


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
    "wall_field",
]
