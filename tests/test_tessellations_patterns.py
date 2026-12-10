"""A new blank relief, and Weaves and Images on a wall, through the page's routes.

The wall asked for on 2026-12-05 is the one planned first: 4 ft wide by 2 ft
tall, ten tiles across and three up.  The rest are a tile or two, so each test
is over in a moment.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from test_tessellations_api import (
    EXPORT,
    MESH_MODE_ASKS,
    PLAN,
    RAW,
    TILE,
    follow,
    loaded,
    refusal,
)

from clayline.webui.app import (
    WALL_TILE_NO_ROOM,
    WALL_TILE_PATTERN_NO_SUPPORTS,
    create_app,
)

FOOT = 304.8
# One flat tile 80 mm wide and 60 mm tall.
ONE_TILE = {
    "blank": {"height_mm": 60},
    "job": {"wall_width_mm": 80, "columns": 1, "rows": 1, "design": "flat"},
}


def weave(amplitude: float = 2.0, **settings: Any) -> dict[str, Any]:
    """Mesh Mode's pattern as its page sends it, with one sine Weave switched on."""

    pattern = copy.deepcopy(MESH_MODE_ASKS["path"]["pattern"])
    pattern["name"] = "custom"
    pattern["wave"] = [
        {"u": 0, "value": 0},
        {"u": 0.25, "value": 1},
        {"u": 0.5, "value": 0},
        {"u": 0.75, "value": -1},
    ]
    pattern["settings"].update(
        {"amplitude": amplitude, "wavelength": 20, "wave_on": True, **settings}
    )
    return pattern


def mesh_mode(pattern: dict[str, Any], **slice_more: Any) -> dict[str, Any]:
    """What Mesh Mode's page says it would ask for a wall tile, with ``pattern`` set."""

    asked = copy.deepcopy(MESH_MODE_ASKS)
    asked["path"]["pattern"] = copy.deepcopy(pattern)
    asked["slice"].update(slice_more)
    return asked


def laid(print_file: Path) -> np.ndarray:
    """Every X and Y a print file lays clay at."""

    points = []
    for line in print_file.read_text(encoding="utf-8").splitlines():
        if not line.startswith("G1 ") or " E" not in line:
            continue
        words = {word[0]: word[1:] for word in line.split()[1:]}
        if "X" in words and "Y" in words:
            points.append((float(words["X"]), float(words["Y"])))
    return np.array(points)


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


# ------------------------------------------------------------ a blank relief


def test_a_new_blank_relief_is_planned_from_its_size_and_its_tiles(client: TestClient) -> None:
    answer = client.post(
        PLAN,
        json={
            "blank": {"height_mm": 2 * FOOT},
            "job": {"wall_width_mm": 4 * FOOT, "columns": 10, "rows": 3},
            "picture": True,
        },
    )
    assert answer.status_code == 200, answer.text
    plan = answer.json()
    assert plan["ok"] is True and plan["problems"] == []
    facts = plan["facts"]
    assert facts["tiles"] == 30 and [len(row) for row in plan["names"]] == [10, 10, 10]
    assert facts["wall_fired"] == pytest.approx([4 * FOOT, 2 * FOOT])
    # Ten tiles and nine gaps of 3 mm make the width; three and two the height.
    assert facts["tile_fired"] == pytest.approx([(4 * FOOT - 27) / 10, (2 * FOOT - 6) / 3])
    assert facts["relief_depth_fired"] == 0
    assert plan["stem"] == "wall" and plan["folder_name"] == "wall-10x3-cleat"
    assert plan["pattern"] is None
    assert plan["picture"].startswith("data:image/png;base64,")


def test_a_blank_wall_is_as_tall_as_it_is_typed(client: TestClient) -> None:
    job = {"wall_width_mm": 300, "columns": 2, "rows": 2, "design": "flat"}
    for height in (90, 300, 600):
        plan = client.post(PLAN, json={"blank": {"height_mm": height}, "job": job}).json()
        assert plan["ok"] is True, plan
        assert plan["facts"]["wall_fired"] == pytest.approx([300, height])

    for typed, sentence in (
        (5, "Height must be between 20 and 100,000 mm."),
        ("tall", "Height needs a number."),
        (None, "Height needs a number."),
    ):
        plan = client.post(PLAN, json={"blank": {"height_mm": typed}, "job": job}).json()
        assert plan["ok"] is False and plan["problems"] == [sentence]
        assert plan["facts"] is None and plan["stem"] == "wall"
    # A width its box does not take is listed with the height's own problem.
    plan = client.post(
        PLAN, json={"blank": {"height_mm": 5}, "job": {**job, "wall_width_mm": 1}}
    ).json()
    assert plan["problems"] == [
        "Width must be between 20 and 100,000 mm.",
        "Height must be between 20 and 100,000 mm.",
    ]
    refusal(
        client.post(PLAN, json={"blank": "wall", "job": job}), 400, "tessellations_job_unreadable"
    )


# ------------------------------------------------- weaves and images on a wall


def test_weaves_make_every_tile_deeper_and_show_in_the_walls_picture(client: TestClient) -> None:
    plain = client.post(PLAN, json={**ONE_TILE, "picture": True}).json()
    woven = client.post(PLAN, json={**ONE_TILE, "picture": True, "pattern": weave(2.0)}).json()
    assert plain["ok"] and woven["ok"], (plain, woven)
    assert plain["pattern"] is None
    assert woven["pattern"] == pytest.approx({"inward_fired": 2.0, "outward_fired": 2.0}, abs=1e-3)
    shallow, deep = plain["facts"]["tile_depth_fired"], woven["facts"]["tile_depth_fired"]
    # Two millimetres more behind the face, so no trough reaches the back, and
    # two more in front of it for the crests.
    assert deep == pytest.approx([shallow[0] + 2.0, shallow[1] + 4.0], abs=1e-3)
    assert woven["picture"] != plain["picture"]

    # A Weave that is switched off is no pattern at all.
    off = client.post(PLAN, json={**ONE_TILE, "pattern": weave(2.0, wave_on=False)}).json()
    assert off["pattern"] is None and off["facts"] == plain["facts"]
    # And one the engine cannot read is refused in a sentence.
    for broken in ("sine", {"schema": "clayline.weave-pattern"}):
        said = refusal(
            client.post(PLAN, json={**ONE_TILE, "pattern": broken}),
            400,
            "tessellations_pattern_unreadable",
        )
        assert said.startswith("Clayline couldn't read this wall's Weaves and Images.")


def test_a_number_the_pattern_worked_out_is_never_taken_from_the_page(client: TestClient) -> None:
    plain = client.post(PLAN, json=ONE_TILE).json()
    job = {**ONE_TILE["job"], "swing_in_mm": 40, "swing_out_mm": 40}
    sent = client.post(PLAN, json={**ONE_TILE, "job": job}).json()
    assert sent["facts"] == plain["facts"]
    assert "swing_in_mm" not in client.get("/api/tessellations/defaults").json()["job"]


def test_a_tile_of_a_woven_wall_is_the_plain_tile_made_deeper(client: TestClient) -> None:
    def depth(**more: Any) -> float:
        answer = client.post(TILE, json={**ONE_TILE, "row": 0, "column": 0, **more})
        assert answer.status_code == 200, answer.text
        lines = answer.text.splitlines()
        assert any(line.startswith("# clayline-wall-tile/1 0 0 80 60 ") for line in lines[:4])
        out = [float(line.split()[2]) for line in lines if line.startswith("v ")]
        return max(out) - min(out)

    assert depth(pattern=weave(2.0)) == pytest.approx(depth() + 2.0, abs=1e-6)


def test_a_woven_walls_print_file_is_the_one_mesh_mode_gives_the_same_tile(
    client: TestClient, tmp_path: Path
) -> None:
    pattern = weave(2.0, twist=0.2)
    saves = {}
    for name, more in (("plain", {}), ("woven", {"pattern": pattern})):
        # Mesh Mode's own page has the pattern switched off; the wall's is used.
        started = client.post(
            EXPORT,
            json={
                **ONE_TILE,
                **more,
                "folder": str(tmp_path / name),
                "print_files": MESH_MODE_ASKS,
            },
        )
        assert started.status_code == 200, started.text
        status = follow(client, started.json()["export_id"])
        assert status["state"] == "finished" and status["print_files"]["made"] == 1, status
        saves[name] = Path(started.json()["folder"])
    plain, woven = (laid(saves[name] / "wall-r01c01.gcode") for name in ("plain", "woven"))
    # The clay is laid 2 mm further from the wall at a crest and 2 mm nearer it
    # in a trough, on a tile 2 mm deeper: 4 mm more from back to front.
    assert np.ptp(woven[:, 1]) == pytest.approx(np.ptp(plain[:, 1]) + 4.0, abs=0.1)
    assert np.ptp(woven[:, 0]) == pytest.approx(np.ptp(plain[:, 0]), abs=0.05)

    sheet = (saves["woven"] / "wall-tile-sheet.html").read_text(encoding="utf-8")
    assert (
        "This wall's Weaves and Images are laid as the coil is laid, so they are in the " in sheet
    )
    assert "switch every Weave and Image off" not in sheet
    assert "Weaves and Images" not in (saves["plain"] / "wall-tile-sheet.html").read_text(
        encoding="utf-8"
    )

    # Mesh Mode, handed the saved tile where it stands with the wall's Weave on.
    tile = saves["woven"] / "wall-r01c01.obj"
    asked = mesh_mode(pattern)
    wall = client.get("/api/tessellations/defaults").json()["job"]
    mesh = client.post(
        "/api/weave/mesh",
        params={"filename": tile.name, "profile": wall["profile"], "up": "z", "scale": "1"},
        content=tile.read_bytes(),
        headers=RAW,
    )
    assert mesh.status_code == 200, mesh.text
    sliced = client.post(
        "/api/weave/slice", json={**asked["slice"], "mesh_id": mesh.json()["mesh_id"]}
    )
    assert sliced.status_code == 200, sliced.text
    path = client.post(
        "/api/weave/modulate", json={**asked["path"], "slice_id": sliced.json()["slice_id"]}
    )
    assert path.status_code == 200, path.text
    final = client.post("/api/weave/finalize", json={"prepared_id": path.json()["prepared_id"]})
    assert final.status_code == 200, final.text
    theirs = client.get(final.json()["gcode_url"])
    assert theirs.content == (saves["woven"] / "wall-r01c01.gcode").read_bytes()


def test_a_woven_wall_saved_without_print_files_says_where_its_pattern_is_not(
    client: TestClient, tmp_path: Path
) -> None:
    started = client.post(
        EXPORT, json={**ONE_TILE, "pattern": weave(2.0), "folder": str(tmp_path)}
    ).json()
    status = follow(client, started["export_id"])
    assert status["state"] == "finished", status
    sheet = (Path(started["folder"]) / status["sheet"]).read_text(encoding="utf-8")
    assert "so they are not in these files: a tile's obj file is the plain tile." in sheet
    assert "turn Print selected layers off, and set the Weaves and Images as this wall" in sheet
    assert "turn Vase mode off" not in sheet


def test_a_woven_wall_mesh_mode_cannot_print_as_it_is_set_is_stopped_once(
    client: TestClient, tmp_path: Path
) -> None:
    # Vase mode lays the Weaves and Images on the face as it climbs
    # (requested 2026-12-07), so a woven wall saves with it on.  Since
    # 2026-12-08 the wall's Vase mode and Supports are its own.
    vase = weave(2.0, z_blend=True)
    started = client.post(
        EXPORT,
        json={
            **ONE_TILE,
            "job": {**ONE_TILE["job"], "vase": True},
            "pattern": vase,
            "folder": str(tmp_path / "vase"),
            "print_files": mesh_mode(vase),
        },
    )
    assert started.status_code == 200, started.text
    status = follow(client, started.json()["export_id"])
    assert status["state"] == "finished", status
    gcode = (Path(started.json()["folder"]) / "wall-r01c01.gcode").read_text(encoding="utf-8")
    assert "G1 " in gcode
    said = refusal(
        client.post(
            EXPORT,
            json={
                **ONE_TILE,
                "job": {**ONE_TILE["job"], "supports": True},
                "pattern": weave(2.0),
                "folder": str(tmp_path / "supports"),
                "print_files": mesh_mode(weave(2.0)),
            },
        ),
        400,
        "tessellations_pattern_not_printed",
    )
    assert said == (
        "A wall with Weaves or Images prints without supports. "
        "Turn Supports off under Inside each tile, then save again."
    )
    assert not (tmp_path / "supports").exists()

    # A plain wall is no concern of either: its tiles print as Mesh Mode is set.
    plain = weave(2.0, z_blend=True, wave_on=False)
    started = client.post(
        EXPORT,
        json={
            **ONE_TILE,
            "pattern": plain,
            "folder": str(tmp_path / "plain"),
            "print_files": mesh_mode(plain),
        },
    )
    assert started.status_code == 200, started.text
    assert follow(client, started.json()["export_id"])["state"] == "finished"


def test_a_plain_walls_print_files_never_carry_a_pattern_mesh_mode_left_on(
    client: TestClient, tmp_path: Path
) -> None:
    folders = []
    for name, asked in (("off", MESH_MODE_ASKS), ("on", mesh_mode(weave(2.0)))):
        started = client.post(
            EXPORT, json={**ONE_TILE, "folder": str(tmp_path / name), "print_files": asked}
        ).json()
        assert follow(client, started["export_id"])["state"] == "finished"
        folders.append(Path(started["folder"]))
    off, on = (laid(folder / "wall-r01c01.gcode") for folder in folders)
    assert np.array_equal(off, on)


# ------------------------------------------------------- the tile in Mesh Mode


def test_mesh_mode_takes_vase_mode_and_refuses_supports_for_a_woven_wall_tile(
    client: TestClient,
) -> None:
    tile = client.post(TILE, json={**ONE_TILE, "row": 0, "column": 0, "pattern": weave(2.0)})
    assert tile.status_code == 200, tile.text
    mesh = client.post(
        "/api/weave/mesh",
        params={"filename": "wall-r01c01.obj", "profile": "potterbot-xl", "up": "z", "scale": "1"},
        content=tile.content,
        headers=RAW,
    )
    assert mesh.status_code == 200, mesh.text
    asked = mesh_mode(weave(2.0))
    sliced = client.post(
        "/api/weave/slice", json={**asked["slice"], "mesh_id": mesh.json()["mesh_id"]}
    )
    assert sliced.status_code == 200, sliced.text
    slice_id = sliced.json()["slice_id"]

    def modulate(pattern: dict[str, Any], **more: Any) -> Any:
        return client.post(
            "/api/weave/modulate",
            json={**asked["path"], "pattern": pattern, "slice_id": slice_id, **more},
        )

    # As it stands the tile prints, and its Vase mode switch is free to use,
    # with every Weave on or off (requested 2026-12-07).
    for pattern in (weave(2.0), weave(2.0, wave_on=False)):
        drag = modulate(pattern, quality="drag")
        assert drag.status_code == 200, drag.text
        assert drag.json()["capabilities"]["z_blend_eligible"] is True
        assert drag.json()["capabilities"]["z_blend_disabled_hint"] is None

    vase = modulate(weave(2.0, z_blend=True))
    assert vase.status_code == 200, vase.text
    final = client.post("/api/weave/finalize", json={"prepared_id": vase.json()["prepared_id"]})
    assert final.status_code == 200, final.text
    assert final.json()["exportable"] is True

    supported = modulate(weave(2.0), support_settings={"enabled": True})
    assert supported.status_code == 422, supported.text
    assert supported.json()["detail"] == WALL_TILE_PATTERN_NO_SUPPORTS


def test_a_deep_woven_wall_tile_is_kept_on_the_bed_whole(client: TestClient) -> None:
    # A tile nearly as deep as the bed whose Weave swings its face out on one
    # side ran off the bed's back edge in Mesh Mode and was refused, though
    # the tile and its Weave fit the bed (requested 2026-12-07).  Its clay is
    # centred on the bed instead, with the start ring around it.
    from clayline.profiles import load_profile

    pattern = weave(100.0)
    job = {**ONE_TILE["job"], "body_depth_mm": 254}
    tile = client.post(
        TILE, json={**ONE_TILE, "job": job, "row": 0, "column": 0, "pattern": pattern}
    )
    assert tile.status_code == 200, tile.text
    mesh = client.post(
        "/api/weave/mesh",
        params={"filename": "wall-r01c01.obj", "profile": "potterbot-xl", "up": "z", "scale": "1"},
        content=tile.content,
        headers=RAW,
    )
    assert mesh.status_code == 200, mesh.text
    asked = mesh_mode(pattern)
    sliced = client.post(
        "/api/weave/slice", json={**asked["slice"], "mesh_id": mesh.json()["mesh_id"]}
    )
    assert sliced.status_code == 200, sliced.text
    path = client.post(
        "/api/weave/modulate", json={**asked["path"], "slice_id": sliced.json()["slice_id"]}
    )
    assert path.status_code == 200, path.text
    final = client.post("/api/weave/finalize", json={"prepared_id": path.json()["prepared_id"]})
    assert final.status_code == 200, final.text
    text = client.get(final.json()["gcode_url"]).text
    assert "lead-in ring" in text
    body = text.split("; CLAYLINE_BODY_BEGIN", 1)[1].split("; CLAYLINE_BODY_END", 1)[0]
    points = []
    for line in body.splitlines():
        words = {w[0]: w[1:] for w in line.split(";")[0].split()[1:] if len(w) > 1}
        if line.startswith(("G0 ", "G1 ")) and "X" in words and "Y" in words:
            points.append((float(words["X"]), float(words["Y"])))
    xs, ys = np.array(points).T
    bed = load_profile("potterbot-xl").work_bounds
    assert bed.min_x <= xs.min() and xs.max() <= bed.max_x
    assert bed.min_y <= ys.min() and ys.max() <= bed.max_y
    # Centred: as much room in front of the clay as behind it.
    assert ys.min() - bed.min_y == pytest.approx(bed.max_y - ys.max(), abs=20)


def test_mesh_mode_refuses_a_pattern_deeper_than_the_tile_was_drawn_for(
    client: TestClient,
) -> None:
    def refused(depth: float, drawn_for: dict[str, Any] | None, asked_for: dict[str, Any]) -> Any:
        """Mesh Mode asked to lay ``asked_for`` on a tile ``depth`` deep drawn for ``drawn_for``."""

        more = {} if drawn_for is None else {"pattern": drawn_for}
        job = {**ONE_TILE["job"], "body_depth_mm": depth}
        tile = client.post(TILE, json={**ONE_TILE, "job": job, "row": 0, "column": 0, **more})
        assert tile.status_code == 200, tile.text
        mesh = client.post(
            "/api/weave/mesh",
            params={"filename": "wall-r01c01.obj", "profile": "potterbot-xl", "up": "z"},
            content=tile.content,
            headers=RAW,
        )
        asked = mesh_mode(asked_for)
        sliced = client.post(
            "/api/weave/slice", json={**asked["slice"], "mesh_id": mesh.json()["mesh_id"]}
        )
        assert sliced.status_code == 200, sliced.text
        return client.post(
            "/api/weave/modulate", json={**asked["path"], "slice_id": sliced.json()["slice_id"]}
        )

    # A plain tile typed as shallow as its design allows has no room for one.
    plain = refused(10, None, weave(2.0))
    assert plain.status_code == 422 and plain.json()["detail"] == WALL_TILE_NO_ROOM
    # At the depth the design is drawn for, there is room to spare.
    assert refused(20, None, weave(2.0)).status_code == 200
    # A tile as shallow as a 2 mm Weave allows takes that Weave, and none deeper.
    assert refused(12, weave(2.0), weave(2.0)).status_code == 200
    deeper = refused(12, weave(2.0), weave(3.0))
    assert deeper.status_code == 422 and deeper.json()["detail"] == (
        "These Weaves and Images move the tile's face in by up to 3.0 mm, and it was drawn "
        "with room for 2.0 mm. Make them shallower, or set them in Tessellations so the tiles "
        "are drawn deeper."
    )


def test_a_loaded_relief_takes_weaves_as_a_blank_one_does(client: TestClient) -> None:
    relief = loaded(client)
    job = {"wall_width_mm": 160, "columns": 2, "rows": 2, "design": "flat"}
    plain = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": job}).json()
    woven = client.post(
        PLAN, json={"relief_id": relief["relief_id"], "job": job, "pattern": weave(1.5)}
    ).json()
    assert woven["ok"] is True, woven
    assert woven["facts"]["tile_depth_fired"][0] == pytest.approx(
        plain["facts"]["tile_depth_fired"][0] + 1.5, abs=1e-3
    )


# ------------------------------------------- a turned weave (requested 2026-12-07)


def test_a_turned_weave_turns_the_walls_picture_and_print_file_and_nothing_else(
    client: TestClient, tmp_path: Path
) -> None:
    def plan(pattern: dict[str, Any]) -> dict[str, Any]:
        answer = client.post(PLAN, json={**ONE_TILE, "picture": True, "pattern": pattern})
        assert answer.status_code == 200, answer.text
        return answer.json()

    unturned = plan(weave(2.0))
    # 0 is unturned, to the byte.
    assert plan(weave(2.0, rotate_deg=0)) == unturned
    turned = plan(weave(2.0, rotate_deg=60))
    assert turned["ok"] is True
    # The tile is as deep and the pattern swings as far: a turn moves the
    # waves, never their depth.
    assert turned["pattern"] == unturned["pattern"]
    assert turned["facts"] == unturned["facts"]
    assert turned["picture"] != unturned["picture"]

    saves = {}
    for name, pattern in (("unturned", weave(2.0)), ("turned", weave(2.0, rotate_deg=60))):
        started = client.post(
            EXPORT,
            json={
                **ONE_TILE,
                "pattern": pattern,
                "folder": str(tmp_path / name),
                "print_files": MESH_MODE_ASKS,
            },
        )
        assert started.status_code == 200, started.text
        status = follow(client, started.json()["export_id"])
        assert status["state"] == "finished" and status["print_files"]["made"] == 1, status
        saves[name] = Path(started.json()["folder"]) / "wall-r01c01.gcode"
    before, after = (laid(saves[name]) for name in ("unturned", "turned"))
    assert saves["turned"].read_bytes() != saves["unturned"].read_bytes()
    # The face still swings 2 mm either way on the same tile.
    assert np.ptp(after[:, 1]) == pytest.approx(np.ptp(before[:, 1]), abs=0.1)
    assert np.ptp(after[:, 0]) == pytest.approx(np.ptp(before[:, 0]), abs=0.05)
