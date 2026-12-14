"""Camera-only gestures in the detachable Mac preview, with real three.js math."""

from test_spacemouse_view import _run

EDITOR = r"""
const s = studio();
s.ctx.claylineWeavePreview = true;
vm.runInContext(fs.readFileSync(STATIC + "/navigation.js", "utf8"), s.ctx);
const nav = s.ctx.claylineNavigation;
const canvas = element({focus() {}, hasPointerCapture() {return false;}});
let redraws = 0;
const orbit = nav.createOrbit(canvas, () => redraws++);
const {rotation} = orbit.pose;
const emit = (type, opts) => canvas.listeners[type].forEach(fn => fn({
  preventDefault() {}, stopPropagation() {}, pointerId: 5, button: 0, ...opts
}));
const drag = (x, y, opts = {}) => {
  emit("pointerdown", {clientX: 0, clientY: 0, ...opts});
  emit("pointermove", {clientX: x, clientY: y});
  emit("pointerup", {});
};
const wheel = deltaY => emit("wheel", {deltaY});
const direction = () => new s.THREE.Vector3(0, 0, 1).applyQuaternion(rotation);
const original = pose(s.camera);
s.ctx.claylineSurfaceEditor = {isOpen: () => true, spaceMouseMotion: orbit.spaceMouseMotion};
"""

END = r"""
assert.deepEqual(pose(s.camera), original, "the camera behind the sheet must not move");
assert.deepEqual(s.calls, [], "gestures must not edit the model");
console.log(JSON.stringify({redraws}));
"""


def test_drag_through_both_poles_without_flipping_or_stopping() -> None:
    _run(
        EDITOR
        + r"""
        const home = direction();
        drag(0, 255);
        assert.ok(direction().z > .9999, "over the top");
        drag(0, 345);
        near(direction().toArray(), home.clone().negate().toArray(), 1e-10, "past the pole");
        drag(0, 255);
        assert.ok(direction().z < -.9999, "under the form");
        drag(0, 345);
        near(direction().toArray(), home.toArray(), 1e-10, "complete orbit");
        drag(600, 0);
        near(direction().toArray(), home.clone().negate().toArray(), 1e-10, "back");
        emit("dblclick", {});
        near(direction().toArray(), home.toArray(), 1e-10, "home");
        orbit.reset(true);
        drag(0, -600);
        assert.ok(direction().z < -.999999, "back of the wall");
        """
        + END
    )


def test_orbit_pan_and_zoom_reverse_independently() -> None:
    _run(
        EDITOR
        + r"""
        orbit.reset(true);
        drag(60, 0);
        assert.ok(direction().x < 0);
        orbit.reset();
        drag(0, 60);
        assert.ok(direction().y > 0);
        nav.configure(["horizontal", "vertical"]);
        orbit.reset();
        drag(60, 0);
        assert.ok(direction().x > 0);
        orbit.reset();
        drag(0, 60);
        assert.ok(direction().y < 0);
        drag(42, 30, {shiftKey:true});
        wheel(100);
        assert.equal(orbit.pose.panX, 42);
        assert.equal(orbit.pose.panY, 30);
        assert.ok(orbit.pose.zoom < 1);
        nav.configure(["scroll", "pan"]);
        drag(42, 30, {button:2});
        wheel(100);
        assert.ok(Math.abs(orbit.pose.zoom - 1) < 1e-9);
        assert.equal(orbit.pose.panX, 0);
        assert.equal(orbit.pose.panY, 0);
        """
        + END
    )


def test_each_spacemouse_axis_reverses_and_the_editor_owns_the_report() -> None:
    _run(
        EDITOR
        + r"""
        orbit.reset(true);
        const values = () => [orbit.pose.panX, Math.log(orbit.pose.zoom), orbit.pose.panY,
          rotation.x, rotation.z, rotation.y];
        const signs = [1,1,1,-1,-1,1];
        const names = ["slide","push","lift","tilt","roll","twist"];
        for (let axis = 0; axis < names.length; axis++) {
          const sample = new Array(6).fill(0);
          sample[axis] = 245;
          for (const reverse of [false, true]) {
            orbit.reset();
            nav.configure(reverse ? [names[axis]] : []);
            assert.equal(s.sm.motion(...sample, 9), true);
            const actual = values();
            assert.equal(actual.filter(x=>x!==0).length, 1);
            assert.equal(Math.sign(actual[axis]), (reverse ? -1 : 1) * signs[axis], names[axis]);
          }
        }
        orbit.reset();
        nav.configure([]);
        assert.equal(s.sm.motion(25,-43,73,180,-245,160,1000), true);
        const batch = values();
        orbit.reset();
        for (let i = 0; i < 10; ++i) s.sm.motion(25,-43,73,180,-245,160,1);
        near(values(), batch, 1e-10, "bounded report batching");
        assert.equal(s.sm.motion(1,2,3,4,5,NaN), false);
        canvas.hidden = true;
        assert.equal(s.sm.motion(1,2,3,4,5,6), false);
        near(values(), batch, 1e-10, "hidden editor");
        """
        + END
    )


def test_support_tint_matches_deposit_moves_across_gaps() -> None:
    _run(
        EDITOR
        + r"""
        vm.runInContext(fs.readFileSync(STATIC + "/clay-finish.js", "utf8"), s.ctx);
        const clay = s.ctx.claylineFinish;
        const mesh = clay.deposits(
          [0,0,1, 5,0,1, 20,20,1, 20,24,1], [0,1,2,3], 5, 1.5, false, [0,0,1]);
        assert.equal(mesh.geometry.instanceCount, 2);
        assert.deepEqual(Array.from(mesh.geometry.attributes.support.array), [0,1]);
        assert.equal(mesh.material.uniforms.colorSupports.value, false);
        assert.ok(mesh.material.fragmentShader.includes("colorSupports"));
        """
        + END
    )


def test_flow_modulates_the_clay_finish_until_manually_disabled() -> None:
    _run(
        EDITOR
        + r"""
        const weave = fs.readFileSync(STATIC + "/weave.js", "utf8");
        s.ctx.S = {flowColorUserOverride: null, flowColorAutoArmed: false};
        vm.runInContext(weave.slice(weave.indexOf("function flowColorRequested("),
          weave.indexOf("function syncFlowControls(")), s.ctx);
        s.ctx.armAutomaticFlowColor();
        assert.equal(s.ctx.flowColorRequested(), true, "classic behavior is unchanged");
        s.ctx.S = {flowColorUserOverride: null, flowColorAutoArmed: false};
        vm.runInContext(fs.readFileSync(STATIC + "/clay-finish.js", "utf8"), s.ctx);
        s.ctx.armAutomaticFlowColor();
        assert.equal(s.ctx.flowColorRequested(), true);
        s.ctx.S.flowColorUserOverride = false;
        s.ctx.armAutomaticFlowColor();
        assert.equal(s.ctx.flowColorRequested(), false);
        const clay = s.ctx.claylineFinish;
        const range = {min: 0.6, max: 1.4};
        const mesh = clay.deposits(
          [0,0,1, 5,0,1, 20,20,1, 20,24,1], [0,1,2,3], 5, 1.5, false,
          null, [0.6,1,1.4], range);
        const attr = mesh.geometry.attributes.flowTone;
        assert.equal(attr.normalized, true);
        assert.deepEqual(Array.from(attr.array), [0, 255]);
        assert.equal(clay.flowTone(1, range), 128);
        assert.equal(clay.flowTone(1, null), 128);
        assert.ok(mesh.material.fragmentShader.includes("showFlow"));
        """
        + END
    )


def test_flow_key_path_and_both_clay_shaders_share_a_high_contrast_scale() -> None:
    _run(
        EDITOR
        + r"""
        vm.runInContext(fs.readFileSync(STATIC + "/clay-finish.js", "utf8"), s.ctx);
        const clay = s.ctx.claylineFinish;
        const range = {min: 0.35, max: 6.63};
        const rgb = t => clay.flowColorRgb(range.min + t * (range.max - range.min), range);
        const brightness = ([r, g, b]) => .2126*r + .7152*g + .0722*b;
        const levels = Array.from({length: 256}, (_, i) => brightness(rgb(i / 255)));
        assert.ok(levels.every((value, i) => !i || value > levels[i - 1]));
        assert.ok(levels[255] - levels[0] > .75, "dark to light across the cone");
        for (const instanced of [false, true]) {
          const uniforms = clay.coilMaterial(instanced).uniforms;
          assert.equal(uniforms.showFlow.value, false);
          for (const [i, key] of ["flowLow", "flowMid", "flowHigh"].entries()) {
            const stop = uniforms[key].value.toArray();
            assert.ok(clay.flowGradient.includes("rgb(" + stop.join(",") + ")"));
            near(stop, rgb(i / 2).map(v => v * 255), 1, key);
          }
        }
        """
        + END
    )


def test_first_slice_uses_coil_dimensions_and_does_not_cross_between_islands() -> None:
    _run(
        EDITOR
        + r"""
        const weave = fs.readFileSync(STATIC + "/weave.js", "utf8");
        s.ctx.CLAY_RGB = [0.5, 0.2, 0.1];
        s.ctx.TRACE_KIND = {DEPOSIT:0, TAIL:1, TRAVEL:2};
        vm.runInContext(weave.slice(weave.indexOf("function buildCenterlinePayload("),
          weave.indexOf("function weaveToolpathHost(")), s.ctx);
        vm.runInContext(viewSource.slice(viewSource.indexOf("function kindCode("),
          viewSource.indexOf("function normalizeColorArray(")), s.ctx);
        const payload = s.ctx.buildCenterlinePayload({
          meta: {bead_width:5, layer_height:1.5},
          rings: [
            {closed:true, points:[[0,0,1],[1,0,1],[1,1,1]]},
            {closed:false, points:[[80,80,1],[80,81,1]]},
            {closed:true, points:[[5,6,2],[5,7,2],[6,7,2],[5,6,2]]}
          ]
        });
        const buckets = s.ctx.collectSegmentsByKind(
          payload.kind, payload.kind.length, payload.breaks);
        assert.equal(payload.beadWidth,5);
        assert.equal(payload.layerHeight,1.5);
        assert.equal(payload.openWork,true);
        assert.deepEqual(Array.from(buckets[0]), [0,1,1,2,2,3,4,5,6,7,7,8,8,9]);
        assert.equal(buckets[1].length + buckets[2].length, 0, "no synthetic moves");
        """
        + END
    )
