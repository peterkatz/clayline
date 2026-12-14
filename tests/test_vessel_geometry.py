"""A vessel from Mesh Mode is an editable source OBJ and slices like any other form."""

from __future__ import annotations

import json
import subprocess
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import trimesh
from shapely.geometry import Polygon

from clayline import load_mesh
from clayline.image_relief import ImageEffect
from clayline.wave import modulate_ring, preset_pattern
from clayline.weave_models import WeaveSettings

MODULE = Path(__file__).parents[1] / "src/clayline/webui/static/vessel-geometry.js"
SPEC = {
    "footprint": "circle",
    "count": 5,
    "depth": 0.32,
    "roundness": 0.3,
    "height": 60,
    "diameter": 80,
    "twist": 0,
    "points": [[0, 1], [0.5, 1], [1, 1]],
}


def _node(script: str, **changes) -> str:
    source = """
        const assert = require("node:assert/strict");
        const g = require(process.argv[1]), spec = JSON.parse(process.argv[2]);
    """
    result = subprocess.run(
        ["node", "-e", source + script, str(MODULE), json.dumps(SPEC | changes)],
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_profile_passes_through_each_handle_without_overshoot_or_pinching():
    _node("""
        const points = [[0, 0.6], [.13, 1], [.16, .08], [.9, .2], [1, .2]];
        assert(g.validate({...spec, points}));
        for (const [t, r] of points) assert.equal(g.sample(points, t), r);
        for (let i = 1; i < points.length; i++) {
          const [lo, a] = points[i-1], [hi, b] = points[i];
          for (let j = 0; j < 100; j++) {
            const r = g.sample(points, lo + (hi - lo) * j / 100);
            assert(r >= Math.min(a,b) && r <= Math.max(a,b));
          }
        }
        for (const changes of [
          {points: [[0,1],[.02,.1],[1,1]]}, {points: [[0,.7],[1,.9]]},
          {points: [[0,1],[.5,0],[1,1]]}, {points: [[0,0],[1,1]]},
          {points: [[0,1],[1,-.01]]}, {points: [[0,1],null]}, {diameter: -5},
          {height: Infinity}, {count: 3.5}, {twist: NaN}, {footprint: "unknown"}
        ]) {
          assert.equal(g.validate({...spec, ...changes}), false);
          assert.throws(() => g.obj({...spec, ...changes}), RangeError);
        }
    """)


def test_footprints_stay_ordered_and_rim_twist_matches_preview():
    _node("""
        for (const footprint of ["circle", "oval", "star", "flower", "polygon"]) {
          for (const count of [3, 5, 12]) for (const roundness of [0, 0.3, 1]) {
            const ring = g.outline({...spec, count, footprint, roundness, depth: .6});
            for (let i = 0; i < ring.length; i++) {
              const [x,y] = ring[i], [u,v] = ring[(i+1)%ring.length];
              assert(x * v - y * u > 0 && Math.hypot(x,y) <= 1 + 1e-12);
            }
          }
        }
        const shape = {...spec, footprint: "star", twist: -90, points: [[0,1],[1,.5]]};
        const {positions, indices, sideCount, ringSize} = g.mesh(shape);
        assert.equal(sideCount + ringSize * 6, indices.length);
        const last = positions.length - 6 - 3 * ringSize;
        assert.equal(positions[0], 40);
        assert(Math.abs(positions[last]) < 1e-6);
        assert.equal(positions[last + 1], -20);
        assert.equal(positions[last + 2], 60);
        assert.equal(g.outline(shape).length, ringSize);
    """)


@pytest.mark.parametrize(
    ("footprint", "twist", "points"),
    [
        ("circle", 0, SPEC["points"]),
        ("oval", -90, [[0, 0.6], [0.5, 1], [1, 0.6]]),
        ("polygon", 0, [[0, 1], [1, 0.55]]),
        ("star", 45, [[0, 0.75], [0.4, 1], [0.85, 0.6], [1, 0.68]]),
        ("flower", 180, [[0, 1], [1, 1]]),
    ],
)
def test_obj_is_closed_and_slices_to_one_wall(tmp_path, footprint, twist, points):
    recipe = {**SPEC, "footprint": footprint, "points": points, "twist": twist}
    path = tmp_path / "vessel.obj"
    obj = _node("process.stdout.write(g.obj(spec));", **recipe)
    path.write_text(obj)
    assert json.loads(obj.partition("\n")[0].removeprefix("# Clayline vessel v1 ")) == recipe
    form = load_mesh(path)
    assert form.honesty.watertight and form.honesty.hole_count == 0
    solid = trimesh.Trimesh(vertices=form.vertices, faces=form.faces, process=False)
    assert solid.is_volume and solid.euler_number == 2 and solid.area_faces.min() > 1e-10
    assert solid.extents[2] == pytest.approx(recipe["height"])
    if footprint == "circle":
        assert solid.extents[:2] == pytest.approx([recipe["diameter"]] * 2)
    sliced = form.slice(layer_height=2, first_layer_height=2, sample_spacing=1, bead_width=5)
    assert len(sliced.layers) == 30
    for layer in sliced.layers:
        (ring,) = layer.rings
        assert ring.closed and not ring.is_hole and Polygon(ring.points).is_valid


@pytest.mark.parametrize("spiral", [False, True])
def test_sculpted_star_accepts_both_an_image_and_a_weave(tmp_path, spiral):
    path = tmp_path / "star.obj"
    path.write_text(
        _node(
            "process.stdout.write(g.obj(spec));",
            footprint="star",
            points=[[0, 0.9], [0.4, 1], [0.85, 0.8], [1, 0.82]],
            twist=20,
        )
    )
    sliced = load_mesh(path).slice(layer_height=2, first_layer_height=2, sample_spacing=1)
    weave = replace(preset_pattern("sine"), settings=WeaveSettings(amplitude=0.4, z_blend=spiral))
    image = ImageEffect(source_id="51-hex-truchet", repeats=5, height_mm=18, amplitude=0.25)
    design = replace(weave, images=(image,))
    ring = sliced.layers[10].rings[0]
    plain = modulate_ring(ring, weave)
    combined = modulate_ring(ring, design)
    assert np.max(np.abs(plain.points - ring.points)) > 0.1
    assert np.max(np.abs(combined.points - plain.points)) > 0.05
    result = sliced.modulate(design, reproducible=True, prime_mm=0, end_early_mm=0)
    assert (result.zblend_path is not None) is spiral
    assert result.emission.gcode.count("G1 ") > 1000


@pytest.mark.parametrize("footprint", ["circle", "star", "flower", "polygon", "oval"])
def test_pointed_cones_have_one_apex_and_an_unbroken_finish(tmp_path, footprint):
    path = tmp_path / "closed.obj"
    obj = _node(
        "process.stdout.write(g.obj(spec));",
        footprint=footprint,
        diameter=100,
        height=120,
        points=[[0, 1], [0.5, 0.5], [1, 0]],
        coneRim=0.3,
    )
    path.write_text(obj)
    form = load_mesh(path, rotation_deg=27, offset=(7, -6))
    apex = form.shape_maker_tip
    assert apex is not None
    mesh = trimesh.Trimesh(vertices=form.vertices, faces=form.faces, process=False)
    assert mesh.is_volume and mesh.euler_number == 2 and mesh.area_faces.min() > 0
    assert (form.vertices[:, 2] == 120).sum() == 1
    sliced = form.slice(layer_height=1.5, bead_width=5, sample_spacing=1)
    assert all(len(layer.rings) == 1 for layer in sliced.layers)
    assert not any(warning.code.value == "thin_ring" for warning in sliced.warnings)
    (tip,) = sliced.layers[-1].rings
    assert tip.tip_finish and tip.closed
    radii = np.linalg.norm(tip.points - [apex.x, apex.y], axis=1)
    assert 2.39 < radii.min() <= radii.max() < 2.5
    if footprint == "circle":
        # An identical imported shape has not explicitly asked for a closure.
        path.write_text(obj.split("\n", 1)[1])
        ordinary = load_mesh(path)
        assert ordinary.shape_maker_tip is None
        assert not ordinary.slice(layer_height=1.5, bead_width=5, sample_spacing=1).layers[-1].rings
        path.write_text(obj)
        assert load_mesh(path, rotation_x_deg=90).shape_maker_tip is None


@pytest.mark.parametrize("spiral", [True, False])
def test_decorated_cone_prints_a_plain_closing_turn(tmp_path, spiral):
    path = tmp_path / "decorated.obj"
    path.write_text(
        _node(
            "process.stdout.write(g.obj(spec));",
            footprint="star",
            diameter=60,
            height=72,
            points=[[0, 1], [0.5, 0.5], [1, 0]],
            coneRim=0.28,
        )
    )
    form = load_mesh(path)
    sliced = form.slice(layer_height=1.5, bead_width=5, sample_spacing=1)
    apex = form.shape_maker_tip
    tip = sliced.layers[-1].rings[0]
    assert tip.tip_finish
    pattern = replace(
        preset_pattern("sine"),
        settings=WeaveSettings(amplitude=0.35, z_blend=spiral, level_rim=False),
        images=(ImageEffect(source_id="51-hex-truchet", repeats=5, height_mm=18, amplitude=0.2),),
    )
    result = sliced.modulate(pattern, prime_mm=0, end_early_mm=0, reproducible=True)
    if spiral:
        rim = result.zblend_path.revolutions[-1]
        assert rim.is_level_rim
        points = np.array([(p.x, p.y) for p in rim.points])
    else:
        points = modulate_ring(tip, pattern).points
    assert np.linalg.norm(points - [apex.x, apex.y], axis=1).max() < 2.5
    assert np.array_equal(points[0], points[-1])
    assert result.emission.gcode.count("G1 ") > 500
