"""Tessellations beside the other two modes (2026-12-05).

Tessellations is a third workspace: a relief sculpture in, a wall of tiles out.
This file checks only what it shares with Draw in Clay and Mesh Mode: the
switch in the header, the Mac app's menu routes, Undo, and the one way a wall
tile reaches Mesh Mode. The invariant it guards is that the other two modes
behave exactly as they did before a third one was mounted.

The tile handed to Mesh Mode here is made by the real tile maker from a small
relief built in the test; the page runs whole under node against the studio app
(tests/weave_page_rig.py).
"""

from __future__ import annotations

import base64
import json
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import numpy as np
from weave_page_rig import run_page

from clayline import relief_tiles as rt

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "clayline" / "webui" / "static"
APP = (STATIC / "app.js").read_text(encoding="utf-8")
WEAVE = (STATIC / "weave.js").read_text(encoding="utf-8")
DRAW = (STATIC / "draw.js").read_text(encoding="utf-8")
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
CSS = (STATIC / "app.css").read_text(encoding="utf-8")
CYLINDER = ROOT / "tests" / "fixtures" / "mesh" / "cylinder.obj"


def _weave_function(name: str, following: str) -> str:
    start = WEAVE.index(f"function {name}")
    return WEAVE[start : WEAVE.index(following, start)]


def _app_function(name: str) -> str:
    start = APP.index(f"function {name}(")
    return APP[start : APP.index("\n}\n", start) + 3]


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _bump_tile() -> str:
    """One flat-backed tile of a two-tile wall, cut from a smooth bump."""

    up, across = np.mgrid[0:48, 0:96]
    bump = np.exp(-(((across - 48.0) / 30.0) ** 2 + ((up - 24.0) / 16.0) ** 2))
    heights = (bump / bump.max()).astype(np.float32)
    relief = rt.Relief(
        heights=heights, aspect=0.5, depth_per_width=None, source="image", name="bump"
    )
    plan = rt.plan_wall(relief, rt.TileJob(wall_width_mm=160.0, columns=2, rows=1, design="flat"))
    assert plan.ok, plan.problems
    tile = rt.build_tile(plan, 0, 0)
    return rt.obj_text(tile, title=f"bump {tile.name}")


def test_the_switch_shows_one_workspace_at_a_time() -> None:
    switch = _weave_function("activateMode", "function applyWeaveDefaults")
    assert 'if (!["tiles", "weave", "tessellations"].includes(mode)) return;' in switch
    assert '$("#tilesWorkspace").hidden = mode !== "tiles";' in switch
    assert '$("#weaveWorkspace").hidden = mode !== "weave";' in switch
    assert 'wallWorkspace.hidden = mode !== "tessellations";' in switch
    # A wall is not a path: the scrubber is let go of and not moved or attached.
    wall = switch[switch.index('if (mode === "tessellations") {') :]
    assert wall.index("return;") < wall.index("moveScrubber(mode);")
    assert switch.index("window.claylineScrubber?.detach();") < switch.index(
        'if (mode === "tessellations") {'
    )
    # The button is one of the three the same listener serves.
    assert 'id="tessellationsModeButton" type="button" data-clayline-mode="tessellations"' in HTML
    assert ".tess-workspace[hidden]" in CSS
    assert "grid-template-columns: repeat(3, 1fr);" in CSS[CSS.index(".mode-switcher {") :][:200]


def test_the_menu_items_act_on_the_wall_while_tessellations_shows() -> None:
    start = APP.index("window.claylineDesktop = Object.freeze({")
    desktop = APP[start : APP.index("\n});", start)]
    # File > Open asks for a relief; Export Mesh saves every piece; Save
    # Project saves the wall (requested 2026-12-08). Export G-code has nothing
    # to act on there and says so on the page.
    assert "if (wallModeShowing()) window.claylineTessellations?.open();" in desktop
    assert "if (wallModeShowing()) return window.claylineTessellations?.saveAll();" in desktop
    assert "if (wallModeShowing()) return window.claylineTessellations?.explainGcode();" in desktop
    assert (
        "if (wallModeShowing()) return Boolean(window.claylineTessellations?.saveProject());"
        in desktop
    )
    # The Mac app's answer to the wall's save goes back to the wall.
    assert "return window.claylineTessellations.projectSaveResult(payload);" in desktop
    assert "folderChosen: (payload) => window.claylineTessellations?.folderChosen(payload)," in (
        desktop
    )
    # A wall file opens into Tessellations from any mode, and only a wall's
    # refusal is said in the codec's sentence for why; pots and drawings say
    # what they always said (requested 2026-12-08).
    opening = _app_function("openProjectFile")
    assert '} else if (project.mode === "tessellations") {' in opening
    assert "else opened = Boolean(await openWall(project, name));" in opening
    assert 'const wallRefusal = project.mode === "tessellations"' in opening
    assert opening.index('project.mode === "weave"') < opening.index(
        'project.mode === "tessellations"'
    )
    # The wall's project lines go on its own line, under Open and Save project.
    status = _app_function("setProjectStatus")
    assert (
        "if (wallModeShowing() && window.claylineTessellations?.projectStatus?.(message)) return;"
        in status
    )
    # Each wall branch comes before the two-way choice it joins, which is as it was.
    for route in ("open: () => {", "exportGcode: () => {", "exportMesh: () => {"):
        body = desktop[desktop.index(route) :]
        assert body.index("wallModeShowing()") < body.index('claylineMode === "weave"')
    # The gallery's picker belongs to Draw in Clay, whichever mode was showing.
    gallery = _app_function("openGalleryFromMenu")
    assert 'if (showing === "weave" || showing === "tessellations") {' in gallery
    # A drawing left open behind another workspace would still take keystrokes.
    assert 'if (document.body.dataset.claylineMode !== "tiles") close();' in DRAW


HISTORY_DOM = """
class Node {}
class Element extends Node {
  constructor(tag, type = "") { super(); this.tag = tag; this.type = type; this.blurs = 0; }
  contains(node) { return node === this; }
  matches(selector) {
    return selector === COMMITTABLE_FIELD && this.tag === "input" && this.type === "number";
  }
  closest(selector) {
    if (this.textUndo && selector.includes("[data-text-undo]")) return this;
    return this.matches(selector) ? this : null;
  }
  blur() { this.blurs += 1; document.activeElement = document.body; }
}
class HTMLElement extends Element {}
class HTMLInputElement extends HTMLElement {}
const buttons = { "#undoButton": { disabled: false }, "#redoButton": { disabled: false } };
const $ = (selector) => buttons[selector];
const document = { body: new HTMLElement("body"), activeElement: null };
document.body.dataset = { claylineMode: "tessellations" };
const stepped = [];
const window = {
  claylineWeaveMode: {
    undo() { stepped.push("weave-undo"); return true; },
    redo() { stepped.push("weave-redo"); return true; },
    historyState: () => ({ canUndo: true, canRedo: true }),
  },
};
const drawHistory = { state: () => ({ canUndo: true, canRedo: false }) };
function undoDrawSettings() { stepped.push("draw-undo"); return true; }
function redoDrawSettings() { stepped.push("draw-redo"); return true; }
const disabled = () => [buttons["#undoButton"].disabled, buttons["#redoButton"].disabled];
const press = (target) => {
  const event = {
    metaKey: true, ctrlKey: false, altKey: false, shiftKey: false, key: "z", target,
    prevented: false, preventDefault() { this.prevented = true; },
  };
  handleHistoryKeydown(event);
  return event.prevented;
};
"""


def test_command_z_in_a_wall_box_commits_it_and_steps_the_wall_as_in_the_other_modes() -> None:
    """Requested 2026-12-09: Undo works for everything on the wall, so a wall
    box is a setting like any other. Only the Save into folder keeps its own
    text undo: it is free text, not a setting of the wall."""

    line = lambda name: APP[APP.index(name) : APP.index("\n", APP.index(name)) + 1]  # noqa: E731
    code = "\n".join(
        [
            line("const COMMITTABLE_FIELD"),
            line("const WALL_MODE"),
            *[
                _app_function(name)
                for name in (
                    "wallModeShowing",
                    "syncHistoryButtons",
                    "activeHistoryAction",
                    "nativeEditingTarget",
                    "commitFocusedField",
                    "historyCommand",
                    "handleHistoryKeydown",
                )
            ],
        ]
    )
    script = (
        code
        + HISTORY_DOM
        + """
const out = {};
let steps = 2;
window.claylineTessellations = {
  historyState: () => ({ canUndo: steps > 0, canRedo: false }),
  undo() { if (!steps) return false; steps -= 1; stepped.push("wall-undo"); return true; },
  redo() { return false; },
};
const box = new HTMLInputElement("input", "number");
document.activeElement = box;
syncHistoryButtons();
out.wall = {
  buttons: disabled(),
  menu: historyCommand("undo"),
  blurs: box.blurs,
  stepped: stepped.splice(0),
};
document.activeElement = box;
out.wallKey = { keyPrevented: press(box), blurs: box.blurs, stepped: stepped.splice(0) };
// With no step left, the number typed is still committed.
document.activeElement = box;
out.wallNothing = { menu: historyCommand("undo"), blurs: box.blurs, stepped: stepped.splice(0) };
const folder = new HTMLInputElement("input", "text");
folder.textUndo = true;
steps = 1;
document.activeElement = folder;
out.folder = {
  menu: historyCommand("undo"),
  keyPrevented: press(folder),
  blurs: folder.blurs,
  stepped: stepped.splice(0),
};
const other = new HTMLInputElement("input", "number");
document.activeElement = other;
document.body.dataset.claylineMode = "weave";
syncHistoryButtons();
out.weave = {
  buttons: disabled(),
  menu: historyCommand("undo"),
  blurs: other.blurs,
  stepped: stepped.splice(0),
};
document.body.dataset.claylineMode = "tiles";
syncHistoryButtons();
out.draw = { buttons: disabled(), menu: historyCommand("redo"), stepped: stepped.splice(0) };
console.log(JSON.stringify(out));
"""
    )
    completed = subprocess.run(
        ["node", "-e", script], cwd=ROOT, check=True, capture_output=True, text=True
    )
    out = json.loads(completed.stdout)

    # The wall's own steps: the number being typed is committed first, by the
    # menu and by the key alike, and then the wall steps back.
    assert out["wall"] == {
        "buttons": [False, True],
        "menu": "done",
        "blurs": 1,
        "stepped": ["wall-undo"],
    }
    assert out["wallKey"] == {"keyPrevented": True, "blurs": 2, "stepped": ["wall-undo"]}
    assert out["wallNothing"] == {"menu": "none", "blurs": 3, "stepped": []}
    # The folder the tiles are saved into keeps its own text undo.
    assert out["folder"] == {"menu": "native", "keyPrevented": False, "blurs": 0, "stepped": []}
    # Mesh Mode and Draw in Clay step their own history, as before.
    assert out["weave"] == {
        "buttons": [False, False],
        "menu": "done",
        "blurs": 1,
        "stepped": ["weave-undo"],
    }
    assert out["draw"] == {"buttons": [False, True], "menu": "done", "stepped": ["draw-redo"]}


def test_every_free_text_box_keeps_its_own_text_undo() -> None:
    """Only free text keeps the browser's own undo (app.js): a box of words
    that sets nothing, such as the folder the tiles go into or the Images
    panel's search, which the wall borrows, is marked so Command-Z there
    takes back the typing and never steps the wall (requested 2026-12-09)."""

    from weave_page_rig import html_tree

    found: list[tuple[str, bool]] = []

    def walk(node: list) -> None:
        tag, attrs, children = node
        if tag == "input" and attrs.get("type") in {"text", "search"}:
            found.append((attrs.get("id", ""), "data-text-undo" in attrs))
        for child in children:
            if isinstance(child, list):
                walk(child)

    walk(html_tree(HTML))
    assert {"tessFolder", "weaveImageGallerySearch"} <= {name for name, _ in found}
    assert all(marked for _, marked in found), found


def test_undo_in_tessellations_steps_the_wall_while_it_has_a_step() -> None:
    """Requested 2026-12-07 for the Outline view and 2026-12-09 for the whole
    wall: Undo and Redo, by the header buttons, the keys and the Mac app's Edit
    menu, as elsewhere."""

    line = lambda name: APP[APP.index(name) : APP.index("\n", APP.index(name)) + 1]  # noqa: E731
    code = "\n".join(
        [
            line("const COMMITTABLE_FIELD"),
            line("const WALL_MODE"),
            *[
                _app_function(name)
                for name in (
                    "wallModeShowing",
                    "syncHistoryButtons",
                    "activeHistoryAction",
                    "nativeEditingTarget",
                    "commitFocusedField",
                    "historyCommand",
                    "handleHistoryKeydown",
                )
            ],
        ]
    )
    script = (
        code
        + HISTORY_DOM
        + """
const out = {};
let steps = 1;
window.claylineTessellations = {
  historyState: () => ({ canUndo: steps > 0, canRedo: false }),
  undo() { if (!steps) return false; steps -= 1; stepped.push("wall-undo"); return true; },
  redo() { return false; },
};
document.activeElement = document.body;
syncHistoryButtons();
out.ready = disabled();
out.menu = historyCommand("undo");
syncHistoryButtons();
out.after = disabled();
out.menuNothing = historyCommand("undo");
steps = 1;
out.keyPrevented = press(document.body);
out.keyNothing = press(document.body);
out.stepped = stepped.splice(0);
console.log(JSON.stringify(out));
"""
    )
    completed = subprocess.run(
        ["node", "-e", script], cwd=ROOT, check=True, capture_output=True, text=True
    )
    out = json.loads(completed.stdout)
    assert out == {
        "ready": [False, True],
        "menu": "done",
        "after": [True, True],
        # With no step to take, there is nothing to do.
        "menuNothing": "none",
        "keyPrevented": True,
        "keyNothing": False,
        "stepped": ["wall-undo", "wall-undo"],
    }


def test_a_wall_tile_lands_in_mesh_mode_at_its_own_size_whole_and_plain() -> None:
    constants = {"MESH": _b64(CYLINDER.read_bytes()), "TILE": _b64(_bump_tile().encode("utf-8"))}
    head = "".join(f"const {name} = {json.dumps(value)};\n" for name, value in constants.items())
    out = run_page(
        head
        + r"""
  const sent = (path) => requests.filter((request) => request.url.split("?")[0] === path);
  const switches = () => {
    const pattern = page.patternObject();
    return [
      pattern.settings.wave_on !== false,
      ...(pattern.extra_weaves || []).map((entry) => entry.settings.wave_on !== false),
    ];
  };
  const view = () => ({
    model: page.S.file?.name || null,
    mesh: Boolean(page.S.mesh),
    error: !$("#weaveErrorState").hidden,
    placement: page.weaveSettingsSnapshot().placement,
    switches: switches(),
    rangeOn: $("#weaveRangeEnabled").checked,
    parked: page.S.pendingRange ? { ...page.S.pendingRange } : null,
    line: $("#weaveProjectStatus").textContent,
    mode: document.body.dataset.claylineMode,
    wallHidden: $("#tessellationsWorkspace").hidden,
    meshHidden: $("#weaveWorkspace").hidden,
  });
  const tile = (name) => new File([Buffer.from(TILE, "base64")], name);

  // A model placed, stretched and ranged the way a pot might be left.
  weaveMode.importMesh({ name: "cylinder.obj", base64: MESH });
  await settle(1000);
  type("#weaveScale", 2);
  type("#weaveRotate", 30);
  type("#weaveOffsetX", 12);
  type("#weaveLayerHeight", 5);
  await settle(1000);
  click("#weaveSettleButton");
  await settle(4000);
  toggle("#weaveRangeEnabled", true);
  type("#weaveRangeFrom", 2);
  type("#weaveRangeTo", 4);
  await settle(1000);
  weaveMode.commitPending();
  out.before = view();

  // The wall hands one tile over while its own workspace is showing.
  click("#tessellationsModeButton");
  out.onTheWall = view();
  const uploads = sent("/api/weave/mesh").length;
  out.opened = weaveMode.openWallTile(tile("bump-r01c01.obj"), {
    name: "r01c01", coilMm: 5, layerMm: 5,
  });
  await settle(4000);
  out.after = view();
  out.uploads = sent("/api/weave/mesh").slice(uploads).map((request) => request.url);

  // One Undo: the pot is back exactly as it was left.
  weaveMode.undo();
  await settle(4000);
  out.undone = view();

  // Drawn for another coil than Mesh Mode is set to: the line says so.
  weaveMode.openWallTile(tile("bump-r01c01.obj"), { name: "r01c01", coilMm: 4, layerMm: 1.2 });
  await settle(4000);
  out.otherCoil = view();
  out.notAModel = weaveMode.openWallTile(tile("bump-r01c01.png"), { name: "r01c01" });
"""
    )

    before = out["before"]
    assert before["model"] == "cylinder.obj" and before["mesh"] is True
    assert before["placement"]["scale"] == 2 and before["placement"]["rotation_deg"] == 30
    assert before["rangeOn"] is True and before["switches"] == [True]

    assert out["onTheWall"]["mode"] == "tessellations"
    assert out["onTheWall"]["wallHidden"] is False and out["onTheWall"]["meshHidden"] is True

    assert out["opened"] is True
    after = out["after"]
    assert after["mode"] == "weave" and after["meshHidden"] is False and after["wallHidden"] is True
    assert after["model"] == "bump-r01c01.obj"
    assert after["mesh"] is True and after["error"] is False
    assert after["placement"] == {
        "up_axis": "z",
        "scale": 1,
        "fit_height": None,
        "scale_x": 1,
        "scale_y": 1,
        "scale_z": 1,
        "offset_x": 0,
        "offset_y": 0,
        "rotation_deg": 0,
        "rotation_x_deg": 0,
        "rotation_y_deg": 0,
    }
    # The relief is the design: nothing is laid over it, and it prints whole.
    assert after["switches"] == [False]
    assert after["rangeOn"] is False
    assert after["parked"] == {
        "from": 1,
        "to": 1,
        "total": None,
        "enabled": False,
        "autoIslandStop": False,
    }
    assert after["line"] == (
        "Wall tile r01c01 is here at the size it prints, with Weaves and Images off. "
        "Slice it as it stands."
    )
    # Sent once, as its own file says to stand it.
    assert len(out["uploads"]) == 1
    query = {key: values[0] for key, values in parse_qs(urlsplit(out["uploads"][0]).query).items()}
    assert query["filename"] == "bump-r01c01.obj"
    assert query["up"] == "z" and query["scale"] == "1" and "fit_height" not in query
    assert {query[key] for key in ("scale_x", "scale_y", "scale_z")} == {"1"}
    assert {
        query[key]
        for key in ("offset_x", "offset_y", "rotation_deg", "rotation_x_deg", "rotation_y_deg")
    } == {"0"}

    undone = out["undone"]
    assert undone["model"] == "cylinder.obj"
    assert undone["placement"] == before["placement"]
    assert undone["switches"] == before["switches"]
    assert undone["rangeOn"] is True

    assert out["otherCoil"]["line"] == (
        "Wall tile r01c01 is here at the size it prints, with Weaves and Images off. "
        "It is drawn for a 4 mm coil and 1.2 mm layers: set Coil width and Layer height "
        "to match before you slice, or it prints at the wrong size."
    )
    assert out["otherCoil"]["placement"] == after["placement"]
    assert out["notAModel"] is False


MAC = ROOT / "app" / "ClaylineMac" / "Sources" / "Clayline"


def _swift(name: str) -> str:
    return (MAC / name).read_text(encoding="utf-8")


def test_the_page_and_the_mac_app_call_each_other_by_the_same_names() -> None:
    wall = (STATIC / "tessellations.js").read_text(encoding="utf-8")
    file_types = _swift("ClaylineFileTypes.swift")
    web_view = _swift("ClaylineWebView.swift")

    # Choosing a relief: the page marks its picker, the app reads the mark and
    # offers every model and picture the tile maker reads.
    assert 'document.body.dataset.claylineFileRequest = "relief";' in wall
    assert 'isRelief = requestToken == "relief"' in file_types
    assert 'static let tessellationsModeToken = "tessellations"' in file_types
    assert "static let reliefTypes: [UTType] = meshTypes + imageTypes" in file_types
    assert "} else if request.isRelief {" in web_view

    # Choosing a folder: the page shows its button only where the app listens,
    # and the app answers through the one name the page gives it.
    assert 'static let chooseFolderHandlerName = "claylineChooseFolder"' in web_view
    assert "messageHandlers?.claylineChooseFolder" in wall
    assert "window.claylineDesktop.folderChosen(" in _swift("WebActions.swift")
    assert "folderChosen: (payload) => window.claylineTessellations?.folderChosen(payload)," in APP

    # Saving one tile: either kind of file keeps its own name and its own panel.
    safe = _swift("SafeFilename.swift")
    assert '"obj", "stl"' in safe[safe.index("static let knownExtensions") :][:120]
    assert 'let isSTL = lowered.hasSuffix(".stl")' in web_view


def test_mesh_mode_says_what_it_would_ask_for_a_wall_tile_without_opening_one() -> None:
    """Save all tiles makes each print file from this answer, so it must be the truth.

    What Mesh Mode says it would ask for a wall tile, taken while another job
    is on the table, is compared with what it really sends once the same tile
    is opened and sliced by hand.
    """

    constants = {"MESH": _b64(CYLINDER.read_bytes()), "TILE": _b64(_bump_tile().encode("utf-8"))}
    head = "".join(f"const {name} = {json.dumps(value)};\n" for name, value in constants.items())
    out = run_page(
        head
        + r"""
  const sent = (path) => requests.filter((request) => request.url.split("?")[0] === path);
  const lastBody = (path, keep = () => true) => {
    const found = sent(path).map((request) => JSON.parse(request.body)).filter(keep);
    return found[found.length - 1];
  };
  const table = () => ({
    model: page.S.file?.name || null,
    placement: page.weaveSettingsSnapshot().placement,
    rangeOn: $("#weaveRangeEnabled").checked,
    weaveOn: page.patternObject().settings.wave_on !== false,
    extraOn: (page.patternObject().extra_weaves || [])
      .map((weave) => weave.settings.wave_on !== false),
    imageOn: (page.patternObject().images || []).map((image) => image.enabled !== false),
    sliced: Boolean(page.S.slice),
  });
  const tile = (name) => new File([Buffer.from(TILE, "base64")], name);

  // A pot left the way a pot might be: turned, stretched, ranged and woven.
  weaveMode.importMesh({ name: "cylinder.obj", base64: MESH });
  await settle(1000);
  type("#weaveScale", 2);
  type("#weaveRotate", 30);
  type("#weaveOffsetX", 12);
  type("#weaveLayerHeight", 5);
  type("#weaveAmplitude", 3);
  type("#weaveFlow", 1.25);
  toggle("#weaveKeepFlowing", false);
  // A second weave and an image, both on.
  click("#weaveAddWeave");
  await settle(1000);
  type("#weaveAmplitude", 2);
  click("#weaveAddImage");
  await settle(1000);
  click("#weaveSettleButton");
  await settle(4000);
  toggle("#weaveRangeEnabled", true);
  type("#weaveRangeFrom", 2);
  type("#weaveRangeTo", 4);
  await settle(4000);
  weaveMode.commitPending();

  out.before = table();
  const requestsBefore = requests.length;
  out.asked = weaveMode.wallTileRequests();
  // Asking sends nothing and moves nothing on the table.
  out.sentByAsking = requests.length - requestsBefore;
  out.afterAsking = table();

  // The same tile, opened and sliced by hand.
  weaveMode.openWallTile(tile("bump-r01c01.obj"), { name: "r01c01", coilMm: 5, layerMm: 5 });
  await settle(4000);
  click("#weaveSettleButton");
  await settle(8000);
  const slice = lastBody("/api/weave/slice");
  const path = lastBody("/api/weave/modulate", (body) => body.quality === "settle");
  delete slice.mesh_id;
  delete path.slice_id;
  delete path.work_id;
  out.byHand = { slice, path };
  out.printable = Boolean(page.S.exactResult && page.S.exactResult.exportable);
"""
    )

    before = out["before"]
    assert before["model"] == "cylinder.obj" and before["sliced"] is True
    assert before["placement"]["scale"] == 2 and before["rangeOn"] is True
    assert before["weaveOn"] is True
    assert before["extraOn"] == [True] and before["imageOn"] == [True]
    assert out["sentByAsking"] == 0
    assert out["afterAsking"] == before

    asked = out["asked"]
    assert out["printable"] is True
    assert asked == out["byHand"]
    # The settings that are the potter's own printer ride along as they stand.
    assert asked["path"]["flow_multiplier"] == 1.25
    assert asked["path"]["keep_clay_flowing"] is False
    assert asked["path"]["reproducible"] is True
    # What a wall tile clears: its own size, the whole of it, nothing laid over it.
    assert asked["slice"]["layer_range"] is None
    assert asked["path"]["layer_range"] is None and asked["path"]["island_range_auto"] is False
    assert asked["path"]["pattern"]["settings"]["wave_on"] is False
    assert asked["path"]["pattern"]["settings"]["amplitude"] == 3
    # The second weave and the image are kept as they are set, and switched off.
    (second,) = asked["path"]["pattern"]["extra_weaves"]
    assert second["settings"]["wave_on"] is False and second["settings"]["amplitude"] == 2
    (image,) = asked["path"]["pattern"]["images"]
    assert image["enabled"] is False
    for key in ("mesh_id", "slice_id", "restore_id", "work_id", "top_layer", "island_stop"):
        assert key not in asked["slice"] and key not in asked["path"]
