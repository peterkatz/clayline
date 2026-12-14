"""Sharpness (requested 2026-12-10): from the smooth curve to straight lines.

At 0 the wave is today's smooth curve, built by today's own arithmetic; at 1
it runs straight from point to point with a corner at each; between, each
piece is the blend of the two.  Every reader of a weave's wave reads it at that
weave's own Sharpness, the clay track never; the setting is written only above
0, per weave, and a job that uses it is a settings version 0.25.4 refuses.
"""

from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
import tarfile
from dataclasses import replace
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import pytest

import clayline as cl
from clayline.wave import (
    evaluate_curve,
    evaluate_wave,
    extrusion_preset,
    modulate_ring,
    pattern_from_json,
    pattern_to_json,
    preset_pattern,
    printed_weaves,
)
from clayline.weave_models import CurvePoint, ExtraWeave, Pattern, WeaveSettings

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "clayline"
STATIC = SRC / "webui" / "static"
MESH = ROOT / "tests" / "fixtures" / "mesh"
QUIET = {"reproducible": True, "prime_mm": 0.0, "end_early_mm": 0.0}
# The commit that is 0.25.4, the newest Clayline released before Sharpness.
RELEASE_0_25_4 = "85a3437"
HAND = (
    CurvePoint(0.08, -0.6),
    CurvePoint(0.31, 0.9),
    CurvePoint(0.52, 0.2),
    CurvePoint(0.79, -0.8),
)


def _periodic_lines(points: tuple[CurvePoint, ...], phases: np.ndarray) -> np.ndarray:
    nodes = np.array([p.u for p in points] + [points[0].u + 1.0])
    values = np.array([p.value for p in points] + [points[0].value])
    wrapped = np.remainder(phases, 1.0)
    wrapped = np.where(wrapped < nodes[0], wrapped + 1.0, wrapped)
    return np.interp(wrapped, nodes, values)


def _two_weaves(sharp_one: float = 1.0, sharp_two: float = 0.3, **settings: Any) -> Pattern:
    square = preset_pattern("square")
    return Pattern(
        wave=square.wave,
        name="square",
        settings=WeaveSettings(amplitude=2.0, wavelength=14.0, wave_sharp=sharp_one, **settings),
        extra_weaves=(
            ExtraWeave(
                wave=preset_pattern("triangle").wave,
                amplitude=1.0,
                wavelength=9.0,
                twist=0.07,
                wave_sharp=sharp_two,
                name="triangle",
            ),
        ),
    )


# --- the curve -----------------------------------------------------------------


def test_smooth_is_todays_curve_bit_for_bit() -> None:
    phases = np.linspace(-1.0, 2.0, 3001)
    for name in ("sine", "triangle", "pulse", "square", "scallop"):
        wave = preset_pattern(name).wave
        today = evaluate_curve(wave, phases)
        assert np.array_equal(evaluate_curve(wave, phases, sharp=0.0), today)
        assert np.array_equal(evaluate_wave(Pattern(wave=wave), phases), today)
        assert evaluate_curve(wave, 0.37, sharp=0.0) == evaluate_curve(wave, 0.37)


def test_sharp_runs_straight_and_between_is_the_blend() -> None:
    phases = np.linspace(-0.5, 1.5, 2001)
    for wave in (HAND, preset_pattern("square").wave, preset_pattern("steps").wave):
        smooth = evaluate_curve(wave, phases)
        lines = _periodic_lines(wave, phases)
        assert np.allclose(evaluate_curve(wave, phases, sharp=1.0), lines, atol=1e-12)
        for sharp in (0.25, 0.6):
            blended = evaluate_curve(wave, phases, sharp=sharp)
            assert np.allclose(blended, (1 - sharp) * smooth + sharp * lines, atol=1e-12)


def test_a_sharpened_wave_never_passes_its_points() -> None:
    phases = np.linspace(0.0, 1.0, 20001)
    for name in ("square", "steps", "scallop", "double", "pulse", "sawtooth"):
        wave = preset_pattern(name).wave
        low, high = min(p.value for p in wave), max(p.value for p in wave)
        for sharp in (0.1, 0.5, 0.9):
            values = evaluate_curve(wave, phases, sharp=sharp)
            assert values.min() >= low - 1e-12 and values.max() <= high + 1e-12


def test_every_reader_of_a_wave_goes_through_the_weaves_sharpness() -> None:
    """No reader is left on the smooth curve: a weave's wave is read only by
    evaluate_wave, or by evaluate_curve handed the weave's own Sharpness."""

    leftovers = []
    for path in SRC.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"(?<!def )evaluate_curve\(([^,()]+)", text):
            first = match.group(1).strip()
            if first.endswith(".extrusion") or first in {"points", "tuple(points)"}:
                continue
            line = text[match.start() : text.index("\n", match.start())]
            if "sharp=" in line:
                continue
            leftovers.append(f"{path.relative_to(ROOT)}: {line.strip()}")
    assert leftovers == []


# --- every reader, at each weave's own Sharpness ---------------------------------


def test_layered_rings_read_each_weave_at_its_own_sharpness() -> None:
    sliced = cl.load_mesh(MESH / "cylinder.obj").slice(layer_height=2.0, sample_spacing=1.0)
    pattern = _two_weaves()
    weave_one, (weave_two,) = printed_weaves(pattern)
    assert weave_one.settings.wave_sharp == 1.0
    assert weave_two.settings.wave_sharp == 0.3
    ring = sliced.layers[3].rings[0]
    modulated = modulate_ring(ring, pattern, layer_coordinate=3)
    assert np.array_equal(
        modulated.wave_values[:-1], evaluate_wave(weave_one, modulated.wave_phase)[:-1]
    )
    pushed = modulated.points - ring.points
    expected = (
        2.0 * evaluate_wave(weave_one, modulated.wave_phase)[:, None]
        + 1.0 * evaluate_wave(weave_two, modulated.extra_wave_phases[0])[:, None]
    ) * ring.outward_normals
    assert np.allclose(pushed[:-1], expected[:-1], atol=1e-9)
    smooth = modulate_ring(ring, _two_weaves(0.0, 0.0), layer_coordinate=3)
    assert not np.allclose(smooth.points, modulated.points)


def test_vase_mode_reads_each_weave_at_its_own_sharpness() -> None:
    from clayline.weave_zblend import build_zblend_path

    sliced = cl.load_mesh(MESH / "cylinder.obj").slice(layer_height=2.0, sample_spacing=1.0)
    pattern = _two_weaves(z_blend=True)
    weave_one, (weave_two,) = printed_weaves(pattern)
    path = build_zblend_path(sliced, pattern)
    checked = 0
    for revolution in path.revolutions:
        for point in revolution.points[::7]:
            assert point.wave_value == pytest.approx(
                evaluate_wave(weave_one, point.wave_phase), abs=1e-12
            )
            (extra,) = point.extra_weaves
            assert extra.wave_value == pytest.approx(
                evaluate_wave(weave_two, extra.wave_phase), abs=1e-12
            )
            checked += 1
    assert checked > 50


def test_the_studio_preview_draws_each_weave_as_it_prints() -> None:
    from clayline.webui.weave_payload import pattern_payload

    sliced = cl.load_mesh(MESH / "cylinder.obj").slice(layer_height=2.0, sample_spacing=1.0)
    pattern = _two_weaves()
    weave_one, (weave_two,) = printed_weaves(pattern)
    payload = pattern_payload(pattern, sliced)
    views = payload["weaves"]
    for view, weave in zip(views, (weave_one, weave_two), strict=True):
        u = np.linspace(0.0, 1.0, len(view["scope"]["u"]))
        assert np.allclose(view["scope"]["u"], u, atol=1e-6)
        assert np.allclose(view["scope"]["wave"], evaluate_wave(weave, u), atol=1e-6)
    assert views[0]["settings"]["wave_sharp"] == 1.0
    assert views[1]["settings"]["wave_sharp"] == 0.3
    smooth = pattern_payload(_two_weaves(0.0, 0.0), sliced)
    assert "wave_sharp" not in smooth["weaves"][0]["settings"]
    rows = payload["unrolled"]["layers"]
    smooth_rows = smooth["unrolled"]["layers"]
    assert rows and any(
        not np.allclose(row["displacement_mm"], other["displacement_mm"])
        for row, other in zip(rows, smooth_rows, strict=True)
    )
    one = pattern_payload(replace(pattern, extra_weaves=()), sliced)
    assert one["settings"]["wave_sharp"] == 1.0
    u = np.linspace(0.0, 1.0, len(one["scope"]["u"]))
    assert np.allclose(one["scope"]["wave"], evaluate_wave(weave_one, u), atol=1e-6)


def test_the_wall_measure_reads_each_weave_at_its_own_sharpness() -> None:
    from clayline.wall_pattern import _point_units, _swing_terms

    pattern = _two_weaves()
    weave_one, (weave_two,) = printed_weaves(pattern)
    terms = _swing_terms(pattern, 120.0, 80.0, 1.5)
    assert [term.sharp for term in terms] == [1.0, 0.3]
    up = np.linspace(0.0, 80.0, 41)
    across = np.linspace(0.0, 120.0, 41)
    units = _point_units(terms, across, up, most=True)
    for row, (term, weave) in enumerate(zip(terms, (weave_one, weave_two), strict=True)):
        phase = term.alpha * up + term.beta * across + term.gamma
        assert np.allclose(units[row], evaluate_wave(weave, phase), atol=1e-12)


def test_a_ridge_boost_sits_on_the_crest_of_the_wave_as_it_prints() -> None:
    sharp = replace(
        preset_pattern("sawtooth"), settings=WeaveSettings(amplitude=1.0, wave_sharp=1.0)
    )
    boosted = extrusion_preset("ridge-boost", base=sharp)
    smooth = extrusion_preset("ridge-boost", base=preset_pattern("sawtooth"))
    # The crest is the same point either way, so the boost does not move.
    assert boosted.extrusion == smooth.extrusion


def test_the_clay_track_is_never_sharpened() -> None:
    sliced = cl.load_mesh(MESH / "cylinder.obj").slice(layer_height=2.0, sample_spacing=1.0)
    base = extrusion_preset("ridge-boost", base=_two_weaves())
    ring = sliced.layers[2].rings[0]
    sharp = modulate_ring(ring, base, layer_coordinate=2)
    smooth = modulate_ring(
        ring,
        replace(
            base,
            settings=replace(base.settings, wave_sharp=0.0),
            extra_weaves=(replace(base.extra_weaves[0], wave_sharp=0.0),),
        ),
        layer_coordinate=2,
    )
    assert np.array_equal(sharp.extrusion_multiplier, smooth.extrusion_multiplier)


# --- saving and opening ----------------------------------------------------------


def test_written_only_above_zero_per_weave() -> None:
    assert "wave_sharp" not in pattern_to_json(_two_weaves(0.0, 0.0))
    text = pattern_to_json(_two_weaves(0.0, 0.45))
    payload = json.loads(text)
    assert "wave_sharp" not in payload["settings"]
    assert payload["extra_weaves"][0]["settings"]["wave_sharp"] == 0.45
    text = pattern_to_json(_two_weaves(0.8, 0.0))
    payload = json.loads(text)
    assert payload["settings"]["wave_sharp"] == 0.8
    assert "wave_sharp" not in payload["extra_weaves"][0]["settings"]
    for pattern in (_two_weaves(), _two_weaves(0.0, 0.45), _two_weaves(0.8, 0.0)):
        assert pattern_from_json(pattern_to_json(pattern)) == pattern


def test_only_zero_to_one_is_read() -> None:
    for bad in (-0.1, 1.5):
        with pytest.raises(ValueError):
            WeaveSettings(wave_sharp=bad)
        with pytest.raises(ValueError):
            ExtraWeave(wave_sharp=bad)
    text = pattern_to_json(_two_weaves(0.5, 0.0)).replace('"wave_sharp":0.5', '"wave_sharp":true')
    with pytest.raises(ValueError):
        pattern_from_json(text)


def test_shapes_bring_the_sharpness_they_were_drawn_for() -> None:
    drawn = {"square": 1.0, "scallop": 1.0, "steps": 1.0}
    for name in (
        "flat",
        "sine",
        "triangle",
        "sawtooth",
        "rounded-square",
        "pulse",
        "noise",
        "square",
        "scallop",
        "steps",
        "double",
    ):
        assert preset_pattern(name).settings.wave_sharp == drawn.get(name, 0.0), name
        assert ("wave_sharp" in pattern_to_json(preset_pattern(name))) is (name in drawn)


def test_a_print_file_carries_each_weaves_sharpness_back() -> None:
    from clayline.weave_restore import parse_weave_gcode

    sliced = cl.load_mesh(MESH / "cylinder.obj").slice(layer_height=2.0, sample_spacing=1.0)
    for pattern in (_two_weaves(), _two_weaves(z_blend=True)):
        gcode = sliced.modulate(pattern, **QUIET).emission.gcode
        assert parse_weave_gcode(gcode).pattern == pattern


def test_the_server_writes_v4_when_any_weave_is_sharpened() -> None:
    from clayline.webui.app import needs_weave_settings_v4, weave_settings_schema

    assert not needs_weave_settings_v4(_two_weaves(0.0, 0.0))
    assert needs_weave_settings_v4(_two_weaves(0.0, 0.2))
    assert needs_weave_settings_v4(_two_weaves(0.2, 0.0))
    one = Pattern(wave=HAND, settings=WeaveSettings(amplitude=1.0))
    assert weave_settings_schema(one) == "clayline.weave-settings.v1"
    assert not needs_weave_settings_v4(one)


def _node(script: str, *args: str) -> Any:
    completed = subprocess.run(
        ["node", "-e", script, *args], cwd=ROOT, capture_output=True, text=True, check=False
    )
    if completed.returncode != 0:
        raise AssertionError(f"node refused the script:\n{completed.stderr.strip()}")
    return json.loads(completed.stdout)


def test_the_project_file_writes_a_sharpened_job_as_v4_with_or_without_supports() -> None:
    plain = pattern_to_json(Pattern(wave=HAND, settings=WeaveSettings(amplitude=1.0)))
    sharp_one = pattern_to_json(
        Pattern(wave=HAND, settings=WeaveSettings(amplitude=1.0, wave_sharp=0.5))
    )
    sharp_two = pattern_to_json(_two_weaves(0.0, 0.5))
    out = _node(
        """
        const codec = require(process.argv[1]);
        const [plain, sharpOne, sharpTwo] = JSON.parse(process.argv[2]);
        const supports = { schema_version: 1, mapping_version: 1, placements: [] };
        const settings = (schema, pattern_json, withSupports = false) => ({
          schema, pattern_json, placement: {}, slice: {}, export: {},
          ...(withSupports ? { support_settings: supports } : {}),
        });
        const written = (value) => codec.write({ mode: "weave", settings: value, sources: [] })
          .then(async (blob) => {
            const project = await codec.read(new Uint8Array(await blob.arrayBuffer()));
            return project.settings.schema;
          }, () => "refused");
        (async () => {
          console.log(JSON.stringify([
            await written(settings("clayline.weave-settings.v4", sharpOne)),
            await written(settings("clayline.weave-settings.v4", sharpTwo)),
            await written(settings("clayline.weave-settings.v4", sharpOne, true)),
            await written(settings("clayline.weave-settings.v1", sharpOne)),
            await written(settings("clayline.weave-settings.v2", sharpTwo)),
            await written(settings("clayline.weave-settings.v3", sharpOne, true)),
            await written(settings("clayline.weave-settings.v1", plain)),
            await written(settings("clayline.weave-settings.v3", plain, true)),
            await written(settings("clayline.weave-settings.v4", plain)),
          ]));
        })();
        """,
        str(STATIC / "project-file.js"),
        json.dumps([plain, sharp_one, sharp_two]),
    )
    v4 = "clayline.weave-settings.v4"
    assert out == [
        v4,
        v4,
        v4,
        "refused",
        "refused",
        "refused",
        "clayline.weave-settings.v1",
        "clayline.weave-settings.v3",
        "refused",
    ]


# --- what Clayline 0.25.4 does with a sharpened job -------------------------------


@pytest.fixture(scope="module")
def release_0_25_4(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """0.25.4's own source, exported from its commit, or a skip where history is absent."""

    present = subprocess.run(
        ["git", "-C", str(ROOT), "cat-file", "-e", f"{RELEASE_0_25_4}^{{commit}}"],
        capture_output=True,
        check=False,
    )
    if present.returncode != 0:
        pytest.skip(f"this checkout does not hold 0.25.4's commit {RELEASE_0_25_4}")
    archive = subprocess.run(
        ["git", "-C", str(ROOT), "archive", "--format=tar", RELEASE_0_25_4, "src/clayline"],
        capture_output=True,
        check=True,
    ).stdout
    tree = tmp_path_factory.mktemp("clayline-0.25.4")
    with tarfile.open(fileobj=io.BytesIO(archive)) as exported:
        exported.extractall(tree, filter="data")
    return tree


_READ_WITH_0_25_4 = """
import json, sys
import clayline
from clayline.wave import pattern_from_json
from clayline.weave_restore import parse_weave_gcode
answers = {"source": clayline.__file__}
def answer(read, value):
    try:
        read(value)
        return "opened"
    except ValueError as error:
        return str(error)
answers["patterns"] = [answer(pattern_from_json, text) for text in json.loads(sys.argv[1])]
answers["gcode"] = [
    answer(parse_weave_gcode, open(path, "rb").read()) for path in json.loads(sys.argv[2])
]
print(json.dumps(answers))
"""


def test_0_25_4_refuses_a_sharpened_pattern_and_print_file(
    release_0_25_4: Path, tmp_path: Path
) -> None:
    sliced = cl.load_mesh(MESH / "cylinder.obj").slice(layer_height=2.0, sample_spacing=1.0)
    plain = _two_weaves(0.0, 0.0)
    patterns = [plain, _two_weaves(0.6, 0.0), _two_weaves(0.0, 0.6)]
    files = []
    for index, pattern in enumerate(patterns):
        path = tmp_path / f"job-{index}.gcode"
        path.write_bytes(sliced.modulate(pattern, **QUIET).emission.gcode.encode())
        files.append(str(path))
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            _READ_WITH_0_25_4,
            json.dumps([pattern_to_json(p) for p in patterns]),
            json.dumps(files),
        ],
        cwd=release_0_25_4,
        env={**os.environ, "PYTHONPATH": str(release_0_25_4 / "src")},
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    out = json.loads(completed.stdout)
    assert Path(out["source"]).is_relative_to(release_0_25_4)
    assert out["patterns"][0] == "opened"
    assert out["gcode"][0] == "opened"
    for answer in (*out["patterns"][1:], *out["gcode"][1:]):
        assert "unknown wave_sharp" in answer


def test_0_25_4s_project_file_answers_a_sharpened_job_as_newer(release_0_25_4: Path) -> None:
    old = release_0_25_4 / "src" / "clayline" / "webui" / "static" / "project-file.js"
    out = _node(
        """
        const now = require(process.argv[1]);
        const old = require(process.argv[2]);
        const [plain, sharp] = JSON.parse(process.argv[3]);
        const opened = async (schema, pattern_json) => {
          const settings = { schema, pattern_json, placement: {}, slice: {}, export: {} };
          const blob = await now.write({ mode: "weave", settings });
          return old.read(new Uint8Array(await blob.arrayBuffer()))
            .then(() => "opened", (error) => [error.code, error.message]);
        };
        (async () => console.log(JSON.stringify([
          await opened("clayline.weave-settings.v2", plain),
          await opened("clayline.weave-settings.v4", sharp),
        ])))();
        """,
        str(STATIC / "project-file.js"),
        str(old),
        json.dumps(
            [pattern_to_json(_two_weaves(0.0, 0.0)), pattern_to_json(_two_weaves(0.0, 0.4))]
        ),
    )
    assert out == [
        "opened",
        [
            "newer-version",
            "This project was saved by a newer Clayline. Update Clayline to open it.",
        ],
    ]


# --- corners between samples ------------------------------------------------------


def _square_on_the_tumbler(sharp: float, **settings: Any) -> tuple[Any, Pattern]:
    sliced = cl.load_mesh(MESH / "tall-tumbler.obj", fit_height=100.0).slice(nozzle=5.0)
    pattern = replace(
        preset_pattern("square"),
        settings=WeaveSettings(amplitude=3.0, wavelength=18.0, wave_sharp=sharp, **settings),
    )
    return sliced, pattern


def test_a_smooth_wave_lays_no_corner_points() -> None:
    sliced, pattern = _square_on_the_tumbler(0.0)
    ring = sliced.layers[10].rings[0]
    assert modulate_ring(ring, pattern).corner_points == ()


def test_square_corners_are_laid_where_the_wave_turns() -> None:
    """Square at 18 mm on a 100 mm tumbler: flat tops within 0.05 mm of flat."""

    sliced, pattern = _square_on_the_tumbler(1.0)
    amplitude = pattern.settings.amplitude
    worst_flat = worst = 0.0
    for layer in sliced.layers[2:-2:9]:
        ring = layer.rings[0]
        modulated = modulate_ring(ring, pattern)
        assert modulated.corner_points
        by_stretch: dict[int, list[tuple[float, np.ndarray]]] = {}
        for stretch, along, x, y in modulated.corner_points:
            by_stretch.setdefault(stretch, []).append((along, np.array([x, y])))
        laid, base, normals = modulated.points, ring.points, ring.outward_normals
        phase = modulated.wave_phase
        f = np.linspace(0.0, 1.0, 101)
        for i in range(len(phase) - 1):
            knots = [(0.0, laid[i]), *sorted(by_stretch.get(i, []), key=lambda k: k[0])]
            knots.append((1.0, laid[i + 1]))
            at = np.array([k[0] for k in knots])
            xy = np.array([k[1] for k in knots])
            line = np.column_stack([np.interp(f, at, xy[:, 0]), np.interp(f, at, xy[:, 1])])
            wave = evaluate_wave(pattern, phase[i] + f * (phase[i + 1] - phase[i]))
            ideal = (
                base[i]
                + f[:, None] * (base[i + 1] - base[i])
                + amplitude
                * wave[:, None]
                * (normals[i] + f[:, None] * (normals[i + 1] - normals[i]))
            )
            miss = np.linalg.norm(ideal - line, axis=1)
            worst = max(worst, float(miss.max()))
            flat = np.abs(np.abs(wave) - 1.0) < 1e-9
            if flat.any():
                worst_flat = max(worst_flat, float(miss[flat].max()))
    assert worst_flat <= 0.05
    assert worst <= 0.05
    # Each side crosses 0.08 of a wave, far less than the 5 mm coil.
    assert 0.08 * pattern.settings.wavelength < sliced.bead_width


def test_the_print_file_lays_the_corners_and_still_closes_each_ring() -> None:
    sliced, smooth = _square_on_the_tumbler(0.0)
    _sliced, sharp = _square_on_the_tumbler(1.0)

    def moves(pattern: Pattern) -> int:
        gcode = sliced.modulate(pattern, **QUIET).emission.gcode
        return sum(1 for line in gcode.splitlines() if line.startswith("G1"))

    assert moves(sharp) > moves(smooth)


def _worst_laid_miss(path: Any, pattern: Pattern) -> float:
    """How far a Vase-mode path's straight stretches stray from the wave, in mm."""

    amplitude = pattern.settings.amplitude
    worst = 0.0
    f = np.linspace(0.0, 1.0, 101)[1:-1]
    for revolution in path.revolutions:
        phase = np.array([point.wave_phase for point in revolution.points])
        value = np.array([point.wave_value for point in revolution.points])
        depth = np.array([point.amplitude_scale for point in revolution.points])
        for i in range(len(phase) - 1):
            wave = evaluate_wave(pattern, phase[i] + f * (phase[i + 1] - phase[i]))
            line = value[i] + f * (value[i + 1] - value[i])
            reach = amplitude * (depth[i] + f * (depth[i + 1] - depth[i]))
            worst = max(worst, float(np.max(np.abs(wave - line) * reach)))
    return worst


@pytest.mark.parametrize("level_rim", [False, True])
def test_vase_mode_lays_the_corners_too(level_rim: bool) -> None:
    from clayline.weave_zblend import build_zblend_path

    sliced, pattern = _square_on_the_tumbler(1.0, z_blend=True, level_rim=level_rim)
    path = build_zblend_path(sliced, pattern)
    assert _worst_laid_miss(path, pattern) <= 0.05
    smooth_sliced, smooth = _square_on_the_tumbler(0.0, z_blend=True, level_rim=level_rim)
    plain = build_zblend_path(smooth_sliced, smooth)
    assert all(point.push is None for point in plain.points)
    assert len(path.points) > len(plain.points)
    # Every lap still meets the next at one point.
    for below, above in pairwise(path.revolutions):
        assert (below.points[-1].x, below.points[-1].y) == (above.points[0].x, above.points[0].y)


def test_walls_that_meet_lay_the_corners_where_a_wall_runs_alone(tmp_path: Path) -> None:
    import test_meeting_walls as meeting

    from clayline.form_stack import build_form_move_stream
    from clayline.models import MoveKind, deposition_run_key

    sliced = meeting._sliced(meeting._wheel(tmp_path / "wheel.obj"))
    pattern = replace(
        preset_pattern("square"),
        settings=WeaveSettings(amplitude=3.0, wavelength=18.0, wave_sharp=1.0, bottom_layers=0),
    )
    prints = [
        move
        for move in build_form_move_stream(sliced, pattern, meeting.PROFILE).moves
        if move.kind is MoveKind.PRINT
    ]
    assert len({deposition_run_key(move) for move in prints}) == 1
    checked = 0
    for layer in sliced.layers:
        laid = np.array([(move.x, move.y) for move in prints if move.layer_index == layer.index])
        start, step = laid[:-1], laid[1:] - laid[:-1]
        for ring in layer.rings:
            others = np.vstack([other.points[:-1] for other in layer.rings if other is not ring])
            modulated = modulate_ring(ring, pattern, layer_coordinate=layer.index)
            for stretch, _along, x, y in modulated.corner_points:
                alone = np.min(np.linalg.norm(others - ring.points[stretch], axis=1))
                if alone < meeting.BEAD:
                    continue  # a stretch two walls share is laid between them
                corner = np.array([x, y])
                t = np.clip(
                    np.einsum("ij,ij->i", corner - start, step)
                    / np.maximum(np.einsum("ij,ij->i", step, step), 1e-12),
                    0.0,
                    1.0,
                )
                miss = np.min(np.linalg.norm(start + t[:, None] * step - corner, axis=1))
                assert miss <= 0.05
                checked += 1
    assert checked > 100


@pytest.mark.parametrize("vase", [False, True])
def test_a_wall_tile_lays_the_corners(vase: bool) -> None:
    import test_wall_pattern as tiles

    from clayline.weave_zblend import build_zblend_path

    sliced = tiles.sliced_tile(tiles.wall(columns=2, rows=1), 0, 0)
    pattern = replace(
        preset_pattern("square"),
        settings=WeaveSettings(amplitude=3.0, wavelength=18.0, wave_sharp=1.0, z_blend=vase),
    )
    if vase:
        assert _worst_laid_miss(build_zblend_path(sliced, pattern), pattern) <= 0.05
        return
    from clayline.wave import pattern_push

    for layer in sliced.layers[1:-1:4]:
        (ring,) = layer.rings
        modulated = modulate_ring(ring, pattern, layer_coordinate=float(layer.index))
        assert modulated.corner_points
        push = pattern_push(ring)
        for stretch, along, x, y in modulated.corner_points:
            phase = modulated.wave_phase[stretch] + along * (
                modulated.wave_phase[stretch + 1] - modulated.wave_phase[stretch]
            )
            ideal = (
                ring.points[stretch]
                + along * (ring.points[stretch + 1] - ring.points[stretch])
                + 3.0
                * float(evaluate_wave(pattern, phase))
                * (push[stretch] + along * (push[stretch + 1] - push[stretch]))
            )
            assert np.linalg.norm(ideal - np.array([x, y])) <= 0.05


def test_a_wall_using_sharpness_is_one_0_25_4_refuses(release_0_25_4: Path) -> None:
    old = release_0_25_4 / "src" / "clayline" / "webui" / "static" / "project-file.js"
    plain = pattern_to_json(Pattern(wave=HAND, settings=WeaveSettings(amplitude=1.0)))
    sharp = pattern_to_json(_two_weaves(0.5, 0.0))
    out = _node(
        """
        const now = require(process.argv[1]);
        const old = require(process.argv[2]);
        const [plain, sharp] = JSON.parse(process.argv[3]);
        const wall = (pattern_json, tile_settings = null) => ({
          schema: "clayline.wall-settings.v1", relief: null, blank: { height_mm: 100 },
          job: { tile_settings }, weave: { schema: "x", pattern_json },
        });
        const saved = async (settings) => {
          settings.schema = now.wallSettingsSchemaFor(settings);
          const blob = await now.write({ mode: "tessellations", settings, sources: [] });
          const bytes = new Uint8Array(await blob.arrayBuffer());
          const back = await now.read(bytes);
          const older = await old.read(bytes)
            .then(() => "opened", (error) => [error.code, error.message]);
          return [back.settings.schema, older];
        };
        (async () => console.log(JSON.stringify([
          await saved(wall(plain)),
          await saved(wall(sharp)),
          await saved(wall(plain, { "tile-1": { weaves: [{ wave_sharp: 0.5 }] } })),
          await saved(wall(plain, { "tile-1": { weaves: [{ amplitude: 2 }, null] } })),
        ])))();
        """,
        str(STATIC / "project-file.js"),
        str(old),
        json.dumps([plain, sharp]),
    )
    newer = [
        "newer-version",
        "This project was saved by a newer Clayline. Update Clayline to open it.",
    ]
    assert out == [
        ["clayline.wall-settings.v1", "opened"],
        ["clayline.wall-settings.v2", newer],
        ["clayline.wall-settings.v2", newer],
        ["clayline.wall-settings.v1", "opened"],
    ]
