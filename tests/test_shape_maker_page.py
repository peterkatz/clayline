"""Shape Maker in the Mesh Mode document, with real source files, history and projects."""

from pathlib import Path

from weave_page_rig import run_page

STATIC = Path(__file__).parents[1] / "src/clayline/webui/static"


def _run(script: str) -> dict:
    # Only the modal interaction is stood in for. The page opens the editor,
    # supplies its placement and decides whether its Done callback may land.
    setup = """
      weaveMode.activate();
      const cylinder = {
        footprint: "circle", count: 5, depth: .33, roundness: .24,
        diameter: 60, height: 40, points: [[0, 1], [.5, 1], [1, 1]], twist: 0,
      };
      const star = {...cylinder, footprint: "star", height: 54, twist: 15};
      const obj = window.ClaylineVesselGeometry.obj;
      const file = spec => new File([obj(spec)], "vessel.obj", {type: "model/obj"});
      let draft;
      window.claylineShapeMaker = {
        ...window.claylineShapeMaker,
        request(source, placement, apply) { draft = {source, placement, apply}; },
      };
      const open = async button => {
        draft = null;
        if ($(button).hidden) throw new Error("Shape Maker unavailable: " + button);
        click(button);
        await settle(0);
        if (!draft) throw new Error("Editor never opened");
        return draft;
      };
      const view = () => ({
        editable: !$("#weaveShapeMaker").hidden,
        button: $("#weaveShapeMaker").textContent,
        mesh: Boolean(page.S.mesh),
        height: Number($("#weaveHeightEdit").value),
        placement: page.weaveSettingsSnapshot().placement,
        pattern: JSON.parse(page.weaveSettingsSnapshot().pattern_json),
      });
    """
    source = "\n".join(
        (STATIC / name).read_text(encoding="utf-8")
        for name in ("vessel-geometry.js", "shape-maker.js", "weave.js")
    )
    return run_page(setup + script, weave_source=source)


def test_create_at_source_size_then_edit_as_one_undoable_step_with_decoration():
    out = _run("""
      type("#weaveScale", 1.5);
      type("#weaveOffsetX", 9);
      type("#weaveAmplitude", 0.4);
      await settle(1000);
      const start = await open("#weaveEmptyShapeMaker");
      out.empty = !start.source;
      out.previousScale = start.placement.scale;
      out.created = start.apply(file(cylinder));
      await settle(1000);
      out.initial = view();

      type("#weaveRotate", 23);
      type("#weaveScale", 1.25);
      click("#weaveAddImage");
      await settle(1000);
      weaveMode.commitPending();
      out.before = view();
      const index = weaveMode.historyState().index;
      const edit = await open("#weaveShapeMaker");
      out.editing = await edit.source.text() === obj(cylinder);
      out.placement = edit.placement;
      out.applied = edit.apply(file(star));
      await settle(1000);
      out.steps = weaveMode.historyState().index - index;
      out.after = view();
      weaveMode.undo();
      await settle(1000);
      out.undo = view();
      weaveMode.redo();
      await settle(1000);
      out.redo = view();
    """)
    assert out["empty"] and out["created"] and out["previousScale"] == 1.5
    initial, before, after = out["initial"], out["before"], out["after"]
    assert initial["mesh"] and initial["editable"] and initial["height"] == 40
    assert initial["placement"]["scale"] == 1 and initial["placement"]["offset_x"] == 0
    assert initial["pattern"]["settings"]["amplitude"] == 0.4
    assert out["editing"] and out["applied"] and out["steps"] == 1
    assert before["placement"]["rotation_deg"] == 23 and before["height"] == 50
    assert after["mesh"] and after["editable"] and after["height"] == 67.5
    assert before["placement"] == out["placement"] == after["placement"]
    assert before["pattern"]["images"][0]["source_id"]
    assert after["pattern"] == before["pattern"]
    assert out["undo"] == before and out["redo"] == after


def test_closed_cone_and_original_rim_survive_project_reopen():
    out = _run("""
      const start = await open("#weaveEmptyShapeMaker");
      const cone = {...star, coneRim:.32, points:[[0,1],[.5,.5],[1,0]]};
      start.apply(file(cone));
      await settle(1000);
      const saved = [];
      const url = URL.createObjectURL;
      URL.createObjectURL = blob => { saved.push(blob); return url(blob); };
      await weaveMode.saveProject();
      click("#weaveRemoveModel");
      await settle(1000);
      out.opened = await weaveMode.openProject(await codec.read(saved[0]), "cone.clayline");
      await settle(1000);
      out.pointed = window.claylineShapeMaker.pointed(page.S.file);
      const edit = await open("#weaveShapeMaker");
      out.same = await edit.source.text() === obj(cone);
    """)
    assert out == {"opened": True, "pointed": True, "same": True}


def test_project_reopen_restores_recipe_and_stale_editor_cannot_replace_an_import():
    out = _run(r"""
      const start = await open("#weaveEmptyShapeMaker");
      start.apply(file(star));
      await settle(1000);
      const saved = [];
      const url = URL.createObjectURL;
      URL.createObjectURL = blob => { saved.push(blob); return url(blob); };
      out.wrote = await weaveMode.saveProject();
      click("#weaveRemoveModel");
      await settle(1000);
      out.removed = !page.S.file;
      out.opened = await weaveMode.openProject(await codec.read(saved[0]), "form.clayline");
      await settle(1000);
      out.reopened = view();
      const edit = await open("#weaveShapeMaker");
      out.sameSource = await edit.source.text() === obj(star);

      // Same name and valid geometry, but no recipe. A file opened while the
      // editor was up must remain on the bed when that draft finishes.
      const plain = obj(cylinder).split("\n").slice(1).join("\n");
      const load = async text => {
        weaveMode.importMesh({name: "vessel.obj", base64: btoa(text)});
        await settle(1000);
        return view();
      };
      out.imported = await load(plain);
      out.stale = edit.apply(file(star));
      await settle(1000);
      out.kept = await page.S.file.text() === plain;
      out.invalid = await load('# Clayline vessel v1 {"points":[]}\n' + plain);
      out.valid = await load(obj(star));
    """)
    assert out["wrote"] and out["removed"] and out["opened"] and out["sameSource"]
    assert out["reopened"]["editable"] and out["reopened"]["height"] == 54
    assert not out["stale"] and out["kept"]
    for state in (out["imported"], out["invalid"]):
        assert state["mesh"] and state["height"] == 40 and not state["editable"]
    assert out["valid"] == out["reopened"]
