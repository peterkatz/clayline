"""Whole-design rotation on a closed surface, from the sliced rings to G-code."""

from __future__ import annotations

import math
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest

import clayline as cl
from clayline.wave import modulate_ring, pattern_to_json, preset_pattern
from clayline.weave_models import ExtraWeave, Pattern, WeaveSettings
from clayline.weave_restore import parse_weave_gcode

CYLINDER = Path(__file__).parent / "fixtures" / "mesh" / "cylinder.obj"


def _pattern(primary: bool, extra: bool) -> Pattern:
    # Give the two waves different periods and live clay tracks. A seam
    # discontinuity can otherwise hide behind a constant extrusion multiplier.
    first = cl.extrusion_preset("ridge-boost", base=preset_pattern("sine"))
    second = cl.extrusion_preset("trough-boost", base=preset_pattern("triangle"))
    return replace(
        first,
        settings=WeaveSettings(
            amplitude=1.25,
            wavelength=19.5,
            rotate_deg=67,
            rotate_design=primary,
            twist=0.065,
            twirl_mode="cyclic",
            twirl_amount=0.08,
            twirl_repeats=2,
            extrusion_phase_offset=0.127,
            hold_wave_count=True,
            z_blend=True,
            level_rim=True,
        ),
        extra_weaves=(
            ExtraWeave(
                wave=second.wave,
                extrusion=second.extrusion,
                amplitude=0.85,
                wavelength=17,
                rotate_deg=67,
                rotate_design=extra,
                twist=0.065,
                twirl_mode="cyclic",
                twirl_amount=0.04,
                twirl_repeats=1,
                extrusion_phase_offset=0.307,
            ),
        ),
    )


def _mid_height_phase(u, settings, waves, count):
    # At mid-height the projected Twirl spans eight and four periods
    # around the cylinder. Older designs twirl only between layers.
    if settings.rotate_design:
        offset = u - 0.5
        run = waves / 2 + count * offset
        height = 0.5 - 4 * offset
    else:
        run = 3 * u + 15 * math.sin(math.radians(67)) / settings.wavelength
        height = 0.5
    angle = math.tau * settings.twirl_repeats
    bend = settings.twirl_amount * 20 * (1 - np.cos(angle * height)) / angle
    return run + 10 * 0.065 + bend


@pytest.mark.parametrize("primary", [True, False])
@pytest.mark.parametrize("extra", [True, False])
def test_turned_cylinder_closes_each_weave_and_prints_one_continuous_spiral(primary, extra):
    cylinder = cl.load_mesh(CYLINDER).slice(
        layer_height=1.5, first_layer_height=1.5, sample_spacing=1, bead_width=5
    )
    vase = _pattern(primary, extra)
    result = cylinder.modulate(vase, reproducible=True, prime_mm=0, end_early_mm=0)
    assert result.emission.lint_report.ok
    assert parse_weave_gcode(result.emission.gcode).pattern == vase
    if not primary and not extra:
        assert "rotate_design" not in pattern_to_json(vase)

    path = result.zblend_path
    assert len(path.revolutions) == len(cylinder.layers) == 20
    assert path.has_level_rim
    # On a 40 mm cylinder the unturned design fits 6 and 7 waves. The
    # projected shift subtracts 5.01 cycles from each turned count. A legacy
    # rotation projects only the original wavelength, leaving both at +3.
    counts = (-3 if primary else 3, -2 if extra else 3)
    layered = replace(vase, settings=replace(vase.settings, z_blend=False))
    for lap in path.revolutions:
        assert (lap.wave_count, *lap.extra_wave_counts) == counts
        ring = cylinder.layers[lap.source_layer_index].rings[0]
        laid = modulate_ring(ring, layered)
        np.testing.assert_array_equal(laid.points[0], laid.points[-1])
        first = lap.points[0]
        phases = (laid.wave_phase, *laid.extra_wave_phases)
        flows = (laid.extrusion_phase, *laid.extra_extrusion_phases)
        for sample, wave, flow, count in zip(
            (first, *first.extra_weaves), phases, flows, counts, strict=True
        ):
            assert wave[-1] - wave[0] == pytest.approx(count, abs=1e-10)
            for diff in (sample.wave_phase - wave[0], sample.extrusion_phase - flow[0]):
                assert abs(math.remainder(diff, 1)) < 1e-10
        assert first.extrusion_multiplier == pytest.approx(laid.extrusion_multiplier[0], abs=1e-10)

        if lap.index == 10:
            for i, settings in enumerate((vase.settings, vase.extra_weaves[0])):
                expected = _mid_height_phase(ring.u, settings, 6 + i, counts[i])
                np.testing.assert_allclose(phases[i], expected, rtol=0, atol=1e-10)

        if not lap.is_level_rim:
            # Correct endpoints alone would let a straight interpolation
            # erase the bend inside a lap. Check every climbing sample too.
            spiral = modulate_ring(ring, vase, spiral=True)
            for i, phase in enumerate((spiral.wave_phase, *spiral.extra_wave_phases)):
                actual = [(p, *p.extra_weaves)[i].wave_phase for p in lap.points]
                expected = phase + counts[i] * lap.index
                np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-10)

    for lower, upper in pairwise(path.revolutions):
        a, b = lower.points[-1], upper.points[0]
        assert (a.x, a.y, a.z) == (b.x, b.y, b.z)
        assert a.extrusion_multiplier == b.extrusion_multiplier
        assert a.extrusion_phase == b.extrusion_phase
        assert a.extra_weaves[0].extrusion_phase == b.extra_weaves[0].extrusion_phase
    assert np.ptp([p.extrusion_multiplier for p in path.points]) > 0.2
    # With no priming or end-early tail, every edge must advance the ram.
    lines = [line for line in result.emission.gcode.splitlines() if "clayline kind=print " in line]
    # The first level perimeter closes at the seam shared with the spiral.
    # Check the written coordinates of that join and every subsequent move.
    base_edges = len(cylinder.layers[0].rings[0].u) - 1
    assert len(lines) == base_edges + len(path.points) - 1
    xyz = np.array([[float(w[1:]) for w in line.split()[1:4]] for line in lines])
    assert np.all(xyz[:base_edges, 2] == cylinder.first_layer_height)
    np.testing.assert_allclose(
        xyz[base_edges - 1 :], [(p.x, p.y, p.z) for p in path.points], rtol=0, atol=5e-7
    )
    advance = [float(line.split(" E")[1].split()[0]) for line in lines]
    assert np.all(np.diff(advance) > 0)


def test_horizontal_second_weave_varies_spacing_up_the_spiral():
    cylinder = cl.load_mesh(CYLINDER).slice(
        layer_height=1.5, first_layer_height=1.5, sample_spacing=1, bead_width=5
    )
    pulse = ExtraWeave(
        wave=preset_pattern("pulse").wave,
        amplitude=1.05,
        wavelength=7,
        twist=0.105,
        rotate_deg=63,
        rotate_design=True,
        band_spacing_mm=14,
        hold_wave_count=True,
    )

    def spiral(extra):
        vase = replace(_pattern(True, True), extra_weaves=(extra,))
        result = cylinder.modulate(vase, reproducible=True, prime_mm=0, end_early_mm=0)
        assert result.emission.lint_report.ok
        assert parse_weave_gcode(result.emission.gcode).pattern == vase
        return result.zblend_path

    original = spiral(replace(pulse, band_spacing_mm=None))
    plain = spiral(pulse)
    ratio = 2.19
    varied = spiral(replace(pulse, stretch_mode="linear", stretch_ratio=ratio))
    np.testing.assert_array_equal(
        [p.wave_phase for p in varied.points], [p.wave_phase for p in plain.points]
    )
    np.testing.assert_array_equal(
        [p.wave_phase for p in plain.points], [p.wave_phase for p in original.points]
    )
    for lower, upper in pairwise(varied.revolutions):
        a, b = lower.points[-1], upper.points[0]
        assert (a.x, a.y, a.z) == (b.x, b.y, b.z)
        assert a.extra_weaves[0].wave_phase == b.extra_weaves[0].wave_phase

    # The per-weave override keeps the original rotation and shift in the
    # project but the pitch is now literal millimetres up the pot.
    assert all(lap.extra_wave_counts == (0,) for lap in varied.revolutions)
    last = len(cylinder.layers) - 1
    rise = last * cylinder.layer_height / 14
    t = np.minimum([p.layer_coordinate for p in varied.points], last) / last
    np.testing.assert_allclose(
        [p.extra_weaves[0].wave_phase for p in plain.points], rise * t, rtol=0, atol=1e-10
    )
    turns = (np.sqrt(1 + (ratio**2 - 1) * t) - 1) / (ratio - 1)
    actual = [p.extra_weaves[0].wave_phase for p in varied.points]
    np.testing.assert_allclose(actual, rise * turns, rtol=0, atol=1e-10)


def test_band_sampling_uses_layer_height_and_the_shortest_spacing():
    from clayline.weave_analysis import analyze_wave_sampling
    from clayline.weave_models import FormWarningCode

    cylinder = cl.load_mesh(CYLINDER).slice(layer_height=2, sample_spacing=1, bead_width=5)
    settings = WeaveSettings(
        amplitude=1, wavelength=18, rotate_deg=63, rotate_design=True, band_spacing_mm=7
    )
    plain = replace(preset_pattern("sine"), settings=settings)
    assert analyze_wave_sampling(cylinder, plain) == ()
    varied = replace(plain, settings=replace(settings, stretch_mode="linear", stretch_ratio=3))
    (warning,) = analyze_wave_sampling(cylinder, varied)
    assert warning.code is FormWarningCode.WAVE_UNDERSAMPLED
    assert "3.5 mm" in warning.message
    assert "two layers" in warning.message
