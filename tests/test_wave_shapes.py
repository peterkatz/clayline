"""More wave shapes and the two noise buttons (requested 2026-12-10).

Square, Scallop, Steps and Double are points like the seven shapes before
them, kept twice: in the page's WAVE_PRESETS and in the engine's
preset_pattern.  These tests hold the two together point for point, keep the
seven older shapes exactly as they were, and check that Noise on a weave that
is already noise leaves it alone while New noise deals another.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from weave_page_rig import run_page

from clayline.wave import pattern_from_json, pattern_to_json, preset_pattern

FIXTURES = Path(__file__).parent / "fixtures" / "pattern"
OLD_SHAPES = ("flat", "sine", "triangle", "sawtooth", "rounded-square", "pulse")
NEW_SHAPES = ("square", "scallop", "steps", "double")
# Sine and Rounded are worked out in each language (Math.sin and Math.tanh
# against Python's math), so they may part in the last bit; every other shape
# is written out as the same decimals in both files and must agree exactly.
COMPUTED = {"sine", "rounded-square"}


@pytest.mark.parametrize("name", NEW_SHAPES)
def test_new_shape_is_a_preset_that_round_trips(name: str) -> None:
    pattern = preset_pattern(name)
    assert pattern.name == name
    assert pattern.seed is None
    values = [point.value for point in pattern.wave]
    assert max(values) == 1.0
    assert min(values) == -1.0
    assert pattern_to_json(pattern_from_json(pattern_to_json(pattern))) == pattern_to_json(pattern)


@pytest.mark.parametrize("name", OLD_SHAPES)
def test_older_shapes_keep_their_points(name: str) -> None:
    fixture = (FIXTURES / f"{name}.pattern.json").read_text(encoding="utf-8").strip()
    assert pattern_to_json(preset_pattern(name)) == fixture


def test_page_and_engine_draw_every_shape_point_for_point() -> None:
    names = (*OLD_SHAPES, *NEW_SHAPES)
    script = f"""
  out.shapes = {{}};
  for (const name of {list(names)!r}) {{
    click(`[data-wave-preset="${{name}}"]`);
    await settle(1000);
    out.shapes[name] = {{
      wave: page.patternObject().wave,
      lit: $(`[data-wave-preset="${{name}}"]`).classList.contains("is-active"),
    }};
  }}
"""
    out = run_page(script)
    for name in names:
        page = out["shapes"][name]
        engine = preset_pattern(name).wave
        assert page["lit"], name
        assert len(page["wave"]) == len(engine), name
        for drawn, kept in zip(page["wave"], engine, strict=True):
            assert drawn["u"] == kept.u, name
            if name in COMPUTED:
                assert abs(drawn["value"] - kept.value) <= 1e-15, name
            else:
                assert drawn["value"] == kept.value, name


def test_new_shape_buttons_sit_after_pulse_and_before_noise() -> None:
    html = (
        Path(__file__).resolve().parents[1] / "src" / "clayline" / "webui" / "static" / "index.html"
    ).read_text(encoding="utf-8")
    order = [html.index(f'data-wave-preset="{name}"') for name in ("pulse", *NEW_SHAPES, "noise")]
    assert order == sorted(order)
    assert 'title="A random wave. New noise deals another."' in html


def test_noise_keeps_a_noise_wave_and_new_noise_deals_another() -> None:
    out = run_page(
        r"""
  const noiseAsks = () => requests.filter((r) => r.url.includes("/api/weave/pattern")
    && String(r.body || "").includes('"noise"')).length;
  click('[data-wave-preset="noise"]');
  await settle(1000);
  const first = JSON.stringify(page.patternObject().wave);
  out.firstName = page.patternObject().name;
  out.asksAfterFirst = noiseAsks();
  click('[data-wave-preset="noise"]');
  await settle(1000);
  out.asksAfterSecond = noiseAsks();
  out.keptSame = JSON.stringify(page.patternObject().wave) === first;
  click("#weaveNoiseRegenerate");
  await settle(1000);
  out.asksAfterNew = noiseAsks();
  out.newDiffers = JSON.stringify(page.patternObject().wave) !== first;
  out.newName = page.patternObject().name;
  // From another shape, Noise chooses the noise wave again.
  click('[data-wave-preset="sine"]');
  await settle(1000);
  click('[data-wave-preset="noise"]');
  await settle(1000);
  out.asksFromSine = noiseAsks();
  out.backToNoise = page.patternObject().name;
"""
    )
    assert out["firstName"] == "noise"
    assert out["asksAfterFirst"] == 1
    assert out["asksAfterSecond"] == 1
    assert out["keptSame"] is True
    assert out["asksAfterNew"] == 2
    assert out["newDiffers"] is True
    assert out["newName"] == "noise"
    assert out["asksFromSine"] == 3
    assert out["backToNoise"] == "noise"
