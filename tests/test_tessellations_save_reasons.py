"""Save all tiles says why a tile got no print file, in Mesh Mode's own words.

Requested 2026-12-07: a tile Mesh Mode refuses (Vase mode with a solid
interior, say) got no print file, and the potter was never told why.  Now a
refusal said for the potter is kept, the save's status gives each one with the
tiles it was said for, and the line under Save all tiles says the first of
them.  Words meant for a developer are never passed on: those tiles still send
the potter to Mesh Mode to find out.

Every wall here is one or two rows of small tiles.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_tessellations_api import EXPORT, follow, loaded, save
from test_tessellations_api import MESH_MODE_ASKS as ASKS
from test_tessellations_page import (
    FOLDER,
    THE_MAP,
    _cut_short,
    _finished,
    _print_files,
    _run,
)
from test_tessellations_vase import WALLS, vase

from clayline.weave_zblend import ZBlendGeometryError
from clayline.webui import tessellations_work
from clayline.webui.app import (
    WALL_TILE_PATTERN_NO_SUPPORTS,
    UiRequestError,
    WallTileNotPrinted,
    create_app,
)

# Mesh Mode's refusal, and the first sentence of it that the save keeps.
VASE_REFUSAL = (
    "Vase mode climbs in one unbroken coil, and a solid interior would break out of it "
    "once every turn. Keep the interior hollow, or turn vase mode off."
)
VASE_SOLID = (
    "Vase mode climbs in one unbroken coil, and a solid interior would break out of it "
    "once every turn."
)
ENGINE_WORDS = "the engine's own words about ring 7"
TOP_FOLLOW = "The continuous top-follow path contains a zero-length XY segment."


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


@pytest.fixture(autouse=True)
def every_save_is_over() -> Iterator[None]:
    """No test leaves tiles still being written behind it."""

    yield
    for thread in threading.enumerate():
        if thread.name == "clayline-tessellations-save":
            thread.join(30.0)
            assert not thread.is_alive()


# --------------------------------------------------------- whose words are kept


@pytest.mark.parametrize(
    ("refused", "kept"),
    [
        pytest.param(ValueError(VASE_REFUSAL), VASE_SOLID, id="mesh-modes-own-refusal"),
        pytest.param(
            UiRequestError(WALL_TILE_PATTERN_NO_SUPPORTS, code="weave_refused"),
            "Supports can't be built for a wall tile that carries a Weave or an Image.",
            id="said-with-a-code",
        ),
        # A length is never taken for the end of a sentence.
        pytest.param(
            ValueError("The step of 0.5 mm is too tall. Lower it."),
            "The step of 0.5 mm is too tall.",
            id="a-length",
        ),
        pytest.param(
            ZBlendGeometryError(
                "Layers 3\N{EN DASH}9 split above one continuous wall \N{EM DASH} turn off "
                "the level rim so the crown can follow the form's top."
            ),
            "Layers 3\N{EN DASH}9 split above one continuous wall \N{EM DASH} turn off "
            "the level rim so the crown can follow the form's top.",
            id="vase-modes-plain-refusal",
        ),
        # Spaces and line breaks inside the words are closed up.
        pytest.param(
            ValueError("  Keep the interior\n hollow.  "), "Keep the interior hollow.", id="spaces"
        ),
        pytest.param(ZBlendGeometryError(TOP_FOLLOW), None, id="slicer-words"),
        pytest.param(
            ZBlendGeometryError(
                "Top-follow relief exceeds the printable 0.25x-3.0x local thickness band."
            ),
            None,
            id="a-scale",
        ),
        pytest.param(UiRequestError("quality must be 'drag' or 'settle'"), None, id="code-names"),
        pytest.param(
            ValueError("bottom island 0 has no material-contained bridge between insets"),
            None,
            id="no-sentence",
        ),
        pytest.param(ValueError("Set layer_range to None."), None, id="a-name-with-underscore"),
        pytest.param(ValueError("The Z step is too tall."), None, id="the-height-axis"),
        pytest.param(ValueError("A" + " clay" * 100 + "."), None, id="too-long"),
        pytest.param(WallTileNotPrinted("the tile prints in separate pieces"), None, id="a-note"),
        pytest.param(RuntimeError(ENGINE_WORDS), None, id="not-a-refusal"),
        pytest.param(KeyError("Keep it hollow."), None, id="a-missing-key"),
    ],
)
def test_only_a_refusal_said_for_the_potter_is_kept(
    refused: BaseException, kept: str | None
) -> None:
    assert tessellations_work._refusal_sentence(refused) == kept


# ------------------------------------------------------------- the save itself


def test_mesh_modes_vase_mode_and_solid_inside_no_longer_stop_a_walls_print_files(
    client: TestClient, tmp_path: Path
) -> None:
    # This save once ended with Mesh Mode's own refusal: Vase mode and a
    # solid inside, set for a pot, reached every tile.  Since the wall keeps
    # its own Inside (requested 2026-12-08), the pot's settings never reach
    # it, and the same save makes every print file.  The refusal's words are
    # still passed on when Mesh Mode gives them (the test below).
    width, height = WALLS["flat"]
    started = client.post(
        EXPORT,
        json={
            "blank": {"height_mm": height},
            "job": {"wall_width_mm": 2 * width, "columns": 2, "rows": 1, "design": "flat"},
            "folder": str(tmp_path),
            "print_files": vase(interior="solid"),
        },
    )
    assert started.status_code == 200, started.text
    status = follow(client, started.json()["export_id"])

    assert status["state"] == "finished", status
    assert status["print_files"]["made"] == 2
    assert status["print_files"]["without"] == []
    assert "reasons" not in status["print_files"]
    folder = Path(started.json()["folder"])
    assert len(list(folder.glob("*.gcode"))) == 2
    assert len(list(folder.glob("*.obj"))) == 2


def test_the_same_words_are_given_once_with_their_tiles_and_other_words_never(
    client: TestClient, tmp_path: Path
) -> None:
    relief = loaded(client)
    refusals: dict[str, BaseException] = {
        "bump-r01c01.obj": ValueError(VASE_REFUSAL),
        "bump-r01c02.obj": ZBlendGeometryError(TOP_FOLLOW),
        "bump-r02c01.obj": UiRequestError(VASE_REFUSAL, code="weave_refused"),
        "bump-r02c02.obj": RuntimeError(ENGINE_WORDS),
    }

    def print_file(content: bytes, name: str, **wall: Any) -> tuple[bytes, int]:
        raise refusals[name]

    client.app.state.tessellations._print_file = print_file
    started = save(client, relief, tmp_path, print_files=ASKS).json()
    status = follow(client, started["export_id"])

    assert status["state"] == "finished", status
    assert status["print_files"] == {
        "made": 0,
        "without": ["r01c01", "r01c02", "r02c01", "r02c02"],
        "warned": [],
        "reasons": [{"sentence": VASE_SOLID, "tiles": ["r01c01", "r02c01"]}],
    }
    said = json.dumps(status)
    assert "ring 7" not in said and "XY" not in said


@pytest.mark.parametrize(
    "refused", [None, RuntimeError(ENGINE_WORDS)], ids=["every-print-file", "unspoken-refusal"]
)
def test_a_save_with_no_reason_to_give_keeps_its_status_as_it_was(
    client: TestClient, tmp_path: Path, refused: BaseException | None
) -> None:
    relief = loaded(client)

    def print_file(content: bytes, name: str, **wall: Any) -> tuple[bytes, int]:
        if refused is not None and name == "bump-r01c02.obj":
            raise refused
        return f"; {name}\n".encode(), 0

    client.app.state.tessellations._print_file = print_file
    started = save(client, relief, tmp_path, print_files=ASKS).json()
    status = follow(client, started["export_id"])

    assert status["state"] == "finished", status
    assert "reasons" not in status["print_files"]
    assert status["print_files"]["without"] == ([] if refused is None else ["r01c02"])


# ------------------------------------------------- the line under Save all tiles

SIX = ["r01c01", "r01c02", "r01c03", "r02c01", "r02c02", "r02c03"]


def _reasons(files: dict[str, Any], *reasons: tuple[Any, Any]) -> dict[str, Any]:
    return {**files, "reasons": [{"sentence": words, "tiles": tiles} for words, tiles in reasons]}


def _with_reasons(status: dict[str, Any], reasons: Any) -> dict[str, Any]:
    return {**status, "print_files": {**status["print_files"], "reasons": reasons}}


# How a save that gave reasons ends: its last status, the whole line under the
# Save button, and the chip's words and colour.
LINES: dict[str, tuple[dict[str, Any], str, list[str]]] = {
    "every-tile-refused": (
        _finished(6, _reasons(_print_files(0, without=SIX), (VASE_SOLID, SIX))),
        f"Saved 6 tiles into {FOLDER}. None of their print files could be made: {VASE_SOLID} "
        f"{THE_MAP}",
        ["Saved", "warning"],
    ),
    "one-tile-refused": (
        _finished(6, _reasons(_print_files(5, without=["r01c02"]), (VASE_SOLID, ["r01c02"]))),
        f"Saved 6 tiles into {FOLDER}. r01c02 has no print file: {VASE_SOLID} {THE_MAP}",
        ["Saved", "warning"],
    ),
    "the-only-tile-refused": (
        _finished(1, _reasons(_print_files(0, without=["r01c01"]), (VASE_SOLID, ["r01c01"]))),
        f"Saved 1 tile into {FOLDER}. Its print file could not be made: {VASE_SOLID} {THE_MAP}",
        ["Saved", "warning"],
    ),
    "two-tiles-refused-by-one-reason": (
        _finished(
            6,
            _reasons(
                _print_files(4, without=["r01c02", "r02c03"]),
                (VASE_SOLID, ["r01c02", "r02c03"]),
            ),
        ),
        f"Saved 6 tiles into {FOLDER}. 2 of them have no print file (r01c02 and r02c03): "
        f"{VASE_SOLID} {THE_MAP}",
        ["Saved", "warning"],
    ),
    # The first reason, said for some of the tiles without; the others are
    # sent to Mesh Mode as before.
    "the-first-reason-for-some": (
        _finished(
            6,
            _reasons(
                _print_files(3, without=["r01c01", "r01c02", "r02c01"]),
                (VASE_SOLID, ["r01c01", "r02c01"]),
                (WALL_TILE_PATTERN_NO_SUPPORTS, ["r01c02"]),
            ),
        ),
        f"Saved 6 tiles into {FOLDER}. 3 of them have no print file (r01c01, r01c02 and "
        f"r02c01): {VASE_SOLID} That is the reason for r01c01 and r02c01; open the others in "
        f"Mesh Mode to see why. {THE_MAP}",
        ["Saved", "warning"],
    ),
    # A save cut short says it too, after the sentence about the stop.
    "stopped-with-a-tile-refused": (
        _with_reasons(
            _cut_short("stopped", 3, without=["r01c02"]),
            [{"sentence": VASE_SOLID, "tiles": ["r01c02"]}],
        ),
        f"Stopped. 3 tiles are in {FOLDER}. r01c02 has no print file: {VASE_SOLID}",
        ["Stopped", "warning"],
    ),
    # Reasons that say nothing, or name no tile left without, change nothing.
    "a-reason-with-no-words": (
        _finished(6, _reasons(_print_files(5, without=["r01c02"]), ("  ", ["r01c02"]))),
        f"Saved 6 tiles into {FOLDER}. r01c02 has no print file: open it in Mesh Mode to see "
        f"why. {THE_MAP}",
        ["Saved", "warning"],
    ),
    "a-reason-for-another-tile": (
        _finished(6, _reasons(_print_files(5, without=["r01c02"]), (VASE_SOLID, ["r02c02"]))),
        f"Saved 6 tiles into {FOLDER}. r01c02 has no print file: open it in Mesh Mode to see "
        f"why. {THE_MAP}",
        ["Saved", "warning"],
    ),
}


@pytest.fixture(scope="module")
def lines() -> dict[str, Any]:
    """One wall saved over and over, each save ending the way its status says."""

    return _run(
        r"""
  await smallWall(3, 2, 240);
  for (const [name, status] of Object.entries(STATUSES)) {
    save = {
      start: [{ export_id: "export_1", folder: FOLDER, total: status.total }],
      statuses: [[{ folder: FOLDER, picture: null, ...status }]],
    };
    click("#tessSaveAllButton");
    await settle(600);
    save = null;
    out[name] = { line: words("#tessSaveFootnote"), chip: chip() };
  }
""",
        STATUSES={
            **{name: status for name, (status, _line, _chip) in LINES.items()},
            # Reasons that are not a list are read as none at all.
            "reasons-not-a-list": _with_reasons(
                _finished(6, _print_files(5, without=["r01c02"])), VASE_SOLID
            ),
        },
    )


@pytest.mark.parametrize("ending", list(LINES))
def test_the_line_under_the_button_says_mesh_modes_reason(
    lines: dict[str, Any], ending: str
) -> None:
    _status, line, chip = LINES[ending]
    assert lines[ending] == {"line": line, "chip": chip}


def test_reasons_that_are_not_a_list_change_nothing(lines: dict[str, Any]) -> None:
    assert lines["reasons-not-a-list"]["line"] == (
        f"Saved 6 tiles into {FOLDER}. r01c02 has no print file: open it in Mesh Mode to see "
        f"why. {THE_MAP}"
    )
