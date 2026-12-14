"""Wave skew and Stretch on the studio page.

Wave skew is a slider beside Sharpness. Stretch is the first row of Changing
waves, a fold under Twist and Rotate that starts closed.  Each is the weave's
own, rides in the pattern only when set (Stretch's three numbers together),
comes back with Undo, a tab change and a restored job, and asks the settings
version 0.25.4 refuses. Reverse wave reverses the skew. A shape leaves it.
"""

from __future__ import annotations

import json
from pathlib import Path

from weave_page_rig import run_page

from clayline.wave import pattern_to_json, preset_pattern
from clayline.weave_models import ExtraWeave, Pattern, WeaveSettings

INDEX = Path(__file__).resolve().parents[1] / "src" / "clayline" / "webui" / "static" / "index.html"
LEAN_HINT = "Negative values narrow the middle of each wave. Positive values narrow the ends."
STRETCH_HINT = "Stretch makes the waves grow or shrink along the coil."


def test_lean_sits_beside_sharpness_and_stretch_in_a_closed_fold_under_rotate() -> None:
    html = INDEX.read_text(encoding="utf-8")
    sharp = html.index('id="weaveWaveSharp"')
    lean = html.index('id="weaveWaveLean"')
    textures = html.index("weave-texture-subhead")
    assert sharp < lean < textures
    assert "Wave skew" in html[sharp:lean]
    rotate = html.index('id="weaveWaveRotateHint"')
    fold = html.index('id="weaveChangingWaves"')
    preview = html.index('id="weavePatternPreviewHead"')
    assert rotate < fold < preview
    opening = html[html.rindex("<details", 0, fold + 40) : fold + 80]
    assert " open" not in opening
    assert html.count(LEAN_HINT) == 1
    assert html.count(STRETCH_HINT) == 1
    for word in ("phase", "parameter", "interpolation", "engine"):
        segment = html[lean - 400 : html.index("</details>", fold)].lower()
        assert word not in segment


def test_lean_and_stretch_are_written_only_when_set() -> None:
    out = run_page(
        r"""
  const settings = () => page.patternObject().settings;
  click('[data-wave-preset="sine"]');
  await settle(1000);
  out.plain = Object.keys(settings())
    .filter((key) => key.startsWith("stretch") || key === "wave_lean");
  type("#weaveWaveLean", "0.4");
  await settle(1000);
  out.lean = [settings().wave_lean, $("#weaveWaveLeanOutput").textContent,
    page.weaveSettingsSnapshot().schema];
  click('[data-wave-preset="triangle"]');
  await settle(1000);
  out.afterShape = settings().wave_lean;
  type("#weaveWaveLean", "0");
  await settle(1000);
  const stretch = $("#weaveStretchMode");
  stretch.value = "linear";
  stretch.dispatchEvent(new Event("change", { bubbles: true }));
  await settle(1000);
  out.linear = [settings().stretch_mode, settings().stretch_ratio, settings().stretch_repeats,
    $("#weaveStretchAmountOutput").textContent, $("#weaveStretchRepeatsField").hidden,
    "wave_lean" in settings()];
  type("#weaveStretchAmount", "-1");
  await settle(1000);
  out.shrinking = [settings().stretch_ratio, $("#weaveStretchAmountOutput").textContent];
  stretch.value = "cyclic";
  stretch.dispatchEvent(new Event("change", { bubbles: true }));
  await settle(1000);
  type("#weaveStretchRepeats", "4");
  await settle(1000);
  out.cyclic = [settings().stretch_mode, settings().stretch_ratio, settings().stretch_repeats,
    $("#weaveStretchAmountOutput").textContent, $("#weaveStretchRepeatsField").hidden];
  stretch.value = "off";
  stretch.dispatchEvent(new Event("change", { bubbles: true }));
  await settle(1000);
  out.off = [Object.keys(settings()).filter((key) => key.startsWith("stretch")),
    page.weaveSettingsSnapshot().schema];
"""
    )
    assert out["plain"] == []
    assert out["lean"] == [0.4, "40%", "clayline.weave-settings.v4"]
    assert out["afterShape"] == 0.4
    assert out["linear"] == [
        "linear",
        2,
        1,
        "last wave 2.0\N{MULTIPLICATION SIGN} the first",
        True,
        False,
    ]
    assert out["shrinking"] == [0.5, "first wave 2.0\N{MULTIPLICATION SIGN} the last"]
    assert out["cyclic"] == [
        "cyclic",
        2,
        4,
        "widest 2.0\N{MULTIPLICATION SIGN} the narrowest",
        False,
    ]
    assert out["off"] == [[], "clayline.weave-settings.v1"]


def test_reverse_wave_turns_lean_round() -> None:
    out = run_page(
        r"""
  click('[data-wave-preset="sawtooth"]');
  await settle(1000);
  type("#weaveWaveLean", "0.5");
  await settle(1000);
  click('[data-wave-action="reverse"]');
  await settle(1500);
  out.lean = [Number($("#weaveWaveLean").value), page.patternObject().settings.wave_lean];
  out.readout = $("#weaveWaveLeanOutput").textContent;
  out.details = page.settingRowText("wave_lean", page.patternObject().settings.wave_lean);
"""
    )
    assert out["lean"] == [-0.5, -0.5]
    assert out["readout"] == "-50%"
    assert out["details"] == "Wave skew · -50%"


def test_each_weave_keeps_its_own_through_tabs_undo_and_a_restored_job() -> None:
    out = run_page(
        r"""
  const tab = async (index) => { click(`[data-weave-tab="${index - 1}"]`); await settle(1000); };
  const now = () => [Number($("#weaveWaveLean").value), $("#weaveStretchMode").value,
    Number($("#weaveStretchAmount").value)];
  click('[data-wave-preset="sine"]');
  await settle(1000);
  type("#weaveWaveLean", "0.3");
  await settle(1000);
  click("#weaveAddWeave");
  await settle(1000);
  click('[data-wave-preset="triangle"]');
  await settle(1000);
  const stretch = $("#weaveStretchMode");
  stretch.value = "log";
  stretch.dispatchEvent(new Event("change", { bubbles: true }));
  await settle(1000);
  type("#weaveStretchAmount", "2");
  await settle(1000);
  out.two = now();
  await tab(1);
  out.one = now();
  const pattern = page.patternObject();
  out.pattern = [pattern.settings.wave_lean, pattern.settings.stretch_mode ?? null,
    pattern.extra_weaves[0].settings.stretch_mode, pattern.extra_weaves[0].settings.stretch_ratio,
    pattern.extra_weaves[0].settings.wave_lean ?? null];
  await tab(2);
  out.backOnTwo = now();
  const saved = page.weaveSettingsSnapshot();
  type("#weaveStretchAmount", "0.5");
  await settle(1000);
  weaveMode.undo();
  await settle(1000);
  out.undone = [now(), page.patternObject().extra_weaves[0].settings.stretch_ratio];
  stretch.value = "off";
  stretch.dispatchEvent(new Event("change", { bubbles: true }));
  await settle(1000);
  page.applyWeaveSettings(saved);
  await settle(1000);
  out.restored = [page.patternObject().settings.wave_lean,
    page.patternObject().extra_weaves[0].settings.stretch_ratio];
"""
    )
    assert out["two"] == [0, "log", 2]
    assert out["one"] == [0.3, "off", 1]
    assert out["pattern"] == [0.3, None, "log", 3, None]
    assert out["backOnTwo"] == [0, "log", 2]
    assert out["undone"] == [[0, "log", 2], 3]
    assert out["restored"] == [0.3, 3]


def test_a_loaded_pattern_sets_the_controls() -> None:
    pattern = Pattern(
        wave=preset_pattern("triangle").wave,
        settings=WeaveSettings(
            amplitude=1.5, wave_lean=-0.25, stretch_mode="linear", stretch_ratio=0.4
        ),
        extra_weaves=(
            ExtraWeave(
                wave=preset_pattern("sine").wave,
                amplitude=0.5,
                stretch_mode="cyclic",
                stretch_ratio=3.0,
                stretch_repeats=5,
            ),
        ),
    )
    out = run_page(
        f"""
  const now = () => [Number($("#weaveWaveLean").value), $("#weaveStretchMode").value,
    Number($("#weaveStretchAmount").value), Number($("#weaveStretchRepeats").value)];
  const input = $("#weavePatternFile");
  input.files = [new File([{json.dumps(pattern_to_json(pattern))}], "s.clayline-weave.json")];
  input.dispatchEvent(new Event("change", {{ bubbles: true }}));
  await settle(1000);
  out.one = now();
  out.sent = page.patternObject();
  click('[data-weave-tab="1"]');
  await settle(1000);
  out.two = now();
"""
    )
    assert out["one"] == [-0.25, "linear", -1.5, 1]
    assert out["two"] == [0, "cyclic", 2, 5]
    sent = out["sent"]
    assert sent["settings"]["wave_lean"] == -0.25
    assert sent["settings"]["stretch_ratio"] == 0.4
    assert sent["extra_weaves"][0]["settings"]["stretch_repeats"] == 5


def test_weave_ones_shrinking_stretch_survives_a_cyclic_weave_on_another_tab() -> None:
    out = run_page(
        r"""
  const stretch = $("#weaveStretchMode");
  const choose = async (mode) => {
    stretch.value = mode;
    stretch.dispatchEvent(new Event("change", { bubbles: true }));
    await settle(1000);
  };
  click('[data-wave-preset="sine"]');
  await settle(1000);
  await choose("linear");
  type("#weaveStretchAmount", "-1.5");
  await settle(1000);
  click("#weaveAddWeave");
  await settle(1000);
  click('[data-wave-preset="triangle"]');
  await settle(1000);
  await choose("cyclic");
  click('[data-weave-tab="1"]');
  await settle(1000);
  click('[data-weave-tab="0"]');
  await settle(1000);
  out.one = [page.patternObject().settings.stretch_ratio, Number($("#weaveStretchAmount").value),
    $("#weaveStretchAmount").min];
"""
    )
    assert out["one"] == [0.4, -1.5, "-3"]


def test_the_editor_draws_the_wave_leaning_with_each_point_on_the_line() -> None:
    out = run_page(
        r"""
  click('[data-wave-preset="sine"]');
  await settle(1000);
  type("#weaveWaveLean", "0.6");
  await settle(1000);
  const points = page.S.wave.map((point) => ({ u: point.u, value: point.value }));
  const drawn = page.waveEditorSamples(null);
  out.lineMatches = drawn.every(([across, value]) => Math.abs(
    value - page.waveCurveValues(page.S.wave, 0, [page.curvePlace(across)])[0]) < 1e-12);
  out.points = points.map((point) => {
    const across = page.editorPlace(point.u);
    const onLine = drawn.find(([at]) => Math.abs(at - across) < 1e-12);
    return [Math.abs(page.curvePlace(across) - point.u) < 1e-12,
      onLine ? Math.abs(onLine[1] - point.value) < 1e-9 : false];
  });
  out.moved = points.some((point) => Math.abs(page.editorPlace(point.u) - point.u) > 0.01);
  type("#weaveWaveLean", "0");
  await settle(1000);
  out.upright = page.S.wave.every((point) => page.editorPlace(point.u) === point.u);
  out.row = page.settingRowText("stretch_mode", "log");
"""
    )
    assert out["lineMatches"] is True
    assert all(all(pair) for pair in out["points"])
    assert out["moved"] is True
    assert out["upright"] is True
    assert out["row"] == "Stretch \N{MIDDLE DOT} Logarithmic"


def test_a_texture_clears_lean_and_keeps_another_weaves_stretch() -> None:
    out = run_page(
        r"""
  const stretch = $("#weaveStretchMode");
  click('[data-wave-preset="sine"]');
  await settle(1000);
  type("#weaveWaveLean", "0.5");
  await settle(1000);
  click('[data-texture-preset="dripper-rib"]');
  await settle(1000);
  out.one = [Number($("#weaveWaveLean").value), page.patternObject().settings.wave_lean ?? null];
  click("#weaveAddWeave");
  await settle(1000);
  click('[data-wave-preset="triangle"]');
  await settle(1000);
  type("#weaveWaveLean", "-0.4");
  await settle(1000);
  stretch.value = "linear";
  stretch.dispatchEvent(new Event("change", { bubbles: true }));
  await settle(1000);
  click('[data-texture-preset="dripper-rib"]');
  await settle(1000);
  const two = page.patternObject().extra_weaves[0].settings;
  out.two = [Number($("#weaveWaveLean").value), two.wave_lean ?? null, two.stretch_mode ?? null];
"""
    )
    assert out["one"] == [0, None]
    assert out["two"] == [0, None, "linear"]
