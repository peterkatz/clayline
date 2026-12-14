"""Swell (requested 2026-12-10): the wave's depth changes along the wall.

Round the layer or up the layers, between 1 - |amount| of Amplitude and all
of it, never more.  It rides the depth Wave depth on curves already uses, so
the layered print, Vase mode, wall tiles, the preview, the supports and the
corner points all read it; the clay track is never swelled.  Round a closed
layer only Cyclic closes at the seam, and anything else there is refused.
Its four settings are written together or not at all, and a job that uses it
is a settings version 0.25.4 refuses.
"""

from __future__ import annotations

import json
from dataclasses import replace
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import pytest

import clayline as cl
from clayline.wave import (
    SWELL_SEAM_REFUSAL,
    evaluate_wave,
    modulate_ring,
    pattern_from_json,
    pattern_to_json,
    preset_pattern,
    ring_curvature_scales,
    ring_phase,
    swell_factor,
)
from clayline.weave_models import ExtraWeave, Pattern, WeaveSettings

ROOT = Path(__file__).resolve().parents[1]
MESH = ROOT / "tests" / "fixtures" / "mesh"
QUIET = {"reproducible": True, "prime_mm": 0.0, "end_early_mm": 0.0}

UP = {
    "linear": {"swell_mode": "linear", "swell_axis": "up", "swell_amount": 0.6},
    "log-reversed": {"swell_mode": "log", "swell_axis": "up", "swell_amount": -0.5},
    "cyclic": {"swell_mode": "cyclic", "swell_axis": "up", "swell_amount": 0.8, "swell_repeats": 2},
}
ROUND = {"swell_mode": "cyclic", "swell_axis": "round", "swell_amount": 0.7, "swell_repeats": 3}


def _tumbler() -> Any:
    return cl.load_mesh(MESH / "tall-tumbler.obj", fit_height=100.0).slice(nozzle=5.0)


def _sine(**settings: Any) -> Pattern:
    values = {"amplitude": 2.0, "wavelength": 15.0, "twist": 0.03, **settings}
    return replace(preset_pattern("sine"), settings=WeaveSettings(**values))


def _push(ring: Any, modulated: Any) -> np.ndarray:
    return np.einsum("ij,ij->i", modulated.points - ring.points, ring.outward_normals)


# --- the factor ------------------------------------------------------------


@pytest.mark.parametrize("mode", ["linear", "log", "cyclic"])
@pytest.mark.parametrize("amount", [0.4, -0.4, 1.0, -1.0])
def test_the_factor_runs_between_one_less_the_amount_and_one(mode: str, amount: float) -> None:
    settings = WeaveSettings(swell_mode=mode, swell_amount=amount, swell_repeats=2)
    t = np.linspace(0.0, 1.0, 2001)
    factor = swell_factor(settings, t)
    assert factor.max() <= 1.0 + 1e-12
    assert factor.min() >= 1.0 - abs(amount) - 1e-12
    assert abs(factor.min() - (1.0 - abs(amount))) < 1e-6 or mode == "log"
    if mode != "cyclic":
        # Shallowest at the top one way, at the bottom the other.
        assert bool(factor[-1] < factor[0]) is (amount > 0)
    flipped = replace(settings, swell_amount=-amount)
    assert np.allclose(swell_factor(flipped, t), factor[::-1], atol=1e-12)


def test_swell_is_read_strictly_and_written_all_four_or_none() -> None:
    with pytest.raises(ValueError):
        WeaveSettings(swell_mode="linear", swell_amount=0.0)
    with pytest.raises(ValueError):
        WeaveSettings(swell_mode="linear", swell_amount=1.5)
    with pytest.raises(ValueError):
        WeaveSettings(swell_mode="linear", swell_axis="sideways")
    with pytest.raises(ValueError):
        WeaveSettings(swell_amount=0.3)
    plain = json.loads(pattern_to_json(_sine()))["settings"]
    assert not [key for key in plain if key.startswith("swell")]
    pattern = replace(
        _sine(**UP["cyclic"]),
        extra_weaves=(ExtraWeave(wave=preset_pattern("sine").wave, amplitude=1.0, **ROUND),),
    )
    text = pattern_to_json(pattern)
    payload = json.loads(text)
    assert payload["settings"]["swell_repeats"] == 2
    assert payload["extra_weaves"][0]["settings"]["swell_axis"] == "round"
    assert pattern_from_json(text) == pattern
    partial = json.loads(text)
    del partial["settings"]["swell_axis"]
    with pytest.raises(ValueError):
        pattern_from_json(json.dumps(partial))


def test_the_server_writes_v4_for_a_swelled_weave_and_a_print_file_brings_it_back() -> None:
    from clayline.weave_restore import parse_weave_gcode
    from clayline.webui.app import needs_weave_settings_v4

    assert needs_weave_settings_v4(_sine(**UP["linear"]))
    assert not needs_weave_settings_v4(_sine())
    sliced = _tumbler()
    for vase in (False, True):
        pattern = _sine(z_blend=vase, **UP["cyclic"])
        gcode = sliced.modulate(pattern, **QUIET).emission.gcode
        assert parse_weave_gcode(gcode).pattern == pattern


# --- up the layers ---------------------------------------------------------


@pytest.mark.parametrize("name", list(UP))
def test_up_the_layers_each_layer_lays_its_share_and_closes(name: str) -> None:
    sliced = _tumbler()
    plain = _sine()
    swelled = _sine(**UP[name])
    count = len(sliced.layers)
    for layer in sliced.layers[::6]:
        ring = layer.rings[0]
        a = modulate_ring(ring, swelled, layer_coordinate=layer.index)
        b = modulate_ring(ring, plain, layer_coordinate=layer.index)
        assert np.array_equal(a.points[0], a.points[-1])
        factor = float(swell_factor(swelled.settings, (layer.index + 0.5) / count))
        assert np.allclose(_push(ring, a), factor * _push(ring, b), atol=1e-9)
        # The clay track is never swelled.
        assert np.array_equal(a.extrusion_multiplier, b.extrusion_multiplier)
        assert np.array_equal(a.wave_phase, b.wave_phase)


def test_up_the_layers_counts_the_whole_form_for_a_print_of_chosen_layers() -> None:
    from clayline.weave_range import select_layer_range

    sliced = _tumbler()
    pattern = _sine(**UP["linear"])
    part = select_layer_range(sliced, (11, 30))
    whole = {layer.index: layer.rings[0] for layer in sliced.layers}
    for layer in part.layers[::4]:
        ring = layer.rings[0]
        source = whole[layer.index + 10]
        here = ring_curvature_scales(ring, pattern.settings)[0]
        there = ring_curvature_scales(source, pattern.settings)[0]
        assert np.allclose(here, there, atol=1e-12)


@pytest.mark.parametrize("name", list(UP))
def test_vase_mode_swells_up_the_spiral_and_its_laps_join(name: str) -> None:
    from clayline.weave_zblend import build_zblend_path

    sliced = _tumbler()
    path = build_zblend_path(sliced, _sine(z_blend=True, **UP[name]))
    plain = build_zblend_path(sliced, _sine(z_blend=True))
    count = len(sliced.layers)
    settings = _sine(**UP[name]).settings
    for revolution, other in zip(path.revolutions, plain.revolutions, strict=True):
        # Read where the spiral is, a fraction of a layer at a time, as the
        # fades are.
        for point, unswelled in zip(revolution.points, other.points, strict=True):
            place = point.source_layer_index + point.revolution_u
            factor = float(swell_factor(settings, place / count))
            assert point.amplitude_scale == pytest.approx(unswelled.amplitude_scale * factor)
            assert point.extrusion_multiplier == unswelled.extrusion_multiplier
    for below, above in pairwise(path.revolutions):
        assert (below.points[-1].x, below.points[-1].y) == (above.points[0].x, above.points[0].y)


# --- round the layer -------------------------------------------------------


def test_round_a_closed_layer_cyclic_closes_and_linear_is_refused() -> None:
    sliced = _tumbler()
    ring = sliced.layers[20].rings[0]
    swelled = _sine(**ROUND)
    a = modulate_ring(ring, swelled, layer_coordinate=20)
    b = modulate_ring(ring, _sine(), layer_coordinate=20)
    assert np.array_equal(a.points[0], a.points[-1])
    depth = ring_curvature_scales(ring, swelled.settings)[0]
    assert depth[0] == depth[-1]
    assert np.allclose(_push(ring, a), depth * _push(ring, b), atol=1e-9)
    assert depth.min() == pytest.approx(0.3, abs=2e-3)
    for mode in ("linear", "log"):
        bad = _sine(swell_mode=mode, swell_axis="round", swell_amount=0.5)
        with pytest.raises(ValueError, match="Round a closed layer only Cyclic"):
            modulate_ring(ring, bad, layer_coordinate=20)
        with pytest.raises(ValueError) as refused:
            sliced.modulate(bad, **QUIET)
        assert SWELL_SEAM_REFUSAL in str(refused.value)


def test_round_the_layer_starts_where_a_held_weave_counts_from() -> None:
    sliced = _tumbler()
    ring = replace(sliced.layers[20].rings[0], hold_u_offset=0.25)
    settings = _sine(hold_wave_count=True, **ROUND).settings
    depth = ring_curvature_scales(ring, settings)[0]
    at_start = int(np.argmin(np.abs(ring.u - 0.25)))
    assert depth[at_start] == pytest.approx(1.0, abs=1e-2)


def test_vase_mode_swells_round_each_lap() -> None:
    from clayline.weave_zblend import build_zblend_path

    sliced = _tumbler()
    path = build_zblend_path(sliced, _sine(z_blend=True, **ROUND))
    depths = [p.amplitude_scale for p in path.revolutions[10].points]
    assert min(depths) == pytest.approx(0.3, abs=2e-3)
    assert max(depths) == pytest.approx(1.0, abs=2e-3)


# --- wall tiles --------------------------------------------------------------


@pytest.mark.parametrize("settings", [UP["linear"], {**ROUND, "swell_mode": "linear"}])
def test_a_wall_tile_swells_up_and_across_the_wall(settings: dict[str, Any]) -> None:
    import test_wall_pattern as tiles

    from clayline.weave_zblend import build_zblend_path

    sliced = tiles.sliced_tile(tiles.wall(columns=2, rows=1), 0, 0)
    pattern = _sine(**settings)
    plain = _sine()
    changed = False
    for layer in sliced.layers[1:-1:5]:
        (ring,) = layer.rings
        a = modulate_ring(ring, pattern, layer_coordinate=float(layer.index))
        b = modulate_ring(ring, plain, layer_coordinate=float(layer.index))
        assert np.array_equal(a.points[0], a.points[-1])
        assert np.all(np.abs(_push(ring, a)) <= np.abs(_push(ring, b)) + 1e-9)
        changed = changed or not np.allclose(a.points, b.points)
    assert changed
    vase = replace(pattern, settings=replace(pattern.settings, z_blend=True))
    assert build_zblend_path(sliced, vase).revolutions


@pytest.mark.parametrize("edge", ["smooth", "bottom", "left"])
def test_swell_across_follows_the_wall_on_each_printed_layer(
    edge: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    import test_wall_pattern as tiles
    from test_tessellations_smooth_shapes import start_wall

    from clayline import relief_tiles, wall_pattern

    room = {"swing_in_mm": 2.0, "swing_out_mm": 2.0}
    if edge == "smooth":
        plan = start_wall(shape="hexagon", design="flat", **room)
        tile = next(t for t in plan.tiles if 1 < t.angle % 90 < 89)
        row, column = tile.row, tile.column
    else:
        plan = tiles.wall(stand_on=edge, **room)
        row, column = 0, 1
    pattern = _sine(**UP["cyclic"], rotate_deg=65)
    sliced = tiles.sliced_tile(plan, row, column)
    for layer in sliced.layers[3:-3:7]:
        (ring,) = layer.rings
        face = ring.wall
        if edge == "left":
            number, count = face.wall_layer()
            position = np.full(len(ring.u), (number + 0.5) / count)
        else:
            assert np.ptp(face.across_each_mm) > 0.0
            position = face.across_each_mm / face.wall_w
        expected = swell_factor(pattern.settings, position)
        actual = modulate_ring(ring, pattern)
        np.testing.assert_allclose(actual.amplitude_scale, expected, atol=1e-14, rtol=0)
        depth = pattern.settings.amplitude * expected * evaluate_wave(pattern, actual.wave_phase)
        np.testing.assert_allclose(actual.points, ring.points + depth[:, None] * face.push)

    # The rapid preview must give the full per-layer calculation at every
    # sample, including batches containing upright and slanted pieces.
    with monkeypatch.context() as patch:

        def unexpected(*args: Any, **kwargs: Any) -> None:
            pytest.fail("a slanted tile with Swell should still be batched")

        patch.setattr(wall_pattern, "modulate_ring", unexpected)
        fast = relief_tiles.wall_look(plan, max_cells=80000, pattern=pattern)
    monkeypatch.setattr(wall_pattern, "_preview_depth", lambda *args: False)
    layered = relief_tiles.wall_look(plan, max_cells=80000, pattern=pattern)
    np.testing.assert_array_equal(fast["surface"], layered["surface"])


# --- the preview, the corners and the wall measure -------------------------


@pytest.mark.parametrize("settings", [UP["cyclic"], ROUND])
def test_the_preview_draws_what_prints(settings: dict[str, Any]) -> None:
    from clayline.webui.weave_payload import pattern_payload

    sliced = _tumbler()
    pattern = _sine(**settings)
    rows = pattern_payload(pattern, sliced)["unrolled"]["layers"]
    assert rows
    for row in rows:
        layer = sliced.layers[row["layer"] - 1]
        ring = max(layer.rings, key=lambda r: r.circumference)
        depth = ring_curvature_scales(ring, pattern.settings)[0]
        u = np.asarray(row["x_mm"]) / ring.circumference
        reach = pattern.settings.amplitude * np.interp(u, ring.u, depth)
        phase = np.interp(
            u, ring.u, ring_phase(ring, pattern.settings, layer_coordinate=row["layer"] - 1)
        )
        expected = reach * evaluate_wave(pattern, phase)
        assert np.max(np.abs(np.asarray(row["displacement_mm"]) - expected)) < 1e-3


def test_corner_points_land_at_the_swelled_depth() -> None:
    sliced = _tumbler()
    pattern = replace(
        preset_pattern("square"),
        settings=WeaveSettings(amplitude=3.0, wavelength=18.0, wave_sharp=1.0, **ROUND),
    )
    checked = 0
    for layer in sliced.layers[2:-2:9]:
        ring = layer.rings[0]
        modulated = modulate_ring(ring, pattern, layer_coordinate=float(layer.index))
        depth = ring_curvature_scales(ring, pattern.settings)[0]
        normals = ring.outward_normals
        phase = modulated.wave_phase
        for stretch, along, x, y in modulated.corner_points:
            here = phase[stretch] + along * (phase[stretch + 1] - phase[stretch])
            reach = 3.0 * (depth[stretch] + along * (depth[stretch + 1] - depth[stretch]))
            ideal = (
                ring.points[stretch]
                + along * (ring.points[stretch + 1] - ring.points[stretch])
                + reach
                * float(evaluate_wave(pattern, here))
                * (normals[stretch] + along * (normals[stretch + 1] - normals[stretch]))
            )
            assert np.linalg.norm(ideal - np.array([x, y])) <= 0.05
            checked += 1
    assert checked > 50


def test_the_wall_measure_never_reads_more_than_full_depth() -> None:
    from clayline.wall_pattern import wall_swing

    plain = _sine()
    swelled = _sine(**UP["linear"])
    a = wall_swing(plain, wall_w=240.0, wall_h=160.0, layer_mm=2.0)
    b = wall_swing(swelled, wall_w=240.0, wall_h=160.0, layer_mm=2.0)
    assert b == a
