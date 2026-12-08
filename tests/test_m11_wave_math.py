from __future__ import annotations

import math
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
import pytest

import clayline as cl
from clayline.models import Point
from clayline.wave import (
    average_curve,
    evaluate_curve,
    extrusion_preset,
    modulate_ring,
    preset_pattern,
    ring_phase,
    ring_wave_count,
    settings_wave_count,
    weave_climb,
)
from clayline.weave_models import (
    CurvePoint,
    ExtraWeave,
    Pattern,
    Ring,
    RingProvenance,
    WeaveSettings,
)
from clayline.weave_range import select_layer_range

PRESETS = ("flat", "sine", "triangle", "sawtooth", "rounded-square", "pulse", "noise")
HAND_DRAWN = (
    CurvePoint(0.08, -0.6),
    CurvePoint(0.31, 0.9),
    CurvePoint(0.52, 0.2),
    CurvePoint(0.79, -0.8),
)


def _ring(
    *,
    closed: bool = True,
    circumference: float = 45.0,
    layer: int = 0,
    normals: np.ndarray | None = None,
) -> Ring:
    if closed:
        points = np.array(((0.0, 0.0), (3.0, 0.0), (2.0, 2.0), (0.0, 0.0)))
        u = np.array((0.0, 0.3, 0.7, 1.0))
    else:
        points = np.array(((0.0, 0.0), (3.0, 0.0), (2.0, 2.0)))
        u = np.array((0.0, 0.4, 1.0))
    if normals is None:
        normals = np.tile((0.0, 1.0), (len(points), 1))
    return Ring(
        provenance=RingProvenance(layer, 0),
        z=float(layer),
        points=points,
        outward_normals=normals,
        u=u,
        closed=closed,
        is_hole=False,
        circumference=circumference,
        signed_area=3.0 if closed else 0.0,
        centroid=Point(100.0, 100.0),
    )


@pytest.mark.parametrize("name", PRESETS)
def test_every_preset_is_exactly_c0_and_c1_across_periodic_wrap(name: str) -> None:
    points = preset_pattern(name).wave
    epsilon = 1e-7

    assert evaluate_curve(points, 0.0) == evaluate_curve(points, 1.0)
    slope_left = (evaluate_curve(points, 0.0) - evaluate_curve(points, -epsilon)) / epsilon
    slope_right = (evaluate_curve(points, epsilon) - evaluate_curve(points, 0.0)) / epsilon
    assert slope_left == pytest.approx(slope_right, rel=1e-4, abs=2e-3)


def test_hand_drawn_curve_is_c0_and_c1_when_no_point_is_at_zero() -> None:
    epsilon = 1e-6

    assert evaluate_curve(HAND_DRAWN, -1.0) == evaluate_curve(HAND_DRAWN, 2.0)
    slope_left = (evaluate_curve(HAND_DRAWN, 0.0) - evaluate_curve(HAND_DRAWN, -epsilon)) / epsilon
    slope_right = (evaluate_curve(HAND_DRAWN, epsilon) - evaluate_curve(HAND_DRAWN, 0.0)) / epsilon
    assert slope_left == pytest.approx(slope_right, rel=1e-4, abs=2e-3)


@pytest.mark.parametrize(
    "points",
    [*(preset_pattern(name).wave for name in PRESETS), HAND_DRAWN],
    ids=(*PRESETS, "hand-drawn"),
)
def test_periodic_cubic_never_overshoots_either_segment_endpoint(
    points: tuple[CurvePoint, ...],
) -> None:
    for index, point in enumerate(points):
        following = points[(index + 1) % len(points)]
        end = following.u + (1.0 if index == len(points) - 1 else 0.0)
        phases = np.linspace(point.u, end, 501)
        values = evaluate_curve(points, phases)
        lower, upper = sorted((point.value, following.value))
        assert np.min(values) >= lower - 1e-12
        assert np.max(values) <= upper + 1e-12


def test_curve_evaluation_is_vectorized_periodic_and_constants_are_exact() -> None:
    constant = (CurvePoint(0.17, 0.375), CurvePoint(0.61, 0.375))
    phase = np.array((-10.2, -1.0, 0.0, 0.17, 0.99, 1.17, 22.4))

    values = evaluate_curve(constant, phase)

    assert isinstance(values, np.ndarray)
    assert np.array_equal(values, np.full(len(phase), 0.375))
    assert evaluate_curve(constant, -123.25) == 0.375
    assert average_curve(constant, -9.75, 17.125) == 0.375


def test_exact_piecewise_cubic_average_handles_wrap_cycles_negative_and_reverse() -> None:
    smooth_step_cycle = (CurvePoint(0.0, 0.0), CurvePoint(0.5, 1.0))

    assert average_curve(smooth_step_cycle, 0.0, 0.25) == pytest.approx(0.1875)
    assert average_curve(smooth_step_cycle, 0.0, 0.5) == pytest.approx(0.5)
    assert average_curve(smooth_step_cycle, 0.0, 1.0) == pytest.approx(0.5)
    assert average_curve(smooth_step_cycle, 2.0, -2.0) == pytest.approx(0.5)
    assert average_curve(smooth_step_cycle, -1.25, 2.25) == pytest.approx(51.0 / 112.0)
    assert average_curve(smooth_step_cycle, 0.9, 1.1) == pytest.approx(0.036)
    assert average_curve(smooth_step_cycle, 0.42, 0.42) == evaluate_curve(smooth_step_cycle, 0.42)


def test_periodic_average_is_additive_even_when_first_point_is_not_zero() -> None:
    whole = average_curve(HAND_DRAWN, -2.31, 4.72) * (4.72 + 2.31)
    parts = math.fsum(
        (
            average_curve(HAND_DRAWN, -2.31, -0.4) * 1.91,
            average_curve(HAND_DRAWN, -0.4, 1.17) * 1.57,
            average_curve(HAND_DRAWN, 1.17, 4.72) * 3.55,
        )
    )

    assert whole == pytest.approx(parts, abs=1e-12)


def test_closed_wave_count_uses_half_up_ties_and_never_falls_below_one() -> None:
    assert ring_wave_count(_ring(circumference=45.0), 18.0) == 3
    assert ring_wave_count(_ring(circumference=44.999999), 18.0) == 2
    assert ring_wave_count(_ring(circumference=1.0), 18.0) == 1


def test_open_ring_uses_literal_mm_wavelength_without_rounding() -> None:
    ring = _ring(closed=False, circumference=45.0, layer=2)
    settings = WeaveSettings(wavelength=18.0, twist=0.25)

    assert ring_wave_count(ring, settings.wavelength) == 2.5
    assert np.array_equal(ring_phase(ring, settings), np.array((0.5, 1.5, 3.0)))


def test_ring_phase_uses_real_valued_layer_coordinate_for_twist() -> None:
    ring = _ring(circumference=36.0, layer=7)
    settings = WeaveSettings(wavelength=18.0, twist=0.5)

    phase = ring_phase(ring, settings, layer_coordinate=2.25)

    assert phase[0] == 1.125
    assert phase[-1] == 3.125
    assert not phase.flags.writeable


def test_modulation_is_along_supplied_local_normals_not_centroid_radials() -> None:
    normals = np.array(((0.0, 1.0), (0.0, 1.0), (0.0, 1.0), (0.0, 1.0)))
    ring = _ring(circumference=36.0, normals=normals)
    pattern = Pattern(
        wave=(CurvePoint(0.0, 1.0), CurvePoint(0.5, 1.0)),
        settings=WeaveSettings(amplitude=2.0, wavelength=18.0),
    )

    result = modulate_ring(ring, pattern)

    assert np.array_equal(result.points - ring.points, normals * 2.0)
    radial = ring.points[1] - np.array((ring.centroid.x, ring.centroid.y))
    radial /= np.linalg.norm(radial)
    assert not np.allclose(result.points[1] - ring.points[1], radial * 2.0)


@pytest.mark.parametrize("name", PRESETS)
def test_modulated_closed_ring_closes_bit_exactly_for_every_preset(name: str) -> None:
    pattern = preset_pattern(name)
    pattern = Pattern(
        wave=pattern.wave,
        extrusion=pattern.extrusion,
        settings=WeaveSettings(amplitude=7.25, wavelength=18.0, twist=0.37),
        name=pattern.name,
        seed=pattern.seed,
    )

    result = modulate_ring(_ring(circumference=45.0, layer=11), pattern)

    assert np.array_equal(result.points[0], result.points[-1])
    assert np.array_equal(result.wave_values[0], result.wave_values[-1])
    assert result.wave_phase[-1] - result.wave_phase[0] == 3.0
    assert all(
        not array.flags.writeable
        for array in (
            result.points,
            result.wave_phase,
            result.wave_values,
            result.extrusion_phase,
            result.extrusion_multiplier,
        )
    )


def test_extrusion_presets_are_editable_bounded_and_wave_preserving() -> None:
    base = preset_pattern("triangle")
    ridge = extrusion_preset("ridge boost", base=base)
    flat = extrusion_preset("flat", base=ridge)
    phases = np.linspace(0.0, 1.0, 1001)

    assert ridge.wave == base.wave
    assert ridge.settings == base.settings
    # Triangle crests at 0.25, so the swell keeps the legacy placement —
    # byte-identical to every pre-2026-07-20 sine/triangle job.
    assert ridge.extrusion[0] == CurvePoint(0.0, 1.1)
    assert ridge.extrusion[1] == CurvePoint(0.25, 1.4)
    assert evaluate_curve(ridge.extrusion, phases).min() >= 1.0
    assert evaluate_curve(ridge.extrusion, phases).max() <= 1.4
    assert np.array_equal(evaluate_curve(flat.extrusion, phases), np.ones(len(phases)))


def test_ridge_boost_swell_sits_on_the_actual_wave_crest() -> None:
    """2026-07-20 (Pete: 'doesn't line up with the ridges at all'): the boost
    must crest where the ACTIVE wave crests — fitted textures and asymmetric
    drawn curves crest anywhere, not at the sine's 0.25."""

    phases = np.linspace(0.0, 1.0, 4096, endpoint=False)

    def crest(curve) -> float:
        return float(phases[int(np.argmax(evaluate_curve(curve, phases)))])

    cases = [preset_pattern(name) for name in ("sine", "triangle", "sawtooth", "pulse")]
    cases.append(
        replace(
            Pattern(),
            wave=(
                CurvePoint(0.0, -0.2),
                CurvePoint(0.35, 0.1),
                CurvePoint(0.6, 1.0),
                CurvePoint(0.8, -0.6),
            ),
        )
    )
    for base in cases:
        ridge = extrusion_preset("ridge-boost", base=base)
        lag = abs(crest(ridge.extrusion) - crest(base.wave))
        lag = min(lag, 1.0 - lag)  # periodic distance
        assert lag <= 0.03, f"boost misses the crest by {lag:.3f} cycles"


def test_trough_boost_swell_sits_on_the_actual_wave_trough() -> None:
    """Mirror of ridge-boost: the extrusion curve's 1.4 SWELL (its own
    crest) must sit on the wave's LOWEST point (its trough), not the
    wave's crest — valleys round into soft beads instead of creases.
    Fitted textures and asymmetric drawn curves trough anywhere."""

    phases = np.linspace(0.0, 1.0, 4096, endpoint=False)

    def crest(curve) -> float:
        return float(phases[int(np.argmax(evaluate_curve(curve, phases)))])

    def trough(curve) -> float:
        return float(phases[int(np.argmin(evaluate_curve(curve, phases)))])

    cases = [preset_pattern(name) for name in ("sine", "triangle", "sawtooth", "pulse")]
    cases.append(
        replace(
            Pattern(),
            wave=(
                CurvePoint(0.0, -0.2),
                CurvePoint(0.35, 0.1),
                CurvePoint(0.6, 1.0),
                CurvePoint(0.8, -0.6),
            ),
        )
    )
    for base in cases:
        trough_boost = extrusion_preset("trough-boost", base=base)
        # The swell (extrusion's own crest, the 1.4 point) parks on the
        # wave's trough — not the extrusion's own trough.
        lag = abs(crest(trough_boost.extrusion) - trough(base.wave))
        lag = min(lag, 1.0 - lag)  # periodic distance
        assert lag <= 0.03, f"boost misses the trough by {lag:.3f} cycles"


def test_trough_boost_flat_wave_keeps_the_legacy_0_75_placement() -> None:
    """A flat wave has no real trough, so trough-boost keeps its pinned
    legacy placement: the 1.4 swell parks at 0.75 (0.25 + 0.5, the
    trough-side counterpart of ridge-boost's 0.25 on a flat wave)."""

    base = preset_pattern("flat")
    trough_boost = extrusion_preset("trough-boost", base=base)
    phases = np.linspace(0.0, 1.0, 1001)

    assert trough_boost.wave == base.wave
    assert trough_boost.settings == base.settings
    assert trough_boost.extrusion[0] == CurvePoint(0.0, 1.1)
    assert trough_boost.extrusion[1] == CurvePoint(0.25, 1.0)
    assert trough_boost.extrusion[2] == CurvePoint(0.5, 1.1)
    assert trough_boost.extrusion[3] == CurvePoint(0.75, 1.4)
    assert evaluate_curve(trough_boost.extrusion, phases).min() >= 1.0
    assert evaluate_curve(trough_boost.extrusion, phases).max() <= 1.4


@pytest.mark.parametrize("bad", (0.0, -1.0, math.inf, math.nan))
def test_wave_count_refuses_nonpositive_or_nonfinite_wavelength(bad: float) -> None:
    with pytest.raises(ValueError, match="wavelength"):
        ring_wave_count(_ring(), bad)


# --- Rotate round a pot (requested 2026-12-07) ----------------------------------
#
# A turned weave leans its crests from upright by its turn and keeps its
# wavelength measured across them: round each layer it fits the whole count
# nearest circumference * cos(turn) / wavelength, so the seam closes, and from
# one layer to the next it climbs layer height * sin(turn) / wavelength of a
# wave, added to its Twist.  Twist alone leans the crests too, but closes them
# up across the lean.

_MESH = Path(__file__).resolve().parent / "fixtures" / "mesh"
_TURNS = (0.0, 30.0, 60.0, 89.0, 90.0, 120.0, -45.0, 180.0)


@cache
def _sliced_cylinder() -> Any:
    return cl.load_mesh(_MESH / "cylinder.obj").slice(
        layer_height=2.0, first_layer_height=2.0, sample_spacing=1.0, bead_width=5.0
    )


def _turned(rotate_deg: float, *, twist: float = 0.0, wavelength: float = 20.0) -> Pattern:
    sine = preset_pattern("sine")
    return Pattern(
        wave=sine.wave,
        extrusion=sine.extrusion,
        settings=WeaveSettings(
            amplitude=2.0, wavelength=wavelength, twist=twist, rotate_deg=rotate_deg
        ),
        name="turned",
    )


def _wall_rings(sliced: Any) -> list[Ring]:
    return [ring for layer in sliced.layers for ring in layer.rings if ring.closed]


def test_rotate_zero_lays_every_pot_ring_bit_for_bit_as_before() -> None:
    sliced = _sliced_cylinder()
    pattern = _turned(0.0, twist=0.31)
    for ring in _wall_rings(sliced):
        count = ring_wave_count(ring, 20.0)
        assert settings_wave_count(ring, pattern.settings) == count
        assert weave_climb(ring, pattern.settings) == 0.31
        layer = ring.provenance.layer_index
        for spiral in (False, True):
            expected = (
                ring.u * (float(count) + 0.31) + layer * 0.31
                if spiral
                else ring.u * float(count) + layer * 0.31
            )
            assert np.array_equal(ring_phase(ring, pattern.settings, spiral=spiral), expected)


@pytest.mark.parametrize("turn", _TURNS)
def test_a_turned_weave_closes_its_seam_on_every_layer(turn: float) -> None:
    sliced = _sliced_cylinder()
    pattern = _turned(turn, twist=0.07)
    for ring in _wall_rings(sliced):
        count = settings_wave_count(ring, pattern.settings)
        assert isinstance(count, int)
        cycles = ring.circumference * math.cos(math.radians(turn)) / 20.0
        assert abs(count - cycles) <= 0.5
        phase = ring_phase(ring, pattern.settings)
        assert phase[-1] - phase[0] == pytest.approx(count, abs=1e-9)
        modulated = modulate_ring(ring, pattern)
        assert np.array_equal(modulated.points[0], modulated.points[-1])
        assert modulated.wave_values[0] == pytest.approx(modulated.wave_values[-1], abs=1e-9)


def test_a_quarter_turn_lays_level_ridges_round_the_pot() -> None:
    sliced = _sliced_cylinder()
    pattern = _turned(90.0)
    pushes = []
    for ring in _wall_rings(sliced)[:12]:
        assert settings_wave_count(ring, pattern.settings) == 0
        modulated = modulate_ring(ring, pattern)
        values = modulated.wave_values
        assert np.ptp(values) == pytest.approx(0.0, abs=1e-9)
        pushes.append(float(values[0]))
    # One wave up the pot every wavelength: 20 mm is 10 layers of 2 mm.
    assert pushes[0] == pytest.approx(pushes[10], abs=1e-9)
    assert np.ptp(pushes) > 1.0


def _gradient(ring: Ring, settings: WeaveSettings) -> tuple[float, float]:
    """Waves per mm round the ring and per mm up the pot."""

    return (
        settings_wave_count(ring, settings) / ring.circumference,
        weave_climb(ring, settings) / ring.layer_mm,
    )


def test_a_turn_keeps_the_wavelength_across_the_crests_and_twist_closes_it_up() -> None:
    ring = _wall_rings(_sliced_cylinder())[5]
    turned = _turned(45.0).settings
    around, up = _gradient(ring, turned)
    lean = math.degrees(math.atan2(up, around))
    across = 1.0 / math.hypot(around, up)
    # The whole count rounds the lean and spacing by less than half a wave round.
    slack = 0.5 / ring.circumference
    assert lean == pytest.approx(45.0, abs=math.degrees(slack / around))
    assert across == pytest.approx(20.0, rel=slack / around)
    # Twist leaning the crests just as far keeps the unturned count, and its
    # waves close up to cos 45 of the wavelength across the crests.
    count = ring_wave_count(ring, 20.0)
    twist = count / ring.circumference * ring.layer_mm
    twisted = _turned(0.0, twist=twist).settings
    around, up = _gradient(ring, twisted)
    assert math.degrees(math.atan2(up, around)) == pytest.approx(45.0)
    assert 1.0 / math.hypot(around, up) == pytest.approx(
        ring.circumference / count * math.cos(math.radians(45.0))
    )


def test_a_positive_turn_leans_the_crests_counter_clockwise_seen_from_outside() -> None:
    rings = _wall_rings(_sliced_cylinder())
    pattern = _turned(60.0)
    below, above = rings[10], rings[11]
    # Each ring runs counter-clockwise seen from above, so seen from outside
    # its samples run left to right.
    assert below.signed_area > 0.0 and above.signed_area > 0.0
    count = settings_wave_count(below, pattern.settings)
    assert count == settings_wave_count(above, pattern.settings) > 0

    def crest_angle(ring: Ring) -> float:
        values = modulate_ring(ring, pattern).wave_values[:-1]
        index = int(np.argmax(values))
        x, y = ring.points[index] - (ring.centroid.x, ring.centroid.y)
        return math.atan2(y, x)

    # One layer up, the crests stand further clockwise seen from above: to the
    # left seen from outside, as an upright line turned counter-clockwise.
    apart = 2.0 * math.pi / count
    step = math.remainder(crest_angle(above) - crest_angle(below), apart)
    climb = weave_climb(below, pattern.settings)
    assert climb > 0.0
    assert step < 0.0
    assert step == pytest.approx(-climb * apart, abs=2.0 * math.pi / below.sample_count)


def test_a_range_print_keeps_a_turned_weave_where_the_whole_pot_lays_it() -> None:
    sliced = _sliced_cylinder()
    pattern = _turned(35.0, twist=0.05)
    part = select_layer_range(sliced, (6, 15))
    for local, layer in enumerate(part.layers):
        source = part.source_layer_start + local
        whole = sliced.layers[source].rings[0]
        ring = layer.rings[0]
        assert ring.layer_mm == whole.layer_mm == 2.0
        assert np.array_equal(
            ring_phase(ring, pattern.settings, layer_coordinate=source),
            ring_phase(whole, pattern.settings),
        )


def test_a_held_turned_weave_holds_its_turned_count_at_the_widest_ring() -> None:
    ring = _wall_rings(_sliced_cylinder())[3]
    settings = replace(_turned(60.0).settings, hold_wave_count=True)
    held = settings_wave_count(ring, settings)
    assert held == math.floor(ring.hold_circumference * 0.5 / 20.0 + 0.5)


def test_a_ring_made_by_hand_is_refused_a_turn_and_keeps_its_twist_unturned() -> None:
    settings = _turned(20.0).settings
    with pytest.raises(ValueError, match="layer height"):
        ring_phase(_ring(), settings)
    assert weave_climb(_ring(), _turned(0.0, twist=0.2).settings) == 0.2
    with pytest.raises(ValueError, match="layer_mm"):
        replace(_ring(), layer_mm=-1.0)


def test_the_unrolled_preview_lays_a_turned_weave_as_it_prints() -> None:
    from clayline.webui.weave_payload import unrolled_pattern_payload, wavelength_readout

    sliced = _sliced_cylinder()
    level = unrolled_pattern_payload(sliced, _turned(90.0), layer_count=12)
    rows = level["layers"]
    assert {row["waves"] for row in rows} == {0}
    for row in rows:
        assert np.ptp(row["displacement_mm"]) == pytest.approx(0.0, abs=1e-6)
    assert np.ptp([row["displacement_mm"][0] for row in rows]) > 1.0
    # Each row is the ring the layered print lays.
    for row in unrolled_pattern_payload(sliced, _turned(35.0, twist=0.05))["layers"]:
        index = row["layer"] - 1
        ring = sliced.layers[index].rings[0]
        values = modulate_ring(ring, _turned(35.0, twist=0.05)).wave_values
        x = np.asarray(row["x_mm"]) / ring.circumference
        expected = 2.0 * np.interp(x, ring.u, values)
        assert np.allclose(row["displacement_mm"], expected, atol=0.05)
    # Past a quarter turn the waves run the other way round; the page says how many.
    extra = ExtraWeave(
        wave=preset_pattern("triangle").wave, amplitude=0.5, wavelength=15.0, rotate_deg=-150.0
    )
    pattern = replace(_turned(120.0), extra_weaves=(extra,))
    for row in unrolled_pattern_payload(sliced, pattern)["layers"]:
        ring = sliced.layers[row["layer"] - 1].rings[0]
        one = settings_wave_count(ring, pattern.settings)
        two = settings_wave_count(ring, extra.on_wall(pattern.settings).settings)
        assert one < 0 and two < 0
        assert row["waves"] == -one
        assert row["waves_label"] == f"{-one} + {-two}"
    readout = wavelength_readout(sliced, pattern)
    assert readout["widest"]["waves"] > 0
    assert "-" not in readout["label"]
    # The line under Wavelength says the spacing is across the ridges.
    count = readout["widest"]["waves"]
    assert readout["label"].startswith(
        f"20 mm apart across the ridges \N{ALMOST EQUAL TO} {count} waves round the widest ring"
    )
    for hold in (False, True):
        turned = _turned(90.0)
        level = replace(turned, settings=replace(turned.settings, hold_wave_count=hold))
        assert wavelength_readout(sliced, level)["label"] == (
            "20 mm apart across the ridges \N{MIDDLE DOT} the ridges lie level round the pot"
        )
    assert "across the ridges" not in wavelength_readout(sliced, _turned(0.0))["label"]


def test_a_turned_weave_saved_and_reopened_lays_the_same_pot() -> None:
    from clayline.wave import pattern_from_json, pattern_to_json

    extra = ExtraWeave(
        wave=preset_pattern("triangle").wave, amplitude=0.5, wavelength=15.0, rotate_deg=-20.0
    )
    pattern = replace(_turned(40.0, twist=0.02), extra_weaves=(extra,))
    reopened = pattern_from_json(pattern_to_json(pattern))
    assert reopened.settings.rotate_deg == 40.0
    assert reopened.extra_weaves[0].rotate_deg == -20.0
    for ring in _wall_rings(_sliced_cylinder())[:6]:
        first, again = modulate_ring(ring, pattern), modulate_ring(ring, reopened)
        assert np.array_equal(first.points, again.points)
        assert np.array_equal(first.extra_wave_phases[0], again.extra_wave_phases[0])
    # A file saved before Rotate existed opens unturned and lays as it did.
    plain = _turned(0.0, twist=0.02)
    assert "rotate_deg" not in pattern_to_json(plain)
    assert pattern_from_json(pattern_to_json(plain)).settings.rotate_deg == 0.0


@cache
def _sliced_bowl() -> Any:
    return cl.load_mesh(_MESH / "bowl.obj").slice(
        layer_height=2.0, first_layer_height=2.0, sample_spacing=1.0, bead_width=5.0
    )


def _up_the_wall(ring: Ring) -> float:
    return float(np.mean(ring.surface_height_mm[:-1]))


def test_a_turned_weave_on_a_flared_bowl_measures_its_waves_up_the_wall() -> None:
    sliced = _sliced_bowl()
    rings = [layer.rings[0] for layer in sliced.layers if layer.rings and layer.rings[0].closed]
    middle = len(rings) // 2
    below, above = rings[middle], rings[middle + 1]
    up = _up_the_wall(above) - _up_the_wall(below)
    # The bowl's wall leans well out: a layer 2 mm tall climbs further up it.
    assert up > 2.0 / math.cos(math.radians(25.0))
    # A quarter turn: ridges lie level, one wave for every 20 mm up the wall.
    level = _turned(90.0).settings
    for ring in (below, above):
        phase = ring_phase(ring, level)
        assert np.ptp(phase) == pytest.approx(0.0, abs=1e-12)
    step = ring_phase(above, level)[0] - ring_phase(below, level)[0]
    assert step == pytest.approx(up / 20.0, rel=1e-12)
    # At 45 the ridges lean 45 degrees on the wall and stay 20 mm apart
    # across them, give or take the whole count round each layer.
    turned = _turned(45.0).settings
    count = settings_wave_count(below, turned)
    around = count / below.circumference
    climb = (ring_phase(above, turned)[0] - ring_phase(below, turned)[0]) / up
    slack = 0.5 / below.circumference / around
    assert math.degrees(math.atan2(climb, around)) == pytest.approx(45.0, abs=math.degrees(slack))
    assert 1.0 / math.hypot(around, climb) == pytest.approx(20.0, rel=slack)
    # A lap of the spiral from this ring climbs by the same rise.
    assert below.rise_mm == pytest.approx(up, rel=1e-12)
    assert weave_climb(below, turned) == pytest.approx(climb * up, rel=1e-12)


def test_a_supports_artwork_meets_a_turned_weave_where_the_wall_lays_it() -> None:
    from clayline.support_patterns import SupportArtwork

    sliced = _sliced_cylinder()
    ring = _wall_rings(sliced)[6]
    zero = np.zeros(len(ring.u))
    for vase in (False, True):
        turned = _turned(40.0, twist=0.03)
        pattern = replace(turned, settings=replace(turned.settings, z_blend=vase))
        artwork = SupportArtwork(sliced, pattern)
        push, _flow = artwork.evaluate(
            ring,
            parent_u=ring.u,
            extension_mm=zero,
            height=np.full(len(ring.u), ring.z),
            weaves=True,
            images=False,
            web=False,
        )
        # At the wall the support carries the wave the wall is laid with.
        expected = 2.0 * evaluate_curve(pattern.wave, ring_phase(ring, pattern.settings))
        assert np.allclose(push, expected, atol=1e-9)
    # Up a Vase lap it climbs as the spiral does, a whole lap's climb a layer up.
    top, _flow = artwork.evaluate(
        ring,
        parent_u=ring.u,
        extension_mm=zero,
        height=np.full(len(ring.u), ring.z + sliced.layer_height),
        weaves=True,
        images=False,
        web=False,
    )
    climbed = ring_phase(ring, pattern.settings) + weave_climb(ring, pattern.settings)
    assert np.allclose(top, 2.0 * evaluate_curve(pattern.wave, climbed), atol=1e-9)
