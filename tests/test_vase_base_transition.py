"""Measure the start of the vase spiral in the emitted toolpath."""

import json
import math
import subprocess
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import LineString
from test_vase_turns import GEOMETRY, PROFILE

import clayline as cl
from clayline.defaults import DEFAULT_FIRST_LAYER_FLOW_FACTOR
from clayline.emit import EmissionMotion
from clayline.profiles import load_profile
from clayline.wave import pattern_to_json, preset_pattern
from clayline.weave_workflow import (
    WeaveWorkflowError,
    finalize_weave_result,
    prepare_weave_result,
)
from clayline.webui.app import (
    _finalize_weave_payload,
    _load_weave_mesh_payload,
    _modulate_weave_payload,
    _slice_weave_mesh_payload,
)
from clayline.webui.weave_payload import drag_trace_payload

MESH = Path(__file__).parent / "fixtures" / "mesh"


def _motions(gcode):
    """Read machine coordinates and absolute E independently of the preview."""

    rows = []
    for line in gcode.splitlines():
        if line.startswith(("G0 X", "G1 X")) and "; clayline kind=" in line:
            words = {w[0]: float(w[1:]) for w in line.split(";")[0].split()[1:]}
            rows.append([words["X"], words["Y"], words["Z"], words.get("E", np.nan)])
    return np.array(rows)


def _check_transition(moves, sliced, level):
    """Find the last complete level circuit immediately before the first rise."""

    h = sliced.layer_height
    xyz = moves[:, :3]
    first = np.flatnonzero((xyz[:, 2] > level) & np.isfinite(moves[:, 3]))[0]
    seam = xyz[first - 1]
    assert seam[2] == level
    matches = np.flatnonzero(np.all(xyz[: first - 1] == seam, axis=1))
    assert len(matches), "the wall starts climbing without first closing the level perimeter"
    start = matches[-1]
    perimeter = xyz[start:first]
    assert np.all(perimeter[:, 2] == level)
    assert LineString(perimeter[:, :2]).is_ring

    # A tapered shoulder and a flared foot have different radii at each
    # height. Check angular coverage about the common axis, not equal radii.
    centre = sliced.layers[0].rings[0].centroid

    def angle(points):
        return np.unwrap(np.arctan2(points[:, 1] - centre.y, points[:, 0] - centre.x))

    around = angle(perimeter)
    assert abs(around[-1] - around[0]) == pytest.approx(math.tau)
    stop = first + np.flatnonzero(xyz[first:, 2] >= level + h)[0]
    rise = xyz[first - 1 : stop]
    swept = angle(rise)
    assert abs(swept[-1] - swept[0]) > 0.98 * math.tau
    assert np.all(np.diff(rise[:, 2]) > 0)
    gap = rise[:, 2] - perimeter[0, 2]
    assert 0.98 * h <= gap[-1] <= h

    # The level pass gets a full bead. Each rising segment gets the volume
    # that fits between it and the perimeter, measured from the written Zs.
    # Allow only the error of reading rounded XYZ and E from the file.
    filament = math.pi * (load_profile(PROFILE).virtual_filament_diameter / 2) ** 2
    full = h * sliced.bead_width / filament
    if level == sliced.first_layer_height:
        full *= DEFAULT_FIRST_LAYER_FLOW_FACTOR
    section = moves[start:stop]
    lengths = np.linalg.norm(np.diff(section[:, :3], axis=0), axis=1)
    ratio = np.r_[np.ones(len(perimeter) - 1), (gap[:-1] + gap[1:]) / (2 * h)]
    # The first point may be the approach, which has no E word of its own.
    de = np.diff(section[:, 3])[1:]
    assert np.all(de > 0)
    np.testing.assert_allclose(de, (lengths * full * ratio)[1:], rtol=0, atol=2e-5)
    return slice(start, stop)


@pytest.mark.parametrize(
    "mesh,floors,alternate,shape",
    [
        ("cylinder", 2, False, "flat"),
        ("cone", 3, False, "sine"),
        ("bowl", 4, False, "sine"),
        ("tall-tumbler", 1, False, "flat"),
        ("cylinder", 0, False, "sine"),
        ("cone", 3, True, "flat"),
    ],
)
def test_level_perimeter_supports_the_first_rising_coil(mesh, floors, alternate, shape):
    sliced = cl.load_mesh(MESH / f"{mesh}.obj").slice(
        layer_height=2, first_layer_height=2, sample_spacing=1, bead_width=5
    )
    pattern = preset_pattern(shape)
    settings = replace(
        pattern.settings,
        z_blend=True,
        amplitude=1 if shape == "sine" else 0,
        wavelength=18,
        twist=0.15,
        bottom_layers=floors,
        bottom_alternate=alternate,
    )
    pattern = replace(pattern, settings=settings)
    result = sliced.modulate(pattern, reproducible=True, prime_mm=0, end_early_mm=0)
    assert result.emission.lint_report.ok
    moves = _motions(result.emission.gcode)
    # Alternating rows start the continuous wall from the bed.
    level = sliced.layers[0 if alternate else max(0, floors - 1)].z
    transition = _check_transition(moves, sliced, level)
    draft = drag_trace_payload(sliced, pattern, surface_only=True, max_points=50_000)
    section = [row[:3] for row in draft["moves"] if level <= row[2] < level + sliced.layer_height]
    np.testing.assert_array_equal(section, moves[transition, :3])
    if not floors:
        centre = sliced.layers[0].rings[0].centroid
        base = moves[moves[:, 2] == level, :2]
        assert np.min(np.linalg.norm(base - [centre.x, centre.y], axis=1)) > sliced.bead_width


def _circle_cone():
    spec = {
        "footprint": "circle",
        "count": 5,
        "depth": 0.33,
        "roundness": 0.24,
        "height": 120,
        "diameter": 100,
        "twist": 0,
        "points": [[0, 1], [0.5, 0.65], [1, 0.3]],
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
        obj, {"filename": "Circle-Cone.obj", "profile": PROFILE, "up": "z", "scale": "1"}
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


def test_rotated_square_on_circle_cone_matches_both_previews_and_exports_in_one_stroke():
    sliced = _circle_cone()
    assert len(sliced.layers) == 80
    square = preset_pattern("square")
    settings = replace(
        square.settings,
        amplitude=1,
        wavelength=17.5,
        twist=0.322,
        wave_sharp=1,
        rotate_deg=71,
        rotate_design=True,
        hold_wave_count=True,
        z_blend=True,
        follow_top_edge=True,
        level_rim=True,
        bottom_layers=3,
        overlap_fraction=0.2,
    )
    pattern = replace(square, settings=settings, wavelength_follows_nozzle=True)
    request = {
        "pattern": json.loads(pattern_to_json(pattern)),
        "profile": PROFILE,
        "quality": "settle",
        "lead_in": {"laps": 2, "clearance_mm": 15},
        "reproducible": True,
    }
    prepared, settled = _modulate_weave_payload(sliced, request)
    result, final = _finalize_weave_payload(prepared, request)
    assert final["exportable"] and result.emission.lint_report.ok
    moves = _motions(result.emission.gcode)
    transition = _check_transition(moves, sliced, 4.5)
    trace = settled["trace"]["moves"]
    assert {row[5] for row in trace} == {0}
    assert sum(row[3] == 0 for row in trace) == 1
    np.testing.assert_array_equal([row[:3] for row in trace], moves[:, :3])

    _, draft = _modulate_weave_payload(
        sliced,
        {**request, "quality": "drag", "surface_only": True, "display_point_budget": 50_000},
    )
    # The drag preview omits the floor fill. It must still include the
    # entire closing pass and ramp with the delivered flow at every point.
    ramp = [row for row in draft["trace"]["moves"] if 4.5 <= row[2] < 6]
    np.testing.assert_array_equal([row[:3] for row in ramp], moves[transition, :3])
    np.testing.assert_array_equal([row[8] for row in ramp], [row[8] for row in trace[transition]])


@pytest.mark.parametrize("damage", ["missing", "skipped", "lifted", "travel", "dry"])
def test_export_refuses_an_incomplete_level_perimeter(damage):
    sliced = cl.load_mesh(MESH / "cylinder.obj").slice(
        layer_height=2, first_layer_height=2, sample_spacing=1, bead_width=5
    )
    flat = preset_pattern("flat")
    pattern = replace(flat, settings=replace(flat.settings, z_blend=True, bottom_layers=3))
    job = prepare_weave_result(sliced, pattern, prime_mm=0, end_early_mm=0)
    events = list(job.prepared.events)
    edge = [
        i
        for i, event in enumerate(events)
        if isinstance(event, EmissionMotion) and event.comment == "weave base perimeter"
    ]
    middle = edge[len(edge) // 2]
    motion = events[middle]
    if damage == "missing":
        del events[edge[0] : edge[-1] + 1]
    elif damage == "skipped":
        del events[middle]
    elif damage == "lifted":
        events[middle] = replace(motion, point=replace(motion.point, z=motion.point.z + 1))
    elif damage == "travel":
        events[middle] = replace(motion, extrude=False)
    else:
        events[middle] = replace(motion, area_mm2=0)
    broken = replace(job, prepared=replace(job.prepared, events=tuple(events)))
    with pytest.raises(WeaveWorkflowError, match="complete level perimeter"):
        finalize_weave_result(broken)
