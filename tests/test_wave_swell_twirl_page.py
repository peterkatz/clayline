"""Swell and Twirl on the studio page (requested 2026-12-10).

Swell is the second row of Changing waves: a choice, which way it runs,
Amount and, for Cyclic alone, Repeats.  Its four numbers ride in the pattern
together or not at all, are each weave's own through tabs, Undo and a loaded
pattern, and ask the settings version 0.25.4 refuses.  Round a closed layer
Linear and Logarithmic are greyed, with a line saying why.  Twirl is the
third row, its Amount in the cycles Twist reads.
"""

from __future__ import annotations

import json
from pathlib import Path

from weave_page_rig import run_page

from clayline.wave import pattern_to_json, preset_pattern
from clayline.weave_models import ExtraWeave, Pattern, WeaveSettings

INDEX = Path(__file__).resolve().parents[1] / "src" / "clayline" / "webui" / "static" / "index.html"
SWELL_HINT = "Swell makes the waves deeper and shallower along the wall."
SEAM_HINT = "Round a closed layer only Cyclic closes at the seam."


def test_swell_is_the_second_row_of_changing_waves_in_plain_words() -> None:
    html = INDEX.read_text(encoding="utf-8")
    fold = html.index('id="weaveChangingWaves"')
    stretch = html.index('id="weaveStretchRow"')
    swell = html.index('id="weaveSwellRow"')
    end = html.index("</details>", fold)
    assert fold < stretch < swell < end
    assert html.count(SWELL_HINT) == 1
    segment = html[swell:end].lower()
    for word in ("phase", "parameter", "interpolation", "engine", "amplitude factor"):
        assert word not in segment


def test_swell_is_written_only_when_set_and_reads_where_it_is_shallowest() -> None:
    out = run_page(
        r"""
  const settings = () => page.patternObject().settings;
  const choose = async (selector, value) => {
    const control = $(selector);
    control.value = value;
    control.dispatchEvent(new Event("change", { bubbles: true }));
    await settle(1000);
  };
  click('[data-wave-preset="sine"]');
  await settle(1000);
  out.plain = Object.keys(settings()).filter((key) => key.startsWith("swell"));
  out.offRow = [$("#weaveSwellAxis").disabled, $("#weaveSwellAmount").disabled,
    $("#weaveSwellHint").textContent];
  await choose("#weaveSwellMode", "linear");
  out.linear = [settings().swell_mode, settings().swell_axis, settings().swell_amount,
    settings().swell_repeats, $("#weaveSwellAmountOutput").textContent,
    $("#weaveSwellRepeatsField").hidden, page.weaveSettingsSnapshot().schema];
  type("#weaveSwellAmount", "-0.25");
  await settle(1000);
  out.reversed = [settings().swell_amount, $("#weaveSwellAmountOutput").textContent];
  await choose("#weaveSwellAxis", "round");
  const option = (value) => [...$("#weaveSwellMode").options].find((item) => item.value === value);
  out.round = [settings().swell_axis, option("linear").disabled, option("log").disabled,
    option("cyclic").disabled, $("#weaveSwellHint").textContent,
    $("#weaveSwellAmountOutput").textContent];
  await choose("#weaveSwellMode", "cyclic");
  type("#weaveSwellRepeats", "3");
  await settle(1000);
  out.cyclic = [settings().swell_mode, settings().swell_repeats,
    $("#weaveSwellRepeatsField").hidden, $("#weaveSwellAmountOutput").textContent];
  out.row = page.settingRowText("swell_mode", "cyclic");
  out.runs = page.settingRowText("swell_axis", "round");
  await choose("#weaveSwellAxis", "up");
  out.upAgain = [option("linear").disabled, $("#weaveSwellHint").textContent];
  await choose("#weaveSwellMode", "off");
  out.off = [Object.keys(settings()).filter((key) => key.startsWith("swell")),
    page.weaveSettingsSnapshot().schema];
"""
    )
    assert out["plain"] == []
    assert out["offRow"] == [True, True, SWELL_HINT]
    assert out["linear"] == [
        "linear",
        "up",
        0.6,
        1,
        "shallowest at the top, 40% of full",
        True,
        "clayline.weave-settings.v4",
    ]
    assert out["reversed"] == [-0.25, "shallowest at the bottom, 75% of full"]
    assert out["round"] == ["round", True, True, False, SEAM_HINT, "shallowest 75% of full"]
    assert out["cyclic"] == ["cyclic", 3, False, "shallowest 75% of full"]
    assert out["row"] == "Swell \N{MIDDLE DOT} Cyclic"
    assert out["runs"] == "Swell runs \N{MIDDLE DOT} Round the layer"
    assert out["upAgain"] == [False, SWELL_HINT]
    assert out["off"] == [[], "clayline.weave-settings.v1"]


def test_each_weave_keeps_its_own_swell_through_tabs_and_undo() -> None:
    out = run_page(
        r"""
  const tab = async (index) => { click(`[data-weave-tab="${index - 1}"]`); await settle(1000); };
  const now = () => [$("#weaveSwellMode").value, $("#weaveSwellAxis").value,
    Number($("#weaveSwellAmount").value)];
  click('[data-wave-preset="sine"]');
  await settle(1000);
  click("#weaveAddWeave");
  await settle(1000);
  const mode = $("#weaveSwellMode");
  mode.value = "log";
  mode.dispatchEvent(new Event("change", { bubbles: true }));
  await settle(1000);
  type("#weaveSwellAmount", "0.5");
  await settle(1000);
  out.two = now();
  await tab(1);
  out.one = now();
  out.pattern = [page.patternObject().settings.swell_mode ?? null,
    page.patternObject().extra_weaves[0].settings.swell_mode,
    page.patternObject().extra_weaves[0].settings.swell_amount];
  await tab(2);
  out.backOnTwo = now();
  type("#weaveSwellAmount", "0.9");
  await settle(1000);
  weaveMode.undo();
  await settle(1000);
  out.undone = [now(), page.patternObject().extra_weaves[0].settings.swell_amount];
"""
    )
    assert out["two"] == ["log", "up", 0.5]
    assert out["one"] == ["off", "up", 0.6]
    assert out["pattern"] == [None, "log", 0.5]
    assert out["backOnTwo"] == ["log", "up", 0.5]
    assert out["undone"] == [["log", "up", 0.5], 0.5]


def test_a_loaded_pattern_sets_the_swell_controls() -> None:
    pattern = Pattern(
        wave=preset_pattern("triangle").wave,
        settings=WeaveSettings(
            amplitude=1.5,
            swell_mode="cyclic",
            swell_axis="round",
            swell_amount=-0.3,
            swell_repeats=4,
        ),
        extra_weaves=(
            ExtraWeave(
                wave=preset_pattern("sine").wave,
                amplitude=0.5,
                swell_mode="linear",
                swell_amount=0.8,
            ),
        ),
    )
    out = run_page(
        f"""
  const now = () => [$("#weaveSwellMode").value, $("#weaveSwellAxis").value,
    Number($("#weaveSwellAmount").value), Number($("#weaveSwellRepeats").value)];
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
    assert out["one"] == ["cyclic", "round", -0.3, 4]
    assert out["two"] == ["linear", "up", 0.8, 1]
    sent = out["sent"]["settings"]
    assert [sent[key] for key in ("swell_mode", "swell_axis", "swell_amount", "swell_repeats")] == [
        "cyclic",
        "round",
        -0.3,
        4,
    ]


TWIRL_HINT = "Twirl changes Twist from the bottom of the pot to the top."


def test_twirl_is_the_third_row_and_is_written_only_when_set() -> None:
    html = INDEX.read_text(encoding="utf-8")
    swell = html.index('id="weaveSwellRow"')
    twirl = html.index('id="weaveTwirlRow"')
    end = html.index("</details>", twirl)
    assert swell < twirl < end
    assert html.count(TWIRL_HINT) == 1
    for word in ("phase", "parameter", "interpolation", "engine"):
        assert word not in html[twirl:end].lower()
    out = run_page(
        r"""
  const settings = () => page.patternObject().settings;
  const choose = async (value) => {
    const control = $("#weaveTwirlMode");
    control.value = value;
    control.dispatchEvent(new Event("change", { bubbles: true }));
    await settle(1000);
  };
  click('[data-wave-preset="sine"]');
  await settle(1000);
  out.plain = Object.keys(settings()).filter((key) => key.startsWith("twirl"));
  out.offRow = [$("#weaveTwirlAmount").disabled, $("#weaveTwirlAmountOutput").textContent];
  await choose("linear");
  out.linear = [settings().twirl_mode, settings().twirl_amount, settings().twirl_repeats,
    $("#weaveTwirlAmountOutput").textContent, $("#weaveTwirlRepeatsField").hidden,
    page.weaveSettingsSnapshot().schema, $("#weaveTwistOutput").textContent];
  type("#weaveTwirlAmount", "-0.25");
  await settle(1000);
  out.back = [settings().twirl_amount, $("#weaveTwirlAmountOutput").textContent];
  await choose("cyclic");
  type("#weaveTwirlRepeats", "5");
  await settle(1000);
  out.cyclic = [settings().twirl_mode, settings().twirl_repeats,
    $("#weaveTwirlRepeatsField").hidden, page.settingRowText("twirl_mode", "cyclic")];
  click("#weaveAddWeave");
  await settle(1000);
  out.second = [$("#weaveTwirlMode").value, page.patternObject().settings.twirl_mode];
  click('[data-weave-tab="0"]');
  await settle(1000);
  out.first = $("#weaveTwirlMode").value;
  await choose("off");
  out.off = [Object.keys(settings()).filter((key) => key.startsWith("twirl")),
    page.weaveSettingsSnapshot().schema];
"""
    )
    assert out["plain"] == []
    assert out["offRow"] == [True, "off"]
    assert out["linear"][:6] == [
        "linear",
        0.1,
        1,
        "0.10 cycles \N{MIDDLE DOT} 36\N{DEGREE SIGN}",
        True,
        "clayline.weave-settings.v4",
    ]
    assert out["back"] == [-0.25, "-0.25 cycles \N{MIDDLE DOT} -90\N{DEGREE SIGN}"]
    assert out["cyclic"] == ["cyclic", 5, False, "Twirl \N{MIDDLE DOT} Cyclic"]
    assert out["second"] == ["off", "cyclic"]
    assert out["first"] == "cyclic"
    # Two weaves ask v2; neither twirls any more, so nothing asks v4.
    assert out["off"] == [[], "clayline.weave-settings.v2"]
