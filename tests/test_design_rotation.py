"""A design rotates in physical units. The swatch follows the same fitted field."""

from dataclasses import replace

import numpy as np
import pytest
from test_m11_wave_math import _ring
from weave_page_rig import STATIC, run_page

from clayline.wave import (
    design_phase,
    design_swell,
    settings_wave_count,
    shaped_phase,
    stretch_fraction,
    swell_factor,
)
from clayline.weave_models import WeaveSettings


@pytest.mark.parametrize("angle", [90, -90, 180])
def test_turn_the_entire_square_unwrap_around_its_centre(angle):
    # Choose a commensurate wrap, so no repeats need to be adjusted to close.
    ring = replace(_ring(circumference=120), layer_mm=1.5, layer_count=80)
    base = WeaveSettings(
        wavelength=15,
        twist=0.075,
        wave_lean=0.25,
        twirl_mode="cyclic",
        twirl_amount=0.09,
        twirl_repeats=2,
        stretch_mode="cyclic",
        stretch_ratio=1.8,
        stretch_repeats=3,
        swell_mode="cyclic",
        swell_amount=0.4,
        swell_repeats=2,
    )
    turned = replace(base, rotate_design=True, rotate_deg=angle)
    u = np.linspace(0, 1, 301)
    for layer in [1, 21, 55, 79]:
        p = (u - 0.5 + 1j * (layer / 80 - 0.5)) * np.exp(-1j * np.deg2rad(angle))
        expected = shaped_phase(ring, base, p.real + 0.5, layer=(p.imag + 0.5) * 80)
        actual = shaped_phase(ring, turned, u, layer=layer)
        np.testing.assert_allclose(actual, expected, atol=1e-11)
        for axis, pos in [("up", p.imag), ("round", p.real)]:
            scale = design_swell(ring, replace(turned, swell_axis=axis), u, layer)
            np.testing.assert_allclose(scale, swell_factor(base, pos + 0.5), atol=1e-11)


@pytest.mark.parametrize("angle", [63, -90])
@pytest.mark.parametrize("mode", [None, "linear", "log", "cyclic"])
@pytest.mark.parametrize("pitch", [7, 14])
def test_horizontal_bands_follow_active_height_even_on_a_taper(angle, mode, pitch):
    settings = WeaveSettings(
        wavelength=7,
        twist=0.105,
        rotate_deg=angle,
        rotate_design=True,
        band_spacing_mm=pitch,
        twirl_mode="linear",
        layer_skip_enabled=True,
        layer_skip_start=10,
        layer_skip_end=5,
    )
    if mode:
        settings = replace(settings, stretch_mode=mode, stretch_ratio=2.19, stretch_repeats=3)
    t = np.linspace(0, 1, 101)
    # The first 10 and final 5 layers are plain. Active layer centres span 77 steps.
    progress = stretch_fraction(settings, t) if mode else t
    expected = 77 * 1.5 / pitch * progress
    for perimeter in (80, 320):
        ring = replace(_ring(circumference=perimeter), layer_mm=1.5, layer_count=93)
        assert settings_wave_count(ring, settings) == 0
        phases = design_phase(ring, settings, ring.u[:, None], 10 + 77 * t)
        np.testing.assert_allclose(phases, np.tile(expected, (len(ring.u), 1)), atol=1e-11)
        cropped = replace(ring, layer_count=20, source_layer_start=35, source_layer_total=93)
        np.testing.assert_allclose(
            design_phase(cropped, settings, ring.u, 38), design_phase(ring, settings, ring.u, 38)
        )


def test_band_spacing_preview_matches_each_printed_layer():
    result = run_page(
        (STATIC / "weave-surface.js").read_text()
        + """
        const samples = Array.from({length: 512}, (_, i) => Math.sin(2 * Math.PI * i / 512));
        for (const mode of [0, 1, 2, 3]) {
          const f = window.claylineSurfaceDrawing.pattern({
            samples, depth: 1, space: 7, shift: 0.105, turn: 63, rotateDesign: true,
            bandSpacing: 14, stretch: mode, ratio: 2.19, wideN: 3, twirl: 1, curl: 0.1,
            rhythm: {enabled:true, start:10, end:5, off:0, fadeIn:0, fadeOut:0},
          }, 320, 139.5, 93);
          out[mode] = Array.from({length:93}, (_, i) => [0, .42, 1].map(u => f(u, i/93)));
        }
        """
    )
    ring = replace(_ring(circumference=320), layer_mm=1.5, layer_count=93)
    base = WeaveSettings(
        wavelength=7,
        twist=0.105,
        rotate_deg=63,
        rotate_design=True,
        band_spacing_mm=14,
        layer_skip_enabled=True,
        layer_skip_start=10,
        layer_skip_end=5,
        twirl_mode="linear",
    )
    for i, mode in enumerate((None, "linear", "log", "cyclic")):
        settings = (
            replace(base, stretch_mode=mode, stretch_ratio=2.19, stretch_repeats=3)
            if mode
            else base
        )
        phase = design_phase(ring, settings, np.array([0, 0.42, 1]), np.arange(93)[:, None])
        values = np.sin(2 * np.pi * phase)
        values[:10] = values[-5:] = 0
        np.testing.assert_allclose(result[str(i)], values, atol=2e-5)


def test_rotated_swatch_matches_the_print_and_meets_at_the_wrap():
    result = run_page(
        (STATIC / "weave-surface.js").read_text()
        + """
        const samples = Array.from({length: 512}, (_, i) => Math.sin(2 * Math.PI * i / 512));
        for (const mode of [1, 2, 3]) {
          const f = window.claylineSurfaceDrawing.pattern({
            samples, depth: 2.1, space: 19, shift: 0.065, lean: 0.24, turn: 67, rotateDesign: true,
            twirl: mode, curl: 0.07, bendN: 2, stretch: mode, ratio: 2.5, wideN: 3,
            axis: 0, swell: mode, fade: 0.4, softN: 2,
          }, 314, 130.5, 87);
          out[mode] = [0, 21, 53, 86].map(i =>
            Array.from({length: 101}, (_, j) => f(j / 100, i / 87)));
        }
        """
    )
    ring = replace(_ring(circumference=314), layer_mm=1.5, layer_count=87)
    u = np.linspace(0, 1, 101)
    for index, mode in enumerate(("linear", "log", "cyclic"), 1):
        settings = WeaveSettings(
            amplitude=2.1,
            wavelength=19,
            twist=0.065,
            wave_lean=0.24,
            rotate_deg=67,
            rotate_design=True,
            twirl_mode=mode,
            twirl_amount=0.07,
            twirl_repeats=2,
            stretch_mode=mode,
            stretch_ratio=2.5,
            stretch_repeats=3,
            swell_mode=mode,
            swell_amount=0.4,
            swell_repeats=2,
        )
        for row, layer in zip(result[str(index)], (0, 21, 53, 86), strict=True):
            phase = shaped_phase(ring, settings, u, layer=layer)
            depth = settings.amplitude * design_swell(ring, settings, u, layer)
            np.testing.assert_allclose(row, depth * np.sin(2 * np.pi * phase), atol=4.1e-5)
            assert row[-1] == pytest.approx(row[0], abs=1e-10)


def test_wall_pitch_is_invariant_under_rigid_rotation():
    result = run_page(
        (STATIC / "surface-ranges.js").read_text()
        + """
        const {wallPitch} = window.claylineSurfaceRanges;
        out.spacing = [0, 30, 67, 90, -180].map(turn =>
          wallPitch({space: 15, shift: 0.1, turn, rotateDesign: true}, 1.5));
        """
    )
    np.testing.assert_allclose(result["spacing"], 15 / np.sqrt(2))
