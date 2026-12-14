"""Sharpness on the studio page (requested 2026-12-10).

One slider under the shape buttons, with one hint line and a tooltip, greyed
while the wave is flat.  It is each weave's own, rides in the pattern only
above smooth, comes back with Undo, a tab change, a restored job and a whole
pattern, and each shape sets it to what the shape was drawn for.  The editor
draws the wave as it will print, with the engine's own curve.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from weave_page_rig import run_page

from clayline.wave import evaluate_curve, pattern_to_json, preset_pattern
from clayline.weave_models import CurvePoint, ExtraWeave, Pattern, WeaveSettings

INDEX = Path(__file__).resolve().parents[1] / "src" / "clayline" / "webui" / "static" / "index.html"
SHAPES = (
    "flat",
    "sine",
    "triangle",
    "sawtooth",
    "rounded-square",
    "pulse",
    "square",
    "scallop",
    "steps",
    "double",
)
HINT = "Sharp runs straight from point to point. Add points to keep a stretch round."
TOOLTIP = (
    "How sharply the wave turns at its points. Smooth is a flowing curve; "
    "sharp is straight lines with corners."
)
FLAT = "Sharpness has no visible effect while the wave is flat."


def test_the_slider_sits_under_the_shape_buttons_with_one_line_and_a_tooltip() -> None:
    html = INDEX.read_text(encoding="utf-8")
    presets = html.index('id="weaveWavePresets"')
    slider = html.index('id="weaveWaveSharp"')
    textures = html.index("weave-texture-subhead")
    assert presets < slider < textures
    assert f'title="{TOOLTIP}"' in html
    assert html.count(HINT) == 1


def test_shapes_set_sharpness_greyed_while_flat_and_written_only_above_smooth() -> None:
    out = run_page(
        f"""
  out.shapes = {{}};
  for (const name of {list(SHAPES)!r}) {{
    click(`[data-wave-preset="${{name}}"]`);
    await settle(1000);
    out.shapes[name] = {{
      slider: Number($("#weaveWaveSharp").value),
      sent: page.patternObject().settings.wave_sharp ?? null,
      disabled: $("#weaveWaveSharp").disabled,
      hint: $("#weaveWaveSharpHint").textContent,
      label: $("#weaveWaveSharpOutput").textContent,
    }};
  }}
  click('[data-wave-preset="sine"]');
  await settle(1000);
  type("#weaveWaveSharp", "0.4");
  await settle(1000);
  out.typed = {{
    sent: page.patternObject().settings.wave_sharp,
    label: $("#weaveWaveSharpOutput").textContent,
    schema: page.weaveSettingsSnapshot().schema,
    valid: page.validWeaveSettings(page.weaveSettingsSnapshot()),
  }};
  type("#weaveWaveSharp", "0");
  await settle(1000);
  out.smooth = {{
    has: "wave_sharp" in page.patternObject().settings,
    schema: page.weaveSettingsSnapshot().schema,
  }};
"""
    )
    for name in SHAPES:
        row = out["shapes"][name]
        drawn = preset_pattern(name).settings.wave_sharp
        assert row["slider"] == drawn, name
        assert row["sent"] == (drawn if drawn else None), name
        if name == "flat":
            assert row["disabled"] is True
            assert row["hint"] == FLAT
        else:
            assert row["disabled"] is False, name
            assert row["hint"] == HINT, name
        assert row["label"] == ("sharp" if drawn == 1.0 else "smooth"), name
    assert out["typed"] == {
        "sent": 0.4,
        "label": "40% sharp",
        "schema": "clayline.weave-settings.v4",
        "valid": True,
    }
    assert out["smooth"] == {"has": False, "schema": "clayline.weave-settings.v1"}


def test_noise_is_smooth_and_new_noise_too() -> None:
    out = run_page(
        r"""
  const now = () => [
    Number($("#weaveWaveSharp").value),
    page.patternObject().settings.wave_sharp ?? null,
  ];
  click('[data-wave-preset="square"]');
  await settle(1000);
  click('[data-wave-preset="noise"]');
  await settle(1000);
  out.noise = now();
  type("#weaveWaveSharp", "0.5");
  await settle(1000);
  click("#weaveNoiseRegenerate");
  await settle(1000);
  out.again = now();
"""
    )
    assert out["noise"] == [0, None]
    assert out["again"] == [0, None]


def test_each_weave_keeps_its_own_through_tabs_undo_and_a_restored_job() -> None:
    out = run_page(
        r"""
  const sharp = () => Number($("#weaveWaveSharp").value);
  const tab = async (index) => { click(`[data-weave-tab="${index - 1}"]`); await settle(1000); };
  click('[data-wave-preset="sine"]');
  await settle(1000);
  type("#weaveWaveSharp", "0.3");
  await settle(1000);
  click("#weaveAddWeave");
  await settle(1000);
  click('[data-wave-preset="triangle"]');
  await settle(1000);
  type("#weaveWaveSharp", "0.7");
  await settle(1000);
  out.onTwo = sharp();
  await tab(1);
  out.onOne = sharp();
  out.pattern = [
    page.patternObject().settings.wave_sharp,
    page.patternObject().extra_weaves[0].settings.wave_sharp,
  ];
  out.schema = page.weaveSettingsSnapshot().schema;
  await tab(2);
  out.backOnTwo = sharp();
  const saved = page.weaveSettingsSnapshot();
  type("#weaveWaveSharp", "0.1");
  await settle(1000);
  weaveMode.undo();
  await settle(1000);
  out.undone = [sharp(), page.patternObject().extra_weaves[0].settings.wave_sharp];
  // Weave 2 back to smooth writes nothing for it, while Weave 1 still asks v4.
  type("#weaveWaveSharp", "0");
  await settle(1000);
  out.twoSmooth = [
    "wave_sharp" in page.patternObject().extra_weaves[0].settings,
    page.weaveSettingsSnapshot().schema,
  ];
  page.applyWeaveSettings(saved);
  await settle(1000);
  out.restored = [
    page.patternObject().settings.wave_sharp,
    page.patternObject().extra_weaves[0].settings.wave_sharp,
  ];
  await tab(1);
  out.restoredOne = sharp();
"""
    )
    assert out["onTwo"] == 0.7
    assert out["onOne"] == 0.3
    assert out["pattern"] == [0.3, 0.7]
    assert out["schema"] == "clayline.weave-settings.v4"
    assert out["backOnTwo"] == 0.7
    assert out["undone"] == [0.7, 0.7]
    assert out["twoSmooth"] == [False, "clayline.weave-settings.v4"]
    assert out["restored"] == [0.3, 0.7]
    assert out["restoredOne"] == 0.3


def test_a_loaded_pattern_and_a_texture_set_the_slider() -> None:
    pattern = Pattern(
        wave=preset_pattern("triangle").wave,
        settings=WeaveSettings(amplitude=1.5, wave_sharp=0.65),
        extra_weaves=(ExtraWeave(wave=preset_pattern("sine").wave, amplitude=0.5, wave_sharp=0.2),),
    )
    out = run_page(
        f"""
  const now = () => [
    Number($("#weaveWaveSharp").value),
    page.patternObject().settings.wave_sharp ?? null,
  ];
  const input = $("#weavePatternFile");
  input.files = [new File([{json.dumps(pattern_to_json(pattern))}], "sharp.clayline-weave.json")];
  input.dispatchEvent(new Event("change", {{ bubbles: true }}));
  await settle(1000);
  out.loaded = Number($("#weaveWaveSharp").value);
  out.sent = [
    page.patternObject().settings.wave_sharp,
    page.patternObject().extra_weaves[0].settings.wave_sharp,
  ];
  click('[data-weave-tab="1"]');
  await settle(1000);
  out.two = Number($("#weaveWaveSharp").value);
  click('[data-weave-tab="0"]');
  await settle(1000);
  click('[data-texture-preset="dripper-rib"]');
  await settle(1000);
  out.texture = now();
"""
    )
    assert out["loaded"] == 0.65
    assert out["sent"] == [0.65, 0.2]
    assert out["two"] == 0.2
    assert out["texture"] == [0, None]


def test_the_editor_draws_the_engines_own_curve() -> None:
    hand = (
        CurvePoint(0.08, -0.6),
        CurvePoint(0.31, 0.9),
        CurvePoint(0.52, 0.2),
        CurvePoint(0.79, -0.8),
    )
    cases = [
        (hand, 0.35),
        (hand, 1.0),
        (preset_pattern("square").wave, 1.0),
        (preset_pattern("scallop").wave, 0.5),
        (preset_pattern("steps").wave, 0.0),
    ]
    phases = [round(x, 6) for x in np.linspace(-0.25, 1.25, 301)]
    payload = [[[{"u": p.u, "value": p.value} for p in wave], sharp] for wave, sharp in cases]
    out = run_page(
        f"""
  const cases = {json.dumps(payload)};
  const phases = {json.dumps(phases)};
  out.values = cases.map(([points, sharp]) => page.waveCurveValues(
    points.map((point, index) => ({{ ...point, id: index }})), sharp, phases));
  click('[data-wave-preset="square"]');
  await settle(1000);
  const drawn = page.waveEditorSamples(null);
  out.corners = [0.04, 0.46, 0.54, 0.96].map((u) => drawn.some(([at]) => at === u));
"""
    )
    for (wave, sharp), values in zip(cases, out["values"], strict=True):
        expected = evaluate_curve(wave, np.asarray(phases), sharp=sharp)
        assert np.allclose(values, expected, atol=1e-12)
    assert out["corners"] == [True, True, True, True]
