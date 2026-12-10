"""Tiles that may sag, flagged on the wall (requested 2026-12-07).

Where a tile's face steps further from one layer to the next than a coil can
hold on the coil below, the plan names the tile (clayline.tile_sag).  Its
print file says the same: Mesh Mode's own check warns that those layers lose
bead-on-bead support.  Here walls are planned through the plan route and every
tile's print file is built through the save, asked as the route tests ask
(no Supports settings sent, so Mesh Mode's check is kept in the file), and
the tiles each names are compared: walls where every tile, some tiles or no
tile steps too far, standing on each kind of edge, a wall of hexagons, a
one-line tile and a relief.  The plan keeps its speed, and a wall with
nothing to flag answers as it did.

The wall view tints the tiles named red, says why over each and on its card
when picked, and heads the warning line for what it is (tessellations.js run
under node, as tests/test_tessellations_page.py runs it).
"""

from __future__ import annotations

import copy
import json
import re
import subprocess
import time
from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from test_tessellations_api import MESH_MODE_ASKS, PLAN, loaded, woven
from test_tessellations_page import _WEAVE, _run
from test_wall_clay import saved
from test_wall_pattern import quadrants_png
from weave_page_rig import STATIC

from clayline import relief_tiles as rt
from clayline import tile_sag
from clayline.image_relief import ImageEffect, image_to_payload
from clayline.webui import app as app_module
from clayline.webui import tessellations_work as tw
from clayline.webui.app import create_app
from clayline.webui.weave_payload import resolve_pattern

_OFFSET = re.compile(r"worst local offset ([0-9.]+) mm exceeds ([0-9.]+) mm")
_LAYERS = re.compile(r"Layers (\d+)\D(\d+)")


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


def skipping(amplitude: float) -> dict[str, Any]:
    """Mesh Mode's page's pattern with a sine Weave printed on two layers of every four."""

    pattern = woven(amplitude)
    pattern["settings"].update(
        {"layer_skip_enabled": True, "layer_skip_on": 2, "layer_skip_off": 2}
    )
    return pattern


def level(amplitude: float, wavelength: float) -> dict[str, Any]:
    """Mesh Mode's page's pattern with a sine Weave of that Wavelength and no Twist:
    its ridges run level along the wall."""

    pattern = woven(amplitude)
    pattern["settings"]["wavelength"] = wavelength
    return pattern


def twisted(amplitude: float, twist: float, wavelength: float = 20.0) -> dict[str, Any]:
    """Mesh Mode's page's pattern with a sine Weave turned ``twist`` of a cycle
    from one layer to the next."""

    pattern = woven(amplitude)
    pattern["settings"].update({"twist": twist, "wavelength": wavelength})
    return pattern


def once(width: float, height: float, amplitude: float, **more: Any) -> dict[str, Any]:
    """The page's pattern with one Image of four quarters laid once over the wall:
    its edge and its quarters' edges step the face where they cross the layers."""

    pattern = copy.deepcopy(MESH_MODE_ASKS["path"]["pattern"])
    image = ImageEffect(
        data_base64=quadrants_png(),
        placement="once",
        width_mm=width,
        height_mm=height,
        amplitude=amplitude,
        **more,
    )
    pattern["images"] = [image_to_payload(image)]
    return pattern


def planned(client: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    answer = client.post(PLAN, json={**body, "picture": True})
    assert answer.status_code == 200, answer.text
    plan = answer.json()
    assert plan["ok"] is True, plan["problems"]
    return plan


def print_file_overhangs(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
    body: dict[str, Any],
    folder: Path,
    files: dict[str, bytes] | None = None,
) -> dict[str, list[str]]:
    """Every tile's print file, built through the client's own save, and the
    bead-on-bead warnings Mesh Mode's final check left in it, by tile name.
    ``files``, if given, is filled with each tile's print file."""

    found: dict[str, list[str]] = {}
    current: dict[str, str] = {}
    finalize = app_module._finalize_weave_payload

    def finalized(prepared: Any, payload: dict[str, Any]) -> Any:
        result, final = finalize(prepared, payload)
        found[current["name"]] = [
            row["message"] for row in final.get("warnings", []) if row.get("code") == "overhang"
        ]
        return result, final

    def recording(content: bytes, filename: str, **asked: Any) -> tuple[bytes, int]:
        current["name"] = re.search(r"r\d+c\d+", filename).group(0)
        made, warnings = app_module.wall_tile_print_file(content, filename, **asked)
        if files is not None:
            files[current["name"]] = made
        return made, warnings

    monkeypatch.setattr(app_module, "_finalize_weave_payload", finalized)
    studio = client.app.state.tessellations
    monkeypatch.setattr(studio, "_print_file", recording)
    asked = copy.deepcopy(MESH_MODE_ASKS)
    if "pattern" in body:
        asked["path"]["pattern"] = copy.deepcopy(body["pattern"])
    status = saved(studio, body, asked, folder)
    assert status["state"] == "finished", status
    assert status["print_files"]["without"] == [], status
    return found


def worst_offset(messages: list[str]) -> float:
    return max(float(_OFFSET.search(message).group(1)) for message in messages)


_LAYER = re.compile(r"layer=(\d+)")


def furthest_from_the_coil_below(gcode: bytes) -> float:
    """How far, at most, any point of a print file's wall sits from the nearest
    clay of the layer below it: each layer's printed moves, read from the
    file's own notes, the lead-in ring left out."""

    x = y = 0.0
    laid: dict[int, list[tuple[float, float]]] = {}
    for raw in gcode.decode("utf-8").splitlines():
        if not raw.startswith(("G0", "G1")):
            continue
        move, _, note = raw.partition(";")
        words = {word[0]: float(word[1:]) for word in move.split()[1:] if word[0] in "XY"}
        to_x, to_y = words.get("X", x), words.get("Y", y)
        layer = _LAYER.search(note)
        if "kind=print" in note and layer and "role=lead_in" not in note:
            points = laid.setdefault(int(layer.group(1)), [])
            if not points or points[-1] != (x, y):
                points.append((x, y))
            points.append((to_x, to_y))
        x, y = to_x, to_y
    stack = [np.array(laid[key]) for key in sorted(laid)]
    furthest = 0.0
    for below, above in pairwise(stack):
        start, end = below[:-1][None], below[1:][None]
        point = above[:, None]
        run = end - start
        along = np.clip(
            ((point - start) * run).sum(-1) / np.maximum((run * run).sum(-1), 1e-12), 0.0, 1.0
        )
        nearest = np.linalg.norm(point - (start + along[..., None] * run), axis=-1).min(axis=1)
        furthest = max(furthest, float(nearest.max()))
    return furthest


def blank(job: dict[str, Any], height: float, pattern: dict[str, Any] | None) -> dict[str, Any]:
    body: dict[str, Any] = {"blank": {"height_mm": height}, "job": job}
    if pattern is not None:
        body["pattern"] = pattern
    return body


# Each wall, and the tiles it flags.  The Image's own edge steps the face its
# whole Amplitude where it crosses the layers, and its quarters' edges less
# than a coil holds, so only the tiles its edge crosses are flagged.  Moved
# along and up the wall by its offsets, each wall flags tiles a turn or a
# mirror of the wall would place elsewhere.
WALLS: dict[str, tuple[dict[str, Any], float, dict[str, Any] | None, set[str]]] = {
    "every tile: skipped layers": (
        {"wall_width_mm": 120, "columns": 2, "rows": 1, "design": "flat"},
        60.0,
        skipping(6.0),
        {"r01c01", "r01c02"},
    ),
    "no tile: shallower skipped layers": (
        {"wall_width_mm": 120, "columns": 2, "rows": 1, "design": "flat"},
        60.0,
        skipping(3.0),
        set(),
    ),
    "some tiles: an Image, left edge": (
        {"wall_width_mm": 240, "columns": 4, "rows": 1, "design": "flat"},
        60.0,
        once(240.0, 60.0, 8.0, offset_around_deg=45.0),
        {"r01c01"},
    ),
    "some tiles: an Image, right edge": (
        {"wall_width_mm": 180, "columns": 3, "rows": 2, "design": "flat", "stand_on": "right"},
        120.0,
        once(180.0, 120.0, 8.0, offset_around_deg=45.0),
        {"r01c02", "r02c01", "r02c02"},
    ),
    # A Twist turns the wave a quarter of a cycle from one layer to the next.
    "every tile: a quarter-cycle Twist": (
        {"wall_width_mm": 120, "columns": 2, "rows": 1, "design": "flat"},
        60.0,
        twisted(6.0, 0.25),
        {"r01c01", "r01c02"},
    ),
    # A Weave's ridges run level along the wall, so tiles standing on their
    # bottom edge step from one ridge to the next layer by layer.
    "every tile: a Weave's ridges, bottom edge": (
        {"wall_width_mm": 240, "columns": 2, "rows": 1, "design": "flat", "stand_on": "bottom"},
        120.0,
        level(12.0, 20.0),
        {"r01c01", "r01c02"},
    ),
    "some tiles: an Image, bottom edge": (
        {"wall_width_mm": 120, "columns": 2, "rows": 3, "design": "flat", "stand_on": "bottom"},
        180.0,
        once(120.0, 180.0, 8.0, offset_height_mm=30.0),
        {"r01c02"},
    ),
}


@pytest.mark.parametrize("name", list(WALLS))
def test_a_tile_is_flagged_when_its_print_file_says_its_layers_lose_support(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str
) -> None:
    job, height, pattern, expected = WALLS[name]
    body = blank(job, height, pattern)
    plan = planned(client, body)
    flagged = {tile["name"]: tile for tile in plan["sag"]}
    assert set(flagged) == expected
    # The 3D view's plans come without a picture and name the same tiles.
    without = client.post(PLAN, json=body).json()
    assert without["picture"] is None and without["sag"] == plan["sag"]
    assert (without["warnings"], without["warning_kinds"]) == (
        plan["warnings"],
        plan["warning_kinds"],
    )
    overhangs = print_file_overhangs(monkeypatch, client, body, tmp_path)
    assert len(overhangs) == job["columns"] * job["rows"]
    assert {tile for tile, messages in overhangs.items() if messages} == expected
    for tile in expected:
        # The step the plan names is the print file's own, to the samples'
        # spacing, and the layers it names are the ones the file names.
        assert flagged[tile]["step_mm"] == pytest.approx(worst_offset(overhangs[tile]), abs=0.35)
        spans = [tuple(map(int, _LAYERS.search(m).groups())) for m in overhangs[tile]]
        uppers = {upper for low, high in spans for upper in range(low + 1, high + 1)}
        first, last = flagged[tile]["layers"]
        assert abs(first - min(uppers)) <= 1 and abs(last - max(uppers)) <= 1, (spans, first, last)
    # The wall's facts carry the same warnings as the plan.
    assert plan["facts"]["warnings"] == plan["warnings"]
    if expected:
        kinds = plan["warning_kinds"]
        assert kinds.count("sag") == 1
        line = plan["warnings"][kinds.index("sag")]
        assert "shown in red" in line and "brings" in line
    else:
        assert "sag" not in plan["warning_kinds"]


def test_a_wall_of_hexagons_flags_the_pieces_whose_print_files_say_so(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Each piece is measured on its own chords, standing on its own edge.  The
    # Image is taller than the wall, so only its upright edges cross it: they
    # step the face from one layer to the next where they cross a piece.
    job = {"wall_width_mm": 200, "columns": 2, "rows": 2, "design": "flat", "shape": "hexagon"}
    sent = once(200.0, 800.0, 7.0, offset_around_deg=45.0, offset_height_mm=-300.0)
    body = blank(job, 200.0, sent)
    plan = planned(client, body)
    flagged = {tile["name"]: tile for tile in plan["sag"]}
    names = {name for row in plan["names"] for name in row}
    assert set(flagged) == {"r01c01", "r02c01"} and len(names) == 5
    files: dict[str, bytes] = {}
    overhangs = print_file_overhangs(monkeypatch, client, body, tmp_path, files)
    assert set(overhangs) == names
    warned = {tile for tile, messages in overhangs.items() if messages}
    # Every piece flagged is one its print file warns about, at the same layers.
    assert set(flagged) <= warned
    for tile in flagged:
        assert worst_offset(overhangs[tile]) >= flagged[tile]["step_mm"] - 0.1
    # A hexagon's layers change length up the print, so Mesh Mode's check,
    # which compares the same sample of each layer, also counts how far the
    # samples slide along the layer: its offset is the step out and that
    # slide together.  Measured on this wall's print files, the one piece
    # warned and not flagged has every point of each layer within what a coil
    # holds of the layer below (the plan's step), while the same samples sit
    # further apart than that: each coil lies on the coil below, and the
    # piece is not flagged.  The red is kept to clay that really hangs over
    # nothing (decided 2026-12-08): read off each print file, the pieces
    # flagged are exactly those with a coil further from the nearest clay of
    # the layer below than a coil holds.
    pattern = resolve_pattern({"pattern": sent})
    from clayline.wall_pattern import pattern_swing

    inward, outward = pattern_swing(pattern)
    wall = rt.plan_wall(
        rt.blank_relief(1.0),
        rt.TileJob(
            wall_width_mm=200.0,
            columns=2,
            rows=2,
            design="flat",
            shape="hexagon",
            swing_in_mm=inward,
            swing_out_mm=outward,
        ),
    )
    limit = tile_sag.sag_limit(wall.job.coil_mm, pattern)
    steps = rt.wall_look(wall, max_cells=tw.PICTURE_CELLS, pattern=pattern, sag=limit)["sag"]
    for (row, column), sag in steps.items():
        name = wall.tile_name(row, column)
        assert sag.risky == (name in flagged)
        if name in warned and name not in flagged:
            assert sag.worst < limit < worst_offset(overhangs[name]) < wall.job.coil_mm
    for name, gcode in files.items():
        assert (furthest_from_the_coil_below(gcode) > limit) == (name in flagged), name


def test_a_one_line_tile_is_flagged_as_its_print_file_says(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Measured with the picture and without it alike: a one-line tile's
    # pattern is laid on every layer either way.
    job = {"wall_width_mm": 60, "columns": 1, "rows": 1, "design": "line"}
    body = blank(job, 60.0, skipping(6.0))
    plan = planned(client, body)
    without = client.post(PLAN, json=body).json()
    assert plan["sag"] == without["sag"]
    assert [tile["name"] for tile in plan["sag"]] == ["r01c01"]
    assert plan["sag"][0]["says"].startswith("Here the face steps up to ")
    overhangs = print_file_overhangs(monkeypatch, client, body, tmp_path)
    assert overhangs["r01c01"]
    assert plan["sag"][0]["step_mm"] == pytest.approx(worst_offset(overhangs["r01c01"]), abs=0.35)


def test_a_relief_with_a_gentle_weave_flags_nothing_and_its_print_file_agrees(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    relief = loaded(client)
    body = {
        "relief_id": relief["relief_id"],
        "job": {"wall_width_mm": 60, "columns": 1, "rows": 1, "design": "flat"},
        "pattern": woven(),
    }
    plan = planned(client, body)
    assert plan["sag"] == []
    assert print_file_overhangs(monkeypatch, client, body, tmp_path) == {"r01c01": []}


def test_the_lines_say_the_clays_reason_and_what_brings_the_tiles_back() -> None:
    sag = tile_sag.Sag(worst=5.886, first=3, last=51, layers=25)
    assert tile_sag.tile_sentence(sag, 4.0) == (
        "Here the face steps up to 5.9 mm from one layer to the next between layers 3 and 51, "
        "more than the 4 mm a coil can hold on the coil below, so the clay may sag."
    )
    pattern = resolve_pattern({"pattern": skipping(6.0)})
    assert tile_sag.wall_sentence(2, 6, 5.886, 4.0, pattern) == (
        "2 tiles, shown in red, are likely to sag as they print: the face steps up to 5.9 mm "
        "from one layer to the next, more than the 4 mm a coil can hold on the coil below. "
        "Skip layers off or a smaller Amplitude brings them back."
    )
    # Twist turns the wave a share of a cycle from one layer to the next
    # whatever its Wavelength (found 2026-12-08: a quarter-cycle Twist on tiles
    # standing on their left edge sagged at Wavelength 20, 60 and 200 alike).
    twisted = woven()
    twisted["settings"]["twist"] = 0.25
    assert tile_sag.what_brings_it_back(resolve_pattern({"pattern": twisted}), True) == (
        "Less Twist or a smaller Amplitude brings it back."
    )
    # On the bottom or top edge the Twist runs along each layer and moves
    # nothing, and a twisted Weave would step if the tiles were turned.
    assert tile_sag.what_brings_it_back(
        resolve_pattern({"pattern": twisted}), False, ("bottom",), True
    ) == ("A longer Wavelength or a smaller Amplitude brings them back.")
    # A whole cycle of Twist moves nothing from one layer to the next.
    twisted["settings"].update({"twist": 1, "layer_skip_enabled": True})
    assert tile_sag.what_brings_it_back(resolve_pattern({"pattern": twisted})) == (
        "Skip layers off or a smaller Amplitude brings them back."
    )
    # An Image's own slider is called Amplitude too, so it is said with its
    # own name, and a Weave that does not move the face from one layer to the
    # next is not named at all (found 2026-12-08: an Image alone was brought
    # back by "a shallower Image or a smaller Amplitude", one slider twice).
    image = resolve_pattern({"pattern": once(100.0, 100.0, 8.0)})
    assert tile_sag.what_brings_it_back(image) == "A smaller Image Amplitude brings them back."
    with_weave = once(100.0, 100.0, 8.0)
    with_weave["settings"].update(woven()["settings"])
    with_weave["wave"] = woven()["wave"]
    assert tile_sag.what_brings_it_back(resolve_pattern({"pattern": with_weave}), True) == (
        "A smaller Image Amplitude brings it back."
    )
    with_weave["settings"].update({"layer_skip_enabled": True})
    assert tile_sag.what_brings_it_back(resolve_pattern({"pattern": with_weave})) == (
        "Skip layers off, a smaller Weave Amplitude or a smaller Image Amplitude brings them back."
    )
    # A Weave that moves the face none of the ways named above may still
    # change its depth up the form, so with no Image on its Amplitude is named.
    assert tile_sag.what_brings_it_back(resolve_pattern({"pattern": woven(6.0)})) == (
        "A smaller Amplitude brings them back."
    )
    # A step is said to the nearest tenth, but never as the limit it passed.
    assert "4.1 mm" in tile_sag.tile_sentence(tile_sag.Sag(4.0001, 2, 2, 1), 4.0)
    assert "4.7 mm" in tile_sag.tile_sentence(tile_sag.Sag(4.71, 2, 2, 1), 4.0)


def test_tiles_standing_on_their_bottom_edge_are_brought_back_by_the_wavelength_or_the_edge(
    client: TestClient,
) -> None:
    # Found 2026-12-08: a plain Weave steps the face from one layer to the
    # next only on tiles standing on their bottom or top edge, and a longer
    # Wavelength or the left edge brings them back, as the lines say.
    job = {"wall_width_mm": 240, "columns": 2, "rows": 1, "design": "flat"}
    bottom = planned(client, blank({**job, "stand_on": "bottom"}, 120.0, level(12.0, 20.0)))
    assert [tile["name"] for tile in bottom["sag"]] == ["r01c01", "r01c02"]
    line = bottom["warnings"][bottom["warning_kinds"].index("sag")]
    assert line.endswith(
        "A longer Wavelength, standing them on the Left or Right edge or a smaller Amplitude "
        "brings them back."
    )
    assert bottom["sag"][0]["says"].endswith(
        "so the clay may sag. A longer Wavelength, standing it on the Left or Right edge or a "
        "smaller Amplitude brings it back."
    )
    longer = planned(client, blank({**job, "stand_on": "bottom"}, 120.0, level(12.0, 60.0)))
    assert longer["sag"] == [] and "sag" not in longer["warning_kinds"]
    left = planned(client, blank({**job, "stand_on": "left"}, 120.0, level(12.0, 20.0)))
    assert left["sag"] == [] and "sag" not in left["warning_kinds"]


def test_a_twisted_weave_is_brought_back_by_less_twist_whatever_its_wavelength(
    client: TestClient,
) -> None:
    # Found 2026-12-08: the line said a longer Wavelength would bring a
    # twisted Weave back, but on tiles standing on their left edge the Twist
    # alone turns the wave from one layer to the next.
    job = {"wall_width_mm": 240, "columns": 2, "rows": 1, "design": "flat"}
    for wavelength in (20.0, 200.0):
        plan = planned(client, blank(job, 120.0, twisted(6.0, 0.25, wavelength)))
        assert [tile["name"] for tile in plan["sag"]] == ["r01c01", "r01c02"]
        line = plan["warnings"][plan["warning_kinds"].index("sag")]
        assert line.endswith("Less Twist or a smaller Amplitude brings them back.")
    assert planned(client, blank(job, 120.0, twisted(6.0, 0.1)))["sag"] == []
    assert planned(client, blank(job, 120.0, twisted(3.0, 0.25)))["sag"] == []
    # On the bottom edge the Twist slides the level ridges along each layer:
    # measured from the nearest clay below (requested 2026-12-08), that slide
    # can bring the clay below a little nearer, never further, and the same
    # tiles step too far with it as without it.
    bottom = {**job, "stand_on": "bottom"}
    steps = [
        [tile["step_mm"] for tile in planned(client, blank(bottom, 120.0, sent))["sag"]]
        for sent in (twisted(12.0, 0.0), twisted(12.0, 0.25))
    ]
    assert len(steps[0]) == len(steps[1]) == 2
    assert all(twisted_step <= plain + 0.05 for plain, twisted_step in zip(*steps, strict=True))
    plan = planned(client, blank(bottom, 120.0, twisted(12.0, 0.25)))
    line = plan["warnings"][plan["warning_kinds"].index("sag")]
    assert line.endswith("A longer Wavelength or a smaller Amplitude brings them back.")


def test_skipped_layers_are_brought_back_by_skip_layers_off_on_any_edge(
    client: TestClient,
) -> None:
    # Found 2026-12-08: on the bottom edge the line also named a longer
    # Wavelength and the left or right edge, but a left-out layer jumps the
    # face the Weave's whole swing on every edge, whatever its Wavelength.
    job = {"wall_width_mm": 240, "columns": 2, "rows": 1, "design": "flat"}
    worst = {}
    for edge in ("left", "bottom"):
        sent = skipping(6.0)
        sent["settings"]["wavelength"] = 60.0
        plan = planned(client, blank({**job, "stand_on": edge}, 120.0, sent))
        assert [tile["name"] for tile in plan["sag"]] == ["r01c01", "r01c02"]
        worst[edge] = max(tile["step_mm"] for tile in plan["sag"])
        line = plan["warnings"][plan["warning_kinds"].index("sag")]
        assert line.endswith("Skip layers off or a smaller Amplitude brings them back."), edge
    assert worst["bottom"] == pytest.approx(worst["left"], abs=0.1)


# A wall of tiles in steps, whole near the middle and split smaller further out.
STEPS = {
    "wall_width_mm": 600,
    "columns": 4,
    "rows": 2,
    "design": "cleat",
    "tile_sizes": "steps",
    "grow_point": [0.5, 0.5, 0.3],
}


def test_a_wall_of_tiles_in_steps_names_each_tile_that_may_sag(client: TestClient) -> None:
    # Each tile in steps is measured as its own piece, under its own name,
    # with the picture and without it alike.
    body = blank(STEPS, 300.0, skipping(6.0))
    plan = planned(client, body)
    without = client.post(PLAN, json=body).json()
    assert without["sag"] == plan["sag"]
    names = {(tile["row"], tile["column"]): tile["name"] for tile in plan["tiles"]}
    assert len(names) == len(plan["tiles"]) == plan["facts"]["tiles"] > 20
    assert len(plan["sag"]) == len(names)
    assert all(names[(tile["row"], tile["column"])] == tile["name"] for tile in plan["sag"])
    line = plan["warnings"][plan["warning_kinds"].index("sag")]
    assert line.startswith("Every tile, shown in red, is likely to sag")
    assert planned(client, blank(STEPS, 300.0, skipping(3.0)))["sag"] == []


def test_a_turned_weave_is_brought_back_by_rotate_on_the_edge_it_steps_on() -> None:
    # Rotate turns a Weave's ridges on the wall (requested 2026-12-07): turned
    # upright they step on tiles standing on their left or right edge and
    # move nothing on the bottom or top edge, and standing the tiles on
    # another edge is never named for a turned Weave (found 2026-12-08).
    def turned(rotate: float) -> Any:
        pattern = level(4.0, 10.0)
        pattern["settings"]["rotate_deg"] = rotate
        return resolve_pattern({"pattern": pattern})

    assert tile_sag.what_brings_it_back(turned(90.0), True, ("left",), True) == (
        "Rotate nearer 0, a longer Wavelength or a smaller Amplitude brings it back."
    )
    assert tile_sag.what_brings_it_back(turned(90.0), True, ("bottom",), True) == (
        "A smaller Amplitude brings it back."
    )
    assert tile_sag.what_brings_it_back(turned(45.0), True, ("bottom",), True) == (
        "Rotate nearer 90, a longer Wavelength or a smaller Amplitude brings it back."
    )
    # Unturned, the Weave is said as before.
    assert tile_sag.what_brings_it_back(turned(0.0), True, ("bottom",), True) == (
        "A longer Wavelength, standing it on the Left or Right edge or a smaller Amplitude "
        "brings it back."
    )
    # The Weave turned upright steps the face on the left edge, so with an
    # Image on it is still named.
    with_image = level(4.0, 10.0)
    with_image["settings"]["rotate_deg"] = 90.0
    with_image["images"] = once(100.0, 100.0, 3.0)["images"]
    assert tile_sag.what_brings_it_back(
        resolve_pattern({"pattern": with_image}), True, ("left",), True
    ) == (
        "Rotate nearer 0, a longer Wavelength, a smaller Weave Amplitude or a smaller Image "
        "Amplitude brings it back."
    )


def test_weaves_and_images_that_lay_nothing_leave_the_relief_to_bring_tiles_back() -> None:
    idle = woven()
    idle["settings"]["wave_on"] = False
    assert tile_sag.what_brings_it_back(resolve_pattern({"pattern": idle})) == (
        "A shallower relief brings them back."
    )


def test_the_limit_is_the_coil_less_the_overlap_mesh_mode_asks() -> None:
    assert tile_sag.sag_limit(5.0, None) == pytest.approx(4.0)
    tight = woven()
    tight["settings"]["overlap_fraction"] = 0.5
    assert tile_sag.sag_limit(5.0, resolve_pattern({"pattern": tight})) == pytest.approx(2.5)


def test_measuring_the_tiles_leaves_the_picture_and_numbers_as_they_were() -> None:
    # A wall with nothing to flag looks and reads exactly as it did.
    pattern = resolve_pattern({"pattern": woven()})
    job = rt.TileJob(wall_width_mm=160.0, columns=2, rows=2, design="flat", stand_on="bottom")
    plan = rt.plan_wall(rt.blank_relief(0.6), job)
    plain = rt.wall_look(plan, max_cells=40_000, pattern=pattern)
    measured = rt.wall_look(plan, max_cells=40_000, pattern=pattern, sag=4.0)
    assert "sag" not in plain
    assert set(measured) == {*plain, "sag"}
    for key, value in plain.items():
        assert np.array_equal(np.asarray(value), np.asarray(measured[key])), key
    assert not any(sag.risky for sag in measured["sag"].values())
    assert len(measured["sag"]) == 4


def _start_wall() -> tuple[rt.WallPlan, Any]:
    """The wall a new job starts as, 600 mm across in 6 x 3 tiles, half as tall,
    blank, with a twisted Weave."""

    sent = woven(2.0)
    sent["settings"]["twist"] = 5
    pattern = resolve_pattern({"pattern": sent})
    from clayline.wall_pattern import pattern_swing

    inward, outward = pattern_swing(pattern)
    job = rt.TileJob(
        wall_width_mm=600.0, columns=6, rows=3, swing_in_mm=inward, swing_out_mm=outward
    )
    return rt.plan_wall(rt.blank_relief(0.5), job), pattern


def test_measuring_every_tile_costs_the_plan_next_to_nothing() -> None:
    # Measured on 2026-12-07 on the start wall with a Weave: a plan with its
    # picture took about 0.4 s with or without the measure.  The measure reads
    # the coil the picture already lays, so its own cost is a small share of
    # the picture's.  Timed three times each, the least kept, so other work on
    # the machine does not decide it.
    plan, pattern = _start_wall()
    limit = tile_sag.sag_limit(plan.job.coil_mm, pattern)

    def least(**more: Any) -> float:
        times = []
        for _ in range(3):
            started = time.perf_counter()
            rt.wall_look(plan, max_cells=tw.PICTURE_CELLS, pattern=pattern, **more)
            times.append(time.perf_counter() - started)
        return min(times)

    plain = least()
    measured = least(sag=limit)
    assert measured - plain < max(0.25, 0.3 * plain), (plain, measured)
    # Without a picture the pattern is laid on every layer for the measure
    # alone: 0.15 s became 0.4 s on 2026-12-07, still well under a second.
    numbers = []
    for _ in range(3):
        started = time.perf_counter()
        rt.wall_numbers(plan, pattern, sag=limit)
        numbers.append(time.perf_counter() - started)
    assert min(numbers) < 1.0, numbers


# ------------------------------------------------------------- the wall view


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """The potter's home folder, a scratch one: the page starts with a folder in it."""

    monkeypatch.setenv("HOME", str(tmp_path))
    yield tmp_path


# The tint over the wall, the line over the grid and the tile card's line.
_SEEN = r"""
  const tint = () => {
    const mark = $("#tessWallGrid .tess-tile-sag");
    return mark ? mark.getAttribute("d") : null;
  };
  const over = () => $("#tessWallGrid").getAttribute("title");
  const sagLine = () => (shown("#tessTileSag") ? words("#tessTileSag") : null);
  const titled = () => $$("#tessWarningList strong").map((item) => item.textContent);
  const lines = () => $$("#tessWarningList p").map((item) => item.textContent);
"""


def test_the_wall_view_tints_the_tiles_that_may_sag_and_says_why(home: Path) -> None:
    out = _run(
        _WEAVE
        + _SEEN
        + r"""
  click("#tessEmptyBlankButton");
  await settle(1000);
  click('input[name="tessDesign"][value="flat"]');
  type("#tessWallWidth", 120);
  type("#tessWallHeight", 60);
  type("#tessColumns", 2);
  type("#tessRows", 1);
  await settle(1000);
  await weave(6);
  toggle("#weaveLayerSkipEnabled", true);
  toggle("#tessPattern", true);
  await settle(1000);
  out.sag = wall.state().plan.sag;
  out.tint = tint();
  out.titled = titled();
  out.lines = lines();
  // The left tile, then the right one, then off the wall.
  point("pointermove", 60, 75);
  out.overLeft = over();
  point("pointermove", 240, 75);
  out.overRight = over();
  $("#tessWallGrid").dispatchEvent(new Event("pointerleave"));
  out.overNone = over();
  point("click", 240, 75);
  out.card = { name: words("#tessTileName"), sag: sagLine() };
  // A shallower Weave holds on every layer: the red goes, and so do the lines.
  type("#weaveAmplitude", 3);
  await settle(1000);
  point("pointermove", 60, 75);
  out.after = {
    sag: wall.state().plan.sag, tint: tint(), titled: titled(), over: over(),
    card: { name: words("#tessTileName"), sag: sagLine() },
  };
"""
    )
    sag = out["sag"]
    assert [tile["name"] for tile in sag] == ["r01c01", "r01c02"]
    # A wall 120 by 60 in two tiles with a 3 mm gap between them: each red
    # patch covers its tile's own clay, 58.5 wide and the wall's height.
    assert out["tint"] == "M0 0h58.5v60h-58.5ZM61.5 0h58.5v60h-58.5Z"
    assert "Clay may sag" in out["titled"]
    line = out["lines"][out["titled"].index("Clay may sag")]
    assert line.startswith("Every tile, shown in red, is likely to sag as it prints: ")
    assert line.endswith("Skip layers off or a smaller Amplitude brings them back.")
    for tile in sag:
        assert tile["says"].startswith("Here the face steps up to ")
        assert tile["says"].endswith("Skip layers off or a smaller Amplitude brings it back.")
    assert out["overLeft"] == f"Tile r01c01: {sag[0]['says']}"
    assert out["overRight"] == f"Tile r01c02: {sag[1]['says']}"
    assert out["overNone"] is None
    assert out["card"] == {"name": "Tile r01c02", "sag": sag[1]["says"]}
    after = out["after"]
    assert after["sag"] == [] and after["tint"] is None and after["over"] is None
    assert "Clay may sag" not in after["titled"]
    assert after["card"] == {"name": "Tile r01c02", "sag": None}


# The plan from the studio app, with the tiles SAG names said to sag.  Each
# entry is either a tile or, as {"piece": k}, the k-th piece of a shaped wall.
_TOLD = r"""
  const asked = window.fetch;
  window.fetch = async (url, init = {}) => {
    const answer = await asked(url, init);
    if (String(url).split("?")[0] !== PLAN) return answer;
    const body = await answer.json();
    if (body.ok) {
      // A piece is named only on a shaped wall, which lists its pieces.
      const pieces = Array.isArray(body.tiles) ? body.tiles : [];
      body.sag = SAG.filter((tile) => !("piece" in tile) || pieces[tile.piece]).map((tile) => {
        if (!("piece" in tile)) return tile;
        const piece = pieces[tile.piece];
        return { name: piece.name, row: piece.row, column: piece.column, layers: [2, 5],
          step_mm: 4.5, says: tile.says };
      });
      if (body.sag.length) {
        body.warnings = [...body.warnings, "Some tiles may sag."];
        body.warning_kinds = [...body.warning_kinds, "sag"];
      }
    }
    return new Response(JSON.stringify(body), {
      status: answer.status, headers: { "Content-Type": "application/json" },
    });
  };
"""


def test_only_the_tiles_named_are_tinted_and_their_card_says_so(home: Path) -> None:
    told = [
        {
            "name": "r02c01",
            "row": 1,
            "column": 0,
            "layers": [3, 9],
            "step_mm": 5.2,
            "says": "Here it may sag.",
        },
        # Said of nothing, so the page leaves it out.
        {"name": "r01c01", "row": 0, "column": 0, "layers": [3, 9], "step_mm": 5.2},
    ]
    out = _run(
        _SEEN
        + _TOLD
        + r"""
  await smallWall(2, 2);
  out.tint = tint();
  out.marks = $$("#tessWallGrid .tess-tile-sag").length;
  out.titled = titled();
  out.lines = lines();
  point("pointermove", 20, 20);
  out.overSagging = over();
  point("pointermove", 200, 140);
  out.overHolding = over();
  point("pointermove", 20, 140);
  out.overUnsaid = over();
  point("click", 20, 20);
  out.sagging = sagLine();
  out.chosen = marked("chosen");
  point("click", 200, 140);
  out.holding = sagLine();
""",
        SAG=told,
    )
    # Row 2 is the top row: the top left tile alone is red.
    assert out["tint"] == "M0 0h78.5v46.5h-78.5Z" and out["marks"] == 1
    assert out["titled"][out["lines"].index("Some tiles may sag.")] == "Clay may sag"
    assert "About this wall" not in out["titled"]
    assert out["overSagging"] == "Tile r02c01: Here it may sag."
    assert out["overHolding"] is None and out["overUnsaid"] is None
    # Picked, it is still framed as the chosen tile, and its card says why it is red.
    assert out["sagging"] == "Here it may sag." and out["chosen"] == [0, 0, 78.5, 46.5]
    assert out["holding"] is None


def test_a_wall_with_nothing_to_flag_draws_no_red(home: Path) -> None:
    out = _run(
        _SEEN
        + _TOLD
        + r"""
  await smallWall(2, 2);
  out.marks = $$("#tessWallGrid .tess-tile-sag").length;
  out.titled = titled();
  point("pointermove", 20, 20);
  out.over = over();
  point("click", 20, 20);
  out.sagging = sagLine();
  out.sag = wall.state().plan.sag;
""",
        SAG=[],
    )
    assert out["marks"] == 0 and out["over"] is None and out["sagging"] is None
    assert out["sag"] == [] and "Clay may sag" not in out["titled"]


def test_a_shaped_piece_that_may_sag_is_tinted_along_its_own_outline(home: Path) -> None:
    out = _run(
        _SEEN
        + _TOLD
        + r"""
  await smallWall(2, 2);
  click('input[name="tessShape"][value="hexagon"]');
  await settle(1000);
  out.sag = wall.state().plan.sag;
  out.outlines = $("#tessWallGrid .tess-gap-lines").getAttribute("d");
  out.tint = tint();
  out.marks = $$("#tessWallGrid .tess-tile-sag").length;
""",
        SAG=[{"piece": 1, "says": "Here this piece may sag."}],
    )
    # The red follows the piece's own outline, as the lines between the
    # pieces draw it, and no other.
    outlines = [part + "Z" for part in out["outlines"].split("Z") if part]
    assert len(out["sag"]) == 1 and len(outlines) > 2
    assert out["marks"] == 1 and out["tint"] == outlines[1]


# --------------------------------------------------------------- the 3D view

# tess-view3d.js under node without a page: each wall's solids, where each
# tile's own points lie, and which points tileShades tints red when the
# second tile is listed, and when none is.
_SHADES = r"""
const fs = require("node:fs");
const vm = require("node:vm");
globalThis.window = globalThis;
vm.runInThisContext(fs.readFileSync(process.argv[1], "utf8"), { filename: "tess-view3d.js" });
const view = window.claylineTessView3d;
const answers = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const seen = {};
for (const [name, sent] of Object.entries(answers)) {
  const raw = Buffer.from(sent.heights, "base64");
  const heights = new Float32Array(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.length));
  const grid = { ...sent, heights, joint: Uint8Array.from(Buffer.from(sent.joint, "base64")) };
  const solid = view.wallSolids(grid).clay;
  const { starts, positions } = solid;
  const spans = sent.tiles.map((tile, index) => {
    let [left, right, low, high] = [Infinity, -Infinity, Infinity, -Infinity];
    for (let at = starts[index]; at < starts[index + 1]; at += 1) {
      left = Math.min(left, positions[at * 3]);
      right = Math.max(right, positions[at * 3]);
      low = Math.min(low, positions[at * 3 + 1]);
      high = Math.max(high, positions[at * 3 + 1]);
    }
    return { points: starts[index + 1] - starts[index], box: [left, low, right, high] };
  });
  const second = sent.tiles[1];
  const shades = view.tileShades(solid, sent.tiles, [{ row: second.row, column: second.column }],
    [0, 0, 0], [1, 1, 1]);
  const red = [];
  for (let at = 0; at < positions.length / 3; at += 1) if (shades[at * 3] === 1) red.push(at);
  seen[name] = {
    points: positions.length / 3,
    starts: [starts[0], starts[starts.length - 1]],
    spans,
    red: red.length ? [red[0], red[red.length - 1] + 1, red.length] : null,
    second: [starts[1], starts[2]],
    none: view.tileShades(solid, sent.tiles, [], [0, 0, 0], [1, 1, 1]),
    elsewhere: view.tileShades(solid, sent.tiles, [{ row: 99, column: 99 }], [0, 0, 0], [1, 1, 1]),
  };
}
process.stdout.write(JSON.stringify(seen));
"""


def test_the_3d_view_tints_each_tile_by_its_own_points(tmp_path: Path) -> None:
    studio = tw.Tessellations()
    walls = {
        "rectangles with a cleat": {
            "blank": {"height_mm": 120.0},
            "job": {"wall_width_mm": 180, "columns": 3, "rows": 2, "design": "cleat"},
        },
        "bricks": {
            "blank": {"height_mm": 120.0},
            "job": {
                "wall_width_mm": 240,
                "columns": 3,
                "rows": 2,
                "design": "flat",
                "shape": "brick",
            },
        },
        "hexagons with a ledge": {
            "blank": {"height_mm": 200.0},
            "job": {
                "wall_width_mm": 200,
                "columns": 2,
                "rows": 2,
                "design": "ledge",
                "shape": "hexagon",
            },
        },
        "tiles in steps with a cleat": {"blank": {"height_mm": 300.0}, "job": STEPS},
        "one-line tiles": {
            "blank": {"height_mm": 120.0},
            "job": {"wall_width_mm": 180, "columns": 3, "rows": 2, "design": "line"},
        },
    }
    answers = {}
    for name, body in walls.items():
        answer = studio.surface(body)
        assert answer["ok"] is True, (name, answer["problems"])
        answers[name] = answer
    (tmp_path / "answers.json").write_text(json.dumps(answers))
    done = subprocess.run(
        ["node", "-e", _SHADES, str(STATIC / "tess-view3d.js"), str(tmp_path / "answers.json")],
        capture_output=True,
        text=True,
        check=True,
        timeout=600,
    )
    seen = json.loads(done.stdout)
    for name, answer in answers.items():
        drawn = seen[name]
        # Every point belongs to one tile, and each tile's points lie on that
        # tile, within a hair of its box.
        assert drawn["starts"] == [0, drawn["points"]], name
        for tile, span in zip(answer["tiles"], drawn["spans"], strict=True):
            assert span["points"] > 0, (name, tile["name"])
            left, low, right, high = span["box"]
            near = 0.01
            assert left >= tile["x_mm"] - near and right <= tile["x_mm"] + tile["w_mm"] + near
            assert low >= tile["y_mm"] - near and high <= tile["y_mm"] + tile["h_mm"] + near
        # Only the second tile's points are tinted, and nothing when no tile
        # listed is on the wall.
        first, last = drawn["second"]
        assert drawn["red"] == [first, last, last - first], name
        assert drawn["none"] is None and drawn["elsewhere"] is None, name


def test_the_page_hands_the_3d_view_the_tiles_that_may_sag(home: Path) -> None:
    told = [
        {
            "name": "r01c02",
            "row": 0,
            "column": 1,
            "layers": [3, 9],
            "step_mm": 5.2,
            "says": "Here it may sag.",
        }
    ]
    out = _run(
        _TOLD
        + r"""
  // A stand-in for the 3D drawing, keeping what the page asks of it.
  const tints = [];
  const drawn = [];
  window.claylineTessView3d = {
    open() {
      return {
        show(grid) { drawn.push(grid.tiles.map((tile) => [tile.row, tile.column])); },
        close() {},
        tint(tiles) { tints.push(tiles); },
      };
    },
  };
  await smallWall(2, 1);
  out.onWall = tints.length;
  click("#tess3dTab");
  await settle(1000);
  out.in3d = JSON.parse(JSON.stringify(tints));
  out.drawn = drawn.length ? drawn[drawn.length - 1] : null;
  // A new wall with the same tiles to tint: the view keeps them, untold.
  type("#tessWallWidth", 170);
  await settle(1000);
  out.again = tints.length;
""",
        SAG=told,
    )
    assert out["onWall"] == 0
    assert out["in3d"] == [[{"row": 0, "column": 1}]]
    # The tiles the 3D view draws keep their place on the wall, which is what
    # it tints them by: without it no tile was ever red in 3D (found 2026-12-08).
    assert out["drawn"] == [[0, 0], [0, 1]]
    assert out["again"] == 1


def steep_rings_obj(width: float = 600.0, height: float = 203.0, depth: float = 19.0) -> bytes:
    """A made-up relief of steep-walled rings, ``depth`` deep: their walls cross
    every tile's layers at every angle, climbing about three times as fast as
    they run, as a carved relief's petals do."""

    across, up = 150, 52
    centres = [(x, y) for x in np.linspace(60.0, width - 60.0, 6) for y in (55.0, height - 55.0)]

    def face(x: float, y: float) -> float:
        h = 0.0
        for cx, cy in centres:
            r = float(np.hypot(x - cx, y - cy))
            h = max(h, min(1.0, max(0.0, 1.0 - abs(r - 28.0) / 6.0)))
        return h

    lines = []
    for side in (1.0, -1.0):
        for j in range(up + 1):
            for i in range(across + 1):
                x, y = width * i / across, height * j / up
                rim = i in (0, across) or j in (0, up)
                z = (4.0 + depth * (0.0 if rim else face(x, y))) if side > 0 else 0.0
                lines.append(f"v {x:.4f} {y:.4f} {z:.4f}")
    grid = (across + 1) * (up + 1)
    for first, facing in ((1, True), (1 + grid, False)):
        for j in range(up):
            for i in range(across):
                a = first + j * (across + 1) + i
                b, c, d = a + 1, a + across + 2, a + across + 1
                for corners in ((a, b, c), (a, c, d)):
                    one, two, three = corners if facing else corners[::-1]
                    lines.append(f"f {one} {two} {three}")
    return ("\n".join(lines) + "\n").encode("ascii")


def test_a_steep_relief_whose_coils_all_lie_on_clay_shows_no_red(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Requested 2026-12-08: a steep relief on triangles showed 22 tiles red,
    # "the face steps up to 8.9 mm from one layer to the next", though every
    # coil of every print file lay within 2.1 mm of the clay below.  The
    # check compared each place with the same place of the layer below; where
    # the face climbs steeply along a layer that place is far off while the
    # coil below runs right beside it.  Measured from the nearest clay below,
    # nothing is red, and the print files agree.
    relief = loaded(client, "rings.obj", steep_rings_obj())
    job = {"wall_width_mm": 600, "columns": 6, "rows": 4, "shape": "triangle", "design": "flat"}
    body = {"relief_id": relief["relief_id"], "job": job}
    plan = planned(client, body)
    assert plan["sag"] == [] and "sag" not in plan["warning_kinds"]
    # Comparing the same place, as before, turns tiles of this wall red: the
    # wall is one the old check got wrong.
    measure = tile_sag.SagMeter.tile

    def same_place(self: Any, key: Any, face: Any, inside: Any = None, spacing: Any = None):
        return measure(self, key, face, inside)

    with monkeypatch.context() as patched:
        patched.setattr(tile_sag.SagMeter, "tile", same_place)
        assert planned(client, body)["sag"]
    files: dict[str, bytes] = {}
    print_file_overhangs(monkeypatch, client, body, tmp_path, files)
    limit = tile_sag.sag_limit(5.0, None)
    assert files
    for name, gcode in files.items():
        assert furthest_from_the_coil_below(gcode) <= limit, name
