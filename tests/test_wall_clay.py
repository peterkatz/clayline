"""The clay and printing time of a whole Tessellations wall (requested 2026-12-07).

The running figure the plan answers with is worked out from the wall itself
(clayline.wall_clay); a save with print files adds up the print files. Two
small walls are saved for real, and the running figure must come within 3% of
what their print files say, tile by tile. The rest checks that counting never
changes the picture, the numbers or a plan, and that a counting fault costs
nothing but the figure.
"""

from __future__ import annotations

import copy
import time
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from test_tessellations_api import MESH_MODE_ASKS
from test_tessellations_patterns import weave

from clayline import relief_tiles as rt
from clayline import wall_clay
from clayline.profiles import load_profile
from clayline.wall_pattern import wall_field
from clayline.webui import tessellations_work as tw


def asked_with(pattern: dict[str, Any] | None, **settings: Any) -> dict[str, Any]:
    """What Mesh Mode's page says it would ask for a wall tile, with ``settings``."""

    asked = copy.deepcopy(MESH_MODE_ASKS)
    if pattern is not None:
        asked["path"]["pattern"] = copy.deepcopy(pattern)
    asked["path"]["pattern"]["settings"].update(settings)
    return asked


def print_of(asked: dict[str, Any]) -> dict[str, Any]:
    """The plan request's ``print``, as the page reads it from the same controls."""

    path = asked["path"]
    settings = path["pattern"]["settings"]
    return {
        "flow_multiplier": path.get("flow_multiplier", 1),
        "lead_in": path.get("lead_in"),
        "interior": settings.get("interior", "hollow"),
        "bottom_layers": settings.get("bottom_layers", 0),
        "overlap_fraction": settings.get("overlap_fraction", 0.2),
        "infill_spacing_beads": settings.get("infill_spacing_beads", 3.0),
    }


def image_pattern(width: float, height: float) -> dict[str, Any]:
    from test_wall_pattern import quadrants_png

    from clayline.image_relief import ImageEffect, image_to_payload

    pattern = copy.deepcopy(MESH_MODE_ASKS["path"]["pattern"])
    image = ImageEffect(
        data_base64=quadrants_png(),
        placement="once",
        width_mm=width,
        height_mm=height,
        amplitude=2.0,
    )
    pattern["images"] = [image_to_payload(image)]
    return pattern


def wall_payload(
    job: dict[str, Any], pattern: dict[str, Any] | None = None, **more: Any
) -> dict[str, Any]:
    payload: dict[str, Any] = {"blank": {"height_mm": more.pop("height", 60.0)}, "job": job}
    if pattern is not None:
        payload["pattern"] = pattern
    payload.update(more)
    return payload


def saved(
    studio: tw.Tessellations, payload: dict[str, Any], asked: dict[str, Any], folder: Path
) -> dict[str, Any]:
    answer = studio.start_export(
        {**payload, "folder": str(folder), "file_type": "obj", "print_files": asked}
    )
    while True:
        status = studio.export_status(answer["export_id"])
        if status["state"] != "running":
            return status
        time.sleep(0.2)


# Two small walls saved for real: a flat tile with a Weave, started from the
# ring (a loop, its pattern laid on 12 layers); and a one-line tile with
# brackets while Mesh Mode is set solid with Bottom 1, which the save turns
# hollow with no bottom for it, so its ring is kept.
REAL_WALLS = {
    "flat weave ring": (
        {"wall_width_mm": 60, "columns": 1, "rows": 1, "design": "flat"},
        weave(2.0),
        asked_with(weave(2.0)),
    ),
    "line brackets, solid asked": (
        {"wall_width_mm": 60, "columns": 1, "rows": 1, "design": "line", "brackets": True},
        None,
        asked_with(None, interior="solid", bottom_layers=1),
    ),
}


@pytest.fixture(scope="module", params=list(REAL_WALLS))
def real_wall(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> dict[str, Any]:
    from clayline.webui.app import wall_tile_print_file

    job, pattern, asked = REAL_WALLS[request.param]
    studio = tw.Tessellations(print_file=wall_tile_print_file)
    payload = wall_payload(job, pattern)
    planned = studio.plan({**payload, "print": print_of(asked)})
    status = saved(studio, payload, asked, tmp_path_factory.mktemp("clay"))
    return {"planned": planned, "status": status}


def test_the_running_figure_comes_within_3_percent_of_the_print_files(
    real_wall: dict[str, Any],
) -> None:
    planned, status = real_wall["planned"], real_wall["status"]
    assert status["state"] == "finished", status
    assert status["print_files"]["without"] == []
    exact = status["print_files"]["clay"]
    clay = planned["clay"]
    assert clay is not None and clay["tiles"] == exact["tiles"] == 1
    assert clay["solid_inside"] is False
    for key in ("volume_mm3", "wet_weight_g", "print_seconds"):
        assert clay[key] == pytest.approx(exact[key], rel=0.03), key
    assert clay["per_tile"][0][0]["volume_mm3"] == pytest.approx(clay["volume_mm3"])
    assert clay["heaviest"]["name"] == planned["names"][0][0] == exact["heaviest"]["name"]
    assert clay["wet_weight_g"] == pytest.approx(clay["volume_mm3"] / 1000.0 * 1.8)


def test_a_pattern_counted_for_clay_moves_the_face_exactly_as_before() -> None:
    up = np.linspace(0.0, 50.0, 31)
    levels = (np.arange(10) + 0.5) * 2.0
    lefts = np.array([0.0, 60.0])
    surface = np.full((10, 2, 31), 5.0)
    for sent in (weave(2.0), image_pattern(120.0, 50.0)):
        pattern = tw._pattern(sent)
        assert pattern is not None
        common = dict(
            up=up, levels=levels, lefts=lefts, bottom=0.0, layer_mm=2.0, wall_w=120.0, wall_h=50.0
        )
        plain = wall_field(pattern, surface=surface, **common)
        moved, multiplier = wall_field(pattern, surface=surface, flow=True, **common)
        assert np.array_equal(plain, moved)
        assert multiplier.shape == surface.shape and np.isfinite(multiplier).all()
        some = [0, 4, 9]
        part, part_flow = wall_field(
            pattern, surface=surface[some], flow=True, layer_index=some, **common
        )
        assert np.array_equal(part, plain[some])
        assert np.array_equal(part_flow, multiplier[some])


def _plan(job: dict[str, Any], pattern: dict[str, Any] | None = None) -> tuple[rt.WallPlan, Any]:
    studio = tw.Tessellations()
    _relief, plan, problems, resolved = studio._planned(wall_payload(job, pattern, height=80.0))
    assert plan is not None and not problems, problems
    return plan, resolved


@pytest.mark.parametrize(
    "job",
    [
        {"wall_width_mm": 120, "columns": 2, "rows": 1, "design": "flat"},
        {"wall_width_mm": 120, "columns": 2, "rows": 1, "design": "line", "stand_on": "bottom"},
    ],
)
def test_counting_changes_neither_the_picture_nor_the_numbers(job: dict[str, Any]) -> None:
    plan, pattern = _plan(job, weave(2.0))
    counter = wall_clay.ClayCounter(plan, pattern, wall_clay.ClaySettings())
    plain = rt.wall_look(plan, max_cells=20_000, pattern=pattern)
    counted = rt.wall_look(plan, max_cells=20_000, pattern=pattern, clay=counter)
    shade = lambda look: rt.png_bytes(rt.shaded(look["surface"], look["cell"], look["lines"]))  # noqa: E731
    assert shade(plain) == shade(counted)
    assert counter.totals() is not None
    numbers_counter = wall_clay.ClayCounter(plan, pattern, wall_clay.ClaySettings())
    assert rt.wall_numbers(plan, pattern) == rt.wall_numbers(plan, pattern, clay=numbers_counter)
    # The same figure, with the picture or without it.
    assert numbers_counter.totals() == counter.totals()


def test_the_plan_gives_the_same_clay_with_its_picture_and_without() -> None:
    studio = tw.Tessellations()
    payload = wall_payload(
        {"wall_width_mm": 120, "columns": 2, "rows": 1, "design": "cleat"}, weave(2.0)
    )
    payload["blank"] = {"height_mm": 80.0}
    pictured = studio.plan({**payload, "picture": True})
    unpictured = studio.plan({**payload, "picture": False})
    assert pictured["picture"] and not unpictured["picture"]
    assert pictured["clay"] is not None
    assert pictured["clay"] == unpictured["clay"]


def test_twelve_layers_of_pattern_come_within_a_twentieth_of_a_percent_of_every_layer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan, pattern = _plan(
        {"wall_width_mm": 180, "columns": 3, "rows": 2, "design": "flat"}, weave(2.0)
    )
    capped = wall_clay.ClayCounter(plan, pattern, wall_clay.ClaySettings())
    rt.wall_numbers(plan, pattern, clay=capped)
    monkeypatch.setattr(wall_clay, "PATTERN_LAYERS", 10_000)
    every = wall_clay.ClayCounter(plan, pattern, wall_clay.ClaySettings())
    rt.wall_numbers(plan, pattern, clay=every)
    a, b = capped.totals(), every.totals()
    assert a is not None and b is not None
    assert a["volume_mm3"] == pytest.approx(b["volume_mm3"], rel=0.0005)
    assert a["print_seconds"] == pytest.approx(b["print_seconds"], rel=0.0005)


def test_a_counting_fault_costs_the_figure_and_nothing_else(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("counting failed")

    monkeypatch.setattr(wall_clay.ClayCounter, "_count", broken)
    studio = tw.Tessellations()
    payload = wall_payload({"wall_width_mm": 120, "columns": 2, "rows": 1, "design": "flat"})
    answer = studio.plan({**payload, "picture": True})
    assert answer["ok"] is True and answer["picture"].startswith("data:image/png")
    assert answer["clay"] is None
    assert studio.plan({**payload, "picture": False})["clay"] is None


def test_a_faster_printer_prints_the_same_clay_sooner() -> None:
    names = ["potterbot-xl", "eazao-zero", "potterbot-super-10", "delta-wasp-2040-clay"]
    speeds = {name: load_profile(name).speed_default for name in names}
    slow, fast = min(speeds, key=speeds.get), max(speeds, key=speeds.get)
    assert speeds[fast] > speeds[slow]
    studio = tw.Tessellations()
    job = {
        "wall_width_mm": 120,
        "columns": 2,
        "rows": 1,
        "design": "flat",
        "coil_mm": 5,
        "layer_mm": 2.5,
    }
    slow_clay = studio.plan(wall_payload({**job, "profile": slow}))["clay"]
    fast_clay = studio.plan(wall_payload({**job, "profile": fast}))["clay"]
    assert fast_clay["print_seconds"] < slow_clay["print_seconds"]
    assert fast_clay["volume_mm3"] == pytest.approx(slow_clay["volume_mm3"])


def test_a_solid_inside_is_said_and_a_one_line_tile_never_has_one() -> None:
    studio = tw.Tessellations()
    solid = {"interior": "solid"}
    flat = studio.plan(
        {
            **wall_payload({"wall_width_mm": 120, "columns": 2, "rows": 1, "design": "flat"}),
            "print": solid,
        }
    )
    hollow = studio.plan(
        wall_payload({"wall_width_mm": 120, "columns": 2, "rows": 1, "design": "flat"})
    )
    line = studio.plan(
        {
            **wall_payload({"wall_width_mm": 120, "columns": 2, "rows": 1, "design": "line"}),
            "print": solid,
        }
    )
    assert flat["clay"]["solid_inside"] is True
    assert flat["clay"]["volume_mm3"] > hollow["clay"]["volume_mm3"]
    assert hollow["clay"]["solid_inside"] is False
    assert line["clay"]["solid_inside"] is False


def test_the_settings_fall_back_to_mesh_modes_own_and_never_raise() -> None:
    default = wall_clay.ClaySettings()
    assert wall_clay.ClaySettings.from_sent(None) == default
    assert wall_clay.ClaySettings.from_sent({}) == default
    assert wall_clay.ClaySettings.from_sent({"lead_in": None}).lead_in is None
    odd = wall_clay.ClaySettings.from_sent(
        {
            "flow_multiplier": float("nan"),
            "lead_in": "ring",
            "interior": "lattice",
            "bottom_layers": True,
            "overlap_fraction": 1.0,
            "infill_spacing_beads": "3",
        }
    )
    assert odd == default
    sent = wall_clay.ClaySettings.from_sent(
        {
            "flow_multiplier": 1.2,
            "lead_in": {"laps": 3, "clearance_mm": 20},
            "interior": "infill",
            "bottom_layers": 2,
            "overlap_fraction": 0.3,
            "infill_spacing_beads": 4,
        }
    )
    assert sent == wall_clay.ClaySettings(1.2, (3, 20.0), "infill", 2, 0.3, 4.0)
