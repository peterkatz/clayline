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


def test_custom_outline_seeds_follow_presets_including_round_corners():
    _node("""
        for (const footprint of ["circle", "oval", "polygon", "star", "flower"]) {
          for (const count of [3, 5, 12]) for (const roundness of [0, .24, 1]) {
            const shape = {...spec, footprint, count, roundness, depth: .6};
            const custom = g.outlineNodes(shape);
            assert(custom.length <= g.maxOutlineNodes);
            if (footprint === "circle" || footprint === "oval") assert.equal(custom.length, 8);
            if (footprint === "polygon") assert.equal(custom.length, count * (roundness ? 3 : 2));
            const ring = g.customRing(custom);
            assert(ring[0][0] > 0 && ring[0][1] === 0);
            assert(Math.abs(Math.max(...ring.map(([x,y]) => Math.hypot(x,y))) - 1) < 1e-12);
            for (let i = 0; i < ring.length; i++) {
              const [x,y] = ring[i], [u,v] = ring[(i+1)%ring.length];
              assert(x*v - y*u > 0);
            }
            // Compare both perimeters on all rays through either one's samples.
            const {foot,rim} = g.sections({...shape, rim:{...shape,custom}});
            const tolerance = footprint === "flower" ? .0045 : .002;
            if (rim) foot.forEach(([x,y],i) =>
              assert(Math.hypot(x-rim[i][0], y-rim[i][1]) < tolerance));
          }
        }
    """)


def test_custom_outline_has_one_seam_and_sizes_to_the_curve_between_anchors():
    _node("""
        const custom = g.outlineNodes(spec);
        const copy = g.outlineNodes({...spec, custom});
        assert.deepEqual(copy, custom);
        copy[0][0] = 0;
        assert.equal(custom[0][0], 1);
        // Slide the first anchor up, then pull a segment beyond the anchors.
        for (const k of [1,3,5]) custom[0][k] += .12;
        custom[0][4] += .3;
        custom[1][2] += .3;
        const ring = g.outline({...spec,custom});
        assert(ring[0][0] > 0 && ring[0][1] === 0);
        assert.equal(ring.filter(([x,y]) => x > 0 && Math.abs(y) < 1e-6).length, 1);
        assert(Math.abs(Math.max(...ring.map(([x,y]) => Math.hypot(x,y))) - 1) < 1e-12);
        assert(ring.some(([x,y]) => Math.abs(x) < 1e-8 && y > .7 && y < .95));
        assert(g.obj({...spec, custom}).startsWith("# Clayline vessel v3 "));
    """)


def test_custom_outlines_reject_malformed_folded_or_multiple_turns():
    _node("""
        const nodes = g.outlineNodes(spec);
        const badFirst = first => [first, ...nodes.slice(1)];
        const fold = g.outlineNodes(spec);
        fold[0][5] = 1.8;
        fold[1][2] = 1.8;
        fold[1][3] = -1.3;
        for (const custom of [
          null, {}, [], nodes.slice(0,2), Array(g.maxOutlineNodes+1).fill(nodes[0]),
          badFirst(null), badFirst([1,0]), badFirst([1,0,0,0,NaN,0]),
          badFirst([1,0,0,0,1e8,0]), badFirst(nodes[0].map(v => v*.02)),
          [nodes[0], ...nodes], [...nodes].reverse(), [...nodes, ...nodes], fold,
        ]) {
          assert.equal(g.customRing(custom), null);
          assert.equal(g.validate({...spec,custom}), false);
          const rim = {...spec, custom};
          assert.throws(() => g.mesh({...spec, rim, transition:[0,1]}), RangeError);
        }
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


def test_independent_reaches_extend_the_belly_without_moving_the_dots():
    _node("""
        const points = [[0,.5],[.42,1],[.71,.31],[1,.4]];
        const auto = points.map(() => [1/3, 1/3]);
        const above = points.map(() => [1/3, 1/3]);
        above[1][1] = .8;
        const long = points.map(() => [.85, .85]);
        for (let i = 0; i <= 100; i++) {
          const z = i/100;
          assert.equal(g.sample(points, z, auto), g.sample(points, z));
          if (z <= .42 || z >= .71)
            assert.equal(g.sample(points, z, above), g.sample(points, z));
        }
        assert(g.sample(points, .55, above) > g.sample(points, .55) + .1);
        assert.equal(g.grip(points, long, 0, -1), null);
        assert.equal(g.grip(points, long, 3, 1), null);
        for (const [t, r] of points) assert.equal(g.sample(points, t, long), r);
        for (const curve of [points, [[0,1],[.03,.52],[.97,.51],[1,0]]]) {
          for (let i = 1; i < curve.length; i++) {
            const [a, r] = curve[i-1], [b, s] = curve[i];
            let last = r;
            for (let j = 1; j <= 1000; j++) {
              const value = g.sample(curve, a+(b-a)*j/1000, long);
              assert((value-last) * (s-r) >= -1e-12);
              assert(value >= Math.min(r,s)-1e-9 && value <= Math.max(r,s)+1e-9);
              last = value;
            }
          }
        }
    """)


def test_turning_linked_and_split_handles_can_bend_a_straight_wall():
    _node("""
        const {points} = spec;
        const third = 1/3;
        const handles = points.map(() => [third, third]);
        handles[1].push(-2);
        const lower = g.grip(points, handles, 1, -1);
        const upper = g.grip(points, handles, 1, 1);
        assert.equal(lower.gradient, upper.gradient);
        assert(lower.point[1] > 1 && upper.point[1] < 1);
        const profile = t => g.sample(points, t, handles);
        const left = (1 - profile(.5 - 1e-5)) / 1e-5;
        const right = (profile(.5 + 1e-5) - 1) / 1e-5;
        assert(Math.abs(left + 2) < .001 && Math.abs(right - left) < .001);
        const peak = g.peak(points, handles);
        assert(Math.abs(peak - 31/27) < 1e-12);
        assert(Math.abs(profile(1/3) - peak) < 1e-9);
        const untouched = profile(.29);
        handles[1].push(2);
        assert(g.split(handles[1]));
        assert.equal(profile(.29), untouched);
        assert(profile(.71) > 1);
        assert.equal(profile(.5), 1);
        // Diameter describes the outside of the curve, even between dots.
        const form = {...spec, points:points.map(([z,r])=>[z,r/peak]),
          handles:[[third,third],[third,third,-2/peak,2/peak],[third,third]]};
        assert(g.validate(form));
        const {positions:p,ringSize:n} = g.mesh(form);
        let widest = 0;
        for (let i=0;i<p.length-6;i+=n*3) widest = Math.max(widest, 2*Math.hypot(p[i],p[i+1]));
        assert(Math.abs(widest - spec.diameter) < 1e-5);
    """)


def test_angled_handles_keep_a_single_radius_per_height_even_when_pulled_past_center():
    _node("""
        const points = [[0,.8],[.43,.32],[.46,.08],[.52,1],[1,0]];
        const handles = [[.3,.04,45],[.85,.85,-150],[.02,.8,480,-200],[.3,.72,5],[.5,.3,1]];
        for (const [z,r] of points) assert.equal(g.sample(points,z,handles),r);
        const peak = g.peak(points, handles);
        for (let k=0; k<5000; k++) {
          const radius = g.sample(points,k/5000,handles);
          assert(radius > 0 && radius <= peak + 1e-9);
        }
        for (const arm of [[.3,.4,NaN],[.3,.5,0,Infinity],[.3,.5,1,1,1],[.3,.2,{}],[0,.5,0]]) {
          assert.equal(g.validate({...spec,handles:[[.3,.3],arm,[.3,.3]]}), false);
        }
    """)


def test_morph_keeps_both_outlines_and_holds_the_ends():
    _node("""
        const transition = [.2,.8];
        const shapes = [
          spec, {...spec, footprint:"oval"}, {...spec, footprint:"polygon", count:3, roundness:0},
          {...spec, footprint:"polygon", count:4, roundness:.24},
          {...spec, footprint:"star", count:5, depth:.6},
          {...spec, footprint:"star", count:12, roundness:1},
          {...spec, footprint:"flower", count:7},
        ];
        for (const base of shapes) for (const rim of shapes) {
          const form = {...base, rim, transition};
          const rings = g.sections(form);
          if (base === rim) {
            assert.equal(rings.rim, undefined);
            assert.deepEqual(g.mesh(form), g.mesh(base));
            continue;
          }
          assert.equal(rings.foot.length, rings.rim.length);
          for (const [outline, ring] of [[base,rings.foot], [rim,rings.rim]]) {
            // Every original corner survives, with a single vertex on the seam.
            for (const [x,y] of g.outline(outline))
              assert(ring.some(([u,v]) => Math.hypot(u-x,v-y) < .0001));
            for (let i=0; i<ring.length; i++) {
              const [x,y] = ring[i], [u,v] = ring[(i+1)%ring.length];
              assert(x*v - y*u > 1e-7);
              assert(Math.hypot(x,y) <= 1+1e-10);
              const [a,b] = rings.rim[i];
              assert(Math.abs(x*b-y*a) < 1e-10);
            }
          }
        }
        const shape = {...shapes[4], rim:shapes[2], transition};
        const {foot,rim} = g.sections(shape);
        const {positions:p,ringSize:n} = g.mesh(shape);
        for (const [t,amount] of [[0,0],[.2,0],[.5,.5],[.8,1],[1,1]]) {
          let row = 0;
          while (row < p.length && Math.abs(p[row+2]/60-t) > 1e-6) row += 3*n;
          assert(row < p.length-6);
          for (let i=0; i<n; i++) {
            for (let k=0; k<2; k++) {
              const value = 40*(foot[i][k]*(1-amount) + rim[i][k]*amount);
              assert(Math.abs(p[row+3*i+k]-value) < .00001);
            }
          }
        }
        assert(Math.abs(g.blend(transition, .35) - .15625) < 1e-10);
    """)


def test_invalid_shape_extensions_cannot_be_imported():
    _node("""
        const rim = {footprint:"star", count:6, roundness:.3, depth:.35};
        for (const extra of [
          {rim}, {transition:[.2,.8]}, {rim, transition:[0,1.01]},
          {rim, transition:[.7,.75]}, {rim, transition:[.7,.2]},
          {rim:{...rim,count:149}, transition:[0,1]},
          {rim:{...rim,footprint:"bad"}, transition:[0,1]},
          {handles:[null,null,null]}, {handles:[[.5,.4]]},
          {handles:[[.3,.3],[.2,Infinity],[.2,.3]]},
          {handles:[[.3,.3],[.2,.9],[.2,.3]]},
          {handles:[[.3,.3],[.2,-.2],[.2,.3]]},
        ]) {
          assert.equal(g.validate({...spec, ...extra}), false);
          assert.throws(() => g.obj({...spec, ...extra}), RangeError);
        }
    """)


@pytest.mark.parametrize(
    ("rim", "twist", "top"),
    [("circle", 0, 0.72), ("polygon", -40, 0.5), ("polygon", 25, 0.0)],
)
def test_blended_star_slices_as_one_wall(tmp_path, rim, twist, top):
    recipe = {
        **SPEC,
        "footprint": "star",
        "rim": {"footprint": rim, "depth": 0.33, "count": 3, "roundness": 0.24},
        "transition": [0.2, 0.8],
        "twist": twist,
        "points": [[0, 0.72], [0.35, 1], [1, top]],
        "handles": [[1 / 3, 1 / 3], [0.48, 0.66], [0.24, 1 / 3]],
    }
    path = tmp_path / "blended-star.obj"
    obj = _node("process.stdout.write(g.obj(spec));", **recipe)
    path.write_text(obj)
    assert json.loads(obj.partition("\n")[0].removeprefix("# Clayline vessel v2 ")) == recipe
    form = load_mesh(path)
    assert form.honesty.watertight and form.honesty.hole_count == 0
    solid = trimesh.Trimesh(vertices=form.vertices, faces=form.faces, process=False)
    assert solid.is_volume and solid.euler_number == 2 and solid.area_faces.min() > 0
    assert (form.shape_maker_tip is not None) == (top == 0)
    sliced = form.slice(layer_height=2, first_layer_height=2, sample_spacing=1, bead_width=5)
    # The cone replaces the last two sub-bead sections with one closing turn.
    assert len(sliced.layers) == (29 if top == 0 else 30)
    for layer in sliced.layers:
        (ring,) = layer.rings
        assert ring.closed and not ring.is_hole and Polygon(ring.points).is_valid
    assert sliced.layers[-1].rings[0].tip_finish == (top == 0)


@pytest.mark.parametrize("top", [0.68, 0])
def test_custom_triangle_rim_slices_as_one_wall_and_preserves_a_pointed_tip(tmp_path, top):
    obj = _node(
        """
        const rim = {footprint:"polygon", count:3, roundness:.24, depth:.33};
        rim.custom = g.outlineNodes(rim);
        // Move each side midpoint and both its controls inward together.
        for (let i = 2; i < rim.custom.length; i += 3) {
          const node = rim.custom[i], [x,y] = node;
          for (const j of [0,2,4]) {
            node[j] -= .15*x;
            node[j+1] -= .15*y;
          }
        }
        const ring = g.outline(rim);
        assert(ring.some(([x,y]) => x < -.45 && x > -.47 && Math.abs(y) < 1e-8));
        assert(Math.abs(ring[0][0] - 1) < 1e-12);
        if (!spec.points.at(-1)[1]) {
          Object.assign(spec, {footprint:"flower", count:12, depth:.08});
          spec.custom = g.outlineNodes(spec);
        }
        process.stdout.write(g.obj({...spec, rim, transition:[.2,.8]}));
        """,
        twist=25,
        points=[[0, 0.72], [0.35, 1], [1, top]],
    )
    header = obj.partition("\n")[0]
    assert header.startswith("# Clayline vessel v3 ")
    assert len(json.loads(header.removeprefix("# Clayline vessel v3 "))["rim"]["custom"]) == 9
    if top == 0:
        assert 4096 < len(header) < 32768
    path = tmp_path / "sculpted-triangle.obj"
    path.write_text(obj)
    form = load_mesh(path)
    assert form.honesty.watertight and (form.shape_maker_tip is not None) == (top == 0)
    sliced = form.slice(layer_height=2, first_layer_height=2, sample_spacing=1, bead_width=5)
    for layer in sliced.layers:
        (ring,) = layer.rings
        assert ring.closed and not ring.is_hole and Polygon(ring.points).is_valid
    assert sliced.layers[-1].rings[0].tip_finish == (top == 0)
