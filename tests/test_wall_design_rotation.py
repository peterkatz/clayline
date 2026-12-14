"""A turned weave reads both axes in the same frame as the wall artwork."""

from dataclasses import replace

import numpy as np
import pytest
from test_tessellations_smooth_shapes import start_wall
from test_wall_pattern import LAYER, _wall_field_spy, sliced_tile, wall, weave

from clayline import relief_tiles, same_pattern, wall_pattern
from clayline.wave import evaluate_wave, modulate_ring, ring_phase
from clayline.weave_models import ExtraWeave
from clayline.weave_restore import parse_weave_gcode
from clayline.weave_zblend import build_zblend_path


def design(turn=67.0, axis="up", **changes):
    pattern = weave(amplitude=2.1, wavelength=18.0, twist=0.065)
    settings = replace(
        pattern.settings,
        rotate_design=True,
        rotate_deg=turn,
        twirl_mode="cyclic",
        twirl_amount=0.08,
        twirl_repeats=2,
        stretch_mode="cyclic",
        stretch_ratio=2.5,
        stretch_repeats=3,
        swell_axis=axis,
        swell_mode="cyclic",
        swell_amount=0.6,
        swell_repeats=2,
        wave_lean=0.35,
    )
    return replace(pattern, settings=replace(settings, **changes))


def expected(pattern, width, height, x, y):
    """Evaluate an unrotated motif at the inverse-rotated point."""
    s = pattern.settings
    rot = np.exp(-1j * np.deg2rad(s.rotate_deg))
    centre = (width + 1j * height) / 2
    p = centre + (x + 1j * y - centre) * rot
    layer = p.real / LAYER - 0.5
    count = width / LAYER
    bend = 2 * np.pi * s.twirl_repeats
    twirl = count * s.twirl_amount * (1 - np.cos(bend * layer / count)) / bend
    t = p.imag / height
    k = 2 * np.pi * s.stretch_repeats
    stretched = t - (s.stretch_ratio - 1) / (s.stretch_ratio + 1) * np.sin(k * t) / k
    phase = stretched * height / s.wavelength + layer * s.twist + twirl
    phase += s.wave_lean * 0.9 * np.sin(2 * np.pi * phase) / (2 * np.pi)
    at = p.real / width if s.swell_axis == "up" else t
    depth = s.amplitude * (1 - s.swell_amount * (1 - np.cos(2 * np.pi * s.swell_repeats * at)) / 2)
    return phase, depth * evaluate_wave(pattern, phase)


@pytest.mark.parametrize(
    "shape,turn,axis",
    [
        ("rectangle", 90, "up"),
        ("hexagon", 67, "round"),
        ("smooth", -45, "up"),
    ],
)
def test_print_and_batched_preview_read_the_same_turned_wall(monkeypatch, shape, turn, axis):
    pattern = design(turn, axis)
    if shape == "rectangle":
        plan = wall()
        sliced = sliced_tile(plan, 0, 1)
    else:
        plan = (
            start_wall(shape="hexagon", design="flat") if shape == "smooth" else wall(shape=shape)
        )
        tile = (
            next(t for t in plan.tiles if t.name == "r03c03")
            if shape == "smooth"
            else plan.tiles[0]
        )
        sliced = sliced_tile(plan, tile.row, tile.column)
    for layer in sliced.layers[1:-1:5]:
        (ring,) = layer.rings
        face = ring.wall
        x = face.across_mm if face.across_each_mm is None else face.across_each_mm
        phase, relief = expected(pattern, face.wall_w, face.wall_h, x, face.along_mm)
        printed = modulate_ring(ring, pattern)
        np.testing.assert_allclose(printed.wave_phase, phase, atol=1e-10)
        np.testing.assert_allclose(
            printed.points - ring.points, relief[:, None] * face.push, atol=1e-9
        )

    def no_rings(*args, **kwargs):
        pytest.fail("the wall preview should still use batches")

    monkeypatch.setattr(wall_pattern, "modulate_ring", no_rings)
    calls = _wall_field_spy(monkeypatch)
    relief_tiles.wall_look(plan, max_cells=30_000, pattern=pattern)
    assert calls
    for args, preview in calls:
        if args.get("places") is None:
            x = args["lefts"][None, :, None] + args["levels"][:, None, None]
            y = args["up"] + args["bottom"]
        else:
            x, y = args["places"]
        _, relief = expected(pattern, plan.wall_w, plan.wall_h, x, y)
        np.testing.assert_allclose(preview, relief, atol=1e-9)


def test_shift_turns_with_a_plain_wave_and_stays_put_in_an_old_job():
    ring = sliced_tile(wall(), 0, 0).layers[20].rings[0]
    flat = weave(twist=0.065, wavelength=18.0).settings
    legacy = replace(flat, rotate_deg=90)
    turn = replace(legacy, rotate_design=True)
    assert np.ptp(ring_phase(ring, legacy)) < 1e-10
    phase = ring_phase(ring, turn)
    assert np.ptp(phase) == pytest.approx(np.ptp(ring.wall.along_mm) * flat.twist / LAYER)
    np.testing.assert_array_equal(
        ring_phase(ring, flat), ring_phase(ring, replace(turn, rotate_deg=0))
    )


def test_vase_laps_carry_a_turned_extra_weave_between_the_same_printed_faces():
    sliced = sliced_tile(wall(), 0, 0)
    first = weave(amplitude=0)
    effect = design()
    extra = ExtraWeave(
        wave=effect.wave,
        amplitude=2.1,
        wavelength=18,
        twist=0.065,
        rotate_deg=67,
        rotate_design=True,
        twirl_mode="cyclic",
        twirl_amount=0.08,
    )
    vase = replace(first, settings=replace(first.settings, z_blend=True), extra_weaves=(extra,))
    path = build_zblend_path(sliced, vase)
    for lap in path.revolutions[::13]:
        a = sliced.layers[lap.source_layer_index].rings[0]
        b = sliced.layers[lap.target_layer_index].rings[0]
        u = a.u[:, None]
        expected_xy = (1 - u) * modulate_ring(a, vase).points + u * modulate_ring(b, vase).points
        np.testing.assert_allclose([(p.x, p.y) for p in lap.points], expected_xy, atol=1e-9)


@pytest.mark.parametrize("vase", [False, True])
def test_printed_wall_restores_the_same_design(vase):
    sliced = sliced_tile(wall(), 0, 0)
    pattern = design(amplitude=0.4, z_blend=vase)
    result = sliced.modulate(pattern, reproducible=True, prime_mm=0, end_early_mm=0)
    assert result.emission.lint_report.ok
    assert parse_weave_gcode(result.emission.gcode).pattern == pattern


@pytest.mark.parametrize(
    "turn,mode",
    [(90, "cyclic"), (90, "linear"), (90, "log"), (np.degrees(np.arctan2(4, 3)), "cyclic")],
)
def test_turned_periods_fit_a_square_cell_and_cross_both_joints(turn, mode):
    cell = same_pattern.Lattice(60, 0, 60)
    # Five cycles at the angle of a 3-4-5 triangle align on both steps.
    pattern = design(turn, twirl_mode=mode, twirl_repeats=5, stretch_repeats=5, swell_repeats=5)
    laid = same_pattern.nudge(pattern, cell, LAYER)
    assert laid.weaves[0].same and laid.pattern.settings.wall_cell
    (term,) = wall_pattern._swing_terms(laid.pattern, 60, 60, LAYER)
    u = np.linspace(-1, 61, 100)
    for x, y in [(60, 0), (0, 60)]:
        start = wall_pattern._shaped_term_phase(term, u, -u)
        end = wall_pattern._shaped_term_phase(term, u + y, -u + x)
        np.testing.assert_allclose(end - start, np.round(end - start), atol=1e-10)


@pytest.mark.parametrize(
    "options,reason",
    [
        (dict(twirl_mode="cyclic", twirl_amount=0.08), same_pattern.TURNED_CURVES),
        (dict(stretch_mode="cyclic", stretch_ratio=2.5), same_pattern.STRETCHED_WEAVE),
        (dict(swell_mode="cyclic", swell_amount=0.6), same_pattern.TURNED_SWELL),
    ],
)
def test_a_variation_that_would_jump_at_a_joint_runs_across_the_wall(options, reason):
    base = weave()
    settings = replace(base.settings, rotate_deg=67, rotate_design=True, **options)
    pattern = replace(base, settings=settings)
    refused = same_pattern.nudge(pattern, same_pattern.Lattice(60, 0, 60), LAYER)
    assert not refused.weaves[0].same and not refused.pattern.settings.wall_cell
    assert refused.weaves[0].refusal == reason
    assert refused.pattern == pattern


def test_plain_turned_shift_meets_both_steps_of_offset_rows():
    cell = same_pattern.Lattice(84, 42, 45)
    base = weave(twist=0.065)
    pattern = replace(base, settings=replace(base.settings, rotate_deg=67, rotate_design=True))
    placed = same_pattern.nudge(pattern, cell, LAYER)
    fit = placed.pattern.settings
    assert fit.wall_cell and fit.rotate_deg == 67
    angle = np.deg2rad(fit.rotate_deg)
    for x, y in [(84, 0), (42, 45)]:
        step = (x + 1j * y) * np.exp(-1j * angle)
        cycles = step.imag / fit.wavelength + step.real * fit.twist / LAYER
        assert cycles == pytest.approx(round(cycles))


def test_depth_bounds_cover_turned_variations_outside_the_unturned_rectangle():
    pattern = design()
    (term,) = wall_pattern._swing_terms(pattern, 240, 160, LAYER)
    left, bottom = np.meshgrid(np.arange(0, 240, 15), np.arange(0, 160, 10))
    low, high = wall_pattern._shaped_term_span(term, left, bottom, 15, 10)
    for dx in np.linspace(0, 15, 8):
        for dy in np.linspace(0, 10, 8):
            phase, _ = expected(pattern, 240, 160, left + dx + 0.5 * LAYER, bottom + dy)
            assert np.all(phase >= low - 1e-10) and np.all(phase <= high + 1e-10)


def test_mixed_bounds_count_the_same_coil_for_turned_and_unturned_weaves():
    base = weave(twist=0.065, wavelength=18.0)
    extra = ExtraWeave(
        wave=base.wave,
        amplitude=1,
        wavelength=18,
        twist=0.065,
        rotate_deg=67,
        rotate_design=True,
    )
    mixed = replace(base, extra_weaves=(extra,))
    ring = sliced_tile(wall(), 0, 0).layers[20].rings[0]
    face = ring.wall
    terms = wall_pattern._swing_terms(mixed, face.wall_w, face.wall_h, LAYER)
    for view, term in zip(mixed.weave_views(), terms, strict=True):
        phase = term.alpha * face.along_mm + term.beta * (face.across_mm - LAYER / 2) + term.gamma
        assert term.shaped is None
        np.testing.assert_allclose(phase, ring_phase(ring, view.settings), atol=1e-10)
