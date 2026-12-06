"""The routes the Tessellations page reaches the tile maker through.

Every relief is made here: a slab with a bump on its face, a few dozen
triangles, and a picture a few pixels across. The walls are a handful of small
tiles, so each test is over in a moment.
"""

from __future__ import annotations

import base64
import dataclasses
import io
import json
import os
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import quote

import numpy as np
import pytest
import trimesh
from fastapi.testclient import TestClient
from PIL import Image

from clayline import relief_tiles as rt
from clayline.profiles import available_profiles
from clayline.webui.app import SESSION_COOKIE, create_app

RELIEF = "/api/tessellations/relief"
PLAN = "/api/tessellations/plan"
TILE = "/api/tessellations/tile"
EXPORT = "/api/tessellations/export"
RAW = {"Content-Type": "application/octet-stream"}
ELSEWHERE = {"Origin": "http://elsewhere.test"}
# Four small flat tiles: 77 mm wide, a few dozen layers each.
JOB = {"wall_width_mm": 160, "columns": 2, "rows": 2, "design": "flat"}


def bump_obj(back: float = 0.0) -> bytes:
    """A slab 100 wide and 60 tall with a bump 10 high on its face.

    ``back`` is how far a second bump stands out of the other side. At 0 the
    back is flat, as a relief's usually is.
    """

    across, up = 4, 4
    lines = []
    for side in (1.0, -1.0):
        for j in range(up + 1):
            for i in range(across + 1):
                x, y = 100.0 * i / across, 60.0 * j / up
                rim = i in (0, across) or j in (0, up)
                off_centre = ((x - 50.0) / 25.0) ** 2 + ((y - 30.0) / 15.0) ** 2
                bump = 0.0 if rim else np.exp(-off_centre)
                z = 4.0 + 10.0 * bump if side > 0 else -back * bump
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


def light_over_dark_png() -> bytes:
    """A picture 24 across and 16 down: its top half light, its bottom half dark."""

    grey = np.full((16, 24), 20, dtype=np.uint8)
    grey[:8] = 230
    return rt.png_bytes(grey)


def load(client: TestClient, filename: str = "bump.obj", data: bytes | None = None, **query: Any):
    return client.post(
        RELIEF,
        params={"filename": filename, **query},
        content=bump_obj() if data is None else data,
        headers=RAW,
    )


def loaded(client: TestClient, *args: Any, **query: Any) -> dict[str, Any]:
    response = load(client, *args, **query)
    assert response.status_code == 200, response.text
    return response.json()


def follow(
    client: TestClient,
    export_id: str,
    until: Callable[[dict[str, Any]], bool] = lambda status: status["state"] != "running",
) -> dict[str, Any]:
    """Ask how a save is doing until ``until`` says to stop asking."""

    deadline = time.monotonic() + 30.0
    while True:
        answer = client.get(f"{EXPORT}/{export_id}")
        assert answer.status_code == 200, answer.text
        status = answer.json()
        if until(status):
            return status
        assert time.monotonic() < deadline, status
        time.sleep(0.02)


def refusal(response: Any, status: int, code: str) -> str:
    """The sentence a refused request came back with."""

    assert response.status_code == status, response.text
    detail = response.json()["detail"]
    assert detail["code"] == code and isinstance(detail["data"], dict)
    return detail["message"]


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


@pytest.fixture
def held(monkeypatch: pytest.MonkeyPatch) -> Iterator[threading.Event]:
    """The tile maker held after a save's first tile until the test lets go."""

    go = threading.Event()
    real = rt.build_tile
    built: list[tuple[int, int]] = []

    def build(plan: rt.WallPlan, row: int, column: int) -> rt.TileMesh:
        if built:
            assert go.wait(30.0)
        built.append((row, column))
        return real(plan, row, column)

    monkeypatch.setattr(rt, "build_tile", build)
    yield go
    go.set()


# ----------------------------------------------------------------- defaults


def test_the_page_starts_from_the_tile_makers_own_defaults(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    answer = client.get("/api/tessellations/defaults")
    assert answer.status_code == 200
    body = answer.json()
    assert body["schema"] == "clayline.ui.tessellations-defaults.v1"

    # Every number of a job but the two its Weaves and Images work out.
    fields = [f for f in dataclasses.fields(rt.TileJob) if not f.name.startswith("swing_")]
    job = {"wall_width_mm": 600, "columns": 6, "rows": 3}
    job.update({f.name: f.default for f in fields if f.default is not dataclasses.MISSING})
    assert body["job"] == job
    assert list(body["job"]) == [f.name for f in fields]

    assert body["designs"] == ["cleat", "flat"] == list(rt.DESIGNS)
    assert body["file_types"] == ["obj", "stl"] == list(rt.FILE_TYPES)
    # The printers Mesh Mode offers, under the same names.
    mesh_mode = client.get("/api/profiles").json()["profiles"]
    assert body["profiles"] == [{"id": row["name"], "label": row["label"]} for row in mesh_mode]
    assert body["job"]["profile"] in available_profiles()
    assert body["folder"] == str(tmp_path / "Documents" / "Clayline tiles")
    assert body["limits"] == {"columns": 200, "rows": 200, "tiles": 10000}


def test_the_defaults_plan_a_wall_as_they_stand(client: TestClient) -> None:
    relief = loaded(client)
    plan = client.post(PLAN, json={"relief_id": relief["relief_id"]}).json()
    assert plan["ok"] is True and plan["problems"] == []
    assert plan["facts"]["tiles"] == 18
    assert [len(row) for row in plan["names"]] == [6, 6, 6]
    assert plan["folder_name"] == "bump-6x3-cleat"


# ---------------------------------------------------------------- the relief


def test_a_model_reads_as_a_relief(client: TestClient) -> None:
    relief = loaded(client, "My bump.OBJ")
    assert relief["schema"] == "clayline.ui.tessellations-relief.v1"
    assert relief["relief_id"] and isinstance(relief["relief_id"], str)
    assert relief["name"] == "My bump" and relief["filename"] == "My bump.OBJ"
    assert relief["kind"] == "mesh"
    assert relief["aspect"] == pytest.approx(0.6)
    # The bump stands 10 off a slab 100 wide.
    assert 0.05 < relief["depth_per_width"] <= 0.1
    assert relief["flat_back"] is True
    assert relief["flip"] is False and relief["turns"] == 0


@pytest.mark.parametrize("ending", ["stl", "PLY", "3mf"])
def test_every_kind_of_model_the_page_offers_reads_as_the_same_relief(
    client: TestClient, ending: str
) -> None:
    as_obj = loaded(client)
    slab = trimesh.load(io.BytesIO(bump_obj()), file_type="obj", process=False)
    relief = loaded(client, f"bump.{ending}", slab.export(file_type=ending.lower()))
    assert relief["kind"] == "mesh" and relief["name"] == "bump"
    assert relief["aspect"] == pytest.approx(as_obj["aspect"])
    assert relief["depth_per_width"] == pytest.approx(as_obj["depth_per_width"], rel=1e-6)
    assert relief["flat_back"] is True


def test_flip_and_turns_change_what_a_model_answers(client: TestClient) -> None:
    two_faced = bump_obj(back=3.0)
    front = loaded(client, "bump.obj", two_faced)
    back = loaded(client, "bump.obj", two_faced, flip=1)
    turned = loaded(client, "bump.obj", two_faced, turns=1)
    again = loaded(client, "bump.obj", two_faced, flip=1, turns=3)

    assert front["flat_back"] is False
    readings = (front, back, turned, again)
    assert [reading["flip"] for reading in readings] == [False, True, False, True]
    assert [reading["turns"] for reading in readings] == [0, 0, 1, 3]
    # The other side's bump is the shallower one.
    assert back["depth_per_width"] < 0.5 * front["depth_per_width"]
    assert back["aspect"] == pytest.approx(front["aspect"]) == pytest.approx(0.6)
    # A quarter turn stands the slab on end.
    assert turned["aspect"] == pytest.approx(1.0 / 0.6)
    assert turned["depth_per_width"] == pytest.approx(front["depth_per_width"] / 0.6, rel=0.05)
    assert again["aspect"] == pytest.approx(1.0 / 0.6)
    # Each reading is a relief of its own.
    assert len({front["relief_id"], back["relief_id"], turned["relief_id"]}) == 3


def test_a_picture_reads_as_a_relief_and_is_never_flipped_or_turned(client: TestClient) -> None:
    relief = loaded(client, "shade.png", light_over_dark_png(), flip=1, turns=1)
    assert relief["kind"] == "image"
    assert relief["name"] == "shade" and relief["filename"] == "shade.png"
    assert relief["aspect"] == pytest.approx(16 / 24)
    assert relief["depth_per_width"] is None and relief["flat_back"] is None
    assert relief["flip"] is False and relief["turns"] == 0


@pytest.mark.parametrize(
    ("filename", "data", "sentence"),
    [
        pytest.param("broken.stl", b"not a model at all", "as a relief", id="not-a-model"),
        pytest.param("broken.obj", b"v 0 0 0\nv 1 0 0\n", "as a relief", id="no-faces"),
        pytest.param("broken.png", b"not a picture", "read that picture", id="not-a-picture"),
        pytest.param("notes.txt", b"some words", "as a relief", id="another-kind-of-file"),
        pytest.param("bump", bump_obj(), "as a relief", id="no-ending"),
        pytest.param("../bump.obj", bump_obj(), "as a relief", id="a-path-not-a-name"),
        pytest.param("empty.obj", b"", "That file is empty.", id="empty"),
    ],
)
def test_a_file_that_is_not_a_relief_is_refused_in_plain_words(
    client: TestClient, filename: str, data: bytes, sentence: str
) -> None:
    message = refusal(load(client, filename, data), 400, "tessellations_relief_unreadable")
    assert sentence in message and message.endswith(".")
    # Nothing of where or how it was read: no path, no temporary name, no parser.
    how_it_was_read = ("/", "\\", "relief.stl", "relief.obj", "tmp", "clayline-", "mesh", "pars")
    assert not [word for word in how_it_was_read if word in message], message


def test_the_tile_makers_own_plain_sentence_about_a_model_reaches_the_page(
    client: TestClient, tmp_path: Path
) -> None:
    speck = b"v 1 1 1\nv 1 1 1\nv 1 1 1\nf 1 2 3\n"
    (tmp_path / "speck.obj").write_bytes(speck)
    with pytest.raises(ValueError) as said:
        rt.relief_from_mesh(tmp_path / "speck.obj")
    message = refusal(load(client, "speck.obj", speck), 400, "tessellations_relief_unreadable")
    assert message == str(said.value)
    assert message.startswith("This model ") and "/" not in message


def test_a_model_or_picture_past_what_clayline_reads_is_told_its_limit(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("clayline.mesh.MAX_TRIANGLES", 10)
    too_detailed = refusal(load(client), 400, "tessellations_relief_unreadable")
    assert too_detailed == (
        "This model is too detailed for Clayline to read. "
        "Simplify it to 10 triangles or fewer, then load it again."
    )

    # A picture of its own, so nothing read earlier answers for it.
    picture = rt.png_bytes(np.arange(30 * 20, dtype=np.uint8).reshape(20, 30))
    monkeypatch.setattr("clayline.image_relief.MAX_SOURCE_PIXELS", 100)
    too_many = refusal(load(client, "big.png", picture), 400, "tessellations_relief_unreadable")
    assert too_many.startswith("That picture has too many pixels. Choose one with at most ")
    monkeypatch.setattr("clayline.image_relief.MAX_SOURCE_BYTES", 10)
    too_heavy = refusal(load(client, "big.png", picture), 400, "tessellations_relief_unreadable")
    assert too_heavy.startswith("That picture is too large. Choose one no larger than ")


def test_the_third_relief_pushes_the_first_out(client: TestClient) -> None:
    first, second, third = (loaded(client, f"bump{n}.obj")["relief_id"] for n in (1, 2, 3))
    gone = client.post(PLAN, json={"relief_id": first, "job": JOB})
    assert "Load it again" in refusal(gone, 404, "tessellations_relief_expired")
    for kept in (second, third):
        assert client.post(PLAN, json={"relief_id": kept, "job": JOB}).status_code == 200


@pytest.mark.parametrize("route", [PLAN, TILE, EXPORT])
@pytest.mark.parametrize("relief_id", ["relief_never_read", None, 7])
def test_a_forgotten_relief_is_a_404_with_its_code(
    client: TestClient, tmp_path: Path, route: str, relief_id: object
) -> None:
    body = {"relief_id": relief_id, "job": JOB, "row": 0, "column": 0, "folder": str(tmp_path)}
    message = refusal(client.post(route, json=body), 404, "tessellations_relief_expired")
    assert message == "Clayline no longer has that relief. Load it again."
    assert list(tmp_path.iterdir()) == []


# ------------------------------------------------------------------ the plan


def test_a_plan_answers_the_walls_numbers_and_its_tiles_names(
    client: TestClient, tmp_path: Path
) -> None:
    relief = loaded(client)
    answer = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": JOB})
    assert answer.status_code == 200
    plan = answer.json()
    assert plan["schema"] == "clayline.ui.tessellations-plan.v1"
    assert plan["ok"] is True and plan["problems"] == []

    # The numbers are the tile maker's own for the same relief and job.
    (tmp_path / "bump.obj").write_bytes(bump_obj())
    job = rt.TileJob(wall_width_mm=160.0, columns=2, rows=2, design="flat")
    made = rt.plan_wall(rt.relief_from_mesh(tmp_path / "bump.obj"), job)
    assert plan["facts"] == json.loads(json.dumps(rt.wall_facts(made)))
    assert plan["facts"]["wall_fired"] == pytest.approx([160.0, 96.0])

    # Row 0 is the bottom row of the wall and column 0 its left column.
    assert plan["names"] == [["r01c01", "r01c02"], ["r02c01", "r02c02"]]
    assert plan["names"][1][0] == made.tile_name(1, 0)
    assert plan["stem"] == "bump"
    assert plan["folder_name"] == "bump-2x2-flat"
    # No picture was asked for.
    assert plan["picture"] is None and plan["picture_size"] is None and plan["eased"] is None


def test_a_plan_draws_the_wall_with_its_top_row_first(client: TestClient) -> None:
    relief = loaded(client, "shade.png", light_over_dark_png())
    plan = client.post(
        PLAN, json={"relief_id": relief["relief_id"], "job": JOB, "picture": True}
    ).json()
    assert plan["ok"] is True

    head, _, encoded = plan["picture"].partition(",")
    assert head == "data:image/png;base64"
    png = base64.b64decode(encoded)
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    picture = Image.open(io.BytesIO(png))
    assert list(picture.size) == plan["picture_size"]
    # Light is high, and the light half of the picture is its top half.
    grey = np.asarray(picture, dtype=np.float64)
    quarter = grey.shape[0] // 4
    assert grey[:quarter].mean() > grey[-quarter:].mean() + 20.0

    assert plan["eased"]["most_mm"] >= 0.0
    assert 0.0 <= plan["eased"]["share"] <= 1.0


@pytest.mark.parametrize(
    ("job", "problems"),
    [
        pytest.param(
            {"wall_width_mm": 10}, ["Width must be between 20 and 100,000 mm."], id="too-narrow"
        ),
        pytest.param(
            {"wall_width_mm": 100001}, ["Width must be between 20 and 100,000 mm."], id="too-wide"
        ),
        pytest.param({"wall_width_mm": None}, ["Width needs a number."], id="width-emptied"),
        pytest.param({"coil_mm": "wide"}, ["Coil width needs a number."], id="coil-in-words"),
        pytest.param({"layer_mm": True}, ["Layer height needs a number."], id="layer-a-switch"),
        pytest.param(
            {"columns": 0}, ["Across must be a whole number from 1 to 200."], id="none-across"
        ),
        pytest.param({"rows": 2.5}, ["Up must be a whole number from 1 to 200."], id="half-a-row"),
        pytest.param({"rows": 201}, ["Up must be a whole number from 1 to 200."], id="too-many-up"),
        pytest.param(
            {"columns": 200, "rows": 200},
            ["A wall can have at most 10,000 tiles. This one has 40,000."],
            id="too-many-tiles",
        ),
        pytest.param(
            {"joint_mm": -1}, ["Gap between tiles must be between 0 and 50 mm."], id="gap-below-0"
        ),
        pytest.param(
            {"shrinkage_percent": 31}, ["Clay shrinkage must be between 0 and 30%."], id="shrinkage"
        ),
        pytest.param(
            {"relief_depth_mm": 1001},
            ["Relief depth must be between 0 and 1,000 mm."],
            id="relief-depth",
        ),
        pytest.param(
            {"body_depth_mm": 0},
            ["Tile depth must be more than 0 and at most 1,000 mm."],
            id="no-tile-depth",
        ),
        pytest.param(
            {"lean_coils": 0.7},
            ["Most a layer may lean must be between 0.1 and 0.6 coil widths."],
            id="lean",
        ),
        pytest.param(
            {"design": "cleat", "rail_thickness_mm": 4, "rail_height_mm": 151},
            [
                "Rail thickness must be between 5 and 60 mm.",
                "Rail height must be between 10 and 150 mm.",
            ],
            id="rail",
        ),
        pytest.param(
            {"wall_width_mm": 5, "coil_mm": 20, "layer_mm": 0.1, "rail_clearance_mm": 11},
            [
                "Width must be between 20 and 100,000 mm.",
                "Coil width must be between 1 and 15 mm.",
                "Layer height must be between 0.3 and 6 mm.",
            ],
            id="several-at-once",
        ),
    ],
)
def test_a_number_its_box_does_not_take_is_a_problem_not_a_refusal(
    client: TestClient, job: dict[str, Any], problems: list[str]
) -> None:
    relief = loaded(client)
    answer = client.post(
        PLAN, json={"relief_id": relief["relief_id"], "job": {**JOB, **job}, "picture": True}
    )
    assert answer.status_code == 200
    plan = answer.json()
    assert plan["ok"] is False and plan["problems"] == problems
    # Nothing is worked out, or drawn, from numbers a box does not take.
    assert plan["facts"] is None and plan["names"] == [] and plan["folder_name"] is None
    assert plan["picture"] is None and plan["eased"] is None
    assert plan["stem"] == "bump"


def test_the_depths_follow_the_sculpture_and_the_design_when_left_blank(
    client: TestClient,
) -> None:
    relief = loaded(client)
    followed = {**JOB, "relief_depth_mm": None, "body_depth_mm": None}
    plan = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": followed}).json()
    assert plan["ok"] is True
    assert plan["facts"]["relief_depth_fired"] == pytest.approx(160 * relief["depth_per_width"])
    typed = client.post(
        PLAN, json={"relief_id": relief["relief_id"], "job": {**JOB, "relief_depth_mm": 4}}
    ).json()
    assert typed["facts"]["relief_depth_fired"] == pytest.approx(4.0)


def test_what_the_tile_maker_finds_in_the_way_comes_back_as_problems_too(
    client: TestClient, tmp_path: Path
) -> None:
    relief = loaded(client)
    # Rows 46.5 mm tall are too short for the rail a cleat tile hangs on.
    answer = client.post(
        PLAN,
        json={"relief_id": relief["relief_id"], "job": {**JOB, "design": "cleat"}, "picture": True},
    )
    assert answer.status_code == 200
    plan = answer.json()

    (tmp_path / "bump.obj").write_bytes(bump_obj())
    made = rt.plan_wall(
        rt.relief_from_mesh(tmp_path / "bump.obj"),
        rt.TileJob(wall_width_mm=160.0, columns=2, rows=2, design="cleat"),
    )
    assert made.problems
    assert plan["ok"] is False and plan["problems"] == list(made.problems)
    # The wall was worked out, so its numbers and names are there to show.
    # A 160 by 96 mm wall of two by two with a 3 mm gap between tiles: the
    # one gap comes out of each direction, and the rest is clay.
    assert plan["facts"]["tile_fired"] == pytest.approx([78.5, 46.5])
    assert plan["names"] == [["r01c01", "r01c02"], ["r02c01", "r02c02"]]
    assert plan["picture"] is None and plan["eased"] is None


def test_a_flat_tile_takes_no_notice_of_the_rail_boxes_the_page_puts_away(
    client: TestClient,
) -> None:
    relief = loaded(client)
    stale = {"rail_thickness_mm": 1, "rail_height_mm": None, "rail_clearance_mm": "x"}
    plan = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": {**JOB, **stale}})
    assert plan.json()["ok"] is True and plan.json()["problems"] == []


def test_a_wall_too_large_to_draw_is_stopped_while_it_is_a_plan(client: TestClient) -> None:
    # A strip 100 m long: every tile fits the printer, but the picture a save
    # ends with would take gigabytes.
    strip = np.tile(np.linspace(0, 255, 100).astype(np.uint8), (2, 1))
    relief = loaded(client, "strip.png", rt.png_bytes(strip))
    job = {"wall_width_mm": 100000, "columns": 200, "rows": 10, "design": "flat"}
    body = {"relief_id": relief["relief_id"], "job": job, "picture": True}
    plan = client.post(PLAN, json=body).json()
    assert plan["ok"] is False
    assert plan["problems"] == [
        "This wall is too large for Clayline to draw. "
        "Make it narrower, or use more rows so each tile is shorter."
    ]
    assert plan["facts"]["tiles"] == 2000 and plan["picture"] is None
    blocked = client.post(TILE, json={**body, "row": 0, "column": 0})
    assert refusal(blocked, 400, "tessellations_wall_blocked") == plan["problems"][0]


@pytest.mark.parametrize(
    ("route", "change", "code"),
    [
        (PLAN, {"job": {**JOB, "design": "round"}}, "tessellations_design_unknown"),
        (PLAN, {"job": {**JOB, "design": None}}, "tessellations_design_unknown"),
        (PLAN, {"job": {**JOB, "profile": "no-such-printer"}}, "tessellations_profile_unknown"),
        # A printer is a name from the list, never a file to open.
        (PLAN, {"job": {**JOB, "profile": "printers/mine.toml"}}, "tessellations_profile_unknown"),
        (EXPORT, {"job": {**JOB, "profile": "../potterbot-xl"}}, "tessellations_profile_unknown"),
        (TILE, {"file_type": "3mf"}, "tessellations_file_type_unknown"),
        (EXPORT, {"file_type": "gcode"}, "tessellations_file_type_unknown"),
        (PLAN, {"job": [1, 2]}, "tessellations_job_unreadable"),
    ],
)
def test_a_choice_clayline_does_not_have_is_refused(
    client: TestClient, tmp_path: Path, route: str, change: dict[str, Any], code: str
) -> None:
    relief = loaded(client)
    body = {"relief_id": relief["relief_id"], "job": JOB, "row": 0, "column": 0}
    refused = client.post(route, json={**body, "folder": str(tmp_path), **change})
    message = refusal(refused, 400, code)
    assert message.endswith(".") and "/" not in message
    assert list(tmp_path.iterdir()) == []


def test_only_the_newest_plan_pays_for_a_picture(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    relief = loaded(client)
    drawing, go, waiting = threading.Event(), threading.Event(), threading.Event()
    real_look, real_plan = rt.wall_look, rt.plan_wall
    drawn: list[float] = []

    def look(plan: rt.WallPlan, **options: Any) -> dict[str, Any]:
        drawn.append(plan.job.wall_width_mm)
        drawing.set()
        assert go.wait(30.0)
        return real_look(plan, **options)

    def plan_wall(relief: rt.Relief, job: rt.TileJob) -> rt.WallPlan:
        if job.wall_width_mm == 200:
            waiting.set()
        return real_plan(relief, job)

    monkeypatch.setattr(rt, "wall_look", look)
    monkeypatch.setattr(rt, "plan_wall", plan_wall)

    def ask(width: float, picture: bool = True) -> dict[str, Any]:
        job = {**JOB, "wall_width_mm": width}
        body = {"relief_id": relief["relief_id"], "job": job, "picture": picture}
        answer = client.post(PLAN, json=body)
        assert answer.status_code == 200, answer.text
        return answer.json()

    with ThreadPoolExecutor(2) as pool:
        # Overtaken while it draws: it answers its numbers, without the picture.
        first = pool.submit(ask, 160)
        assert drawing.wait(30.0)
        assert ask(170, picture=False)["picture"] is None
        go.set()
        overtaken = first.result(30.0)
        assert overtaken["ok"] is True and overtaken["facts"]["wall_fired"][0] == 160
        assert overtaken["picture"] is None and overtaken["eased"] is None
        assert overtaken["picture_size"] is None

        # Overtaken while it waits its turn: it is never drawn at all.
        drawing.clear()
        go.clear()
        ahead = pool.submit(ask, 190)
        assert drawing.wait(30.0)
        behind = pool.submit(ask, 200)
        assert waiting.wait(30.0)
        ask(210, picture=False)
        unseen = behind.result(30.0)
        assert unseen["ok"] is True and unseen["picture"] is None and unseen["eased"] is None
        go.set()
        assert ahead.result(30.0)["picture"] is None
        assert drawn == [160, 190]

    # With nothing newer behind it, a plan is drawn.
    newest = ask(220)
    assert newest["picture"].startswith("data:image/png;base64,")
    assert set(newest["eased"]) == {"most_mm", "share"}
    assert drawn == [160, 190, 220]


# ------------------------------------------------------------------ one tile


@pytest.mark.parametrize(
    ("file_type", "kind"),
    [("obj", "text/plain; charset=utf-8"), ("stl", "application/octet-stream")],
)
def test_a_tile_downloads_under_its_own_name_as_a_closed_mesh(
    client: TestClient, file_type: str, kind: str
) -> None:
    relief = loaded(client)
    body = {"relief_id": relief["relief_id"], "job": JOB}
    plan = client.post(PLAN, json=body).json()
    # Row 1 from the bottom, column 0 from the left.
    answer = client.post(TILE, json={**body, "row": 1, "column": 0, "file_type": file_type})
    assert answer.status_code == 200, answer.text
    name = f"{plan['stem']}-{plan['names'][1][0]}.{file_type}"
    assert name == f"bump-r02c01.{file_type}"
    assert answer.headers["content-disposition"] == f'attachment; filename="{name}"'
    assert answer.headers["content-type"] == kind

    mesh = trimesh.load(io.BytesIO(answer.content), file_type=file_type, process=True)
    assert mesh.is_watertight and mesh.is_winding_consistent
    assert mesh.volume > 0.0
    # It stands on its left edge: as tall on the bed as the tile is wide on the wall.
    assert mesh.extents[2] == pytest.approx(plan["facts"]["tile_printed"][0], abs=1e-3)


def test_a_tile_is_an_obj_unless_another_kind_is_asked_for(client: TestClient) -> None:
    relief = loaded(client)
    body = {"relief_id": relief["relief_id"], "job": JOB, "row": 0, "column": 1}
    answer = client.post(TILE, json=body)
    assert answer.status_code == 200
    assert answer.headers["content-disposition"] == 'attachment; filename="bump-r01c02.obj"'
    assert answer.headers["content-type"] == "text/plain; charset=utf-8"
    # The file says which tile of which wall it is.
    first_line = answer.text.partition("\n")[0]
    assert first_line.startswith("#") and "r01c02" in first_line and "bump" in first_line


@pytest.mark.parametrize(
    "place",
    [{"row": 2, "column": 0}, {"row": 0, "column": -1}, {"row": "0", "column": 0}, {"row": 0}],
    ids=str,
)
def test_a_tile_that_is_not_on_the_wall_is_refused(
    client: TestClient, place: dict[str, Any]
) -> None:
    relief = loaded(client)
    answer = client.post(TILE, json={"relief_id": relief["relief_id"], "job": JOB, **place})
    message = refusal(answer, 400, "tessellations_tile_unknown")
    assert message == "That tile is not on this wall."


@pytest.mark.parametrize(
    "job",
    [{**JOB, "design": "cleat"}, {**JOB, "wall_width_mm": 5, "coil_mm": 99}],
    ids=["found-by-the-tile-maker", "numbers-their-boxes-do-not-take"],
)
@pytest.mark.parametrize("route", [TILE, EXPORT])
def test_a_wall_with_a_problem_gives_no_tile_and_no_save(
    client: TestClient, tmp_path: Path, route: str, job: dict[str, Any]
) -> None:
    relief = loaded(client)
    body = {"relief_id": relief["relief_id"], "job": job}
    problems = client.post(PLAN, json=body).json()["problems"]
    assert problems
    answer = client.post(route, json={**body, "row": 0, "column": 0, "folder": str(tmp_path)})
    # The first problem is the sentence, and the rest ride along.
    assert refusal(answer, 400, "tessellations_wall_blocked") == problems[0]
    assert answer.json()["detail"]["data"] == {"problems": problems}
    assert list(tmp_path.iterdir()) == []


def test_a_name_in_other_letters_still_downloads(client: TestClient) -> None:
    relief = loaded(client, "花瓶 Blüte.obj")
    assert relief["name"] == "花瓶 Blüte"
    body = {"relief_id": relief["relief_id"], "job": JOB}
    plan = client.post(PLAN, json=body).json()
    # The tile maker keeps a name's own letters in the names of its files.
    stem = rt._file_stem(relief["name"])
    assert not stem.isascii()
    assert plan["stem"] == stem and plan["folder_name"] == f"{stem}-2x2-flat"
    answer = client.post(TILE, json={**body, "row": 0, "column": 0})
    assert answer.status_code == 200, answer.text
    # A header holds plain letters only: the true name rides in the form browsers read.
    header = answer.headers["content-disposition"]
    assert header.isascii() and header.startswith('attachment; filename="')
    assert header.endswith("; filename*=UTF-8''" + quote(f"{stem}-r01c01.obj"))


# ---------------------------------------------------------------- every tile


def save(client: TestClient, relief: dict[str, Any], folder: Path | str, **more: Any) -> Any:
    body = {"relief_id": relief["relief_id"], "job": JOB, "file_type": "obj", "folder": str(folder)}
    return client.post(EXPORT, json={**body, **more})


def test_a_save_writes_every_tile_the_sheet_and_the_picture_into_a_new_folder(
    client: TestClient, tmp_path: Path
) -> None:
    relief = loaded(client)
    plan = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": JOB}).json()
    chosen = tmp_path / "Clayline tiles"
    assert not chosen.exists()

    answer = save(client, relief, chosen)
    assert answer.status_code == 200, answer.text
    started = answer.json()
    assert started["schema"] == "clayline.ui.tessellations-export.v1"
    assert started["folder"] == str(chosen / plan["folder_name"]) and started["total"] == 4

    status = follow(client, started["export_id"])
    assert status == {
        "schema": "clayline.ui.tessellations-export-status.v1",
        "state": "finished",
        "done": 4,
        "total": 4,
        "folder": started["folder"],
        "sheet": status["sheet"],
        "picture": status["picture"],
        "message": None,
        # No print files were asked for, so none is spoken of.
        "print_files": None,
    }
    tiles = {f"{plan['stem']}-{name}.obj" for row in plan["names"] for name in row}
    assert len(tiles) == 4
    folder = Path(started["folder"])
    assert {path.name for path in folder.iterdir()} == tiles | {status["sheet"], status["picture"]}
    assert status["sheet"].endswith(".html") and status["picture"].endswith(".png")
    # A saved tile is the tile the page downloads one at a time.
    one = client.post(
        TILE, json={"relief_id": relief["relief_id"], "job": JOB, "row": 0, "column": 0}
    )
    assert (folder / "bump-r01c01.obj").read_bytes() == one.content
    # A finished save can still be asked about.
    assert client.get(f"{EXPORT}/{started['export_id']}").json() == status


def test_a_second_save_never_lands_in_a_folder_that_holds_anything(
    client: TestClient, tmp_path: Path
) -> None:
    relief = loaded(client)
    first = save(client, relief, tmp_path, file_type="stl").json()
    assert follow(client, first["export_id"])["state"] == "finished"
    before = {path.name: path.read_bytes() for path in Path(first["folder"]).iterdir()}
    assert sum(name.endswith(".stl") for name in before) == 4

    second = save(client, relief, tmp_path).json()
    assert second["folder"] == first["folder"] + "-2"
    assert follow(client, second["export_id"])["state"] == "finished"
    # The first set is as it was written, and the two never mix.
    assert {path.name: path.read_bytes() for path in Path(first["folder"]).iterdir()} == before
    assert sum(path.suffix == ".obj" for path in Path(second["folder"]).iterdir()) == 4
    assert sorted(path.name for path in tmp_path.iterdir()) == ["bump-2x2-flat", "bump-2x2-flat-2"]


def test_a_save_passes_over_a_name_already_taken_and_uses_an_empty_folder(
    client: TestClient, tmp_path: Path
) -> None:
    relief = loaded(client)
    (tmp_path / "bump-2x2-flat").mkdir()
    (tmp_path / "bump-2x2-flat" / "notes.txt").write_text("mine")
    # A file of the next name is in the way too; an empty folder is free to use.
    (tmp_path / "bump-2x2-flat-2").write_text("mine too")
    (tmp_path / "bump-2x2-flat-3").mkdir()

    started = save(client, relief, tmp_path).json()
    assert started["folder"] == str(tmp_path / "bump-2x2-flat-3")
    assert follow(client, started["export_id"])["state"] == "finished"
    assert [path.name for path in (tmp_path / "bump-2x2-flat").iterdir()] == ["notes.txt"]
    assert (tmp_path / "bump-2x2-flat" / "notes.txt").read_text() == "mine"
    assert (tmp_path / "bump-2x2-flat-2").read_text() == "mine too"


def test_a_save_into_the_home_folder_by_its_short_name(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    relief = loaded(client)
    started = save(client, relief, "~/Documents/Clayline tiles").json()
    assert started["folder"] == str(tmp_path / "Documents" / "Clayline tiles" / "bump-2x2-flat")
    assert follow(client, started["export_id"])["state"] == "finished"
    assert len(list(Path(started["folder"]).glob("*.obj"))) == 4


def test_a_folder_that_cannot_be_written_is_refused_and_the_next_save_still_starts(
    client: TestClient, tmp_path: Path
) -> None:
    relief = loaded(client)
    (tmp_path / "a-file").write_text("not a folder")
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o500)
    # A folder under a file, a name with no place of its own, and no folder at all.
    folders: list[Any] = [str(tmp_path / "a-file" / "tiles"), "tiles", "", None, 7]
    if not os.access(locked, os.W_OK):
        folders.append(str(locked))
    try:
        for folder in folders:
            refused = client.post(
                EXPORT, json={"relief_id": relief["relief_id"], "job": JOB, "folder": folder}
            )
            message = refusal(refused, 400, "tessellations_folder_unwritable")
            assert "folder" in message and "/" not in message
    finally:
        locked.chmod(0o700)
    assert sorted(path.name for path in tmp_path.iterdir()) == ["a-file", "locked"]
    assert list(locked.iterdir()) == []

    started = save(client, relief, tmp_path / "tiles")
    assert started.status_code == 200, started.text
    assert follow(client, started.json()["export_id"])["state"] == "finished"


def test_a_save_can_be_stopped_and_a_second_waits_its_turn(
    client: TestClient, tmp_path: Path, held: threading.Event
) -> None:
    relief = loaded(client)
    started = save(client, relief, tmp_path).json()
    folder = Path(started["folder"])

    # One tile is down and the next is being made.
    status = follow(client, started["export_id"], lambda status: status["done"] == 1)
    assert (status["state"], status["total"], status["message"]) == ("running", 4, None)
    assert status["sheet"] is None and status["picture"] is None

    busy = save(client, relief, tmp_path / "another")
    assert "still saving" in refusal(busy, 409, "tessellations_export_busy")
    assert not (tmp_path / "another").exists()

    stopping = client.post(f"{EXPORT}/{started['export_id']}/stop")
    assert stopping.status_code == 200
    assert stopping.json() == status
    held.set()

    # The tile being written was finished, and nothing after it was begun.
    stopped = follow(client, started["export_id"])
    assert (stopped["state"], stopped["done"], stopped["message"]) == ("stopped", 2, None)
    assert stopped["sheet"] is None and stopped["picture"] is None
    assert sorted(path.name for path in folder.iterdir()) == ["bump-r01c01.obj", "bump-r01c02.obj"]
    assert [path.name for path in tmp_path.iterdir()] == [folder.name]

    # With that one over, the next has its turn, beside the tiles left behind.
    after = save(client, relief, tmp_path)
    assert after.status_code == 200, after.text
    assert after.json()["folder"] == str(folder) + "-2"
    assert follow(client, after.json()["export_id"])["state"] == "finished"
    assert len(list(folder.iterdir())) == 2


def test_stopping_as_the_last_tile_lands_lets_the_sheet_follow(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    relief = loaded(client)
    last, go = threading.Event(), threading.Event()
    real = rt.build_tile

    def build(plan: rt.WallPlan, row: int, column: int) -> rt.TileMesh:
        if (row, column) == (1, 1):
            last.set()
            assert go.wait(30.0)
        return real(plan, row, column)

    monkeypatch.setattr(rt, "build_tile", build)
    started = save(client, relief, tmp_path).json()
    assert last.wait(30.0)
    assert client.post(f"{EXPORT}/{started['export_id']}/stop").json()["state"] == "running"
    go.set()
    status = follow(client, started["export_id"])
    assert (status["state"], status["done"]) == ("finished", 4)
    assert (Path(started["folder"]) / status["sheet"]).is_file()


def test_the_picture_a_save_ends_with_and_the_pages_own_take_turns(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    relief = loaded(client)
    closing, go, waiting = threading.Event(), threading.Event(), threading.Event()
    real_look, real_plan = rt.wall_look, rt.plan_wall
    order: list[str] = []

    def look(plan: rt.WallPlan, **options: Any) -> dict[str, Any]:
        # The save is of the wall 160 wide; the page then asks about one 200 wide.
        if plan.job.wall_width_mm == 200:
            order.append("the page's begins")
            return real_look(plan, **options)
        order.append("the save's begins")
        closing.set()
        assert go.wait(30.0)
        made = real_look(plan, **options)
        order.append("the save's ends")
        return made

    def plan_wall(relief: rt.Relief, job: rt.TileJob) -> rt.WallPlan:
        if job.wall_width_mm == 200:
            waiting.set()
        return real_plan(relief, job)

    monkeypatch.setattr(rt, "wall_look", look)
    monkeypatch.setattr(rt, "plan_wall", plan_wall)
    started = save(client, relief, tmp_path).json()
    assert closing.wait(30.0)
    wider = {"relief_id": relief["relief_id"], "job": {**JOB, "wall_width_mm": 200}}
    with ThreadPoolExecutor(1) as pool:
        asked = pool.submit(client.post, PLAN, json={**wider, "picture": True})
        assert waiting.wait(30.0)
        # Long enough for a picture that did not wait its turn to have begun.
        time.sleep(0.2)
        go.set()
        plan = asked.result(30.0).json()
    assert plan["picture"].startswith("data:image/png;base64,")
    assert order == ["the save's begins", "the save's ends", "the page's begins"]
    assert follow(client, started["export_id"])["state"] == "finished"


@pytest.mark.parametrize(
    ("failure", "done", "sentence"),
    [
        pytest.param(
            RuntimeError("the tile maker's own words for what went wrong"),
            1,
            "Clayline couldn't draw tile r01c02. The tiles before it are in the folder.",
            id="a-tile-cannot-be-drawn",
        ),
        pytest.param(
            OSError(28, "No space left on device"),
            1,
            "Clayline couldn't write into that folder. "
            "Check that the disk has room, then save again.",
            id="the-disk-is-full",
        ),
    ],
)
def test_a_save_that_fails_says_so_in_words_of_its_own(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: Exception,
    done: int,
    sentence: str,
) -> None:
    relief = loaded(client)
    real = rt.build_tile

    def build(plan: rt.WallPlan, row: int, column: int) -> rt.TileMesh:
        if (row, column) == (0, 1):
            raise failure
        return real(plan, row, column)

    monkeypatch.setattr(rt, "build_tile", build)
    started = save(client, relief, tmp_path).json()
    status = follow(client, started["export_id"])
    assert (status["state"], status["done"], status["total"]) == ("failed", done, 4)
    assert status["message"] == sentence
    assert status["sheet"] is None and status["picture"] is None
    # A failed save is over: the next one is not kept waiting.
    monkeypatch.setattr(rt, "build_tile", real)
    again = save(client, relief, tmp_path).json()
    assert follow(client, again["export_id"])["state"] == "finished"


def test_a_save_clayline_no_longer_has_is_a_404_with_its_code(client: TestClient) -> None:
    for answer in (
        client.get(f"{EXPORT}/export_never_started"),
        client.post(f"{EXPORT}/export_never_started/stop"),
    ):
        message = refusal(answer, 404, "tessellations_export_expired")
        assert message.startswith("Clayline no longer has that save.")


def test_only_the_last_few_saves_can_still_be_asked_about(
    client: TestClient, tmp_path: Path
) -> None:
    relief = loaded(client)
    one_tile = {"job": {**JOB, "columns": 1, "rows": 1}}
    saves = []
    for _ in range(5):
        started = save(client, relief, tmp_path, **one_tile).json()
        assert follow(client, started["export_id"])["state"] == "finished"
        saves.append(started["export_id"])
    assert client.get(f"{EXPORT}/{saves[0]}").status_code == 404
    assert all(client.get(f"{EXPORT}/{kept}").status_code == 200 for kept in saves[1:])
    assert len(list(tmp_path.iterdir())) == 5


# ---------------------------------------------------------------- print files

# What Mesh Mode's page, left the way it starts, says it would ask for a wall
# tile (wallTileRequests in weave.js), less its supports, which start off.
MESH_MODE_ASKS: dict[str, Any] = {
    "slice": {
        "nozzle": 5,
        "layer_height": 1.5,
        "first_layer_height": 1.5,
        "sample_spacing": 1,
        "bead_width": 5,
        "layer_range": None,
    },
    "path": {
        "quality": "settle",
        "pattern": {
            "schema": "clayline.weave-pattern",
            "version": 1,
            "name": "flat",
            "seed": None,
            "interpolation": "monotone_cubic_periodic",
            "wave": [{"u": 0, "value": 0}, {"u": 0.5, "value": 0}],
            "extrusion": [{"u": 0, "value": 1}, {"u": 0.5, "value": 1}],
            "settings": {
                "amplitude": 1,
                "wavelength": 17.5,
                "twist": 0,
                "extrusion_phase_offset": 0,
                "z_blend": False,
                "follow_top_edge": True,
                "level_rim": True,
                "bottom_layers": 0,
                "seam": "chained",
                "pinned_seam_angle": 0,
                "overlap_fraction": 0.2,
                "wavelength_follows_nozzle": True,
                "wave_on": False,
            },
        },
        "profile": "potterbot-xl",
        "flow_multiplier": 1,
        "start_charge_e": None,
        "lead_in": {"laps": 2, "clearance_mm": 15},
        "keep_clay_flowing": True,
        "reproducible": True,
        "layer_range": None,
        "island_range_auto": False,
    },
}


# The cleat tile has to be tall enough for its rail, so its wall is the wider one.
@pytest.mark.parametrize(("design", "width"), [("flat", 60.0), ("cleat", 135.0)])
def test_a_tiles_print_file_is_the_one_mesh_mode_gives_the_same_tile(
    client: TestClient, tmp_path: Path, design: str, width: float
) -> None:
    relief = loaded(client)
    job = {"wall_width_mm": width, "columns": 1, "rows": 1, "design": design}
    answer = client.post(
        EXPORT,
        json={
            "relief_id": relief["relief_id"],
            "job": job,
            "folder": str(tmp_path),
            "print_files": MESH_MODE_ASKS,
        },
    )
    assert answer.status_code == 200, answer.text
    started = answer.json()
    status = follow(client, started["export_id"])
    assert status["state"] == "finished", status
    assert status["print_files"]["made"] == 1 and status["print_files"]["without"] == []
    folder = Path(started["folder"])
    tile, saved = folder / "bump-r01c01.obj", folder / "bump-r01c01.gcode"
    assert {path.name for path in folder.iterdir()} == {
        tile.name,
        saved.name,
        status["sheet"],
        status["picture"],
    }

    # Mesh Mode, handed the saved tile where it stands and asked the same things.
    wall = client.get("/api/tessellations/defaults").json()["job"]
    mesh = client.post(
        "/api/weave/mesh",
        params={"filename": tile.name, "profile": wall["profile"], "up": "z", "scale": "1"},
        content=tile.read_bytes(),
        headers=RAW,
    )
    assert mesh.status_code == 200, mesh.text
    sliced = client.post(
        "/api/weave/slice",
        json={
            **MESH_MODE_ASKS["slice"],
            "bead_width": wall["coil_mm"],
            "layer_height": wall["layer_mm"],
            "mesh_id": mesh.json()["mesh_id"],
        },
    )
    assert sliced.status_code == 200, sliced.text
    path = client.post(
        "/api/weave/modulate",
        json={**MESH_MODE_ASKS["path"], "slice_id": sliced.json()["slice_id"]},
    )
    assert path.status_code == 200, path.text
    final = client.post("/api/weave/finalize", json={"prepared_id": path.json()["prepared_id"]})
    assert final.status_code == 200, final.text
    assert final.json()["exportable"] is True
    theirs = client.get(final.json()["gcode_url"])
    assert theirs.status_code == 200
    assert theirs.content == saved.read_bytes()
    # And under the name Mesh Mode would save it by.
    assert f'filename="{saved.name}"' in theirs.headers["content-disposition"]
    # Which tiles carry a warning is what Mesh Mode's own final check says.
    assert status["print_files"]["warned"] == (["r01c01"] if final.json()["warnings"] else [])


def _header(print_file: Path) -> dict[str, str]:
    """The settings a print file says, at its head, that it was made with."""

    said = {}
    for line in print_file.read_text(encoding="utf-8").splitlines():
        if line.startswith("; CLAYLINE_HEADER_END"):
            break
        if line.startswith("; ") and "=" in line:
            key, value = line[2:].split("=", 1)
            said[key] = value
    return said


@pytest.mark.parametrize(
    ("mesh_mode", "first_layer", "spacing"),
    [
        # Mesh Mode set for another coil and layer: what was typed for those is let go.
        pytest.param({"bead_width": 5, "layer_height": 1.5}, 2.0, 1.0, id="set-for-another-coil"),
        # Mesh Mode set for this wall's coil and layer: the potter's two numbers stand.
        pytest.param({"bead_width": 6, "layer_height": 2}, 1.2, 0.7, id="set-for-this-coil"),
    ],
)
def test_a_wall_drawn_for_its_own_coil_and_layer_is_printed_at_them(
    client: TestClient,
    tmp_path: Path,
    mesh_mode: dict[str, float],
    first_layer: float,
    spacing: float,
) -> None:
    relief = loaded(client)
    job = {
        "wall_width_mm": 60,
        "columns": 1,
        "rows": 1,
        "design": "flat",
        "coil_mm": 6,
        "layer_mm": 2,
    }
    asked = {
        **MESH_MODE_ASKS,
        "slice": {
            **MESH_MODE_ASKS["slice"],
            **mesh_mode,
            "first_layer_height": 1.2,
            "sample_spacing": 0.7,
        },
    }
    started = client.post(
        EXPORT,
        json={
            "relief_id": relief["relief_id"],
            "job": job,
            "folder": str(tmp_path),
            "print_files": asked,
        },
    ).json()
    status = follow(client, started["export_id"])
    assert status["state"] == "finished" and status["print_files"]["made"] == 1, status

    said = _header(Path(started["folder"]) / "bump-r01c01.gcode")
    assert float(said["bead_width_mm"]) == 6.0
    assert float(said["layer_height_mm"]) == 2.0
    assert float(said["parameter.first_layer_height_mm"]) == first_layer
    assert float(said["parameter.sample_spacing_mm"]) == spacing
    # The tile is the model the print file names, at the size its file holds.
    assert said["parameter.source_mesh"] == "bump-r01c01.obj"
    assert float(said["parameter.source_scale"]) == 1.0
    assert (
        said["profile_name"] == client.get("/api/tessellations/defaults").json()["job"]["profile"]
    )


def _engine_asked(monkeypatch: pytest.MonkeyPatch, **answers: Any) -> dict[str, Any]:
    """Stand in for Mesh Mode's four steps and keep what each was asked."""

    from types import SimpleNamespace

    from clayline.webui import app as studio

    seen: dict[str, Any] = {}

    def load(body: bytes, query: dict[str, Any], profile: Any = None) -> Any:
        seen["mesh"] = (body, dict(query))
        return "the mesh", {}

    def slice_(mesh: Any, payload: dict[str, Any], profile: Any = None) -> Any:
        seen["slice"] = (mesh, dict(payload))
        return "the slice", {"island_emergence": answers.get("island_emergence")}

    def path(sliced: Any, payload: dict[str, Any], *more: Any) -> Any:
        seen["path"] = (sliced, dict(payload))
        return "the path", {}

    def final(prepared: Any, payload: dict[str, Any]) -> Any:
        seen["final"] = (prepared, dict(payload))
        if "support_error" in answers:
            return None, {"support_error": answers["support_error"], "warnings": []}
        made = SimpleNamespace(emission=SimpleNamespace(gcode="G1 X1 Y1\n"))
        return made, {"warnings": [{"code": "overhang"}] * answers.get("warnings", 0)}

    monkeypatch.setattr(studio, "_load_weave_mesh_payload", load)
    monkeypatch.setattr(studio, "_slice_weave_mesh_payload", slice_)
    monkeypatch.setattr(studio, "_modulate_weave_payload", path)
    monkeypatch.setattr(studio, "_finalize_weave_payload", final)
    return seen


# A potter's Mesh Mode as a pot left it: everything a wall tile must not inherit.
_LEFT_BY_A_POT: dict[str, Any] = {
    "slice": {
        **MESH_MODE_ASKS["slice"],
        "mesh_id": "mesh_of_the_pot",
        "restore_id": "restore_of_the_pot",
        "top_layer": "below",
        "island_stop": False,
        "layer_range": [2, 4],
        "hollows": "ignore",
        "z_blend": True,
        "supports_enabled": True,
    },
    "path": {
        **MESH_MODE_ASKS["path"],
        "slice_id": "slice_of_the_pot",
        "restore_id": "restore_of_the_pot",
        "verify_supported_restore": True,
        "island_stop": False,
        "layer_range": [2, 4],
        "island_range_auto": True,
        "quality": "drag",
        "reproducible": False,
        "job_id": "the pot's own",
        "prime_mm": 3,
        "flow_multiplier": 1.25,
        "keep_clay_flowing": False,
        "support_settings": {"enabled": True},
    },
}


def test_a_print_file_is_asked_for_the_walls_printer_coil_and_layer_and_the_whole_tile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from clayline.webui import app as studio

    seen = _engine_asked(monkeypatch, warnings=2)

    made = studio.wall_tile_print_file(
        b"the tile's file",
        "bump-r01c01.obj",
        profile="potterbot-xl",
        coil_mm=5.0,
        layer_mm=1.5,
        asked=_LEFT_BY_A_POT,
    )

    assert made == (b"G1 X1 Y1\n", 2)
    # The tile stands as its file has it, whatever the last model was turned to.
    assert seen["mesh"] == (
        b"the tile's file",
        {
            "filename": "bump-r01c01.obj",
            "profile": "potterbot-xl",
            "up": "z",
            "scale": "1",
            "scale_x": "1",
            "scale_y": "1",
            "scale_z": "1",
            "offset_x": "0",
            "offset_y": "0",
            "rotation_deg": "0",
            "rotation_x_deg": "0",
            "rotation_y_deg": "0",
        },
    )
    # The potter's own choices pass; nothing of the pot's session or range does.
    assert seen["slice"] == (
        "the mesh",
        {
            "nozzle": 5,
            "first_layer_height": 1.5,
            "sample_spacing": 1,
            "hollows": "ignore",
            "z_blend": True,
            "supports_enabled": True,
            "bead_width": 5.0,
            "layer_height": 1.5,
            "layer_range": None,
        },
    )
    asked = _LEFT_BY_A_POT["path"]
    assert seen["path"] == (
        "the slice",
        {
            "pattern": asked["pattern"],
            "flow_multiplier": 1.25,
            "start_charge_e": None,
            "lead_in": {"laps": 2, "clearance_mm": 15},
            "keep_clay_flowing": False,
            "support_settings": {"enabled": True},
            "quality": "settle",
            "reproducible": True,
            "layer_range": None,
            "island_range_auto": False,
        },
    )
    assert seen["final"] == ("the path", {})


def test_a_wall_drawn_for_another_coil_is_sliced_at_its_own_not_mesh_modes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from clayline.webui import app as studio

    seen = _engine_asked(monkeypatch)

    studio.wall_tile_print_file(
        b"tile", "bump-r01c01.stl", profile="scara", coil_mm=6.0, layer_mm=2.0, asked=MESH_MODE_ASKS
    )

    # Mesh Mode is set for a 5 mm coil and 1.5 mm layers: the wall's two stand,
    # and the first layer and point spacing typed for the others are let go.
    assert seen["slice"][1] == {
        "nozzle": 5,
        "bead_width": 6.0,
        "layer_height": 2.0,
        "layer_range": None,
    }
    assert seen["mesh"][1]["profile"] == "scara"


@pytest.mark.parametrize(
    "answers",
    [
        pytest.param({"island_emergence": {"layer": 3}}, id="prints-in-separate-pieces"),
        pytest.param({"support_error": "the supports cannot be built"}, id="no-supports"),
    ],
)
def test_a_tile_mesh_mode_would_not_print_whole_gets_no_print_file(
    monkeypatch: pytest.MonkeyPatch, answers: dict[str, Any]
) -> None:
    from clayline.webui import app as studio

    seen = _engine_asked(monkeypatch, **answers)

    with pytest.raises(studio.WallTileNotPrinted):
        studio.wall_tile_print_file(
            b"tile",
            "bump-r01c01.obj",
            profile="potterbot-xl",
            coil_mm=5.0,
            layer_mm=1.5,
            asked=MESH_MODE_ASKS,
        )
    # A tile in separate pieces is given up before any path is worked out.
    assert ("path" in seen) is ("support_error" in answers)


def test_a_tile_with_no_print_file_keeps_its_own_file_and_is_named_when_the_save_ends(
    client: TestClient, tmp_path: Path
) -> None:
    relief = loaded(client)
    handed: list[tuple[Any, ...]] = []

    def print_file(content: bytes, name: str, **wall: Any) -> tuple[bytes, int]:
        handed.append((name, content, wall))
        if name == "bump-r01c02.obj":
            raise RuntimeError("the engine's own words about ring 7")
        return f"; {name}\n".encode(), 1 if name == "bump-r02c01.obj" else 0

    client.app.state.tessellations._print_file = print_file
    started = save(client, relief, tmp_path, print_files=MESH_MODE_ASKS).json()
    status = follow(client, started["export_id"])

    assert (status["state"], status["done"], status["message"]) == ("finished", 4, None)
    assert status["print_files"] == {"made": 3, "without": ["r01c02"], "warned": ["r02c01"]}
    assert "ring 7" not in json.dumps(status)
    folder = Path(started["folder"])
    assert sorted(path.name for path in folder.glob("*.gcode")) == [
        "bump-r01c01.gcode",
        "bump-r02c01.gcode",
        "bump-r02c02.gcode",
    ]
    assert (folder / "bump-r02c02.gcode").read_bytes() == b"; bump-r02c02.obj\n"
    # Every tile's own file is there, the one with no print file among them.
    assert len(list(folder.glob("*.obj"))) == 4
    # Each was handed the tile as saved, and the wall's own printer, coil and layer.
    wall = client.get("/api/tessellations/defaults").json()["job"]
    assert [name for name, _, _ in handed] == [
        f"bump-{name}.obj" for name in ("r01c01", "r01c02", "r02c01", "r02c02")
    ]
    for name, content, asked in handed:
        assert (folder / name).read_bytes() == content
        assert asked == {
            "profile": wall["profile"],
            "coil_mm": wall["coil_mm"],
            "layer_mm": wall["layer_mm"],
            "asked": MESH_MODE_ASKS,
        }
    sheet = (folder / status["sheet"]).read_text(encoding="utf-8")
    assert "This tile has no print file: <b>r01c02</b>." in sheet
    assert "Mesh Mode has a warning about this tile's print file: <b>r02c01</b>." in sheet
    assert "<b>bump-r01c01.gcode</b>" in sheet


def test_a_stopped_save_says_how_many_print_files_it_made(
    client: TestClient, tmp_path: Path, held: threading.Event
) -> None:
    relief = loaded(client)
    client.app.state.tessellations._print_file = lambda content, name, **wall: (b"; made\n", 0)
    started = save(client, relief, tmp_path, print_files=MESH_MODE_ASKS).json()
    follow(client, started["export_id"], lambda status: status["done"] == 1)
    assert client.post(f"{EXPORT}/{started['export_id']}/stop").status_code == 200
    held.set()
    status = follow(client, started["export_id"])
    assert status["state"] == "stopped"
    assert status["print_files"] == {"made": status["done"], "without": [], "warned": []}
    assert len(list(Path(started["folder"]).glob("*.gcode"))) == status["done"]


@pytest.mark.parametrize(
    "asked",
    [
        "yes",
        7,
        True,
        ["slice", "path"],
        {},
        {"slice": MESH_MODE_ASKS["slice"]},
        {"slice": MESH_MODE_ASKS["slice"], "path": {"quality": "settle"}},
        {"slice": None, "path": MESH_MODE_ASKS["path"]},
    ],
)
def test_print_files_asked_for_without_mesh_modes_settings_are_refused(
    client: TestClient, tmp_path: Path, asked: Any
) -> None:
    relief = loaded(client)
    refused = save(client, relief, tmp_path / "tiles", print_files=asked)
    message = refusal(refused, 400, "tessellations_print_settings_unreadable")
    assert message == (
        "Clayline couldn't read how Mesh Mode is set, so it can't make the print files. "
        "Try again, or turn Print files off."
    )
    # Nothing was started: no folder, and the next save is not kept waiting.
    assert not (tmp_path / "tiles").exists()
    started = save(client, relief, tmp_path / "tiles")
    assert started.status_code == 200, started.text
    assert follow(client, started.json()["export_id"])["print_files"] is None


# ------------------------------------------------- requests from another site


def test_a_save_asked_for_from_another_site_is_refused_and_writes_nothing(
    client: TestClient, tmp_path: Path
) -> None:
    relief = loaded(client)
    body = {"relief_id": relief["relief_id"], "job": JOB, "folder": str(tmp_path / "tiles")}

    # Another site, a page with no address of its own, and this address by another road.
    for origin in ("http://elsewhere.test", "null", "https://testserver", "http://testserver:81"):
        assert client.post(EXPORT, json=body, headers={"Origin": origin}).status_code == 403
    # The one kind of body a page on another site can send without asking first.
    form = client.post(EXPORT, content=json.dumps(body), headers={"Content-Type": "text/plain"})
    assert form.status_code == 415
    assert list(tmp_path.iterdir()) == []

    # The page's own request, from its own address, goes through.
    own = client.post(EXPORT, json=body, headers={"Origin": "http://testserver"})
    assert own.status_code == 200, own.text
    assert follow(client, own.json()["export_id"])["state"] == "finished"


def test_every_route_that_changes_anything_refuses_another_site(
    client: TestClient, tmp_path: Path, held: threading.Event
) -> None:
    relief = loaded(client)
    body = {"relief_id": relief["relief_id"], "job": JOB, "row": 0, "column": 0}
    kept = client.app.state.tessellations

    bare = client.post(RELIEF, params={"filename": "bump.obj"}, content=bump_obj())
    assert bare.status_code == 415
    upload = client.post(
        RELIEF, params={"filename": "bump.obj"}, content=bump_obj(), headers={**RAW, **ELSEWHERE}
    )
    assert upload.status_code == 403
    assert len(kept._reliefs) == 1
    for route in (PLAN, TILE):
        assert client.post(route, json=body, headers=ELSEWHERE).status_code == 403
        assert client.post(route, content=json.dumps(body)).status_code == 415

    # A save under way is not stopped from another site either.
    started = save(client, relief, tmp_path).json()
    follow(client, started["export_id"], lambda status: status["done"] == 1)
    stop = f"{EXPORT}/{started['export_id']}/stop"
    assert client.post(stop, headers=ELSEWHERE).status_code == 403
    held.set()
    assert follow(client, started["export_id"])["state"] == "finished"


def test_the_mac_app_holds_every_route_to_its_own_session_and_address(tmp_path: Path) -> None:
    origin = "http://127.0.0.1:9999"
    own = {"Origin": origin}
    client = TestClient(create_app(desktop_token="token", desktop_origin=origin))
    assert client.get("/api/tessellations/defaults").status_code == 401
    assert load(client).status_code == 401
    assert client.post(EXPORT, json={}, headers=own).status_code == 401

    client.cookies.set(SESSION_COOKIE, "token")
    assert client.get("/api/tessellations/defaults").status_code == 200
    # Without the app's own address, or with another, nothing is read.
    assert load(client).status_code == 403
    assert (
        client.post(
            RELIEF, params={"filename": "b.obj"}, content=bump_obj(), headers={**RAW, **ELSEWHERE}
        ).status_code
        == 403
    )
    answer = client.post(
        RELIEF, params={"filename": "bump.obj"}, content=bump_obj(), headers={**RAW, **own}
    )
    assert answer.status_code == 200, answer.text
    body = {"relief_id": answer.json()["relief_id"], "job": JOB, "row": 0, "column": 0}

    for route in (PLAN, TILE, EXPORT):
        for headers in ({}, ELSEWHERE, {"Origin": origin + "/"}):
            refused = client.post(route, json={**body, "folder": str(tmp_path)}, headers=headers)
            assert refused.status_code == 403
    assert list(tmp_path.iterdir()) == []
    assert client.post(PLAN, json=body, headers=own).status_code == 200
    assert client.post(TILE, json=body, headers=own).status_code == 200

    started = client.post(EXPORT, json={**body, "folder": str(tmp_path)}, headers=own)
    assert started.status_code == 200, started.text
    stop = f"{EXPORT}/{started.json()['export_id']}/stop"
    assert client.post(stop).status_code == 403
    assert client.post(stop, headers=ELSEWHERE).status_code == 403
    assert client.post(stop, headers=own).status_code == 200
    assert follow(client, started.json()["export_id"])["state"] in {"finished", "stopped"}
