"""Horizontal band spacing belongs to one rotated weave at a time."""

import json
from dataclasses import replace

import pytest

from clayline.wave import pattern_from_json, pattern_to_json, preset_pattern
from clayline.weave_models import ExtraWeave, Pattern, WeaveSettings


def test_band_spacing_round_trips_per_weave_and_leaves_the_original_design_intact():
    first = WeaveSettings(rotate_deg=-90, rotate_design=True)
    pulse = ExtraWeave(
        wave=preset_pattern("pulse").wave,
        wavelength=7,
        twist=0.105,
        rotate_deg=63,
        rotate_design=True,
        stretch_mode="linear",
        stretch_ratio=2.19,
    )
    original = Pattern(settings=first, extra_weaves=(pulse, ExtraWeave()))
    old = pattern_to_json(original)
    assert "band_spacing_mm" not in old
    assert pattern_to_json(pattern_from_json(old)) == old

    bands = replace(
        original,
        settings=replace(first, band_spacing_mm=0.1),
        extra_weaves=(replace(pulse, band_spacing_mm=14), ExtraWeave()),
    )
    text = pattern_to_json(bands)
    restored = pattern_from_json(text)
    assert restored == bands
    assert pattern_to_json(restored) == text
    assert [v.settings.band_spacing_mm for v in restored.weave_views()] == [0.1, 14.0, None]

    payload = json.loads(text)
    assert payload["settings"].pop("band_spacing_mm") == 0.1
    assert payload["extra_weaves"][0]["settings"].pop("band_spacing_mm") == 14.0
    assert payload == json.loads(old)


@pytest.mark.parametrize("weave", [WeaveSettings, ExtraWeave])
def test_band_spacing_requires_a_whole_design_rotation(weave):
    with pytest.raises(ValueError, match="band_spacing_mm"):
        weave(rotate_deg=90, band_spacing_mm=7)
    with pytest.raises(ValueError, match="band_spacing_mm"):
        weave(rotate_design=True, band_spacing_mm=7)


@pytest.mark.parametrize("value", [None, False, "14", 0, -1, 0.0999, float("inf"), float("nan")])
def test_invalid_band_spacing_is_rejected_on_read(value):
    payload = json.loads(pattern_to_json(Pattern(extra_weaves=(ExtraWeave(),))))
    payload["extra_weaves"][0]["settings"].update(
        rotate_design=True, rotate_deg=63, band_spacing_mm=value
    )
    with pytest.raises(ValueError, match="band_spacing_mm"):
        pattern_from_json(json.dumps(payload))
