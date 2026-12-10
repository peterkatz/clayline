"""The same pattern on every tile (requested 2026-12-08; plan section 13.5).

Laid "The same on every tile", a wall's Weaves and Images are nudged to repeat
every pitch, so whole tiles of one size are the same and share one print
file, and the pattern still meets across the joints.  Each Weave and Image
has its own choice, and a tile may have settings of its own (requested
2026-12-09).  Across the wall stays as it was, byte for byte.  Every wall here
is blank or a small relief, saved for real through the page's routes.
"""

from __future__ import annotations

import base64
import copy
import io
import json
import re
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from test_tessellations_api import EXPORT, MESH_MODE_ASKS, PLAN, RAW, TILE, follow, loaded

from clayline import relief_tiles, same_pattern
from clayline.webui.app import create_app

# Two weaves, the second a noise weave: a sine at 30 mm turned 41.4 degrees,
# and noise at 127 mm turned -61.9 degrees (plan section 11's numbers).
SINE = [
    {"u": 0, "value": 0},
    {"u": 0.25, "value": 1},
    {"u": 0.5, "value": 0},
    {"u": 0.75, "value": -1},
]


def two_weaves(amplitude: float = 1.5) -> dict[str, Any]:
    from clayline.wave import pattern_to_json, preset_pattern

    noise = json.loads(pattern_to_json(preset_pattern("noise", seed=7)))
    pattern = copy.deepcopy(MESH_MODE_ASKS["path"]["pattern"])
    pattern["name"] = "custom"
    pattern["wave"] = SINE
    pattern["settings"].update(
        {
            "amplitude": amplitude,
            "wavelength": 30,
            "rotate_deg": 41.4,
            "wave_on": True,
            "wavelength_follows_nozzle": False,
        }
    )
    pattern["extra_weaves"] = [
        {
            "name": "noise",
            "seed": 7,
            "wave": noise["wave"],
            "extrusion": [{"u": 0, "value": 1}, {"u": 0.5, "value": 1}],
            "settings": {
                "amplitude": amplitude,
                "wavelength": 127.0,
                "twist": 0.0,
                "extrusion_phase_offset": 0.0,
                "follow_lobes": 1.0,
                "follow_coves": 1.0,
                "rotate_deg": -61.9,
            },
        }
    ]
    return pattern


def wall(width: float, height: float, columns: int, rows: int, **more: Any) -> dict[str, Any]:
    job = {
        "wall_width_mm": width,
        "columns": columns,
        "rows": rows,
        "joint_mm": 3,
        "design": "flat",
        # Every Weave and Image the same on every tile.
        "weave_lays": ["same"] * 3,
        "image_lays": ["same"] * 3,
        **more,
    }
    return {"blank": {"height_mm": height}, "job": job}


# A small blank wall of six tiles across and three up, each about 57 by 47 mm,
# so its one print file is sliced in a moment.
SMALL = wall(360, 150, 6, 3)


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


def planned(client: TestClient, asked: dict[str, Any]) -> dict[str, Any]:
    answer = client.post(PLAN, json=asked)
    assert answer.status_code == 200, answer.text
    found = answer.json()
    assert found["ok"] is True, found["problems"]
    return found


def saved(
    client: TestClient, tmp_path: Path, asked: dict[str, Any], *, print_files: bool = True
) -> tuple[dict[str, Any], Path]:
    request = {**asked, "folder": str(tmp_path)}
    if print_files:
        request["print_files"] = MESH_MODE_ASKS
    answer = client.post(EXPORT, json=request)
    assert answer.status_code == 200, answer.text
    started = answer.json()
    status = follow(client, started["export_id"])
    assert status["state"] == "finished", status
    return status, Path(started["folder"])


def moves(gcode: bytes) -> list[str]:
    """A print file's moves, without its comments: what the printer does."""

    return [
        line for line in gcode.decode("utf-8").splitlines() if line and not line.startswith(";")
    ]


def mesh_mode_prints(
    client: TestClient, name: str, body: bytes, pattern: dict[str, Any], **wall: Any
) -> bytes:
    """The print file Mesh Mode makes of a tile's file, sliced at the wall's
    coil and layer, with the Weaves and Images as the boxes hold them and
    what the wall hands it with the tile (``wall_lay``, ``wall_press``)."""

    wall_job = client.get("/api/tessellations/defaults").json()["job"]
    mesh = client.post(
        "/api/weave/mesh",
        params={"filename": name, "profile": wall_job["profile"], "up": "z", "scale": "1"},
        content=body,
        headers=RAW,
    )
    assert mesh.status_code == 200, mesh.text
    sliced = client.post(
        "/api/weave/slice",
        json={
            **MESH_MODE_ASKS["slice"],
            "bead_width": wall_job["coil_mm"],
            "layer_height": wall_job["layer_mm"],
            "mesh_id": mesh.json()["mesh_id"],
        },
    )
    assert sliced.status_code == 200, sliced.text
    path = client.post(
        "/api/weave/modulate",
        json={
            **MESH_MODE_ASKS["path"],
            "pattern": pattern,
            **wall,
            "slice_id": sliced.json()["slice_id"],
        },
    )
    assert path.status_code == 200, path.text
    final = client.post("/api/weave/finalize", json={"prepared_id": path.json()["prepared_id"]})
    assert final.status_code == 200, final.text
    theirs = client.get(final.json()["gcode_url"])
    assert theirs.status_code == 200
    return theirs.content


# ------------------------------------------------------------- the nudge


@pytest.mark.parametrize(
    ("height", "rows", "weave_1", "weave_2", "other"),
    [
        # Section 11's wall: 600 x 300, 6 x 6, pitch 100.5 x 50.5 mm.
        (300, 6, (35.6, 45.1), (100.5, -90.0), None),
        # 600 x 400, 6 x 3, pitch 100.5 x 134.3: Weave 2's count up is 0.498.
        (400, 3, (33.4, 41.7), (100.5, -90.0), "80.5 mm at -53.2°"),
    ],
)
def test_the_two_weaves_are_nudged_as_worked_by_hand(
    client: TestClient,
    height: float,
    rows: int,
    weave_1: tuple[float, float],
    weave_2: tuple[float, float],
    other: str | None,
) -> None:
    pattern = two_weaves()
    answer = planned(client, {**wall(600, height, 6, rows), "pattern": pattern})
    lay = answer["lay"]
    pitch_v = (height + 3) / rows
    assert lay["steps"] == {"across": 100.5, "shift": 0.0, "up": pytest.approx(pitch_v)}
    found = [(round(w["wavelength"], 1), round(w["rotate_deg"], 1)) for w in lay["weaves"]]
    assert found == [weave_1, weave_2]
    # Twist is kept as typed.
    assert [w["twist"] for w in lay["weaves"]] == [0.0, 0.0]
    # Each Weave says its own beside its choice.
    assert lay["weaves"][1]["line"] == (
        "Nudged to meet at the joints. Weave 2 now runs straight up, its waves 100.5 mm apart."
    )
    assert lay["weaves"][0]["line"].startswith("Nudged to meet at the joints. Weave 1 now runs")
    if other is not None:
        assert f"{other} is almost as near." in lay["weaves"][1]["title"]
    # The boxes keep the potter's numbers: the pattern sent is not changed.
    assert pattern["settings"]["wavelength"] == 30
    assert all(weave["refused"] is None for weave in lay["weaves"])


def test_a_level_weave_keeps_level_and_its_twist_is_nudged() -> None:
    steps = same_pattern.Lattice(100.5, 0.0, 50.5)
    now, _other = same_pattern._nudged_numbers(20.0, 0.0, 0.1, 1.5, steps)
    wavelength, rotate, twist = now
    assert rotate == 0.0
    # A whole number of waves up each pitch, and Twist steps a whole number
    # of waves across it.
    assert 50.5 / wavelength == pytest.approx(round(50.5 / wavelength))
    assert twist * 100.5 / 1.5 == pytest.approx(round(twist * 100.5 / 1.5))
    # Never to no wave at all.
    now, _other = same_pattern._nudged_numbers(500.0, 30.0, 0.0, 1.5, steps)
    assert now[0] == pytest.approx(100.5)


# ------------------------------------------------------------- the save


def test_whole_tiles_share_one_print_file_and_count_every_tile(
    client: TestClient, tmp_path: Path
) -> None:
    asked = {**SMALL, "pattern": two_weaves()}
    plan = planned(client, asked)
    names = [name for row in plan["names"] for name in row]
    assert len(names) == 18
    assert plan["lay"]["files"] == "18 tiles from 1 print file"
    assert plan["lay"]["groups"] == [{"letter": "A", "count": 18, "tiles": names}]

    status, folder = saved(client, tmp_path, asked)
    stem = plan["stem"]
    # Confirmed by the save: one file and one print file for all of them.
    assert status["groups"] == [
        {
            "letter": "A",
            "count": 18,
            "tiles": names,
            "file": f"{stem}-A-print-18.obj",
            "print_file": f"{stem}-A-print-18.gcode",
            "print_warnings": status["groups"][0]["print_warnings"],
        }
    ]
    assert {path.name for path in folder.iterdir()} == {
        f"{stem}-A-print-18.obj",
        f"{stem}-A-print-18.gcode",
        status["sheet"],
        status["picture"],
    }
    # Every tile counts as printed, and the clay and time are the file's
    # figures eighteen times over.
    files = status["print_files"]
    assert files["made"] == 18 and files["without"] == []
    one = relief_tiles.print_stats((folder / f"{stem}-A-print-18.gcode").read_bytes())
    assert one is not None
    assert files["clay"]["tiles"] == 18
    assert files["clay"]["per_tile"] == {name: one for name in names}
    assert files["clay"]["wet_weight_g"] == pytest.approx(18 * one["wet_weight_g"])
    assert files["clay"]["print_seconds"] == pytest.approx(18 * one["print_seconds"])

    # The sheet: one row for the print file, a box for each tile it prints,
    # and every tile marked with its letter on the map.
    sheet = (folder / status["sheet"]).read_text(encoding="utf-8")
    assert "<h2>Each print file</h2>" in sheet and "<h2>Each tile</h2>" not in sheet
    row = re.search(r"<tr><th>A: [^<]*</th>.*?</tr>", sheet)
    assert row is not None and f"{stem}-A-print-18.gcode" in row.group(0)
    assert row.group(0).count('<span class="tick"></span>') == 18
    assert sheet.count('<span class="tick"></span>') == 18
    for name in names:
        assert f"<span>{name} <b>A</b></span>" in sheet
    assert f"<b>{stem}-A-print-18.gcode</b> prints the 18 tiles marked A" in sheet
    # A tile loaded by hand is not fitted tile by tile, and the sheet says so.
    assert "Only Open in Mesh Mode lays them that way" in sheet


def test_every_tile_of_the_group_is_the_groups_own_file(client: TestClient, tmp_path: Path) -> None:
    pattern = two_weaves()
    asked = {**SMALL, "pattern": pattern}
    plan = planned(client, asked)
    status, folder = saved(client, tmp_path, asked)
    stem = plan["stem"]
    group = folder / f"{stem}-A-print-18.obj"
    printed = (folder / f"{stem}-A-print-18.gcode").read_bytes()

    # Each tile's own file, named for itself, is the group's file but for
    # the lines that name it.
    for tile in plan["tiles"]:
        answer = client.post(TILE, json={**asked, "row": tile["row"], "column": tile["column"]})
        assert answer.status_code == 200, answer.text
        own = answer.content
        assert same_pattern.renamed(own, "obj", "A-print-18") == group.read_bytes()

    # Mesh Mode, handed the group's file and the wall's steps with the
    # Weaves and Images as the boxes hold them, prints the save's print file
    # byte for byte; a tile's own file prints the same moves.
    def mesh_mode(name: str, body: bytes) -> bytes:
        return mesh_mode_prints(client, name, body, pattern, wall_lay=plan["lay"]["steps"])

    assert mesh_mode(group.name, group.read_bytes()) == printed
    first = plan["tiles"][7]
    own = client.post(TILE, json={**asked, "row": first["row"], "column": first["column"]})
    assert moves(mesh_mode(f"{stem}-{first['name']}.obj", own.content)) == moves(printed)
    # Without the wall's steps Mesh Mode lays the potter's numbers: another print.
    assert status["print_files"]["made"] == 18


def test_stands_out_at_most_presses_the_pattern_as_laid_on_every_tile(
    client: TestClient, tmp_path: Path
) -> None:
    """Pressed to Stands out at most, the Weaves are nudged first and pressed
    after, on the steps of the wall as it is finally planned; a tile opened
    in Mesh Mode, handed the steps and the press, prints the save's file."""

    from clayline.webui.tessellations_work import Tessellations

    pattern = two_weaves(3.0)
    free = planned(client, {**SMALL, "pattern": pattern})
    depth = free["depth"]
    still = depth["stands_out"] - depth["crest"] - depth["trough"]
    cap = still + 0.5 * (depth["stands_out"] - still)
    asked = copy.deepcopy(SMALL)
    asked["job"]["stand_out_mm"] = cap
    asked["pattern"] = pattern
    plan = planned(client, asked)
    share = plan["pressed"]["share"]
    assert 0.0 < share < 1.0 and plan["depth"]["stands_out"] <= cap + 1e-6
    steps = plan["lay"]["steps"]
    assert plan["lay"]["files"] == "18 tiles from 1 print file"

    # The steps the Weaves were nudged to are the steps of the wall as it
    # was finally planned, and its tiles are read on them.
    _relief, wall_plan, problems, laid_pattern, laid = Tessellations()._planned_laid(asked)
    assert not problems and wall_plan is not None and laid is not None
    assert wall_plan.lay is not None and wall_plan.lay.as_json() == steps
    from clayline.wall_pattern import pressed
    from clayline.webui.weave_payload import resolve_pattern

    nudged = same_pattern.nudge(
        resolve_pattern({"pattern": pattern}), wall_plan.lay, wall_plan.job.layer_mm
    )
    assert laid_pattern == pressed(nudged.pattern, wall_plan.job.pressed)

    status, folder = saved(client, tmp_path, asked)
    assert [group["count"] for group in status["groups"]] == [18]
    group = folder / status["groups"][0]["file"]
    printed = (folder / status["groups"][0]["print_file"]).read_bytes()
    theirs = mesh_mode_prints(
        client, group.name, group.read_bytes(), pattern, wall_lay=steps, wall_press=share
    )
    assert theirs == printed


def test_part_tiles_cut_by_an_outline_keep_their_own_files(
    client: TestClient, tmp_path: Path
) -> None:
    asked = {**wall(360, 200, 6, 4, outline="oval"), "pattern": two_weaves(1.0)}
    plan = planned(client, asked)
    parts = {tile["name"] for tile in plan["tiles"] if tile.get("part")}
    assert parts
    status, folder = saved(client, tmp_path, asked, print_files=False)
    groups = status["groups"]
    assert sum(group["count"] for group in groups) == len(plan["tiles"])
    for group in groups:
        if group["count"] > 1:
            # Tiles share a file only when they are the same: never a part
            # tile with a whole one.
            members = set(group["tiles"])
            assert members <= parts or not (members & parts)
    whole = [group for group in groups if not set(group["tiles"]) & parts]
    assert len(whole) == 1 and whole[0]["letter"] == "A"
    # A part tile alone keeps its own name.
    alone = [group for group in groups if group["count"] == 1]
    assert alone and all(group["letter"] is None for group in alone)
    for group in alone:
        assert group["file"] == f"{plan['stem']}-{group['tiles'][0]}.obj"
        assert (folder / group["file"]).exists()
    # The plan said as much before the save.
    predicted = sorted(sorted(group["tiles"]) for group in plan["lay"]["groups"])
    assert predicted == sorted(sorted(group["tiles"]) for group in groups)


@pytest.mark.parametrize(
    ("job", "save"),
    [
        pytest.param({"stand_on": "bottom"}, {}, id="bottom-edge"),
        pytest.param({"alternate": "tiles"}, {}, id="alternate"),
        pytest.param({}, {"file_type": "stl"}, id="stl"),
        pytest.param({"design": "cleat"}, {}, id="cleat"),
        pytest.param({"tile_sizes": "steps", "grow_point": [90, 75, 60]}, {}, id="steps"),
        pytest.param({"shape": "brick"}, {}, id="brick"),
        pytest.param({"shape": "hexagon"}, {}, id="hexagon"),
        pytest.param({"shape": "triangle"}, {}, id="triangle"),
        pytest.param({"wall_width_mm": 500, "columns": 7}, {}, id="awkward-pitch"),
    ],
)
def test_the_print_files_the_plan_foretells_are_the_ones_the_save_writes(
    client: TestClient, tmp_path: Path, job: dict[str, Any], save: dict[str, Any]
) -> None:
    """The page counts the print files and letters the tiles from the plan;
    the save groups tiles by their files' own bytes.  They agree."""

    asked = copy.deepcopy(SMALL)
    asked["job"].update(job)
    asked["pattern"] = two_weaves(1.0)
    plan = planned(client, asked)
    foretold = plan["lay"]["groups"]
    status, folder = saved(client, tmp_path, {**asked, **save}, print_files=False)
    groups = status["groups"]
    assert [group["tiles"] for group in groups] == [group["tiles"] for group in foretold]
    assert [group["letter"] for group in groups] == [group["letter"] for group in foretold]
    # Tiles of one size share a file: never every tile its own.
    assert any(group["count"] > 1 for group in groups)
    kind = save.get("file_type", "obj")
    assert sorted(path.name for path in folder.glob(f"*.{kind}")) == sorted(
        group["file"] for group in groups
    )
    if job.get("alternate"):
        # Each edge its own file, never two edges in one.
        edges = {tile["name"]: tile["edge"] for tile in plan["tiles"]}
        for group in groups:
            assert len({edges[name] for name in group["tiles"]}) == 1


def test_a_tile_that_cannot_be_drawn_is_named_by_the_save(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = relief_tiles.build_tile

    def build(plan: relief_tiles.WallPlan, row: int, column: int) -> relief_tiles.TileMesh:
        if (row, column) == (1, 2):
            raise RuntimeError("the tile maker's own words for what went wrong")
        return real(plan, row, column)

    monkeypatch.setattr(relief_tiles, "build_tile", build)
    asked = {**SMALL, "pattern": two_weaves(), "folder": str(tmp_path)}
    started = client.post(EXPORT, json=asked).json()
    status = follow(client, started["export_id"])
    assert status["state"] == "failed"
    # Named as the plan names row 2, column 3.
    plan = planned(client, {**SMALL, "pattern": two_weaves()})
    name = plan["names"][1][2]
    assert status["message"] == f"Clayline couldn't draw tile {name}."


def test_a_relief_keeps_every_tile_its_own_file(client: TestClient, tmp_path: Path) -> None:
    relief = loaded(client)
    job = {
        "wall_width_mm": 120,
        "columns": 2,
        "rows": 1,
        "design": "flat",
        "weave_lays": ["same", "same"],
    }
    asked = {"relief_id": relief["relief_id"], "job": job, "pattern": two_weaves(0.8)}
    plan = planned(client, asked)
    assert plan["lay"]["files"] == same_pattern.RELIEF_LINE
    status, folder = saved(client, tmp_path, asked, print_files=False)
    assert [group["count"] for group in status["groups"]] == [1, 1]
    for group in status["groups"]:
        assert group["letter"] is None
        assert (folder / f"{plan['stem']}-{group['tiles'][0]}.obj").exists()


# ------------------------------------------------------------- the joints


def test_the_pattern_meets_across_the_joints(client: TestClient) -> None:
    """Each tile's face at its right edge runs on into the next tile's left
    edge across the gap, and its top into the tile above."""

    from clayline.wall_pattern import wall_field
    from clayline.webui.weave_payload import resolve_pattern

    pattern = two_weaves()
    lay = planned(client, {**SMALL, "pattern": pattern})["lay"]
    steps = same_pattern.Lattice.from_json(lay["steps"])
    layer = 1.5
    nudged = same_pattern.nudge(resolve_pattern({"pattern": pattern}), steps, layer).pattern
    up = np.linspace(0.0, steps.up, 41)
    levels = (np.arange(40) + 0.5) * layer

    def face(pattern: Any, lefts: list[float], bottom: float) -> np.ndarray:
        return wall_field(
            pattern,
            up=up,
            surface=np.zeros((len(levels), len(lefts), len(up))),
            levels=levels,
            lefts=np.array(lefts),
            bottom=bottom,
            layer_mm=layer,
            wall_w=steps.across,
            wall_h=steps.up,
        )

    # The next tile's frame is this one's moved one whole step: read there,
    # the face is the same as here, so it runs on over the gap.
    here = face(nudged, [0.0, steps.across], 0.0)
    assert np.abs(here[:, 1] - here[:, 0]).max() < 1e-6
    above = face(nudged, [0.0], steps.up)
    assert np.abs(above[:, 0] - here[:, 0]).max() < 1e-6
    # The numbers as set would step at every joint.
    plain = resolve_pattern({"pattern": pattern})
    stepped = face(plain, [0.0, steps.across], 0.0)
    assert np.abs(stepped[:, 1] - stepped[:, 0]).max() > 0.1


@pytest.mark.parametrize(
    "job",
    [
        # Worked turned: the tiles stand on their bottom edges, on a pitch
        # that is no round number.
        pytest.param(
            {"stand_on": "bottom", "wall_width_mm": 500, "columns": 7}, id="bottom-uneven"
        ),
        # Every other tile built standing on another edge.
        pytest.param({"alternate": "tiles"}, id="alternate"),
        # Rows that nest half a tile along.
        pytest.param({"shape": "brick", "wall_width_mm": 400, "columns": 4}, id="brick"),
        pytest.param({"shape": "hexagon", "wall_width_mm": 400, "columns": 4}, id="hexagon"),
        # Tiles of several sizes, the small ones inside the big.
        pytest.param({"tile_sizes": "steps", "grow_point": [90, 75, 60]}, id="steps"),
    ],
)
def test_every_built_tile_reads_the_pattern_whole_steps_from_its_place(job: dict[str, Any]) -> None:
    """The joints meet on the tiles as built.  Each tile's file records where
    its face reads the Weaves and Images: its own place on the wall moved by
    whole steps of the wall, read on one step's cell, the steps the Weaves
    were nudged to.  The nudged Weaves repeat every step, so what a tile
    prints at its right edge runs on into what the next prints at its left."""

    from clayline.wall_pattern import read_frame, wall_field
    from clayline.webui.tessellations_work import Tessellations
    from clayline.webui.weave_payload import resolve_pattern

    same = copy.deepcopy(SMALL)
    same["job"].update(job)
    same["pattern"] = two_weaves(1.0)
    across = copy.deepcopy(same)
    del across["job"]["weave_lays"], across["job"]["image_lays"]
    work = Tessellations()
    _relief, plan, problems, _pattern, laid = work._planned_laid(same)
    _relief, flat, flat_problems, _pattern, _laid = work._planned_laid(across)
    assert not problems and not flat_problems and plan is not None and flat is not None
    steps = plan.lay
    assert steps is not None and laid is not None and flat.lay is None
    layer = plan.job.layer_mm

    def note(wall: relief_tiles.WallPlan, row: int, column: int) -> Any:
        tile = relief_tiles.build_tile(wall, row, column)
        frame = read_frame(relief_tiles.obj_text(tile, title="t").encode("utf-8"), "t.obj")
        assert frame is not None
        return frame

    tiles = relief_tiles.wall_tiles(plan)
    assert [tile.name for tile in tiles] == [tile.name for tile in relief_tiles.wall_tiles(flat)]
    # The note's numbers are written to a thousandth of a millimetre.
    near = 2e-3
    for tile in tiles:
        here = note(plan, tile.row, tile.column)
        there = note(flat, tile.row, tile.column)
        assert here.edge == there.edge, tile.name
        # Read on one cell of the steps the Weaves were nudged to.
        assert here.wall_w == pytest.approx(steps.across, abs=near), tile.name
        assert here.wall_h == pytest.approx(steps.up, abs=near), tile.name
        # Its place on the wall, moved by whole steps.
        du, dv = there.left - here.left, there.bottom - here.bottom
        up = round(dv / steps.up)
        assert abs(dv - up * steps.up) < near, tile.name
        along = (du - up * steps.shift) / steps.across
        assert abs(along - round(along)) * steps.across < near, tile.name

    # And the Weaves as laid repeat every step along and up, rows nested or not.
    nudged = laid.pattern
    rise = np.linspace(0.0, steps.up, 31)
    levels = (np.arange(30) + 0.5) * layer

    def face(lefts: list[float], bottom: float) -> np.ndarray:
        return wall_field(
            nudged,
            up=rise,
            surface=np.zeros((len(levels), len(lefts), len(rise))),
            levels=levels,
            lefts=np.array(lefts),
            bottom=bottom,
            layer_mm=layer,
            wall_w=steps.across,
            wall_h=steps.up,
        )

    here = face([0.0, steps.across], 0.0)
    assert np.abs(here[:, 1] - here[:, 0]).max() < 1e-6
    above = face([steps.shift], steps.up)
    assert np.abs(above[:, 0] - here[:, 0]).max() < 1e-6
    # Nudged from the numbers as set, which would not repeat.
    assert laid.laid is not None and any(weave.moved for weave in laid.laid.weaves)
    assert resolve_pattern({"pattern": same["pattern"]}) != nudged


# ------------------------------------------------------------- the choice


def test_across_the_wall_is_as_it_was(client: TestClient, tmp_path: Path) -> None:
    pattern = two_weaves()
    before = copy.deepcopy(SMALL)
    del before["job"]["weave_lays"], before["job"]["image_lays"]
    across = copy.deepcopy(SMALL)
    across["job"].update(weave_lays=["across", "across"], image_lays=["across"])
    first = planned(client, {**before, "pattern": pattern, "picture": True})
    second = planned(client, {**across, "pattern": pattern, "picture": True})
    assert "lay" not in first and "lay" not in second
    assert first == second
    # Its tiles' files are each tile's own, as always.
    status, folder = saved(
        client, tmp_path / "across", {**across, "pattern": pattern}, print_files=False
    )
    assert "groups" not in status
    assert len(list(folder.glob("*.obj"))) == 18
    _status, again = saved(
        client, tmp_path / "before", {**before, "pattern": pattern}, print_files=False
    )
    for path in sorted(folder.glob("*.obj")):
        assert (again / path.name).read_bytes() == path.read_bytes()


def test_smoothly_and_no_pattern_lay_it_across(client: TestClient) -> None:
    pattern = two_weaves()
    smooth = copy.deepcopy(SMALL)
    smooth["job"].update(tile_sizes="smooth", grow_point=[180, 75, 120])
    answer = client.post(PLAN, json={**smooth, "pattern": pattern}).json()
    assert "lay" not in answer
    # With the Weaves and Images switched off there is nothing to repeat.
    plain = planned(client, SMALL)
    assert "lay" not in plain


def quadrants_png() -> str:
    from PIL import Image

    pixels = np.full((64, 64), 128, dtype=np.uint8)
    pixels[:32, :32] = 255
    pixels[32:, 32:] = 0
    out = io.BytesIO()
    Image.fromarray(pixels, mode="L").save(out, format="PNG")
    return base64.b64encode(out.getvalue()).decode("ascii")


def with_image(**image: Any) -> dict[str, Any]:
    from clayline.image_relief import ImageEffect
    from clayline.wave import pattern_to_json
    from clayline.webui.weave_payload import resolve_pattern

    base = resolve_pattern({"pattern": copy.deepcopy(MESH_MODE_ASKS["path"]["pattern"])})
    from dataclasses import replace

    effect = ImageEffect(data_base64=quadrants_png(), amplitude=1.0, **image)
    return json.loads(pattern_to_json(replace(base, images=(effect,))))


def test_a_repeated_image_fits_whole_copies_in_every_tile(client: TestClient) -> None:
    pattern = with_image(placement="repeat", repeats=3, height_mm=20.0)
    lay = planned(client, {**SMALL, "pattern": pattern})["lay"]
    image = lay["images"][0]
    steps = lay["steps"]
    across, up = image["copies"]
    width, height = image["size_mm"]
    assert across == 3 and width * across == pytest.approx(steps["across"])
    assert height * up == pytest.approx(steps["up"])
    assert image["refused"] is None


def test_a_repeated_image_on_bricks_lands_on_the_rows_half_step(
    client: TestClient, tmp_path: Path
) -> None:
    # Rows of bricks nest half a step along, so the copies across each step
    # come in an even number: every row then starts on a copy's edge.
    pattern = with_image(placement="repeat", repeats=3, height_mm=20.0)
    asked = {**wall(400, 240, 4, 4, shape="brick"), "pattern": pattern}
    lay = planned(client, asked)["lay"]
    steps, image = lay["steps"], lay["images"][0]
    across, up = image["copies"]
    assert image["refused"] is None and across % 2 == 0
    assert across * steps["shift"] / steps["across"] == pytest.approx(round(across / 2))
    assert image["size_mm"][0] * across == pytest.approx(steps["across"])
    assert image["size_mm"][1] * up == pytest.approx(steps["up"])
    # And the whole bricks still share one file when saved.
    status, _folder = saved(client, tmp_path, asked, print_files=False)
    assert [group["tiles"] for group in status["groups"]] == [
        group["tiles"] for group in lay["groups"]
    ]
    assert any(group["count"] > 1 for group in status["groups"])


def test_a_turned_image_runs_across_the_wall_alone(client: TestClient) -> None:
    """A turned Image can't repeat tile by tile: that Image alone runs across
    the wall, its choice says why beside it, and a Weave beside it keeps its
    own choice (requested 2026-12-09)."""

    pattern = with_image(placement="repeat", repeats=3, height_mm=20.0, rotation_deg=30.0)
    answer = planned(client, {**SMALL, "pattern": pattern})
    image = answer["lay"]["images"][0]
    assert image["refused"] == same_pattern.TURNED_IMAGE
    assert image["line"] == same_pattern.TURNED_IMAGE
    # The line says what brings it back.
    assert same_pattern.TURNED_IMAGE.endswith("Rotate at 0, 90, -90 or 180 brings it back.")
    # Laid across the wall, every tile is different and has its own file.
    assert all(group["count"] == 1 for group in answer["lay"]["groups"])
    # With two weaves beside it, the weaves still repeat on every tile.
    both = {**two_weaves(1.0), "images": pattern["images"]}
    lay = planned(client, {**SMALL, "pattern": both})["lay"]
    assert lay["images"][0]["refused"] == same_pattern.TURNED_IMAGE
    assert all(weave["refused"] is None and weave["lays"] for weave in lay["weaves"])


def test_a_wall_where_nothing_is_fitted_tile_by_tile_says_nothing_of_it(
    client: TestClient, tmp_path: Path
) -> None:
    """The turned Image alone, chosen the same on every tile, runs across the
    wall: the sheet says nothing of tiles fitted tile by tile (requested
    2026-12-09)."""

    pattern = with_image(placement="repeat", repeats=3, height_mm=20.0, rotation_deg=30.0)
    status, folder = saved(client, tmp_path, {**SMALL, "pattern": pattern})
    sheet = (folder / status["sheet"]).read_text(encoding="utf-8")
    assert "fitted tile by tile" not in sheet


@pytest.mark.parametrize("rotate", [90.0, -90.0])
@pytest.mark.parametrize("shape", ["rectangle", "brick"])
def test_an_image_turned_a_quarter_repeats_tile_by_tile(
    client: TestClient, rotate: float, shape: str
) -> None:
    """Turned a quarter, a repeated Image's copies still lie in rows and
    columns square to the wall: whole copies fit across each step by their
    height and up it by their width, so it repeats on every tile."""

    from clayline.wall_pattern import wall_field
    from clayline.webui.weave_payload import resolve_pattern

    pattern = with_image(placement="repeat", repeats=3, height_mm=20.0, rotation_deg=rotate)
    asked = {**wall(400, 240, 4, 4, shape=shape), "pattern": pattern}
    answer = planned(client, asked)
    lay = answer["lay"]
    image = lay["images"][0]
    assert image["refused"] is None and lay["steps"]
    assert image["kind"] == "repeat" and image["quarter"] is True
    steps = same_pattern.Lattice.from_json(lay["steps"])
    across, up = image["copies"]
    width, height = image["size_mm"]
    # Its height across each step, its width up it.
    assert height * across == pytest.approx(steps.across)
    assert width * up == pytest.approx(steps.up)
    if steps.shift:
        assert across * steps.shift / steps.across == pytest.approx(
            round(across * steps.shift / steps.across)
        )
    assert "before it is turned" in image["title"]
    # Read on the wall, it comes round again one step along and one step up.
    layer = 1.5
    laid = same_pattern.nudge(resolve_pattern({"pattern": pattern}), steps, layer).pattern
    rise = np.linspace(0.0, steps.up, 41)
    levels = (np.arange(40) + 0.5) * layer

    def face(lefts: list[float], bottom: float) -> np.ndarray:
        return wall_field(
            laid,
            up=rise,
            surface=np.zeros((len(levels), len(lefts), len(rise))),
            levels=levels,
            lefts=np.array(lefts),
            bottom=bottom,
            layer_mm=layer,
            wall_w=steps.across,
            wall_h=steps.up,
        )

    here = face([0.0, steps.across], 0.0)
    assert np.abs(here[:, 0]).max() > 0.1
    assert np.abs(here[:, 1] - here[:, 0]).max() < 1e-6
    above = face([steps.shift], steps.up)
    assert np.abs(above[:, 0] - here[:, 0]).max() < 1e-6
    # Whole tiles share one print file.
    assert any(group["count"] > 1 for group in lay["groups"])


def test_an_image_laid_once_is_laid_on_each_tile(client: TestClient) -> None:
    pattern = with_image(placement="once", width_mm=30.0, height_mm=30.0)
    lay = planned(client, {**SMALL, "pattern": pattern})["lay"]
    assert lay["images"][0]["line"] == same_pattern.ONCE_LINE
    assert lay["files"] == "18 tiles from 1 print file"


def test_an_image_fitted_to_the_wall_says_each_tile_carries_part_of_it(
    client: TestClient,
) -> None:
    """A wall started from a picture has its Image fitted to the whole wall.
    Laid the same on every tile, each tile carries only the part of it that
    falls on one tile, and the line says so, with what shows it whole."""

    plain = planned(client, {**SMALL, "pattern": with_image(placement="once")})
    printed_w, printed_h = (float(value) for value in plain["facts"]["wall_printed"])
    pattern = with_image(placement="once", width_mm=printed_w, height_mm=printed_h)
    pattern["images"][0]["keep_proportions"] = False
    lay = planned(client, {**SMALL, "pattern": pattern})["lay"]
    image = lay["images"][0]
    assert image["line"] == same_pattern.ONCE_SPILLS_LINE
    assert (
        "Make it smaller to see it whole on every tile, or lay it Across the wall."
        in (image["title"])
    )
    # Still one print file for the whole tiles: each carries the same part.
    assert lay["files"] == "18 tiles from 1 print file"


@pytest.mark.parametrize("shape", ["brick", "hexagon"])
def test_a_shape_repeats_along_its_own_two_steps(client: TestClient, shape: str) -> None:
    asked = {**wall(400, 240, 4, 4, shape=shape), "pattern": two_weaves(1.0)}
    answer = planned(client, asked)
    steps = answer["lay"]["steps"]
    # Rows nest half a tile along.
    assert steps["shift"] == pytest.approx(steps["across"] / 2.0) or steps[
        "shift"
    ] == pytest.approx(-steps["across"] / 2.0)
    whole = {tile["name"] for tile in answer["tiles"] if not tile.get("part")}
    shared = [group for group in answer["lay"]["groups"] if set(group["tiles"]) & whole]
    # Every whole tile shares one file.
    assert len(shared) == 1 and set(shared[0]["tiles"]) == whole


@pytest.mark.parametrize(
    ("shape", "kinds"),
    [("triangle", 2), ("diamond", 1), ("fish_scale", 1)],
)
def test_whole_tiles_of_each_shape_share_a_file_for_each_way_they_stand(
    client: TestClient, shape: str, kinds: int
) -> None:
    # Triangles stand two ways, point up and point down: two print files.
    # Diamonds stand on the flat at their bottom point.
    edge = {"stand_on": "bottom"} if shape == "diamond" else {}
    asked = {**wall(400, 240, 4, 4, shape=shape, **edge), "pattern": two_weaves(1.0)}
    answer = planned(client, asked)
    whole = {tile["name"] for tile in answer["tiles"] if not tile.get("part")}
    groups = answer["lay"]["groups"]
    shared = [group for group in groups if set(group["tiles"]) & whole]
    assert len(shared) == kinds
    assert set().union(*(set(group["tiles"]) for group in shared)) == whole
    assert all(group["letter"] and not set(group["tiles"]) - whole for group in shared)
    assert sum(group["count"] for group in groups) == len(answer["tiles"])


# ------------------------------------------------------------- each its own


def own_file(client: TestClient, asked: dict[str, Any], plan: dict[str, Any], name: str) -> bytes:
    """A tile's own file, as the wall's tile route draws it."""

    tile = next(tile for tile in plan["tiles"] if tile["name"] == name)
    answer = client.post(TILE, json={**asked, "row": tile["row"], "column": tile["column"]})
    assert answer.status_code == 200, answer.text
    return answer.content


def test_a_tile_with_a_weave_off_has_its_own_print_file(client: TestClient, tmp_path: Path) -> None:
    """Weave 1 switched off on the first and last tiles alone (requested
    2026-12-09): those two share a print file of their own, the other tiles
    keep theirs, and Mesh Mode handed such a tile prints the save's file."""

    pattern = two_weaves()
    names = planned(client, {**SMALL, "pattern": pattern})["names"]
    first, last = names[0][0], names[-1][-1]
    off = {"weaves": [{"wave_on": False}]}
    asked = copy.deepcopy(SMALL)
    asked["job"]["tile_settings"] = {first: off, last: off}
    asked["pattern"] = pattern
    plan = planned(client, asked)
    lay = plan["lay"]
    assert [group["count"] for group in lay["groups"]] == [2, 16]
    assert lay["groups"][0]["tiles"] == [first, last]
    assert lay["files"] == "2 print files: print 2, print 16"
    assert lay["tiles"][first]["own"] and lay["tiles"][last]["own"]
    assert not lay["tiles"][names[1][1]]["own"]
    # Its other Weave is still the same on every tile, so its file holds its cell.
    assert lay["tiles"][first]["wall_lay"]["note"] == "cell"

    status, folder = saved(client, tmp_path, asked)
    stem = plan["stem"]
    assert [group["tiles"] for group in status["groups"]] == [
        group["tiles"] for group in lay["groups"]
    ]
    assert [group["file"] for group in status["groups"]] == [
        f"{stem}-A-print-2.obj",
        f"{stem}-B-print-16.obj",
    ]
    off_group, rest = status["groups"]
    model = (folder / off_group["file"]).read_bytes()
    printed = (folder / off_group["print_file"]).read_bytes()
    # Every tile of the group is its group's file but for its name.
    for name in off_group["tiles"]:
        renamed = same_pattern.renamed(own_file(client, asked, plan, name), "obj", "A-print-2")
        assert renamed == model
    # Mesh Mode, handed the tile with its own Weaves and what the wall hands
    # it, prints the save's print file byte for byte.
    theirs = mesh_mode_prints(
        client,
        off_group["file"],
        model,
        same_pattern.apply_own(pattern, off),
        wall_lay=lay["tiles"][first]["wall_lay"],
    )
    assert theirs == printed
    assert moves(printed) != moves((folder / rest["print_file"]).read_bytes())
    # The sheet: a row for each print file, a box for every tile.
    sheet = (folder / status["sheet"]).read_text(encoding="utf-8")
    assert re.search(r"<tr><th>A: [^<]*-A-print-2\.gcode</th>", sheet)
    assert re.search(r"<tr><th>B: [^<]*-B-print-16\.gcode</th>", sheet)
    assert sheet.count('<span class="tick"></span>') == 18


def test_a_tile_changed_in_mesh_mode_prints_as_it_was_changed(
    client: TestClient, tmp_path: Path
) -> None:
    """A tile whose Weave 2 was given its own Wavelength and laid across the
    wall in Mesh Mode comes back as that tile's own settings: it alone has
    its own file, and Mesh Mode prints it as the save does."""

    pattern = two_weaves()
    names = planned(client, {**SMALL, "pattern": pattern})["names"]
    changed = names[1][2]
    own = {"weaves": [None, {"wavelength": 60.0, "lay": "across"}]}
    asked = copy.deepcopy(SMALL)
    asked["job"]["tile_settings"] = {changed: own}
    asked["pattern"] = pattern
    plan = planned(client, asked)
    lay = plan["lay"]
    handed = lay["tiles"][changed]["wall_lay"]
    assert handed["weaves"] == ["same", "across"] and handed["note"] == "wall"
    counts = {tuple(group["tiles"]): group["count"] for group in lay["groups"]}
    assert counts[(changed,)] == 1 and sorted(counts.values()) == [1, 17]

    status, folder = saved(client, tmp_path, asked)
    alone = next(group for group in status["groups"] if group["tiles"] == [changed])
    assert alone["letter"] is None and alone["file"] == f"{plan['stem']}-{changed}.obj"
    theirs = mesh_mode_prints(
        client,
        alone["file"],
        (folder / alone["file"]).read_bytes(),
        same_pattern.apply_own(pattern, own),
        wall_lay=handed,
    )
    assert theirs == (folder / alone["print_file"]).read_bytes()


# A wall of six tiles: Weave 1 turned and across the wall, Weave 2 the same on
# every tile, and a repeated Image the same on every tile.
MIXED = wall(240, 100, 3, 2, weave_lays=["across", "same"], image_lays=["same"])


def mixed_pattern() -> dict[str, Any]:
    image = with_image(placement="repeat", repeats=3, height_mm=20.0)["images"]
    return {**two_weaves(1.0), "images": image}


def test_a_mixed_wall_lays_each_weave_and_image_as_chosen(
    client: TestClient, tmp_path: Path
) -> None:
    pattern = mixed_pattern()
    asked = {**MIXED, "pattern": pattern}
    plan = planned(client, asked)
    lay = plan["lay"]
    one, two = lay["weaves"]
    assert one["choice"] == "across" and one["line"] == "" and one["refused"] is None
    assert two["choice"] == "same" and two["lays"] and two["line"]
    image = lay["images"][0]
    assert image["choice"] == "same" and image["kind"] == "repeat" and image["refused"] is None
    # Weave 1 runs across the wall, so every tile is different: each keeps
    # its own file, which holds its place on the wall.
    assert all(group["count"] == 1 for group in lay["groups"])
    assert len(lay["groups"]) == len(plan["tiles"]) == 6
    for handed in (tile["wall_lay"] for tile in lay["tiles"].values()):
        assert handed["note"] == "wall"
        assert handed["weaves"] == ["across", "same"] and handed["images"] == ["same"]

    status, folder = saved(client, tmp_path, asked)
    assert [group["count"] for group in status["groups"]] == [1] * 6
    group = status["groups"][4]
    name = group["tiles"][0]
    theirs = mesh_mode_prints(
        client,
        group["file"],
        (folder / group["file"]).read_bytes(),
        pattern,
        wall_lay=lay["tiles"][name]["wall_lay"],
    )
    assert theirs == (folder / group["print_file"]).read_bytes()


def across_only(asked: dict[str, Any]) -> dict[str, Any]:
    """A wall with every Weave and Image laid across it: no choice sent."""

    asked = copy.deepcopy(asked)
    asked["job"].pop("weave_lays", None)
    asked["job"].pop("image_lays", None)
    return asked


def tile_handed(
    client: TestClient, asked: dict[str, Any], plan: dict[str, Any], name: str
) -> tuple[bytes, dict[str, Any] | None]:
    """A tile's own file, as Open in Mesh Mode asks for it, and what came
    with it for Mesh Mode on a wall laid all across it."""

    tile = next(tile for tile in plan["tiles"] if tile["name"] == name)
    answer = client.post(
        TILE, json={**asked, "row": tile["row"], "column": tile["column"], "file_type": "obj"}
    )
    assert answer.status_code == 200, answer.text
    sent = answer.headers.get("x-clayline-wall-lay")
    return answer.content, None if sent is None else json.loads(sent)


# A wall of six tiles, every Weave laid across it.
ACROSS = across_only(wall(240, 100, 3, 2))


def test_an_across_tile_is_handed_the_steps_and_a_choice_made_there_is_its_own(
    client: TestClient, tmp_path: Path
) -> None:
    """On a wall laid all across it, Open in Mesh Mode is handed the wall's
    steps with the tile, so Mesh Mode shows each choice (requested
    2026-12-09).  Handed so, the tile prints as before; laid the same on
    every tile there, it comes back as that tile's own and the save prints
    it as Mesh Mode did, every other tile's files as before."""

    pattern = two_weaves()
    asked = {**ACROSS, "pattern": pattern}
    plan = planned(client, asked)
    # Planned as before: nothing laid tile by tile.
    assert "lay" not in plan
    names = plan["names"]
    picked = names[1][1]
    body, handed = tile_handed(client, asked, plan, picked)
    assert handed is not None
    assert handed["weaves"] == ["across", "across"] and handed["images"] == []
    assert handed["note"] == "wall" and handed["across"] > 0 and handed["up"] > 0
    # The tile's place, whole steps from its cell.
    tile = next(tile for tile in plan["tiles"] if tile["name"] == picked)
    assert handed["moved"] == pytest.approx(
        [tile["column"] * handed["across"], tile["row"] * handed["up"]]
    )
    # A wall with nothing laid hands nothing over.
    assert tile_handed(client, ACROSS, planned(client, ACROSS), picked)[1] is None

    status, folder = saved(client, tmp_path / "across", asked)
    assert "groups" not in status
    stem = plan["stem"]
    assert (folder / f"{stem}-{picked}.obj").read_bytes() == body
    printed = (folder / f"{stem}-{picked}.gcode").read_bytes()
    # Handed the steps, Mesh Mode prints the save's print file, as without them.
    assert mesh_mode_prints(client, f"{stem}-{picked}.obj", body, pattern) == printed
    assert (
        mesh_mode_prints(client, f"{stem}-{picked}.obj", body, pattern, wall_lay=handed) == printed
    )

    # Weave 1 the same on every tile, for this tile alone in Mesh Mode.
    alone = {**handed, "weaves": ["same", "across"]}
    theirs = mesh_mode_prints(client, f"{stem}-{picked}.obj", body, pattern, wall_lay=alone)
    assert moves(theirs) != moves(printed)
    # Back on the wall it is that tile's own choice; the save prints it as
    # Mesh Mode did, and every other tile as before.
    own = copy.deepcopy(asked)
    own["job"]["tile_settings"] = {picked: {"weaves": [{"lay": "same"}]}}
    own_plan = planned(client, own)
    assert own_plan["lay"]["tiles"][picked]["wall_lay"] == alone
    own_status, own_folder = saved(client, tmp_path / "own", own)
    assert all(group["count"] == 1 for group in own_status["groups"])
    assert (own_folder / f"{stem}-{picked}.gcode").read_bytes() == theirs
    for row in names:
        for name in row:
            for ending in ("obj", "gcode"):
                if name == picked and ending == "gcode":
                    continue
                path = f"{stem}-{name}.{ending}"
                assert (own_folder / path).read_bytes() == (folder / path).read_bytes(), path


def test_a_lone_weave_made_the_same_in_mesh_mode_saves_as_mesh_mode_printed_it(
    client: TestClient, tmp_path: Path
) -> None:
    """With one Weave, a tile given the same on every tile in Mesh Mode
    comes back with all it lays the same, so the save draws its file in its
    pattern cell: what it prints is what Mesh Mode showed from the file it
    was opened with."""

    pattern = two_weaves()
    del pattern["extra_weaves"]
    asked = {**ACROSS, "pattern": pattern}
    plan = planned(client, asked)
    stem = plan["stem"]
    picked = plan["names"][1][2]
    body, handed = tile_handed(client, asked, plan, picked)
    assert handed is not None and handed["weaves"] == ["across"]
    alone = {**handed, "weaves": ["same"]}
    theirs = mesh_mode_prints(client, f"{stem}-{picked}.obj", body, pattern, wall_lay=alone)

    own = copy.deepcopy(asked)
    own["job"]["tile_settings"] = {picked: {"weaves": [{"lay": "same"}]}}
    own_plan = planned(client, own)
    lay = own_plan["lay"]["tiles"][picked]["wall_lay"]
    # All it lays is the same on every tile now: its file holds its cell.
    assert lay["note"] == "cell" and lay["weaves"] == ["same"]
    status, folder = saved(client, tmp_path, own)
    group = next(group for group in status["groups"] if picked in group["tiles"])
    assert moves((folder / group["print_file"]).read_bytes()) == moves(theirs)


def test_a_shaped_across_tile_handed_the_steps_prints_as_before(client: TestClient) -> None:
    pattern = two_weaves(1.0)
    asked = {**across_only(wall(400, 240, 4, 4, shape="brick")), "pattern": pattern}
    plan = planned(client, asked)
    whole = next(tile["name"] for tile in plan["tiles"] if not tile.get("part"))
    body, handed = tile_handed(client, asked, plan, whole)
    assert handed is not None and handed["shift"] != 0 and handed["note"] == "wall"
    before = mesh_mode_prints(client, f"{whole}.obj", body, pattern)
    assert mesh_mode_prints(client, f"{whole}.obj", body, pattern, wall_lay=handed) == before


# Skip layers on Weave 1: three plain, then two laid and two plain.
SKIPPING = {
    "layer_skip_enabled": True,
    "layer_skip_start": 3,
    "layer_skip_on": 2,
    "layer_skip_off": 2,
}


def skipping_weaves() -> dict[str, Any]:
    pattern = two_weaves()
    pattern["settings"].update(SKIPPING)
    return pattern


def test_skip_layers_along_the_wall_give_every_tile_of_the_same_its_own_file(
    client: TestClient,
) -> None:
    """The same on every tile with Skip layers and fades counted along the
    wall (requested 2026-12-10): the bands differ from tile to tile, so no
    two tiles share a print file, and the words under the choice say so."""

    on_each = planned(client, {**SMALL, "pattern": skipping_weaves()})
    assert on_each["lay"]["files"] == "18 tiles from 1 print file"
    assert (
        "The fades and Skip layers start again on every tile."
        in (on_each["lay"]["weaves"][0]["title"])
    )
    assert on_each["lay"]["weaves"][0]["along"] is False

    along = copy.deepcopy(SMALL)
    along["job"]["weave_skips"] = ["wall"]
    plan = planned(client, {**along, "pattern": skipping_weaves()})
    names = [name for row in plan["names"] for name in row]
    assert plan["lay"]["files"] == "18 print files: 18 for one tile each"
    assert [group["count"] for group in plan["lay"]["groups"]] == [1] * 18
    weave_1, weave_2 = plan["lay"]["weaves"]
    assert weave_1["along"] is True and weave_2["along"] is False
    assert "every tile comes out different and has its own print file" in weave_1["title"]
    # Each tile's note holds its place on the wall, and Mesh Mode is handed
    # how each one counts.
    for name in names:
        handed = plan["lay"]["tiles"][name]["wall_lay"]
        assert handed["note"] == "wall"
        assert handed["skips"] == {"weaves": ["wall", "tile"], "images": []}

    # A choice left over on a Weave without Skip layers or a fade counts
    # nothing: the tiles share their file as before.
    plain = planned(client, {**along, "pattern": two_weaves()})
    assert plain["lay"]["files"] == "18 tiles from 1 print file"
    assert plain["lay"]["weaves"][0]["along"] is False


def test_a_tile_counted_along_the_wall_prints_in_mesh_mode_as_the_save_prints_it(
    client: TestClient, tmp_path: Path
) -> None:
    """On a wall laid all across it with Skip layers counted along the wall
    (requested 2026-12-10), Open in Mesh Mode hands the tile how each Weave
    counts, and Mesh Mode prints the save's print file; left without it, the
    tile would count its own layers."""

    pattern = skipping_weaves()
    asked = copy.deepcopy(ACROSS)
    asked["job"]["weave_skips"] = ["wall", "tile"]
    asked["pattern"] = pattern
    plan = planned(client, asked)
    picked = plan["names"][0][1]
    body, handed = tile_handed(client, asked, plan, picked)
    assert handed is not None and handed["note"] == "wall"
    assert handed["weaves"] == ["across", "across"]
    assert handed["skips"] == {"weaves": ["wall", "tile"], "images": []}
    _status, folder = saved(client, tmp_path, asked)
    stem = plan["stem"]
    assert (folder / f"{stem}-{picked}.obj").read_bytes() == body
    printed = (folder / f"{stem}-{picked}.gcode").read_bytes()
    theirs = mesh_mode_prints(client, f"{stem}-{picked}.obj", body, pattern, wall_lay=handed)
    assert moves(theirs) == moves(printed)
    own_count = {key: value for key, value in handed.items() if key != "skips"}
    alone = mesh_mode_prints(client, f"{stem}-{picked}.obj", body, pattern, wall_lay=own_count)
    assert moves(alone) != moves(printed)


def test_a_smooth_wall_hands_no_steps(client: TestClient) -> None:
    asked = across_only(SMALL)
    asked["job"].update(tile_sizes="smooth", grow_point=[180, 75, 120])
    asked["pattern"] = two_weaves()
    plan = planned(client, asked)
    name = plan["tiles"][0]["name"] if plan["tiles"] else plan["names"][0][0]
    assert tile_handed(client, asked, plan, name)[1] is None


@pytest.mark.parametrize("off", [False, True], ids=["both-on", "weave-1-off-next-door"])
def test_a_mixed_wall_meets_across_the_joints(off: bool) -> None:
    """What a tile carries, carried on over the joint, is what the next tile
    prints there: Weave 1 across the wall, a turned Weave 2 and a repeated
    Image the same on every tile.  With Weave 1 off on the next tile, the
    rest still meets there."""

    from clayline.wall_pattern import wall_field
    from clayline.webui.tessellations_work import Tessellations

    asked = copy.deepcopy({**MIXED, "pattern": mixed_pattern()})
    asked["pattern"]["settings"]["rotate_deg"] = 0.0
    asked["pattern"]["extra_weaves"][0]["settings"]["rotate_deg"] = 33.0
    work = Tessellations()
    probe = work._planned_laid(asked)[1]
    assert probe is not None
    tiles = {tile.name: tile for tile in relief_tiles.wall_tiles(probe)}
    first = probe.tile_name(0, 0)
    nexts = [probe.tile_name(0, 1), probe.tile_name(1, 0)]
    if off:
        asked["job"]["tile_settings"] = {name: {"weaves": [{"wave_on": False}]} for name in nexts}
    _relief, plan, problems, _pattern, _laid = work._planned_laid(asked)
    assert not problems and plan is not None and plan.laying is not None
    steps, laying = plan.lay, plan.laying
    layer = plan.job.layer_mm
    levels = (np.arange(30) + 0.5) * layer

    def read(laid: Any, by: str, left: float, bottom: float, rise: np.ndarray) -> np.ndarray:
        du, dv = same_pattern.tile_shift(steps, *tiles[by].box[:2])
        return wall_field(
            laid,
            up=rise,
            surface=np.zeros((len(levels), 1, len(rise))),
            levels=levels,
            lefts=np.array([left]),
            bottom=bottom,
            layer_mm=layer,
            wall_w=plan.wall_w,
            wall_h=plan.wall_h,
            patterns=[laid],
            cell_size=(steps.across, steps.up),
            cell_lefts=np.array([left - du]),
            cell_bottoms=np.array([bottom - dv]),
        )[:, 0]

    carried = laying.of(first).pattern
    across, same = same_pattern.split_laid(carried)
    for name in nexts:
        left, bottom, _width, height = tiles[name].box
        rise = np.linspace(0.0, height, 21)
        printed = read(laying.of(name).pattern, name, left, bottom, rise)
        assert np.abs(printed).max() > 0.1
        if off:
            # Weave 1 is off there: what meets is the rest.
            assert np.abs(printed - read(same, first, left, bottom, rise)).max() < 1e-6
            assert np.abs(read(across, first, left, bottom, rise)).max() > 0.1
        else:
            assert np.abs(printed - read(carried, first, left, bottom, rise)).max() < 1e-6


# ------------------------------------------------------------- the page

PAGE = r"""
  click("#tessEmptyBlankButton");
  await settle(1000);
  click('input[name="tessDesign"][value="flat"]');
  type("#tessWallWidth", 360);
  type("#tessWallHeight", 150);
  type("#tessColumns", 6);
  type("#tessRows", 3);
  await settle(1000);
  const widthWords = () => $('[data-image-key="pattern_size_mm"]').closest("label")
    .querySelector("small").textContent;
  const job = () => jobs().at(-1);
  const sentKey = (key) => (key in job() ? job()[key] : null);
  const after = (selector) => {
    const picker = $(selector);
    const row = picker.parentNode.children;
    return (row[row.indexOf(picker) + 1] || {}).id || "";
  };
  const seen = () => ({
    lay: shown("#tessWeaveLay"),
    imageLay: shown("#tessImageLay"),
    under: after("#weaveStrip"),
    radios: $$('input[name="tessWeaveLay"]')
      .map((radio) => [radio.value, radio.checked, radio.disabled]),
    sent: sentKey("weave_lays"),
    images: sentKey("image_lays"),
    own: sentKey("tile_settings"),
    hint: shown("#tessWeaveLayHint") ? words("#tessWeaveLayHint") : "",
    title: $("#tessWeaveLayHint").getAttribute("title") || "",
    files: shown("#tessWeaveLayFiles") ? words("#tessWeaveLayFiles") : "",
    copy: words('section[data-section="weaves"] .section-copy'),
    filesCopy: words('section[data-section="files"] .section-copy'),
    row: $("#tessPatternRow").getAttribute("title"),
    wavelength: $("#weaveWavelengthField").getAttribute("title"),
    width: widthWords(),
    notes: $$(".tess-on-each-tile").map((note) => [note.parentNode.id || "", note.textContent]),
    names: $$("#tessWallGrid .tess-tile-name").map((name) => name.textContent),
    footnote: words("#tessSaveFootnote"),
    plan: wall.state().plan.lay,
    pattern: bodies(PLAN).at(-1).pattern || null,
  });
  const tileCard = () => ({
    group: shown("#tessTileGroup") ? words("#tessTileGroup") : "",
    terms: shown("#tessTileTerms")
      ? $$("#tessTileTermList label")
        .map((label) => [label.textContent, label.querySelector("input").checked])
      : null,
    own: shown("#tessTileOwn") ? words("#tessTileOwn") : "",
    back: shown("#tessTileWallSettings") ? words("#tessTileWallSettings") : "",
  });
  const meshRow = () => ({
    shown: shown("#weaveTileLay"),
    radios: $$('input[name="weaveTileLay"]').map((radio) => [radio.value, radio.checked]),
    images: shown("#weaveTileImageLay"),
    held: window.claylineWeaveMode.tileHeld(),
    wavelength: $("#weaveWavelength").value,
    notes: $$(".weave-on-this-tile").map((note) => [note.parentNode.id || "", note.textContent]),
  });
  // A blank wall starts with its Weaves and Images on.
  toggle("#tessPattern", false);
  await settle(1000);
  out.off = seen();
  await weave(2);
  toggle("#tessPattern", true);
  await settle(1000);
  out.across = seen();
  click('input[name="tessWeaveLay"][value="same"]');
  await settle(1000);
  out.same = seen();
  // In inches, every length under the choice and beside the boxes is said in inches.
  click('[data-unit-choice="in"]');
  await settle(1000);
  out.inches = seen();
  click('[data-unit-choice="mm"]');
  await settle(1000);
  point("click", 25, 125);
  await settle(300);
  out.card = tileCard();
  // Weave 1 off for the picked tile alone: it has a print file of its own.
  toggle("#tessTileTermList input", false);
  await settle(1000);
  out.tileOff = { ...seen(), card: tileCard() };
  click("#tessTileWallSettings");
  await settle(1000);
  out.tileWall = { ...seen(), card: tileCard() };
  // Saved for real: the line counts files while it saves, then says how
  // the shared files are named, and the clay figures are the files' own.
  type("#tessFolder", CHOSEN);
  click("#tessSaveAllButton");
  await settle(0);
  out.saving = words("#tessSaveFootnote");
  await saved();
  out.saved = {
    words: words("#tessSaveFootnote"),
    clay: words("#tessClayReadout"),
    title: $("#tessClayReadout").title,
  };
  // Mesh Mode is handed where the tile lies and its own choices.
  const meshMode = window.claylineWeaveMode;
  const handed = [];
  window.claylineWeaveMode = {
    ...meshMode,
    openWallTile(file, facts) {
      handed.push({ name: facts.name, lay: facts.lay, own: facts.own });
      return meshMode.openWallTile(file, facts);
    },
  };
  click("#tessOpenTileButton");
  await settle(4000);
  window.claylineWeaveMode = meshMode;
  out.handed = handed;
  out.kept = page.S.tileLay.get(page.S.modelToken) || null;
  out.opened = meshRow();
  // Its path asks for the Weaves and Images laid as the tile's choices say,
  // and says beside each nudged box what it prints at on the tile.
  click("#weaveSettleButton");
  await settle(8000);
  out.modulated = bodies("/api/weave/modulate").map((body) => body.wall_lay || null);
  out.answered = meshRow();
  // Changed in Mesh Mode: a Wavelength of its own, laid across its wall.
  type("#weaveWavelength", 30);
  click('input[name="weaveTileLay"][value="across"]');
  await settle(300);
  out.changed = meshRow();
  // Saved while the tile's own are in the panels: the wall's are what is
  // kept and what the wall reads; the step is the tile's.
  const storedWavelength = () => JSON.parse(window.ClaylineStudioState.loadMode(
    window.ClaylineStudioState.settingsStorage(window), "weave",
  ).pattern_json).settings.wavelength;
  weaveMode.commitPending();
  await settle(300);
  out.heldSaved = {
    wall: window.claylineWeaveMode.wallPattern().pattern.settings.wavelength,
    stored: storedWavelength(),
    shown: page.patternObject().settings.wavelength,
  };
  const steps = weaveMode.historyState().length;
  click("#tessellationsModeButton");
  await settle(1000);
  out.cameBack = {
    ...seen(),
    card: tileCard(),
    meshPattern: window.claylineWeaveMode.wallPattern().pattern,
    held: window.claylineWeaveMode.tileHeld(),
  };
  // Back in Mesh Mode, the tile's own are there again, and neither swap
  // was a step.
  click("#weaveModeButton");
  await settle(300);
  out.again = meshRow();
  weaveMode.commitPending();
  await settle(300);
  out.steps = [steps, weaveMode.historyState().length];
  click("#tessellationsModeButton");
  await settle(1000);
  out.stillOwn = sentKey("tile_settings");
  // Opened again it comes with its own; one Undo takes it off the table,
  // and nothing goes back to the tile.
  click("#tessOpenTileButton");
  await settle(4000);
  out.reopened = meshRow();
  weaveMode.undo();
  await settle(4000);
  out.undone = {
    held: window.claylineWeaveMode.tileHeld(),
    wavelength: page.patternObject().settings.wavelength,
  };
  click("#tessellationsModeButton");
  await settle(1000);
  out.afterUndo = sentKey("tile_settings");
  click("#tessTileWallSettings");
  await settle(1000);
  out.wallAgain = { ...seen(), card: tileCard() };
  toggle("#tessPrintFiles", false);
  await settle(1000);
  out.plain = { ...seen(), group: words("#tessTileGroup") };
  toggle("#tessPrintFiles", true);
  click('input[name="tessTileSizes"][value="smooth"]');
  await settle(1000);
  out.smooth = seen();
  click('input[name="tessTileSizes"][value="same"]');
  await settle(1000);
  out.back = seen();
  // A second Weave has its own choice, across to start.
  click("#weaveAddWeave");
  await settle(1000);
  out.second = seen();
  click('input[name="tessWeaveLay"][value="across"]');
  await settle(1000);
  out.mixed = seen();
  click('[data-weave-tab="0"]');
  await settle(300);
  out.first = seen();
  click("#weaveRemoveWeave");
  await settle(300);
  click('[data-weave-tab="0"]');
  await settle(1000);
  click('input[name="tessWeaveLay"][value="across"]');
  await settle(1000);
  out.acrossAgain = seen();
  click('input[name="tessWeaveLay"][value="same"]');
  await settle(1000);
  click("#weaveModeButton");
  await settle(300);
  out.home = {
    wavelength: $("#weaveWavelengthField").getAttribute("title"),
    width: widthWords(),
    notes: $$(".tess-on-each-tile").length,
    choice: $("#tessWeaveLay").parentNode.id,
  };
"""


def on_each_tile(weave: dict[str, Any], *, inches: bool = False) -> list[list[str]]:
    """The notes the page puts beside the boxes whose numbers moved."""

    said = []
    if abs(weave["wavelength"] - weave["was"][0]) > 0.005:
        length = (
            f"{weave['wavelength'] / 25.4:,.2f} in"
            if inches
            else f"{round(weave['wavelength'], 1):g} mm"
        )
        said.append(["weaveWavelengthField", f"on each tile: {length}"])
    if abs(weave["rotate_deg"] - weave["was"][1]) > 0.05:
        said.append(["weaveWaveRotateField", f"on each tile: {round(weave['rotate_deg'], 1):g}°"])
    if abs(weave["twist"] - weave["was"][2]) > 0.0005:
        said.append(["weaveTwistField", f"on each tile: {round(weave['twist'], 3):g} cycles"])
    return said


def on_this_tile(weave: dict[str, Any]) -> list[list[str]]:
    """What Mesh Mode says beside each nudged box of a wall tile."""

    meets = "on this tile, fitted so the waves meet the next tile's."
    said = []
    if abs(weave["wavelength"] - weave["was"][0]) > 0.005:
        said.append(["weaveWavelengthField", f"Prints at {weave['wavelength']:.1f} mm {meets}"])
    if abs(weave["rotate_deg"] - weave["was"][1]) > 0.05:
        said.append(
            ["weaveWaveRotateField", f"Prints at {round(weave['rotate_deg'], 1):g}° {meets}"]
        )
    if abs(weave["twist"] - weave["was"][2]) > 0.0005:
        said.append(["weaveTwistField", f"Prints at {round(weave['twist'], 3):g} cycles {meets}"])
    return said


def test_the_page_offers_each_weave_its_own_choice_and_each_tile_its_own(
    tmp_path: Path,
) -> None:
    from test_tessellations_page import _WEAVE, _run

    out = _run(_WEAVE + PAGE, studio_controls=True, CHOSEN=str(tmp_path))
    off, across, same = out["off"], out["across"], out["same"]
    # Hidden while the Weaves and Images are off; under the Weave picker,
    # Across the wall to start; no Image, so no Image choice.
    assert not off["lay"] and off["sent"] is None and off["images"] is None
    assert across["lay"] and across["under"] == "tessWeaveLay" and not across["imageLay"]
    assert across["sent"] is None and across["images"] is None and across["own"] is None
    assert across["radios"] == [["across", True, False], ["same", False, False]]
    assert not across["hint"] and not across["files"] and not across["notes"]
    assert across["copy"] == off["copy"] and "A wall keeps it exactly" in across["wavelength"]

    # The same on every tile: asked for, said under the choice, its tooltip
    # the details, and the print files the save will write.
    lay = same["plan"]
    weave = next(w for w in lay["weaves"] if w["weave"] == 1)
    assert same["sent"] == ["same"] and same["images"] == [] and same["own"] is None
    assert lay["steps"] and weave["choice"] == "same" and not weave["refused"]
    assert same["hint"] == weave["line"] and same["title"] == weave["title"]
    assert same["files"] == "18 tiles from 1 print file" == lay["files"]
    assert same["footnote"] == (
        "18 tiles and 1 print file (print 18) into a new folder, with a picture of the wall "
        "and a sheet to print."
    )
    assert len(same["names"]) == 18 and all(name.endswith(" A") for name in same["names"])
    assert same["copy"] == "The same on every tile, meeting at the joints where they can."
    assert "nudged so the waves run on from one tile to the next" in same["wavelength"]
    # No Image is laid tile by tile, so the Image's words stay the wall's.
    assert same["width"] == across["width"]
    assert same["row"] != across["row"] and "the same on the face of every tile" in same["row"]
    assert same["filesCopy"] != across["filesCopy"]
    assert same["notes"] == on_each_tile(weave) and same["notes"]
    assert same["pattern"] == across["pattern"]

    def said_in_inches(words: str) -> str:
        return re.sub(
            r"(-?\d+(?:\.\d+)?) mm\b",
            lambda found: f"{float(found.group(1)) / 25.4:,.2f} in",
            words,
        )

    inches = out["inches"]
    assert inches["plan"] == lay
    assert " mm" in weave["line"] and " mm" in weave["title"]
    assert inches["hint"] == said_in_inches(weave["line"]) and " mm" not in inches["hint"]
    assert inches["title"] == said_in_inches(weave["title"]) and " mm" not in inches["title"]
    assert inches["files"] == same["files"]
    assert inches["notes"] == on_each_tile(weave, inches=True)

    # The card lists the wall's Weaves and Images, on for this tile.
    assert out["card"] == {
        "group": "Its print file A prints 18 tiles.",
        "terms": [["Weave 1", True]],
        "own": "",
        "back": "",
    }
    # Weave 1 off for this tile alone: its own settings, its own print file,
    # and the way back to the wall's.
    off_tile = out["tileOff"]
    (name,) = off_tile["own"]
    assert off_tile["own"] == {name: {"weaves": [{"wave_on": False}]}}
    assert off_tile["sent"] == ["same"] and off_tile["pattern"] == same["pattern"]
    assert off_tile["card"]["terms"] == [["Weave 1", False]]
    assert off_tile["card"]["own"] == "This tile has settings of its own."
    assert off_tile["card"]["back"] == "Use the wall's settings"
    assert off_tile["files"] == "2 print files: print 17, and 1 for one tile"
    assert off_tile["plan"]["tiles"][name]["own"]
    wall_back = out["tileWall"]
    assert wall_back["own"] is None and wall_back["files"] == same["files"]
    assert wall_back["card"] == out["card"]

    # Saved: one shared file.
    assert out["saving"] == "Saving 1 print file for 18 tiles…"
    saved_words = out["saved"]["words"]
    assert saved_words.startswith("Saved 18 tiles"), saved_words
    assert (
        "Tiles that are the same share one print file: the number after print in its name "
        "says how many to print." in saved_words
    )
    assert out["saved"]["clay"].endswith(", from the print files")
    assert len(list(tmp_path.rglob("*-A-print-18.gcode"))) == 1

    # Mesh Mode is handed where the tile lies on the wall and its choices,
    # and shows the Weave's choice for this tile in its own words.
    (handed,) = out["handed"]
    picked = handed["name"]
    assert "own" not in handed and handed["lay"] == lay["tiles"][picked]["wall_lay"]
    assert handed["lay"]["weaves"][0] == "same" and out["kept"] == handed["lay"]
    opened = out["opened"]
    assert opened["shown"] and not opened["images"]
    assert opened["radios"] == [["across", False], ["same", True]]
    assert opened["held"]["name"] == picked
    assert out["modulated"] and all(sent == handed["lay"] for sent in out["modulated"])
    # Beside each nudged box, what it prints at on this tile.
    assert out["answered"]["notes"] == on_this_tile(weave) and out["answered"]["notes"]

    # Changed there: the notes go with the choice, and back on the wall the
    # tile has its own Wavelength and choice; Mesh Mode has the wall's again.
    assert out["changed"]["radios"] == [["across", True], ["same", False]]
    assert out["changed"]["notes"] == []
    back = out["cameBack"]
    # A Wavelength typed in no longer follows the nozzle, on this tile alone.
    assert back["own"] == {
        picked: {
            "weaves": [{"wavelength": 30, "wavelength_follows_nozzle": False, "lay": "across"}]
        }
    }
    assert back["held"] is None and back["pattern"] == same["pattern"]
    wall_wavelength = same["pattern"]["settings"]["wavelength"]
    assert back["meshPattern"]["settings"]["wavelength"] == wall_wavelength
    assert back["card"]["own"] == "This tile has settings of its own."
    assert back["files"] == "2 print files: print 17, and 1 for one tile"
    # In Mesh Mode again, the tile's own are there, and nothing changed.
    again = out["again"]
    assert again["wavelength"] == "30" and again["radios"] == [["across", True], ["same", False]]
    assert out["stillOwn"] == back["own"]
    # While held: kept and read as the wall's, shown as the tile's; neither
    # swap is a step.
    assert out["heldSaved"] == {"wall": wall_wavelength, "stored": wall_wavelength, "shown": 30}
    assert out["steps"][0] == out["steps"][1]
    # Opened again with its own; Undo takes it off the table and the tile
    # keeps its own.  The step Undo lands on is the same tile's from before,
    # which is held again with its own settings, as the wall keeps them, so a
    # change made there is for it alone (found 2026-12-09: it was left with
    # the wall's in the panels, not held, and a change went to every tile).
    reopened = out["reopened"]
    assert reopened["wavelength"] == "30" and reopened["held"]["name"] == picked
    assert reopened["radios"] == [["across", True], ["same", False]]
    assert out["undone"] == {
        "held": {"name": picked, "lays": {"weaves": ["across"], "images": []}},
        "wavelength": 30,
    }
    assert out["afterUndo"] == back["own"]
    assert out["wallAgain"]["own"] is None and out["wallAgain"]["files"] == same["files"]

    # With Print files off, the files are the tiles' own.
    plain = out["plain"]
    assert plain["files"] == "18 tiles from 1 file"
    assert plain["footnote"].startswith("1 file for 18 tiles (print 18) into a new folder")
    assert plain["group"] == "Its file A is shared by 18 tiles."

    # Smoothly greys it with the reason, and asks for no choice.
    smooth = out["smooth"]
    assert smooth["radios"] == [["across", True, True], ["same", False, True]]
    assert smooth["hint"] == same_pattern.SMOOTH_LINE and smooth["sent"] is None
    assert not any(name.endswith(" A") for name in smooth["names"])
    assert out["back"]["sent"] == ["same"] and out["back"]["radios"][1] == ["same", True, False]

    # A second Weave has its own choice: across to start, the first one's kept.
    second, mixed, first = out["second"], out["mixed"], out["first"]
    assert second["radios"][0] == ["across", True, False] and second["sent"] == ["same"]
    assert mixed["sent"] == ["same", "across"] and mixed["radios"][0] == ["across", True, False]
    assert first["radios"][1] == ["same", True, False]

    again = out["acrossAgain"]
    assert again["sent"] is None and again["copy"] == across["copy"]
    assert again["wavelength"] == across["wavelength"] and again["width"] == across["width"]
    assert again["row"] == across["row"] and not again["notes"] and not again["files"]
    assert again["filesCopy"] == across["filesCopy"]
    assert not any(name.endswith(" A") for name in again["names"])
    # Mesh Mode has its own words back, and the wall's choice went home.
    home = out["home"]
    assert home["notes"] == 0 and home["choice"] == "tessTermLayHome"
    assert "nudged" not in home["wavelength"] and "A wall keeps it" not in home["wavelength"]


SKIP_PAGE = r"""
  const blobs = [];
  URL.createObjectURL = (blob) => { blobs.push(blob); return "blob:wall/" + blobs.length; };
  URL.revokeObjectURL = () => {};
  click("#tessEmptyBlankButton");
  await settle(1000);
  click('input[name="tessDesign"][value="flat"]');
  type("#tessWallWidth", 360);
  type("#tessWallHeight", 150);
  type("#tessColumns", 6);
  type("#tessRows", 3);
  await settle(1000);
  const job = () => jobs().at(-1);
  const sentKey = (key) => (key in job() ? job()[key] : null);
  const seen = () => ({
    skip: shown("#tessWeaveSkip"),
    inside: $("#tessWeaveSkip").parentNode.id,
    radios: $$('input[name="tessWeaveSkip"]')
      .map((radio) => [radio.value, radio.checked, radio.disabled]),
    sent: sentKey("weave_skips"),
    images: sentKey("image_skips"),
    hint: shown("#tessWeaveSkipHint") ? words("#tessWeaveSkipHint") : "",
    title: $("#tessWeaveSkipControl").getAttribute("title"),
    label: words("#tessWeaveSkipLabel"),
    row: $("#tessPatternRow").getAttribute("title"),
    along: ((wall.state().plan || {}).lay || { weaves: [] }).weaves.map((one) => one.along),
    files: shown("#tessWeaveLayFiles") ? words("#tessWeaveLayFiles") : "",
    vase: wall.state().job.vase,
  });
  await weave(2);
  out.plain = seen();
  toggle("#weaveLayerSkipEnabled", true);
  await settle(1000);
  out.skipping = seen();
  click('input[name="tessWeaveSkip"][value="wall"]');
  await settle(1000);
  out.along = seen();
  // Kept in the wall file as chosen.
  if (!wall.saveProject()) throw new Error("Save project kept nothing");
  for (let wait = 0; wait < 200 && !blobs.length; wait += 1) await settle(100);
  out.file = Buffer.from(await blobs.at(-1).arrayBuffer()).toString("base64");
  click('input[name="tessWeaveLay"][value="same"]');
  await settle(1000);
  out.sameAlong = seen();
  click('input[name="tessTileSizes"][value="smooth"]');
  await settle(1000);
  out.smooth = seen();
  click('input[name="tessTileSizes"][value="same"]');
  await settle(1000);
  out.back = seen();
  toggle("#weaveZBlend", true);
  await settle(1000);
  out.vase = seen();
  toggle("#weaveZBlend", false);
  await settle(1000);
  toggle("#weaveLayerSkipEnabled", false);
  await settle(1000);
  out.off = seen();
  toggle("#weaveLayerSkipEnabled", true);
  await settle(1000);
  out.again = seen();
"""


def test_the_page_offers_skip_layers_along_the_wall_while_a_weave_skips_layers(
    tmp_path: Path,
) -> None:
    """Skip layers and fades, Along the wall or On each tile (requested
    2026-12-10): under the Weave's choice only while it has Skip layers or a
    fade on, On each tile to start, asked for and kept in the wall file once
    chosen, greyed under Smoothly and in Vase mode with the reason, and never
    asked for while nothing counts layers."""

    import zipfile

    from test_tessellations_page import _WEAVE, _run

    out = _run(_WEAVE + SKIP_PAGE, studio_controls=True, CHOSEN=str(tmp_path))
    plain, skipping, along = out["plain"], out["skipping"], out["along"]
    assert not plain["skip"] and plain["sent"] is None
    assert "or along the whole wall where you choose" in plain["row"]
    assert skipping["skip"] and skipping["inside"] == "tessWeaveLay"
    assert skipping["label"] == "Skip layers and fades"
    assert skipping["radios"] == [["wall", False, False], ["tile", True, False]]
    assert skipping["sent"] is None
    assert (
        "Along the wall counts this Weave's Skip layers and fades from the wall's edge"
        in (skipping["title"])
    )
    assert along["radios"] == [["wall", True, False], ["tile", False, False]]
    assert along["sent"] == ["wall"] and along["images"] == []
    assert along["along"][:1] == [True] and not along["hint"]
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(out["file"]))) as handle:
        kept = json.loads(handle.read("project.json"))["settings"]["job"]
    assert kept["weave_skips"] == ["wall"] and kept["image_skips"] == []

    same = out["sameAlong"]
    assert same["hint"] == "Every tile then comes out different, so each has its own print file."
    assert same["files"] == "18 print files: 18 for one tile each"
    # The rail's title, now a tile's, neither promises a shared print file
    # nor that the bands count on each tile (found 2026-12-10).
    assert "the same on the face of every tile" in same["row"]
    assert "or along the whole wall where you choose" in same["row"]
    assert "share one print file" not in same["row"]

    smooth = out["smooth"]
    assert smooth["radios"] == [["wall", False, True], ["tile", True, True]]
    assert smooth["hint"] == (
        "Smoothly makes every tile its own size, so Skip layers and fades count on each tile."
    )
    assert smooth["sent"] is None
    # Back from Smoothly, the choice is as it was left.
    assert out["back"]["radios"] == along["radios"] and out["back"]["sent"] == ["wall"]
    vase = out["vase"]
    assert vase["vase"] is True
    assert vase["radios"] == [["wall", False, True], ["tile", True, True]]
    assert (
        vase["hint"] == "Vase mode climbs in one line, so Skip layers and fades count on each tile."
    )
    assert vase["sent"] is None
    # Skip layers off: nothing shown and nothing asked; on again, the choice
    # is as it was left.
    off = out["off"]
    assert not off["skip"] and off["sent"] is None
    assert out["again"]["radios"] == along["radios"] and out["again"]["sent"] == ["wall"]


IMAGE_PAGE = r"""
  click("#tessEmptyBlankButton");
  await settle(1000);
  click('input[name="tessDesign"][value="flat"]');
  type("#tessWallWidth", 360);
  type("#tessWallHeight", 150);
  type("#tessColumns", 6);
  type("#tessRows", 3);
  await settle(1000);
  const job = () => jobs().at(-1);
  const sentKey = (key) => (key in job() ? job()[key] : null);
  const after = (selector) => {
    const picker = $(selector);
    const row = picker.parentNode.children;
    return (row[row.indexOf(picker) + 1] || {}).id || "";
  };
  const seen = () => ({
    lay: shown("#tessImageLay"),
    under: after("#weaveImageStrip"),
    radios: $$('input[name="tessImageLay"]').map((radio) => [radio.value, radio.checked]),
    weaves: sentKey("weave_lays"),
    images: sentKey("image_lays"),
    own: sentKey("tile_settings"),
    hint: shown("#tessImageLayHint") ? words("#tessImageLayHint") : "",
    plan: wall.state().plan.lay,
  });
  const terms = () => $$("#tessTileTermList label")
    .map((label) => [label.textContent, label.querySelector("input").checked]);
  await weave(2);
  click("#weaveAddImage");
  await settle(1000);
  out.across = seen();
  click('input[name="tessImageLay"][value="same"]');
  await settle(1000);
  out.same = seen();
  click('input[name="tessImageLay"][value="across"]');
  await settle(1000);
  out.acrossAgain = seen();
  // On an all-across wall, the Image off for one tile alone.
  point("click", 25, 125);
  await settle(300);
  out.terms = terms();
  toggle('#tessTileTermList input[data-term-kind="images"]', false);
  await settle(1000);
  out.off = { ...seen(), terms: terms() };
  // Mesh Mode is handed where it lies and its own, and shows the Image off.
  const meshMode = window.claylineWeaveMode;
  const handed = [];
  window.claylineWeaveMode = {
    ...meshMode,
    openWallTile(file, facts) {
      handed.push({ name: facts.name, lay: facts.lay, own: facts.own });
      return meshMode.openWallTile(file, facts);
    },
  };
  click("#tessOpenTileButton");
  await settle(4000);
  window.claylineWeaveMode = meshMode;
  out.handed = handed;
  out.mesh = {
    weaveRow: shown("#weaveTileLay"),
    imageRow: shown("#weaveTileImageLay"),
    radios: $$('input[name="weaveTileImageLay"]').map((radio) => [radio.value, radio.checked]),
    enabled: page.patternObject().images.map((image) => image.enabled !== false),
  };
  click("#weaveSettleButton");
  await settle(8000);
  out.modulated = bodies("/api/weave/modulate").map((body) => body.wall_lay || null);
  click("#tessellationsModeButton");
  await settle(1000);
  out.back = {
    own: sentKey("tile_settings"),
    enabled: window.claylineWeaveMode.wallPattern().pattern.images
      .map((image) => image.enabled !== false),
  };
  // The Image gone another way than its button: the tile's own for it goes too.
  page.S.images.splice(0, 1);
  wall.patternChanged();
  await settle(1000);
  out.gone = { own: sentKey("tile_settings"), images: sentKey("image_lays") };
"""


def test_each_image_has_its_own_choice_and_a_tile_can_switch_it_off() -> None:
    from test_tessellations_page import _WEAVE, _run

    out = _run(_WEAVE + IMAGE_PAGE, studio_controls=True)
    across, same = out["across"], out["same"]
    # Under the Image picker, across to start, and nothing asked.
    assert across["lay"] and across["under"] == "tessImageLay"
    assert across["radios"] == [["across", True], ["same", False]]
    assert across["images"] is None and across["weaves"] is None
    # The same on every tile: asked for, and said under the choice.
    image = same["plan"]["images"][0]
    assert same["images"] == ["same"] and same["weaves"] == []
    assert image["choice"] == "same" and same["hint"] == (image["refused"] or image["line"])
    assert out["acrossAgain"]["images"] is None
    # The card lists both, and the Image goes off for this tile alone.
    assert out["terms"] == [["Weave 1", True], ["Image 1", True]]
    off = out["off"]
    (name,) = off["own"]
    assert off["own"] == {name: {"images": [{"enabled": False}]}}
    assert off["terms"] == [["Weave 1", True], ["Image 1", False]]
    assert off["images"] is None and off["plan"]["steps"]
    # Mesh Mode: handed where it lies, the Image off, both choices across.
    (handed,) = out["handed"]
    assert handed["name"] == name and handed["own"] == off["own"][name]
    assert handed["lay"] == {
        **off["plan"]["tiles"][name]["wall_lay"],
        "weaves": ["across"],
        "images": ["across"],
    }
    mesh = out["mesh"]
    assert mesh["weaveRow"] and mesh["imageRow"]
    assert mesh["radios"] == [["across", True], ["same", False]]
    assert mesh["enabled"] == [False]
    assert out["modulated"] and all(sent == handed["lay"] for sent in out["modulated"])
    # Back on the wall: the tile keeps it off, and the wall has it on.
    assert out["back"] == {"own": off["own"], "enabled": [True]}
    assert out["gone"] == {"own": None, "images": None}


# A blank wall of six tiles across and three up, and what Mesh Mode shows of
# a wall tile: its choice row, the radios, whose Weaves are held, and each
# Weave's Amplitude and on or off in the panels.
WALL_PAGE = r"""
  click("#tessEmptyBlankButton");
  await settle(1000);
  click('input[name="tessDesign"][value="flat"]');
  type("#tessWallWidth", 360);
  type("#tessWallHeight", 150);
  type("#tessColumns", 6);
  type("#tessRows", 3);
  await settle(1000);
  const job = () => jobs().at(-1);
  const sentKey = (key) => (key in job() ? job()[key] : null);
  const weavesOf = (pattern) => [pattern, ...(pattern.extra_weaves || [])].map((one) => [
    one.settings.amplitude, one.settings.wave_on !== false,
  ]);
  const meshRow = () => ({
    shown: shown("#weaveTileLay"),
    radios: $$('input[name="weaveTileLay"]').map((radio) => [radio.value, radio.checked]),
    held: window.claylineWeaveMode.tileHeld(),
    weaves: weavesOf(page.patternObject()),
  });
  const tileCard = () => ({
    own: shown("#tessTileOwn") ? words("#tessTileOwn") : "",
    terms: $$("#tessTileTermList label")
      .map((label) => [label.textContent, label.querySelector("input").checked]),
  });
  const handed = [];
  const openTile = async () => {
    const meshMode = window.claylineWeaveMode;
    window.claylineWeaveMode = {
      ...meshMode,
      openWallTile(file, facts) {
        handed.push({ name: facts.name, lay: facts.lay || null, own: facts.own || null });
        return meshMode.openWallTile(file, facts);
      },
    };
    click("#tessOpenTileButton");
    await settle(4000);
    window.claylineWeaveMode = meshMode;
  };
"""

ACROSS_PAGE = r"""
  await weave(2);
  point("click", 25, 125);
  await settle(300);
  out.plan = wall.state().plan.lay;
  await openTile();
  out.handed = handed.slice();
  out.opened = meshRow();
  click("#weaveSettleButton");
  await settle(8000);
  out.across = bodies("/api/weave/modulate").map((body) => body.wall_lay || null);
  // Laid the same on every tile, for this tile alone.
  click('input[name="weaveTileLay"][value="same"]');
  await settle(300);
  click("#weaveSettleButton");
  await settle(8000);
  out.same = { row: meshRow(), sent: bodies("/api/weave/modulate").at(-1).wall_lay };
  click("#tessellationsModeButton");
  await settle(1000);
  out.back = { own: sentKey("tile_settings"), lays: sentKey("weave_lays"), card: tileCard() };
  click("#weaveModeButton");
  await settle(300);
  out.again = meshRow();
  click("#tessellationsModeButton");
  await settle(1000);
  click("#tessTileWallSettings");
  await settle(1000);
  out.cleared = { own: sentKey("tile_settings"), card: tileCard() };
"""


def test_mesh_mode_shows_the_choice_of_a_tile_of_a_wall_laid_all_across() -> None:
    from test_tessellations_page import _WEAVE, _run

    out = _run(_WEAVE + WALL_PAGE + ACROSS_PAGE, studio_controls=True)
    # The wall is planned as before: nothing laid tile by tile.
    assert out["plan"] is None
    # The tile came with the wall's steps, its choices across the wall.
    (handed,) = out["handed"]
    lay = handed["lay"]
    assert lay is not None and handed["own"] is None
    assert lay["weaves"] == ["across"] and lay["images"] == [] and lay["note"] == "wall"
    assert lay["across"] > 0 and lay["up"] > 0 and len(lay["moved"]) == 2
    opened = out["opened"]
    assert opened["shown"] and opened["radios"] == [["across", True], ["same", False]]
    assert opened["held"] == {"name": handed["name"], "lays": {"weaves": ["across"], "images": []}}
    assert out["across"] and all(sent == lay for sent in out["across"])
    # The same on every tile there: asked for this tile alone.
    same = out["same"]
    assert same["row"]["radios"] == [["across", False], ["same", True]]
    assert same["sent"] == {**lay, "weaves": ["same"]}
    # Back on the wall it is that tile's own; the wall's choice stays across.
    back = out["back"]
    assert back["own"] == {handed["name"]: {"weaves": [{"lay": "same"}]}}
    assert back["lays"] is None
    assert back["card"]["own"] == "This tile has settings of its own."
    # In Mesh Mode again it still shows the tile's own choice.
    again = out["again"]
    assert again["shown"] and again["radios"] == [["across", False], ["same", True]]
    assert out["cleared"]["own"] is None and out["cleared"]["card"]["own"] == ""


UNDO_PAGE = r"""
  await weave(2);
  click("#weaveAddWeave");
  await settle(300);
  type("#weaveAmplitude", 1.2);
  await settle(1000);
  click("#weaveAddWeave");
  await settle(300);
  type("#weaveAmplitude", 0.8);
  await settle(1000);
  click('[data-weave-tab="0"]');
  await settle(300);
  click('input[name="tessWeaveLay"][value="same"]');
  await settle(1000);
  click('[data-weave-tab="2"]');
  await settle(300);
  click('input[name="tessWeaveLay"][value="same"]');
  await settle(1000);
  point("click", 25, 125);
  await settle(300);
  toggle('#tessTileTermList input[data-term-kind="weaves"][data-term-index="2"]', false);
  await settle(1000);
  const seen = () => ({
    lays: sentKey("weave_lays"),
    own: sentKey("tile_settings"),
    weaves: weavesOf(window.claylineWeaveMode.wallPattern().pattern),
  });
  weaveMode.commitPending();
  await settle(300);
  out.three = seen();
  // Weave 2 taken off on the wall: the choices and the tile's own follow.
  click('[data-weave-tab="1"]');
  await settle(300);
  click("#weaveRemoveWeave");
  await settle(300);
  weaveMode.commitPending();
  await settle(1000);
  out.removed = seen();
  // Undo in Mesh Mode brings it back with its choice; Redo takes it off
  // again; Undo once more.
  click("#weaveModeButton");
  await settle(300);
  const steps = weaveMode.historyState();
  weaveMode.undo();
  await settle(1000);
  weaveMode.commitPending();
  await settle(300);
  out.steps = [steps.length, weaveMode.historyState().length];
  click("#tessellationsModeButton");
  await settle(1000);
  out.undone = seen();
  click("#weaveModeButton");
  await settle(300);
  weaveMode.redo();
  await settle(1000);
  click("#tessellationsModeButton");
  await settle(1000);
  out.redone = seen();
  click("#weaveModeButton");
  await settle(300);
  weaveMode.undo();
  await settle(1000);
  click("#tessellationsModeButton");
  await settle(1000);
  out.undoneAgain = seen();

  // The tile opened in Mesh Mode, its own in the panels.
  point("click", 25, 125);
  await settle(300);
  await openTile();
  out.opened = meshRow();
  // A project saved now holds the wall's Weaves, not the tile's own.
  let project = null;
  const realCodec = window.ClaylineProjectFile;
  window.ClaylineProjectFile = {
    ...realCodec,
    write: async (asked) => {
      project = asked.settings;
      return new Blob(["project"]);
    },
  };
  await weaveMode.saveProject();
  await settle(300);
  window.ClaylineProjectFile = realCodec;
  out.project = project ? weavesOf(JSON.parse(project.pattern_json)) : null;
  out.wallHeld = weavesOf(window.claylineWeaveMode.wallPattern().pattern);
  // Weave 2 taken off here, then brought back by Undo: the wall has its own
  // again, and the tile its choices.
  click('[data-weave-tab="1"]');
  await settle(300);
  click("#weaveRemoveWeave");
  await settle(300);
  weaveMode.commitPending();
  await settle(1000);
  out.heldRemoved = {
    ...meshRow(),
    wall: weavesOf(window.claylineWeaveMode.wallPattern().pattern),
  };
  const heldSteps = weaveMode.historyState();
  weaveMode.undo();
  await settle(1000);
  weaveMode.commitPending();
  await settle(300);
  out.heldSteps = [heldSteps.length, weaveMode.historyState().length];
  out.heldUndone = {
    ...meshRow(),
    wall: weavesOf(window.claylineWeaveMode.wallPattern().pattern),
  };
  click("#tessellationsModeButton");
  await settle(1000);
  out.heldBack = seen();
"""


def test_undo_brings_a_weave_back_with_its_choice_and_each_tiles_own() -> None:
    from test_tessellations_page import _WEAVE, _run

    out = _run(_WEAVE + WALL_PAGE + UNDO_PAGE, studio_controls=True)
    three = out["three"]
    (name,) = three["own"]
    assert three["lays"] == ["same", "across", "same"]
    assert three["own"] == {name: {"weaves": [None, None, {"wave_on": False}]}}
    amplitudes = [weave[0] for weave in three["weaves"]]
    assert amplitudes[1:] == [1.2, 0.8] and all(on for _amp, on in three["weaves"])
    # Taken off: Weave 3 is Weave 2 now, and keeps its choice and its off.
    removed = out["removed"]
    assert removed["lays"] == ["same", "same"]
    assert removed["own"] == {name: {"weaves": [None, {"wave_on": False}]}}
    assert [weave[0] for weave in removed["weaves"]] == [amplitudes[0], 0.8]
    # Undo: back as it was, and no step of its own.
    assert out["undone"] == three
    assert out["steps"][0] == out["steps"][1]
    # Redo takes it off again, Undo brings it back.
    assert out["redone"] == removed
    assert out["undoneAgain"] == three

    # Opened in Mesh Mode: the tile's own in the panels, Weave 3 off; the
    # wall and a project saved now keep the wall's.
    opened = out["opened"]
    assert opened["held"]["name"] == name
    assert opened["held"]["lays"] == {"weaves": ["same", "across", "same"], "images": []}
    assert [on for _amp, on in opened["weaves"]] == [True, True, False]
    assert out["project"] == three["weaves"] == out["wallHeld"]
    # Taken off there, the wall and the tile's choices follow.
    held_removed = out["heldRemoved"]
    assert held_removed["held"]["lays"]["weaves"] == ["same", "same"]
    assert [weave[0] for weave in held_removed["wall"]] == [amplitudes[0], 0.8]
    # Undo there: the wall's own Weave 2 comes back to the wall, the tile's
    # choices come back, and no step of its own.
    held_undone = out["heldUndone"]
    assert held_undone["held"]["lays"]["weaves"] == ["same", "across", "same"]
    assert held_undone["wall"] == three["weaves"]
    assert [on for _amp, on in held_undone["weaves"]] == [True, True, False]
    assert out["heldSteps"][0] == out["heldSteps"][1]
    assert out["heldBack"] == three


IMAGE_UNDO_PAGE = r"""
  await weave(2);
  click("#weaveAddImage");
  await settle(1000);
  click('input[name="tessImageLay"][value="same"]');
  await settle(1000);
  point("click", 25, 125);
  await settle(300);
  toggle('#tessTileTermList input[data-term-kind="images"]', false);
  await settle(1000);
  const seen = () => ({
    lays: sentKey("image_lays"),
    own: sentKey("tile_settings"),
    images: (window.claylineWeaveMode.wallPattern().pattern.images || []).length,
  });
  weaveMode.commitPending();
  await settle(300);
  out.one = seen();
  click("#weaveRemoveImage");
  await settle(300);
  weaveMode.commitPending();
  await settle(1000);
  out.removed = seen();
  click("#weaveModeButton");
  await settle(300);
  weaveMode.undo();
  await settle(1000);
  click("#tessellationsModeButton");
  await settle(1000);
  out.undone = seen();
  click("#weaveModeButton");
  await settle(300);
  weaveMode.redo();
  await settle(1000);
  click("#tessellationsModeButton");
  await settle(1000);
  out.redone = seen();
"""


def test_undo_brings_an_image_back_with_its_choice_and_each_tiles_own() -> None:
    from test_tessellations_page import _WEAVE, _run

    out = _run(_WEAVE + WALL_PAGE + IMAGE_UNDO_PAGE, studio_controls=True)
    one = out["one"]
    (name,) = one["own"]
    assert one == {"lays": ["same"], "own": {name: {"images": [{"enabled": False}]}}, "images": 1}
    assert out["removed"] == {"lays": None, "own": None, "images": 0}
    assert out["undone"] == one
    assert out["redone"] == out["removed"]


PROJECT_PAGE = r"""
  await weave(2);
  point("click", 25, 125);
  await settle(300);
  await openTile();
  out.handed = handed.slice();
  // The tile's own Amplitude, given here alone.
  type("#weaveAmplitude", 1);
  await settle(1000);
  weaveMode.commitPending();
  await settle(300);
  out.changed = meshRow();
  // A project of its own, opened over the tile.
  let project = null;
  const realCodec = window.ClaylineProjectFile;
  window.ClaylineProjectFile = {
    ...realCodec,
    write: async (asked) => {
      project = asked;
      return new Blob(["project"]);
    },
  };
  await weaveMode.saveProject();
  await settle(300);
  window.ClaylineProjectFile = realCodec;
  const settings = { ...project.settings };
  const ownPattern = JSON.parse(settings.pattern_json);
  ownPattern.settings.amplitude = 3.3;
  settings.pattern_json = JSON.stringify(ownPattern);
  await weaveMode.openProject({ ...project, settings, state: { sliced: false } }, "pot.clayline");
  await settle(4000);
  out.project = {
    held: window.claylineWeaveMode.tileHeld(),
    shown: page.patternObject().settings.amplitude,
  };
  click("#tessellationsModeButton");
  await settle(1500);
  out.back = { own: sentKey("tile_settings"), card: tileCard() };
"""


def test_a_project_opened_over_a_tile_gives_the_tile_its_own_back_first() -> None:
    """A project is another model: the tile's own Weaves and Images go back
    to it on the wall before the project lands, as for any other model
    (requested 2026-12-09)."""

    from test_tessellations_page import _WEAVE, _run

    out = _run(_WEAVE + WALL_PAGE + PROJECT_PAGE, studio_controls=True)
    (handed,) = out["handed"]
    assert out["changed"]["weaves"] == [[1, True]]
    # The project's own Weaves are what Mesh Mode shows, and no tile is held.
    assert out["project"] == {"held": None, "shown": 3.3}
    # The tile kept the Amplitude it was given before the project came.
    assert out["back"]["own"] == {handed["name"]: {"weaves": [{"amplitude": 1}]}}
    assert out["back"]["card"]["own"] == "This tile has settings of its own."


@pytest.mark.parametrize(
    "more",
    [
        pytest.param({"shape": "triangle"}, id="triangles"),
        pytest.param({"stand_on": "bottom"}, id="bottom-edge"),
        pytest.param({"alternate": "tiles"}, id="alternate"),
    ],
)
def test_a_tile_made_the_same_in_mesh_mode_saves_as_it_printed_on_any_wall(
    client: TestClient, tmp_path: Path, more: dict[str, Any]
) -> None:
    """Where the wall's steps are no round number (triangles), on a tile
    standing on another edge, and where the edges alternate, a tile given the
    same on every tile in Mesh Mode prints in the save as Mesh Mode printed it
    from the file it was opened with: the whole steps it is handed are read
    from the places its files' notes hold (found 2026-12-09)."""

    pattern = two_weaves(1.0)
    del pattern["extra_weaves"]
    size = (400, 240, 4, 4) if more.get("shape") == "triangle" else (240, 100, 3, 2)
    asked = {**across_only(wall(*size, **more)), "pattern": pattern}
    plan = planned(client, asked)
    stem = plan["stem"]
    whole = [tile["name"] for tile in plan["tiles"] if not tile.get("part")] or [
        name for row in plan["names"] for name in row
    ]
    picked = whole[len(whole) // 2]
    body, handed = tile_handed(client, asked, plan, picked)
    assert handed is not None
    alone = {**handed, "weaves": ["same"]}
    theirs = mesh_mode_prints(client, f"{stem}-{picked}.obj", body, pattern, wall_lay=alone)
    own = copy.deepcopy(asked)
    own["job"]["tile_settings"] = {picked: {"weaves": [{"lay": "same"}]}}
    own_plan = planned(client, own)
    assert own_plan["lay"]["tiles"][picked]["wall_lay"]["note"] == "cell"
    status, folder = saved(client, tmp_path, own)
    group = next(group for group in status["groups"] if picked in group["tiles"])
    assert moves((folder / group["print_file"]).read_bytes()) == moves(theirs)


def test_an_image_whose_copies_cannot_land_on_the_rows_says_what_brings_it_back() -> None:
    """Rows set along by a part of a tile no count of copies lands on: the
    Image runs across the wall, and the words beside its choice say Place
    once brings it back, which it does."""

    from dataclasses import replace

    from clayline.webui.weave_payload import resolve_pattern

    steps = same_pattern.Lattice(100.0, 37.1234, 50.0)
    image = resolve_pattern(
        {"pattern": with_image(placement="repeat", repeats=3, height_mm=20.0)}
    ).images[0]
    found, _effect = same_pattern._image(0, image, steps)
    assert found.kind == "stepped"
    line, _title, refused = same_pattern.image_words(found, "same", smooth=False)
    assert line == refused and line.endswith("Place once brings it back.")
    once, _effect = same_pattern._image(0, replace(image, placement="once"), steps)
    assert once.kind == "once" and once.lays
    assert same_pattern.image_words(once, "same", smooth=False)[2] is None


def test_a_wall_whose_only_own_is_a_weave_off_says_so_and_nothing_of_joints(
    client: TestClient, tmp_path: Path
) -> None:
    """A wall laid across with one tile's Weave switched off: the sheet says
    some tiles have settings of their own and a tile loaded by hand prints
    with the wall's settings, never that the Weaves may not meet at the
    joints (found 2026-12-09)."""

    pattern = two_weaves(1.0)
    del pattern["extra_weaves"]
    asked = {**across_only(SMALL), "pattern": pattern}
    plan = planned(client, asked)
    name = plan["names"][0][0]
    asked["job"]["tile_settings"] = {name: {"weaves": [{"wave_on": False}]}}
    status, folder = saved(client, tmp_path, asked, print_files=False)
    sheet = (folder / status["sheet"]).read_text(encoding="utf-8")
    assert "some tiles have settings of their own" in sheet
    assert "a tile loaded by hand prints with the wall's settings instead" in sheet
    assert "fitted tile by tile" not in sheet and "meet at the joints" not in sheet


# A wall of six tiles, Weave 1 the same on every tile and an Image placed once
# across the wall and wider than it is tall, so every tile differs and each
# has a print file named for its place.
EVERY_WAY_WALL = r"""
  click("#tessEmptyBlankButton");
  await settle(1000);
  click('input[name="tessDesign"][value="flat"]');
  type("#tessWallWidth", 240);
  type("#tessWallHeight", 100);
  type("#tessColumns", 3);
  type("#tessRows", 2);
  await settle(1000);
  await weave(2);
  click('input[name="tessWeaveLay"][value="same"]');
  await settle(1000);
  click("#weaveAddImage");
  await settle(1000);
  type('[data-image-key="placement"]', "once");
  await settle(300);
  type('[data-image-key="width_mm"]', 200);
  await settle(1500);
"""

# Picking a tile, opening it in Mesh Mode, changing its Amplitude there and
# coming back, and what the wall asks for after each way back.  Each tile is
# picked where it is drawn: the wall's grid stands in a box 300 across and 150
# up here, row 1 at the bottom; a wall with pieces or tiles left out has each
# picked at the middle of its outline.
EVERY_WAY_STEPS = r"""
  const PLACES = {
    r01c01: [25, 125], r01c02: [150, 125], r01c03: [275, 125],
    r02c01: [25, 50], r02c02: [150, 50], r02c03: [275, 50],
  };
  const pick = async (name) => {
    const plan = wall.state().plan;
    const tile = (plan.tiles || []).find((one) => one.name === name);
    if (tile) {
      const [wide, tall] = plan.facts.wall_fired;
      point("click", (tile.label_mm[0] / wide) * 300, (1 - tile.label_mm[1] / tall) * 150);
    } else {
      point("click", ...PLACES[name]);
    }
    await settle(300);
    const picked = wall.state().selected?.name;
    if (picked !== name) throw new Error(`picked ${picked} for ${name}`);
  };
  const openTile = async (name) => {
    await pick(name);
    click("#tessOpenTileButton");
    await settle(4000);
  };
  const amplitude = async (value) => {
    type("#weaveAmplitude", value);
    await settle(1000);
    weaveMode.commitPending();
    await settle(300);
  };
  const backToTheWall = async () => {
    click("#tessellationsModeButton");
    await settle(1500);
  };
  const shownNow = () => ({
    held: window.claylineWeaveMode.tileHeld(),
    amplitude: page.patternObject().settings.amplitude,
  });
  out.walls = [];
  const asked = (way) => {
    const plan = wall.state().plan;
    out.walls.push({
      way,
      request: JSON.parse(JSON.stringify(bodies(PLAN).at(-1))),
      groups: plan && plan.lay ? plan.lay.groups.map((group) => group.tiles) : null,
      // What Save all tiles asks of Mesh Mode for each print file now.
      prints: JSON.parse(JSON.stringify(
        window.claylineWeaveMode.wallTileRequests({ patterned: true }),
      )),
    });
  };
"""

EVERY_WAY_PAGE = (
    EVERY_WAY_WALL
    + EVERY_WAY_STEPS
    + r"""
  asked("as laid");

  // By the line at the top of Mesh Mode's rail.
  await openTile("r01c01");
  await amplitude(1);
  out.banner = shown("#weaveWallTileBanner");
  click("#weaveBackToWall");
  await settle(1500);
  asked("the banner");

  // By the mode tab.
  await openTile("r01c02");
  await amplitude(1);
  await backToTheWall();
  asked("the mode tab");

  // Another tile's file opened in Mesh Mode while one is there.
  await openTile("r01c03");
  await amplitude(1);
  const other = await server(TILE, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...bodies(PLAN).at(-1), row: 1, column: 0, file_type: "obj" }),
  });
  const input = $("#weaveFileInput");
  input.files = [new File([await other.blob()], "wall-r02c01.obj")];
  input.dispatchEvent(new Event("change", { bubbles: true }));
  await settle(4000);
  out.otherModel = shownNow();
  await backToTheWall();
  asked("another model");

  // Another tile opened from the wall and left as it came.
  await openTile("r02c01");
  click("#weaveBackToWall");
  await settle(1500);
  asked("another tile");

  // Changed, back on the wall, opened again: Undo takes it off the table.
  await openTile("r02c02");
  await amplitude(1);
  await backToTheWall();
  asked("the mode tab again");
  await openTile("r02c02");
  weaveMode.undo();
  await settle(4000);
  out.offTheTable = shownNow();
  await backToTheWall();
  asked("Undo off the table");

  // Undo and Redo on the tile while it is there.
  await openTile("r02c03");
  await amplitude(1);
  await amplitude(0.5);
  weaveMode.undo();
  await settle(2000);
  weaveMode.redo();
  await settle(2000);
  weaveMode.undo();
  await settle(2000);
  out.undoneHere = shownNow();
  await backToTheWall();
  asked("Undo on the tile");

  // Two changes on one tile, another tile opened, then Undo twice: the
  // older of the two changes is what the step had on screen.
  await openTile("r02c01");
  await amplitude(1.5);
  await amplitude(0.7);
  await backToTheWall();
  asked("two changes");
  await openTile("r01c02");
  weaveMode.undo();
  await settle(4000);
  weaveMode.undo();
  await settle(4000);
  out.undoneTwice = { ...shownNow(), banner: words("#weaveWallTileBannerText") };
  await backToTheWall();
  asked("Undo onto an older step");

  // Undo brings a tile back, then Redo the tile that was opened.
  await openTile("r01c02");
  weaveMode.undo();
  await settle(4000);
  out.undoneBack = shownNow();
  weaveMode.redo();
  await settle(4000);
  out.redone = shownNow();
  await backToTheWall();
  asked("Redo");

  // Undo brings back the tile Redo brought back, and it is changed there.
  await openTile("r01c01");
  weaveMode.undo();
  await settle(4000);
  out.broughtBack = shownNow();
  await amplitude(0.4);
  await backToTheWall();
  asked("changed after Undo");
"""
)


def test_a_tile_changed_in_mesh_mode_changes_that_tile_alone_by_every_way_back(
    client: TestClient, tmp_path: Path
) -> None:
    """A tile of a wall with a Weave laid the same on every tile and an Image
    across the wall, changed in Mesh Mode and brought back to the wall by the
    line at the top of the rail, the mode tab, another model, another tile
    and Mesh Mode's own Undo and Redo: every other tile's print file is the
    same to the byte, and the changed tile's is not (requested 2026-12-09: a
    change made in Mesh Mode is for that tile alone, never the rest of the
    wall).  Before 2026-12-09 an Undo onto an older step of a tile left the
    tile's own Amplitude in the panels with the tile no longer held, and the
    wall took it for every tile; a change made after such an Undo did too."""

    from test_tessellations_page import _WEAVE, _run

    out = _run(_WEAVE + EVERY_WAY_PAGE, studio_controls=True)
    walls = out["walls"]
    base = walls[0]
    names = ["r01c01", "r01c02", "r01c03", "r02c01", "r02c02", "r02c03"]
    # Every tile differs, so each has a print file of its own.
    assert base["groups"] == [[name] for name in names]
    assert base["request"]["job"]["weave_lays"] == ["same"]
    assert base["request"]["job"]["image_lays"] == []
    assert len(base["request"]["pattern"]["images"]) == 1

    def own(**amplitudes: float) -> dict[str, Any] | None:
        found = {name: {"weaves": [{"amplitude": value}]} for name, value in amplitudes.items()}
        return found or None

    # What each way back leaves as the tiles' own settings; the Weaves and
    # Images the wall asks for never change.
    wanted = [
        ("as laid", own()),
        ("the banner", own(r01c01=1)),
        ("the mode tab", own(r01c01=1, r01c02=1)),
        ("another model", own(r01c01=1, r01c02=1, r01c03=1)),
        ("another tile", own(r01c01=1, r01c02=1, r01c03=1)),
        ("the mode tab again", own(r01c01=1, r01c02=1, r01c03=1, r02c02=1)),
        ("Undo off the table", own(r01c01=1, r01c02=1, r01c03=1, r02c02=1)),
        ("Undo on the tile", own(r01c01=1, r01c02=1, r01c03=1, r02c02=1, r02c03=1)),
        ("two changes", own(r01c01=1, r01c02=1, r01c03=1, r02c02=1, r02c03=1, r02c01=0.7)),
        (
            "Undo onto an older step",
            own(r01c01=1, r01c02=1, r01c03=1, r02c02=1, r02c03=1, r02c01=1.5),
        ),
        ("Redo", own(r01c01=1, r01c02=1, r01c03=1, r02c02=1, r02c03=1, r02c01=1.5)),
        (
            "changed after Undo",
            own(r01c01=1, r01c02=0.4, r01c03=1, r02c02=1, r02c03=1, r02c01=1.5),
        ),
    ]
    assert [wall["way"] for wall in walls] == [way for way, _own in wanted]
    for wall, (way, tiles) in zip(walls, wanted, strict=True):
        request = wall["request"]
        assert request["pattern"] == base["request"]["pattern"], way
        job = {key: value for key, value in request["job"].items() if key != "tile_settings"}
        base_job = {k: v for k, v in base["request"]["job"].items() if k != "tile_settings"}
        assert job == base_job, way
        assert request["job"].get("tile_settings") == tiles, way

    # Mesh Mode on the way: a tile is held whenever it is on the table with
    # its own settings in the panels, and never once another model is there.
    assert out["banner"] is True
    assert out["otherModel"] == {"held": None, "amplitude": 2}
    held = {"weaves": ["same"], "images": ["across"]}
    assert out["offTheTable"] == {"held": {"name": "r02c02", "lays": held}, "amplitude": 1}
    assert out["undoneHere"] == {"held": {"name": "r02c03", "lays": held}, "amplitude": 1}
    # The first Undo brings the tile back held, as the wall keeps it; the
    # second takes it back to the older of its two changes, for it alone.
    assert out["undoneTwice"]["held"] == {"name": "r02c01", "lays": held}
    assert out["undoneTwice"]["amplitude"] == 1.5
    assert "Changes here are for this tile only." in out["undoneTwice"]["banner"]
    assert out["undoneBack"] == {"held": {"name": "r02c01", "lays": held}, "amplitude": 1.5}
    assert out["redone"] == {"held": {"name": "r01c02", "lays": held}, "amplitude": 1}
    assert out["broughtBack"] == {"held": {"name": "r01c02", "lays": held}, "amplitude": 1}

    # Saved, each way back: only the tile it changed prints differently.
    def print_files(wall: dict[str, Any], folder: Path) -> dict[str, bytes]:
        asked = {key: value for key, value in wall["request"].items() if key != "picture"}
        # Each print file as Save all tiles asks for it from the page.
        asked["print_files"] = wall["prints"]
        status, written = saved(client, folder, asked, print_files=False)
        assert [group["tiles"] for group in status["groups"]] == [[name] for name in names]
        return {
            group["tiles"][0]: (written / group["print_file"]).read_bytes()
            for group in status["groups"]
        }

    # Mesh Mode's own settings, which every print file is made with, are the
    # same whichever way it came back: a tile's own never stay in them.
    for wall in walls:
        assert wall["prints"] == base["prints"], wall["way"]
    before = print_files(base, tmp_path / "0")
    changed_by = {
        "the banner": "r01c01",
        "the mode tab": "r01c02",
        "another model": "r01c03",
        "the mode tab again": "r02c02",
        "Undo on the tile": "r02c03",
        "two changes": "r02c01",
        "Undo onto an older step": "r02c01",
        "changed after Undo": "r01c02",
    }
    for index, wall in enumerate(walls[1:], start=1):
        if wall["way"] not in changed_by:
            # Nothing changed: the wall asks for what it asked for before.
            assert wall["request"] == walls[index - 1]["request"], wall["way"]
            continue
        after = print_files(wall, tmp_path / str(index))
        moved = sorted(name for name in names if after[name] != before[name])
        assert moved == [changed_by[wall["way"]]], wall["way"]
        assert moves(after[moved[0]]) != moves(before[moved[0]]), wall["way"]
        before = after


# The same wall with a box cut through its bottom middle tile in the Outline
# view, leaving pieces of it, and its top right tile left out (requested
# 2026-12-08, plan section 13.6); then a tile, a piece, another model and
# Mesh Mode's own Undo, each as the potter does them.
OPENING_WAY_PAGE = (
    EVERY_WAY_WALL
    + r"""
  click("#tessOutlineTab");
  await settle(1000);
  const [W, H] = size();
  click(tool("box"));
  await drag(px([0.44 * W, 0.15 * H]), px([0.56 * W, 0.35 * H]));
  click("#tessWallTab");
  await settle(1000);
  point("click", 275, 50);
  await settle(300);
  click("#tessLeaveTileButton");
  await settle(1500);
  out.names = (wall.state().plan.tiles || []).map((tile) => tile.name);
  out.leftOut = (wall.state().plan.gaps || []).map((tile) => tile.name);
  out.openings = (wall.state().job.openings || []).length;
"""
    + EVERY_WAY_STEPS
    + r"""
  asked("as laid");
  const piece = out.names.find((name) => name.startsWith("r01c02-"));
  out.piece = piece;

  // By the line at the top of Mesh Mode's rail.
  await openTile("r01c01");
  await amplitude(1);
  click("#weaveBackToWall");
  await settle(1500);
  asked("the banner");

  // A piece the opening left, by the mode tab.
  await openTile(piece);
  await amplitude(1);
  out.pieceHeld = shownNow();
  await backToTheWall();
  asked("the mode tab");

  // Another tile's file opened in Mesh Mode while one is there.
  await openTile("r01c03");
  await amplitude(1);
  const other = await server(TILE, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...bodies(PLAN).at(-1), row: 1, column: 0, file_type: "obj" }),
  });
  const input = $("#weaveFileInput");
  input.files = [new File([await other.blob()], "wall-r02c01.obj")];
  input.dispatchEvent(new Event("change", { bubbles: true }));
  await settle(4000);
  out.otherModel = shownNow();
  await backToTheWall();
  asked("another model");

  // Two changes on a tile, then Mesh Mode's own Undo: the first stays.
  await openTile("r02c02");
  await amplitude(1.5);
  await amplitude(0.7);
  weaveMode.undo();
  await settle(2000);
  out.undoneHere = shownNow();
  await backToTheWall();
  asked("Undo on the tile");
"""
)


def test_a_tile_or_piece_changed_in_mesh_mode_on_a_wall_with_an_opening_changes_it_alone(
    client: TestClient, tmp_path: Path
) -> None:
    """On a wall with a box cut through one tile and another tile left out,
    a tile and a piece the opening left, changed in Mesh Mode and brought
    back by the line at the top of the rail, the mode tab, another model and
    Mesh Mode's own Undo: every other tile's and piece's print file is the
    same to the byte, the changed one's is not, and the tile left out never
    has one (requested 2026-12-09: a change made in Mesh Mode is for that tile
    alone, never the rest of the wall)."""

    from test_tessellations_outline_shapes import _SHAPES_PAGE
    from test_tessellations_outlines import _OUTLINE_PAGE
    from test_tessellations_page import _WEAVE, _run

    out = _run(_WEAVE + _OUTLINE_PAGE + _SHAPES_PAGE + OPENING_WAY_PAGE, studio_controls=True)
    names = out["names"]
    piece = out["piece"]
    assert out["openings"] == 1 and out["leftOut"] == ["r02c03"]
    assert piece and piece in names and "r01c02" in names and "r02c03" not in names
    walls = out["walls"]
    base = walls[0]
    assert sorted(base["groups"], key=lambda tiles: names.index(tiles[0])) == [
        [name] for name in names
    ]
    held = {"weaves": ["same"], "images": ["across"]}
    assert out["pieceHeld"] == {"held": {"name": piece, "lays": held}, "amplitude": 1}
    assert out["otherModel"] == {"held": None, "amplitude": 2}
    assert out["undoneHere"] == {"held": {"name": "r02c02", "lays": held}, "amplitude": 1.5}

    def own(amplitudes: dict[str, float]) -> dict[str, Any] | None:
        found = {name: {"weaves": [{"amplitude": value}]} for name, value in amplitudes.items()}
        return found or None

    wanted = [
        ("as laid", None),
        ("the banner", own({"r01c01": 1})),
        ("the mode tab", own({"r01c01": 1, piece: 1})),
        ("another model", own({"r01c01": 1, piece: 1, "r01c03": 1})),
        ("Undo on the tile", own({"r01c01": 1, piece: 1, "r01c03": 1, "r02c02": 1.5})),
    ]
    assert [wall["way"] for wall in walls] == [way for way, _own in wanted]
    for wall, (way, tiles) in zip(walls, wanted, strict=True):
        request = wall["request"]
        assert request["pattern"] == base["request"]["pattern"], way
        job = {key: value for key, value in request["job"].items() if key != "tile_settings"}
        base_job = {k: v for k, v in base["request"]["job"].items() if k != "tile_settings"}
        assert job == base_job, way
        assert request["job"].get("tile_settings") == tiles, way
        assert wall["prints"] == base["prints"], way

    def print_files(wall: dict[str, Any], folder: Path) -> dict[str, bytes]:
        asked = {key: value for key, value in wall["request"].items() if key != "picture"}
        asked["print_files"] = wall["prints"]
        status, written = saved(client, folder, asked, print_files=False)
        found = {
            group["tiles"][0]: (written / group["print_file"]).read_bytes()
            for group in status["groups"]
        }
        # One file for every tile and piece, none for the tile left out.
        assert sorted(found) == sorted(names)
        assert not [path for path in written.rglob("*r02c03*")]
        return found

    before = print_files(base, tmp_path / "0")
    changed_by = {
        "the banner": "r01c01",
        "the mode tab": piece,
        "another model": "r01c03",
        "Undo on the tile": "r02c02",
    }
    for index, wall in enumerate(walls[1:], start=1):
        after = print_files(wall, tmp_path / str(index))
        moved = sorted(name for name in names if after[name] != before[name])
        assert moved == [changed_by[wall["way"]]], wall["way"]
        assert moves(after[moved[0]]) != moves(before[moved[0]]), wall["way"]
        before = after


# The same wall with a second Weave, laid across the wall, and the Image the
# same on every tile; one tile's second Weave changed in Mesh Mode and another
# tile's Image switched off on its card.  Then the wall's Reset with its Undo
# and Redo, the wall's Reset with a tile on Mesh Mode's table, and Mesh Mode's
# own Reset on a tile held there with settings of its own.
RESET_PAGE = (
    EVERY_WAY_WALL
    + r"""
  click("#weaveAddWeave");
  await settle(1000);
  type("#weaveAmplitude", 1.2);
  await settle(1000);
  click('input[name="tessImageLay"][value="same"]');
  await settle(1000);
"""
    + EVERY_WAY_STEPS
    + r"""
  const panels = () => {
    const shown = page.patternObject();
    return {
      held: window.claylineWeaveMode.tileHeld(),
      weaves: [shown, ...(shown.extra_weaves || [])].map((one) => one.settings.amplitude),
      images: (shown.images || []).map((one) => one.enabled !== false),
    };
  };
  // What the wall file would keep of the wall as it stands, beside what the
  // wall asks for.
  const kept = async (way) => {
    let settings = null;
    const realCodec = window.ClaylineProjectFile;
    const realUrl = URL.createObjectURL;
    URL.createObjectURL = () => "blob:wall/1";
    window.ClaylineProjectFile = {
      ...realCodec,
      write: async (asked) => {
        settings = asked.settings;
        return new Blob(["wall"]);
      },
    };
    wall.saveProject();
    await settle(300);
    window.ClaylineProjectFile = realCodec;
    URL.createObjectURL = realUrl;
    asked(way);
    out.walls.at(-1).kept = {
      lays: [settings.job.weave_lays, settings.job.image_lays],
      own: settings.job.tile_settings,
      weaves: settings.weave.pattern_json,
      radios: ["tessWeaveLay", "tessImageLay"]
        .map((name) => $(`input[name="${name}"]:checked`)?.value ?? null),
    };
  };
  const meshMode = async () => {
    click("#weaveModeButton");
    await settle(2000);
  };

  await openTile("r01c01");
  await amplitude(0.6);
  click("#weaveBackToWall");
  await settle(1500);
  await pick("r02c02");
  toggle('#tessTileTermList input[data-term-kind="images"]', false);
  await settle(1000);
  await kept("as made");

  // The wall's Reset, then its Undo and Redo.
  click("#tessResetButton");
  await settle(2000);
  await kept("reset");
  wall.undo();
  await settle(2000);
  await kept("undone");
  wall.redo();
  await settle(2000);
  await kept("redone");
  wall.undo();
  await settle(2000);
  await kept("undone again");

  // The wall's Reset with a tile on Mesh Mode's table: back there it has
  // nothing of its own, and after the wall's Undo it has its own again.
  await openTile("r01c01");
  out.tableBefore = panels();
  await backToTheWall();
  click("#tessResetButton");
  await settle(2000);
  await kept("reset with a tile on the table");
  await meshMode();
  out.tableAfterReset = panels();
  await backToTheWall();
  await kept("back after Reset");
  wall.undo();
  await settle(2000);
  await kept("undone with a tile on the table");
  await meshMode();
  out.tableAfterUndo = panels();
  await backToTheWall();
  await kept("back after Undo");

  // Mesh Mode's own Reset on a tile held there with settings of its own,
  // then Mesh Mode's own Undo.
  await openTile("r01c02");
  await amplitude(0.3);
  click('input[name="weaveTileLay"][value="across"]');
  await settle(1000);
  out.ownChoice = panels();
  await backToTheWall();
  await kept("a tile of its own");
  await meshMode();
  click("#weaveResetButton");
  await settle(4000);
  out.meshReset = panels();
  await backToTheWall();
  await kept("Mesh Mode's Reset");
  await meshMode();
  weaveMode.undo();
  await settle(4000);
  out.meshResetUndone = panels();
  await backToTheWall();
  await kept("Mesh Mode's Reset undone");
"""
)


def test_reset_and_its_undo_take_every_tiles_own_and_every_choice_and_bring_them_back(
    client: TestClient, tmp_path: Path
) -> None:
    """The wall's Reset takes every tile's own settings and puts each Weave's
    and Image's choice back across the wall, and the wall's Undo brings them
    all back, with a tile on Mesh Mode's table too.  Mesh Mode's own Reset on
    a tile held there puts that tile back to the wall's Weaves and Images,
    its own choice too, and leaves the rest of the wall's Weaves and Images
    as they were: with the printer at its start, which Mesh Mode's Reset puts
    back as always, every other tile's print file stays the same to the byte
    (requested 2026-12-09: a change made in Mesh Mode is for that tile alone,
    never the rest of the wall).  Before 2026-12-10 Mesh
    Mode's Reset on a tile took the second Weave and the Image off every tile,
    with the Image's choice and every other tile's own settings for them."""

    from test_tessellations_page import _WEAVE, _run

    out = _run(_WEAVE + RESET_PAGE, studio_controls=True)
    walls = {wall["way"]: wall for wall in out["walls"]}
    made = walls["as made"]
    names = ["r01c01", "r01c02", "r01c03", "r02c01", "r02c02", "r02c03"]
    own = {
        "r01c01": {"weaves": [None, {"amplitude": 0.6}]},
        "r02c02": {"images": [{"enabled": False}]},
    }
    assert made["kept"]["own"] == own
    assert made["kept"]["lays"] == [["same"], ["same"]]
    assert made["groups"] == [[name] for name in names]

    def plain(way: str) -> dict[str, Any]:
        """What a wall file keeps and what the wall asks for, its radios aside."""

        wall = walls[way]
        kept = {key: value for key, value in wall["kept"].items() if key != "radios"}
        return {"kept": kept, "request": wall["request"], "prints": wall["prints"]}

    # Reset takes every tile's own and every choice, and the Weaves and
    # Images go back to where Mesh Mode starts them.
    reset = walls["reset"]["kept"]
    assert reset["own"] is None and reset["lays"] == [[], []]
    assert reset["radios"] == ["across", "across"]
    assert json.loads(reset["weaves"]).get("extra_weaves", []) == []
    assert json.loads(reset["weaves"]).get("images", []) == []
    for way in ("redone", "reset with a tile on the table", "back after Reset"):
        assert plain(way) == plain("reset"), way
    # Undo brings all of it back exactly, however often.
    for way in ("undone", "undone again", "undone with a tile on the table", "back after Undo"):
        assert plain(way) == plain("as made"), way
    # With a tile on Mesh Mode's table it shows nothing of its own after
    # Reset, and its own again after the wall's Undo.
    lays = {"weaves": ["same", "across"], "images": ["same"]}
    assert out["tableBefore"] == {
        "held": {"name": "r01c01", "lays": lays},
        "weaves": [2, 0.6],
        "images": [True],
    }
    after_reset = out["tableAfterReset"]
    assert after_reset["held"] == {
        "name": "r01c01",
        "lays": {"weaves": ["across"], "images": []},
    }
    assert len(after_reset["weaves"]) == 1 and after_reset["images"] == []
    assert out["tableAfterUndo"] == out["tableBefore"]

    # Mesh Mode's own Reset on a tile held with its own: the tile shows the
    # wall's Weaves and Images and keeps nothing of its own; the wall keeps
    # its second Weave, its Image, their choices and every other tile's own.
    of_its_own = walls["a tile of its own"]["kept"]["own"]
    # After the wall's Undo, Mesh Mode shows Weave 1: the change is to it,
    # with the tile's own choice for it.
    assert out["ownChoice"]["held"] == {
        "name": "r01c02",
        "lays": {"weaves": ["across", "across"], "images": ["same"]},
    }
    assert of_its_own == {**own, "r01c02": {"weaves": [{"amplitude": 0.3, "lay": "across"}]}}
    assert out["meshReset"] == {
        "held": {"name": "r01c02", "lays": lays},
        "weaves": [2, 1.2],
        "images": [True],
    }
    assert plain("Mesh Mode's Reset") == plain("as made")
    # Mesh Mode's own Undo gives the tile its own settings back; its own
    # choice, never an Undo step, stays the wall's.
    assert out["meshResetUndone"] == {
        "held": {"name": "r01c02", "lays": lays},
        "weaves": [0.3, 1.2],
        "images": [True],
    }
    undone = walls["Mesh Mode's Reset undone"]["kept"]
    assert undone["own"] == {**own, "r01c02": {"weaves": [{"amplitude": 0.3}]}}
    assert undone["lays"] == made["kept"]["lays"]
    assert undone["weaves"] == made["kept"]["weaves"]

    # Saved: Mesh Mode's Reset changes the tile it was made on alone.
    def print_files(way: str) -> dict[str, bytes]:
        wall = walls[way]
        asked = {key: value for key, value in wall["request"].items() if key != "picture"}
        asked["print_files"] = wall["prints"]
        status, written = saved(client, tmp_path / way.replace(" ", "-"), asked, print_files=False)
        assert [group["tiles"] for group in status["groups"]] == [[name] for name in names]
        return {
            group["tiles"][0]: (written / group["print_file"]).read_bytes()
            for group in status["groups"]
        }

    own_files = print_files("a tile of its own")
    reset_files = print_files("Mesh Mode's Reset")
    assert sorted(name for name in names if own_files[name] != reset_files[name]) == ["r01c02"]
    assert reset_files == print_files("as made")


# The same wall: the Gap changed on the wall, then a tile changed in Mesh Mode
# and brought back by the line at the top; the wall's Undo and Redo.  Then one
# tile's Weave switched off on its card, another tile changed in Mesh Mode,
# and the wall's Undo and Redo again.
WALL_UNDO_PAGE = (
    EVERY_WAY_WALL
    + EVERY_WAY_STEPS
    + r"""
  const stepped = async (way, step) => {
    step();
    await settle(2500);
    asked(way);
    out.walls.at(-1).job = JSON.parse(JSON.stringify(wall.state().job));
  };
  asked("as laid");
  type("#tessJoint", 5);
  await settle(1500);
  asked("the Gap");
  await openTile("r01c01");
  await amplitude(1);
  click("#weaveBackToWall");
  await settle(1500);
  asked("a tile changed");
  await stepped("the wall's Undo", () => wall.undo());
  await stepped("the wall's Redo", () => wall.redo());

  await pick("r02c02");
  toggle('#tessTileTermList input[data-term-kind="weaves"][data-term-index="0"]', false);
  await settle(1500);
  asked("a Weave off on a card");
  await openTile("r01c02");
  await amplitude(0.5);
  await backToTheWall();
  asked("another tile changed");
  await stepped("the card's Undo", () => wall.undo());
  await stepped("the card's Redo", () => wall.redo());

  // The tile whose Weave is off on its card, changed in Mesh Mode too.
  await openTile("r02c02");
  await amplitude(0.7);
  click("#weaveBackToWall");
  await settle(1500);
  asked("the same tile changed");
  await stepped("the same tile's Undo", () => wall.undo());
  await stepped("the same tile's Redo", () => wall.redo());

  // A second Weave the same on every tile, the Gap again, and the second
  // Weave taken off in Mesh Mode; then the wall's Undo.
  click("#weaveAddWeave");
  await settle(1000);
  click('input[name="tessWeaveLay"][value="same"]');
  await settle(1500);
  asked("a second Weave the same");
  type("#tessJoint", 4);
  await settle(1500);
  asked("the Gap again");
  await openTile("r01c03");
  click('[data-weave-tab="1"]');
  await settle(500);
  click("#weaveRemoveWeave");
  await settle(1500);
  click("#weaveBackToWall");
  await settle(1500);
  asked("a Weave taken off in Mesh Mode");
  await stepped("the Gap undone again", () => wall.undo());
"""
)


def test_the_walls_undo_of_an_earlier_change_keeps_each_tiles_own_made_in_mesh_mode() -> None:
    """A tile's own settings made in Mesh Mode come back to the wall as Mesh
    Mode's change, never a step on the wall, so the wall's Undo and Redo of a
    change made on the wall before it put back that change alone: the Gap,
    or another tile's Weave switched off on its card, goes back and forth,
    and every tile changed in Mesh Mode keeps its own (requested 2026-12-09:
    a change made in Mesh Mode is for that tile alone).  Before 2026-12-10
    the wall's Undo put the whole job back as the step had it, so the tile's
    own settings went, and Redo never brought them back."""

    from test_tessellations_page import _WEAVE, _run

    out = _run(_WEAVE + WALL_UNDO_PAGE, studio_controls=True)
    walls = {wall["way"]: wall for wall in out["walls"]}
    assert list(walls) == [
        "as laid",
        "the Gap",
        "a tile changed",
        "the wall's Undo",
        "the wall's Redo",
        "a Weave off on a card",
        "another tile changed",
        "the card's Undo",
        "the card's Redo",
        "the same tile changed",
        "the same tile's Undo",
        "the same tile's Redo",
        "a second Weave the same",
        "the Gap again",
        "a Weave taken off in Mesh Mode",
        "the Gap undone again",
    ]
    base = walls["as laid"]["request"]

    def asked_for(way: str) -> tuple[float, Any]:
        request = walls[way]["request"]
        assert request["pattern"] == base["pattern"], way
        rest = {k: v for k, v in request["job"].items() if k not in ("joint_mm", "tile_settings")}
        base_rest = {k: v for k, v in base["job"].items() if k not in ("joint_mm", "tile_settings")}
        assert rest == base_rest, way
        return request["job"]["joint_mm"], request["job"].get("tile_settings")

    first = {"r01c01": {"weaves": [{"amplitude": 1}]}}
    assert asked_for("as laid") == (3, None)
    assert asked_for("the Gap") == (5, None)
    assert asked_for("a tile changed") == (5, first)
    # The wall's Undo takes the Gap back alone; the tile keeps its own.
    assert asked_for("the wall's Undo") == (3, first)
    assert walls["the wall's Undo"]["job"]["tile_settings"] == first
    # Redo puts the Gap back, and the wall is as it was before the Undo.
    assert walls["the wall's Redo"]["request"] == walls["a tile changed"]["request"]
    assert walls["the wall's Redo"]["job"]["tile_settings"] == first

    off = {"r02c02": {"weaves": [{"wave_on": False}]}}
    second = {"r01c02": {"weaves": [{"amplitude": 0.5}]}}
    assert asked_for("a Weave off on a card") == (5, {**first, **off})
    assert asked_for("another tile changed") == (5, {**first, **off, **second})
    # The card's switch goes back and forth alone: the tiles changed in Mesh
    # Mode keep their own either way.
    assert asked_for("the card's Undo") == (5, {**first, **second})
    assert walls["the card's Redo"]["request"] == walls["another tile changed"]["request"]

    # The same tile, its Weave off on its card and its Amplitude changed in
    # Mesh Mode: the card's switch goes back and forth alone, field by field,
    # and the Amplitude stays.
    both = {"r02c02": {"weaves": [{"wave_on": False, "amplitude": 0.7}]}}
    assert asked_for("the same tile changed") == (5, {**first, **second, **both})
    amplitude = {"r02c02": {"weaves": [{"amplitude": 0.7}]}}
    assert asked_for("the same tile's Undo") == (5, {**first, **second, **amplitude})
    assert walls["the same tile's Redo"]["request"] == walls["the same tile changed"]["request"]

    # A Weave taken off in Mesh Mode takes its choice along, and the wall's
    # Undo of the Gap before it leaves that choice gone.
    assert walls["a second Weave the same"]["request"]["job"]["weave_lays"] == ["same", "same"]
    for way, gap in (("a Weave taken off in Mesh Mode", 4), ("the Gap undone again", 5)):
        request = walls[way]["request"]
        assert request["job"]["joint_mm"] == gap, way
        assert "extra_weaves" not in request["pattern"] or not request["pattern"]["extra_weaves"]
        assert request["job"]["weave_lays"] == ["same"], way
    assert walls["the Gap undone again"]["job"]["weave_lays"] == ["same"]


# The same wall: a tile opened in Mesh Mode is given a second Weave there,
# which is the wall's, and its own Amplitude on Weave 1; then Mesh Mode's own
# Reset, and its Undo.
RESET_ADDED_PAGE = (
    EVERY_WAY_WALL
    + EVERY_WAY_STEPS
    + r"""
  const panels = () => {
    const shown = page.patternObject();
    return {
      held: window.claylineWeaveMode.tileHeld()?.name ?? null,
      weaves: [shown, ...(shown.extra_weaves || [])].map((one) => one.settings.amplitude),
      images: (shown.images || []).length,
    };
  };
  asked("as laid");
  await openTile("r01c01");
  click("#weaveAddWeave");
  await settle(1000);
  await amplitude(1.2);
  click('[data-weave-tab="0"]');
  await settle(500);
  await amplitude(0.9);
  out.made = panels();
  click("#weaveResetButton");
  await settle(4000);
  out.reset = panels();
  click("#weaveBackToWall");
  await settle(1500);
  asked("Mesh Mode's Reset");
  click("#weaveModeButton");
  await settle(2000);
  weaveMode.undo();
  await settle(4000);
  out.undone = panels();
  await backToTheWall();
  asked("Mesh Mode's Undo");
"""
)


def test_mesh_modes_reset_on_a_tile_keeps_a_weave_added_there_on_the_wall(
    client: TestClient, tmp_path: Path
) -> None:
    """A Weave added in Mesh Mode while a wall tile is there is the wall's,
    on every tile.  Mesh Mode's Reset on that tile takes the tile's own
    settings alone and keeps the wall as it stands, that Weave included, and
    its Undo gives the tile its own again: only the tile's print file changes
    (requested 2026-12-09: a change made in Mesh Mode is for that tile alone,
    never the rest of the wall).  Before 2026-12-10 the Reset put back the
    wall as it was when the tile was opened, so the added Weave went from
    every tile."""

    from test_tessellations_page import _WEAVE, _run

    out = _run(_WEAVE + RESET_ADDED_PAGE, studio_controls=True)
    walls = {wall["way"]: wall for wall in out["walls"]}
    assert out["made"] == {"held": "r01c01", "weaves": [0.9, 1.2], "images": 1}
    assert out["reset"] == {"held": "r01c01", "weaves": [2, 1.2], "images": 1}
    assert out["undone"] == {"held": "r01c01", "weaves": [0.9, 1.2], "images": 1}

    def amplitudes(way: str) -> list[float]:
        pattern = walls[way]["request"]["pattern"]
        weaves = [pattern, *pattern.get("extra_weaves", [])]
        return [one["settings"]["amplitude"] for one in weaves]

    assert amplitudes("as laid") == [2]
    reset = walls["Mesh Mode's Reset"]["request"]
    undone = walls["Mesh Mode's Undo"]["request"]
    assert amplitudes("Mesh Mode's Reset") == amplitudes("Mesh Mode's Undo") == [2, 1.2]
    assert reset["job"].get("tile_settings") is None
    assert undone["job"]["tile_settings"] == {"r01c01": {"weaves": [{"amplitude": 0.9}]}}
    assert reset["pattern"] == undone["pattern"]

    names = ["r01c01", "r01c02", "r01c03", "r02c01", "r02c02", "r02c03"]

    def print_files(way: str) -> dict[str, bytes]:
        wall = walls[way]
        asked = {key: value for key, value in wall["request"].items() if key != "picture"}
        asked["print_files"] = wall["prints"]
        status, written = saved(client, tmp_path / way.replace(" ", "-"), asked, print_files=False)
        return {
            group["tiles"][0]: (written / group["print_file"]).read_bytes()
            for group in status["groups"]
        }

    assert walls["Mesh Mode's Reset"]["prints"] == walls["Mesh Mode's Undo"]["prints"]
    before, after = print_files("Mesh Mode's Reset"), print_files("Mesh Mode's Undo")
    assert sorted(before) == sorted(after) == names
    assert [name for name in names if before[name] != after[name]] == ["r01c01"]
