"""Lean and Stretch (requested 2026-12-10; Lean suggested in the plan).

Both move where a weave's crests fall without changing its height, and keep
a whole number of waves round every closed layer, so each ring closes as it
does today.  One helper in clayline.wave makes the leaned and stretched
phase; the layered print, Vase mode, wall tiles, the studio preview, the
corner points and the fineness warnings all read it.  Each setting is written
only when set, Stretch's three together, and a job that uses one is a
settings version 0.25.4 refuses.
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
    evaluate_wave,
    lean_phase,
    modulate_ring,
    pattern_from_json,
    pattern_to_json,
    preset_pattern,
    ring_phase,
    shaped_phase,
    shortest_wavelength,
    stretch_fraction,
    stretch_rate,
)
from clayline.weave_models import ExtraWeave, Pattern, WeaveSettings

ROOT = Path(__file__).resolve().parents[1]
MESH = ROOT / "tests" / "fixtures" / "mesh"
QUIET = {"reproducible": True, "prime_mm": 0.0, "end_early_mm": 0.0}

SHAPINGS: dict[str, dict[str, Any]] = {
    "linear": {"stretch_mode": "linear", "stretch_ratio": 2.5},
    "linear-shrinking": {"stretch_mode": "linear", "stretch_ratio": 0.5},
    "log": {"stretch_mode": "log", "stretch_ratio": 3.0},
    "cyclic": {"stretch_mode": "cyclic", "stretch_ratio": 2.0, "stretch_repeats": 3},
    "lean": {"wave_lean": 0.8},
    "lean-and-stretch": {"wave_lean": -0.6, "stretch_mode": "log", "stretch_ratio": 2.0},
}


def _tumbler() -> Any:
    return cl.load_mesh(MESH / "tall-tumbler.obj", fit_height=100.0).slice(nozzle=5.0)


def _sine(**shaping: Any) -> Pattern:
    settings = {"amplitude": 2.0, "wavelength": 15.0, "twist": 0.03, **shaping}
    return replace(preset_pattern("sine"), settings=WeaveSettings(**settings))


# --- the maths -------------------------------------------------------------


@pytest.mark.parametrize("ratio", [0.25, 0.5, 2.0, 4.0])
@pytest.mark.parametrize("mode", ["linear", "log", "cyclic"])
def test_each_stretch_runs_from_none_to_one_and_never_back(mode: str, ratio: float) -> None:
    if mode == "cyclic" and ratio < 1.0:
        with pytest.raises(ValueError):
            WeaveSettings(stretch_mode=mode, stretch_ratio=ratio)
        return
    settings = WeaveSettings(stretch_mode=mode, stretch_ratio=ratio, stretch_repeats=3)
    t = np.linspace(0.0, 1.0, 4001)
    w = stretch_fraction(settings, t)
    assert w[0] == 0.0
    assert abs(w[-1] - 1.0) < 1e-12
    assert np.all(np.diff(w) > 0.0)
    rate = stretch_rate(settings, t)
    assert np.allclose(rate[1:-1], np.diff(w)[1:] / np.diff(t)[1:], rtol=2e-3)
    if mode == "cyclic":
        # Widest over narrowest.
        assert abs(rate.max() / rate.min() - ratio) < 1e-9
    else:
        # The last wave over the first: the local wavelength is 1 / rate.
        assert abs(rate[0] / rate[-1] - ratio) < 1e-9


def test_lean_keeps_every_whole_number_and_never_runs_backwards() -> None:
    for lean in (-1.0, -0.4, 0.5, 1.0):
        settings = WeaveSettings(wave_lean=lean)
        whole = np.arange(-3.0, 4.0)
        assert np.array_equal(lean_phase(settings, whole), whole)
        p = np.linspace(-1.0, 2.0, 6001)
        assert np.all(np.diff(lean_phase(settings, p)) > 0.0)


def test_lean_and_stretch_are_read_strictly() -> None:
    with pytest.raises(ValueError):
        WeaveSettings(wave_lean=1.5)
    with pytest.raises(ValueError):
        WeaveSettings(stretch_mode="linear", stretch_ratio=1.0)
    with pytest.raises(ValueError):
        WeaveSettings(stretch_mode="linear", stretch_ratio=5.0)
    with pytest.raises(ValueError):
        WeaveSettings(stretch_mode="cyclic", stretch_ratio=2.0, stretch_repeats=13)
    with pytest.raises(ValueError):
        WeaveSettings(stretch_mode="sideways", stretch_ratio=2.0)


# --- saving ----------------------------------------------------------------


def test_written_only_when_set_and_stretch_all_three_or_none() -> None:
    plain = json.loads(pattern_to_json(_sine()))["settings"]
    for key in ("wave_lean", "stretch_mode", "stretch_ratio", "stretch_repeats"):
        assert key not in plain
    leaned = json.loads(pattern_to_json(_sine(wave_lean=0.4)))["settings"]
    assert leaned["wave_lean"] == 0.4
    assert "stretch_mode" not in leaned
    stretched = _sine(stretch_mode="cyclic", stretch_ratio=2.0, stretch_repeats=4)
    text = pattern_to_json(stretched)
    found = json.loads(text)["settings"]
    assert (found["stretch_mode"], found["stretch_ratio"], found["stretch_repeats"]) == (
        "cyclic",
        2.0,
        4,
    )
    assert pattern_from_json(text) == stretched
    for key in ("stretch_ratio", "stretch_repeats", "stretch_mode"):
        partial = json.loads(text)
        del partial["settings"][key]
        with pytest.raises(ValueError):
            pattern_from_json(json.dumps(partial))


def test_each_extra_weave_keeps_its_own() -> None:
    pattern = replace(
        _sine(wave_lean=0.3),
        extra_weaves=(
            ExtraWeave(
                wave=preset_pattern("triangle").wave,
                amplitude=1.0,
                wavelength=9.0,
                stretch_mode="log",
                stretch_ratio=0.5,
            ),
            ExtraWeave(wave=preset_pattern("sine").wave, amplitude=0.5, wave_lean=-0.7),
        ),
    )
    text = pattern_to_json(pattern)
    payload = json.loads(text)
    two, three = (entry["settings"] for entry in payload["extra_weaves"])
    assert two["stretch_mode"] == "log" and "wave_lean" not in two
    assert three["wave_lean"] == -0.7 and "stretch_mode" not in three
    assert pattern_from_json(text) == pattern


def test_the_server_writes_v4_when_any_weave_leans_or_stretches() -> None:
    from clayline.webui.app import needs_weave_settings_v4

    assert not needs_weave_settings_v4(_sine())
    assert needs_weave_settings_v4(_sine(wave_lean=0.1))
    assert needs_weave_settings_v4(_sine(stretch_mode="linear", stretch_ratio=2.0))
    extra = replace(
        _sine(),
        extra_weaves=(ExtraWeave(wave=preset_pattern("sine").wave, amplitude=1.0, wave_lean=0.2),),
    )
    assert needs_weave_settings_v4(extra)


def test_a_print_file_carries_lean_and_stretch_back() -> None:
    from clayline.weave_restore import parse_weave_gcode

    sliced = _tumbler()
    for shaping in (SHAPINGS["lean-and-stretch"], SHAPINGS["cyclic"]):
        for vase in (False, True):
            pattern = _sine(z_blend=vase, **shaping)
            gcode = sliced.modulate(pattern, **QUIET).emission.gcode
            assert parse_weave_gcode(gcode).pattern == pattern


# --- the layered print, Vase mode and wall tiles ---------------------------


@pytest.mark.parametrize("name", list(SHAPINGS))
def test_every_layered_ring_closes_and_keeps_its_count(name: str) -> None:
    sliced = _tumbler()
    plain = _sine()
    shaped = _sine(**SHAPINGS[name])
    for layer in sliced.layers[::7]:
        for ring in layer.rings:
            if not ring.closed:
                continue
            m = modulate_ring(ring, shaped, layer_coordinate=layer.index)
            assert np.array_equal(m.points[0], m.points[-1])
            assert (
                m.wave_count == modulate_ring(ring, plain, layer_coordinate=layer.index).wave_count
            )
            assert abs((m.wave_phase[-1] - m.wave_phase[0]) - m.wave_count) < 1e-9
            assert np.all(np.diff(m.wave_phase) > 0.0)


@pytest.mark.parametrize("name", list(SHAPINGS))
def test_vase_mode_laps_join_and_run_on(name: str) -> None:
    from clayline.weave_zblend import build_zblend_path

    sliced = _tumbler()
    path = build_zblend_path(sliced, _sine(z_blend=True, **SHAPINGS[name]))
    for revolution in path.revolutions:
        phases = np.array([point.wave_phase for point in revolution.points])
        assert np.all(np.diff(phases) > 0.0)
    for below, above in pairwise(path.revolutions):
        last, first = below.points[-1], above.points[0]
        assert (last.x, last.y, last.wave_phase) == (first.x, first.y, first.wave_phase)


def test_vase_mode_reads_the_same_phase_as_the_layered_ring_at_each_lap_start() -> None:
    from clayline.weave_zblend import build_zblend_path

    sliced = _tumbler()
    shaping = SHAPINGS["lean-and-stretch"]
    path = build_zblend_path(sliced, _sine(z_blend=True, twist=0.0, **shaping))
    layered = _sine(twist=0.0, **shaping)
    by_layer = {layer.index: layer.rings[0] for layer in sliced.layers}
    checked = 0
    for revolution in path.revolutions:
        if revolution.is_level_rim:
            continue
        ring = by_layer[revolution.source_layer_index]
        expected = ring_phase(ring, layered.settings, layer_coordinate=0.0)
        got = np.array([point.wave_phase for point in revolution.points])
        # Whole waves apart at most, the laps having run on from the first.
        offset = got[0] - expected[0]
        assert abs(offset - round(offset)) < 1e-9
        assert np.allclose(got - offset, expected, atol=1e-9)
        checked += 1
    assert checked > 10


def test_a_stretched_held_weave_runs_on_across_the_part_start() -> None:
    sliced = _tumbler()
    ring = replace(sliced.layers[20].rings[0], hold_u_offset=0.3)
    for shaping in (SHAPINGS["linear"], SHAPINGS["cyclic"]):
        settings = _sine(hold_wave_count=True, **shaping).settings
        u = np.linspace(0.0, 1.0, 20001)
        phase = shaped_phase(ring, settings, u, layer=0.0)
        assert np.all(np.diff(phase) > 0.0)
        # No step anywhere, the part start at u = 0.3 included.
        assert np.max(np.diff(phase)) < 1e-2
        count = phase[-1] - phase[0]
        assert abs(count - round(count)) < 1e-9
        # The count starts at the part's start: a whole number there.
        at_start = float(shaped_phase(ring, settings, np.array([0.3]), layer=0.0)[0])
        assert abs(at_start - round(at_start)) < 1e-9


def test_a_weave_turned_level_is_not_stretched() -> None:
    sliced = _tumbler()
    ring = sliced.layers[20].rings[0]
    level = _sine(rotate_deg=90.0, twist=0.0).settings
    stretched = replace(level, stretch_mode="linear", stretch_ratio=3.0)
    assert np.allclose(
        ring_phase(ring, level, layer_coordinate=20.0),
        ring_phase(ring, stretched, layer_coordinate=20.0),
        atol=1e-12,
    )


@pytest.mark.parametrize("name", ["linear", "cyclic", "lean"])
def test_a_wall_tile_stretches_up_the_whole_wall(name: str) -> None:
    import test_wall_pattern as tiles

    from clayline.weave_zblend import build_zblend_path

    sliced = tiles.sliced_tile(tiles.wall(columns=2, rows=1), 0, 0)
    pattern = _sine(**SHAPINGS[name])
    plain = _sine()
    for layer in sliced.layers[1:-1:5]:
        (ring,) = layer.rings
        shaped = modulate_ring(ring, pattern, layer_coordinate=float(layer.index))
        unshaped = modulate_ring(ring, plain, layer_coordinate=float(layer.index))
        assert np.all(np.isfinite(shaped.points))
        assert np.array_equal(shaped.points[0], shaped.points[-1])
        assert not np.allclose(shaped.wave_phase, unshaped.wave_phase)
        wall = ring.wall
        assert wall is not None
        if pattern.settings.stretch_mode is not None:
            # Stretched up the whole wall: the wall's foot and top keep
            # their phase, so neighbouring tiles agree where they meet.
            from clayline.wave import stretch_turns

            height = np.asarray(wall.along_mm)
            expected = (wall.wall_h / 15.0) * stretch_turns(pattern.settings, height / wall.wall_h)
            twist = (wall.layer_offset + layer.index) * pattern.settings.twist
            assert np.allclose(shaped.wave_phase, expected + twist, atol=1e-9)
    path = build_zblend_path(
        sliced, replace(pattern, settings=replace(pattern.settings, z_blend=True))
    )
    assert path.revolutions


# --- the studio preview ----------------------------------------------------


@pytest.mark.parametrize("name", ["linear", "log", "cyclic", "lean-and-stretch"])
def test_the_preview_draws_what_prints(name: str) -> None:
    from clayline.webui.weave_payload import pattern_payload

    sliced = _tumbler()
    pattern = _sine(**SHAPINGS[name])
    payload = pattern_payload(pattern, sliced)
    rows = payload["unrolled"]["layers"]
    assert rows
    for row in rows:
        layer = sliced.layers[row["layer"] - 1 - sliced.source_layer_start]
        ring = max(layer.rings, key=lambda r: r.circumference)
        modulated = modulate_ring(ring, pattern, layer_coordinate=float(row["layer"] - 1))
        # The print reads the one helper at its samples, the preview between.
        assert np.array_equal(
            modulated.wave_phase,
            shaped_phase(ring, pattern.settings, ring.u, layer=float(row["layer"] - 1)),
        )
        u = np.asarray(row["x_mm"]) / ring.circumference
        phase = shaped_phase(ring, pattern.settings, u, layer=float(row["layer"] - 1))
        reach = np.asarray(row["amplitude_mm"])
        expected = reach * evaluate_wave(pattern, phase)
        assert np.max(np.abs(np.asarray(row["displacement_mm"]) - expected)) < 1e-3
    assert payload["settings"].get("stretch_mode") == pattern.settings.stretch_mode


def test_the_waves_fit_line_names_the_narrowest_and_widest() -> None:
    from clayline.webui.weave_payload import wavelength_readout

    sliced = _tumbler()
    plain = wavelength_readout(sliced, _sine())
    stretched = wavelength_readout(sliced, _sine(**SHAPINGS["linear"]))
    waves = stretched["widest"]["waves"]
    assert waves == plain["widest"]["waves"]
    assert stretched["label"].startswith(f"{waves} waves \N{MIDDLE DOT} ")
    assert stretched["label"].endswith(" mm at the widest")
    assert " mm at the narrowest, " in stretched["label"]
    assert stretched["stretch_meets_at_seam"] is True
    assert "stretch_meets_at_seam" not in plain
    cyclic = wavelength_readout(sliced, _sine(**SHAPINGS["cyclic"]))
    assert cyclic["stretch_meets_at_seam"] is False


# --- fineness --------------------------------------------------------------


def test_the_fineness_warnings_read_the_shortest_wave() -> None:
    from clayline.weave_analysis import analyze_wave_sampling
    from clayline.weave_models import FormWarningCode

    sliced = cl.load_mesh(MESH / "cylinder.obj").slice(layer_height=2.0, sample_spacing=1.0)
    # 7 mm on average is coarser than the coil; stretched 4x its narrowest is not.
    pattern = replace(
        preset_pattern("sine"),
        settings=WeaveSettings(amplitude=2.0, wavelength=7.0),
    )
    assert analyze_wave_sampling(sliced, pattern) == ()
    stretched = replace(
        pattern, settings=replace(pattern.settings, stretch_mode="linear", stretch_ratio=4.0)
    )
    assert shortest_wavelength(stretched.settings) < sliced.bead_width < 7.0
    (warning,) = analyze_wave_sampling(sliced, stretched)
    assert warning.code is FormWarningCode.WAVE_FINER_THAN_BEAD
    assert "narrowest" in warning.message
    assert "7 mm wavelength" not in warning.message
    leaned = replace(pattern, settings=replace(pattern.settings, wave_lean=1.0))
    assert shortest_wavelength(leaned.settings) < 7.0
    for warning in analyze_wave_sampling(sliced, leaned):
        assert "7 mm wavelength" not in warning.message


# --- corners ---------------------------------------------------------------


@pytest.mark.parametrize("name", ["linear", "cyclic", "lean", "lean-and-stretch"])
def test_corner_points_sit_on_the_corners_of_the_leaned_and_stretched_wave(name: str) -> None:
    sliced = _tumbler()
    pattern = replace(
        preset_pattern("square"),
        settings=WeaveSettings(amplitude=3.0, wavelength=18.0, wave_sharp=1.0, **SHAPINGS[name]),
    )
    checked = 0
    for layer in sliced.layers[2:-2:9]:
        ring = layer.rings[0]
        modulated = modulate_ring(ring, pattern, layer_coordinate=float(layer.index))
        assert modulated.corner_points
        normals = ring.outward_normals
        for stretch, along, x, y in modulated.corner_points:
            u = ring.u[stretch] + along * (ring.u[stretch + 1] - ring.u[stretch])
            phase = float(
                shaped_phase(ring, pattern.settings, np.array([u]), layer=float(layer.index))[0]
            )
            ideal = (
                ring.points[stretch]
                + along * (ring.points[stretch + 1] - ring.points[stretch])
                + 3.0
                * float(evaluate_wave(pattern, phase))
                * (normals[stretch] + along * (normals[stretch + 1] - normals[stretch]))
            )
            assert np.linalg.norm(ideal - np.array([x, y])) <= 0.05
            checked += 1
    assert checked > 50


def test_vase_mode_runs_a_leaned_and_stretched_extra_weave_on_from_lap_to_lap() -> None:
    from clayline.weave_zblend import build_zblend_path

    sliced = _tumbler()
    pattern = replace(
        _sine(z_blend=True),
        extra_weaves=(
            ExtraWeave(
                wave=preset_pattern("triangle").wave,
                amplitude=1.0,
                wavelength=9.0,
                twist=0.05,
                wave_lean=0.5,
                stretch_mode="cyclic",
                stretch_ratio=2.0,
                stretch_repeats=2,
            ),
        ),
    )
    path = build_zblend_path(sliced, pattern)
    for revolution in path.revolutions:
        phases = np.array([point.extra_weaves[0].wave_phase for point in revolution.points])
        assert np.all(np.diff(phases) > 0.0)
    for below, above in pairwise(path.revolutions):
        assert below.points[-1].extra_weaves[0].wave_phase == pytest.approx(
            above.points[0].extra_weaves[0].wave_phase, abs=1e-9
        )


@pytest.mark.parametrize("name", ["linear", "lean"])
def test_a_turned_weave_leans_and_stretches_in_the_preview_and_in_vase_mode(name: str) -> None:
    from clayline.weave_zblend import build_zblend_path
    from clayline.webui.weave_payload import pattern_payload

    sliced = _tumbler()
    pattern = _sine(rotate_deg=30.0, **SHAPINGS[name])
    rows = pattern_payload(pattern, sliced)["unrolled"]["layers"]
    assert rows
    for row in rows:
        layer = sliced.layers[row["layer"] - 1 - sliced.source_layer_start]
        ring = max(layer.rings, key=lambda r: r.circumference)
        u = np.asarray(row["x_mm"]) / ring.circumference
        phase = shaped_phase(ring, pattern.settings, u, layer=float(row["layer"] - 1))
        expected = np.asarray(row["amplitude_mm"]) * evaluate_wave(pattern, phase)
        assert np.max(np.abs(np.asarray(row["displacement_mm"]) - expected)) < 1e-3
    path = build_zblend_path(sliced, _sine(rotate_deg=30.0, z_blend=True, **SHAPINGS[name]))
    for below, above in pairwise(path.revolutions):
        assert below.points[-1].wave_phase == above.points[0].wave_phase


def _corners_missed(path: Any, pattern: Pattern) -> float:
    """How far the laid line passes from any of the wave's points, in mm.

    Each of the wave's points that falls inside a laid stretch is measured
    against the line between the stretch's two ends, at its depth there; a
    corner laid as a point of its own leaves nothing to measure.
    """

    nodes = [(point.u, point.value) for point in pattern.wave]
    amplitude = pattern.settings.amplitude
    worst = 0.0
    for revolution in path.revolutions:
        for first, second in pairwise(revolution.points):
            low, high = sorted((first.wave_phase, second.wave_phase))
            for node, value in nodes:
                at = node + np.ceil(low - node)
                while at < high:
                    along = (at - first.wave_phase) / (second.wave_phase - first.wave_phase)
                    line = first.wave_value + along * (second.wave_value - first.wave_value)
                    depth = first.amplitude_scale + along * (
                        second.amplitude_scale - first.amplitude_scale
                    )
                    worst = max(worst, abs(value - line) * amplitude * depth)
                    at += 1.0
    return worst


@pytest.mark.parametrize("name", ["cyclic", "lean"])
def test_vase_mode_and_a_wall_tile_lay_every_corner_of_a_leaned_and_stretched_wave(
    name: str,
) -> None:
    import test_wall_pattern as tiles

    from clayline.weave_zblend import build_zblend_path

    settings = WeaveSettings(
        amplitude=3.0, wavelength=18.0, wave_sharp=1.0, z_blend=True, **SHAPINGS[name]
    )
    pattern = replace(preset_pattern("square"), settings=settings)
    tile = tiles.sliced_tile(tiles.wall(columns=2, rows=1), 0, 0)
    for sliced in (_tumbler(), tile):
        path = build_zblend_path(sliced, pattern)
        assert _corners_missed(path, pattern) <= 0.05
        smooth = replace(pattern, settings=replace(settings, wave_sharp=0.0))
        assert _corners_missed(build_zblend_path(sliced, smooth), pattern) > 0.2


@pytest.mark.parametrize("name", ["linear", "cyclic", "lean-and-stretch"])
def test_vase_mode_runs_a_held_stretched_weave_across_its_part_start(name: str) -> None:
    """Above a band break a held weave's count starts at the part's own start
    (Ring.hold_u_offset): Vase mode's lap reads the very phase the layered
    ring does there, and runs on without a step across that start."""

    from clayline.wave import lap_phases, weave_climb
    from clayline.weave_zblend import _closed_wave_count, _seeded_cursor

    sliced = _tumbler()
    base = sliced.layers[20].rings[0]
    ring = replace(base, hold_u_offset=0.3)
    settings = _sine(hold_wave_count=True, z_blend=True, **SHAPINGS[name]).settings
    count = _closed_wave_count(ring, settings)
    cursor = _seeded_cursor(ring, settings, sliced.source_layer_start)
    raw = lap_phases(settings, cursor, ring.u, count, weave_climb(ring, settings), offset=0.3)
    laid = lean_phase(settings, raw) if settings.wave_lean else raw
    layer = float(ring.provenance.layer_index + sliced.source_layer_start)
    expected = shaped_phase(ring, settings, ring.u, layer=layer, spiral=True)
    assert np.allclose(laid, expected, atol=1e-9)
    fine = np.linspace(0.0, 1.0, 20001)
    across = lap_phases(settings, cursor, fine, count, weave_climb(ring, settings), offset=0.3)
    assert np.all(np.diff(across) > 0.0)
    assert np.max(np.diff(across)) < 1e-2
    assert abs((across[-1] - across[0]) - (count + weave_climb(ring, settings))) < 1e-9


@pytest.mark.parametrize("name", ["cyclic", "lean-and-stretch"])
def test_walls_that_meet_lean_and_stretch_and_export(name: str, tmp_path: Path) -> None:
    import test_meeting_walls as meeting

    from clayline.form_stack import build_form_move_stream
    from clayline.models import MoveKind

    sliced = meeting._sliced(meeting._wheel(tmp_path / "wheel.obj"))
    pattern = _sine(bottom_layers=0, **SHAPINGS[name])
    stream = build_form_move_stream(sliced, pattern, meeting.PROFILE)
    prints = [move for move in stream.moves if move.kind is MoveKind.PRINT]
    assert prints
    assert all(np.isfinite((move.x, move.y)).all() for move in prints)
    closed = 0
    for layer in sliced.layers:
        for ring in layer.rings:
            if not ring.closed:
                continue
            modulated = modulate_ring(ring, pattern, layer_coordinate=layer.index)
            assert np.array_equal(modulated.points[0], modulated.points[-1])
            closed += 1
    assert closed > 10
