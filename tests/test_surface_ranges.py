"""Print-size controls in the shared Weaves and Images editor."""

from __future__ import annotations

import pytest
from weave_page_rig import STATIC, html_tree, run_page


def test_wall_spacing_scales_both_components_and_keeps_the_ridge_angle() -> None:
    result = run_page(
        (STATIC / "surface-ranges.js").read_text(encoding="utf-8")
        + """
        const {wallPitch, resizePitch} = window.claylineSurfaceRanges;
        const api = window.claylineWeaveMode.surface;
        weaveMode.activate();
        const layer = 1.5;
        const fold = {space: 1100, shift: 0.03, turn: 0};
        out.was = wallPitch(fold, layer);
        out.cancelled = wallPitch({space: 15, shift: 0.1, turn: 90}, layer);
        out.jobs = [];
        for (const w of [fold, {...fold, shift: -0.03}, {space: 24, shift: 0.03, turn: 33}]) {
          api.edit([{fields: {shape: "triangle", rotate_deg: w.turn, stretch_mode: "cyclic",
            stretch_ratio: 2.7, stretch_repeats: 4, wave_lean: 0.57}}]);
          const pitch = wallPitch(w, layer);
          for (const spacing of [1, 50, 160, 1100]) {
            api.edit([{fields: resizePitch(w, pitch, spacing)}]);
            const {wavelength, twist, rotate_deg, stretch_mode} = page.patternObject().settings;
            const read = wallPitch({space: wavelength, shift: twist, turn: rotate_deg}, layer);
            out.jobs.push([read, spacing, twist * wavelength, w.shift * w.space, stretch_mode]);
          }
        }
        """,
        studio_controls=True,
    )
    assert result["was"] == pytest.approx(49.94842699)
    assert result["cancelled"] is None
    for read, spacing, slope, original, mode in result["jobs"]:
        assert read == pytest.approx(spacing)
        assert slope == pytest.approx(original)
        assert mode == "cyclic"


def test_slider_reach_is_separate_from_typed_limits() -> None:
    result = run_page(
        (STATIC / "surface-ranges.js").read_text(encoding="utf-8")
        + """
        const {spacing, range, read, sync} = window.claylineSurfaceRanges;
        const wall = spacing({wide: 914.4, tall: 609.6}, true);
        out.form = spacing({wide: 557.6, tall: 246}, false);
        out.tall = spacing({wide: 160, tall: 650}, false);
        const layer = {space: 24, depth: 2.65, repeats: 8, offset_height_mm: 0, lean: 0};
        out.controls = range(layer, "Spacing", "space", 0.1, wall, 0.5, "mm")
          + range(layer, "Depth", "depth", 0, 160, 0.05, "mm")
          + range(layer, "Copies across", "repeats", 1, 183, 1)
          + range(layer, "Up", "offset_height_mm", -300, 300, 0.5, "mm")
          + range(layer, "Wave skew", "lean", -100, 100, 1, "%", 100);
        const slider = document.createElement("input");
        slider.style.setProperty = (key, value) => { slider.style[key] = value; };
        slider.type = "range";
        slider.min = 0.1;
        slider.max = wall;
        slider.step = "any";
        slider.dataset.curved = "1";
        slider.dataset.nudge = "0.5";
        slider.dataset.unit = "mm";
        out.roundTrip = [0.1, 12, 48, 175.5, wall, 1234.5].map(value => {
          sync(slider, value);
          return read(slider);
        });
        sync(slider, 48);
        out.travel = Number(slider.value) / Number(slider.max);
        """
    )
    assert result["form"] >= 557.6
    assert result["tall"] >= 650
    assert result["roundTrip"] == [0.1, 12, 48, 175.5, 1100, 1234.5]
    assert result["travel"] > 0.15  # Fine spacings still have room on the track.

    controls = {}

    def collect(node: list) -> None:
        name, attrs, children = node
        if name == "input":
            controls[attrs["id"]] = attrs
        for child in children:
            if isinstance(child, list):
                collect(child)

    collect(html_tree(result["controls"]))
    assert controls["sl-space"]["max"] == "1100"
    assert controls["num-space"]["min"] == "0.1"
    assert "max" not in controls["num-space"]
    assert "max" not in controls["num-depth"]
    assert "max" not in controls["num-offset_height_mm"]
    assert "min" not in controls["num-offset_height_mm"]
    assert controls["num-repeats"]["max"] == "4096"
    assert controls["sl-repeats"]["step"] == controls["num-repeats"]["step"] == "1"
    assert controls["num-lean"]["max"] == "100"
    assert controls["num-lean"]["min"] == "-100"


def test_wide_and_fine_values_survive_the_backing_controls_and_history() -> None:
    result = run_page(
        """
        weaveMode.activate();
        const api = weaveMode.surface;
        api.edit([{fields: {shape: "sine", wavelength: 1234.5, amplitude: 21.35,
          twist: 0.005, twirl_mode: "cyclic", twirl_amount: 0.004,
          stretch_mode: "linear", stretch_ratio: 1.03,
          swell_mode: "linear", swell_amount: 0.125}}]);
        out.first = page.patternObject().settings;
        api.add();
        api.edit([{fields: {shape: "triangle", amplitude: 36.25, wavelength: 3.25,
          stretch_mode: "linear", stretch_ratio: 0.92}}]);
        api.select(0);
        out.back = page.patternObject().settings;
        api.select(1);
        out.extra = page.patternObject().extra_weaves[0].settings;
        api.images.choose("01-slipstream", true);
        api.images.edit({amplitude: 26.5, repeats: 251, repeat_size_mode: "manual"});
        out.image = page.patternObject().images[0];
        weaveMode.undo(); await settle(300);
        weaveMode.redo(); await settle(300);
        out.redone = page.patternObject();
        api.select(0);
        api.autoSpacing();
        out.auto = page.patternObject().settings;
        """,
        studio_controls=True,
    )
    first = result["first"]
    assert first["wavelength"] == 1234.5
    assert first["amplitude"] == 21.35
    assert first["twist"] == 0.005
    assert first["twirl_amount"] == 0.004
    assert first["stretch_ratio"] == pytest.approx(1.03)
    assert first["swell_amount"] == 0.125
    assert result["back"] == result["redone"]["settings"] == first
    assert result["extra"]["wavelength"] == 3.25
    assert result["extra"]["amplitude"] == 36.25
    assert result["extra"]["stretch_ratio"] == pytest.approx(0.92)
    assert result["image"]["repeats"] == 251
    assert result["image"]["amplitude"] == 26.5
    assert result["redone"]["images"] == [result["image"]]
    assert result["auto"] == first | {"wavelength": 17.5, "wavelength_follows_nozzle": True}


def test_a_pause_in_a_wall_spacing_drag_does_not_split_undo(tmp_path, monkeypatch) -> None:
    from test_tessellations_page import _run
    from test_tessellations_same_pattern import WALL_PAGE

    monkeypatch.setenv("HOME", str(tmp_path))
    result = _run(
        """
        window.claylineWallStudio = {};
        const api = window.claylineWeaveMode.surface;
        click("#tessellationsModeButton");
        await settle(1000);
        """
        + WALL_PAGE
        + """
        const spacing = () => page.patternObject().settings.wavelength;
        let adjusting = false;
        window.claylineSurfaceEditor = { isAdjusting: () => adjusting };
        api.edit([{fields: {shape: "sine", wavelength: 48}}]);
        wall.surface.commit();
        await settle(1000);
        const first = wall.state().steps[0];
        adjusting = true;
        api.edit([{fields: {wavelength: 80}}], true);
        wall.meshSettled();
        await settle(1000);
        out.during = wall.state().steps[0] - first;
        api.edit([{fields: {wavelength: 160}}], false);
        wall.surface.commit();
        adjusting = false;
        await settle(1000);
        out.after = [wall.state().steps[0] - first, spacing()];
        wall.undo();
        await settle(1000);
        out.undone = spacing();
        wall.redo();
        await settle(1000);
        out.redone = spacing();
        """,
        studio_controls=True,
    )
    assert result["during"] == 0
    assert result["after"] == [1, 160]
    assert result["undone"] == 48
    assert result["redone"] == 160
