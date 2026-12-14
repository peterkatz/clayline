"""Twirl (requested 2026-12-10): Twist that changes up the pot.

Each layer gains an extra turn that grows (Linear), settles (Logarithmic) or
swings (Cyclic) from the bottom of the whole form to its top.  The phase at
a layer is the exact sum of every turn below it, one function of the layer,
so Vase mode's laps start where the layered print lays each layer, and a
weave laid the same on every tile of a wall still meets at every joint.
"""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

import numpy as np
import pytest

from clayline.wave import (
    evaluate_wave,
    modulate_ring,
    pattern_from_json,
    pattern_to_json,
    preset_pattern,
    ring_phase,
    twirl_share,
    twirl_turns,
)
from clayline.weave_models import ExtraWeave, Pattern, WeaveSettings

MODES = {
    "linear": {"twirl_mode": "linear", "twirl_amount": 0.2},
    "log": {"twirl_mode": "log", "twirl_amount": -0.15},
    "cyclic": {"twirl_mode": "cyclic", "twirl_amount": 0.3, "twirl_repeats": 2},
}


def _tumbler() -> Any:
    from test_wave_swell import _tumbler as tumbler

    return tumbler()


def _sine(**settings: Any) -> Pattern:
    values = {"amplitude": 2.0, "wavelength": 15.0, "twist": 0.03, **settings}
    return replace(preset_pattern("sine"), settings=WeaveSettings(**values))


@pytest.mark.parametrize("name", list(MODES))
def test_each_layer_gains_its_share_and_the_sum_starts_at_nothing(name: str) -> None:
    settings = WeaveSettings(**MODES[name])
    layers = 80.0
    x = np.linspace(0.0, layers, 4001)
    turns = twirl_turns(settings, x, layers)
    assert turns[0] == 0.0
    # The gain a layer is the share there, read off the sum.
    rate = np.gradient(turns, x)
    assert np.allclose(rate[1:-1], twirl_share(settings, x[1:-1] / layers), atol=1e-4)


def test_twirl_is_read_strictly_and_written_all_three_or_none() -> None:
    with pytest.raises(ValueError):
        WeaveSettings(twirl_mode="linear", twirl_amount=0.0)
    with pytest.raises(ValueError):
        WeaveSettings(twirl_mode="linear", twirl_amount=0.6)
    with pytest.raises(ValueError):
        WeaveSettings(twirl_amount=0.2)
    plain = json.loads(pattern_to_json(_sine()))["settings"]
    assert not [key for key in plain if key.startswith("twirl")]
    pattern = replace(
        _sine(**MODES["cyclic"]),
        extra_weaves=(ExtraWeave(wave=preset_pattern("sine").wave, amplitude=1.0, **MODES["log"]),),
    )
    text = pattern_to_json(pattern)
    assert pattern_from_json(text) == pattern
    partial = json.loads(text)
    del partial["settings"]["twirl_repeats"]
    with pytest.raises(ValueError):
        pattern_from_json(json.dumps(partial))
    from clayline.webui.app import needs_weave_settings_v4

    assert needs_weave_settings_v4(_sine(**MODES["linear"]))
    assert not needs_weave_settings_v4(_sine())


@pytest.mark.parametrize("twist", [0.03, 0.0])
@pytest.mark.parametrize("name", list(MODES))
def test_a_layered_ring_turns_by_twist_and_the_sum_and_still_closes(
    name: str, twist: float
) -> None:
    sliced = _tumbler()
    count = len(sliced.layers)
    plain = _sine(twist=twist)
    twirled = _sine(twist=twist, **MODES[name])
    for layer in sliced.layers[::7]:
        ring = layer.rings[0]
        here = ring_phase(ring, twirled.settings, layer_coordinate=float(layer.index))
        base = ring_phase(ring, plain.settings, layer_coordinate=float(layer.index))
        extra = twirl_turns(twirled.settings, float(layer.index), count)
        assert np.allclose(here - base, extra, atol=1e-12)
        modulated = modulate_ring(ring, twirled, layer_coordinate=float(layer.index))
        assert np.array_equal(modulated.points[0], modulated.points[-1])


@pytest.mark.parametrize("name", list(MODES))
def test_vase_mode_starts_each_lap_where_the_layered_print_lays_it(name: str) -> None:
    from clayline.weave_zblend import build_zblend_path

    sliced = _tumbler()
    pattern = _sine(z_blend=True, **MODES[name])
    path = build_zblend_path(sliced, pattern)
    rings = {layer.index: layer.rings[0] for layer in sliced.layers}
    checked = 0
    for revolution in path.revolutions:
        first = revolution.points[0]
        if revolution.is_level_rim or first.revolution_u != 0.0:
            continue
        layer = first.source_layer_index
        laid = ring_phase(rings[layer], pattern.settings, layer_coordinate=float(layer))[0]
        # The same place on the wave, a whole number of waves on.
        gap = first.wave_phase - laid
        assert abs(gap - round(gap)) < 1e-9
        checked += 1
    assert checked > 20


def test_a_print_of_chosen_layers_twirls_as_the_whole_form_does() -> None:
    from clayline.weave_range import select_layer_range

    sliced = _tumbler()
    pattern = _sine(**MODES["cyclic"])
    part = select_layer_range(sliced, (21, 40))
    for layer in part.layers[::5]:
        source = sliced.layers[layer.index + 20].rings[0]
        here = ring_phase(layer.rings[0], pattern.settings, layer_coordinate=layer.index + 20.0)
        there = ring_phase(source, pattern.settings, layer_coordinate=layer.index + 20.0)
        assert np.allclose(here, there, atol=1e-12)


@pytest.mark.parametrize("name", ["linear", "cyclic"])
def test_the_preview_draws_what_prints(name: str) -> None:
    from clayline.webui.weave_payload import pattern_payload

    sliced = _tumbler()
    pattern = _sine(**MODES[name])
    rows = pattern_payload(pattern, sliced)["unrolled"]["layers"]
    assert rows
    for row in rows:
        layer = row["layer"] - 1
        ring = max(sliced.layers[layer].rings, key=lambda r: r.circumference)
        u = np.asarray(row["x_mm"]) / ring.circumference
        phase = np.interp(u, ring.u, ring_phase(ring, pattern.settings, layer_coordinate=layer))
        expected = pattern.settings.amplitude * evaluate_wave(pattern, phase)
        assert np.max(np.abs(np.asarray(row["displacement_mm"]) - expected)) < 1e-3


@pytest.mark.parametrize("name", ["linear", "cyclic"])
def test_a_wall_tile_twirls_across_the_wall_and_closes(name: str) -> None:
    import test_wall_pattern as tiles

    from clayline.weave_zblend import build_zblend_path

    sliced = tiles.sliced_tile(tiles.wall(columns=2, rows=1), 0, 0)
    pattern = _sine(**MODES[name])
    plain = _sine()
    moved = False
    for layer in sliced.layers[1:-1:5]:
        (ring,) = layer.rings
        a = modulate_ring(ring, pattern, layer_coordinate=float(layer.index))
        b = modulate_ring(ring, plain, layer_coordinate=float(layer.index))
        assert np.array_equal(a.points[0], a.points[-1])
        moved = moved or not np.allclose(a.points, b.points)
    assert moved
    vase = replace(pattern, settings=replace(pattern.settings, z_blend=True))
    assert build_zblend_path(sliced, vase).revolutions


@pytest.mark.parametrize("name", ["linear", "cyclic"])
@pytest.mark.parametrize("rotate", [0.0, 37.0])
def test_a_twirled_weave_laid_the_same_on_every_tile_meets_at_the_joints(
    name: str, rotate: float
) -> None:
    from clayline import same_pattern
    from clayline.wall_pattern import _shaped_term_phase, _swing_terms

    layer = 1.5
    steps = same_pattern.Lattice(across=60.0, shift=0.0, up=50.0)
    pattern = _sine(twist=0.07, rotate_deg=rotate, wavelength=22.0, **MODES[name])
    laid = same_pattern.nudge(pattern, steps, layer, weaves=("same",)).pattern
    assert laid.settings.wall_cell
    assert laid.settings.twirl_mode == name
    # Read on one cell, as every tile laid the same reads its face: the
    # cell's right edge carries on into the next cell's left, and its top
    # into the cell above, by whole waves.
    (term,) = [t for t in _swing_terms(laid, steps.across, steps.up, layer) if t.kind == "weaves"]
    assert term.shaped is not None
    up = np.linspace(0.0, steps.up, 23)
    across = np.linspace(0.0, steps.across, 19)
    step_across = _shaped_term_phase(term, up, steps.across) - _shaped_term_phase(term, up, 0.0)
    assert np.allclose(step_across, np.round(step_across), atol=1e-6)
    if rotate:
        # Turned, the height up the wall turns with the place across it.
        step_up = _shaped_term_phase(term, steps.up, across + steps.shift) - _shaped_term_phase(
            term, 0.0, across
        )
        assert np.allclose(step_up, np.round(step_up), atol=1e-6)
    # As set, before the nudge, it would not meet.
    (raw,) = [t for t in _swing_terms(pattern, steps.across, steps.up, layer) if t.kind == "weaves"]
    stepped = _shaped_term_phase(raw, up, steps.across) - _shaped_term_phase(raw, up, 0.0)
    assert not np.allclose(stepped, np.round(stepped), atol=1e-3)


def test_on_rows_set_along_by_part_of_a_step_a_twirled_weave_runs_across_the_wall() -> None:
    from clayline import same_pattern

    pattern = _sine(twist=0.07, **MODES["linear"])
    bricks = same_pattern.Lattice(across=60.0, shift=30.0, up=50.0)
    laid = same_pattern.nudge(pattern, bricks, 1.5, weaves=("same",))
    assert not laid.weaves[0].same
    assert not laid.pattern.settings.wall_cell
    assert laid.pattern.settings == pattern.settings
    plain = same_pattern.nudge(_sine(twist=0.07), bricks, 1.5, weaves=("same",))
    assert plain.weaves[0].same


def test_the_wall_measure_bounds_a_twirled_weave() -> None:
    from clayline.wall_pattern import _across_turn, _across_turn_span

    settings = WeaveSettings(twist=-0.02, **MODES["cyclic"])
    rng = np.random.default_rng(3)
    left = rng.uniform(0.0, 300.0, 200)
    least, most = _across_turn_span(settings, left, 17.0, 300.0, 1.5)
    for dx in np.linspace(0.0, 17.0, 60):
        value = _across_turn(settings, left + dx, 300.0, 1.5)
        assert np.all(value >= least - 1e-9)
        assert np.all(value <= most + 1e-9)


def test_a_twirled_weave_laid_across_the_wall_says_why() -> None:
    """Asked to be the same on every tile, a twirled weave on rows set along
    runs across the wall, and the line beside its choice says so (requested
    2026-12-10)."""

    from clayline import same_pattern

    across = same_pattern.WeaveNudge(
        weave=1,
        lays=True,
        was=(18.0, 0.0, 0.1),
        now=(18.0, 0.0, 0.1),
        other=None,
        spacing_mm=18.0,
        ridge_deg=0.0,
        same=False,
    )
    line, _title, refused = same_pattern.weave_words(across, "same", False)
    assert line == refused == same_pattern.TWIRLED_WEAVE
    meets = same_pattern.WeaveNudge(
        weave=1,
        lays=True,
        was=(18.0, 0.0, 0.1),
        now=(18.0, 0.0, 0.1),
        other=None,
        spacing_mm=18.0,
        ridge_deg=0.0,
    )
    assert same_pattern.weave_words(meets, "same", False)[2] is None
