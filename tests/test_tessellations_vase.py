"""Wall tiles print in Vase mode: one climbing line per tile.

Requested 2026-12-07: with Vase mode on in Mesh Mode, saving a Tessellations
wall made no print file for any plain tile.  A wall tile's waves run up its
face at the wavelength as it is, so their count round a lap need not be a
whole number, and Vase mode asked for one even with every Weave and Image
off.  Now a plain tile is one climbing spiral.

Requested later the same day: a wall tile whose Weaves or Images show was
refused in Vase mode.  Now it winds the plain tile's spiral with its face laid
on it as the layers lay it, and its back left as the plain tile's.

Every relief here is made in the test, and every wall is one or two tiles.
"""

from __future__ import annotations

import copy
import hashlib
import io
import re
import threading
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shapely
from fastapi.testclient import TestClient
from PIL import Image
from test_tessellations_api import EXPORT, MESH_MODE_ASKS, RAW, follow
from test_wall_pattern import moved, placed_once, sliced_tile, weave

import clayline as cl
from clayline import relief_tiles, weave_zblend
from clayline.wall_pattern import lays_anything, pattern_swing
from clayline.wave import preset_pattern
from clayline.weave_models import ExtraWeave, Pattern, WeaveSettings
from clayline.weave_workflow import finalize_weave_result, prepare_weave_result
from clayline.weave_zblend import build_zblend_path
from clayline.webui import tessellations_work
from clayline.webui.app import create_app, wall_tile_print_file
from clayline.webui.weave_payload import resolve_pattern

COIL = 5.0
LAYER = 1.5
MESH = Path(__file__).resolve().parent / "fixtures" / "mesh"
SINE = [
    {"u": 0, "value": 0},
    {"u": 0.25, "value": 1},
    {"u": 0.5, "value": 0},
    {"u": 0.75, "value": -1},
]
# Fired sizes of each one-tile wall: tall enough for a cleat's or a ledge's rail.
WALLS = {"flat": (120.0, 80.0), "cleat": (135.0, 90.0), "ledge": (110.0, 80.0)}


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


def vase(**settings: Any) -> dict[str, Any]:
    """What Mesh Mode's page asks with Vase mode on, and anything else changed."""

    asked = copy.deepcopy(MESH_MODE_ASKS)
    asked["slice"]["z_blend"] = True
    asked["path"]["pattern"]["settings"].update(z_blend=True, **settings)
    return asked


def one_tile(design: str = "flat", **job: Any) -> relief_tiles.WallPlan:
    width, height = WALLS[design]
    plan = relief_tiles.plan_wall(
        relief_tiles.blank_relief(height / width, name="blank"),
        relief_tiles.TileJob(
            wall_width_mm=width,
            columns=1,
            rows=1,
            coil_mm=COIL,
            layer_mm=LAYER,
            design=design,
            **job,
        ),
    )
    assert plan.ok and plan.job.design == design, plan.problems
    return plan


def printed(
    plan: relief_tiles.WallPlan, asked: dict[str, Any], *, plain: bool = True
) -> tuple[bytes, int]:
    """A tile's print file as a Tessellations save asks Mesh Mode for it.

    ``plain`` is a wall with no pattern of its own, whose save switches every
    Weave and Image off; without it the pattern goes as it is asked.
    """

    tile = relief_tiles.build_tile(plan, 0, 0)
    return wall_tile_print_file(
        relief_tiles.obj_text(tile, title="blank").encode("utf-8"),
        f"blank-{plan.tile_name(0, 0)}.obj",
        profile=plan.job.profile,
        coil_mm=plan.job.coil_mm,
        layer_mm=plan.job.layer_mm,
        asked=tessellations_work._print_request(asked, None) if plain else asked,
    )


_MOVE = re.compile(r"^(G[01]) ([^;]*); clayline kind=(\S+)(.*)$")


def moves(gcode: bytes | str) -> list[tuple[str, float, float, float, bool, str]]:
    """Every move of a print file: its kind, where it ends, whether it is the
    lead-in, and its note."""

    text = gcode.decode("utf-8") if isinstance(gcode, bytes) else gcode
    out: list[tuple[str, float, float, float, bool, str]] = []
    x = y = z = float("nan")
    for line in text.splitlines():
        found = _MOVE.match(line)
        if found is None:
            continue
        words = dict(re.findall(r"([XYZ])(-?\d+(?:\.\d+)?)", found.group(2)))
        x, y, z = (
            float(words.get(axis, value)) for axis, value in zip("XYZ", (x, y, z), strict=True)
        )
        note = re.search(r"note=(.*)$", found.group(4))
        out.append(
            (
                found.group(3),
                x,
                y,
                z,
                "role=lead_in" in found.group(4),
                note.group(1) if note else "",
            )
        )
    return out


def body(gcode: bytes | str) -> tuple[np.ndarray, list[str]]:
    """The tile's own clay, after the lead-in: x, y and height of every move laying
    it, and each one's note."""

    laid = [move for move in moves(gcode) if move[0] == "print" and not move[4]]
    return np.array([move[1:4] for move in laid]), [move[5] for move in laid]


def lap_below_gaps(points: np.ndarray, layer: float) -> np.ndarray:
    """How far each move above the first lap lies sideways from the clay a layer under it.

    A climbing lap rises a layer on its way round, so the clay under a move is
    the stretch of the line laid between three quarters of a layer and a layer
    and a quarter lower.  The level last lap round the top stands on the whole
    lap that climbed to it.  With the line only ever climbing each stretch is
    a run of moves, so its segments are the line itself.
    """

    z = points[:, 2]
    top = z[-1]
    gaps = []
    for index in np.flatnonzero(z >= z[0] + layer - 1e-9):
        level = z[index] == top
        low = np.searchsorted(z, z[index] - (1.0 if level else 1.25) * layer - 1e-9, side="left")
        high = (
            np.searchsorted(z, top, side="left")
            if level
            else np.searchsorted(z, z[index] - 0.75 * layer, side="right")
        )
        if high - low < 2:
            gaps.append(np.inf)
            continue
        start, end = points[low : high - 1, :2], points[low + 1 : high, :2]
        along = end - start
        length = np.einsum("ij,ij->i", along, along)
        t = np.divide(
            np.einsum("ij,ij->i", points[index, :2] - start, along),
            length,
            out=np.zeros_like(length),
            where=length > 1e-18,
        )
        nearest = start + np.clip(t, 0.0, 1.0)[:, None] * along
        gaps.append(float(np.min(np.hypot(*(nearest - points[index, :2]).T))))
    return np.asarray(gaps)


def assert_one_climbing_line(
    gcode: bytes, *, top: float | None = None, bottom_layers: int = 0
) -> np.ndarray:
    """The tile is one unbroken line that only ever climbs, each lap on the one below."""

    kinds = [move[0] for move in moves(gcode)]
    first_print = kinds.index("print")
    # Over its start, then clay all the way: nothing is lifted or carried across.
    assert all(kind != "print" for kind in kinds[:first_print])
    assert all(kind == "print" for kind in kinds[first_print:])
    points, notes = body(gcode)
    assert len(points) > 100
    rises = np.diff(points[:, 2])
    assert np.all(rises >= 0.0), "the line never steps down"
    assert points[0, 2] <= LAYER + 0.05
    if top is not None:
        # The top layer is the one nearest the tile's own top.
        assert abs(points[-1, 2] - top) <= LAYER / 2.0 + 1e-6
    # The first climbing lap starts on a level perimeter, even on an
    # open-bottom tile. With a floor it sits on that floor's top layer.
    base = LAYER * max(1, bottom_layers)
    perimeter = np.flatnonzero(np.asarray(notes) == "weave base perimeter")
    assert len(perimeter) >= 3
    assert np.all(points[perimeter, 2] == base)
    # A prime ramp can split moves at the start. The closing segment can
    # already carry the wall's note, at the same height as the perimeter.
    seam = np.searchsorted(points[:, 2], base, side="right") - 1
    assert perimeter[-1] <= seam <= perimeter[-1] + 1
    edge = points[perimeter[0] : seam + 1, :2]
    assert np.linalg.norm(edge[0] - edge[-1]) <= COIL / 2.0
    # Check support for the entire transition, including the part less
    # than a layer up which the ordinary lap-below measurement cannot see.
    climbing = points[(points[:, 2] > base) & (points[:, 2] <= base + LAYER), :2]
    assert len(climbing) > 0
    separation = shapely.distance(shapely.LineString(edge), shapely.points(climbing))
    assert separation.max() <= COIL / 2.0, separation.max()
    for index, (rise, note) in enumerate(zip(rises, notes[1:], strict=True), start=1):
        if points[index, 2] == points[-1, 2]:
            continue
        if note.startswith("bottom "):
            assert bottom_layers and points[index, 2] <= base
        elif note == "weave base perimeter":
            assert points[index, 2] == base
        else:
            # The wall, its clay ramping up at the start with no ring to do it.
            assert note in ("weave z-blend wall", "prime ramp"), note
            assert rise > 0.0 or points[index, 2] <= base, (index, points[index])
    # The remaining laps stand on the one under each, by half a coil at most.
    gaps = lap_below_gaps(points, LAYER)
    if bottom_layers >= 2:
        above = points[:, 2][points[:, 2] >= points[0, 2] + LAYER - 1e-9]
        gaps = gaps[above >= base + LAYER]
    assert gaps.max() <= COIL / 2.0, gaps.max()
    return points


# ------------------------------------------------------------ plain tiles


@pytest.mark.parametrize("design", ["flat", "cleat", "ledge"])
def test_a_plain_tile_prints_in_vase_mode_as_one_climbing_line(design: str) -> None:
    plan = one_tile(design)
    gcode, warnings = printed(plan, vase())

    assert warnings == 0
    # The tile stands on its left edge, so it rises as wide as the wall.
    assert_one_climbing_line(gcode, top=plan.tile_w)
    assert "note=weave z-blend wall" in gcode.decode("utf-8")


@pytest.mark.parametrize(
    "pattern",
    [
        pytest.param({}, id="every-weave-off"),
        # Mesh Mode's own first state: Weave 1 on, with the flat shape.
        pytest.param({"settings": {"wave_on": True}}, id="flat-weave-on"),
        pytest.param(
            {"wave": SINE, "name": "custom", "settings": {"wave_on": True, "amplitude": 0}},
            id="weave-on-no-depth",
        ),
    ],
)
def test_no_count_of_waves_is_read_for_a_tile_whose_weave_does_not_show(
    monkeypatch: pytest.MonkeyPatch, pattern: dict[str, Any]
) -> None:
    # A wall tile's count of waves round a lap need not be whole, and Vase mode
    # lays a whole one in its place.  Nothing shows of a weave like these, so
    # whatever stands in, the print file is the same to the byte.
    plan = one_tile("cleat")
    asked = vase()
    asked["path"]["pattern"].update({k: v for k, v in pattern.items() if k != "settings"})
    asked["path"]["pattern"]["settings"].update(pattern.get("settings", {}))
    files = {}
    for stand_in in (1, 9):
        read: list[int] = []

        def standing(
            ring: Any, settings: Any, stand_in: int = stand_in, read: list[int] = read
        ) -> int:
            read.append(stand_in)
            return stand_in

        monkeypatch.setattr(weave_zblend, "_wall_stand_in_count", standing)
        # With no pattern of its own the save switches Weave 1 off; the
        # others go to Mesh Mode as they are, Weave 1 on.
        files[stand_in] = printed(plan, asked, plain=not pattern)
        # The stand-in really was laid, lap after lap.
        assert len(read) > 10
    assert files[1] == files[9]
    assert_one_climbing_line(files[1][0], top=plan.tile_w)


def test_no_count_is_read_for_an_extra_weave_with_no_depth_or_a_count_kept_the_same(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The other two places a lap reads a count: each extra weave's own, and
    # where Keep the same number of waves starts Weave 1's.  Neither shows here.
    plan = one_tile("cleat")
    sliced = sliced_tile(plan, 0, 0)
    flat = preset_pattern("flat")
    still = ExtraWeave(
        wave=preset_pattern("triangle").wave,
        extrusion=flat.extrusion,
        amplitude=0.0,
        wavelength=7.0,
        twist=0.31,
        extrusion_phase_offset=0.07,
        name="triangle",
    )
    pattern = replace(
        flat,
        settings=replace(flat.settings, z_blend=True, hold_wave_count=True),
        extra_weaves=(still,),
        version=2,
    )
    assert not lays_anything(pattern)
    files = {}
    for stand_in in (1, 9):
        read: list[int] = []

        def standing(
            ring: Any, settings: Any, stand_in: int = stand_in, read: list[int] = read
        ) -> int:
            read.append(stand_in)
            return stand_in

        monkeypatch.setattr(weave_zblend, "_wall_stand_in_count", standing)
        result = finalize_weave_result(
            prepare_weave_result(sliced, pattern, reproducible=True, job_id="still")
        )
        files[stand_in] = (result.emission.gcode, len(result.warnings))
        # Weave 1's count, the extra weave's, and where the kept count starts.
        assert len(read) > 2 * len(sliced.layers)
    assert files[1] == files[9]
    assert_one_climbing_line(files[1][0].encode("utf-8"), top=plan.tile_w)


@pytest.mark.parametrize(("design", "columns"), [("flat", 2), ("cleat", 1), ("ledge", 1)])
def test_a_plain_wall_saved_with_vase_mode_on_gets_a_print_file_for_every_tile(
    client: TestClient, tmp_path: Path, design: str, columns: int
) -> None:
    width, height = WALLS[design]
    width *= columns
    # The wall's own Vase mode (requested 2026-12-08), with Mesh Mode's on too.
    job = {"wall_width_mm": width, "columns": columns, "rows": 1, "design": design, "vase": True}
    started = client.post(
        EXPORT,
        json={
            "blank": {"height_mm": height},
            "job": job,
            "folder": str(tmp_path),
            "print_files": vase(),
        },
    )
    assert started.status_code == 200, started.text
    status = follow(client, started.json()["export_id"])
    assert status["state"] == "finished", status
    assert status["print_files"]["made"] == columns and status["print_files"]["without"] == []
    saved = sorted(Path(started.json()["folder"]).glob("*.gcode"))
    assert len(saved) == columns
    for print_file in saved:
        gcode = print_file.read_bytes()
        assert "z_blend" in gcode.decode("utf-8")
        assert_one_climbing_line(gcode, top=width if columns == 1 else None)


# ----------------------------------------------- with Mesh Mode's other settings


@pytest.mark.parametrize(
    ("design", "job", "settings", "asked", "ring"),
    [
        # One bottom layer starts in its middle, so Mesh Mode leaves the
        # lead-in ring out and says so, as it does for any piece.
        pytest.param("flat", {"bottom_layers": 1}, {"bottom_layers": 1}, {}, False, id="bottom-1"),
        pytest.param("flat", {"bottom_layers": 2}, {"bottom_layers": 2}, {}, True, id="bottom-2"),
        pytest.param("flat", {"bottom_layers": 3}, {"bottom_layers": 3}, {}, True, id="bottom-3"),
        pytest.param("flat", {}, {}, {"lead_in": None}, False, id="pile-start"),
        pytest.param("flat", {}, {}, {"keep_clay_flowing": False}, True, id="clay-stops"),
        pytest.param(
            "cleat",
            {},
            {},
            {"keep_clay_flowing": False, "lead_in": None},
            False,
            id="cleat-clay-stops-pile-start",
        ),
        pytest.param("flat", {}, {"level_rim": False}, {}, True, id="no-level-rim"),
        pytest.param("flat", {"stand_on": "right"}, {}, {}, True, id="right-edge"),
        pytest.param("flat", {"stand_on": "bottom"}, {}, {}, True, id="bottom-edge"),
        pytest.param("flat", {"stand_on": "top"}, {}, {}, True, id="top-edge"),
        pytest.param("cleat", {"stand_on": "right"}, {}, {}, True, id="cleat-right-edge"),
        pytest.param("ledge", {"stand_on": "right"}, {}, {}, True, id="ledge-right-edge"),
        pytest.param(
            "flat",
            {},
            {},
            {"slice": {"supports_enabled": True}, "support_settings": {"enabled": True}},
            True,
            id="supports-on",
        ),
        pytest.param("flat", {}, {}, {"slice": {"hollows": "ignore"}}, True, id="hollows-ignored"),
    ],
)
def test_a_plain_tile_prints_in_vase_mode_with_mesh_modes_other_settings(
    design: str,
    job: dict[str, Any],
    settings: dict[str, Any],
    asked: dict[str, Any],
    ring: bool,
) -> None:
    plan = one_tile(design, **job)
    request = vase(**settings)
    request["slice"].update(asked.get("slice", {}))
    request["path"].update({key: value for key, value in asked.items() if key != "slice"})
    gcode, _warnings = printed(plan, request)

    text = gcode.decode("utf-8")
    bottom = settings.get("bottom_layers", 0)
    if bottom:
        assert f"note=bottom {bottom} of {bottom}" in text
    assert ("role=lead_in" in text) is ring
    # Standing on its left or right edge a tile rises as wide as it is, on its
    # bottom or top edge as tall.
    upright = job.get("stand_on", "left") in ("bottom", "top")
    assert_one_climbing_line(
        gcode, top=plan.tile_h if upright else plan.tile_w, bottom_layers=bottom
    )


@pytest.mark.parametrize(
    ("design", "settings"),
    [
        pytest.param("cleat", {"bottom_layers": 2}, id="cleat-bottom-2"),
        pytest.param("flat", {"bottom_layers": 2, "bottom_alternate": True}, id="alternate-bottom"),
    ],
)
def test_a_bottom_that_lifts_between_its_floors_lifts_no_more_in_vase_mode(
    design: str, settings: dict[str, Any]
) -> None:
    # A cleat tile's floor runs round its groove, and an alternating bottom
    # turns back on itself: each lifts between floors printed in layers too.
    # Vase mode adds no lift of its own, and above the bottom the wall climbs.
    # The wall's own bottom, as a save sends it, so the tile has room for it.
    plan = one_tile(design, bottom_layers=settings["bottom_layers"])
    asked = vase(**settings)
    layered = copy.deepcopy(asked)
    layered["slice"]["z_blend"] = False
    layered["path"]["pattern"]["settings"]["z_blend"] = False

    def lifts(gcode: bytes) -> int:
        kinds = [move[0] for move in moves(gcode)]
        return sum(kind != "print" for kind in kinds[kinds.index("print") :])

    spiral, _ = printed(plan, asked)
    in_layers, _ = printed(plan, layered)
    assert lifts(spiral) == lifts(in_layers)
    points, notes = body(spiral)
    wall = np.array([note == "weave z-blend wall" for note in notes])
    climbed = points[wall][points[wall][:, 2] > LAYER * (settings["bottom_layers"] + 1)]
    assert np.all(np.diff(climbed[:, 2]) > 0.0)
    assert np.all(np.diff(points[:, 2]) >= 0.0)


def square_picture() -> relief_tiles.Relief:
    """A light square on a dark ground: the tile's face is raised in the middle."""

    pixels = np.zeros((48, 72), dtype=np.uint8)
    pixels[12:36, 18:54] = 255
    out = io.BytesIO()
    Image.fromarray(pixels, mode="L").save(out, format="PNG")
    return relief_tiles.relief_from_image(out.getvalue(), name="picture")


def test_a_picture_relief_prints_in_vase_mode_as_one_climbing_line() -> None:
    plan = relief_tiles.plan_wall(
        square_picture(),
        relief_tiles.TileJob(
            wall_width_mm=120.0, columns=1, rows=1, coil_mm=COIL, layer_mm=LAYER, design="flat"
        ),
    )
    assert plan.ok, plan.problems
    gcode, _warnings = printed(plan, vase())
    assert_one_climbing_line(gcode, top=plan.tile_w)


def test_a_solid_or_filled_tile_is_refused_in_vase_mode_by_mesh_modes_own_sentence() -> None:
    plan = one_tile("flat")
    for interior in ("solid", "infill"):
        with pytest.raises(ValueError) as refused:
            printed(plan, vase(interior=interior))
        assert not isinstance(refused.value, AssertionError)
        words = str(refused.value)
        assert "Vase mode" in words or "vase mode" in words.lower(), words


# ------------------------------------- a wall tile in Mesh Mode with a pattern


# A clay track that swells the coil on the crests and thins it in the troughs.
RIDGE = [{"u": 0, "value": 0.7}, {"u": 0.25, "value": 1.4}, {"u": 0.5, "value": 0.7}]
WOVEN = {
    "wave": SINE,
    "name": "custom",
    "settings": {"wave_on": True, "amplitude": 1.5, "wavelength": 20, "twist": 0.13},
}


def with_pattern(asked: dict[str, Any], pattern: dict[str, Any]) -> dict[str, Any]:
    """``asked`` with these Weaves and Images on top of Mesh Mode's own pattern."""

    asked = copy.deepcopy(asked)
    mine = asked["path"]["pattern"]
    mine.update(copy.deepcopy({key: value for key, value in pattern.items() if key != "settings"}))
    mine["settings"].update(pattern.get("settings", {}))
    return asked


def in_layers(asked: dict[str, Any]) -> dict[str, Any]:
    """The same request with Vase mode off."""

    asked = copy.deepcopy(asked)
    asked["slice"]["z_blend"] = False
    asked["path"]["pattern"]["settings"]["z_blend"] = False
    return asked


def pictured(plan: relief_tiles.WallPlan, amplitude: float = 1.5) -> dict[str, Any]:
    """One Image laid once over the whole wall, as Mesh Mode's page sends it."""

    return {
        "images": [
            {
                "data_base64": placed_once(plan).images[0].data_base64,
                "placement": "once",
                "width_mm": plan.wall_w,
                "height_mm": plan.wall_h,
                "amplitude": amplitude,
                "enabled": True,
            }
        ]
    }


def roomy_tile(
    *patterns: dict[str, Any], design: str = "flat", **job: Any
) -> relief_tiles.WallPlan:
    """One tile drawn deep enough for each of these patterns, as its wall plans it."""

    swings = [pattern_swing(resolve_pattern(with_pattern(vase(), p)["path"])) for p in patterns]
    width, height = WALLS[design]
    plan = relief_tiles.plan_wall(
        relief_tiles.blank_relief(height / width, name="blank"),
        relief_tiles.TileJob(
            wall_width_mm=width,
            columns=1,
            rows=1,
            coil_mm=COIL,
            layer_mm=LAYER,
            design=design,
            swing_in_mm=max(swing[0] for swing in swings),
            swing_out_mm=max(swing[1] for swing in swings),
            **job,
        ),
    )
    assert plan.ok and plan.job.design == design, plan.problems
    return plan


_CLAY = re.compile(r"^G1 [^;]*E(-?\d+(?:\.\d+)?)[^;]*; clayline kind=print(?!.*role=lead_in)")


def clay(gcode: bytes) -> np.ndarray:
    """The clay laid by each of the tile's own moves, as ``body`` lists them."""

    totals = [
        float(found.group(1)) for found in map(_CLAY.match, gcode.decode().splitlines()) if found
    ]
    return np.diff(np.asarray(totals))


def at_own_place(ring: np.ndarray, values: np.ndarray, spots: np.ndarray) -> np.ndarray:
    """``values``, one for each sample of a ring's line of ``ring`` points, read at
    the place on that line nearest each of ``spots``."""

    start, run = ring[:-1], ring[1:] - ring[:-1]
    offset = spots[:, None, :] - start[None]
    t = np.clip(
        (offset * run[None]).sum(-1) / np.maximum((run * run).sum(-1), 1e-12)[None], 0.0, 1.0
    )
    gap = np.linalg.norm(offset - t[..., None] * run[None], axis=-1)
    piece = gap.argmin(axis=1)
    share = t[np.arange(len(spots)), piece][:, None]
    return values[piece] * (1.0 - share) + values[piece + 1] * share


@pytest.mark.parametrize(
    ("relief", "design", "job"),
    [
        pytest.param("blank", "flat", {"columns": 2}, id="flat-of-two"),
        pytest.param("blank", "cleat", {}, id="cleat"),
        pytest.param("blank", "flat", {"stand_on": "bottom"}, id="bottom-edge"),
        pytest.param("picture", "flat", {}, id="picture"),
    ],
)
def test_vase_mode_lays_a_wall_tiles_weaves_and_images_on_its_face_as_the_layers_do(
    relief: str, design: str, job: dict[str, Any]
) -> None:
    width, height = WALLS[design]
    columns = job.pop("columns", 1)
    plan = relief_tiles.plan_wall(
        square_picture() if relief == "picture" else relief_tiles.blank_relief(height / width),
        relief_tiles.TileJob(
            wall_width_mm=width * columns,
            columns=columns,
            rows=1,
            coil_mm=COIL,
            layer_mm=LAYER,
            design=design,
            **job,
        ),
    )
    assert plan.ok and plan.job.design == design, plan.problems
    sliced = sliced_tile(plan, 0, 0)
    rings = {ring.provenance.layer_index: ring for layer in sliced.layers for ring in layer.rings}
    flat = preset_pattern("flat")
    plain = build_zblend_path(sliced, replace(flat, settings=replace(flat.settings, z_blend=True)))
    assert len(plain.revolutions) == len(sliced.layers)
    for pattern in (weave(amplitude=2.0, twist=0.13), placed_once(plan)):
        on = replace(pattern, settings=replace(pattern.settings, z_blend=True))
        assert lays_anything(on)
        path = build_zblend_path(sliced, on)
        # The plain tile's own laps at its very heights: one unbroken climb.
        assert len(path.revolutions) == len(plain.revolutions)
        relief = most = 0.0
        for laid, bare in zip(path.revolutions, plain.revolutions, strict=True):
            assert [point.z for point in laid.points] == [point.z for point in bare.points]
            source = rings[laid.source_layer_index]
            target = rings[laid.target_layer_index]
            # The layer as the layered print lays it.
            layered = moved(
                source,
                pattern,
                layer_coordinate=source.provenance.layer_index + sliced.source_layer_start,
            )
            here = np.array(
                [(a.x - b.x, a.y - b.y) for a, b in zip(laid.points, bare.points, strict=True)]
            )
            # The back is never moved.
            back = (source.wall.weight == 0.0) & (target.wall.weight == 0.0)
            assert back.any() and np.all(here[back] == 0.0)
            # Each lap leaves its own layer as laid and climbs to the next one's,
            # never further from its own layer's face, where it is, than a
            # quarter coil.  Where it is: the plain lap at each sample, read on
            # its own layer's ring.  A relief changes each layer's ring near
            # the tile's edges, so a sample of one ring can sit up to 2.5 mm
            # along the face from the same sample of the next (measured
            # 2026-12-09), and a twisted weave moves that far along a whole
            # step; a blank tile's rings are all alike, and read the same
            # either way.
            assert np.allclose(here[0], layered[0], rtol=0.0, atol=1e-9)
            spot = np.array([(point.x, point.y) for point in bare.points])
            assert np.abs(here - at_own_place(source.points, layered, spot)).max() <= COIL / 4.0
            relief = max(relief, float(np.abs(here).max()))
            most = max(most, float(np.abs(layered).max()))
        # And the face carries the layers' relief.
        assert most >= 1.0 and relief >= 0.95 * most, (relief, most)


@pytest.mark.parametrize(
    ("which", "design", "job", "settings"),
    [
        pytest.param("weave", "flat", {}, {}, id="weave"),
        pytest.param("clay-track", "flat", {}, {}, id="clay-track"),
        pytest.param("image", "flat", {}, {}, id="image"),
        pytest.param("skip-layers", "flat", {}, {}, id="skip-layers"),
        pytest.param("weave", "flat", {}, {"bottom_layers": 2}, id="bottom-2"),
        pytest.param("weave", "cleat", {}, {}, id="cleat"),
        pytest.param("weave", "flat", {"stand_on": "bottom"}, {}, id="bottom-edge"),
    ],
)
def test_a_wall_tile_with_weaves_or_images_prints_in_vase_mode_with_its_face(
    which: str, design: str, job: dict[str, Any], settings: dict[str, Any]
) -> None:
    base = one_tile("flat")
    tracked = copy.deepcopy(WOVEN)
    tracked["extrusion"] = RIDGE
    skipping = copy.deepcopy(WOVEN)
    skipping["settings"].update(layer_skip_enabled=True, layer_skip_on=3, layer_skip_off=2)
    patterns = {
        "weave": WOVEN,
        "clay-track": tracked,
        "image": pictured(base),
        "skip-layers": skipping,
    }
    pattern = patterns[which]
    plan = roomy_tile(pattern, design=design, **job)
    asked = with_pattern(vase(**settings), pattern)
    spiral, warnings = printed(plan, asked, plain=False)
    layered, _ = printed(plan, in_layers(asked), plain=False)
    bare, _ = printed(plan, vase(**settings))
    assert warnings == 0

    # One unbroken line that only ever climbs, each lap on the one below.
    floors = settings.get("bottom_layers", 0)
    upright = job.get("stand_on", "left") in ("bottom", "top")
    climbing = assert_one_climbing_line(
        spiral, top=plan.tile_h if upright else plan.tile_w, bottom_layers=floors
    )
    # The wall's own moves, set beside the plain tile's: a bottom's floors are
    # laid inside the wall each lap stands beside, so they are left out.
    points, notes = body(spiral)
    plain, plain_notes = body(bare)
    assert np.array_equal(points, climbing)
    wall = np.array([not note.startswith("bottom ") for note in notes])
    plain_wall = np.array([not note.startswith("bottom ") for note in plain_notes])
    assert np.array_equal(points[wall][:, 2], plain[plain_wall][:, 2])
    # Smooth: no step of the wall much longer than the plain tile's.
    steps = np.hypot(*np.diff(points[wall][:, :2], axis=0).T)
    assert steps.max() <= 1.5 * np.hypot(*np.diff(plain[plain_wall][:, :2], axis=0).T).max()

    # The face is the coil furthest out from the wall, the back the coil
    # against it.  The tile's two edges run between them, each moved by its
    # share, and so may a cleat's groove: neither is read here.
    out, against = plain[:, 1].max() - COIL / 2.0, plain[:, 1].min() + COIL / 2.0
    low, high = plain[:, 0].min() + 1.0, plain[:, 0].max() - 1.0

    def sides(moves: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        inside = (moves[:, 0] > low) & (moves[:, 0] < high)
        return inside & (moves[:, 1] >= out), inside & (moves[:, 1] <= against)

    face, back = sides(plain[plain_wall])

    # The back is the plain tile's, coil and clay.
    assert np.array_equal(points[wall][back, :2], plain[plain_wall][back, :2])
    # Each wall move's clay, where the move before it is the wall's too.
    moves, plain_moves = np.flatnonzero(wall), np.flatnonzero(plain_wall)
    laid, plain_clay = clay(spiral), clay(bare)
    assert len(laid) == len(points) - 1 and len(plain_clay) == len(plain) - 1
    laid, plain_clay = laid[moves[1:] - 1], plain_clay[plain_moves[1:] - 1]
    joined = (np.diff(moves) == 1) & (np.diff(plain_moves) == 1)
    on_back, on_face = (side[1:] & side[:-1] & joined for side in (back, face))
    # The file writes the running total of clay to six places, so each move's
    # share can differ by the last of them.
    assert on_back.sum() > 100
    assert np.abs(laid[on_back] - plain_clay[on_back]).max() <= 1.5e-6

    # The face carries the relief, and it is the layered print's: between two
    # of its layers the line lies on the face they make, and never more than
    # a fraction of a coil off the nearer one.
    relief = np.abs(points[wall][face, 1] - plain[plain_wall][face, 1]).max()
    assert relief >= 1.0, relief
    lay, lay_notes = body(layered)
    lay = lay[[not note.startswith("bottom ") for note in lay_notes]]
    lay_face, _ = sides(lay)
    heights = np.unique(lay[:, 2])
    heights = heights[heights > floors * LAYER + 1e-6]
    profiles = {}
    for height in heights:
        here = lay[lay_face & (lay[:, 2] == height)]
        order = np.argsort(here[:, 0])
        profiles[height] = (here[order, 0], here[order, 1])
    between = nearest = 0.0
    compared = 0
    for x, y, z in points[wall][face]:
        under, over = heights[heights <= z + 1e-9], heights[heights >= z - 1e-9]
        if not len(under) or not len(over):
            continue
        under, over = under[-1], over[0]
        y_under = np.interp(x, *profiles[under])
        y_over = np.interp(x, *profiles[over])
        t = 0.0 if over == under else (z - under) / (over - under)
        between = max(between, abs(y - ((1.0 - t) * y_under + t * y_over)))
        nearest = max(nearest, abs(y - (y_under if t <= 0.5 else y_over)))
        compared += 1
    assert compared > 1000
    assert between <= 0.01, between
    assert nearest <= COIL / 4.0, nearest

    # The weave's clay track is laid on the face too.
    ratio = laid[on_face] / plain_clay[on_face]
    if which == "clay-track":
        assert ratio.min() <= 0.8 and ratio.max() >= 1.3, (ratio.min(), ratio.max())
    else:
        # Only the longer way round the relief adds clay.
        assert ratio.min() >= 1.0 - 1e-3, ratio.min()


def test_no_count_of_waves_is_read_for_a_wall_tiles_face_in_vase_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A tile with a wave, a clay track, an extra weave with clay of its own and
    # an Image: whatever whole count stands in on its laps, the file is the same.
    plan = one_tile("flat")
    sliced = sliced_tile(plan, 0, 0)
    sine = preset_pattern("sine")
    ridge = cl.extrusion_preset("ridge-boost", base=sine).extrusion
    extra = ExtraWeave(
        wave=preset_pattern("triangle").wave,
        extrusion=ridge,
        amplitude=1.0,
        wavelength=13.0,
        twist=0.21,
        extrusion_phase_offset=0.07,
        flow_lobes=1.2,
        name="triangle",
    )
    pattern = replace(
        sine,
        extrusion=ridge,
        settings=replace(
            sine.settings,
            amplitude=1.5,
            wavelength=20.0,
            twist=0.13,
            z_blend=True,
            hold_wave_count=True,
        ),
        extra_weaves=(extra,),
        # The Image 1.2 mm proud: its edge, over the two weaves, stays within
        # half a coil of the lap below wherever it falls on the laps (each
        # lap is read at its coil middle since 2026-12-10).
        images=placed_once(plan, amplitude=1.2).images,
        version=2,
    )
    assert lays_anything(pattern)
    files = {}
    for stand_in in (1, 9):
        read: list[int] = []

        def standing(
            ring: Any, settings: Any, stand_in: int = stand_in, read: list[int] = read
        ) -> int:
            read.append(stand_in)
            return stand_in

        monkeypatch.setattr(weave_zblend, "_wall_stand_in_count", standing)
        result = finalize_weave_result(
            prepare_weave_result(sliced, pattern, reproducible=True, job_id="face")
        )
        files[stand_in] = (result.emission.gcode, len(result.warnings))
        assert len(read) > 2 * len(sliced.layers)
    assert files[1] == files[9]
    assert_one_climbing_line(files[1][0].encode("utf-8"), top=plan.tile_w)


def mesh_mode(client: TestClient, plan: relief_tiles.WallPlan) -> str:
    """A wall tile opened in Mesh Mode and sliced there with Vase mode on."""

    tile = relief_tiles.build_tile(plan, 0, 0)
    loaded = client.post(
        "/api/weave/mesh",
        params={
            "filename": "blank-r01c01.obj",
            "profile": plan.job.profile,
            "up": "z",
            "scale": "1",
        },
        content=relief_tiles.obj_text(tile, title="blank").encode("utf-8"),
        headers=RAW,
    )
    assert loaded.status_code == 200, loaded.text
    sliced = client.post(
        "/api/weave/slice",
        json={
            **vase()["slice"],
            "bead_width": COIL,
            "layer_height": LAYER,
            "mesh_id": loaded.json()["mesh_id"],
        },
    )
    assert sliced.status_code == 200, sliced.text
    assert sliced.json()["capabilities"]["z_blend_eligible"] is True
    return sliced.json()["slice_id"]


def test_mesh_mode_winds_a_wall_tile_with_or_without_its_weaves_and_images(
    client: TestClient,
) -> None:
    base = one_tile("flat")
    plain = vase()["path"]["pattern"]
    default = copy.deepcopy(plain)
    default["settings"]["wave_on"] = True
    woven = with_pattern(vase(), WOVEN)["path"]["pattern"]
    # Skip layers: each lap's own scale carries how much of the face it is on.
    skipping = copy.deepcopy(woven)
    skipping["settings"].update(layer_skip_enabled=True, layer_skip_on=3, layer_skip_off=2)
    picture = with_pattern(vase(), pictured(base))["path"]["pattern"]
    plan = roomy_tile(WOVEN, pictured(base))
    slice_id = mesh_mode(client, plan)
    asked = vase()["path"]

    def modulate(pattern: dict[str, Any], quality: str = "settle") -> Any:
        return client.post(
            "/api/weave/modulate",
            json={**asked, "pattern": pattern, "quality": quality, "slice_id": slice_id},
        )

    for pattern in (plain, default, woven, skipping, picture):
        for quality in ("drag", "settle"):
            answer = modulate(pattern, quality)
            assert answer.status_code == 200, answer.text
            assert answer.json()["capabilities"]["z_blend_eligible"] is True
        final = client.post(
            "/api/weave/finalize", json={"prepared_id": answer.json()["prepared_id"]}
        )
        assert final.status_code == 200, final.text
        assert final.json()["exportable"] is True
        assert_one_climbing_line(client.get(final.json()["gcode_url"]).content, top=plan.tile_w)


# ------------------------------------------------- forms that are not wall tiles


# A small Vase mode cone, woven with an open bottom and plain with two
# floors. Both now close a level perimeter and taper the first climb's clay
# (2026-12-14). The climbing path and all moves above that lap are unchanged.
# The release stamp is set aside, with every other byte pinned.
VASE_FORM_SHA256 = {
    "woven": "64986f5653cf4334316f9c5e8b88b0950e918306dd04b78a259b72a988f08e95",
    "plain": "fd7a052e192293e0846cb2eb02b61ec63fb9a49d9d3163c9f759184747533cdd",
}


def test_a_vase_form_that_is_not_a_wall_tile_prints_to_the_byte_as_before() -> None:
    sliced = cl.load_mesh(MESH / "cone.obj").slice(
        layer_height=2.0, first_layer_height=2.0, sample_spacing=2.0, bead_width=5.0
    )
    sine = preset_pattern("sine")
    woven = Pattern(
        wave=sine.wave,
        extrusion=cl.extrusion_preset("ridge-boost", base=sine).extrusion,
        settings=WeaveSettings(
            amplitude=2.75,
            wavelength=18.0,
            twist=0.37,
            extrusion_phase_offset=0.19,
            z_blend=True,
            level_rim=True,
        ),
        name="vase-pin",
    )
    plain = replace(woven, settings=replace(woven.settings, wave_on=False, bottom_layers=2))
    for label, pattern in (("woven", woven), ("plain", plain)):
        result = finalize_weave_result(
            prepare_weave_result(sliced, pattern, reproducible=True, job_id="vase-pin")
        )
        text = result.emission.gcode.replace(
            f"; clayline_version={cl.__version__}\n", "; clayline_version=pinned\n", 1
        )
        assert hashlib.sha256(text.encode("utf-8")).hexdigest() == VASE_FORM_SHA256[label], label


def test_vase_mode_counts_skip_layers_and_fades_on_each_tile_as_it_climbs() -> None:
    """Vase mode climbs in one line with no layers to number from the wall,
    so Skip layers and fades counted along the wall (requested 2026-12-10)
    count on each tile there: the wall lays nothing tile by tile for them,
    and a tile handed them prints to the byte as one handed none."""

    skipping = copy.deepcopy(WOVEN)
    skipping["settings"].update(layer_skip_enabled=True, layer_skip_on=3, layer_skip_off=2)
    plan = roomy_tile(skipping)
    asked = with_pattern(vase(), skipping)
    along = copy.deepcopy(asked)
    along["path"]["wall_lay"] = {
        "weaves": ["across"],
        "images": [],
        "wall": [plan.wall_w, plan.wall_h],
        "note": "wall",
        "skips": {"weaves": ["wall"], "images": []},
    }
    assert printed(plan, along, plain=False) == printed(plan, asked, plain=False)

    # The wall's plan drops the choice in Vase mode, so nothing is laid tile
    # by tile and nothing more is said under the choice.
    from test_tessellations_patterns import weave as page_weave

    client = TestClient(create_app())
    body = {
        "blank": {"height_mm": 80.0},
        "job": {
            "wall_width_mm": 160,
            "columns": 2,
            "rows": 1,
            "design": "flat",
            "vase": True,
            "weave_skips": ["wall"],
        },
        "pattern": page_weave(layer_skip_enabled=True),
    }
    answer = client.post("/api/tessellations/plan", json=body).json()
    assert answer["ok"] is True, answer["problems"]
    assert "lay" not in answer
    # In layers the same wall counts them along the wall, tile by tile.
    body["job"]["vase"] = False
    answer = client.post("/api/tessellations/plan", json=body).json()
    assert answer["ok"] is True, answer["problems"]
    assert answer["lay"]["weaves"][0]["along"] is True
