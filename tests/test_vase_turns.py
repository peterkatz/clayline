"""Sharp scallops on a tapered Shape Maker star must not double back at a tip."""

from __future__ import annotations

import json
import subprocess
from dataclasses import replace
from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import LineString

from clayline.wave import pattern_to_json, preset_pattern
from clayline.weave_models import ExtraWeave, Pattern
from clayline.weave_zblend import build_zblend_path
from clayline.webui.app import (
    _finalize_weave_payload,
    _load_weave_mesh_payload,
    _modulate_weave_payload,
    _slice_weave_mesh_payload,
)

PROFILE = "potterbot-xl"
GEOMETRY = Path(__file__).parents[1] / "src/clayline/webui/static/vessel-geometry.js"


def _star_cone(rim: float):
    spec = {
        "footprint": "star",
        "count": 5,
        "depth": 0.33,
        "roundness": 0.24,
        "height": 86.3,
        "diameter": 100,
        "twist": 0,
        "points": [[0, 1], [0.5, (100 + rim) / 200], [1, rim / 100]],
    }
    obj = subprocess.check_output(
        [
            "node",
            "-e",
            "process.stdout.write(require(process.argv[1]).obj(JSON.parse(process.argv[2])))",
            str(GEOMETRY),
            json.dumps(spec),
        ],
        timeout=30,
    )
    mesh, _ = _load_weave_mesh_payload(
        obj, {"filename": "Star-Cone.obj", "profile": PROFILE, "up": "z", "scale": "1"}
    )
    sliced, _ = _slice_weave_mesh_payload(
        mesh,
        {
            "profile": PROFILE,
            "nozzle": 5,
            "bead_width": 5,
            "layer_height": 1.5,
            "first_layer_height": 1.5,
            "sample_spacing": 1,
            "z_blend": True,
        },
    )
    return sliced


def _scallops(depth: float = 2.2) -> Pattern:
    # As saved in the editor, the first weave is off and the second carries
    # the relief. Keeping the count packs the scallops closer towards the rim.
    preset = preset_pattern("scallop")
    settings = replace(
        preset.settings,
        wave_on=False,
        hold_wave_count=True,
        z_blend=True,
        level_rim=False,
        follow_top_edge=True,
        bottom_layers=3,
    )
    active = ExtraWeave(
        name="scallop",
        wave=preset.wave,
        amplitude=depth,
        wavelength=18,
        wave_sharp=1,
        hold_wave_count=True,
    )
    return replace(preset, version=2, settings=settings, extra_weaves=(active,))


@pytest.fixture(scope="module")
def star():
    request = {
        "pattern": json.loads(pattern_to_json(_scallops())),
        "profile": PROFILE,
        "quality": "settle",
        "reproducible": True,
    }
    prepared, preview = _modulate_weave_payload(_star_cone(61.8), request)
    return prepared, preview["trace"]["moves"], request


def test_climbing_wall_does_not_reverse_at_a_lap_join(star):
    _, moves, _ = star
    # Include the moves on BOTH sides of each lap boundary. The change in
    # direction used to reach 175 degrees at Z 85.5, despite a continuous Z.
    wall = np.array([row[:3] for row in moves if row[4] >= 3])
    assert wall[-1, 2] == 87
    assert np.all(np.diff(wall[:, 2]) > 0)
    edges = np.diff(wall[:, :2], axis=0)
    directions = edges / np.linalg.norm(edges, axis=1)[:, None]
    dots = np.sum(directions[:-1] * directions[1:], axis=1)
    turns = np.degrees(np.arccos(np.clip(dots, -1, 1)))
    assert turns.max() <= 150.01


def test_drag_and_unwrapped_views_use_the_eased_turns(star):
    prepared, moves, request = star
    assert prepared.zblend_path.eased_turns
    _, draft = _modulate_weave_payload(
        prepared.sliced,
        {**request, "quality": "drag", "surface_only": True, "display_point_budget": 50_000},
    )
    join = next(m[:3] for m in moves if m[2] == 85.5)
    assert next(m[:3] for m in draft["trace"]["moves"] if m[2] == 85.5) == join
    rows = draft["pattern"]["unrolled"]["layers"]
    assert rows
    for row in rows:
        lap = prepared.zblend_path.revolutions[row["layer"] - 1]
        expected = -2.2 * lap.points[0].extra_weaves[0].amplitude_scale
        assert -2.2 < expected < 0
        assert row["displacement_mm"][0] == pytest.approx(expected, abs=1e-6)


def test_tighter_taper_does_not_cross_itself_at_the_tip():
    # At a 55 mm rim the last five joins actually crossed. Inspect a half
    # lap around every join so the spiral's return a full lap later is excluded.
    path = build_zblend_path(_star_cone(55), _scallops())
    assert len(path.revolutions) == 57
    for left, right in pairwise(path.revolutions[3:]):
        before = [p for p in left.points if p.revolution_u >= 0.75]
        after = [p for p in right.points if 0 < p.revolution_u <= 0.25]
        assert LineString([(p.x, p.y) for p in before + after]).is_simple, right.index


def test_a_shallow_scallop_keeps_its_inward_trough_at_every_join(star):
    prepared, _, _ = star
    # This control never turned more than 78 degrees, even at the rim.
    path = build_zblend_path(prepared.sliced, _scallops(depth=1))
    assert not path.eased_turns
    for lap in path.revolutions[3:]:
        ring = prepared.sliced.layers[lap.source_layer_index].rings[0]
        expected = ring.points[0] - ring.outward_normals[0]
        np.testing.assert_allclose((lap.points[0].x, lap.points[0].y), expected, rtol=0, atol=1e-6)


def test_the_far_side_keeps_the_full_scallop(star):
    prepared, _, _ = star
    laps = prepared.zblend_path.revolutions
    assert {lap.extra_wave_counts for lap in laps} == {(17,)}
    # Halfway around each upper turn there's an outward crest. The repair
    # must leave that crest at full depth, even beside the tightest join.
    for lap in laps[-6:]:
        lower = prepared.sliced.layers[lap.source_layer_index].rings[0]
        upper = prepared.sliced.layers[lap.target_layer_index].rings[0]
        mid = lower.sample_count // 2
        base = (lower.points[mid] + upper.points[mid]) / 2
        normal = lower.outward_normals[mid] + upper.outward_normals[mid]
        expected = base + 2.2 * normal / np.linalg.norm(normal)
        crest = next(p for p in lap.points if p.revolution_u == 0.5)
        np.testing.assert_allclose((crest.x, crest.y), expected, rtol=0, atol=1e-6)


def test_export_follows_the_preview_in_one_stroke(star):
    prepared, moves, request = star
    result, final = _finalize_weave_payload(prepared, request)
    assert final["exportable"] and result.emission.lint_report.ok
    assert {row[5] for row in moves} == {0}
    start = next(i for i, row in enumerate(moves) if row[3] == 1)
    assert all(row[3] in (1, 2) for row in moves[start:])
    lines = [
        line
        for line in result.emission.gcode.splitlines()
        if line.startswith(("G0 ", "G1 ")) and "clayline kind=" in line
    ]
    for line, row in zip(lines, moves, strict=True):
        xyz = [float(word[1:]) for word in line.split()[1:4]]
        assert xyz == row[:3]
