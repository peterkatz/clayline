"""Edit Images overlays the same pattern, history and artwork as Mesh Mode."""

from weave_page_rig import STATIC, run_page


def test_image_sliders_reach_a_full_wrap_and_printed_wall() -> None:
    result = run_page(
        (STATIC / "image-studio.js").read_text(encoding="utf-8")
        + """
        const slider = {};
        const panel = window.claylineImageStudio({
          api: {catalogue: () => []}, button: () => "", esc: String, infoRow: () => "",
          range(label, key, lo, hi) { slider[key] = hi; return ""; },
        }).panel;
        const image = {placement: "repeat", repeat_size_mode: "proportional",
          width_mm: 480, height_mm: 215,
          source_id: "51-hex-truchet", size: {width: 1, height: 1}, rotation_deg: 0};
        const cone = {wide: 557.6, tall: 246};
        const wall = {wide: 914.4, tall: 609.6};
        panel(image, null, cone);
        out.wrap = slider.pattern_size_mm;
        panel({...image, repeat_size_mode: "manual"}, null, cone);
        out.repeatHeight = slider.height_mm;
        out.copies = slider.repeats;
        out.meshDepth = slider.depth;
        panel({...image, repeat_size_mode: "manual"}, {}, {...wall, bead: 2.5});
        out.wallCopies = slider.repeats;
        panel({...image, placement: "once"}, {depthGuide: 36.5}, wall);
        out.wallDepth = slider.depth;
        out.feather = slider.feather_mm;
        out.wall = [slider.width_mm, slider.height_mm];
        panel({...image, rotation_deg: 90, size: {width: 2, height: 1}}, null, cone);
        out.rotated = slider.pattern_size_mm;
        panel({...image, placement: "once", keep_proportions: true,
          size: {width: 2, height: 1}}, {}, wall);
        out.locked = slider.width_mm;
        """
    )
    assert result["wrap"] >= 557.6
    assert result["repeatHeight"] >= 246
    assert result["copies"] == 112
    assert result["meshDepth"] == 15
    assert result["wallCopies"] == 366
    assert result["wallDepth"] == 36.5
    assert result["feather"] == 107.5
    assert result["wall"][0] >= 914.4 and result["wall"][1] >= 609.6
    assert result["rotated"] >= 2 * 557.6
    assert result["locked"] >= 2 * 609.6


def test_browsing_does_not_add_an_image_until_a_picture_is_chosen() -> None:
    result = run_page("""
      weaveMode.activate();
      const images = weaveMode.surface.images;
      const start = weaveMode.historyState().index;
      images.browse({add: true});
      out.visible = !$("#weaveImageGalleryOverlay").hidden;
      images.closeGallery();
      out.empty = images.read().entries;
      out.cancelled = weaveMode.historyState().index - start;
      images.browse({add: true});
      click('[data-image-source-id="25-pressed-fern"]');
      out.added = images.read().entries[0];
      out.steps = weaveMode.historyState().index - start;
      images.edit({placement: "once", width_mm: 65, skew_deg: 24, amplitude: 2.75});
      images.choose("04-river-stones");
      out.replaced = page.patternObject().images;
      weaveMode.undo(); await settle(300);
      out.undone = images.read().entries;
      weaveMode.redo(); await settle(300);
      out.redone = page.patternObject().images;
      images.remove();
      out.removed = images.read().entries;
    """)
    assert result["visible"] is True
    assert result["empty"] == result["removed"] == []
    assert result["cancelled"] == 0
    assert result["steps"] == 1
    assert result["added"]["source_id"] == "25-pressed-fern"
    assert result["replaced"] == result["redone"]
    (replaced,) = result["replaced"]
    assert replaced["source_id"] == "04-river-stones"
    assert replaced["placement"] == "once"
    assert replaced["width_mm"] == replaced["height_mm"] == 65
    assert replaced["amplitude"] == 2.75
    assert replaced["skew_deg"] == 24
    (undone,) = result["undone"]
    assert undone["source_id"] == "25-pressed-fern"
    assert undone["skew_deg"] == 24


def test_flow_and_rhythm_are_independent_for_every_image_and_weave() -> None:
    result = run_page("""
      weaveMode.activate();
      const api = weaveMode.surface, images = api.images;
      api.edit([{fields: {shape: "sine", amplitude: 1.5}}]);
      const weave = JSON.stringify(api.patterns().entries);
      images.choose("04-river-stones", true);
      images.edit({pattern_size_mm: 28.25, invert: true, flip_x: true});
      await images.flowPreset("ridge-boost");
      out.first = page.patternObject().images[0];
      images.choose("01-slipstream", true);
      await images.flowPreset("trough-boost");
      images.edit({flow_lobes: 1.25, flow_coves: 0.85, extrusion_phase_offset: 0.19});
      images.edit({layer_skip_enabled: true, layer_skip_on: 4, layer_skip_off: 1,
                   layer_skip_start: 2, layer_skip_end: 5, fade_in_layers: 1, fade_out_layers: 2});
      const start = weaveMode.historyState().index;
      images.edit({amplitude: 2.5}, true);
      images.edit({amplitude: 3.25}, true);
      images.edit({amplitude: 3.25});
      out.steps = weaveMode.historyState().index - start;
      out.after = page.patternObject().images;
      weaveMode.undo(); await settle(300);
      out.undone = page.patternObject().images[1];
      weaveMode.redo(); await settle(300);
      images.select(0);
      out.redone = page.patternObject().images;
      out.index = images.read().index;
      images.edit({enabled: false}, false, 1);
      await settle(1000);
      out.hidden = images.read().entries.map(image => image.enabled);
      out.sameWeave = weave === JSON.stringify(api.patterns().entries);
    """)
    assert result["sameWeave"]
    assert result["index"] == 0
    assert result["steps"] == 1
    assert result["hidden"] == [True, False]
    first, second = result["after"]
    assert first == result["first"]
    assert result["redone"] == result["after"]
    assert max(first["extrusion"], key=lambda p: p["value"]) == {"u": 0, "value": 1.4}
    assert max(second["extrusion"], key=lambda p: p["value"]) == {"u": 0.5, "value": 1.4}
    assert second["amplitude"] == 3.25
    assert result["undone"]["amplitude"] != 3.25
    assert result["undone"] | {"amplitude": 3.25} == second
    assert second["flow_lobes"] == 1.25
    assert second["flow_coves"] == 0.85
    assert second["extrusion_phase_offset"] == 0.19
    assert second["layer_skip_enabled"]
    assert [second["layer_skip_" + key] for key in ("start", "on", "off", "end")] == [2, 4, 1, 5]
    assert (second["fade_in_layers"], second["fade_out_layers"]) == (1, 2)


def test_dragging_an_image_flow_point_never_writes_editor_ids_into_the_project() -> None:
    result = run_page("""
      weaveMode.activate();
      const images = weaveMode.surface.images;
      images.choose("04-river-stones", true);
      const canvas = document.createElement("canvas");
      canvas.width = 640;
      canvas.height = 250;
      const curve = images.bindFlow(canvas);
      const send = (name, options={}) => canvas.dispatchEvent(new PointerEvent(name, {
        pointerId: 3, button: 0, clientX: 172, clientY: 120, ...options,
      }));
      const before = weaveMode.historyState().index;
      send("pointerdown");
      send("pointermove", {clientY: 110});
      send("pointermove", {clientY: 90});
      curve.draw();
      send("pointerup");
      out.steps = weaveMode.historyState().index - before;
      send("keydown", {key: "ArrowUp"});
      out.track = page.patternObject().images[0].extrusion;
      send("keydown", {key: "Delete"});
      out.deleted = page.patternObject().images[0].extrusion;
      weaveMode.undo();
      await settle(1000);
      out.restored = page.patternObject().images[0].extrusion;
    """)
    assert result["steps"] == 1
    assert result["track"] == result["restored"]
    assert [p["u"] for p in result["track"]] == [0, 0.25, 0.5]
    assert set(result["track"][1]) == {"u", "value"}
    assert len(result["deleted"]) == 2
