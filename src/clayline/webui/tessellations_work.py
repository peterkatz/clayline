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
import math
import re
import secrets
import tempfile
import threading
from base64 import b64encode
from collections import OrderedDict
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, TypeVar
from urllib.parse import quote

from clayline import graded_tiles, relief_tiles, tile_sag, wall_clay
from clayline.webui.app import UiRequestError, _profile_label

MODEL_ENDINGS = (".stl", ".obj", ".ply", ".3mf")
PICTURE_ENDINGS = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp", ".heic", ".heif")
MOST_COLUMNS = 200
MOST_ROWS = 200
MOST_TILES = 10_000
# The wall a new job starts as.  Every other default is the tile maker's own.
START_WALL = {"wall_width_mm": 600.0, "columns": 6, "rows": 3}
RELIEFS_KEPT = 2
SAVES_KEPT = 4
PICTURE_CELLS = 600_000
# The most samples the 3D view of a whole wall is sent: a light grid, quick to
# send and to turn on the page, a quarter of a megabyte of heights at most
# (requested 2026-12-06).
SURFACE_CELLS = 60_000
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
PRINT_SETTINGS_UNREADABLE = "tessellations_print_settings_unreadable"
PATTERN_UNREADABLE = "tessellations_pattern_unreadable"
PATTERN_NOT_PRINTED = "tessellations_pattern_not_printed"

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
_PATTERN_UNREADABLE = (
    "Clayline couldn't read this wall's Weaves and Images. "
    "Set them again, or turn Weaves and Images off."
)
# A Weave or an Image is laid on a tile's face.  Supports are built round the
# plain tile and do not know the face from the back.  Vase mode lays them on
# the face as it climbs (requested 2026-12-07), so it is not stopped.
_PATTERN_NO_SUPPORTS = (
    "A wall with Weaves or Images prints without supports. "
    "Turn Supports off in Mesh Mode, then save again."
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

    def problem(self, value: Any) -> str | None:
        """Why ``value`` cannot go in this box, or None when it can."""

        number = _number(value)
        if number is None:
            return f"{self.words} needs a number."
        if self.whole:
            if number.is_integer() and self.low <= number <= self.high:
                return None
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
    "shrinkage_percent": _Box("Clay shrinkage", 0, 30, unit="%"),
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
}
# A flat tile has no rail, and the page puts these boxes away for it.
_RAIL_BOXES = ("rail_thickness_mm", "rail_height_mm", "rail_clearance_mm")
# Only a one-line tile has brackets, and only it reads these.
_BRACKET_CHOICES = ("brackets", "bracket_mm")
# A new blank relief has no shape of its own, so its wall's height is typed too.
_HEIGHT = _Box("Height", 20, 100_000)
BLANK_NAME = "wall"
# Worked out from the wall's Weaves and Images, never typed or sent.
_WORKED_OUT = ("swing_in_mm", "swing_out_mm")


def _number(value: Any) -> float | None:
    """What was typed in a number box, or None when it is not a number."""

    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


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
    # Tile sizes (requested 2026-12-07): in steps only on a shape that grades,
    # and the point and the sizes read only then.
    if (
        not isinstance(values["tile_sizes"], str)
        or values["tile_sizes"] not in relief_tiles.TILE_SIZES
    ):
        raise UiRequestError(_JOB_UNREADABLE, status_code=400, code=JOB_UNREADABLE)
    if values["tile_sizes"] == "steps" and not (
        values["shape"] in relief_tiles.GRADED_SHAPES
        and (values["shape"] != "brick" or values["brick_kind"] == "level")
    ):
        # Rectangles and level bricks come in steps; leaning bricks stay one size.
        values["tile_sizes"] = job_defaults()["tile_sizes"]
    if values["shape"] not in relief_tiles.SMOOTH_SHAPES and values["tile_sizes"] == "smooth":
        values["tile_sizes"] = job_defaults()["tile_sizes"]
    if values["tile_sizes"] == "same":
        values["grow_point"] = None
    if values["tile_sizes"] != "steps":
        values["sizes"] = None
    if values["tile_sizes"] != "smooth":
        # Only a wall whose tiles change size smoothly reads its smallest.
        values["smallest_mm"] = None
    point_problem = None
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
            point_problem = "Drag the ring out from the point."
    # The wall's outline (requested 2026-12-07, docs/plan-wall-outlines.md).
    # A drawn one's points and its smooth switch are read only for it; any
    # other outline puts them back to their start.  A job sent without one,
    # as every job sent before it was, is the rectangle.
    if not isinstance(values["outline"], str) or values["outline"] not in relief_tiles.OUTLINES:
        raise UiRequestError(_JOB_UNREADABLE, status_code=400, code=JOB_UNREADABLE)
    if values["outline"] != "drawn":
        values["outline_points"] = job_defaults()["outline_points"]
        values["outline_smooth"] = job_defaults()["outline_smooth"]
    else:
        points = values["outline_points"]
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
    if point_problem is not None:
        problems.append(point_problem)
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
    return relief_tiles.TileJob(**values), []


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


def _tiles_fired(plan: relief_tiles.WallPlan) -> list[dict[str, Any]]:
    """Every tile of a wall for the page, fired, from the wall's bottom left: the
    bottom row first, each row from the left.  ``x_mm`` to ``h_mm`` are its box,
    ``outline_mm`` its corners counter-clockwise and ``label_mm`` where its name
    goes (requested 2026-12-07: the 3D view draws each tile from its outline)."""

    from clayline import shaped_tiles

    listed = []
    graded = relief_tiles.is_graded(plan.job)
    for tile in relief_tiles.wall_tiles(plan):
        left, bottom, width, height = tile.box
        outline = [[float(plan.fired(u)), float(plan.fired(v))] for u, v in tile.outline]
        if graded:
            # How many times a tile in steps was split: 0 for a whole one.
            listed.append({"size": tile.size})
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
                print_files["clay"] = clay
        return {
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


def _print_request(asked: dict[str, Any], pattern: dict[str, Any] | None) -> dict[str, Any]:
    """What is asked of Mesh Mode for each tile, carrying the wall's own pattern.

    ``pattern`` is the wall's Weaves and Images as sent with the wall, or None
    for a wall that has none.  ``asked`` is not changed.
    """

    path = dict(asked["path"])
    path["pattern"] = _switched_off(path["pattern"]) if pattern is None else pattern
    return {**asked, "path": path}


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
    if not any(
        weave.settings.wave_on and weave.settings.layer_skip_enabled
        for weave in (weave_one, *extras)
    ):
        return False
    layer = plan.job.layer_mm
    kinds = {
        (tile.edge, tile.angle, round(printed_rise(plan, tile) / layer)) for tile in plan.tiles
    }
    return len(kinds) > 1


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
        self._drawing = threading.Lock()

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

        blank = payload.get("blank")
        relief = None if blank is not None else self._relief(payload.get("relief_id"))
        job, problems = _job(payload.get("job"))
        if relief is None:
            relief, more = _blank(blank, job)
            problems = [*problems, *more]
        pattern = _pattern(payload.get("pattern"))
        if job is None or problems:
            return relief, None, problems, pattern
        if pattern is not None:
            from clayline.wall_pattern import pattern_swing

            inward, outward = pattern_swing(pattern)
            job = dataclasses.replace(job, swing_in_mm=inward, swing_out_mm=outward)
        try:
            plan = relief_tiles.plan_wall(relief, job)
        except ValueError as exc:
            return relief, None, [str(exc)], pattern
        problems = list(plan.problems)
        if not problems and _row_points(plan) > MOST_ROW_POINTS:
            problems.append(_WALL_TOO_LARGE)
        return relief, plan, problems, pattern

    def _wall(self, payload: dict[str, Any]) -> tuple[relief_tiles.WallPlan, Any | None]:
        """A wall with nothing in its way and its pattern, for a tile or a save."""

        _relief, plan, problems, pattern = self._planned(payload)
        if plan is None or problems:
            raise UiRequestError(
                problems[0], status_code=400, code=WALL_BLOCKED, data={"problems": problems}
            )
        return plan, pattern

    def plan(self, payload: Any) -> dict[str, Any]:
        """A wall's numbers, its tiles' names and, if asked, a picture of it."""

        with self._lock:
            self._asked += 1
            asked = self._asked
        payload = _object(payload)
        relief, plan, problems, pattern = self._planned(payload)
        answer: dict[str, Any] = {
            "schema": "clayline.ui.tessellations-plan.v1",
            "ok": not problems,
            "problems": problems,
            # What was changed so the wall could be made, such as a hanger
            # left off tiles too short for it.  Nothing in the way.
            "warnings": [],
            # What each warning is about, one for each, so the page can head
            # it: "wall" for the tile maker's own, "lean" for a one-line
            # tile's line stepping past the lean, "breaks" for its line
            # breaking between layers.
            "warning_kinds": [],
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
        }
        # Mesh Mode's settings the clay count takes, as the page sends them.
        clay_settings = wall_clay.ClaySettings.from_sent(payload.get("print"))
        if plan is not None:
            job = plan.job
            answer["stem"] = _stem(plan)
            answer["warnings"] = list(plan.warnings)
            answer["warning_kinds"] = ["wall"] * len(plan.warnings)
            answer["facts"] = relief_tiles.wall_facts(plan)
            answer["bed_mm"] = _bed(job.profile)
            sized = pattern if pattern is not None else _pattern_as_sent(payload.get("pattern"))
            if sized is not None:
                from clayline.wall_pattern import amplitude_most

                answer["most_amplitude"] = amplitude_most(sized, *relief_tiles.pattern_room(plan))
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
            limit = tile_sag.sag_limit(job.coil_mm, sized)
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

        def edge(key: tuple[int, int]) -> str:
            return own.get(key, plan.job.stand_on)

        def turns(key: tuple[int, int]) -> bool:
            return chosen and edge(key) == plan.job.stand_on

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
                + tile_sag.what_brings_it_back(
                    pattern, True, (edge((row, column)),), turns((row, column))
                ),
            }
            for (row, column), sag in risky
        ]
        if risky:
            worst = max(sag.worst for _key, sag in risky)
            edges = {edge(key) for key, _sag in risky}
            turnable = all(turns(key) for key, _sag in risky)
            line = tile_sag.wall_sentence(
                len(risky), len(measured), worst, limit, pattern, edges, turnable
            )
            answer["warnings"].append(line)
            answer["warning_kinds"].append("sag")
            # The wall's facts carry its warnings too, as they carry a one-line
            # tile's lean and breaks.
            answer["facts"]["warnings"].append(line)

    def _overtaken(self, asked: int) -> bool:
        with self._lock:
            return asked != self._asked

    def _surface_overtaken(self, asked: int) -> bool:
        with self._lock:
            return asked != self._surface_asked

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

        with self._lock:
            self._surface_asked += 1
            asked = self._surface_asked
        payload = _object(payload)
        _relief, plan, problems, pattern = self._planned(payload)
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
            ):
                # A wall cut by an outline too: a cut piece keeps its whole
                # tile's groove only where it holds it (requested 2026-12-07).
                railed = set()
                # A hexagon's or fish scale's groove sits where its own band
                # puts it, so each piece carries its own back (requested
                # 2026-12-07): [up, out] from the wall's bottom edge and the
                # wall, fired, from the piece's bottom edge to its top; flat
                # on the wall for a piece with no groove.  So does a tile that
                # changes size smoothly: only those on an upright edge have a
                # groove.  A wall of rectangles all one size or in steps has
                # no such key.
                for listed, tile in zip(answer["tiles"], plan.tiles, strict=True):
                    back = piece_back(plan, tile)
                    if back is not None:
                        railed.add(tile.row)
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
        return answer

    # --------------------------------------------------------------- one tile

    def tile(self, payload: Any) -> tuple[bytes, str, str]:
        """One tile's file: its bytes, their kind, and the header that names the download."""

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
        return content, kind, _attachment(f"{_stem(plan)}-{name}.{file_type}")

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
        if asked is not None:
            # Every tile's print file carries the pattern the wall was planned
            # with, and no other.  A wall whose pattern Mesh Mode cannot print
            # as it is set is stopped here, once, and not tile by tile.
            asked = _print_request(asked, None if pattern is None else payload["pattern"])
            if plan.one_line:
                # One open line a layer: what needs a closed loop is turned off
                # for it here, so it never stops the save.
                asked = _one_line_request(asked)
            stopped = (
                None if pattern is None or plan.one_line else _pattern_not_printed(asked, pattern)
            )
            if stopped is not None:
                raise UiRequestError(stopped, status_code=400, code=PATTERN_NOT_PRINTED)
        save = _Save(total=len(relief_tiles.wall_tiles(plan)), print_files=asked is not None)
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
                args=(save, plan, file_type, asked, pattern),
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
    ) -> None:
        """Write the tiles, in a thread of its own, and leave the save saying how it ended."""

        drawing = False
        job = plan.job

        def print_file(
            tile: relief_tiles.TileMesh, name: str, content: bytes
        ) -> tuple[bytes, int] | None:
            # One tile with no print file never costs the rest: its own file is
            # already in the folder, and the save names it when it ends.
            assert self._print_file is not None
            try:
                made, warnings = self._print_file(
                    content,
                    name,
                    profile=job.profile,
                    coil_mm=job.coil_mm,
                    layer_mm=job.layer_mm,
                    asked=asked,
                )
            except Exception as exc:
                # Mesh Mode's refusal is kept when it is said for the potter,
                # so the save can say why (requested 2026-12-07).
                sentence = _refusal_sentence(exc)
                with self._lock:
                    save.unprinted.append(tile.name)
                    if sentence is not None:
                        save.reasons.setdefault(sentence, []).append(tile.name)
                return None
            # Its clay and printing time, when its header gives them.
            stats = relief_tiles.print_stats(made)
            with self._lock:
                save.printed += 1
                if warnings:
                    save.warned.append(tile.name)
                if stats is not None:
                    save.figures[tile.name] = stats
            return made, warnings

        def wrote(done: int, total: int) -> None:
            nonlocal drawing
            with self._lock:
                save.done = done
            if done < total:
                if save.stop.is_set():
                    raise _Stopped
            elif not drawing:
                # The last tile is down, so the picture and the sheet follow even
                # if a stop was asked for.  That picture waits its turn with the
                # page's own: two at once would take twice the room.
                self._drawing.acquire()
                drawing = True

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
            )
            state, message = "finished", None
            sheet, picture = str(written["sheet"]), str(written["picture"])
        except _Stopped:
            state, message = "stopped", None
        except OSError:
            message = _CANT_WRITE
        except Exception:
            # Never the failure's own words: they name files and the tile maker's parts.
            if save.done >= save.total:
                message = _NO_SHEET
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
