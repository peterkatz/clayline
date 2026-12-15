"""The work behind the Tessellations routes: a relief read, a wall planned, tiles written.

The routes in ``app.py`` read a request and send an answer; everything between
is here.  What is kept from one request to the next lives on one
:class:`Tessellations`: the two reliefs read last, the saves it has started, and
how many plans have been asked for.

Every sentence raised here can reach the page.  Each one says what happens to
the clay, the wall or the files, and names a number the way the page labels its
box.
"""

from __future__ import annotations

import dataclasses
import functools
import json
import math
import re
import secrets
import tempfile
import threading
from base64 import b64encode
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, TypeVar
from urllib.parse import quote

import numpy as np

from clayline import graded_tiles, relief_tiles, same_pattern, size_fields, tile_sag, wall_clay
from clayline.webui.app import UiRequestError, _profile_label

MODEL_ENDINGS = (".stl", ".obj", ".ply", ".3mf")
PICTURE_ENDINGS = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp", ".heic", ".heif")
MOST_COLUMNS = 200
MOST_ROWS = 200
MOST_TILES = 10_000
# The wall a new job starts as.  Every other default is the tile maker's own.
START_WALL = {"wall_width_mm": 914.4, "columns": 6, "rows": 4}
RELIEFS_KEPT = 2
SAVES_KEPT = 4
# How long the end of a save waits for the page's wall file before the sheet
# is written without naming it (requested 2026-12-08).  The page sends it the
# moment the folder is made, so only a page that went away is waited for.
WALL_FILE_WAIT_S = 120.0
PICTURE_CELLS = 600_000
# The most samples the 3D view of a whole wall is sent: a light grid, quick to
# send and to turn on the page, a quarter of a megabyte of heights at most
# (requested 2026-12-06).
SURFACE_CELLS = 60_000
# Zoomed in close, the views ask for the part of the wall in view at one
# sample to each printed layer (requested 2026-12-09): the 3D view at most
# SURFACE_CELLS heights an ask, and the flat view a picture of at most
# PICTURE_CELLS, each as light as the whole wall's.
# The picture of a wall is worked out one row of tiles at a time: every layer
# of every tile in the row at once, at about 80 bytes for each point along each
# layer (measured).  Past this many points one row takes about a gigabyte.  A
# save ends with that same picture, so it would write every tile and then fail;
# such a wall is stopped while it is still a plan.
MOST_ROW_POINTS = 12_000_000

RELIEF_UNREADABLE = "tessellations_relief_unreadable"
RELIEF_EXPIRED = "tessellations_relief_expired"
WALL_BLOCKED = "tessellations_wall_blocked"
FOLDER_UNWRITABLE = "tessellations_folder_unwritable"
EXPORT_BUSY = "tessellations_export_busy"
EXPORT_EXPIRED = "tessellations_export_expired"
JOB_UNREADABLE = "tessellations_job_unreadable"
DESIGN_UNKNOWN = "tessellations_design_unknown"
EDGE_UNKNOWN = "tessellations_edge_unknown"
SHAPE_UNKNOWN = "tessellations_shape_unknown"
FILE_TYPE_UNKNOWN = "tessellations_file_type_unknown"
PROFILE_UNKNOWN = "tessellations_profile_unknown"
TILE_UNKNOWN = "tessellations_tile_unknown"
TILE_FAILED = "tessellations_tile_failed"
PICTURE_FAILED = "tessellations_picture_failed"
SURFACE_FAILED = "tessellations_surface_failed"
PART_UNREADABLE = "tessellations_part_unreadable"
PRINT_SETTINGS_UNREADABLE = "tessellations_print_settings_unreadable"
PATTERN_UNREADABLE = "tessellations_pattern_unreadable"
PATTERN_NOT_PRINTED = "tessellations_pattern_not_printed"
TEST_BAR_TOO_BIG = "tessellations_test_bar_too_big"
TEST_BAR_FAILED = "tessellations_test_bar_failed"

# The shrinkage test bar (requested 2026-12-08): a plain closed loop two coils
# deep, standing on its long edge, this long and about this tall as printed.
TEST_BAR_MM = (120.0, 50.0)
TEST_BAR_NAME = "shrinkage-test-bar"

_FAILED = "Clayline couldn't finish that. Try it again."
# What a route answers when something fails that no sentence here covers: the
# page is sent words, never a crash.
FAILED: dict[str, Any] = {"message": _FAILED, "code": "tessellations_failed", "data": {}}

_NOT_A_RELIEF = (
    "Clayline couldn't read that file as a relief. "
    "Choose an STL, OBJ, PLY or 3MF model, or a picture."
)
_NOT_A_PICTURE = (
    "Clayline couldn't read that picture. "
    "Choose a PNG, JPEG, TIFF, WebP, BMP or HEIC picture, or a 3D model."
)
_EMPTY_FILE = "That file is empty. Choose another one."
_FILE_TOO_LARGE = "That file is too large for Clayline to read."
_RELIEF_GONE = "Clayline no longer has that relief. Load it again."
_SAVE_GONE = "Clayline no longer has that save. Any tiles it wrote are still in their folder."
_STILL_SAVING = (
    "Clayline is still saving another set of tiles. Wait for it to finish, then save again."
)
_NO_FOLDER = "Choose a folder to save the tiles into."
_CANT_SAVE_THERE = "Clayline can't save into that folder. Choose another folder."
_JOB_UNREADABLE = "Clayline couldn't read this wall's numbers. Load the relief again."
# A dot whose Reach is zero, sent as the point or as the one place.
_NO_DOT_REACH = "Give the dot a Reach of more than zero."
_DESIGN_UNKNOWN = "Choose the cleat tile, the ledge tile, the flat tile or the one-line tile."
_EDGE_UNKNOWN = "Choose the edge each tile stands on to print: left, bottom, right or top."
_SHAPE_UNKNOWN = (
    "Choose the tiles' shape: rectangles, level bricks, leaning bricks, "
    "triangles, hexagons, diamonds or fish scales."
)
_FILE_TYPE_UNKNOWN = "Tiles are saved as OBJ or STL files. Choose one of the two."
_PROFILE_UNKNOWN = "That printer is not in Clayline's list. Choose a printer from the list."
_NOT_ON_THE_WALL = "That tile is not on this wall."
_CANT_DRAW_WALL = "Clayline couldn't draw this wall. Try a different size or number of tiles."
_PART_UNREADABLE = "Clayline couldn't tell which part of the wall to show. Zoom out and in again."
_WALL_TOO_LARGE = (
    "This wall is too large for Clayline to draw. "
    "Make it narrower, or use more rows so each tile is shorter."
)
_CANT_WRITE = (
    "Clayline couldn't write into that folder. Check that the disk has room, then save again."
)
_NO_SHEET = "Every tile is in the folder, but Clayline couldn't make the picture and the sheet."
_NO_PRINT_SETTINGS = (
    "Clayline couldn't read how Mesh Mode is set, so it can't make the print files. "
    "Try again, or turn Print files off."
)
_TEST_BAR_FAILED = (
    "Clayline couldn't make the test bar's print file. Check the printer under Printer, "
    "then try again."
)
# The bar has no Print files switch to turn off, so it says only what it can't do.
_TEST_BAR_NO_SETTINGS = (
    "Clayline couldn't read how Mesh Mode is set, so it can't make the test bar. Try again."
)
_PATTERN_UNREADABLE = (
    "Clayline couldn't read this wall's Weaves and Images. "
    "Set them again, or turn Weaves and Images off."
)
# A Weave or an Image is laid on a tile's face.  Supports are built round the
# plain tile and do not know the face from the back.  Vase mode lays them on
# the face as it climbs (requested 2026-12-07), so it is not stopped.  The
# wall's Supports are its own (requested 2026-12-08), set under Inside each
# tile on its rail.
_PATTERN_NO_SUPPORTS = (
    "A wall with Weaves or Images prints without supports. "
    "Turn Supports off under Inside each tile, then save again."
)
# Skip layers counts each tile's own layers, from the edge it prints on, so the
# picture matches the print.  Where the tiles print on different edges or to
# different heights, the skipped layers can't line up from tile to tile, and
# the potter is told (requested 2026-12-07; docs/plan-shaped-tiles.md, 5).
_SKIP_LAYERS_MIXED = (
    "Skip layers counts each tile's own layers. These tiles print on different edges "
    "or to different heights, so the skipped layers don't line up from tile to tile."
)
# The tile maker's own sentences about a model all open this way and are
# already in a potter's words.  What its file reader raises names parsers and
# temporary paths, and never reaches the page.
_MODEL_SENTENCE = "This model "
_TOO_MANY_TRIANGLES = "triangles; Clayline accepts up to"


@dataclasses.dataclass(frozen=True, slots=True)
class _Box:
    """One number box: what the page calls it and the numbers it takes."""

    words: str
    low: float
    high: float
    unit: str = " mm"
    whole: bool = False
    # Left blank, the number follows the sculpture or the tile design.
    may_follow: bool = False
    above_low: bool = False
    # Takes numbers up to ``high`` and never ``high`` itself.
    below_high: bool = False

    def problem(self, value: Any) -> str | None:
        """Why ``value`` cannot go in this box, or None when it can."""

        number = _number(value)
        if number is None:
            return f"{self.words} needs a number."
        if self.below_high:
            if self.low <= number < self.high:
                return None
            return f"{self.words} must be from {self.low:,g} to under {self.high:,g}{self.unit}."
        if self.whole:
            if number.is_integer() and self.low <= number <= self.high:
                return None
            if math.isinf(self.high):
                return f"{self.words} must be a whole number, {self.low:,g} or more."
            return f"{self.words} must be a whole number from {self.low:,g} to {self.high:,g}."
        if self.above_low:
            if self.low < number <= self.high:
                return None
            if math.isinf(self.high):
                return f"{self.words} must be more than {self.low:,g}{self.unit}."
            return (
                f"{self.words} must be more than {self.low:,g} "
                f"and at most {self.high:,g}{self.unit}."
            )
        if self.low <= number <= self.high:
            return None
        if math.isinf(self.high):
            return f"{self.words} must be {self.low:,g}{self.unit} or more."
        return f"{self.words} must be between {self.low:,g} and {self.high:,g}{self.unit}."


_BOXES: dict[str, _Box] = {
    "wall_width_mm": _Box("Width", 20, 100_000),
    "columns": _Box("Across", 1, MOST_COLUMNS, whole=True),
    "rows": _Box("Up", 1, MOST_ROWS, whole=True),
    "joint_mm": _Box("Gap between tiles", 0, 50),
    # The planner's own range: a tile is printed 1 / (1 - shrinkage) larger
    # (requested 2026-12-08: the box follows the planner).
    "shrinkage_percent": _Box("Clay shrinkage", 0, 50, unit="%", below_high=True),
    "relief_depth_mm": _Box("Relief depth", 0, 1000, may_follow=True),
    "body_depth_mm": _Box("Tile depth", 0, 1000, may_follow=True, above_low=True),
    "coil_mm": _Box("Coil width", 1, 15),
    "layer_mm": _Box("Layer height", 0.3, 6),
    "lean_coils": _Box("Most a layer may lean", 0.1, 0.6, unit=" coil widths"),
    # Any rail the potter has (requested 2026-12-07): what a rail is too thin
    # to carry is the tile maker's to say, from the coil, and it makes the
    # tiles flat for now with a reason rather than refusing the wall.
    "rail_thickness_mm": _Box("The rail, out from the wall", 0, math.inf, above_low=True),
    "rail_height_mm": _Box("The rail, up the wall", 0, math.inf, above_low=True),
    "rail_clearance_mm": _Box("Room around the rail", 0, math.inf),
    # How far up each tile its rail's top edge sits, fired; left blank,
    # where each row's tiles keep the most grooves (requested 2026-12-08).
    # What the tiles can hold is the tile maker's to say, beside the box.
    "rail_up_mm": _Box("Up the tile", 0, math.inf, may_follow=True, above_low=True),
    "bracket_mm": _Box("Bracket length", 5, 150),
    # A leaning brick's lean, in degrees from upright: negative leans left.
    # How far a brick may lean is the tile maker's to say, from the coil and
    # the layer; this box only keeps the number a lean.
    "brick_angle_deg": _Box("Lean", -89, 89, unit="°", may_follow=True),
    # The flat a triangle's tips or a diamond's points are cut to, fired.
    # How narrow still prints is the tile maker's to say, from the coil.
    "point_flat_mm": _Box("Flat at the points", 0, 1000, may_follow=True, above_low=True),
    # How many sizes a wall of tiles in steps has, the biggest included; left
    # blank, the most whose smallest still prints (requested 2026-12-07).
    "sizes": _Box("Sizes", 1, graded_tiles.MOST_SIZES, unit="", whole=True, may_follow=True),
    # The smallest tile of a wall whose tiles change size smoothly, fired;
    # left blank, half the biggest (requested 2026-12-07).  What still prints
    # is the tile maker's to say, from the coil.
    "smallest_mm": _Box("Smallest tile", 0, math.inf, may_follow=True, above_low=True),
    # The wall's own Inside (requested 2026-12-08): layers that close the edge
    # each tile stands on, and under ribs its last edge.  Any number the clay
    # can take; Mesh Mode says what it cannot lay.
    "bottom_layers": _Box("Close the edge it stands on", 0, math.inf, unit="", whole=True),
    "roof_layers": _Box("Close the last edge", 0, math.inf, unit="", whole=True),
    # The most the wall may stand out from the wall it hangs on, fired; left
    # blank, as far as its Weaves and Images ask (requested 2026-12-08).
    # Typed, they are pressed to fit; a back that alone stands out further is
    # said beside the switch, never refused.
    "stand_out_mm": _Box("Stands out at most", 0, math.inf, may_follow=True, above_low=True),
}
# A flat tile has no rail, and the page puts these boxes away for it.
_RAIL_BOXES = ("rail_thickness_mm", "rail_height_mm", "rail_clearance_mm", "rail_up_mm")
# Only a one-line tile has brackets, and only it reads these.
_BRACKET_CHOICES = ("brackets", "bracket_mm")
# The wall's own Inside, which its print files take instead of Mesh Mode's
# (requested 2026-12-08).
_INSIDE = ("bottom_layers", "interior", "roof_layers", "supports", "vase")
# A new blank relief has no shape of its own, so its wall's height is typed too.
_HEIGHT = _Box("Height", 20, 100_000)
BLANK_NAME = "wall"
# Worked out from the wall's Weaves and Images, never typed or sent.
_WORKED_OUT = ("swing_in_mm", "swing_out_mm", "pressed")
# How many times the press is worked out again: the measure answers to within
# its tolerance, so a second or third try fits the cap where the first is a
# hair over.
_PRESS_TRIES = 4


def _number(value: Any) -> float | None:
    """What was typed in a number box, or None when it is not a number."""

    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _part_asked(value: Any) -> dict[str, Any] | None:
    """The part of the wall a zoomed view asks for, or None for the whole wall.

    Sent as ``x_mm``, ``y_mm``, ``w_mm`` and ``h_mm``, fired, from the wall's
    bottom left; ``focus_mm``, the place the part is cut down about when it
    holds too many samples (its middle when left out); and ``picture``, true
    for the flat view's picture of it rather than its heights.
    """

    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise UiRequestError(_PART_UNREADABLE, status_code=400, code=PART_UNREADABLE)
    box = [_number(value.get(key)) for key in ("x_mm", "y_mm", "w_mm", "h_mm")]
    if any(number is None for number in box) or box[2] <= 0.0 or box[3] <= 0.0:
        raise UiRequestError(_PART_UNREADABLE, status_code=400, code=PART_UNREADABLE)
    focus = value.get("focus_mm")
    if focus is not None:
        if not isinstance(focus, list | tuple) or len(focus) != 2:
            raise UiRequestError(_PART_UNREADABLE, status_code=400, code=PART_UNREADABLE)
        focus = [_number(number) for number in focus]
        if any(number is None for number in focus):
            raise UiRequestError(_PART_UNREADABLE, status_code=400, code=PART_UNREADABLE)
    picture = value.get("picture", False)
    if not isinstance(picture, bool):
        raise UiRequestError(_PART_UNREADABLE, status_code=400, code=PART_UNREADABLE)
    return {"box": box, "focus": focus, "picture": picture}


def job_defaults() -> dict[str, Any]:
    """Every number and choice of a job, as the page starts with it."""

    return {
        field.name: START_WALL[field.name]
        if field.default is dataclasses.MISSING
        else field.default
        for field in dataclasses.fields(relief_tiles.TileJob)
        if field.name not in _WORKED_OUT
    }


def defaults() -> dict[str, Any]:
    """What the page starts from: the job, its choices, the printers and a folder."""

    from clayline.profiles import available_profiles

    return {
        "schema": "clayline.ui.tessellations-defaults.v1",
        "job": job_defaults(),
        "designs": list(relief_tiles.DESIGNS),
        "edges": list(relief_tiles.EDGES),
        "shapes": list(relief_tiles.SHAPES),
        "brick_kinds": list(relief_tiles.BRICK_KINDS),
        "diamond_kinds": list(relief_tiles.DIAMOND_KINDS),
        "tile_sizes": list(relief_tiles.TILE_SIZES),
        "graded_shapes": list(relief_tiles.GRADED_SHAPES),
        "outlines": list(relief_tiles.OUTLINES),
        "smooth_shapes": list(relief_tiles.SMOOTH_SHAPES),
        "file_types": list(relief_tiles.FILE_TYPES),
        "profiles": [{"id": name, "label": _profile_label(name)} for name in available_profiles()],
        "folder": str(Path.home() / "Documents" / "Clayline tiles"),
        "limits": {"columns": MOST_COLUMNS, "rows": MOST_ROWS, "tiles": MOST_TILES},
    }


def relief_refusal(exc: UiRequestError) -> UiRequestError:
    """The file reader's refusal of an empty or oversized file, in this mode's words."""

    if exc.code is None and exc.status_code == 413:
        return _unreadable(_FILE_TOO_LARGE)
    if exc.code is None and exc.status_code == 422:
        return _unreadable(_EMPTY_FILE)
    return exc


def _unreadable(sentence: str) -> UiRequestError:
    return UiRequestError(sentence, status_code=400, code=RELIEF_UNREADABLE)


def _object(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise UiRequestError(_JOB_UNREADABLE, status_code=400, code=JOB_UNREADABLE)
    return payload


def _outline_shapes(sent: Any) -> tuple[dict[str, Any], ...] | None:
    """A drawn outline's shapes as the page sends them (requested 2026-12-08,
    docs/plan-size-fields-and-outline-shapes.md, section 8), each with only
    the keys its kind reads; None for none.  A shape Clayline can't read
    refuses the job, as a point it can't read does."""

    from clayline import wall_outlines

    if sent is None:
        return None
    if not isinstance(sent, list | tuple):
        raise UiRequestError(_JOB_UNREADABLE, status_code=400, code=JOB_UNREADABLE)
    shapes: list[dict[str, Any]] = []
    for item in sent:
        if not isinstance(item, dict) or item.get("kind") not in wall_outlines.SHAPE_KINDS:
            raise UiRequestError(_JOB_UNREADABLE, status_code=400, code=JOB_UNREADABLE)
        kind = item["kind"]
        numbers = {key: _number(item.get(key)) for key in ("x", "y", "w", "h")}
        numbers["turn"] = _number(item.get("turn", 0.0))
        if kind != "oval":
            numbers["round"] = _number(item.get("round", 0.0))
        if any(value is None for value in numbers.values()) or not (
            numbers["w"] > 0.0 and numbers["h"] > 0.0
        ):
            raise UiRequestError(_JOB_UNREADABLE, status_code=400, code=JOB_UNREADABLE)
        shape: dict[str, Any] = {"kind": kind, **numbers}
        if kind != "oval":
            shape["round"] = min(max(shape["round"], 0.0), 1.0)
        if kind == "polygon":
            sides = _number(item.get("sides", 6))
            if (
                sides is None
                or sides != int(sides)
                or not wall_outlines.LEAST_SIDES <= sides <= wall_outlines.MOST_SIDES
            ):
                raise UiRequestError(_JOB_UNREADABLE, status_code=400, code=JOB_UNREADABLE)
            shape["sides"] = int(sides)
        shapes.append(shape)
    return tuple(shapes) or None


def _job(sent: Any) -> tuple[relief_tiles.TileJob | None, list[str]]:
    """The job a request describes, or the sentences that say why it is not one.

    A key left out takes its default.  A design or printer Clayline does not
    have is refused outright; a number its box does not take becomes a problem
    the page lists.
    """

    from clayline.profiles import available_profiles

    values = job_defaults()
    sent = _object({} if sent is None else sent)
    values.update({key: value for key, value in sent.items() if key in values})
    design = values["design"]
    if not isinstance(design, str) or design not in relief_tiles.DESIGNS:
        raise UiRequestError(_DESIGN_UNKNOWN, status_code=400, code=DESIGN_UNKNOWN)
    # Only a printer from the list: the profile loader would also open a file it was named.
    profile = values["profile"]
    if not isinstance(profile, str) or profile not in available_profiles():
        raise UiRequestError(_PROFILE_UNKNOWN, status_code=400, code=PROFILE_UNKNOWN)
    if not isinstance(values["stand_on"], str) or values["stand_on"] not in relief_tiles.EDGES:
        raise UiRequestError(_EDGE_UNKNOWN, status_code=400, code=EDGE_UNKNOWN)
    # The tiles' shape (requested 2026-12-07).  What a shape does not read is
    # put back to its start, as the rail's boxes are for a flat tile.
    if not (
        isinstance(values["shape"], str)
        and values["shape"] in relief_tiles.SHAPES
        and isinstance(values["brick_kind"], str)
        and values["brick_kind"] in relief_tiles.BRICK_KINDS
        and isinstance(values["diamond_kind"], str)
        and values["diamond_kind"] in relief_tiles.DIAMOND_KINDS
    ):
        raise UiRequestError(_SHAPE_UNKNOWN, status_code=400, code=SHAPE_UNKNOWN)
    if values["shape"] != "brick":
        values["brick_kind"] = job_defaults()["brick_kind"]
    if values["shape"] != "brick" or values["brick_kind"] != "leaning":
        values["brick_angle_deg"] = job_defaults()["brick_angle_deg"]
    if values["shape"] not in ("triangle", "diamond"):
        values["point_flat_mm"] = job_defaults()["point_flat_mm"]
    if values["shape"] != "diamond":
        values["diamond_kind"] = job_defaults()["diamond_kind"]
    if values["shape"] == "triangle":
        # Each triangle stands on its own long side; the page offers no edge.
        values["stand_on"] = "bottom"
    # Alternate the edge it stands on (requested 2026-12-08): put back to off
    # wherever it is not offered, once the tile sizes are settled (below).
    if not isinstance(values["alternate"], str) or values["alternate"] not in (
        relief_tiles.ALTERNATES
    ):
        raise UiRequestError(_JOB_UNREADABLE, status_code=400, code=JOB_UNREADABLE)
    # Tile sizes (requested 2026-12-07): in steps only on a shape that grades,
    # and the point and the sizes read only then.
    if (
        not isinstance(values["tile_sizes"], str)
        or values["tile_sizes"] not in relief_tiles.TILE_SIZES
    ):
        raise UiRequestError(_JOB_UNREADABLE, status_code=400, code=JOB_UNREADABLE)
    if values["tile_sizes"] == "steps" and values["shape"] not in relief_tiles.GRADED_SHAPES:
        # Every shape in GRADED_SHAPES comes in steps (requested 2026-12-08).
        values["tile_sizes"] = job_defaults()["tile_sizes"]
    if values["tile_sizes"] == "smooth" and (
        values["shape"] not in relief_tiles.SMOOTH_SHAPES
        or (values["shape"] == "diamond" and values["diamond_kind"] == "wide")
    ):
        # Every shape but wide diamonds and fish scales changes size smoothly
        # (requested 2026-12-08); those two stay one size.
        values["tile_sizes"] = job_defaults()["tile_sizes"]
    if values["tile_sizes"] == "same":
        values["grow_point"] = None
        values["grow_fields"] = None
    if values["tile_sizes"] != "steps":
        values["sizes"] = None
    if values["tile_sizes"] != "smooth":
        # Only a wall whose tiles change size smoothly reads its smallest.
        values["smallest_mm"] = None
        values["smooth_fit"] = False
    elif not isinstance(values["smooth_fit"], bool):
        raise UiRequestError(_JOB_UNREADABLE, status_code=400, code=JOB_UNREADABLE)
    # How each Weave and Image is laid, and each tile's own settings
    # (requested 2026-12-08 and 2026-12-09).  Where every tile is its own size
    # the wall has no steps, and they are laid across it.
    try:
        values["weave_lays"] = same_pattern.read_lays(values["weave_lays"])
        values["image_lays"] = same_pattern.read_lays(values["image_lays"])
        # How each one's Skip layers and fades count (requested 2026-12-10).
        values["weave_skips"] = same_pattern.read_skips(values["weave_skips"])
        values["image_skips"] = same_pattern.read_skips(values["image_skips"])
        values["tile_settings"] = same_pattern.read_tile_settings(values["tile_settings"])
    except ValueError as exc:
        raise UiRequestError(_JOB_UNREADABLE, status_code=400, code=JOB_UNREADABLE) from exc
    point_problems: list[str] = []
    if values["grow_point"] is not None:
        point = values["grow_point"]
        if not (
            isinstance(point, list | tuple)
            and len(point) == 3
            and all(_number(value) is not None for value in point)
        ):
            raise UiRequestError(_JOB_UNREADABLE, status_code=400, code=JOB_UNREADABLE)
        across, up, reach = (_number(value) for value in point)
        # The point is dragged on the wall; one dropped just past its edge
        # lands on the edge.
        values["grow_point"] = (min(max(across, 0.0), 1.0), min(max(up, 0.0), 1.0), reach)
        if not reach > 0.0:
            point_problems = [_NO_DOT_REACH]
    # Places where the tiles are biggest, of any kind (requested 2026-12-08).
    # Sent, they are read in place of the point.  A dot dropped just past
    # the wall's edge lands on the edge; other places may hang off the wall,
    # and only their part on it counts.
    if values["grow_fields"] is not None:
        try:
            fields = size_fields.read(values["grow_fields"])
        except ValueError:
            raise UiRequestError(_JOB_UNREADABLE, status_code=400, code=JOB_UNREADABLE) from None
        fields = tuple(
            dataclasses.replace(field, x=min(max(field.x, 0.0), 1.0), y=min(max(field.y, 0.0), 1.0))
            if field.kind == "point"
            else field
            for field in fields
        )
        values["grow_fields"] = fields or None
        if len(fields) == 1 and fields[0].kind == "point":
            # One dot is the point, and is told what the point is told.
            point_problems = [] if fields[0].reach > 0.0 else [_NO_DOT_REACH]
        elif fields:
            point_problems = size_fields.problems(fields)
    # The wall's outline (requested 2026-12-07, docs/plan-wall-outlines.md).
    # A drawn one's points and its smooth switch are read only for it; any
    # other outline puts them back to their start.  A job sent without one,
    # as every job sent before it was, is the rectangle.
    if not isinstance(values["outline"], str) or values["outline"] not in relief_tiles.OUTLINES:
        raise UiRequestError(_JOB_UNREADABLE, status_code=400, code=JOB_UNREADABLE)
    if values["outline"] != "drawn":
        values["outline_points"] = job_defaults()["outline_points"]
        values["outline_smooth"] = job_defaults()["outline_smooth"]
        values["outline_shapes"] = job_defaults()["outline_shapes"]
    else:
        # A drawn outline's shapes (requested 2026-12-08); with one, the line
        # of points may be left out.
        values["outline_shapes"] = _outline_shapes(values["outline_shapes"])
        points = values["outline_points"]
        if points is None and values["outline_shapes"]:
            points = []
        if not isinstance(values["outline_smooth"], bool) or not (
            isinstance(points, list | tuple)
            and all(
                isinstance(point, list | tuple)
                and len(point) == 2
                and all(_number(value) is not None for value in point)
                for point in points
            )
        ):
            raise UiRequestError(_JOB_UNREADABLE, status_code=400, code=JOB_UNREADABLE)
        values["outline_points"] = tuple(
            (float(_number(across)), float(_number(up))) for across, up in points
        )
    # The wall's openings and the tiles left out (requested 2026-12-08), read
    # with every outline, the rectangle included: an opening never changes the
    # outline's kind.  One Clayline can't read refuses the job, as a point of
    # the outline does.
    from clayline import wall_openings

    try:
        values["openings"] = wall_openings.read(values["openings"])
        values["gaps"] = wall_openings.read_gaps(values["gaps"])
    except ValueError:
        raise UiRequestError(_JOB_UNREADABLE, status_code=400, code=JOB_UNREADABLE) from None
    if design not in relief_tiles.HANGERS:
        values.update({key: job_defaults()[key] for key in _RAIL_BOXES})
    if design != "line":
        values.update({key: job_defaults()[key] for key in _BRACKET_CHOICES})
    else:
        if not isinstance(values["brackets"], bool):
            raise UiRequestError(_JOB_UNREADABLE, status_code=400, code=JOB_UNREADABLE)
        if not values["brackets"]:
            # With its brackets off the page puts Bracket length away, as it
            # does the rail's boxes for other designs, so a length typed there
            # before is never a problem (requested 2026-12-07).
            values["bracket_mm"] = job_defaults()["bracket_mm"]
        # A one-line tile has no depth of its own, and the page puts Tile
        # depth away for it, so a depth typed before is never a problem.
        values["body_depth_mm"] = job_defaults()["body_depth_mm"]
    # The wall's own Inside (requested 2026-12-08).  A choice Clayline does
    # not have is refused outright, as a design is; what a choice does not
    # read is put back to its start, as the rail's boxes are for a flat tile.
    if not (
        isinstance(values["interior"], str)
        and values["interior"] in relief_tiles.INTERIORS
        and isinstance(values["supports"], bool)
        and isinstance(values["vase"], bool)
    ):
        raise UiRequestError(_JOB_UNREADABLE, status_code=400, code=JOB_UNREADABLE)
    if design == "line":
        # One open line a layer has nothing to close or fill, and supports
        # and one climbing line need a loop of clay: the save turns them off.
        values.update({key: job_defaults()[key] for key in _INSIDE})
    elif values["interior"] != "hollow":
        # Ribs or clay all through break out of one climbing line once a
        # turn, as Mesh Mode says, so a filled tile prints in layers.
        values["vase"] = job_defaults()["vase"]
    if values["interior"] != "infill":
        # Only ribs close a tile's last edge.
        values["roof_layers"] = job_defaults()["roof_layers"]
    if values["interior"] == "solid":
        # Clay all through closes both edges itself.
        values["bottom_layers"] = job_defaults()["bottom_layers"]

    problems: list[str] = []
    refused: set[str] = set()
    for key, box in _BOXES.items():
        if values[key] is None and box.may_follow:
            continue
        problem = box.problem(values[key])
        if problem is not None:
            problems.append(problem)
            refused.add(key)
            continue
        number = _number(values[key])
        values[key] = int(number) if box.whole else number
    problems.extend(point_problems)
    if not refused & {"columns", "rows"}:
        # Bricks and hexagons add a part tile to every other row, fish
        # scales a half scale.  Tiles in steps are counted once they are
        # split; a wall has at least Across by Up of them.
        count = values["columns"] * values["rows"]
        if values["shape"] in ("brick", "hexagon", "fish_scale"):
            count += values["rows"] // 2
        elif values["shape"] == "diamond" and values["diamond_kind"] == "wide":
            # Wide diamonds' rows nest as hexagons' do.
            count += values["rows"] // 2
        elif values["shape"] == "triangle":
            # Across one way and Across - 1 the other in every row.
            count = values["rows"] * (2 * values["columns"] - 1)
        if count > MOST_TILES:
            problems.append(
                f"A wall can have at most {MOST_TILES:,} tiles. This one has {count:,}."
            )
    if problems:
        return None, problems
    job = relief_tiles.TileJob(**values)
    if job.alternate != "off" and relief_tiles.alternate_refusal(job) is not None:
        job = dataclasses.replace(job, alternate="off")
    # Places that are exactly one dot are the point, as they always were.
    return size_fields.normal(job), []


def _row_points(plan: relief_tiles.WallPlan) -> int:
    """How many points the picture of one row of tiles is worked out at.

    The count ``relief_tiles.wall_look`` makes for itself: a tile's layers, by
    the tiles across, by the points up one layer.
    """

    # Counted on the wall turned so its tiles stand on their left edges, as
    # the tile maker works a wall out.
    plan = relief_tiles.print_frame(plan)
    job = plan.job
    run = plan.tile_h - job.coil_mm
    if run <= 0.0:
        return 0
    layers = max(1, round(plan.tile_w / job.layer_mm))
    spans = max(2, math.ceil(run))
    spare = math.ceil(2.0 * job.coil_mm / (run / (2 * spans)))
    return layers * job.columns * (2 * spans + 1 + 2 * spare)


@functools.lru_cache(maxsize=32)
def _supported_rows(job: relief_tiles.TileJob, aspect: float) -> int | None:
    """A nearby row count with a groove and a full support span on every tile.

    Only for small blank ovals. Geometry is independent of the camera and
    selected tile, so reuse the answer when switching views.
    """
    relief = relief_tiles.blank_relief(aspect)
    for rows in range(job.rows - 1, max(1, job.rows - 5), -1):
        try:
            check = relief_tiles.plan_wall(relief, dataclasses.replace(job, rows=rows))
        except ValueError:
            continue
        if not check.ok or check.job.design != job.design or check.left_out:
            continue
        if any(getattr(note, "kind", "") == "partial" for note in check.warnings):
            continue
        if any(t.edge_channel and not t.edge_channel.supported for t in check.tiles):
            continue
        if _row_points(check) <= MOST_ROW_POINTS:
            return rows
    return None


def _shorter_rail(plan: relief_tiles.WallPlan, current: int) -> dict[str, Any] | None:
    """Compare a compact rail against the very same Smooth print chords.

    Keep the selected clearance and hanger type. Use a little more than
    the minimum cleat thickness and allow two coil widths of flat face
    behind the bevel. This is a geometric comparison for the editor.
    """
    from clayline.shaped_hangers import _groove

    job = plan.job
    if (
        not relief_tiles.is_smooth(job)
        or not plan.tiles
        or plan.holes
        or job.outline != "rectangle"
    ):
        return None
    asked = dataclasses.replace(job, design=plan.design_asked)
    if asked.design != "cleat" or relief_tiles.hangs_by_a_notch(asked):
        return None
    coil = plan.fired(job.coil_mm)
    thick = min(asked.rail_thickness_mm, math.ceil(2.75 * coil))
    height = math.ceil(thick + 2 * coil)
    if height >= asked.rail_height_mm:
        return None
    compact = dataclasses.replace(asked, rail_thickness_mm=thick, rail_height_mm=height)
    fits = sum(_groove(compact, tile, plan.grow) is not None for tile in plan.tiles)
    if fits <= current:
        return None
    return {"thickness_mm": thick, "height_mm": height, "fits": fits}


def _backing_options(plan: relief_tiles.WallPlan, facts: dict[str, Any]) -> dict[str, Any]:
    """Identify actual pieces on the wall and offer only a layout we can build."""

    from clayline.wall_outlines import keeps_groove

    job = plan.job
    if not plan.ok or plan.design_asked not in relief_tiles.HANGERS:
        return {}
    if job.design == plan.design_asked:
        rail = facts.get("rail", {})
        if "pieces" in rail:
            carried = {part["tile"] for part in rail["pieces"]}
            missing = [t.name for t in plan.tiles if t.name not in carried]
        elif "no_groove" in rail:
            missing = rail["no_groove"]
        elif any(getattr(note, "kind", "") == "partial" for note in plan.warnings):
            missing = [t.name for t in plan.tiles if not keeps_groove(plan, t)]
        else:
            missing = []
        partial = rail.get("partial_support", [])
        result: dict[str, Any] = {"missing": missing, "partial": partial}
        if missing and (shorter := _shorter_rail(plan, len(plan.tiles) - len(missing))):
            result["shorter_rail"] = shorter
        if (
            (missing or partial)
            and job.tile_sizes == "same"
            and job.outline == "oval"
            and plan.relief.source == "blank"
            and job.columns * job.rows <= 64
            and not (
                job.gaps
                or job.openings
                or job.tile_settings
                or job.outline_shapes
                or job.weave_lays
                or job.image_lays
                or job.swing_in_mm
                or job.swing_out_mm
            )
        ):
            rows = _supported_rows(job, plan.relief.aspect)
            if rows:
                result.update(action="rows", rows=rows)
        return result

    # A change of layout can move intentionally omitted tiles or overrides.
    # Leave those jobs alone. Keep the search small on interactive edits.
    if job.gaps or job.tile_settings or job.columns * job.rows > 400:
        return {}
    needs = facts.get("hanger_needs") or {}
    auto_depth = job.body_depth_mm is not None and job.body_depth_mm < needs.get(
        "tile_depth_fired", 0
    )
    original = dataclasses.replace(job, design=plan.design_asked)
    if not auto_depth and (shorter := _shorter_rail(plan, 0)):
        return {"shorter_rail": shorter}
    if auto_depth:
        choices = [("depth", dataclasses.replace(original, body_depth_mm=None))]
    elif job.tile_sizes != "same":
        choices = [
            (
                "uniform",
                dataclasses.replace(
                    original,
                    tile_sizes="same",
                    grow_point=None,
                    grow_fields=None,
                    sizes=None,
                    smallest_mm=None,
                ),
            )
        ]
    else:
        # Estimate from the pitch. A curved or pointed tile can require
        # fewer rows still. Prefer full coverage, then the closest layout.
        extra = max(0, needs.get("tile_height_fired", 0) - facts["tile_fired"][1])
        pitch = plan.fired(plan.pitch_v)
        start = min(job.rows - 1, math.floor(job.rows * pitch / (pitch + extra) + 1e-9))
        choices = [
            ("rows", dataclasses.replace(original, rows=rows))
            for rows in range(start, max(0, start - 4), -1)
        ]
    best = {}
    for action, candidate in choices:
        try:
            check = relief_tiles.plan_wall(plan.relief, candidate)
        except ValueError:
            continue
        if (
            not check.ok
            or check.job.design != plan.design_asked
            or check.left_out
            or _row_points(check) > MOST_ROW_POINTS
        ):
            continue
        suggestion = {"action": action, "rows": candidate.rows}
        if not any(getattr(note, "kind", "") == "partial" for note in check.warnings):
            return suggestion
        if not best:
            best = suggestion
    return best


def _fired_points(points: Any, grow: float) -> list[list[float]] | None:
    """Printed [up, out] points as fired ones, for the page; None stays None."""

    if points is None:
        return None
    return [[float(up / grow), float(out / grow)] for up, out in points.tolist()]


def _file_type(sent: Any) -> str:
    if sent is None:
        return relief_tiles.FILE_TYPES[0]
    if not isinstance(sent, str) or sent not in relief_tiles.FILE_TYPES:
        raise UiRequestError(_FILE_TYPE_UNKNOWN, status_code=400, code=FILE_TYPE_UNKNOWN)
    return sent


def _whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _attachment(name: str) -> str:
    """The header that names a download.  A header holds plain letters only, so
    a name with any others is also given in the form browsers read them from."""

    if name.isascii():
        return f'attachment; filename="{name}"'
    plain = name.encode("ascii", "replace").decode("ascii").replace("?", "_")
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(name)}"


def _file_name(sent: Any) -> str:
    """The relief's own file name as the page has it: one name, never a path."""

    if (
        not isinstance(sent, str)
        or not sent.strip()
        or any(ord(character) < 32 for character in sent)
        or Path(sent).name != sent
        or len(sent.encode("utf-8")) > 255
    ):
        raise _unreadable(_NOT_A_RELIEF)
    return sent


def _quarter_turns(sent: str | None) -> int:
    try:
        return int(sent or 0) % 4
    except ValueError:
        return 0


def _read_model(body: bytes, ending: str, *, flip: bool, turns: int) -> relief_tiles.Relief:
    try:
        # Only the ending is the sender's: the file is read under a name of its own.
        with tempfile.TemporaryDirectory(prefix="clayline-relief-") as directory:
            path = Path(directory) / f"relief{ending}"
            path.write_bytes(body)
            return relief_tiles.relief_from_mesh(path, flip=flip, turns=turns)
    except ValueError as exc:
        sentence = str(exc)
        if sentence.startswith(_MODEL_SENTENCE):
            raise _unreadable(sentence) from exc
        if _TOO_MANY_TRIANGLES in sentence:
            from clayline.mesh import MAX_TRIANGLES

            raise _unreadable(
                "This model is too detailed for Clayline to read. "
                f"Simplify it to {MAX_TRIANGLES:,} triangles or fewer, then load it again."
            ) from exc
        raise _unreadable(_NOT_A_RELIEF) from exc
    except Exception as exc:
        raise _unreadable(_NOT_A_RELIEF) from exc


def _read_picture(body: bytes, name: str) -> relief_tiles.Relief:
    from clayline.image_relief import MAX_SOURCE_BYTES, MAX_SOURCE_PIXELS, SOURCE_TOO_MANY_PIXELS

    if len(body) > MAX_SOURCE_BYTES:
        raise _unreadable(
            "That picture is too large. "
            f"Choose one no larger than {MAX_SOURCE_BYTES // 1024**2} MB."
        )
    try:
        return relief_tiles.relief_from_image(body, name=name)
    except ValueError as exc:
        if str(exc) == SOURCE_TOO_MANY_PIXELS:
            raise _unreadable(
                "That picture has too many pixels. "
                f"Choose one with at most {MAX_SOURCE_PIXELS // 1024**2} million."
            ) from exc
        raise _unreadable(_NOT_A_PICTURE) from exc
    except Exception as exc:
        raise _unreadable(_NOT_A_PICTURE) from exc


def _chosen_folder(sent: Any) -> Path:
    """The folder the potter chose, with ``~`` as their home folder."""

    if not isinstance(sent, str) or not sent.strip():
        raise UiRequestError(_NO_FOLDER, status_code=400, code=FOLDER_UNWRITABLE)
    try:
        # A folder whose name really ends in a space is taken as it is named.
        # Otherwise a space at either end is a slip of the hand.
        folder = Path(sent).expanduser()
        if not folder.is_dir():
            folder = Path(sent.strip()).expanduser()
    except (OSError, RuntimeError, ValueError) as exc:
        raise UiRequestError(_CANT_SAVE_THERE, status_code=400, code=FOLDER_UNWRITABLE) from exc
    # A name on its own would land wherever Clayline happened to be started.
    if not folder.is_absolute():
        raise UiRequestError(_CANT_SAVE_THERE, status_code=400, code=FOLDER_UNWRITABLE)
    return folder


def _new_folder(chosen: Path, name: str) -> Path:
    """Make the folder one save writes into, inside the folder the potter chose.

    It is a new folder, or one of that name that is still empty.  A name
    already holding anything is passed over for ``name-2``, ``name-3`` and so
    on, so a save never writes over a file.
    """

    try:
        chosen.mkdir(parents=True, exist_ok=True)
        for count in range(1, 10_000):
            folder = chosen / (name if count == 1 else f"{name}-{count}")
            try:
                folder.mkdir()
            except FileExistsError:
                if not folder.is_dir() or any(folder.iterdir()):
                    continue
            # Writing is the one sure way to learn that a folder can be written.
            with tempfile.TemporaryFile(dir=folder):
                pass
            return folder
    except (OSError, ValueError) as exc:
        raise UiRequestError(_CANT_SAVE_THERE, status_code=400, code=FOLDER_UNWRITABLE) from exc
    raise UiRequestError(_CANT_SAVE_THERE, status_code=400, code=FOLDER_UNWRITABLE)


def _folder_name(plan: relief_tiles.WallPlan) -> str:
    job = plan.job
    if plan.edge_plans:
        # A grid of rectangles with Alternate on (requested 2026-12-08) is
        # named as the grid is.
        return f"{_stem(plan)}-{job.columns}x{job.rows}-{job.design}"
    if plan.tiles and job.shape == "rectangle":
        # Rectangles in steps, changing size smoothly, or cut by an outline
        # (requested 2026-12-07): named for their count, as every wall not cut
        # in a plain grid is.
        return f"{_stem(plan)}-rectangles-{len(plan.tiles)}-{job.design}"
    if plan.tiles:
        shape = "leaning-bricks" if job.brick_kind == "leaning" else "bricks"
        if job.shape in ("triangle", "hexagon", "diamond"):
            shape = f"{job.shape}s"
            if job.shape == "diamond" and job.diamond_kind == "wide":
                shape = "wide-diamonds"
        elif job.shape == "fish_scale":
            shape = "fish-scales"
        return f"{_stem(plan)}-{shape}-{len(plan.tiles)}-{job.design}"
    return f"{_stem(plan)}-{job.columns}x{job.rows}-{job.design}"


def _tiles_fired(
    plan: relief_tiles.WallPlan, only: Sequence[relief_tiles.Tile] | None = None
) -> list[dict[str, Any]]:
    """Every tile of a wall for the page, fired, from the wall's bottom left: the
    bottom row first, each row from the left.  ``x_mm`` to ``h_mm`` are its box,
    ``outline_mm`` its corners counter-clockwise and ``label_mm`` where its name
    goes (requested 2026-12-07: the 3D view draws each tile from its outline).
    ``only``: these tiles instead, as the tiles left out (requested 2026-12-08)."""

    from clayline import shaped_tiles

    listed = []
    graded = relief_tiles.is_graded(plan.job)
    from clayline.graded_shapes import own_path

    cut_to_fit = graded and own_path(plan.job)
    for tile in relief_tiles.wall_tiles(plan) if only is None else only:
        left, bottom, width, height = tile.box
        outline = [[float(plan.fired(u)), float(plan.fired(v))] for u, v in tile.outline]
        if graded:
            # How many times a tile in steps was split: 0 for a whole one.
            listed.append({"size": tile.size})
            if cut_to_fit and tile.cut_from is not None:
                # A piece cut to fit where sizes meet (requested 2026-12-08):
                # the page draws it in a lighter tone.
                listed[-1]["cut"] = True
            if tile.angle is not None:
                # A piece standing on a slanted side of its own, at its angle.
                length, rise = shaped_tiles.tile_print_size(tile)
                listed[-1]["angle"] = float(tile.angle)
                listed[-1]["size_fired"] = [float(plan.fired(length)), float(plan.fired(rise))]
        elif tile.angle is not None:
            # A tile that changes size smoothly stands at its own angle: the
            # way its layers run on the wall, counter-clockwise from the
            # wall's right, and its size as it stands to print, fired.
            length, rise = shaped_tiles.tile_print_size(tile)
            listed.append(
                {
                    "angle": float(tile.angle),
                    "size_fired": [float(plan.fired(length)), float(plan.fired(rise))],
                }
            )
        else:
            listed.append({})
        listed[-1].update(
            {
                "name": tile.name,
                "row": tile.row,
                "column": tile.column,
                "x_mm": float(plan.fired(left)),
                "y_mm": float(plan.fired(bottom)),
                "w_mm": float(plan.fired(width)),
                "h_mm": float(plan.fired(height)),
                "outline_mm": outline,
                "label_mm": [
                    sum(point[0] for point in outline) / len(outline),
                    sum(point[1] for point in outline) / len(outline),
                ],
                "edge": tile.edge,
                "part": tile.part,
            }
        )
    return listed


def _stem(plan: relief_tiles.WallPlan) -> str:
    # The tile maker's own, so a download is named exactly as a save names it.
    return relief_tiles.file_stem(plan)


class _Stopped(Exception):
    """Raised through the tile maker's progress call when the potter stops a save."""


@dataclasses.dataclass(slots=True)
class _Save:
    """One set of tiles being written, or written, into its own folder."""

    total: int
    folder: str = ""
    done: int = 0
    state: str = "running"
    sheet: str | None = None
    picture: str | None = None
    message: str | None = None
    stop: threading.Event = dataclasses.field(default_factory=threading.Event)
    # Print files, when the save was asked for them: how many were made, and
    # the tiles that got none or whose final check left a warning.
    print_files: bool = False
    printed: int = 0
    unprinted: list[str] = dataclasses.field(default_factory=list)
    warned: list[str] = dataclasses.field(default_factory=list)
    # Each print file's clay and printing time, read from its header, by tile
    # name in the order saved (requested 2026-12-07).
    figures: dict[str, dict[str, float]] = dataclasses.field(default_factory=dict)
    # Why tiles got no print file, in Mesh Mode's own words: each sentence and
    # the tiles it was said for, in the order first said (requested
    # 2026-12-07).  A tile refused in words meant for no potter is in
    # ``unprinted`` alone.
    reasons: dict[str, list[str]] = dataclasses.field(default_factory=dict)
    # The wall file the page sends into the folder (requested 2026-12-08): its
    # name, when the save was asked for one; whether it is written; and set
    # once the page's file has landed or been let go, so the sheet names it
    # only when it is there.
    wall_file: str | None = None
    wall_file_written: bool = False
    wall_file_landed: threading.Event = dataclasses.field(default_factory=threading.Event)
    # With the pattern the same on every tile (requested 2026-12-08), the
    # tiles that share one file: each group's letter, how many tiles it
    # prints, their names and its files, once the save is over.  None for a
    # wall whose every tile has its own.
    groups: list[dict[str, Any]] | None = None

    def status(self) -> dict[str, Any]:
        print_files: dict[str, Any] | None = None
        if self.print_files:
            print_files = {
                "made": self.printed,
                "without": list(self.unprinted),
                "warned": list(self.warned),
            }
            # Only when Mesh Mode said why: every other save keeps its status
            # as it was.
            if self.reasons:
                print_files["reasons"] = [
                    {"sentence": sentence, "tiles": list(tiles)}
                    for sentence, tiles in self.reasons.items()
                ]
            # Only when the print files said: a save whose files carry no
            # figures keeps its status as it was.
            clay = relief_tiles.clay_totals(self.figures)
            if clay is not None:
                if self.state == "finished":
                    # Each print file's figures by its tile's name, for the
                    # tile card (requested 2026-12-08); only once the save is
                    # over, so the status asked for while it runs stays small.
                    clay["per_tile"] = {name: dict(stats) for name, stats in self.figures.items()}
                print_files["clay"] = clay
        answer = {
            "schema": "clayline.ui.tessellations-export-status.v1",
            "state": self.state,
            "done": self.done,
            "total": self.total,
            "folder": self.folder,
            "sheet": self.sheet,
            "picture": self.picture,
            "message": self.message,
            "print_files": print_files,
        }
        if self.groups is not None:
            answer["groups"] = [dict(group) for group in self.groups]
        return answer


# What marks words as meant for a developer and not a potter: a name with an
# underscore, code's punctuation, a quoted name, a scale like "0.25x", the
# height axis by its letter, or a word from inside the slicer.
_CODE_MARKS = re.compile(
    r"[_=<>{}\[\]\\|`#~^*\"]"
    r"|'[^'\s]+'"
    r"|\d(?:\.\d+)?x\b"
    r"|\bZ\b"
    r"|\b(?i:xy|xyz|payload|request|g-?code|json|schema|null|nan|"
    r"traceback|exception|array|dict|index|integer|float|boolean|string|parameter|argument|"
    r"attribute|nominal|segment|segments|finite|nonnegative|feasible|solve|sample|samples|"
    r"insets?|must be|top-follow|headroom|invalid|unexpected|internal|engine|budget|ray|"
    r"deposition|schedule|provide|prepared|pending|endpoints?|sampling|contact|degenerate|"
    r"nondegenerate|winding|triangles?|coordinates|mesh(?!\s+mode))\b"
)
# The longest refusal said beside Save all tiles: past it, words are not a
# sentence for a potter.
_LONGEST_REASON = 400
# Where a refusal's first sentence ends: a stop, then a space and a capital,
# so a length like 0.5 mm is never cut.
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


def _refusal_sentence(exc: BaseException) -> str | None:
    """Why Mesh Mode made no print file for a tile, when it said so in words
    meant for the potter.

    Only refusals are read (Mesh Mode's own, raised as ValueError and its
    kinds), and only their first sentence is kept.  Anything else, or words
    with a developer's names anywhere in them, answers None: the potter is
    told to open the tile in Mesh Mode instead (requested 2026-12-07).
    """

    if not isinstance(exc, ValueError):
        return None
    words = " ".join(str(exc).split())
    if not words or len(words) > _LONGEST_REASON:
        return None
    if not (words[0].isalpha() and words[0].isupper() and words[-1] in ".!?"):
        return None
    if _CODE_MARKS.search(words):
        return None
    return _SENTENCE_END.split(words, maxsplit=1)[0]


def _print_settings(asked: Any) -> bool:
    """Whether ``asked`` is what Mesh Mode's page sends for a wall tile: its
    slice, and its path with a pattern.  Anything less would print the tiles
    at settings the potter never chose."""

    if not isinstance(asked, dict):
        return False
    path = asked.get("path")
    return (
        isinstance(asked.get("slice"), dict)
        and isinstance(path, dict)
        and isinstance(path.get("pattern"), dict)
    )


def _pattern(sent: Any) -> Any | None:
    """The wall's Weaves and Images as Mesh Mode's page sends them.

    None when the wall has none, or none that moves its face or changes its
    clay anywhere: such a wall is planned, drawn and saved as a plain one.
    """

    if sent is None:
        return None
    from clayline.wall_pattern import lays_anything
    from clayline.webui.weave_payload import resolve_pattern

    try:
        if not isinstance(sent, dict):
            raise ValueError("a pattern is an object")
        pattern = resolve_pattern({"pattern": sent})
        return pattern if lays_anything(pattern) else None
    except Exception as exc:
        raise UiRequestError(_PATTERN_UNREADABLE, status_code=400, code=PATTERN_UNREADABLE) from exc


def _pattern_as_sent(sent: Any) -> Any | None:
    """The wall's Weaves and Images even when they lay nothing yet, or None.

    Only the Amplitude sliders' far ends are read from it: a Weave switched on
    or an Image given depth then starts with the right far end.
    """

    if not isinstance(sent, dict):
        return None
    from clayline.webui.weave_payload import resolve_pattern

    try:
        return resolve_pattern({"pattern": sent})
    except Exception:  # an unreadable pattern is _pattern's to refuse
        return None


def _blank(sent: Any, job: relief_tiles.TileJob | None) -> tuple[relief_tiles.Relief, list[str]]:
    """A new blank relief as tall as a request asks, for the width its job has.

    Answers with the relief and what is wrong with the height, if anything.  A
    wall whose numbers do not add up still gets a relief, so the plan can say
    what is wrong with them.
    """

    problem = _HEIGHT.problem(_object(sent).get("height_mm"))
    if problem is not None or job is None:
        return (
            relief_tiles.blank_relief(1.0, name=BLANK_NAME),
            [] if problem is None else [problem],
        )
    height = _number(sent["height_mm"])
    assert height is not None
    return relief_tiles.blank_relief(height / job.wall_width_mm, name=BLANK_NAME), []


def _switched_off(pattern: dict[str, Any]) -> dict[str, Any]:
    """Mesh Mode's pattern with every Weave and Image off, for a plain wall.

    The page sends it that way already.  It is done again here because a tile
    is only as deep as its wall's own pattern needs: a print file must never
    carry one the wall was not planned for.  ``pattern`` itself is not changed.
    """

    plain = dict(pattern)
    settings = pattern.get("settings")
    if isinstance(settings, dict):
        plain["settings"] = {**settings, "wave_on": False}
    extras = pattern.get("extra_weaves")
    if isinstance(extras, list):
        plain["extra_weaves"] = [
            {**extra, "settings": {**extra["settings"], "wave_on": False}}
            if isinstance(extra, dict) and isinstance(extra.get("settings"), dict)
            else extra
            for extra in extras
        ]
    images = pattern.get("images")
    if isinstance(images, list):
        plain["images"] = [
            {**image, "enabled": False} if isinstance(image, dict) else image for image in images
        ]
    return plain


def _pressed_wall(
    relief: relief_tiles.Relief, plan: relief_tiles.WallPlan, pattern: Any
) -> tuple[relief_tiles.WallPlan, Any]:
    """The wall with its Weaves and Images pressed to stand out no further than typed.

    Stands out at most (requested 2026-12-08): every Amplitude is pressed by
    the same share, on this wall only, so the furthest point of the face is
    no further from the wall than the number typed.  The back, the relief and
    a Tile depth typed do not move; where they alone stand out further, the
    Weaves and Images are pressed flat and the page says what the back needs.
    The plan's job keeps the share in ``pressed``.
    """

    from clayline.wall_pattern import pressed

    job = plan.job
    cap = float(job.stand_out_mm) * plan.grow
    # A tile left to follow grows with the deepest press, so the press moves
    # both its depth and its face; a Tile depth typed moves only the face.
    follows = job.body_depth_mm is None or plan.one_line
    share = 1.0
    for _ in range(_PRESS_TRIES):
        parts = relief_tiles.stand_off_printed(plan)
        moving = parts["crest"] + (parts["trough"] if follows else 0.0)
        if parts["stands_out"] <= cap + 1e-9 or moving <= 1e-12:
            break
        still = parts["stands_out"] - moving
        share *= max(0.0, cap - still) / moving
        inward, outward = _swing(relief, job, pressed(pattern, share), plan)
        job = dataclasses.replace(job, swing_in_mm=inward, swing_out_mm=outward, pressed=share)
        plan = relief_tiles.plan_wall(relief, job)
    return plan, pressed(pattern, share)


def _laid_wall(plan: relief_tiles.WallPlan, sent: Any) -> same_pattern.TileLaid:
    """The wall's own Weaves and Images as every tile without settings of its
    own lays them, unpressed (requested 2026-12-09)."""

    job = plan.job
    laying = same_pattern.Laying(
        steps=plan.lay,
        sent=sent,
        share=1.0,
        weaves=tuple(job.weave_lays),
        images=tuple(job.image_lays),
        own={},
        layer_mm=float(job.layer_mm),
        wall_w=float(plan.wall_w),
        wall_h=float(plan.wall_h),
        weave_skips=tuple(job.weave_skips),
        image_skips=tuple(job.image_skips),
    )
    return laying.wall()


def _with_laying(plan: relief_tiles.WallPlan, sent: Any) -> relief_tiles.WallPlan:
    """The planned wall with how it lays its Weaves and Images tile by tile,
    on every plan its tiles are built from (requested 2026-12-09)."""

    laying = same_pattern.laying_of(plan, sent)
    if laying and laying.own and not plan.problems:
        # A deeper local pattern needs clay behind its troughs. Only the
        # affected face moves out. Replanning the whole wall at the maximum
        # depth would change the files for all of its unchanged neighbors.
        job = plan.job
        _room_in, _room_out, room = relief_tiles.pattern_room(plan)
        lifts: dict[str, float] = {}
        reach = job.swing_out_mm
        measured: dict[str, tuple[float, float]] = {}
        for name in laying.own:
            tile = laying.of(name)
            if not tile.own:
                continue
            if tile.key not in measured:
                measured[tile.key] = _swing(plan.relief, job, tile.pattern, plan)
            inward, outward = measured[tile.key]
            lift = max(0.0, inward - job.swing_in_mm) if room is not None else 0.0
            if room is not None and lift + job.swing_in_mm + outward > room + 1e-6:
                raise ValueError(f"Tile {name} is too deep for the bed. Reduce its surface depth.")
            if job.stand_out_mm is not None and lift + outward > job.swing_out_mm + 1e-6:
                height = plan.body + plan.relief_depth + lift + outward
                if plan.fired(height) > job.stand_out_mm + 1e-6:
                    raise ValueError(
                        f"Tile {name} exceeds the wall's depth limit. Reduce its surface depth "
                        "or raise the limit."
                    )
            if lift > 1e-6:
                lifts[name] = lift
            reach = max(reach, lift + outward)
        laying = dataclasses.replace(laying, lifts=lifts, front_reach=reach)
    plan = dataclasses.replace(plan, laying=laying)
    if plan.edge_plans:
        plan = dataclasses.replace(
            plan,
            edge_plans=tuple(
                (edge, dataclasses.replace(own, laying=laying)) for edge, own in plan.edge_plans
            ),
        )
    return plan


def _choice_words(
    plan: relief_tiles.WallPlan, laid: same_pattern.TileLaid | None
) -> dict[str, Any] | None:
    """What the page shows beside each Weave's and Image's choice (requested
    2026-12-09), or None when every one is across the wall and no tile has
    settings of its own.

    ``steps`` are the wall's two steps, printed, or None where nothing
    repeats; ``weaves`` and ``images`` each one's choice, the numbers laid on
    each tile, printed, as the boxes hold them, and the line and tooltip
    beside its choice (``refused`` when it can't be the same on every tile,
    and why); ``groups`` the tiles that share a print file, by name, each
    shared one with its letter; ``files`` the words for them; ``tiles``, by
    name, what Mesh Mode is handed with each tile (``wall_lay``) and whether
    it has settings of its own (``own``).
    """

    laying = plan.laying
    if laying is None or laid is None:
        return None
    nudged = laid.laid
    smooth = plan.lay is None
    marked = laid.pattern
    # Whether each one's Skip layers and fades run along the wall, as laid
    # (requested 2026-12-10).
    along = {
        "weaves": [
            marked.settings.wall_rhythm,
            *(extra.wall_rhythm for extra in marked.extra_weaves),
        ],
        "images": [image.wall_rhythm for image in marked.images],
    }

    def counted(part: str, index: int) -> bool:
        return index < len(along[part]) and bool(along[part][index])

    weaves = []
    for index, choice in enumerate(laid.weaves):
        found = None if nudged is None else nudged.weaves[index]
        line, title, refused = same_pattern.weave_words(
            found, choice, smooth, along=counted("weaves", index)
        )
        was = None if found is None else found.was
        now = None if found is None else found.now
        weaves.append(
            {
                "weave": index + 1,
                "choice": choice,
                "lays": None if found is None else found.lays,
                "moved": bool(found is not None and found.same and found.moved),
                "wavelength": None if now is None else float(now[0]),
                "rotate_deg": None if now is None else float(now[1]),
                "twist": None if now is None else float(now[2]),
                # As set, so the page says only the numbers that moved.
                "was": None if was is None else [float(value) for value in was],
                "line": line,
                "title": title,
                "refused": refused,
                "along": counted("weaves", index),
            }
        )
    images = []
    for index, choice in enumerate(laid.images):
        found = None if nudged is None else nudged.images[index]
        line, title, refused = same_pattern.image_words(
            found, choice, smooth, along=counted("images", index)
        )
        images.append(
            {
                "image": index + 1,
                "choice": choice,
                "kind": None if found is None else found.kind,
                "lays": None if found is None else found.lays,
                "copies": None if found is None or found.copies is None else list(found.copies),
                "size_mm": (
                    None
                    if found is None or found.size_mm is None
                    else [float(value) for value in found.size_mm]
                ),
                # Turned a quarter, a copy's width runs up the wall.
                "quarter": bool(found is not None and found.quarter),
                "line": line,
                "title": title,
                "refused": refused,
                "along": counted("images", index),
            }
        )
    answer: dict[str, Any] = {
        "steps": None if plan.lay is None else plan.lay.as_json(),
        "weaves": weaves,
        "images": images,
        "groups": [],
        "files": "",
        "tiles": {
            tile.name: {
                "wall_lay": laying.lay_request(tile.name, tile.box[0], tile.box[1]),
                "own": laying.of(tile.name).own,
            }
            for tile in relief_tiles.wall_tiles(plan)
        },
    }
    if plan.lay is not None:
        groups = same_pattern.predicted_groups(plan)
        shared = 0
        marked = []
        for names in groups:
            mark = None
            if len(names) > 1:
                mark = same_pattern.letter(shared)
                shared += 1
            marked.append({"letter": mark, "count": len(names), "tiles": names})
        heights = np.asarray(plan.heights)
        relief = heights.size > 0 and float(np.ptp(heights)) > 0.0
        answer["groups"] = marked
        answer["files"] = same_pattern.files_line(groups, relief)
    return answer


def _swing(
    relief: relief_tiles.Relief,
    job: relief_tiles.TileJob,
    pattern: Any,
    plan: relief_tiles.WallPlan | None,
) -> tuple[float, float]:
    """How far a wall's Weaves and Images move its tiles' faces in and out, printed.

    Measured where they really fall on the wall (requested 2026-12-08): those
    laid across the wall over the wall, and those laid the same on every tile
    (marked, clayline.same_pattern) where the tiles lie in their cells, the
    two added, never short (requested 2026-12-09).  A tile's own settings
    never deepen the wall.  A face with no curves, such as a blank wall's,
    takes Wave depth on curves at 1, as its tiles' faces are laid (requested
    2026-12-08), wherever each is measured.
    """

    from clayline.wall_pattern import lays_anything, wall_swing

    curves = relief_tiles.face_has_curves(relief, job)
    if plan is None or plan.lay is None or not same_pattern.marks_any(pattern):
        wall_w, wall_h = relief_tiles.printed_wall_size(relief, job)
        return wall_swing(
            pattern, wall_w=wall_w, wall_h=wall_h, layer_mm=job.layer_mm, curves=curves
        )
    across, same = same_pattern.split_laid(pattern)
    inward, outward = wall_swing(
        same,
        wall_w=plan.lay.across,
        wall_h=plan.lay.up,
        layer_mm=job.layer_mm,
        region=same_pattern.read_region(plan),
        curves=curves,
        reach=True,
    )
    if lays_anything(across):
        wall_w, wall_h = relief_tiles.printed_wall_size(relief, job)
        more_in, more_out = wall_swing(
            across, wall_w=wall_w, wall_h=wall_h, layer_mm=job.layer_mm, curves=curves
        )
        inward, outward = inward + more_in, outward + more_out
    return inward, outward


def _most_amplitude(
    plan: relief_tiles.WallPlan, sized: Any, curves: bool
) -> dict[str, list[float | None]]:
    """How far each Weave's and Image's Amplitude can go on a wall (its
    slider's far end), each read in its own frame (requested 2026-12-09): one
    laid across the wall over the wall, with the room the others take; one
    laid the same on every tile over the cells, likewise.  ``curves`` is as
    the plan measured the wall with (requested 2026-12-08)."""

    from clayline.wall_pattern import amplitude_most, lays_anything, wall_swing

    job = plan.job
    room = relief_tiles.pattern_room(plan)
    if plan.lay is None or not same_pattern.marks_any(sized):
        return amplitude_most(
            sized,
            *room,
            wall_w=plan.wall_w,
            wall_h=plan.wall_h,
            layer_mm=job.layer_mm,
            curves=curves,
        )
    across, same = same_pattern.split_laid(sized)
    cells = {
        "wall_w": plan.lay.across,
        "wall_h": plan.lay.up,
        "layer_mm": job.layer_mm,
        "region": same_pattern.read_region(plan),
        "curves": curves,
        "reach": True,
    }
    if not lays_anything(across):
        return amplitude_most(same, *room, **cells)
    wall = {
        "wall_w": plan.wall_w,
        "wall_h": plan.wall_h,
        "layer_mm": job.layer_mm,
        "curves": curves,
    }

    def less(taken: tuple[float, float]) -> tuple[float | None, ...]:
        # The room one part leaves the other: in, out, and the two together.
        took_in, took_out = taken
        room_in, room_out, both = room
        return (
            None if room_in is None else max(0.0, room_in - took_in),
            None if room_out is None else max(0.0, room_out - took_out),
            None if both is None else max(0.0, both - took_in - took_out),
        )

    on_wall = amplitude_most(across, *less(wall_swing(same, **cells)), **wall)
    in_cells = amplitude_most(same, *less(wall_swing(across, **wall)), **cells)
    marks = {
        "weaves": [sized.settings.wall_cell, *(extra.wall_cell for extra in sized.extra_weaves)],
        "images": [image.wall_cell for image in sized.images],
    }
    return {
        part: [
            (in_cells if marked else on_wall)[part][index]
            for index, marked in enumerate(marks[part])
        ]
        for part in ("weaves", "images")
    }


def _printed_pattern(
    plan: relief_tiles.WallPlan, pattern: Any | None, sent: Any
) -> dict[str, Any] | None:
    """The Weaves and Images every tile's print file carries, or None for none.

    As sent with the wall, byte for byte; pressed to Stands out at most
    (requested 2026-12-08), as the wall was planned with them.  A wall laid
    tile by tile (requested 2026-12-09) asks for each print file with its own
    tile's pattern, by :func:`clayline.same_pattern.write_groups`; this is the
    wall's own, for the check made once before the save.
    """

    if pattern is None:
        return None
    if plan.laying is not None:
        return plan.laying.wall().asked
    if plan.job.pressed == 1.0:
        return sent
    from clayline.wave import pattern_to_json

    return json.loads(pattern_to_json(pattern))


def _print_request(
    asked: dict[str, Any],
    pattern: dict[str, Any] | None,
    wall_lay: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """What is asked of Mesh Mode for each tile, carrying the wall's own pattern.

    ``pattern`` is the wall's Weaves and Images as sent with the wall, or None
    for a wall that has none.  ``wall_lay`` is what Mesh Mode is handed with a
    tile of a wall laid tile by tile (requested 2026-12-09): the save asks for
    its print files as Mesh Mode does.  ``asked`` is not changed.
    """

    path = dict(asked["path"])
    path["pattern"] = _switched_off(path["pattern"]) if pattern is None else pattern
    # The wall's pattern is pressed here already, never again by Mesh Mode.
    path.pop("wall_press", None)
    path.pop("wall_lay", None)
    if wall_lay is not None:
        path["wall_lay"] = wall_lay
    return {**asked, "path": path}


# The keys a pattern's settings give the inside of a piece, in Mesh Mode's own
# names (weave.js INTERIOR_SETTINGS_KEYS).  A hollow piece carries none of them.
_INTERIOR_KEYS = (
    "interior",
    "solid_pattern",
    "infill_pattern",
    "infill_spacing_beads",
    "infill_angle_deg",
    "infill_base_layers",
    "infill_cap_layers",
    "infill_ramp_layers",
)


def _inside_request(asked: dict[str, Any], job: relief_tiles.TileJob) -> dict[str, Any]:
    """Mesh Mode's request for a tile with the wall's own Inside in place of Mesh Mode's.

    A wall keeps its own Bottom, Interior, Supports and Vase mode, and a pot
    in Mesh Mode keeps its own (requested 2026-12-08), so a bottom left on
    from a pot never goes into every tile.  Each is written where Mesh Mode's
    page writes it, so the request is the one the page would send with those
    settings: Vase mode in the slice and the pattern, and the seam it chains;
    Supports in the slice and the path; the inside in the pattern, a hollow one
    carrying no inside keys at all.  Under ribs the layers that close the edge
    a tile stands on are Mesh Mode's Base layers, and those closing its last
    edge its Roof layers; a filled inside has no bottom of its own.  What the
    wall does not choose, such as how far apart the ribs are, stays as Mesh
    Mode has it.  A setting already as the wall asks is left exactly as sent.
    ``asked`` is not changed.
    """

    slice_asked = dict(asked["slice"])
    path = dict(asked["path"])
    pattern = dict(path["pattern"])
    settings = dict(pattern.get("settings") or {})
    for place in (slice_asked, settings):
        if "z_blend" in place or job.vase:
            place["z_blend"] = job.vase
    if job.vase:
        settings["seam"] = "chained"
    if "supports_enabled" in slice_asked or job.supports:
        slice_asked["supports_enabled"] = job.supports
    supports = path.get("support_settings")
    if isinstance(supports, dict):
        path["support_settings"] = {**supports, "enabled": job.supports}
    elif job.supports:
        path["support_settings"] = {"enabled": True}
    kept = {key: settings.pop(key) for key in _INTERIOR_KEYS if key in settings}
    bottom = job.bottom_layers if job.interior == "hollow" else 0
    if "bottom_layers" in settings or bottom:
        settings["bottom_layers"] = bottom
    if job.interior != "hollow":
        settings.update(kept)
        settings["interior"] = job.interior
        if job.interior == "infill":
            settings["infill_base_layers"] = job.bottom_layers
            settings["infill_cap_layers"] = job.roof_layers
        # A filled inside cannot follow a wall that rises and falls as it
        # climbs, as Mesh Mode's own page says.
        if "profile_blend" in settings:
            settings["profile_blend"] = False
    pattern["settings"] = settings
    path["pattern"] = pattern
    return {**asked, "slice": slice_asked, "path": path}


def _one_line_request(asked: dict[str, Any]) -> dict[str, Any]:
    """What is asked of Mesh Mode for a one-line tile: Mesh Mode's own request
    with Bottom, Infill, Supports and Vase mode off.

    Each of them needs a closed loop of clay, and a one-line tile is one open
    line on every layer.  ``asked`` is not changed.
    """

    slice_asked = {**asked["slice"], "z_blend": False, "supports_enabled": False}
    path = dict(asked["path"])
    supports = path.get("support_settings")
    if isinstance(supports, dict):
        path["support_settings"] = {**supports, "enabled": False}
    pattern = path["pattern"]
    settings = pattern.get("settings")
    if isinstance(settings, dict):
        path["pattern"] = {
            **pattern,
            "settings": {**settings, "bottom_layers": 0, "interior": "hollow", "z_blend": False},
        }
    return {**asked, "slice": slice_asked, "path": path}


def _bed(profile: str) -> list[float] | None:
    """A printer's bed as long and as deep as it is, printed, or None unread."""

    from clayline.profiles import load_profile

    try:
        bounds = load_profile(profile).work_bounds
    except Exception:  # the plan stands without it
        return None
    return [float(bounds.max_x - bounds.min_x), float(bounds.max_y - bounds.min_y)]


def _skip_layers_mixed(plan: relief_tiles.WallPlan, pattern: Any) -> bool:
    """Whether a wall's Skip layers can't line up from tile to tile: a weave
    that prints skips layers, and its tiles differ in the edge they print on or
    in how many layers they print."""

    from clayline.shaped_tiles import printed_rise
    from clayline.wave import printed_weaves

    if not plan.tiles:
        return False
    weave_one, extras = printed_weaves(pattern)
    # A weave whose Skip layers run along the wall (requested 2026-12-10)
    # reads the same bands on angled pieces too.
    if not any(
        weave.settings.wave_on
        and weave.settings.layer_skip_enabled
        and not weave.settings.wall_rhythm
        for weave in (weave_one, *extras)
    ):
        return False
    layer = plan.job.layer_mm
    kinds = {
        (tile.edge, tile.angle, round(printed_rise(plan, tile) / layer)) for tile in plan.tiles
    }
    if relief_tiles.alternates(plan.job):
        # With Alternate on (requested 2026-12-08) the turned tiles' bands are
        # said under the choice, as a basket weave.  Tiles that differ on one
        # edge, or stand on a third, still don't line up, as on any wall.
        job = plan.job
        edges = [edge for edge, _angle, _layers in kinds]
        return len(edges) > len(set(edges)) or not set(edges) <= {
            job.stand_on,
            relief_tiles.TURNED_EDGE[job.stand_on],
        }
    return len(kinds) > 1


# The lines beside Alternate the edge it stands on (requested 2026-12-08;
# docs/plan-size-fields-and-outline-shapes.md, section 13.2).
_EASED_EACH_EDGE = (
    "Steep edges are eased for each tile's own edge, so they may not meet across joints."
)
_SKIP_BASKET = "Skip layers runs across the turned tiles, so its bands make a basket weave."
_FADES_TURN = (
    "Fade in and Fade out start from the edge each tile stands on, so on the turned tiles "
    "they run the other way."
)
_FADES_ALONG_TURN = (
    "Fades counted along the wall start from its left edge on tiles standing on a side, "
    "and from its bottom on the turned tiles."
)


def _alternate_lines(
    plan: relief_tiles.WallPlan, answer: Mapping[str, Any], pattern: Any | None
) -> dict[str, Any]:
    """What Alternate does to this wall, for the lines under the choice: which
    tiles stand on which edge, those kept on the chosen edge, and what changes
    at the joints, each true of the print or not said."""

    from clayline.wave import printed_weaves

    facts = relief_tiles.alternate_facts(plan)
    lines = [facts["kept_says"], facts["joint_says"]]
    turned = bool(facts["turned"])
    eased = answer.get("eased")
    if turned and eased is not None and eased["most_mm"] > 0.5:
        lines.append(_EASED_EACH_EDGE)
    if turned and pattern is not None:
        weave_one, extras = printed_weaves(pattern)
        weaves = [view for view in (weave_one, *extras) if view.settings.wave_on]
        if any(view.settings.layer_skip_enabled for view in weaves):
            lines.append(_SKIP_BASKET)
        # Fades counted along the wall (requested 2026-12-10) start from the
        # wall's edge, not from the edge each tile stands on.
        fades = [
            bool(view.settings.wall_rhythm)
            for view in weaves
            if view.settings.fade_in_layers > 0 or view.settings.fade_out_layers > 0
        ] + [
            bool(image.wall_rhythm)
            for image in getattr(pattern, "images", ())
            if image.enabled and (image.fade_in_layers > 0 or image.fade_out_layers > 0)
        ]
        if not all(fades):
            lines.append(_FADES_TURN)
        if any(fades):
            lines.append(_FADES_ALONG_TURN)
    sag = answer.get("sag") or []
    edges = {item["edge"] for item in sag}
    if turned and len(edges) == 1:
        # A weave can step past what the coil holds on one edge only: those
        # tiles are named on the wall and their cards, and this says so.
        (edge,) = edges
        count = len(sag)
        lines.append(
            f"Only tiles on their {edge} edge may sag: {count:,} "
            f"{'tile, shown' if count == 1 else 'tiles, shown'} in red. " + sag[0]["brings_back"]
        )
    facts["lines"] = [line for line in lines if line]
    return facts


def _pattern_not_printed(asked: dict[str, Any], pattern: Any) -> str | None:
    """Why Mesh Mode, as it is set, cannot print a wall's Weaves and Images."""

    supports = asked["path"].get("support_settings")
    if asked["slice"].get("supports_enabled") is True or (
        isinstance(supports, dict) and supports.get("enabled") is True
    ):
        return _PATTERN_NO_SUPPORTS
    return None


# Makes one tile's print file from the file just saved: its bytes and name, the
# wall's printer, coil width and layer height, and what Mesh Mode's page says it
# would ask.  Answers with the print file and how many warnings it carries, or
# raises for a tile that gets none.
PrintFile = Callable[..., tuple[bytes, int]]
_Drawn = TypeVar("_Drawn")


class Tessellations:
    """What the Tessellations routes keep between requests, and the work they do.

    One lock guards it all: plans, tiles and saves run in threads.
    """

    def __init__(self, print_file: PrintFile | None = None) -> None:
        self._print_file = print_file
        self._lock = threading.Lock()
        self._reliefs: OrderedDict[str, relief_tiles.Relief] = OrderedDict()
        self._saves: OrderedDict[str, _Save] = OrderedDict()
        self._asked = 0
        # The 3D view is asked for on its own count, so it and the wall view
        # never stand in for each other: each is overtaken only by a newer one
        # of its own.  They still draw one at a time.
        self._surface_asked = 0
        # A part of the wall, for a view zoomed in close (requested
        # 2026-12-09), has its own count too: a newer part overtakes it, and
        # the whole wall and it never stand in for each other.
        self._part_asked = 0
        self._drawing = threading.Lock()
        self._layout_lock = threading.Lock()
        self._last_layout: tuple[relief_tiles.TileJob, relief_tiles.WallPlan] | None = None

    # ------------------------------------------------------------- the relief

    def read_relief(self, body: bytes, query: Mapping[str, str]) -> dict[str, Any]:
        """Read one file as a relief and keep it, with the one read before it."""

        filename = _file_name(query.get("filename"))
        ending = Path(filename).suffix.lower()
        name = Path(filename).stem.strip() or "wall"
        model = ending in MODEL_ENDINGS
        if model:
            flip = query.get("flip", "").strip().lower() in {"1", "true"}
            turns = _quarter_turns(query.get("turns"))
            relief = _read_model(body, ending, flip=flip, turns=turns)
        elif ending in PICTURE_ENDINGS:
            # A picture is read as it stands.
            flip, turns = False, 0
            relief = _read_picture(body, name)
        else:
            raise _unreadable(_NOT_A_RELIEF)
        relief = dataclasses.replace(relief, name=name)
        relief_id = f"relief_{secrets.token_urlsafe(18)}"
        with self._lock:
            self._reliefs[relief_id] = relief
            while len(self._reliefs) > RELIEFS_KEPT:
                self._reliefs.popitem(last=False)
        depth = relief.depth_per_width
        flat_back = relief.facts.get("flat_back") if model else None
        # The model's own footprint, when it is not its box: the page offers
        # Follow the relief for it (requested 2026-12-07).
        footprint = relief.facts.get("footprint") if model else None
        return {
            "schema": "clayline.ui.tessellations-relief.v1",
            "relief_id": relief_id,
            "name": name,
            "filename": filename,
            "kind": "mesh" if model else "image",
            "aspect": float(relief.aspect),
            "depth_per_width": None if depth is None else float(depth),
            "flat_back": None if flat_back is None else bool(flat_back),
            "flip": flip,
            "turns": turns,
            # As shares of the wall: across from the left, up from the bottom.
            "footprint": footprint,
        }

    def _relief(self, relief_id: Any) -> relief_tiles.Relief:
        with self._lock:
            relief = self._reliefs.get(relief_id) if isinstance(relief_id, str) else None
        if relief is None:
            raise UiRequestError(_RELIEF_GONE, status_code=404, code=RELIEF_EXPIRED)
        return relief

    # --------------------------------------------------------------- the wall

    def _planned(
        self, payload: dict[str, Any]
    ) -> tuple[relief_tiles.Relief, relief_tiles.WallPlan | None, list[str], Any | None]:
        """The wall a request describes, everything that stops it, and its pattern.

        Plan, tile and save all come through here, so a tile is never drawn
        from numbers the plan would have listed as a problem, and is always as
        deep as the wall's Weaves and Images need.  The pattern is None for a
        wall that has none.
        """

        relief, plan, problems, pattern, _laid = self._planned_laid(payload)
        return relief, plan, problems, pattern

    def _preview_layout(
        self, relief: relief_tiles.Relief, job: relief_tiles.TileJob
    ) -> relief_tiles.WallPlan:
        """Share one blank wall layout between its picture and its numbers.

        Key on the entire requested job (including measured pattern depth)
        before the planner can adjust it. A blank relief varies only by
        aspect. Skip jobs with mutable dictionaries or per-tile artwork.
        Each request still lays its own pattern on the unadorned plan.
        """

        if relief.source != "blank" or any((job.tile_settings, job.outline_shapes, job.openings)):
            return relief_tiles.plan_wall(relief, job)
        with self._layout_lock:
            if self._last_layout is not None:
                previous, plan = self._last_layout
                if previous == job and plan.relief.aspect == relief.aspect:
                    return plan
            plan = relief_tiles.plan_wall(relief, job)
            self._last_layout = job, plan
            return plan

    def _planned_laid(
        self, payload: dict[str, Any], *, preview: bool = False
    ) -> tuple[
        relief_tiles.Relief,
        relief_tiles.WallPlan | None,
        list[str],
        Any | None,
        same_pattern.TileLaid | None,
    ]:
        """:meth:`_planned`, and the wall's own Weaves and Images as laid tile
        by tile when any is the same on every tile or a tile has settings of
        its own (requested 2026-12-08 and 2026-12-09), or None."""

        blank = payload.get("blank")
        relief = None if blank is not None else self._relief(payload.get("relief_id"))
        job, problems = _job(payload.get("job"))
        if relief is None:
            relief, more = _blank(blank, job)
            problems = [*problems, *more]
        pattern = _pattern(payload.get("pattern"))
        if job is None or problems:
            return relief, None, problems, pattern, None
        sent = payload.get("pattern")
        if pattern is None and job.tile_settings and isinstance(sent, dict):
            # A plain wall can have its first active layer on a single tile.
            # Keep the plain base for every other tile and let Laying resolve
            # only the overrides that still belong to this layout.
            from clayline.wall_pattern import lays_anything

            try:
                local = same_pattern.laying_of(relief_tiles.plan_wall(relief, job), sent)
                if local and any(lays_anything(local.of(name).pattern) for name in local.own):
                    pattern = local.wall().pattern
            except ValueError as exc:
                return relief, None, [str(exc)], pattern, None
        if pattern is None:
            # With nothing laid there is nothing to lay tile by tile.
            job = dataclasses.replace(
                job,
                weave_lays=(),
                image_lays=(),
                tile_settings=None,
                weave_skips=(),
                image_skips=(),
            )
        elif relief_tiles.is_smooth(job):
            # Smooth tiles can stand at different angles. Read their bands
            # in the same frame as the artwork, including on older projects
            # where the page never sent a choice for skips and fades.
            def bands(kind: str, terms: tuple[Any, ...]) -> tuple[str, ...]:
                own = job.tile_settings or {}
                if not own and not any(same_pattern.counts_layers(t) for t in terms):
                    return ()
                count = max([len(terms), *(len(tile.get(kind, ())) for tile in own.values())])
                return ("wall",) * count

            job = dataclasses.replace(
                job,
                weave_lays=(),
                image_lays=(),
                weave_skips=bands("weaves", (pattern.settings, *pattern.extra_weaves)),
                image_skips=bands("images", pattern.images),
            )
        if job.vase:
            # Vase mode climbs in one line with no layers to count along the
            # wall (requested 2026-12-10): they count on each tile.
            job = dataclasses.replace(job, weave_skips=(), image_skips=())
        laid = None
        cell = None
        tile_by_tile = (
            same_pattern.any_same(job.weave_lays, job.image_lays)
            or bool(job.tile_settings)
            or same_pattern.any_wall(job.weave_skips, job.image_skips)
        )
        if tile_by_tile:
            # The Weaves and Images laid the same on every tile are nudged
            # before they are measured and pressed: the wall's steps come
            # first, from the wall as planned without them (requested
            # 2026-12-08; each its own choice, 2026-12-09).
            try:
                cell = relief_tiles.plan_wall(relief, job)
            except ValueError as exc:
                return relief, None, [str(exc)], pattern, None
            laid = _laid_wall(cell, sent)
            pattern = laid.pattern
        if pattern is not None:
            # Measured where the Weaves and Images really fall on this wall,
            # so the tiles are no deeper than they need (requested 2026-12-08).
            # A blank wall has no curves, so Wave depth on curves is taken
            # at 1 there, as its tiles' faces are laid.
            inward, outward = _swing(relief, job, pattern, cell)
            job = dataclasses.replace(job, swing_in_mm=inward, swing_out_mm=outward)
        try:
            plan = (
                self._preview_layout(relief, job)
                if preview
                else relief_tiles.plan_wall(relief, job)
            )
            if cell is not None and plan.lay != cell.lay:
                # The steps moved with the depth: nudged and measured again on
                # the wall as it is.
                laid = _laid_wall(plan, sent)
                pattern = laid.pattern
                inward, outward = _swing(relief, job, pattern, plan)
                job = dataclasses.replace(job, swing_in_mm=inward, swing_out_mm=outward)
                plan = relief_tiles.plan_wall(relief, job)
            if pattern is not None and job.stand_out_mm is not None:
                plan, pattern = _pressed_wall(relief, plan, pattern)
            if tile_by_tile:
                plan = _with_laying(plan, sent)
        except ValueError as exc:
            return relief, None, [str(exc)], pattern, None
        problems = list(plan.problems)
        if not problems and _row_points(plan) > MOST_ROW_POINTS:
            problems.append(_WALL_TOO_LARGE)
        return relief, plan, problems, pattern, laid

    def _wall(self, payload: dict[str, Any]) -> tuple[relief_tiles.WallPlan, Any | None]:
        """A wall with nothing in its way and its pattern, for a tile or a save."""

        _relief, plan, problems, pattern = self._planned(payload)
        if plan is None or problems:
            raise UiRequestError(
                problems[0], status_code=400, code=WALL_BLOCKED, data={"problems": problems}
            )
        return plan, pattern

    def _fit_grid(
        self, payload: dict[str, Any], plan: relief_tiles.WallPlan, asked: int
    ) -> dict[str, int] | None:
        """Find a printable grid without changing the requested wall or printer.

        A rectangular grid usually needs just one check. Adding a row can
        introduce a new print edge with Alternate, and nested shapes can
        overhang their pitch. Bound the extra work during interactive edits.
        """

        counts = {"columns": plan.job.columns, "rows": plan.job.rows}
        leaning = plan.job.shape == "brick" and plan.job.brick_kind == "leaning"
        for attempt in range(6 if leaning else 4):
            if self._overtaken(asked) or not plan.problems:
                break
            candidate = counts.copy()
            for problem in plan.problems:
                if isinstance(problem, relief_tiles.GridLimit):
                    axis = problem.axis
                    candidate[axis] = max(candidate[axis], problem.needed(plan))
                    continue
                if not attempt or not leaning:
                    return None
                # Narrowing a leaning brick can unbalance it. A shorter row
                # reduces the sideways shift of its top edge at the same lean.
                candidate = {**counts, "rows": counts["rows"] + 1}
                break

            # Re-read the actual request, including its requested backing,
            # pattern, openings, and all the usual count and drawing limits.
            job = {**(payload.get("job") or {}), **candidate}
            _, check, problems, _, _ = self._planned_laid({**payload, "job": job}, preview=True)
            if not problems:
                return candidate
            if check is None:
                break
            counts, plan = candidate, check
        return None

    def plan(self, payload: Any) -> dict[str, Any]:
        """A wall's numbers, its tiles' names and, if asked, a picture of it."""

        with self._lock:
            self._asked += 1
            asked = self._asked
        payload = _object(payload)
        relief, plan, problems, pattern, laid = self._planned_laid(payload, preview=True)
        answer: dict[str, Any] = {
            "schema": "clayline.ui.tessellations-plan.v1",
            "ok": not problems,
            "problems": problems,
            # What was changed so the wall could be made, such as a hanger
            # left off tiles too short for it.  Nothing in the way.
            "warnings": [],
            # Categories travel with the original text, even if some notes
            # are filtered out before this response is built.
            "warning_kinds": [],
            "backing": {},
            "facts": None,
            "names": [],
            # Each tile's place and outline on the wall, fired (_tiles_fired).
            "tiles": [],
            "stem": relief_tiles._file_stem(relief.name),
            "folder_name": None,
            "eased": None,
            "picture": None,
            "picture_size": None,
            # How far the wall's Weaves and Images can move its face, fired:
            # in towards the wall, which every tile is that much deeper for,
            # and out from it.  None for a wall that has none.
            "pattern": None,
            # About how much clay the wall takes and how long its tiles take
            # to print, worked out with the picture or the numbers
            # (requested 2026-12-07).  None while there are problems, for a
            # plan overtaken, or when it could not be counted.
            "clay": None,
            # The printer's bed, printed, as long and as deep as a tile may
            # stand on it: how far the wall's Weaves and Images may go deep
            # on the page (requested 2026-12-07).  None with no wall.
            "bed_mm": None,
            # Where each Weave's and each Image's Amplitude slider ends on
            # this wall, printed: the far end fills the tile (requested
            # 2026-12-07).  Given whenever the page sends the Weaves and
            # Images, even ones that lay nothing yet.  None with no wall.
            "most_amplitude": None,
            # The tiles whose face steps further from one layer to the next
            # than a coil holds on the coil below, so they may sag as they
            # print: each one's name, place, the layers and what the wall
            # view says of it (requested 2026-12-07).  An empty list when
            # every tile holds; None when the tiles were not measured: a plan
            # with problems, or one overtaken.
            "sag": None,
            # How far the wall stands out from the wall it hangs on, fired,
            # and what makes that up: relief_tiles.stand_off (requested
            # 2026-12-08).  None with no wall.
            "depth": None,
            # With Stands out at most typed and Weaves or Images on: the share
            # of their Amplitudes kept to fit it, and the number typed, fired.
            # None otherwise.
            "pressed": None,
        }
        # Mesh Mode's settings the clay count takes, as the page sends them,
        # with the wall's own inside and bottom, as its print files have them
        # (requested 2026-12-08).
        clay_settings = wall_clay.ClaySettings.from_sent(payload.get("print"))
        if plan is not None:
            job = plan.job
            if problems and payload.get("fit_grid") is True:
                fit = self._fit_grid(payload, plan, asked)
                if fit is not None:
                    answer["fit_grid"] = fit
            clay_settings = dataclasses.replace(
                clay_settings,
                interior=job.interior,
                bottom_layers=job.bottom_layers if job.interior == "hollow" else 0,
            )
            answer["stem"] = _stem(plan)
            answer["warnings"] = list(plan.warnings)
            answer["warning_kinds"] = [getattr(note, "kind", "wall") for note in plan.warnings]
            answer["facts"] = relief_tiles.wall_facts(plan)
            if not problems:
                answer["backing"] = _backing_options(plan, answer["facts"])
            answer["depth"] = relief_tiles.stand_off(plan)
            if pattern is not None and job.stand_out_mm is not None:
                answer["pressed"] = {
                    "share": float(job.pressed),
                    "stand_out_fired": float(job.stand_out_mm),
                }
            answer["bed_mm"] = _bed(job.profile)
            # Pressed to Stands out at most, the sliders still hold the
            # Amplitudes as set, so their far ends are read from those.
            sized = (
                pattern
                if pattern is not None and job.pressed == 1.0
                else _pattern_as_sent(payload.get("pattern"))
            )
            if sized is not None and plan.lay is not None and sized is not pattern:
                # The same on every tile (requested 2026-12-08), each as chosen
                # (2026-12-09): read as laid.
                sized = same_pattern.nudge(
                    sized, plan.lay, job.layer_mm, job.weave_lays, job.image_lays
                ).pattern
            if sized is not None:
                answer["most_amplitude"] = _most_amplitude(
                    plan, sized, relief_tiles.face_has_curves(relief, job)
                )
            tiles = _tiles_fired(plan)
            # Each row's names from the left: a row of bricks may hold a part
            # brick more than the next.
            answer["names"] = [
                [tile["name"] for tile in tiles if tile["row"] == row]
                for row in range(relief_tiles.tile_rows(plan))
            ]
            answer["tiles"] = tiles
            answer["folder_name"] = _folder_name(plan)
            if plan.outline is not None:
                # The outline the tiles were cut by, fired, counter-clockwise
                # from the wall's bottom left, so the page draws the same line
                # (requested 2026-12-07).  A rectangle wall's answer has no
                # such key.
                answer["outline"] = {
                    "kind": job.outline,
                    "smooth": bool(job.outline_smooth),
                    "points_mm": [
                        [float(plan.fired(u)), float(plan.fired(v))] for u, v in plan.outline
                    ],
                }
                if plan.outline_parts:
                    # Every part of an outline of shapes that don't touch,
                    # the first being points_mm (requested 2026-12-08).
                    answer["outline"]["parts_mm"] = [
                        [[float(plan.fired(u)), float(plan.fired(v))] for u, v in ring]
                        for ring in plan.outline_parts
                    ]
            if plan.holes:
                # The openings as they cut the wall, joined where they
                # overlap, fired, counter-clockwise, each with the numbers of
                # the openings in it, so the page draws the same holes
                # (requested 2026-12-08).  A wall without openings has none.
                answer["holes"] = [
                    {
                        "points_mm": [
                            [float(plan.fired(u)), float(plan.fired(v))] for u, v in ring
                        ],
                        "numbers": list(numbers),
                    }
                    for ring, numbers in plan.holes
                ]
            if plan.opening_says:
                # What is said beside each opening, by its number from 1.
                answer["opening_says"] = {str(number): words for number, words in plan.opening_says}
            if job.gaps:
                # The tiles the potter left out, drawn dashed and still picked
                # (requested 2026-12-08), as the tiles are listed; and the gap
                # points no tile holds any more, by their place in the job.
                answer["gaps"] = _tiles_fired(plan, plan.gap_tiles)
                for listed, number, held in zip(
                    answer["gaps"], plan.gap_numbers, plan.gap_held, strict=True
                ):
                    # Its place in the job's list of gaps, and every point it
                    # holds: Put it back takes them all away.
                    listed["gap"] = number
                    listed["held"] = list(held)
                answer["gaps_gone"] = list(plan.gaps_gone)
            if pattern is not None:
                answer["pattern"] = {
                    "inward_fired": float(plan.fired(job.swing_in_mm)),
                    "outward_fired": float(plan.fired(job.swing_out_mm)),
                }
                if _skip_layers_mixed(plan, pattern):
                    answer["warnings"].append(_SKIP_LAYERS_MIXED)
                    answer["warning_kinds"].append("wall")
                    answer["facts"]["warnings"].append(_SKIP_LAYERS_MIXED)
            # How far a coil may sit from the coil below, as Mesh Mode's own
            # check reads the Weaves and Images sent, laid or not.
            limit = tile_sag.sag_limit(job.coil_mm, pattern if pattern is not None else sized)
            drawn: dict[str, Any] = {}
            if payload.get("picture") and not problems:
                drawn = self._picture(plan, asked, pattern, clay_settings, limit)
                answer.update(drawn)
            if not problems and "eased" not in drawn:
                # The numbers that go beside the picture, worked out without
                # it when none is drawn: the 3D view's plans ask for none
                # (requested 2026-12-07), and give the same warnings.  As heavy
                # as the picture's own, so they take their turn with them.
                def numbers_and_clay() -> tuple[dict[str, Any], dict[str, Any] | None]:
                    counter = wall_clay.ClayCounter(plan, pattern, clay_settings)
                    numbers = relief_tiles.wall_numbers(plan, pattern, clay=counter, sag=limit)
                    return numbers, counter.totals()

                counted = self._in_turn(lambda: self._overtaken(asked), numbers_and_clay)
                numbers = None
                if counted is not None:
                    numbers, answer["clay"] = counted
                if numbers is not None:
                    answer["eased"] = {
                        "most_mm": float(plan.fired(numbers["eased"])),
                        "share": float(numbers["eased_share"]),
                    }
                    drawn["_line"] = (numbers["lean_overstep"], int(numbers["line_breaks"]))
                    drawn["_sag"] = numbers["sag"]
            line = drawn.pop("_line", None)
            answer.pop("_line", None)
            measured = drawn.pop("_sag", None)
            answer.pop("_sag", None)
            if measured is not None:
                self._sagging(answer, plan, measured, limit, sized)
            if plan.one_line and pattern is not None and line is not None:
                # A one-line tile's Weaves and Images move its line after the
                # lean is eased, so the potter is told when they step it past
                # the lean, and when they move its ends too far from one layer
                # to the next for it to carry on, with the picture or without it.
                overstep, breaks = line
                for kind, sentence in (
                    ("lean", relief_tiles.lean_warning(plan, overstep)),
                    ("breaks", relief_tiles.line_break_warning(plan, breaks)),
                ):
                    if sentence is not None:
                        answer["warnings"].append(sentence)
                        answer["warning_kinds"].append(kind)
                        answer["facts"]["warnings"].append(sentence)
            if relief_tiles.alternates(job):
                answer["alternate"] = _alternate_lines(plan, answer, pattern)
            lay = _choice_words(plan, laid)
            if lay is not None:
                answer["lay"] = lay
        return answer

    @staticmethod
    def _sagging(
        answer: dict[str, Any],
        plan: relief_tiles.WallPlan,
        measured: Mapping[tuple[int, int], tile_sag.Sag],
        limit: float,
        pattern: Any | None,
    ) -> None:
        """Name in ``answer`` the tiles that may sag, and add the inspector's line
        counting them (requested 2026-12-07)."""

        risky = sorted((key, sag) for key, sag in measured.items() if sag.risky)
        # The edge each tile stands on to print: rectangles stand on the one
        # the potter chose, and each other shape's piece on its own.  Only a
        # rectangle standing on the potter's own edge turns with it: a piece
        # an outline cut, or a tile that changes size smoothly, may stand on
        # another edge the potter does not choose.
        own = {(tile.row, tile.column): tile.edge for tile in plan.tiles}
        chosen = plan.job.shape == "rectangle" and not relief_tiles.is_smooth(plan.job)
        # With Alternate on (requested 2026-12-08), no one edge turns every
        # tile the potter's way: a tile on the turned edge comes back to the
        # chosen one with Alternate off, and nothing else is named.
        alternating = relief_tiles.alternates(plan.job)
        turned_edge = relief_tiles.TURNED_EDGE[plan.job.stand_on]

        def edge(key: tuple[int, int]) -> str:
            return own.get(key, plan.job.stand_on)

        def turns(key: tuple[int, int]) -> bool:
            if alternating:
                return edge(key) == turned_edge and plan.job.stand_on in ("left", "right")
            return chosen and edge(key) == plan.job.stand_on

        def back(words: str, keys: list[tuple[int, int]]) -> str:
            # On a wall that alternates, standing the turned tiles on their
            # left or right edge is Alternate off.
            if alternating and keys and all(turns(key) for key in keys):
                for them in ("it", "them"):
                    long = f"standing {them} on the Left or Right edge"
                    words = words.replace(long, "Alternate off")
            return words

        answer["sag"] = [
            {
                "name": plan.tile_name(row, column),
                "row": row,
                "column": column,
                "layers": [sag.first, sag.last],
                "step_mm": float(sag.worst),
                # The clay's reason, and what brings this tile back, as the
                # wall view says it over the tile and the tile's card when picked.
                "says": tile_sag.tile_sentence(sag, limit)
                + " "
                + back(
                    tile_sag.what_brings_it_back(
                        pattern, True, (edge((row, column)),), turns((row, column))
                    ),
                    [(row, column)],
                ),
            }
            for (row, column), sag in risky
        ]
        if alternating:
            # The edge each stands on, and what brings them all back, for the
            # line under Alternate (requested 2026-12-08).
            keys = [key for key, _sag in risky]
            together = back(
                tile_sag.what_brings_it_back(
                    pattern,
                    len(keys) == 1,
                    {edge(key) for key in keys},
                    bool(keys) and all(turns(key) for key in keys),
                ),
                keys,
            )
            for item, key in zip(answer["sag"], keys, strict=True):
                item["edge"] = edge(key)
                item["brings_back"] = together
        if risky:
            worst = max(sag.worst for _key, sag in risky)
            edges = {edge(key) for key, _sag in risky}
            turnable = all(turns(key) for key, _sag in risky)
            line = tile_sag.wall_sentence(
                len(risky), len(measured), worst, limit, pattern, edges, turnable
            )
            line = back(line, [key for key, _sag in risky])
            answer["warnings"].append(line)
            answer["warning_kinds"].append("sag")
            # The wall's facts carry its warnings too, as they carry a one-line
            # tile's lean and breaks.
            answer["facts"]["warnings"].append(line)

    def _part(
        self,
        plan: relief_tiles.WallPlan,
        pattern: Any | None,
        part: dict[str, Any],
        asked: int,
        answer: dict[str, Any],
    ) -> dict[str, Any]:
        """A part of the wall for a view zoomed in close, one sample to each
        printed layer (relief_tiles.wall_part, requested 2026-12-09): its
        heights for the 3D view, or for the flat view a picture of it lit as
        the wall's picture is.  Answered under ``part``, every length fired;
        a newer part overtakes it."""

        grow = plan.grow
        left, bottom, wide, tall = part["box"]
        box = (left * grow, bottom * grow, (left + wide) * grow, (bottom + tall) * grow)
        focus = part["focus"]
        if focus is not None:
            focus = (focus[0] * grow, focus[1] * grow)
        picture = part["picture"]

        def draw() -> tuple[dict[str, Any], bytes | None]:
            try:
                drawn = relief_tiles.wall_part(
                    plan,
                    box,
                    max_cells=PICTURE_CELLS if picture else SURFACE_CELLS,
                    pattern=pattern,
                    focus=focus,
                )
                png = None
                if picture:
                    step_u, step_v = drawn["step"]
                    png = relief_tiles.png_bytes(
                        relief_tiles.shaded(drawn["heights"], (step_v, step_u))
                    )
                return drawn, png
            except Exception as exc:
                raise UiRequestError(_CANT_DRAW_WALL, status_code=422, code=SURFACE_FAILED) from exc

        made = self._in_turn(lambda: self._part_overtaken(asked), draw)
        if made is None:
            answer["overtaken"] = True
            return answer
        drawn, png = made
        rows, columns = drawn["heights"].shape
        step_u, step_v = drawn["step"]
        x, y = drawn["origin"]
        answer["part"] = {
            # Sample (row r, column c) sits at the middle of its cell:
            # x_mm + (c + 0.5) * cell_mm[0] across from the wall's left edge
            # and y_mm + (r + 0.5) * cell_mm[1] up from its bottom edge.
            "x_mm": float(plan.fired(x)),
            "y_mm": float(plan.fired(y)),
            "columns": int(columns),
            "rows": int(rows),
            "cell_mm": [float(plan.fired(step_u)), float(plan.fired(step_v))],
            "width_mm": float(plan.fired(columns * step_u)),
            "height_mm": float(plan.fired(rows * step_v)),
            "layer_mm": float(plan.fired(plan.job.layer_mm)),
            # The tiles the part holds whole, as the wall's tiles list them.
            "inside": [int(index) for index in drawn["inside"]],
            # As the whole wall's: little-endian float32 heights, fired, and
            # one byte a sample, 1 in a gap; or the picture, its top row first.
            "heights": None,
            "joint": None,
            "picture": None,
            "picture_size": None,
        }
        if png is None:
            heights = drawn["heights"] / grow
            answer["part"]["heights"] = b64encode(heights.astype("<f4").tobytes()).decode("ascii")
            answer["part"]["joint"] = b64encode(drawn["joint"].astype("u1").tobytes()).decode(
                "ascii"
            )
        else:
            answer["part"]["picture"] = "data:image/png;base64," + b64encode(png).decode("ascii")
            answer["part"]["picture_size"] = [int(columns), int(rows)]
        return answer

    def _overtaken(self, asked: int) -> bool:
        with self._lock:
            return asked != self._asked

    def _surface_overtaken(self, asked: int) -> bool:
        with self._lock:
            return asked != self._surface_asked

    def _part_overtaken(self, asked: int) -> bool:
        with self._lock:
            return asked != self._part_asked

    def _in_turn(self, overtaken: Callable[[], bool], draw: Callable[[], _Drawn]) -> _Drawn | None:
        """What ``draw`` makes, drawn in its turn, or None once ``overtaken`` says so.

        One drawing runs at a time: the wall view, the 3D view and the picture
        a save ends with.  One overtaken while it waits its turn is never
        drawn, and one overtaken while it draws is thrown away.
        """

        while not self._drawing.acquire(timeout=0.05):
            if overtaken():
                return None
        try:
            if overtaken():
                return None
            drawn = draw()
        finally:
            self._drawing.release()
        return None if overtaken() else drawn

    def _picture(
        self,
        plan: relief_tiles.WallPlan,
        asked: int,
        pattern: Any | None = None,
        clay_settings: wall_clay.ClaySettings | None = None,
        sag: float | None = None,
    ) -> dict[str, Any]:
        """The wall as it will print, for the plan asked for last and no other.

        A plan overtaken by a newer one before its picture is drawn answers
        without it.  The wall's clay is counted on the way, and with ``sag``
        every tile is measured against it (relief_tiles.wall_look).
        """

        def draw() -> tuple[dict[str, Any], Any, bytes, dict[str, Any] | None]:
            counter = wall_clay.ClayCounter(
                plan, pattern, clay_settings or wall_clay.ClaySettings()
            )
            try:
                look = relief_tiles.wall_look(
                    plan, max_cells=PICTURE_CELLS, pattern=pattern, clay=counter, sag=sag
                )
                grey = relief_tiles.shaded(look["surface"], look["cell"], look["lines"])
                return look, grey, relief_tiles.png_bytes(grey), counter.totals()
            except Exception as exc:
                raise UiRequestError(_CANT_DRAW_WALL, status_code=422, code=PICTURE_FAILED) from exc

        drawn = self._in_turn(lambda: self._overtaken(asked), draw)
        if drawn is None:
            return {}
        look, grey, png, clay = drawn
        answer = {
            "eased": {
                "most_mm": float(plan.fired(look["eased"])),
                "share": float(look["eased_share"]),
            },
            "picture": "data:image/png;base64," + b64encode(png).decode("ascii"),
            "picture_size": [int(grey.shape[1]), int(grey.shape[0])],
            "clay": clay,
        }
        if plan.one_line and pattern is not None:
            # Handed back to plan(), which takes it out of the answer.
            answer["_line"] = (float(look["lean_overstep"]), int(look["line_breaks"]))
        if sag is not None:
            # The same: plan() names the tiles that may sag.
            answer["_sag"] = look.get("sag")
        return answer

    # ------------------------------------------------------- the wall in 3D

    def surface(self, payload: Any) -> dict[str, Any]:
        """The whole wall as it will hang, as a light grid of heights for its 3D view.

        Asked with the same payload as a plan (requested 2026-12-06), so it is
        worked out from the same numbers and stopped by the same problems,
        which it answers in place of a grid.  Every length is fired.  A newer
        surface overtakes it the way a newer plan overtakes a picture; it then
        answers ``overtaken`` with no grid.
        """

        payload = _object(payload)
        part = _part_asked(payload.get("part"))
        with self._lock:
            if part is None:
                self._surface_asked += 1
                asked = self._surface_asked
            else:
                self._part_asked += 1
                asked = self._part_asked
        _relief, plan, problems, pattern, _laid = self._planned_laid(payload, preview=True)
        answer: dict[str, Any] = {
            "schema": "clayline.ui.tessellations-surface.v1",
            "ok": not problems,
            "problems": problems,
            "overtaken": False,
            # Sample (row r, column c) sits at the middle of its cell:
            # (c + 0.5) * width_mm / columns across from the wall's left edge
            # and (r + 0.5) * height_mm / rows up from its bottom edge.
            "columns": None,
            "rows": None,
            "cell_mm": None,
            "width_mm": None,
            "height_mm": None,
            "depth_mm": None,
            # Little-endian float32, rows by columns, row 0 at the bottom: how
            # far the front of the clay stands out from the wall, Weaves and
            # Images and the tile's depth included.  0 in the gaps.
            "heights": None,
            # One byte a sample, the same way round: 1 in a gap between tiles.
            "joint": None,
            "tiles": None,
            # So the view can draw each tile whole, its back as well as its
            # face (requested 2026-12-07).  The design the tiles are built
            # with, after a hanger that does not fit is left off.
            "design": None,
            # The coil's width: a one-line tile is one coil thick.
            "coil_mm": None,
            # The clay's own back up every tile as it hangs, [up, out] from
            # the tile's bottom edge and the wall, bottom edge to top edge;
            # and the middle of its coil there, as the tile's file lays it.
            # None for a one-line tile.
            "back": None,
            "back_line": None,
            # The rail each row hangs on, at the wood's own size: its
            # thickness out from the wall, its height, the outline of its end
            # ([up, out] from its bottom edge at the wall), and each rail's top
            # edge up from the bottom of the wall, bottom row first, leaving
            # out a row that hangs on none.  None with no rail.
            "rail": None,
        }
        if plan is None or problems:
            return answer
        if part is not None:
            return self._part(plan, pattern, part, asked, answer)

        def draw() -> dict[str, Any]:
            try:
                return relief_tiles.wall_surface(plan, max_cells=SURFACE_CELLS, pattern=pattern)
            except Exception as exc:
                raise UiRequestError(_CANT_DRAW_WALL, status_code=422, code=SURFACE_FAILED) from exc

        drawn = self._in_turn(lambda: self._surface_overtaken(asked), draw)
        if drawn is None:
            answer["overtaken"] = True
            return answer
        heights = drawn["heights"] / plan.grow
        rows, columns = heights.shape
        width = plan.fired(plan.wall_w)
        answer.update(
            {
                "columns": int(columns),
                "rows": int(rows),
                "cell_mm": float(width / columns),
                "width_mm": float(width),
                "height_mm": float(plan.fired(plan.wall_h)),
                "depth_mm": float(plan.fired(plan.body)),
                "heights": b64encode(heights.astype("<f4").tobytes()).decode("ascii"),
                "joint": b64encode(drawn["joint"].astype("u1").tobytes()).decode("ascii"),
                # Each tile's place on the wall, fired, from the bottom left:
                # the bottom row first, each row left to right.  x_mm to h_mm
                # are its box, and outline_mm its corners, counter-clockwise.
                "tiles": _tiles_fired(plan),
            }
        )
        job = plan.job
        # The rows that hang on a rail; None where every row does.
        railed: set[int] | None = None
        if plan.tiles and job.design in relief_tiles.HANGERS:
            from clayline.shaped_hangers import HANGER_SHAPES, piece_back

            if (
                job.shape in HANGER_SHAPES
                or relief_tiles.is_smooth(job)
                or job.outline != "rectangle"
                or bool(plan.holes)
            ):
                # A wall cut by an outline too: a cut piece keeps its whole
                # tile's groove only where it holds it (requested 2026-12-07).
                railed = set()
                # A hexagon's or fish scale's groove sits where its own band
                # puts it, so each piece carries its own back (requested
                # 2026-12-07): [up, out] from the wall's bottom edge and the
                # wall, fired, from the piece's bottom edge to its top; flat
                # on the wall for a piece with no groove.  So does a tile that
                # changes size smoothly, wherever its print chords hold a
                # level groove. A wall of rectangles all one size or in steps has
                # no such key.
                for listed, tile in zip(answer["tiles"], plan.tiles, strict=True):
                    back = piece_back(plan, tile)
                    if back is not None:
                        railed.add(tile.row)
                        if tile.edge_channel is not None:
                            from clayline import edge_rails

                            listed["back_sections_mm"] = edge_rails.sections(plan, tile, columns)
                    listed["back_mm"] = (
                        _fired_points(back, plan.grow)
                        if back is not None
                        else [
                            [listed["y_mm"], 0.0],
                            [listed["y_mm"] + listed["h_mm"], 0.0],
                        ]
                    )
        section = relief_tiles.rail_section(job)
        rail = relief_tiles.wall_facts(plan).get("rail") if section is not None else None
        # A wall of tiles in steps lists its short rails as pieces instead.
        tops = [] if rail is None else list(rail.get("top_edges_fired", ()))
        if railed is not None:
            # A row of hexagons or fish scales all too short for the groove
            # hangs on no rail (the plan's warning says so), so none is drawn
            # through its flat pieces (requested 2026-12-07).
            tops = [top for row, top in enumerate(tops) if row in railed]
        # A row made flat all along hangs on no rail, and none is drawn for it.
        tops = [float(top) for top in tops if top is not None]
        answer.update(
            {
                "design": job.design,
                "coil_mm": float(plan.fired(job.coil_mm)),
                "back": _fired_points(drawn["back"], plan.grow),
                "back_line": _fired_points(drawn["back_line"], plan.grow),
                "rail": (
                    None
                    if rail is None
                    else {
                        "thickness_mm": float(job.rail_thickness_mm),
                        "height_mm": float(job.rail_height_mm),
                        "section": section.tolist(),
                        "tops_mm": tops,
                    }
                ),
            }
        )
        if "backs" in drawn:
            # Tiles in steps each have their own size's back, the biggest
            # first (requested 2026-12-07).
            answer["backs"] = [_fired_points(back, plan.grow) for back in drawn["backs"]]
        if answer["rail"] is not None and rail is not None and "pieces" in rail:
            # Tiles in steps, and tiles that change size smoothly on an
            # upright edge, hang on a short rail of their own (requested
            # 2026-12-07): each piece's left end, length and top edge.
            answer["rail"]["pieces"] = [
                {
                    "left_mm": float(piece["left_fired"]),
                    "width_mm": float(piece["width_fired"]),
                    "top_mm": float(piece["top_edge_fired"]),
                }
                for piece in rail["pieces"]
            ]
        elif answer["rail"] is not None and rail is not None and rail.get("runs_fired"):
            # On a wall cut by an outline each row's rail stops short of it
            # (requested 2026-12-08): each stretch at its row's top edge.
            answer["rail"]["pieces"] = [
                {"left_mm": float(left), "width_mm": float(length), "top_mm": float(top)}
                for top, spans in zip(rail["top_edges_fired"], rail["runs_fired"], strict=True)
                if top is not None and spans
                for left, length in spans
            ]
        return answer

    # --------------------------------------------------------------- one tile

    def test_bar(self, payload: Any) -> tuple[bytes, str, tuple[float, float]]:
        """The shrinkage test bar's print file (requested 2026-12-08).

        A plain closed loop like a flat tile, two coils deep, 120 mm long and
        about 50 mm tall as printed, standing on its long edge: no relief, no
        Weaves or Images, no bottom and no supports, built at shrinkage 0
        whatever the wall's is.  ``payload["printer"]`` is the printer, coil
        and layer the wall is drawn for, ``payload["print_files"]`` what Mesh
        Mode's page asks for a wall tile with its pattern off; the bar is
        sliced as Save all tiles slices a tile, and nothing in Mesh Mode
        changes.  Returns the print file, the header that names its download,
        and the bar's size as printed: its length and its height, a whole
        number of layers.
        """

        from clayline.profiles import available_profiles, load_profile

        payload = _object(payload)
        printer = _object(payload.get("printer"))
        profile = printer.get("profile")
        if not isinstance(profile, str) or profile not in available_profiles():
            raise UiRequestError(_PROFILE_UNKNOWN, status_code=400, code=PROFILE_UNKNOWN)
        numbers = {}
        for key in ("coil_mm", "layer_mm"):
            said = _BOXES[key].problem(printer.get(key))
            if said is not None:
                raise UiRequestError(said, status_code=400, code=JOB_UNREADABLE)
            numbers[key] = float(printer[key])
        asked = payload.get("print_files")
        if not (self._print_file is not None and _print_settings(asked)):
            raise UiRequestError(
                _TEST_BAR_NO_SETTINGS, status_code=400, code=PRINT_SETTINGS_UNREADABLE
            )
        coil, layer = numbers["coil_mm"], numbers["layer_mm"]
        length, tall = TEST_BAR_MM
        rise = math.floor(tall / layer + 1e-9) * layer
        deep = 2.0 * coil
        # The bar's own bed check, in its own words: the wall's would ask for
        # more rows.
        bounds = load_profile(profile).work_bounds
        bed_x = bounds.max_x - bounds.min_x
        bed_y = bounds.max_y - bounds.min_y
        margin = relief_tiles.BED_MARGIN_MM
        if length > bed_x - margin + 1e-6 or deep > bed_y - margin + 1e-6:
            raise UiRequestError(
                f"The test bar is {relief_tiles._length(length)} long and needs an inch "
                f"(25.4 mm) to spare on the bed, and this printer's bed is "
                f"{relief_tiles._length(bed_x)} by {relief_tiles._length(bed_y)}. Choose a "
                "printer with a bigger bed under Printer.",
                status_code=400,
                code=TEST_BAR_TOO_BIG,
            )
        if rise > bounds.max_z + 1e-6:
            raise UiRequestError(
                f"The test bar stands {relief_tiles._length(rise)} tall, more than this "
                f"printer's {relief_tiles._length(bounds.max_z)}. Choose a printer that prints "
                "taller under Printer.",
                status_code=400,
                code=TEST_BAR_TOO_BIG,
            )
        # Every other choice as the page starts: one plain tile, the bar.
        values = job_defaults()
        values.update(
            wall_width_mm=length,
            columns=1,
            rows=1,
            design="flat",
            shape="rectangle",
            shrinkage_percent=0.0,
            relief_depth_mm=0.0,
            body_depth_mm=deep,
            stand_on="bottom",
            profile=profile,
            coil_mm=coil,
            layer_mm=layer,
        )
        job = relief_tiles.TileJob(**values)
        relief = relief_tiles.blank_relief(rise / length, name="shrinkage test bar")
        try:
            plan = relief_tiles.plan_wall(relief, job)
            if plan.problems:
                raise ValueError("the test bar did not plan")
            tile = relief_tiles.build_tile(plan, 0, 0)
            content = relief_tiles.obj_text(tile, title="shrinkage test bar").encode("utf-8")
            # Mesh Mode's own request for a wall tile, with the pattern off and
            # Bottom, Infill, Supports and Vase mode off: a plain loop.
            sliced = _one_line_request(_print_request(asked, None))
            made, _warnings = self._print_file(
                content,
                f"{TEST_BAR_NAME}.obj",
                profile=profile,
                coil_mm=coil,
                layer_mm=layer,
                asked=sliced,
            )
        except UiRequestError:
            raise
        except Exception as exc:
            sentence = _refusal_sentence(exc)
            raise UiRequestError(
                sentence or _TEST_BAR_FAILED, status_code=422, code=TEST_BAR_FAILED
            ) from exc
        return made, _attachment(f"{TEST_BAR_NAME}.gcode"), (length, rise)

    def tile(self, payload: Any) -> tuple[bytes, str, str]:
        """One tile's file: its bytes, their kind, and the header that names the download."""

        content, kind, disposition, _handed = self.tile_handed(payload)
        return content, kind, disposition

    def tile_handed(self, payload: Any) -> tuple[bytes, str, str, dict[str, Any] | None]:
        """:meth:`tile`, and what Mesh Mode is handed with it on a wall whose
        every Weave and Image is laid across the wall and no tile has
        settings of its own (requested 2026-12-09), or None: any other wall's
        plan hands it over already."""

        payload = _object(payload)
        plan, _pattern_laid = self._wall(payload)
        file_type = _file_type(payload.get("file_type"))
        row, column = payload.get("row"), payload.get("column")
        if not (
            _whole(row)
            and _whole(column)
            and any(
                tile.row == row and tile.column == column for tile in relief_tiles.wall_tiles(plan)
            )
        ):
            raise UiRequestError(_NOT_ON_THE_WALL, status_code=400, code=TILE_UNKNOWN)
        name = plan.tile_name(row, column)
        title = plan.relief.name
        try:
            tile = relief_tiles.build_tile(plan, row, column)
            if file_type == "obj":
                content = relief_tiles.obj_text(tile, title=title).encode("utf-8")
                kind = "text/plain; charset=utf-8"
            else:
                content = relief_tiles.stl_bytes(tile, title=title)
                kind = "application/octet-stream"
        except Exception as exc:
            raise UiRequestError(
                f"Clayline couldn't draw tile {name}. Try a different size or number of tiles.",
                status_code=422,
                code=TILE_FAILED,
            ) from exc
        handed = None
        if payload.get("pattern") is not None:
            box = next(
                tile.box
                for tile in relief_tiles.wall_tiles(plan)
                if tile.row == row and tile.column == column
            )
            handed = same_pattern.across_lay_request(plan, payload.get("pattern"), box[0], box[1])
        return content, kind, _attachment(f"{_stem(plan)}-{name}.{file_type}"), handed

    # ----------------------------------------------------------- every tile

    def start_export(self, payload: Any) -> dict[str, Any]:
        """Start writing every tile of a wall into a new folder, and say which."""

        payload = _object(payload)
        plan, pattern = self._wall(payload)
        file_type = _file_type(payload.get("file_type"))
        chosen = _chosen_folder(payload.get("folder"))
        # Print files are asked for by sending what Mesh Mode would ask for a
        # wall tile.  Left out, the save writes the tiles' own files only.
        asked = payload.get("print_files")
        if asked is not None and not (self._print_file is not None and _print_settings(asked)):
            raise UiRequestError(
                _NO_PRINT_SETTINGS, status_code=400, code=PRINT_SETTINGS_UNREADABLE
            )
        ask_for = None
        if asked is not None:
            sent_asked = asked

            def ask_for(
                printed: dict[str, Any] | None, wall_lay: dict[str, Any] | None = None
            ) -> dict[str, Any]:
                request = _print_request(sent_asked, printed, wall_lay)
                # The wall's own Bottom, Interior, Supports and Vase mode, never
                # a pot's (requested 2026-12-08).
                request = _inside_request(request, plan.job)
                if plan.one_line:
                    # One open line a layer: what needs a closed loop is turned
                    # off for it here, so it never stops the save.
                    request = _one_line_request(request)
                return request

            # Every tile's print file carries the pattern the wall was planned
            # with, and no other: a wall laid tile by tile, each group's own
            # (requested 2026-12-09).  A wall whose pattern Mesh Mode cannot
            # print as it is set is stopped here, once, and not tile by tile.
            asked = ask_for(_printed_pattern(plan, pattern, payload.get("pattern")))
            stopped = (
                None if pattern is None or plan.one_line else _pattern_not_printed(asked, pattern)
            )
            if stopped is not None:
                raise UiRequestError(stopped, status_code=400, code=PATTERN_NOT_PRINTED)
        # Mesh Mode's settings the clay count takes, as the page sends them
        # with the plan: the save counts each tile whether or not it makes
        # print files, for the sheet's list of tiles (requested 2026-12-08).
        clay_settings = wall_clay.ClaySettings.from_sent(payload.get("print"))
        save = _Save(total=len(relief_tiles.wall_tiles(plan)), print_files=asked is not None)
        # The page keeps the wall in a file beside its tiles (requested
        # 2026-12-08), named as the tiles are, and sends it once the folder is made.
        if payload.get("wall_file") is True:
            save.wall_file = f"{relief_tiles.file_stem(plan)}.clayline"
        export_id = f"export_{secrets.token_urlsafe(18)}"
        with self._lock:
            if any(other.state == "running" for other in self._saves.values()):
                raise UiRequestError(_STILL_SAVING, status_code=409, code=EXPORT_BUSY)
            self._saves[export_id] = save
            # Only one save runs at a time and it is the newest, so the oldest are over.
            while len(self._saves) > SAVES_KEPT:
                self._saves.popitem(last=False)
        try:
            save.folder = str(_new_folder(chosen, _folder_name(plan)))
            threading.Thread(
                target=self._write,
                args=(save, plan, file_type, asked, pattern, clay_settings, ask_for),
                name="clayline-tessellations-save",
                daemon=True,
            ).start()
        except BaseException:
            # No folder or no thread, no save: the next one must not find this
            # one in its way, still saying it is running.
            with self._lock:
                self._saves.pop(export_id, None)
            raise
        return {
            "schema": "clayline.ui.tessellations-export.v1",
            "export_id": export_id,
            "folder": save.folder,
            "total": save.total,
        }

    def _write(
        self,
        save: _Save,
        plan: relief_tiles.WallPlan,
        file_type: str,
        asked: dict[str, Any] | None = None,
        pattern: Any | None = None,
        clay_settings: wall_clay.ClaySettings | None = None,
        ask_for: Any | None = None,
    ) -> None:
        """Write the tiles, in a thread of its own, and leave the save saying how it ended.

        ``ask_for`` makes Mesh Mode's request for a print file from the
        Weaves and Images it carries and what Mesh Mode is handed with its
        tile, for a wall laid tile by tile (requested 2026-12-09).
        """

        drawing = False
        job = plan.job

        def print_file(
            tile: relief_tiles.TileMesh,
            name: str,
            content: bytes,
            tiles: list[str] | None = None,
            pattern: dict[str, Any] | None = None,
            wall_lay: dict[str, Any] | None = None,
        ) -> tuple[bytes, int] | None:
            # One tile with no print file never costs the rest: its own file is
            # already in the folder, and the save names it when it ends.  Tiles
            # that are the same share one print file (requested 2026-12-08):
            # ``tiles`` names them, and each counts.  Laid tile by tile, each
            # carries its own Weaves and Images (requested 2026-12-09).
            assert self._print_file is not None
            names = [tile.name] if tiles is None else list(tiles)
            request = asked
            if wall_lay is not None and ask_for is not None:
                request = ask_for(pattern, wall_lay)
            try:
                made, warnings = self._print_file(
                    content,
                    name,
                    profile=job.profile,
                    coil_mm=job.coil_mm,
                    layer_mm=job.layer_mm,
                    asked=request,
                )
            except Exception as exc:
                # Mesh Mode's refusal is kept when it is said for the potter,
                # so the save can say why (requested 2026-12-07).
                sentence = _refusal_sentence(exc)
                with self._lock:
                    save.unprinted.extend(names)
                    if sentence is not None:
                        save.reasons.setdefault(sentence, []).extend(names)
                return None
            # Its clay and printing time, when its header gives them.
            stats = relief_tiles.print_stats(made)
            with self._lock:
                save.printed += len(names)
                if warnings:
                    save.warned.extend(names)
                if stats is not None:
                    for each in names:
                        save.figures[each] = stats
            return made, warnings

        def wrote(done: int, total: int) -> None:
            nonlocal drawing
            with self._lock:
                save.done = done
            if done < total:
                if save.stop.is_set():
                    raise _Stopped
            elif not drawing:
                # The sheet names the wall file only once it is in the folder.
                if save.wall_file is not None:
                    save.wall_file_landed.wait(WALL_FILE_WAIT_S)
                # The last tile is down, so the picture and the sheet follow even
                # if a stop was asked for.  That picture waits its turn with the
                # page's own: two at once would take twice the room.
                self._drawing.acquire()
                drawing = True

        def wall_file() -> str | None:
            with self._lock:
                return save.wall_file if save.wall_file_written else None

        state: str = "failed"
        message: str | None = _FAILED
        sheet = picture = None
        try:
            written = relief_tiles.export_tiles(
                plan,
                save.folder,
                file_type=file_type,
                progress=wrote,
                print_file=print_file if asked is not None else None,
                pattern=pattern,
                counter=wall_clay.ClayCounter(
                    plan, pattern, clay_settings or wall_clay.ClaySettings()
                ),
                wall_file=wall_file if save.wall_file is not None else None,
            )
            state, message = "finished", None
            sheet, picture = str(written["sheet"]), str(written["picture"])
            if written.get("groups") is not None:
                with self._lock:
                    save.groups = written["groups"]
        except _Stopped:
            state, message = "stopped", None
        except OSError:
            message = _CANT_WRITE
        except Exception as exc:
            # Never the failure's own words: they name files and the tile maker's parts.
            if isinstance(exc, same_pattern.TileNotDrawn):
                # Laid the same on every tile, every tile is drawn first.
                message = f"Clayline couldn't draw tile {exc.tile}."
            elif save.done >= save.total:
                message = _NO_SHEET
            elif plan.laying is not None:
                # Its files are written a group at a time, not in the wall's order.
                message = _FAILED
            else:
                # Tiles are written a row at a time from the bottom, each row left to right.
                tile = relief_tiles.wall_tiles(plan)[save.done].name
                before = " The tiles before it are in the folder." if save.done else ""
                message = f"Clayline couldn't draw tile {tile}.{before}"
        finally:
            if drawing:
                self._drawing.release()
            with self._lock:
                save.state, save.message = state, message
                save.sheet, save.picture = sheet, picture

    def write_wall_file(self, export_id: Any, content: bytes) -> dict[str, Any]:
        """Write the page's wall file into a save's folder (requested 2026-12-08).

        Only a save that asked for one takes it, once, under the name the save
        gave it, beside its tiles.  Refused once the save is gone.
        """

        with self._lock:
            save = self._save(export_id)
            if save.wall_file is None or save.wall_file_written or save.wall_file_landed.is_set():
                raise UiRequestError(_SAVE_GONE, status_code=404, code=EXPORT_EXPIRED)
            path = Path(save.folder) / save.wall_file
        made = False
        try:
            # A new name in a new folder: nothing there is written over, and
            # only a file this made is taken away again if it can't be finished.
            with path.open("xb") as handle:
                made = True
                handle.write(content)
        except OSError as exc:
            if made:
                path.unlink(missing_ok=True)
            self.let_wall_file_go(export_id)
            raise UiRequestError(_CANT_WRITE, status_code=500, code=FOLDER_UNWRITABLE) from exc
        with self._lock:
            save.wall_file_written = True
            save.wall_file_landed.set()
        return {"schema": "clayline.ui.tessellations-wall-file.v1", "written": path.name}

    def let_wall_file_go(self, export_id: Any) -> None:
        """The page's wall file isn't coming: the sheet goes on without it."""

        with self._lock:
            save = self._saves.get(export_id) if isinstance(export_id, str) else None
            if save is not None:
                save.wall_file_landed.set()

    def _save(self, export_id: Any) -> _Save:
        save = self._saves.get(export_id) if isinstance(export_id, str) else None
        if save is None:
            raise UiRequestError(_SAVE_GONE, status_code=404, code=EXPORT_EXPIRED)
        return save

    def export_status(self, export_id: Any) -> dict[str, Any]:
        """How far a save has got."""

        with self._lock:
            return self._save(export_id).status()

    def stop_export(self, export_id: Any) -> dict[str, Any]:
        """Ask a save to stop.  The tile being written is finished first."""

        with self._lock:
            save = self._save(export_id)
            save.stop.set()
            return save.status()


__all__ = ["FAILED", "Tessellations", "defaults", "job_defaults", "relief_refusal"]
