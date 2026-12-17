"""Exercise the page's close checks with real projects and a simulated Mac save panel."""

from __future__ import annotations

import base64
from pathlib import Path

from weave_page_rig import STATIC, run_page

PAGE = "\n".join(
    (STATIC / name).read_text(encoding="utf-8")
    for name in ("shape-lines.js", "app.js", "studio-automation.js", "weave.js")
)
MESH = base64.b64encode(
    (Path(__file__).parent / "fixtures" / "mesh" / "cylinder.obj").read_bytes()
).decode("ascii")


def _run(script: str, *, native: bool = False) -> dict:
    setup = (
        f'const mesh = "{MESH}";'
        + """
      const desktop = window.claylineDesktop;
      const wall = window.claylineTessellations;
      window.claylineWallStudio = {};
      const changes = async () => (await desktop.projectsBeforeClosing())?.map(p => p.mode);
      const projects = [];
      URL.createObjectURL = blob => {
        projects.push(blob);
        return "blob:project";
      };
      const load = async () => {
        desktop.importMesh({ name: "cylinder.obj", base64: mesh });
        await settle(1000);
      };
    """
    )
    return run_page(setup + script, weave_source=PAGE, tessellations=True, folder_panel=native)


def test_mesh_open_slice_edit_undo_and_refused_open() -> None:
    result = _run("""
      out.empty = await changes();
      await load();
      out.imported = await changes();
      out.saved = await weaveMode.saveProject();
      out.clean = await changes();
      const file = projects.at(-1);
      type("#weaveRotate", 30);
      out.opened = await window.claylineProjectFiles.open(file, "test.clayline");
      out.reopened = await changes();
      click("#weaveSettleButton");
      await settle(2000);
      out.sliced = weaveMode.state().slice;
      out.calculated = await changes();
      type("#weaveRotate", 45);
      out.beforeDebounce = await changes();
      await settle(1000);
      out.refused = await window.claylineProjectFiles.open(new Blob(["bad"]), "bad.clayline");
      out.afterRefusal = await changes();
      weaveMode.undo();
      await settle(1000);
      out.undone = await changes();
      weaveMode.redo();
      await settle(1000);
      out.redone = await changes();
    """)
    assert result["saved"] and result["opened"] and result["sliced"] and not result["refused"]
    assert result["empty"] == result["clean"] == result["reopened"] == []
    assert result["calculated"] == result["undone"] == []
    assert result["imported"] == result["beforeDebounce"] == ["weave"]
    assert result["afterRefusal"] == result["redone"] == ["weave"]


def test_live_dispatcher_copy_preserves_history_and_protects_unsaved_changes() -> None:
    result = _run("""
      const send = (action, fields = {}) => desktop.automation({action, ...fields});
      out.imported = await send("open", {name: "cylinder.obj", base64: mesh});
      await settle(1000);
      out.dirty = (await send("inspect")).unsaved;
      const copy = await send("save");
      out.copy = copy.ok && !!copy.base64 && !projects.length;
      const file = {name: "test.clayline", base64: copy.base64};
      out.refused = await send("open", file);
      out.opened = await send("open", {...file, replace: true});
      await settle(1000);
      out.clean = (await send("inspect")).unsaved;
      out.controls = await send("controls", {filter: "weaveRotate"});
      out.edited = await send("set", {id: "weaveRotate", value: 20});
      await settle(1000);
      out.rotated = $("#weaveRotate").value;
      out.undo = await send("undo");
      await settle(1000);
      out.undone = (await send("inspect")).unsaved;
      out.unknown = await send("eval");
    """)
    assert result["imported"]["ok"] and result["dirty"] == ["weave"]
    assert result["copy"] and "--replace" in result["refused"]["error"]
    assert result["opened"]["ok"] and result["clean"] == []
    assert any(item["id"] == "weaveRotate" for item in result["controls"]["controls"])
    assert result["edited"]["ok"] and float(result["rotated"]) == 20
    assert result["undo"]["changed"] and result["undone"] == []
    assert not result["unknown"]["ok"]


def test_edit_while_an_opened_mesh_is_loading_is_not_part_of_the_open() -> None:
    result = _run("""
      await load();
      await weaveMode.saveProject();
      const file = projects.at(-1);
      const send = window.fetch;
      let release;
      window.fetch = (url, init) => {
        if (!String(url).startsWith("/api/weave/mesh?")) return send(url, init);
        return new Promise(resolve => { release = () => resolve(send(url, init)); });
      };
      const opening = window.claylineProjectFiles.open(file, "test.clayline");
      for (let i = 0; i < 200 && !release; i++) await settle(10);
      const original = $("#weaveFlow").value;
      type("#weaveFlow", 1.2);
      window.fetch = send;
      release();
      out.opened = await opening;
      out.edited = await changes();
      type("#weaveFlow", original);
      out.reverted = await changes();
    """)
    assert result["opened"] and result["edited"] == ["weave"]
    assert result["reverted"] == []


def test_closing_waits_for_the_actual_save_and_keeps_later_edits() -> None:
    result = _run(
        """
          await load();
          for (const reason of ["", "disk full"]) {
            await weaveMode.saveProject();
            const closing = desktop.projectsBeforeClosing();
            desktop.projectSaveResult({ok: false, reason});
            (out.refused ||= []).push([await closing, await changes()]);
          }
          const saving = desktop.saveBeforeClosing("weave");
          const closing = desktop.projectsBeforeClosing();
          out.duplicate = desktop.saveBeforeClosing("weave");
          let finished = false;
          saving.then(() => { finished = true; });
          for (let n = 0; n < 200 && projects.length < 3; n++) await settle(50);
          out.pending = !finished && projects.length === 3;
          type("#weaveScale", 1.2);
          weaveMode.activateTiles();
          desktop.projectSaveResult({ok: true, name: "vase.clayline"});
          out.saved = await saving;
          out.stillEdited = (await closing).map(p => p.mode);
          out.status = $("#weaveProjectStatus").textContent;
          weaveMode.activate();
          type("#weaveScale", 1);
          out.backAtSave = await changes();
          window.ClaylineProjectFile = {...codec, write: async () => { throw Error("failed"); }};
          type("#weaveScale", 1.5);
          out.archiveFailed = await desktop.saveBeforeClosing("weave");
          out.afterFailure = await changes();
        """,
        native=True,
    )
    assert result["refused"] == [[None, ["weave"]], [None, ["weave"]]]
    assert result["pending"] and result["saved"] and not result["duplicate"]
    assert "vase.clayline" in result["status"]
    assert result["stillEdited"] == result["afterFailure"] == ["weave"]
    assert result["backAtSave"] == []
    assert not result["archiveFailed"]


def test_blank_wall_and_mesh_are_saved_independently_across_mode_changes() -> None:
    result = _run(
        """
          await load();
          weaveMode.activateWall();
          out.noWall = await changes();
          wall.newBlank();
          await settle(1000);
          out.wallFirst = await changes();
          weaveMode.activate();
          out.meshFirst = await changes();
          const saving = desktop.saveBeforeClosing("tessellations");
          for (let n = 0; n < 200 && !projects.length; n++) await settle(50);
          out.wrote = (await codec.read(projects.at(-1))).mode;
          desktop.projectSaveResult({ok: true, name: "wall.clayline"});
          out.saved = await saving;
          out.remaining = await changes();
          click('input[name="tessFileType"][value="stl"]');
          await settle(500);
          out.edited = await changes();
          wall.undo();
          await settle(500);
          weaveMode.activate();
          out.undone = await changes();
        """,
        native=True,
    )
    assert result["wrote"] == "tessellations" and result["saved"]
    assert result["noWall"] == result["remaining"] == result["undone"] == ["weave"]
    assert result["wallFirst"] == result["edited"] == ["tessellations", "weave"]
    assert result["meshFirst"] == ["weave", "tessellations"]


def test_empty_drawing_and_measurements_are_clean_but_drawing_edits_warn() -> None:
    result = _run("""
      const warns = () => {
        const event = new Event("beforeunload");
        window.dispatchEvent(event);
        return event.defaultPrevented;
      };
      const file = {name:"page.svg", svg:'<svg data-clayline-origin="drawn"></svg>',
                    sizeMm:null, sizePinned:false, nudgeX:0, nudgeY:0};
      window.claylineDrawHost.files().push(file);
      out.empty = warns();
      file.svg = '<svg data-clayline-origin="drawn"><path d="M 0 0 L 40 0"/></svg>';
      out.drawn = warns();
      out.saved = await desktop.saveProject();
      file.sizeMm = 40;
      out.measured = warns();
      file.sizePinned = true;
      file.sizeMm = 60;
      out.resized = await changes();
    """)
    assert not result["empty"] and not result["measured"]
    assert result["drawn"] and result["saved"]
    assert result["resized"] == ["draw"]
