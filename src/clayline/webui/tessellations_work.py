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
import secrets
import tempfile
import threading
from base64 import b64encode
from collections import OrderedDict
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import quote

from clayline import relief_tiles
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
FILE_TYPE_UNKNOWN = "tessellations_file_type_unknown"
PROFILE_UNKNOWN = "tessellations_profile_unknown"
TILE_UNKNOWN = "tessellations_tile_unknown"
TILE_FAILED = "tessellations_tile_failed"
PICTURE_FAILED = "tessellations_picture_failed"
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
_DESIGN_UNKNOWN = "Choose the cleat tile or the flat tile."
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
# A Weave or an Image is laid on a tile's face layer by layer.  Vase mode winds
# one unbroken thread and supports are built round the plain tile, and neither
# knows the face from the back.
_PATTERN_NO_VASE = (
    "A wall with Weaves or Images prints in layers. "
    "Turn Vase mode off in Mesh Mode, then save again."
)
_PATTERN_NO_SUPPORTS = (
    "A wall with Weaves or Images prints without supports. "
    "Turn Supports off in Mesh Mode, then save again."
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
            return (
                f"{self.words} must be more than {self.low:,g} "
                f"and at most {self.high:,g}{self.unit}."
            )
        if self.low <= number <= self.high:
            return None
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
    "rail_thickness_mm": _Box("Rail thickness", 5, 60),
    "rail_height_mm": _Box("Rail height", 10, 150),
    "rail_clearance_mm": _Box("Room around the rail", 0, 10),
}
# A flat tile has no rail, and the page puts these boxes away for it.
_RAIL_BOXES = ("rail_thickness_mm", "rail_height_mm", "rail_clearance_mm")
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
    if design != "cleat":
        values.update({key: job_defaults()[key] for key in _RAIL_BOXES})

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
    if not refused & {"columns", "rows"} and values["columns"] * values["rows"] > MOST_TILES:
        problems.append(
            f"A wall can have at most {MOST_TILES:,} tiles. "
            f"This one has {values['columns'] * values['rows']:,}."
        )
    if problems:
        return None, problems
    return relief_tiles.TileJob(**values), []


def _row_points(plan: relief_tiles.WallPlan) -> int:
    """How many points the picture of one row of tiles is worked out at.

    The count ``relief_tiles.wall_look`` makes for itself: a tile's layers, by
    the tiles across, by the points up one layer.
    """

    job = plan.job
    run = plan.tile_h - job.coil_mm
    if run <= 0.0:
        return 0
    layers = max(1, round(plan.tile_w / job.layer_mm))
    spans = max(2, math.ceil(run))
    spare = math.ceil(2.0 * job.coil_mm / (run / (2 * spans)))
    return layers * job.columns * (2 * spans + 1 + 2 * spare)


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
    return f"{_stem(plan)}-{job.columns}x{job.rows}-{job.design}"


def _stem(plan: relief_tiles.WallPlan) -> str:
    # The tile maker's own, so a download is named exactly as a save names it.
    return relief_tiles._file_stem(plan.relief.name)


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

    def status(self) -> dict[str, Any]:
        return {
            "schema": "clayline.ui.tessellations-export-status.v1",
            "state": self.state,
            "done": self.done,
            "total": self.total,
            "folder": self.folder,
            "sheet": self.sheet,
            "picture": self.picture,
            "message": self.message,
            "print_files": (
                {
                    "made": self.printed,
                    "without": list(self.unprinted),
                    "warned": list(self.warned),
                }
                if self.print_files
                else None
            ),
        }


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


def _pattern_not_printed(asked: dict[str, Any], pattern: Any) -> str | None:
    """Why Mesh Mode, as it is set, cannot print a wall's Weaves and Images."""

    supports = asked["path"].get("support_settings")
    if asked["slice"].get("supports_enabled") is True or (
        isinstance(supports, dict) and supports.get("enabled") is True
    ):
        return _PATTERN_NO_SUPPORTS
    if pattern.settings.z_blend or asked["slice"].get("z_blend") is True:
        return _PATTERN_NO_VASE
    return None


# Makes one tile's print file from the file just saved: its bytes and name, the
# wall's printer, coil width and layer height, and what Mesh Mode's page says it
# would ask.  Answers with the print file and how many warnings it carries, or
# raises for a tile that gets none.
PrintFile = Callable[..., tuple[bytes, int]]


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
            "facts": None,
            "names": [],
            "stem": relief_tiles._file_stem(relief.name),
            "folder_name": None,
            "eased": None,
            "picture": None,
            "picture_size": None,
            # How far the wall's Weaves and Images can move its face, fired:
            # in towards the wall, which every tile is that much deeper for,
            # and out from it.  None for a wall that has none.
            "pattern": None,
        }
        if plan is not None:
            job = plan.job
            answer["facts"] = relief_tiles.wall_facts(plan)
            answer["names"] = [
                [plan.tile_name(row, column) for column in range(job.columns)]
                for row in range(job.rows)
            ]
            answer["folder_name"] = _folder_name(plan)
            if pattern is not None:
                answer["pattern"] = {
                    "inward_fired": float(plan.fired(job.swing_in_mm)),
                    "outward_fired": float(plan.fired(job.swing_out_mm)),
                }
            if payload.get("picture") and not problems:
                answer.update(self._picture(plan, asked, pattern))
        return answer

    def _overtaken(self, asked: int) -> bool:
        with self._lock:
            return asked != self._asked

    def _picture(
        self, plan: relief_tiles.WallPlan, asked: int, pattern: Any | None = None
    ) -> dict[str, Any]:
        """The wall as it will print, for the plan asked for last and no other.

        One picture is drawn at a time, the one a save ends with among them.
        A plan overtaken by a newer one while it waits its turn is never drawn,
        and one overtaken while it draws answers without its picture.
        """

        while not self._drawing.acquire(timeout=0.05):
            if self._overtaken(asked):
                return {}
        try:
            if self._overtaken(asked):
                return {}
            look = relief_tiles.wall_look(plan, max_cells=PICTURE_CELLS, pattern=pattern)
            grey = relief_tiles.shaded(look["surface"], look["cell"], look["lines"])
            png = relief_tiles.png_bytes(grey)
        except Exception as exc:
            raise UiRequestError(_CANT_DRAW_WALL, status_code=422, code=PICTURE_FAILED) from exc
        finally:
            self._drawing.release()
        if self._overtaken(asked):
            return {}
        return {
            "eased": {
                "most_mm": float(plan.fired(look["eased"])),
                "share": float(look["eased_share"]),
            },
            "picture": "data:image/png;base64," + b64encode(png).decode("ascii"),
            "picture_size": [int(grey.shape[1]), int(grey.shape[0])],
        }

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
            and 0 <= row < plan.job.rows
            and 0 <= column < plan.job.columns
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
            stopped = None if pattern is None else _pattern_not_printed(asked, pattern)
            if stopped is not None:
                raise UiRequestError(stopped, status_code=400, code=PATTERN_NOT_PRINTED)
        save = _Save(total=plan.job.rows * plan.job.columns, print_files=asked is not None)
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
            except Exception:
                with self._lock:
                    save.unprinted.append(tile.name)
                return None
            with self._lock:
                save.printed += 1
                if warnings:
                    save.warned.append(tile.name)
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
                tile = plan.tile_name(save.done // job.columns, save.done % job.columns)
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
