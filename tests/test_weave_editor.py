"""Regression coverage for the alternate controls and tile repeat decisions."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

import numpy as np
import pytest
from weave_page_rig import run_page

from clayline import same_pattern
from clayline.wall_pattern import _shaped_term_phase, _swing_terms
from clayline.wave import pattern_to_json, preset_pattern
from clayline.weave_models import WeaveSettings
from clayline.webui.tessellations_work import Tessellations


def test_surface_controls_use_the_same_history_and_document() -> None:
    result = run_page(
        """
  const editor = weaveMode.surface;
  const chosen = () => editor.patterns().entries.map(e => e.settings);
  editor.edit([{fields: {shape:"scallop", amplitude:2.65, wavelength:19,
      twirl_mode:"cyclic", twirl_amount:.07, hold_wave_count:true}}]);
  out.initial = chosen();
  editor.edit([{fields:{amplitude:2.1}}], true);
  editor.edit([{fields:{amplitude:3.2}}], true);
  editor.edit([{fields:{amplitude:3.15}}]);
  out.moved = chosen();
  weaveMode.undo();
  await settle(1000);
  out.undo = chosen();
  weaveMode.redo();
  await settle(1000);
  out.redo = chosen();
  editor.add();
  editor.edit([{fields:{shape:"triangle",amplitude:2.55,stretch_mode:"cyclic",
              stretch_ratio:2.7,stretch_repeats:4,wave_lean:.57}}]);
  editor.edit([{index:0, fields:{wave_on:false}}]);
  out.both = chosen();
  out.focus = editor.patterns().index;
  editor.select(0);
  out.classic = [$("#weaveAmplitude").value, $("#weaveUseWeave").checked];
  out.roundTrip = page.validWeaveSettings(page.weaveSettingsSnapshot());
""",
        studio_controls=True,
    )
    assert result["initial"][0]["amplitude"] == 2.65
    assert result["initial"][0]["twirl_amount"] == 0.07
    assert result["moved"][0]["amplitude"] == 3.15
    assert result["undo"] == result["initial"]
    assert result["redo"] == result["moved"]
    assert result["focus"] == 1
    assert result["classic"] == ["3.15", False]
    assert result["both"][1]["stretch_ratio"] == 2.7
    assert result["both"][1]["wave_lean"] == 0.57
    assert result["both"][0] == {**result["moved"][0], "wave_on": False}
    assert result["roundTrip"]


@pytest.mark.parametrize("mode", ["linear", "log", "cyclic"])
def test_turned_stretch_never_promises_a_false_repeat(mode: str) -> None:
    settings = WeaveSettings(
        amplitude=2.0,
        wavelength=12.0,
        twist=0.0,
        rotate_deg=37.0,
        stretch_mode=mode,
        stretch_ratio=2.0,
    )
    pattern = replace(preset_pattern("sine"), settings=settings)
    request = {
        "blank": {"height_mm": 120},
        "job": {
            "wall_width_mm": 120,
            "columns": 2,
            "rows": 2,
            "design": "flat",
            "joint_mm": 0,
            "shrinkage_percent": 0,
            "coil_mm": 5,
            "layer_mm": 1.5,
            "weave_lays": ["same"],
        },
        "pattern": json.loads(pattern_to_json(pattern)),
    }
    answer = Tessellations().plan(request)
    assert answer["ok"], answer["problems"]
    term = answer["lay"]["weaves"][0]
    assert term["choice"] == "same"
    assert term["refused"] == same_pattern.STRETCHED_WEAVE
    assert not term["moved"]
    assert all(group["count"] == 1 for group in answer["lay"]["groups"])


@pytest.mark.parametrize("angle", [0, 90, -90, 180])
@pytest.mark.parametrize("mode", ["linear", "log", "cyclic"])
def test_stretch_still_repeats_on_compatible_square_tiles(angle: int, mode: str) -> None:
    steps = same_pattern.Lattice(60.0, 0.0, 60.0)
    settings = WeaveSettings(
        amplitude=2.0,
        wavelength=12.0,
        rotate_deg=angle,
        twist=0.0,
        stretch_mode=mode,
        stretch_ratio=2.0,
    )
    pattern = replace(preset_pattern("sine"), settings=settings)
    result = same_pattern.nudge(pattern, steps, 1.5, weaves=("same",))
    assert result.pattern.settings.wall_cell
    assert result.weaves[0].same
    (term,) = [t for t in _swing_terms(result.pattern, 60, 60, 1.5) if t.kind == "weaves"]
    y, x = np.mgrid[0:60:13j, 0:60:9j]
    start = _shaped_term_phase(term, y, x)
    for dy, dx in ((60, 0), (0, 60)):
        shift = _shaped_term_phase(term, y + dy, x + dx) - start
        assert np.allclose(shift, np.round(shift), atol=1e-8, rtol=0)


@pytest.mark.parametrize(
    ("mode", "axis", "repeats", "refusal"),
    [
        ("linear", "round", 1, same_pattern.FADING_WEAVE),
        ("log", "up", 1, same_pattern.FADING_WEAVE),
        ("cyclic", "round", 1, None),
        ("cyclic", "up", 1, same_pattern.SHIFTED_SWELL),
        ("cyclic", "up", 2, None),
    ],
)
def test_offset_rows_respect_the_depth_envelope(
    mode: str, axis: str, repeats: int, refusal: str | None
) -> None:
    options: dict[str, Any] = dict(swell_mode=mode, swell_axis=axis, swell_repeats=repeats)
    settings = WeaveSettings(amplitude=2.0, wavelength=12.0, swell_amount=0.7, **options)
    pattern = replace(preset_pattern("sine"), settings=settings)
    steps = same_pattern.Lattice(60.0, 30.0, 60.0)
    result = same_pattern.nudge(pattern, steps, 1.5, weaves=("same",))
    assert result.weaves[0].refusal == refusal
    assert result.pattern.settings.wall_cell == (refusal is None)
    unchanged = same_pattern.nudge(pattern, steps, 1.5, weaves=("across",))
    assert unchanged.pattern == pattern
    assert same_pattern.weave_words(unchanged.weaves[0], "across", False)[2] is None


def test_surface_curve_edit_uses_live_points_and_one_step_per_gesture() -> None:
    result = run_page(
        """
  const editor = weaveMode.surface;
  const wave = () => editor.patterns().entries.map(e => e.wave);
  editor.edit([{fields:{shape:"scallop",amplitude:2.65,wavelength:19}}]);
  editor.add();
  editor.edit([{fields:{shape:"triangle",amplitude:1.5,wave_lean:0}}]);
  const canvas = document.createElement("canvas");
  canvas.width = 640;
  canvas.height = 250;
  const curve = editor.bindWave(canvas);
  const point = (type, u, value, button=0) => canvas.dispatchEvent(new PointerEvent(type,{
    pointerId:1,button,clientX:24+592*u,clientY:125-106*value,
  }));
  out.before = wave();
  point("pointerdown", .5, 0);
  for (const u of [.52, .54, .56, .6]) point("pointermove", u, -.25);
  point("pointerup", .6, -.25);
  out.after = wave();
  weaveMode.undo();
  await settle(1000);
  out.undone = wave();
  weaveMode.redo();
  await settle(1000);
  out.redone = wave();
  editor.select(1);
  point("pointerdown", .6, .9);
  point("pointerup", .6, .9);
  out.added = wave();
  canvas.dispatchEvent(new KeyboardEvent("keydown", {key:"ArrowDown"}));
  out.nudged = curve.selection().point.value;
  canvas.dispatchEvent(new KeyboardEvent("keydown", {key:"Backspace"}));
  out.deleted = wave();
  point("pointerdown", .42, .6, 2);
  point("contextmenu", .42, .6, 2);
  out.noNewPoint = wave();
  point("contextmenu", .6, -.25, 2);
  out.context = wave();
  out.valid = page.validWeaveSettings(page.weaveSettingsSnapshot());
  await editor.transform("invert");
  out.flipped = wave();
  await editor.transform("reverse");
  out.reversed = wave();
""",
        studio_controls=True,
    )
    assert result["before"][0] == result["after"][0]
    assert result["after"][1][2] == {"u": 0.6, "value": -0.25}
    assert result["undone"] == result["before"]
    assert result["redone"] == result["after"]
    assert len({p["u"] for p in result["added"][1]}) == 5
    assert result["nudged"] == pytest.approx(0.85)
    assert result["deleted"] == result["noNewPoint"] == result["after"]
    assert len(result["context"][1]) == 3
    assert result["valid"]
    assert result["flipped"][1][1]["value"] == -1
    assert result["reversed"][1][1]["value"] == 1
    assert result["reversed"][0] == result["before"][0]
