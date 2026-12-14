"""The studio borrows the fitted Edge Boost depth without loading its pattern."""

from copy import deepcopy

from weave_page_rig import STATIC, run_page

from clayline.textures import load_texture_preset


def test_follow_the_form_offers_edge_boost_only_for_weaves() -> None:
    studio = (STATIC / "weave-studio.js").read_text(encoding="utf-8")
    assert "Textures from prints" not in studio
    assert "panel:textures" not in studio
    # Render just the shared panel, using the real catalogue and document.
    start = studio.index("  function followPanel(")
    end = studio.index("\n  }", start) + len("\n  }")
    result = run_page(
        studio[start:end]
        + """
        const api = weaveMode.surface;
        const range = () => "", button = action => "[" + action + "]";
        let images = false;
        out.weave = followPanel();
        images = true;
        out.image = followPanel();
        images = false;
        page.S.textures.clear();
        out.unavailable = followPanel();
        """
    )
    assert "[edgeBoost]" in result["weave"]
    for panel in ("image", "unavailable"):
        assert "[edgeBoost]" not in result[panel]
        assert "[evenDepth]" in result[panel]


def test_edge_boost_changes_only_the_selected_weaves_depth_in_one_undo_step() -> None:
    result = run_page(
        """
        weaveMode.activate();
        const api = weaveMode.surface;
        const pattern = () => JSON.parse(page.weaveSettingsSnapshot().pattern_json);
        api.edit([{fields: {
          shape: "triangle", amplitude: 2.75, wavelength: 30, twist: 0.125, flow_lobes: 1.45,
          wave_sharp: 0.15, layer_skip_enabled: true, layer_skip_on: 3, layer_skip_off: 2,
          fade_in_layers: 2, hold_wave_count: true,
        }}]);
        await api.flowPreset("ridge-boost");
        type("#weaveBottomLayers", 4);
        api.add();
        api.edit([{fields: {
          shape: "scallop", amplitude: 1.8, wavelength: 17.5, twist: 0.02,
          wave_lean: 0.12, flow_coves: 0.7, follow_lobes: 0.7, follow_coves: 1.2,
        }}]);
        await settle(500);
        for (const index of [1, 0]) {
          api.select(index);
          await settle(500);
          weaveMode.commitPending();
          const before = pattern(), at = weaveMode.historyState().index;
          api.edit([{index, fields: api.edgeBoost()}]);
          await settle(500);
          const after = pattern(), steps = weaveMode.historyState().index - at;
          weaveMode.undo();
          await settle(500);
          const undo = pattern();
          weaveMode.redo();
          await settle(500);
          out[index] = {before, after, undo, redo: pattern(), steps};
        }
        """,
        studio_controls=True,
    )
    fit = load_texture_preset("edge-boost").settings
    for index, edit in result.items():
        expected = deepcopy(edit["before"])
        selected = expected if index == "0" else expected["extra_weaves"][0]
        selected["settings"].update(follow_lobes=fit.follow_lobes, follow_coves=fit.follow_coves)
        assert edit["steps"] == 1
        assert edit["undo"] == edit["before"]
        assert edit["after"] == edit["redo"] == expected
