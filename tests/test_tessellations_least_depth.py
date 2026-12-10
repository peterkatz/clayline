"""Depth, the shallowest wall: three follow-ups (docs/plan-size-fields-and-outline-shapes.md,
section 7; requested 2026-12-08: the shallowest wall covering possible).

- At the least depth every print file lays its Weaves' and Images' whole
  press-in, as deep as the wall shows it; where the face presses in towards
  the back, the coil below it that is nearest is the back's, and the wall
  says the step the print file says.
- A twisted weave on a picture tile prints in Vase mode at the least depth
  as it does with spare coils: no tile needs one for it.
- Wave depth on curves is taken at 1 on a blank wall, as the wall lays it,
  by the plan and by Mesh Mode's check of a saved tile alike, and every tile
  still gets its print file.
"""

from __future__ import annotations

import copy
import json
import re
import threading
from dataclasses import replace
from typing import Any

import numpy as np
import pytest
from test_wall_pattern import sliced_tile

from clayline import relief_tiles as rt
from clayline import tile_sag
from clayline.wall_pattern import SWING_TOLERANCE_MM, tile_swing, wall_swing
from clayline.wave import pattern_to_json, preset_pattern, wall_face_has_curves
from clayline.weave_models import ExtraWeave, Pattern

COIL = 5.0
LAYER = 1.5
WALL = {"wall_width_mm": 240.0, "columns": 2, "rows": 2, "joint_mm": 3.0}


def weaves(*more: dict[str, Any], **first: Any) -> Pattern:
    """Weave 1 a sine (or ``wave``), and each of ``more`` an extra weave on it."""

    base = preset_pattern(first.pop("wave", "sine"))
    sine = preset_pattern("sine").wave
    return replace(
        base,
        # Wave depth on curves is saved from the pattern's second version on.
        version=4,
        settings=replace(base.settings, **first),
        extra_weaves=tuple(ExtraWeave(**{"wave": sine, **extra}) for extra in more),
    )


def on_curves(lobes: float, coves: float) -> Pattern:
    """Two weaves turned opposite ways, Weave 1 with its own Wave depth on curves."""

    return weaves(
        {"amplitude": 4.0, "wavelength": 60.0, "rotate_deg": -61.9},
        wave="noise",
        amplitude=3.0,
        wavelength=30.0,
        rotate_deg=41.4,
        follow_lobes=lobes,
        follow_coves=coves,
    )


def as_sent(pattern: Pattern) -> dict[str, Any]:
    return json.loads(pattern_to_json(pattern))


def bumpy_relief() -> rt.Relief:
    """A relief with a round hill and a slope, so its tiles' faces have curves."""

    rows, columns = 36, 60
    y, x = np.mgrid[0:rows, 0:columns]
    heights = 0.6 * x / columns + 0.3 * y / rows
    heights += 0.6 * np.exp(-(((x - 30) / 9.0) ** 2 + ((y - 18) / 7.0) ** 2))
    heights = (heights - heights.min()) / (heights.max() - heights.min())
    return rt.Relief(heights=heights, aspect=2.0 / 3.0, depth_per_width=0.03, source="t", name="t")


def blank_plan(**job: Any) -> rt.WallPlan:
    job.setdefault("design", "flat")
    plan = rt.plan_wall(
        rt.blank_relief(160.0 / 240.0, name="blank"),
        rt.TileJob(**{**WALL, **job}, coil_mm=COIL, layer_mm=LAYER),
    )
    assert plan.ok, plan.problems
    return plan


def planned(
    job: dict[str, Any], pattern: Pattern | None = None, height: float = 160.0
) -> dict[str, Any]:
    from clayline.webui.tessellations_work import Tessellations

    payload: dict[str, Any] = {"blank": {"height_mm": height}, "job": job}
    if pattern is not None:
        payload["pattern"] = as_sent(pattern)
    return Tessellations().plan(payload)


# ------------------------------------------- the whole press-in at the least depth

LAYER_NOTE = re.compile(r"layer=(\d+)")


def printed_face(gcode: bytes, coil: float) -> np.ndarray:
    """Every point a flat tile's print file lays on its face, as how far the
    coil's middle stands out from the wall: read off its printed moves (the
    lead-in left out), its back being the line of clay nearest the wall, half
    a coil out, and its two turns at the tile's ends left out."""

    x = y = 0.0
    laid: list[tuple[float, float]] = []
    for raw in gcode.decode("utf-8").splitlines():
        if not raw.startswith(("G0", "G1")):
            continue
        move, _, note = raw.partition(";")
        words = {word[0]: float(word[1:]) for word in move.split()[1:] if word[0] in "XY"}
        x, y = words.get("X", x), words.get("Y", y)
        if "kind=print" in note and LAYER_NOTE.search(note) and "role=lead_in" not in note:
            laid.append((x, y))
    points = np.array(laid)
    back = float(points[:, 1].min())
    ends = float(points[:, 0].min()), float(points[:, 0].max())
    on_face = (points[:, 1] - back >= 0.75 * coil) & (points[:, 0] > ends[0] + 1e-6)
    on_face &= points[:, 0] < ends[1] - 1e-6
    return points[on_face, 1] - back + 0.5 * coil


@pytest.mark.parametrize(
    "name",
    [
        "some tiles: an Image, bottom edge",
        "some tiles: an Image, left edge",
        "some tiles: an Image, right edge",
        "every tile: a quarter-cycle Twist",
        "every tile: a Weave's ridges, bottom edge",
    ],
)
def test_every_print_file_lays_the_whole_press_in_the_wall_shows(
    name: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    # Images and Weaves pressing in, on tiles standing on their left, right
    # and bottom edges, at the depth the plan gives them.  Per tile, the
    # face's deepest point in its print file is the wall's own deepest point
    # there, and the deepest of all is the floor the plan left room for: no
    # tile's face is laid shallower than its wall shows it.
    from fastapi.testclient import TestClient
    from test_tessellations_risk import WALLS, blank, print_file_overhangs

    from clayline import tile_sag
    from clayline.webui import tessellations_work as tw
    from clayline.webui.app import create_app

    client = TestClient(create_app())
    job, height, pattern, _flagged = WALLS[name]
    body = blank(job, height, pattern)
    studio = client.app.state.tessellations
    _relief, plan, problems, resolved = studio._planned(body)
    assert plan is not None and not problems, problems
    # The wall's face on every tile as it prints, pattern laid: the coil's
    # middle the wall view and its sag measure read.
    shown: dict[str, float] = {}
    loop = tile_sag.SagMeter.loop

    def kept(self: Any, key: Any, face: Any, *more: Any, **asked: Any) -> None:
        shown[plan.tile_name(*key)] = float(np.min(face))
        loop(self, key, face, *more, **asked)

    with monkeypatch.context() as patched:
        patched.setattr(tile_sag.SagMeter, "loop", kept)
        rt.wall_look(plan, max_cells=tw.PICTURE_CELLS, pattern=resolved, sag=4.0)
    files: dict[str, bytes] = {}
    print_file_overhangs(monkeypatch, client, body, tmp_path, files)
    assert set(files) == set(shown)
    printed = {
        tile: float(printed_face(gcode, plan.job.coil_mm).min()) for tile, gcode in files.items()
    }
    for tile in files:
        assert printed[tile] == pytest.approx(shown[tile], abs=0.15), tile
    # The deepest press reaches the floor: the whole measured press-in, laid.
    assert min(printed.values()) == pytest.approx(plan.floor, abs=0.15)
    assert plan.body - 0.5 * plan.job.coil_mm - min(printed.values()) == pytest.approx(
        plan.job.swing_in_mm, abs=0.15
    )


def test_the_wall_says_the_step_from_the_backs_coil_where_it_is_nearer() -> None:
    # A face pressed in towards the back by more than half the room between
    # them: the nearest clay below is the back's coil, a coil away, not the
    # face's further out.  The wall says that, as the print file does.
    half, press = COIL / 2.0, 1.6 * COIL
    limit = tile_sag.sag_limit(COIL, None)
    back_line = np.array([(0.0, half), (20.0, half)])
    # The least depth for the press: the face's coil a coil from the back's
    # where it is pressed all the way.
    floor = half + COIL
    face = np.full((4, 21), floor + press)
    face[2:] = floor
    meter = tile_sag.SagMeter(limit)
    meter.tile((0, 0), face, spacing=1.0)
    meter.loop((0, 1), face, back_line, spacing=1.0)
    meter.loop((0, 2), face, half, spacing=1.0)
    found = meter.found()
    assert found[(0, 0)].worst == pytest.approx(press)
    assert found[(0, 1)].worst == pytest.approx(COIL) and found[(0, 1)].risky
    assert found[(0, 2)].worst == pytest.approx(COIL) and found[(0, 2)].risky
    # The back never takes a tile off the list: it is a coil from the face.
    assert found[(0, 1)].first == found[(0, 0)].first == 3
    # Near the tile's ends the coil turns from the back to the face, and a
    # coil within reach of that turn lies on it.
    short = np.full((2, 3), floor + press)
    short[1] = floor
    meter.loop((0, 3), short, half, spacing=1.0)
    assert not meter.found()[(0, 3)].risky


# ----------------------------------------------- Vase mode at the least depth


def test_a_picture_tile_prints_in_vase_mode_at_the_least_depth_as_with_spare_coils() -> None:
    # Found 2026-12-08: on a picture tile at the least depth a twisted weave's
    # climbing lap read 1.35 mm from its layer at a corner, where spare coils
    # read 1.20.  That was each lap compared with its layer sample by sample,
    # and a relief moves the samples along the face from one layer to the
    # next; where the lap is, it stays within a quarter coil at any depth
    # (tests/test_tessellations_vase.py).  Printed, the clay is the same: the
    # tile planned for the weave and the same tile two coils deeper both
    # print in Vase mode with nothing for Mesh Mode to say, every coil as near
    # the clay below as the layered print lays it.
    from test_tessellations_risk import furthest_from_the_coil_below
    from test_tessellations_vase import SINE, in_layers, printed, square_picture, vase, with_pattern

    sent = {
        "wave": SINE,
        "name": "custom",
        "settings": {"wave_on": True, "amplitude": 2.0, "wavelength": 20, "twist": 0.13},
    }
    asked = with_pattern(vase(), sent)
    job = rt.TileJob(
        wall_width_mm=120.0, columns=1, rows=1, coil_mm=COIL, layer_mm=LAYER, design="flat"
    )
    relief = square_picture()
    wall_w, wall_h = rt.printed_wall_size(relief, job)
    from clayline.webui.weave_payload import resolve_pattern

    inward, outward = wall_swing(
        resolve_pattern(asked["path"]), wall_w=wall_w, wall_h=wall_h, layer_mm=LAYER
    )
    least = rt.plan_wall(relief, replace(job, swing_in_mm=inward, swing_out_mm=outward))
    deeper = rt.plan_wall(
        relief,
        replace(job, swing_in_mm=inward, swing_out_mm=outward, body_depth_mm=least.body + 2 * COIL),
    )
    limit = tile_sag.sag_limit(COIL, None)
    for plan in (least, deeper):
        assert plan.ok, plan.problems
        spiral, warnings = printed(plan, asked, plain=False)
        layered, layered_warnings = printed(plan, in_layers(asked), plain=False)
        assert warnings == layered_warnings == 0
        assert furthest_from_the_coil_below(spiral) <= furthest_from_the_coil_below(layered) + 0.05
        assert furthest_from_the_coil_below(spiral) < limit


# ------------------------------------------ Wave depth on curves on a blank wall


def test_a_blank_wall_has_no_curves_and_a_relief_has() -> None:
    job = rt.TileJob(**WALL)
    assert not rt.face_has_curves(rt.blank_relief(0.5), job)
    assert rt.face_has_curves(bumpy_relief(), job)
    # A relief laid at no depth is flat too.
    assert not rt.face_has_curves(bumpy_relief(), replace(job, relief_depth_mm=0.0))
    # A wall cut to an outline may end a cut piece's layer on a slant that
    # Mesh Mode reads as a curve, so it is measured with them.
    assert rt.face_has_curves(rt.blank_relief(0.5), replace(job, outline="oval"))


@pytest.mark.parametrize(("lobes", "coves"), [(2.5, 1.0), (1.0, 2.0), (3.0, 0.4)])
def test_a_blank_wall_is_planned_with_wave_depth_on_curves_at_1(lobes: float, coves: float) -> None:
    job = {**WALL, "design": "flat"}
    plain = planned(job, on_curves(1.0, 1.0))
    curved = planned(job, on_curves(lobes, coves))
    assert plain["ok"] and curved["ok"]
    # The deepest press, the highest push and so the tile's depth are the
    # ones the same weaves give at 1, as every tile's face lays them.
    assert curved["pattern"] == plain["pattern"]
    assert curved["facts"]["tile_depth_fired"] == plain["facts"]["tile_depth_fired"]
    assert curved["most_amplitude"]["images"] == plain["most_amplitude"]["images"]
    # The far ends of the sliders are read the same way.
    assert curved["most_amplitude"]["weaves"] == plain["most_amplitude"]["weaves"]


@pytest.mark.parametrize(
    ("weave_lays", "own"),
    [
        (["same", "same"], None),
        (["same", "across"], None),
        (["across", "same"], {"r01c02": {"weaves": [{"amplitude": 2.0}]}}),
    ],
    ids=["same", "mixed", "mixed-own-tile"],
)
def test_a_blank_wall_laid_tile_by_tile_takes_wave_depth_on_curves_at_1(
    weave_lays: list[str], own: dict[str, Any] | None
) -> None:
    # Weaves laid the same on every tile, alone or mixed with one across the
    # wall, and a tile with settings of its own (requested 2026-12-09), are
    # each measured where they are laid; a blank wall's flat faces take Wave
    # depth on curves at 1 there too (requested 2026-12-08).
    job: dict[str, Any] = {**WALL, "design": "flat", "weave_lays": weave_lays}
    if own is not None:
        job["tile_settings"] = own
    plain = planned(job, on_curves(1.0, 1.0))
    curved = planned(job, on_curves(2.5, 0.4))
    assert plain["ok"] and curved["ok"], curved["problems"]
    assert curved["lay"]["steps"] and plain["lay"]["steps"]
    assert curved["pattern"] == plain["pattern"]
    assert curved["facts"]["tile_depth_fired"] == plain["facts"]["tile_depth_fired"]
    assert curved["most_amplitude"] == plain["most_amplitude"]


def test_a_relief_wall_still_takes_wave_depth_on_curves_at_its_fullest() -> None:
    relief = bumpy_relief()
    job = rt.TileJob(**WALL)
    wall_w, wall_h = rt.printed_wall_size(relief, job)
    sizes = {"wall_w": wall_w, "wall_h": wall_h, "layer_mm": job.layer_mm}
    curves = rt.face_has_curves(relief, job)
    plain = wall_swing(on_curves(1.0, 1.0), **sizes, curves=curves)
    curved = wall_swing(on_curves(2.5, 1.0), **sizes, curves=curves)
    assert curved[0] > plain[0] + 1.0


@pytest.mark.parametrize("stand_on", ["left", "bottom", "right"])
def test_a_saved_tile_of_a_blank_wall_is_measured_at_1_as_its_wall_was(stand_on: str) -> None:
    plan = blank_plan(stand_on=stand_on)
    sliced = sliced_tile(plan, 1, 0)
    assert not any(wall_face_has_curves(ring) for layer in sliced.layers for ring in layer.rings)
    curved = on_curves(2.5, 0.4)
    assert tile_swing(curved, sliced) == tile_swing(on_curves(1.0, 1.0), sliced)
    wall_in, wall_out = wall_swing(
        curved, wall_w=plan.wall_w, wall_h=plan.wall_h, layer_mm=LAYER, curves=False
    )
    inward, outward = tile_swing(curved, sliced)
    assert inward <= wall_in + SWING_TOLERANCE_MM and outward <= wall_out + SWING_TOLERANCE_MM


def test_a_saved_tile_whose_face_has_curves_is_measured_at_its_fullest() -> None:
    relief = bumpy_relief()
    plan = rt.plan_wall(relief, rt.TileJob(**WALL, design="flat", coil_mm=COIL, layer_mm=LAYER))
    assert plan.ok, plan.problems
    sliced = sliced_tile(plan, 0, 0)
    assert any(wall_face_has_curves(ring) for layer in sliced.layers for ring in layer.rings)
    assert tile_swing(on_curves(2.5, 1.0), sliced)[0] > tile_swing(on_curves(1.0, 1.0), sliced)[0]


def saved(
    job: dict[str, Any], height: float, pattern: Pattern, folder: Any
) -> tuple[dict[str, Any], dict[str, int]]:
    """A blank wall saved as the page saves it, with its print files: the save's
    status and each tile's print file's warnings, by file name."""

    from test_tessellations_api import MESH_MODE_ASKS

    from clayline.webui.app import wall_tile_print_file
    from clayline.webui.tessellations_work import Tessellations

    made: dict[str, int] = {}

    def print_file(content: bytes, name: str, **kwargs: Any) -> tuple[bytes, int]:
        gcode, warnings = wall_tile_print_file(content, name, **kwargs)
        made[name] = warnings
        return gcode, warnings

    work = Tessellations(print_file=print_file)
    started = work.start_export(
        {
            "blank": {"height_mm": height},
            "job": job,
            "pattern": as_sent(pattern),
            "folder": str(folder),
            "file_type": "obj",
            "print_files": copy.deepcopy(MESH_MODE_ASKS),
        }
    )
    for thread in threading.enumerate():
        if thread.name == "clayline-tessellations-save":
            thread.join(300.0)
    status = work.export_status(started["export_id"])
    assert status["state"] == "finished", status
    return status, made


@pytest.mark.parametrize(
    ("asked", "height", "tighter"),
    [
        ({"rows": 1, "design": "flat", "stand_on": "bottom"}, 80.0, True),
        ({"rows": 1, "design": "cleat"}, 80.0, True),
        ({"rows": 1, "design": "flat"}, 80.0, True),
        ({"rows": 2, "design": "flat", "shape": "hexagon"}, 160.0, True),
        ({"columns": 3, "rows": 2, "design": "flat", "outline": "oval"}, 160.0, False),
        ({"rows": 1, "design": "flat", "stand_out_mm": 12.0}, 80.0, True),
    ],
    ids=["flat-bottom", "cleat-left", "flat-left", "hexagons", "oval", "stands-out"],
)
def test_every_tile_of_a_blank_wall_with_wave_depth_on_curves_gets_its_print_file(
    asked: dict[str, Any], height: float, tighter: bool, tmp_path: Any
) -> None:
    # Saved as the page saves it: Mesh Mode's own check of each tile takes Wave
    # depth on curves at 1 on a blank wall's flat faces, as the plan did, so no
    # tile planned for the tighter depth is refused.  A wall cut to an outline
    # is planned with the curves at their fullest, as before, and every tile
    # gets its print file there too.
    pattern = on_curves(2.5, 0.4)
    job = {**WALL, **asked}
    curved = planned(job, pattern, height)
    plain = planned(job, on_curves(1.0, 1.0), height)
    assert curved["ok"] and plain["ok"], curved["problems"]
    if "stand_out_mm" in asked:
        # Pressed to Stands out at most, the Weaves are pressed by the share
        # the same weaves at 1 take, measured the same way.
        assert curved["pressed"]["share"] < 1.0
        assert curved["pressed"] == plain["pressed"]
    depth = curved["facts"]["tile_depth_fired"][0]
    if tighter:
        # Planned no deeper than the same weaves at 1 give.
        assert depth == plain["facts"]["tile_depth_fired"][0]
    else:
        assert depth > plain["facts"]["tile_depth_fired"][0]
    status, made = saved(job, height, pattern, tmp_path / "curved")
    assert status["print_files"]["without"] == [], status
    assert len(made) == sum(len(row) for row in curved["names"])
    if tighter:
        assert set(made.values()) == {0}, made
    else:
        # Every face is laid as it is at 1, so its print file says what the
        # same weaves at 1 say: before 2026-12-09 a blank oval wall's corners
        # were laid deeper and its print files warned on four more tiles.
        _status, at_1 = saved(job, height, on_curves(1.0, 1.0), tmp_path / "plain")
        assert made == at_1
