"""A design rotates in physical units. The swatch follows the same fitted field."""

from dataclasses import replace

import numpy as np
import pytest
from test_m11_wave_math import _ring
from weave_page_rig import STATIC, run_page

from clayline.wave import (
    design_swell,
    shaped_phase,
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
