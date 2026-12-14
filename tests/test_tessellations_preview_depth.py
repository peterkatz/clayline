"""The fast wall preview must agree with the per-ring calculation at every sample."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import numpy as np
import pytest
from test_wall_pattern import quadrants_png, wall

from clayline import relief_tiles, shaped_tiles, wall_clay, wall_pattern, wave
from clayline.image_relief import ImageEffect
from clayline.wave import pattern_to_json, preset_pattern
from clayline.weave_models import ExtraWeave
from clayline.webui.tessellations_work import Tessellations


def test_preview_reuses_only_the_layout_and_printing_plans_independently(monkeypatch):
    studio = Tessellations()
    pattern = json.loads(pattern_to_json(preset_pattern("sine")))
    pattern["settings"].update(wavelength=30, amplitude=1)
    job = dict(wall_width_mm=300, columns=2, rows=2, design="flat")
    blank = {"height_mm": 200}
    request = dict(blank=blank, job=job, pattern=pattern, picture=False)
    calls = []
    build = relief_tiles.plan_wall

    def count(relief, settings):
        calls.append(settings)
        return build(relief, settings)

    monkeypatch.setattr(relief_tiles, "plan_wall", count)
    with ThreadPoolExecutor(2) as pool:
        surface = pool.submit(studio.surface, request)
        numbers = pool.submit(studio.plan, request)
        first = surface.result()
        assert first["ok"] and numbers.result()["ok"]
    assert len(calls) == 1
    pattern["settings"]["wavelength"] = 45
    assert studio.surface(request)["heights"] != first["heights"]
    assert len(calls) == 1
    for expected, (fields, key, value) in enumerate(
        [(blank, "height_mm", 230), (job, "columns", 3), (pattern["settings"], "amplitude", 2)],
        start=2,
    ):
        fields[key] = value
        assert studio.surface(request)["ok"]
        assert len(calls) == expected
    studio._wall(request)
    assert len(calls) == 5


@pytest.mark.parametrize("shape", ["rectangle", "hexagon"])
@pytest.mark.parametrize("axis", ["up", "round"])
def test_batch_matches_per_ring_depth_and_blank_base(monkeypatch, shape, axis):
    plan = wall(columns=3, rows=2, shape=shape)
    double = preset_pattern("double")
    extra = preset_pattern("sine")
    pattern = replace(
        double,
        settings=replace(
            double.settings,
            amplitude=2.65,
            wavelength=160.0,
            rotate_deg=65.0,
            twist=0.1,
            swell_mode="cyclic",
            swell_axis=axis,
            swell_amount=0.65,
            swell_repeats=8,
            twirl_mode="cyclic",
            twirl_amount=0.07,
            twirl_repeats=1,
        ),
        extra_weaves=(ExtraWeave(wave=extra.wave, amplitude=0.43, wavelength=37.45),),
        images=(
            ImageEffect(
                data_base64=quadrants_png(),
                placement="once",
                width_mm=99.5,
                height_mm=82,
                amplitude=1.1,
                skew_deg=14,
                rotation_deg=21,
                feather_mm=3,
            ),
            ImageEffect(data_base64=quadrants_png(), placement="repeat", amplitude=0.35),
        ),
    )
    with monkeypatch.context() as patch:

        def unexpected(*args, **kwargs):
            pytest.fail("should not need per-ring evaluation or easing on this blank wall")

        patch.setattr(wall_pattern, "modulate_ring", unexpected)
        patch.setattr(relief_tiles, "_ease_lean", unexpected)
        fast = relief_tiles.wall_look(plan, max_cells=80000, pattern=pattern)

    module = shaped_tiles if shape == "hexagon" else relief_tiles
    band = module._band
    monkeypatch.setattr(module, "_band", lambda *args, **kwargs: band(*args, preview=False))
    monkeypatch.setattr(wall_pattern, "_preview_depth", lambda *args: False)
    reference = relief_tiles.wall_look(plan, max_cells=80000, pattern=pattern)
    for key in reference:
        np.testing.assert_array_equal(fast[key], reference[key], err_msg=key)


@pytest.mark.parametrize(
    "mode,spacing,turn",
    [("cyclic", 1, 0), ("cyclic", 1100, 0), ("linear", 46, 27), ("log", 87, -53)],
)
def test_fold_batches_smooth_hexagons_and_sampled_clay(monkeypatch, mode, spacing, turn):
    from test_tessellations_smooth_shapes import start_wall

    plan = start_wall(shape="hexagon", design="flat")
    triangle = preset_pattern("triangle")
    pattern = replace(
        triangle,
        settings=replace(
            triangle.settings,
            amplitude=10.65,
            wavelength=spacing,
            twist=0.03,
            wave_lean=0.57,
            wave_sharp=0.65,
            stretch_mode=mode,
            stretch_ratio=2.7,
            stretch_repeats=4,
            rotate_deg=turn,
        ),
    )

    def draw():
        clay = wall_clay.ClayCounter(plan, pattern, wall_clay.ClaySettings())
        picture = relief_tiles.wall_look(plan, max_cells=80000, pattern=pattern, clay=clay)
        totals = clay.totals()
        assert totals is not None
        return picture, totals

    def unexpected(*args, **kwargs):
        pytest.fail("Fold needs neither individual rings nor print-only corners for previews")

    with monkeypatch.context() as patch:
        patch.setattr(wall_pattern, "modulate_ring", unexpected)
        fast, totals = draw()

    monkeypatch.setattr(wall_pattern, "_preview_depth", lambda *args: False)
    monkeypatch.setattr(wave, "sharp_corner_points", unexpected)
    reference, expected = draw()
    assert totals == expected
    for key in reference:
        np.testing.assert_array_equal(fast[key], reference[key], err_msg=key)


def test_wall_flow_fallback_skips_only_the_extra_print_corners(monkeypatch):
    triangle = preset_pattern("triangle")
    pattern = replace(
        triangle,
        settings=replace(triangle.settings, amplitude=3.0, wavelength=8, wave_sharp=1.0),
        extrusion=(triangle.extrusion[0], replace(triangle.extrusion[1], value=1.2)),
    )
    printed = []

    def compare_with_print(*args, **kwargs):
        sample = wave.modulate_ring(*args, **kwargs)
        assert not sample.corner_points
        kwargs.pop("include_corners")
        printed.append(wave.modulate_ring(*args, **kwargs))
        return sample

    monkeypatch.setattr(wall_pattern, "modulate_ring", compare_with_print)
    surface = np.full((1, 1, 6), 5.0)
    depth, flow = wall_pattern.wall_field(
        pattern,
        up=np.linspace(0, 16, 6),
        surface=surface,
        levels=np.array([1.0]),
        lefts=np.array([0.0]),
        bottom=0.0,
        layer_mm=2.0,
        wall_w=32.0,
        wall_h=16.0,
        flow=True,
    )
    assert printed[0].corner_points
    np.testing.assert_array_equal(depth[0, 0], printed[0].points[:, 1] - surface[0, 0])
    np.testing.assert_array_equal(flow[0, 0], printed[0].extrusion_multiplier)


@pytest.mark.parametrize("twirl", [False, True])
def test_repeat_and_paused_repeat_match_printed_coordinates(monkeypatch, twirl):
    from test_tessellations_patterns import weave

    from clayline.webui.tessellations_work import Tessellations

    studio = Tessellations()
    settings = dict(twirl_mode="cyclic", twirl_amount=0.1, twirl_repeats=2) if twirl else {}
    request = {
        "blank": {"height_mm": 160.0},
        "job": {
            "wall_width_mm": 240.0,
            "columns": 3,
            "rows": 2,
            "shape": "hexagon",
            "stand_on": "left",
            "design": "flat",
            "weave_lays": ["same"],
        },
        "pattern": weave(wavelength=160, twist=0.1, rotate_deg=35.0, **settings),
    }
    with monkeypatch.context() as patch:

        def unexpected(*args, **kwargs):
            pytest.fail("uniform pattern should batch over its effective placement")

        patch.setattr(wall_pattern, "modulate_ring", unexpected)
        fast = studio.surface(request)
        assert fast["ok"], fast["problems"]

    monkeypatch.setattr(wall_pattern, "_preview_depth", lambda *args: False)
    assert fast == studio.surface(request)
