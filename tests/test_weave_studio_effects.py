"""The controls in Edit Weaves share Mesh Mode's pattern and undo history."""

from dataclasses import replace

import pytest
from weave_page_rig import STATIC, run_page

from clayline.wave import effect_fade_scale, pattern_layer_is_active, preset_pattern


def test_surface_controls_stay_inside_the_inline_editors() -> None:
    """Mesh Preview replaces the entire inline UI, including the pattern files and graph."""
    result = run_page("""
      weaveMode.activate();
      weaveMode.surface.images.choose("01-slipstream", true);
      await settle(1000);
      for (const section of ["pattern", "images"]) {
        const body = $('[data-weave-section="' + section + '"]');
        const selector = "button, input, select, textarea, canvas, summary";
        const controls = [...body.querySelectorAll(selector)];
        out[section] = controls
          .filter(el => !el.closest(".weave-inline-controls, #weaveImagesPanel"))
          .map(el => el.id);
      }
    """)
    assert result == {"images": [], "pattern": []}


def test_saved_boost_is_recognized_without_changing_the_curve() -> None:
    result = run_page("""
      weaveMode.activate();
      const api = weaveMode.surface;
      const input = $("#weavePatternFile");
      out.cases = [];
      for (const [shape, name] of [["sine", "ridge-boost"], ["sawtooth", "trough-boost"]]) {
        api.edit([{fields: {shape, amplitude: 1.5}}]);
        await api.flowPreset(name);
        const pattern = page.patternObject();
        const expected = pattern.extrusion;
        input.files = [new File([JSON.stringify(pattern)], "test.clayline-weave.json")];
        input.dispatchEvent(new Event("change", {bubbles:true}));
        await settle(1000);
        const restored = api.patterns();
        out.cases.push([name, restored.track, expected, restored.entries[0].extrusion]);
      }
    """)
    for expected, actual, before, after in result["cases"]:
        assert actual == expected
        assert before == after


def test_flow_and_rhythm_belong_to_the_chosen_weave() -> None:
    result = run_page("""
      weaveMode.activate();
      const api = weaveMode.surface;
      const entry = () => api.patterns().entries[api.patterns().index];
      api.edit([{fields: {shape: "sine", amplitude: 1.5}}]);
      await api.flowPreset("ridge-boost");
      api.edit([{fields: {flow_lobes: 1.2, flow_coves: 0.85, extrusion_phase_offset: 0.1}}]);
      out.first = entry();
      api.add();
      api.edit([{fields: {shape: "scallop", follow_lobes: 0.5, follow_coves: 1.35}}]);
      await api.flowPreset("trough-boost");
      api.edit([{fields: {flow_lobes: 0.65, flow_coves: 1.15}}]);
      const before = weaveMode.historyState().index;
      api.edit([{fields: {
        layer_skip_enabled: true, layer_skip_start: 5, layer_skip_on: 4,
        layer_skip_off: 1, layer_skip_end: 7, fade_in_layers: 1, fade_out_layers: 2,
      }}]);
      out.steps = weaveMode.historyState().index - before;
      out.second = entry();
      weaveMode.undo();
      await settle(300);
      out.undone = api.patterns().entries[1];
      weaveMode.redo();
      await settle(300);
      api.select(0);
      out.original = entry();
      api.select(1);
      out.restored = entry();
      api.edit([{fields: {layer_skip_enabled: false}}]);
      out.every = entry().settings;
      out.parked = api.patterns().selected.layer_skip_on;
      api.edit([{fields: {layer_skip_enabled: true}}]);
      out.resumed = entry();
    """)
    assert result["steps"] == 1
    assert result["first"] == result["original"]
    assert result["first"]["settings"]["flow_lobes"] == 1.2
    assert result["first"]["settings"]["flow_coves"] == 0.85
    assert result["first"]["settings"]["extrusion_phase_offset"] == 0.1
    assert "layer_skip_enabled" not in result["first"]["settings"]
    second = result["second"]
    assert second == result["restored"] == result["resumed"]
    assert (
        second["settings"].items()
        >= {
            "flow_lobes": 0.65,
            "flow_coves": 1.15,
            "follow_lobes": 0.5,
            "follow_coves": 1.35,
            "layer_skip_enabled": True,
            "layer_skip_start": 5,
            "layer_skip_on": 4,
            "layer_skip_off": 1,
            "layer_skip_end": 7,
            "fade_in_layers": 1,
            "fade_out_layers": 2,
        }.items()
    )
    assert max(second["extrusion"], key=lambda p: p["value"]) == {"u": 0, "value": 1.4}
    assert result["undone"]["extrusion"] == second["extrusion"]
    assert "layer_skip_enabled" not in result["undone"]["settings"]
    assert "layer_skip_enabled" not in result["every"]
    assert result["every"]["fade_out_layers"] == 2
    assert result["parked"] == 4


def test_editing_flow_knots_uses_the_shared_curve_and_one_step_per_drag() -> None:
    result = run_page("""
      weaveMode.activate();
      const api = weaveMode.surface;
      const canvas = document.createElement("canvas");
      canvas.width = 640;
      canvas.height = 250;
      const curve = api.bindFlow(canvas);
      const send = (name, options={}) => canvas.dispatchEvent(new PointerEvent(name, {
        pointerId: 3, button: 0, clientX: 172, clientY: 120, ...options,
      }));
      const before = weaveMode.historyState().index;
      out.wave = api.patterns().entries[0].wave;
      send("pointerdown");
      out.added = curve.selection().point.value;
      send("pointermove", {clientY: 100});
      send("pointermove", {clientY: 80});
      curve.draw();
      send("pointerup");
      out.dragged = curve.selection().point.value;
      out.steps = weaveMode.historyState().index - before;
      send("keydown", {key: "ArrowUp"});
      out.track = api.patterns().entries[0].extrusion;
      send("keydown", {key: "Delete"});
      out.after = api.patterns().entries[0];
      weaveMode.undo();
      await settle(300);
      out.restored = api.patterns().entries[0].extrusion;
    """)
    assert result["steps"] == 1
    assert result["dragged"] > result["added"]
    assert result["track"][1]["u"] == pytest.approx(0.25)
    assert result["track"][1]["value"] == pytest.approx(result["dragged"] + 0.05)
    assert result["after"]["wave"] == result["wave"]
    assert len(result["after"]["extrusion"]) == 2
    assert result["restored"] == result["track"]


@pytest.mark.parametrize("off", [0, 1])
def test_layer_strip_and_unwrapped_swatch_follow_the_planner_at_each_layer(off: int) -> None:
    source = (STATIC / "weave.js").read_text(encoding="utf-8")
    drawing = (STATIC / "weave-surface.js").read_text(encoding="utf-8")
    out = run_page(
        """
          for (const enabled of [false, true]) {
            const r = {enabled, start: 5, on: 4, off: OFF, end: 7, fadeIn: 2, fadeOut: 3};
            out[String(enabled)] = Array.from({length: 100}, (_, i) =>
              window.claylineSurfaceDrawing.layerStrength(r, i, 100));
          }
        """.replace("OFF", str(off)),
        weave_source=source + "\nwindow.claylineWeavePreview = true;\n" + drawing,
    )
    for enabled in (False, True):
        settings = replace(
            preset_pattern("sine").settings,
            layer_skip_enabled=enabled,
            layer_skip_start=5,
            layer_skip_on=4,
            layer_skip_off=off,
            layer_skip_end=7,
            fade_in_layers=2,
            fade_out_layers=3,
        )
        expected = [
            effect_fade_scale(settings, i + 0.5, 100)
            if pattern_layer_is_active(settings, i, 100)
            else 0
            for i in range(100)
        ]
        assert out[str(enabled).lower()] == pytest.approx(expected)
