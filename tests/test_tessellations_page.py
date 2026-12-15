"""The Tessellations panel as a potter works it (2026-12-06).

A relief goes in and a wall of tiles comes out. These tests load a relief,
change the wall, pick a tile and save, and read what the panel says at each
step. tessellations.js runs whole under node beside Mesh Mode's own script,
against the studio app in this process (tests/weave_page_rig.py, asked for with
tessellations=True).

Every relief is made by the route tests' own makers: a slab with a bump, a few
dozen triangles, and a picture a few pixels across. The walls are a handful of
small tiles. Where a test is about how a save ended, the page's requests about
that save are answered in the test, so every ending is reached without a tile
being written. Two walls of one tile are saved for real, into pytest's own folder.
The potter's home folder is a scratch folder throughout, because the panel
starts with a folder inside it.
"""

# The panel writes a wall's size with a multiplication sign, so the lines read
# here carry one too.
# ruff: noqa: RUF001

from __future__ import annotations

import base64
import itertools
import json
import math
import threading
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from test_tessellations_api import bump_obj, light_over_dark_png
from weave_page_rig import run_page

from clayline import relief_tiles as rt

# The line under Save all tiles ends this way whenever a wall is ready.
INTO_A_NEW_FOLDER = "into a new folder, with a picture of the wall and a sheet to print."
FIX_FIRST = "Fix what the preview lists first."
ABOUT_PRINT_FILES = (
    "Save all tiles writes a print file beside every tile while Print files is on. "
    "For one tile on its own, pick it, choose Open in Mesh Mode, then slice it and save "
    "its print file there."
)
# Save project's tooltip, and what it says with nothing to keep (requested 2026-12-08).
ABOUT_PROJECTS = (
    "Save project keeps the relief, the wall, its Weaves and Images in one file. "
    "A wall you haven't saved is gone when Clayline quits."
)
LOAD_FIRST = "Load a relief or start a blank one first."
NO_PRINT_SETTINGS = (
    "Clayline couldn't read how Mesh Mode is set, so it can't make the print files. "
    "Try again, or turn Print files off."
)
# Where the saves answered in the tests say they wrote, and the sheet they name.
FOLDER = "/walls/bump-3x2-flat"
SHEET = "bump-tile-sheet.html"

_PAGE = r"""
  const wall = window.claylineTessellations;
  const RELIEF = "/api/tessellations/relief";
  const PLAN = "/api/tessellations/plan";
  const TILE = "/api/tessellations/tile";
  const EXPORT = "/api/tessellations/export";
  const words = (selector) => $(selector).textContent;
  const shown = (selector) => !$(selector).hidden;
  const usable = (selector) => !$(selector).disabled;
  const sent = (path) => requests.filter((request) => request.url.split("?")[0] === path);
  const bodies = (path) => sent(path).map((request) => JSON.parse(request.body));
  const jobs = () => bodies(PLAN).map((body) => body.job);
  // The chip over the preview: its words, then the one colour it wears.
  const chip = () => {
    const place = $("#tessResponseState");
    const kinds = ["transient", "exact", "warning", "error"];
    return [place.textContent, ...kinds.filter((kind) => place.classList.contains(`is-${kind}`))];
  };
  const view = () => ({
    file: words("#tessFileSummary"),
    facts: words("#tessReliefFacts"),
    title: words("#tessPreviewTitle"),
    chip: chip(),
    stage: ["Empty", "Loading", "Error", "Wall"].filter((name) => shown(`#tess${name}State`)),
    working: shown("#tessWorking"),
    wall: words("#tessWallReadout"),
    tiles: words("#tessGridReadout"),
    saveAll: usable("#tessSaveAllButton"),
    saveLabel: words("#tessSaveAllLabel"),
    stop: shown("#tessStopButton"),
    footnote: words("#tessSaveFootnote"),
  });
  const listed = () => $$("#tessProblemList li").map((item) => item.textContent);
  const warned = () => $$("#tessWarningList strong").map((item) => item.textContent);

  // Requests go to the studio app, unless the test keeps an answer back or
  // answers a save itself.
  const server = window.fetch;
  let holding = "";
  const held = [];
  const hold = (path) => { holding = path; };
  const release = async () => {
    held.splice(0).forEach((go) => go());
    await settle(0);
  };
  // While `save` is set the save routes are answered from it and no tile is
  // written: `start` answers Save all tiles, `statuses` each time the page asks
  // how far the save has got (the last of them over and over), `stop` the Stop
  // button. Left out, `statuses` are asked of the studio app.
  let save = null;
  const posted = [];
  const walled = [];
  const stops = [];
  const reply = ([body, status = 200]) => Promise.resolve(new Response(JSON.stringify(body), {
    status, headers: { "Content-Type": "application/json" },
  }));
  window.fetch = (url, init = {}) => {
    const path = String(url).split("?")[0];
    if (save && path === EXPORT) {
      posted.push(JSON.parse(init.body));
      return reply(save.start);
    }
    // The wall file a save sends into its folder (requested 2026-12-08).
    if (save && path.startsWith(`${EXPORT}/`) && path.endsWith("/wall-file")) {
      walled.push(path);
      return reply([{ written: "bump.clayline" }]);
    }
    if (save && path.startsWith(`${EXPORT}/`) && path.endsWith("/stop")) {
      stops.push({ method: init.method, path, body: init.body ?? null });
      return reply(save.stop);
    }
    if (save && path.startsWith(`${EXPORT}/`) && save.statuses) {
      return reply(save.statuses.length > 1 ? save.statuses.shift() : save.statuses[0]);
    }
    const answer = server(url, init);
    if (holding !== path) return answer;
    holding = "";
    return new Promise((resolve) => { held.push(() => resolve(answer)); });
  };

  const choose = async (name, base64) => {
    const input = $("#tessFileInput");
    input.files = [new File([Buffer.from(base64, "base64")], name)];
    input.dispatchEvent(new Event("change", { bubbles: true }));
    await settle(1000);
  };
  // A flat wall of a few small tiles cut from the bump, sized before the relief
  // loads so its first picture is a quick one. Loading sets Up to the rows
  // nearest to square, so the rows wanted are typed after it.
  const smallWall = async (columns, rows, width = 160) => {
    type("#tessWallWidth", width);
    type("#tessColumns", columns);
    click('input[name="tessDesign"][value="flat"]');
    await choose("bump.obj", BUMP);
    type("#tessRows", rows);
    await settle(1000);
  };
  // The wall's grid stands in a box 300 wide and 150 tall here, whatever the
  // wall's own shape: x runs across it and y down it.
  const point = (kind, x, y) => $("#tessWallGrid").firstElementChild
    .dispatchEvent(new MouseEvent(kind, { bubbles: true, clientX: x, clientY: y }));
  // Where a mark is drawn over the wall, in the wall's own millimetres.
  const marked = (kind) => {
    const mark = $(`#tessWallGrid .tess-tile-${kind}`);
    if (mark.getAttribute("visibility") !== "visible") return null;
    return ["x", "y", "width", "height"].map((side) => Number(mark.getAttribute(side)));
  };
  const card = () => ({
    shown: shown("#tessTileCard"),
    name: words("#tessTileName"),
    place: words("#tessTilePlace"),
    open: usable("#tessOpenTileButton"),
    save: usable("#tessSaveTileButton"),
    status: words("#tessTileStatus"),
    chosen: marked("chosen"),
    selected: wall.state().selected,
  });
  // A real save is written in real time while the page's clock is the test's:
  // each turn waits a moment for the tiles, then lets the page ask how far it has got.
  const saved = async () => {
    const deadline = Date.now() + 60000;
    while (wall.state().exporting && Date.now() < deadline) {
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 25);
      await settle(500);
    }
  };
  // Clayline keeps the last two reliefs it read. Two more, read since from
  // another window, leave it without the one this page has.
  const forgotten = async () => {
    for (const name of ["one.obj", "two.obj"]) {
      await server(`${RELIEF}?filename=${name}&flip=0&turns=0`, {
        method: "POST",
        headers: { "Content-Type": "application/octet-stream" },
        body: new File([Buffer.from(BUMP, "base64")], name),
      });
    }
  };

  // The potter is in Tessellations.
  click("#tessellationsModeButton");
"""


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _run(
    body: str, *, folder_panel: bool = False, studio_controls: bool = False, **constants: Any
) -> dict[str, Any]:
    constants = {"BUMP": _b64(bump_obj()), "FOLDER": FOLDER, "SHEET": SHEET, **constants}
    head = "".join(f"const {name} = {json.dumps(value)};\n" for name, value in constants.items())
    return run_page(
        head + _PAGE + body,
        tessellations=True,
        folder_panel=folder_panel,
        studio_controls=studio_controls,
    )


def _mm(length: float) -> str:
    """A length the way the panel writes it in a line of words: whole millimetres."""

    return f"{math.floor(length + 0.5):,}"


def _inches(length: float) -> str:
    """A length in millimetres the way a line of words gives it in inches: two places."""

    return f"{length / 25.4:,.2f}"


def _box(number: float, places: int) -> str:
    """A number the way a box holds it: so many places at most, and no zeros after them."""

    words = f"{number:.{places}f}"
    return words.rstrip("0").rstrip(".") if "." in words else words


def _short(number: float) -> str:
    """A proportion the way the panel writes it: one decimal place, none when it is 0."""

    return f"{number:.1f}".removesuffix(".0")


def _part(seen: dict[str, Any], *keys: str) -> dict[str, Any]:
    return {key: seen[key] for key in keys}


@pytest.fixture(scope="module", autouse=True)
def home(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """The potter's home folder, a scratch one here: nothing is ever saved into it."""

    folder = tmp_path_factory.mktemp("home")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("HOME", str(folder))
        yield folder
    assert list(folder.iterdir()) == []


@pytest.fixture(autouse=True)
def every_save_is_over() -> Iterator[None]:
    """No test leaves tiles still being written behind it."""

    yield
    for thread in threading.enumerate():
        if thread.name == "clayline-tessellations-save":
            thread.join(30.0)
            assert not thread.is_alive()


@pytest.fixture(scope="module")
def models(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The bump as a file, and one with a second bump on its back."""

    folder = tmp_path_factory.mktemp("models")
    (folder / "bump.obj").write_bytes(bump_obj())
    (folder / "two-faced.obj").write_bytes(bump_obj(back=3.0))
    return folder


@pytest.fixture(scope="module")
def bump(models: Path) -> rt.Relief:
    """The bump as the tile maker reads it: a slab 100 wide and 60 tall."""

    return rt.relief_from_mesh(models / "bump.obj")


# ------------------------------------------------------------ loading a relief


def test_loading_a_relief_names_it_plans_a_wall_and_offers_the_save(bump: rt.Relief) -> None:
    out = _run(
        r"""
  out.before = view();
  out.waiting = ["#tessWallHeight", "#tessTileWidth", "#tessTileHeight", "#tessReliefDepth"]
    .map(usable);
  await choose("bump.obj", BUMP);
  out.loaded = view();
  out.sizes = ["#tessWallHeight", "#tessTileWidth", "#tessTileHeight", "#tessReliefDepth"]
    .map(usable);
  out.turnRow = shown("#tessTurnRow");
  out.asked = jobs().map((job) => [job.wall_width_mm, job.columns, job.rows, job.design]);
  out.read = sent(RELIEF).map((request) => request.url);
  out.warned = warned();
  out.rails = $$("#tessRailList li").map((item) => item.textContent);
  toggle("#tessPrintFiles", false);
  out.tilesOnly = view().footnote;
  toggle("#tessPrintFiles", true);
  out.again = view().footnote;
"""
    )
    assert out["before"] == {
        "file": "No relief loaded",
        "facts": "The relief's shape on the wall appears once it loads.",
        "title": "No relief loaded",
        "chip": ["Empty"],
        "stage": ["Empty"],
        "working": False,
        "wall": "",
        "tiles": "",
        "saveAll": False,
        "saveLabel": "Save all tiles",
        "stop": False,
        "footnote": "Load a relief to begin.",
    }
    # The sizes worked out from the relief's shape wait for one.
    assert out["waiting"] == [False, False, False, False]
    assert out["sizes"] == [True, True, True, True]

    # A slab 100 by 60 on the wall a new job starts as: 914.4 wide, six tiles across.
    # It is 548.64 tall, and four rows leave its tiles nearest to square. The wall's
    # size is the clay's own, so the 3 mm gaps come out between the tiles only:
    # five across leave tiles 149.9 wide, three up leave them 134.91 tall.
    depth = bump.depth_per_width
    assert out["loaded"] == {
        "file": "bump.obj",
        "facts": f"1.7 times as wide as it is tall · relief {_short(100 * depth)}% of its width",
        "title": "bump · 6 × 4 tiles",
        "chip": ["Ready", "exact"],
        "stage": ["Wall"],
        "working": False,
        "wall": f"914.4 × 548.6 mm on the wall · relief {_mm(914.4 * depth)} mm deep",
        "tiles": "24 tiles · each 150 × 135 mm fired",
        "saveAll": True,
        "saveLabel": "Save all tiles",
        "stop": False,
        "footnote": f"24 tiles and their print files {INTO_A_NEW_FOLDER}",
    }
    # A model can be faced the other way and turned; it was read once and planned once.
    assert out["turnRow"] is True
    assert out["read"] == ["/api/tessellations/relief?filename=bump.obj&flip=0&turns=0"]
    assert out["asked"] == [[914.4, 6, 4, "cleat"]]
    # A cleat tile hangs on a rail, one rail a row. The list says how high each
    # rail's top edge goes, measured up from the bottom of the wall.
    made = rt.plan_wall(bump, rt.TileJob(wall_width_mm=914.4, columns=6, rows=4))
    edges = rt.wall_facts(made)["rail"]["top_edges_fired"]
    assert out["rails"] == [f"Row {row}: {_mm(edge)} mm" for row, edge in enumerate(edges, 1)]
    # An unset shrinkage is a reminder in the backing controls, not a wall defect.
    assert out["warned"] == []
    # The line says what Save all tiles will write, with Print files on and off.
    assert out["tilesOnly"] == f"24 files {INTO_A_NEW_FOLDER}"
    assert out["again"] == f"24 tiles and their print files {INTO_A_NEW_FOLDER}"


# Mesh Mode's Upload reads a picture with the browser's FileReader, which node
# does not have. This one hands over the picture's own bytes, so the studio app
# reads the real picture.
_READ_PICTURE = r"""
  globalThis.FileReader = class {
    readAsDataURL() {
      this.result = `data:image/png;base64,${PICTURE}`;
      queueMicrotask(() => this.onload?.());
    }
  };
"""


def test_a_picture_goes_on_a_blank_wall_of_its_proportions_as_an_image() -> None:
    """Requested 2026-12-06: a picture opened at the top is an Image, with its settings to use."""

    out = _run(
        _READ_PICTURE
        + r"""
  type("#tessWallWidth", 120);
  type("#tessColumns", 2);
  click('input[name="tessDesign"][value="flat"]');
  const zone = $("#tessDropZone");
  zone.dispatchEvent(new Event("dragover", { bubbles: true }));
  out.dragging = zone.classList.contains("is-dragging");
  const picture = new File([Buffer.from(PICTURE, "base64")], "shade.png");
  zone.dispatchEvent(new Event("drop", { bubbles: true, dataTransfer: { files: [picture] } }));
  out.dropped = zone.classList.contains("is-dragging");
  out.opening = { ...view(), label: words("#tessLoadingLabel") };
  await settle(1000);
  out.loaded = view();
  out.read = sent(RELIEF).length;
  out.uploaded = sent("/api/images/upload").length;
  out.images = page.patternObject().images.map((image) => ({
    name: image.name, enabled: image.enabled, placement: image.placement,
    width: image.width_mm, height: image.height_mm,
    around: image.offset_around_deg, up: image.offset_height_mm, turned: image.rotation_deg,
  }));
  out.wall = {
    blankHeight: wall.state().blankHeight, on: $("#tessPattern").checked,
    panels: shown("#tessPatternHost"), size: wall.wallPrintedSize(),
  };
  out.asked = bodies(PLAN).at(-1);
  out.planned = jobs().length;
  // The clay shrinks: the wall is printed larger, and the Image fitted to it follows.
  type("#tessShrinkage", 20);
  await settle(1000);
  const image = page.patternObject().images[0];
  out.shrunk = {
    size: wall.wallPrintedSize(),
    image: [image.width_mm, image.height_mm],
    asked: bodies(PLAN).at(-1).pattern.images.map((sent) => [sent.width_mm, sent.height_mm]),
    printed: wall.state().plan.facts.wall_printed,
    chip: view().chip,
  };
""",
        PICTURE=_b64(light_over_dark_png()),
    )
    assert out["dragging"] is True and out["dropped"] is False
    # While the picture is read the stage says so.
    opening = out["opening"]
    assert opening["chip"] == ["Reading…", "transient"] and opening["stage"] == ["Loading"]
    assert opening["label"] == "Opening the picture…"

    # A picture 24 across and 16 down, on a wall 120 wide: a blank wall 80 tall.
    # One 3 mm gap between its two tiles leaves each 58.5 wide, and the one row
    # is the wall's height. The picture is never read as a relief.
    loaded = out["loaded"]
    assert loaded["file"] == "New blank relief" and loaded["facts"] == BLANK_FACTS
    assert loaded["title"] == "Blank relief · 2 × 1 tiles"
    assert loaded["chip"] == ["Ready", "exact"] and loaded["saveAll"] is True
    assert loaded["wall"] == "120 × 80 mm on the wall"
    assert loaded["tiles"] == "2 tiles · each 59 × 80 mm fired"
    assert out["read"] == 0 and out["uploaded"] == 1

    # It is one of Mesh Mode's Images, on, placed once, and stretched over the
    # whole wall, with Weaves and Images on and their panels showing.
    assert out["images"] == [
        {
            "name": "shade.png",
            "enabled": True,
            "placement": "once",
            "width": 120,
            "height": 80,
            "around": 0,
            "up": 0,
            "turned": 0,
        }
    ]
    assert out["wall"] == {
        "blankHeight": 80,
        "on": True,
        "panels": True,
        "size": {"width_mm": 120, "height_mm": 80},
    }
    # The wall is asked for once, as a blank wall carrying that Image.
    assert out["planned"] == 1
    asked = out["asked"]
    assert asked["blank"] == {"height_mm": 80} and "relief_id" not in asked
    assert [(image["width_mm"], image["height_mm"]) for image in asked["pattern"]["images"]] == [
        (120, 80)
    ]

    # Clay that shrinks 20% is printed a quarter larger, and so is the Image.
    shrunk = out["shrunk"]
    assert shrunk["size"] == {"width_mm": pytest.approx(150), "height_mm": pytest.approx(100)}
    assert shrunk["image"] == pytest.approx([150, 100])
    assert shrunk["asked"] == [pytest.approx([150, 100])]
    assert shrunk["printed"] == pytest.approx([150, 100])
    assert shrunk["chip"] == ["Ready", "exact"]


def test_a_picture_that_cannot_go_on_a_wall_says_why_and_takes_nothing() -> None:
    out = _run(
        r"""
  await smallWall(2, 1);
  out.before = view();
  // Mesh Mode turns the picture down with a sentence of its own.
  const meshMode = window.claylineWeaveMode;
  window.claylineWeaveMode = {
    ...meshMode,
    addPictureImage: () => Promise.reject(
      new Error("Three Images is the most. Remove one to add another.")),
  };
  await choose("shade.png", PICTURE);
  window.claylineWeaveMode = meshMode;
  out.refused = { ...view(), message: words("#tessErrorMessage"), relief: wall.state().relief };
  type("#tessColumns", 3);
  await settle(1000);
  out.back = view();
""",
        PICTURE=_b64(light_over_dark_png()),
    )
    refused = out["refused"]
    assert refused["chip"] == ["Not read", "error"] and refused["stage"] == ["Error"]
    assert refused["message"] == "Three Images is the most. Remove one to add another."
    # The wall already loaded is still the one there.
    assert refused["file"] == "bump.obj" and refused["relief"]["filename"] == "bump.obj"
    assert refused["saveAll"] is False and refused["footnote"] == FIX_FIRST
    assert out["back"]["chip"] == ["Ready", "exact"]
    assert out["back"]["title"] == "bump · 3 × 1 tiles"


def test_a_file_that_is_not_a_relief_is_refused_and_the_wall_comes_back_with_a_change() -> None:
    out = _run(
        r"""
  await choose("notes.txt", Buffer.from("some words").toString("base64"));
  out.nothingYet = { ...view(), message: words("#tessErrorMessage") };
  await smallWall(2, 1);
  out.wall = view();
  await choose("notes.txt", Buffer.from("some words").toString("base64"));
  out.refused = { ...view(), message: words("#tessErrorMessage"), listed: listed() };
  type("#tessColumns", 3);
  await settle(1000);
  out.back = view();
"""
    )
    sentence = (
        "Clayline couldn't read that file as a relief. "
        "Choose an STL, OBJ, PLY or 3MF model, or a picture."
    )
    nothing = out["nothingYet"]
    assert nothing["chip"] == ["Not read", "error"] and nothing["stage"] == ["Error"]
    assert nothing["message"] == sentence
    assert nothing["file"] == "No relief loaded" and nothing["saveAll"] is False
    assert nothing["footnote"] == "Load a relief to begin."

    assert out["wall"]["chip"] == ["Ready", "exact"]
    # Nothing is taken from a file that could not be read: the bump is still the relief.
    refused = out["refused"]
    assert refused["chip"] == ["Not read", "error"] and refused["stage"] == ["Error"]
    assert refused["message"] == sentence and refused["listed"] == []
    assert refused["file"] == "bump.obj"
    assert refused["saveAll"] is False and refused["footnote"] == FIX_FIRST
    back = out["back"]
    assert back["chip"] == ["Ready", "exact"] and back["stage"] == ["Wall"]
    assert back["title"] == "bump · 3 × 1 tiles" and back["saveAll"] is True


def test_a_relief_that_is_slow_to_read_never_replaces_one_chosen_after_it() -> None:
    out = _run(
        r"""
  type("#tessWallWidth", 120);
  type("#tessColumns", 2);
  click('input[name="tessDesign"][value="flat"]');
  // The bump is chosen, and Clayline is slow to read it.
  hold(RELIEF);
  await choose("bump.obj", BUMP);
  out.reading = { ...view(), label: words("#tessLoadingLabel"), keptBack: held.length };
  // Another model is chosen meanwhile, and read.
  await choose("two-faced.obj", TWO_FACED);
  out.newer = view();
  await release();
  await settle(1000);
  out.after = view();
  out.read = sent(RELIEF).map((request) => request.url.split("?")[1].split("&")[0]);
  out.planned = jobs().length;
""",
        TWO_FACED=_b64(bump_obj(back=3.0)),
    )
    reading = out["reading"]
    assert reading["keptBack"] == 1
    assert reading["chip"] == ["Reading…", "transient"] and reading["stage"] == ["Loading"]
    assert reading["label"] == "Reading the relief…"
    assert reading["footnote"] == "Reading the relief…"
    assert reading["file"] == "No relief loaded" and reading["saveAll"] is False

    newer = out["newer"]
    assert newer["file"] == "two-faced.obj" and newer["title"] == "two-faced · 2 × 1 tiles"
    assert newer["chip"] == ["Ready", "exact"] and newer["saveAll"] is True
    # The bump's answer lands last and changes nothing: the newer model is still
    # the relief, and its wall the only one that was planned.
    assert out["read"] == ["filename=bump.obj", "filename=two-faced.obj"]
    assert out["after"] == newer
    assert out["planned"] == 1


def test_a_model_is_faced_the_other_way_and_turned_on_the_wall(models: Path) -> None:
    out = _run(
        r"""
  type("#tessWallWidth", 160);
  type("#tessColumns", 2);
  click('input[name="tessDesign"][value="flat"]');
  const pressed = () => $("#tessFlipButton").getAttribute("aria-pressed");
  const seen = () => ({ ...view(), pressed: pressed(), warned: warned() });
  await choose("two-faced.obj", TWO_FACED);
  out.front = seen();
  click("#tessFlipButton");
  await settle(1000);
  out.back = seen();
  click("#tessTurnButton");
  await settle(1000);
  out.turned = seen();
  out.read = sent(RELIEF).map((request) => request.url.split("&").slice(1).join("&"));
""",
        TWO_FACED=_b64(bump_obj(back=3.0)),
    )
    no_flat_back = (
        "This model has no flat back, so Clayline reads the side it faces. "
        "Use Face the other way if the wall shows the wrong side."
    )

    def facts(relief: rt.Relief, shape: str) -> str:
        return f"{shape} · relief {_short(100 * relief.depth_per_width)}% of its width. " + (
            no_flat_back
        )

    path = models / "two-faced.obj"
    front, back = rt.relief_from_mesh(path), rt.relief_from_mesh(path, flip=True)
    turned = rt.relief_from_mesh(path, flip=True, turns=1)
    assert back.depth_per_width < 0.5 * front.depth_per_width

    assert out["front"]["facts"] == facts(front, "1.7 times as wide as it is tall")
    assert out["front"]["pressed"] == "false" and "No flat back" in out["front"]["warned"]
    assert out["front"]["title"] == "two-faced · 2 × 1 tiles"
    # The other side's bump is the shallower one, and the button stays pressed.
    assert out["back"]["facts"] == facts(back, "1.7 times as wide as it is tall")
    assert out["back"]["pressed"] == "true" and out["back"]["chip"] == ["Ready", "exact"]
    assert out["back"]["wall"] == (
        f"160 × 96 mm on the wall · relief {_mm(160 * back.depth_per_width)} mm deep"
    )
    # A quarter turn stands the slab on end: 160 wide is now 267 tall, and three
    # rows leave its tiles nearest to square.
    assert out["turned"]["facts"] == facts(turned, "1.7 times as tall as it is wide")
    assert out["turned"]["title"] == "two-faced · 2 × 3 tiles"
    assert out["turned"]["tiles"] == "6 tiles · each 79 × 87 mm fired"
    assert out["turned"]["pressed"] == "true" and out["turned"]["chip"] == ["Ready", "exact"]
    # The same file is sent again for each facing.
    assert out["read"] == ["flip=0&turns=0", "flip=1&turns=0", "flip=1&turns=1"]


# ----------------------------------------------------------- changing the wall


def test_the_wall_is_planned_again_and_its_readouts_follow_each_change(bump: rt.Relief) -> None:
    out = _run(
        r"""
  await smallWall(2, 1);
  const boxes = () => ["WallWidth", "WallHeight", "Columns", "Rows", "TileWidth", "TileHeight"]
    .map((name) => $(`#tess${name}`).value);
  const change = async (box, value) => {
    const before = jobs().length;
    type(box, value);
    await settle(1000);
    return {
      asked: jobs().slice(before).map((job) => [job.wall_width_mm, job.columns, job.rows]),
      ...view(),
      boxes: boxes(),
    };
  };
  out.start = { ...view(), boxes: boxes() };
  out.steps = [
    await change("#tessWallWidth", 200),
    await change("#tessColumns", 4),
    await change("#tessRows", 2),
    await change("#tessTileWidth", 100),
    await change("#tessTileHeight", 60),
    await change("#tessWallHeight", 150),
    await change("#tessShrinkage", 10),
  ];
"""
    )

    def deep(width: float) -> str:
        return f"relief {_mm(width * bump.depth_per_width)} mm deep"

    # What the tile maker prints for clay that shrinks 10%: the last change below.
    shrunk = rt.plan_wall(
        bump,
        rt.TileJob(wall_width_mm=250.0, columns=4, rows=2, design="flat", shrinkage_percent=10.0),
    )
    assert shrunk.ok, shrunk.problems
    printed = " × ".join(_mm(side) for side in rt.wall_facts(shrunk)["tile_printed"])

    start = out["start"]
    assert start["title"] == "bump · 2 × 1 tiles" and start["chip"] == ["Ready", "exact"]
    assert start["wall"] == f"160 × 96 mm on the wall · {deep(160)}"
    # The wall's size is the clay's own, edge to edge. Two tiles across share
    # one 3 mm gap, so each is 78.5 wide; one row is the whole 96 tall.
    assert start["tiles"] == "2 tiles · each 79 × 96 mm fired"
    assert start["boxes"] == ["160", "96", "2", "1", "78.5", "96"]

    # What was typed; the wall asked for (width, across, up); what the panel then reads;
    # and its boxes: Width, Height, Across, Up, Tile width, Tile height.
    expected = [
        (
            "a wall 200 wide",
            [200, 2, 1],
            ("bump · 2 × 1 tiles", "200 × 120", "2 tiles · each 99 × 120 mm fired"),
            ["200", "120", "2", "1", "98.5", "120"],
        ),
        (
            # Three gaps between four tiles: 191 mm of clay, 47.75 a tile.
            "four tiles across",
            [200, 4, 1],
            ("bump · 4 × 1 tiles", "200 × 120", "4 tiles · each 48 × 120 mm fired"),
            ["200", "120", "4", "1", "47.8", "120"],
        ),
        (
            "two rows",
            [200, 4, 2],
            ("bump · 4 × 2 tiles", "200 × 120", "8 tiles · each 48 × 59 mm fired"),
            ["200", "120", "4", "2", "47.8", "58.5"],
        ),
        (
            # A tile size keeps the count and sizes the wall (requested 2026-12-06):
            # four tiles 100 wide and the three 3 mm gaps between them make a wall
            # 409 wide. The relief keeps its proportions, so it is 245.4 tall.
            "a tile 100 wide",
            [409, 4, 2],
            ("bump · 4 × 2 tiles", "409 × 245.4", "8 tiles · each 100 × 121 mm fired"),
            ["409", "245.4", "4", "2", "100", "121.2"],
        ),
        (
            # Two rows 60 tall and one gap make a wall 123 tall, so 205 wide, and
            # the tile width follows: four across are 49 each.
            "a tile 60 tall",
            [205, 4, 2],
            ("bump · 4 × 2 tiles", "205 × 123", "8 tiles · each 49 × 60 mm fired"),
            ["205", "123", "4", "2", "49", "60"],
        ),
        (
            # The relief keeps its proportions, so a wall 150 tall is 250 wide.
            "a wall 150 tall",
            [250, 4, 2],
            ("bump · 4 × 2 tiles", "250 × 150", "8 tiles · each 60 × 74 mm fired"),
            ["250", "150", "4", "2", "60.3", "73.5"],
        ),
        (
            # The fired sizes stay, and the tiles line adds the size each is printed.
            "clay that shrinks 10%",
            [250, 4, 2],
            (
                "bump · 4 × 2 tiles",
                "250 × 150",
                f"8 tiles · each 60 × 74 mm fired · printed {printed} mm",
            ),
            ["250", "150", "4", "2", "60.3", "73.5"],
        ),
    ]
    assert len(out["steps"]) == len(expected)
    for step, (typed, asked, (title, size, tiles), boxes) in zip(
        out["steps"], expected, strict=True
    ):
        # Each change is planned once, and the wall that comes back is ready to save.
        assert step["asked"] == [pytest.approx(asked)], typed
        assert step["title"] == title, typed
        assert step["wall"] == f"{size} mm on the wall · {deep(asked[0])}", typed
        assert step["tiles"] == tiles, typed
        assert step["boxes"] == boxes, typed
        assert step["chip"] == ["Ready", "exact"] and step["saveAll"] is True, typed
        count = asked[1] * asked[2]
        assert step["footnote"] == f"{count} tiles and their print files {INTO_A_NEW_FOLDER}", typed


def test_typing_asks_for_the_wall_once_the_keys_have_been_still() -> None:
    out = _run(
        r"""
  await smallWall(2, 1);
  const key = (box, value) => {
    $(box).value = String(value);
    $(box).dispatchEvent(new Event("input", { bubbles: true }));
  };
  const before = jobs().length;
  key("#tessColumns", 3);
  out.typing = view();
  await settle(300);
  key("#tessColumns", 4);
  await settle(300);
  out.stillTyping = jobs().length - before;
  await settle(100);
  out.asked = jobs().slice(before).map((job) => job.columns);
  out.still = view();
"""
    )
    # While the keys are moving the wall on screen is out of date and cannot be saved.
    assert out["typing"]["chip"] == ["Working…", "transient"]
    assert out["typing"]["working"] is True and out["typing"]["saveAll"] is False
    assert out["stillTyping"] == 0
    # Only the number the keys came to rest on is asked for.
    assert out["asked"] == [4]
    assert out["still"]["chip"] == ["Ready", "exact"] and out["still"]["saveAll"] is True
    assert out["still"]["title"] == "bump · 4 × 1 tiles"


def test_a_late_answer_for_an_older_wall_never_replaces_a_newer_one() -> None:
    out = _run(
        r"""
  await smallWall(2, 1);
  const picture = () => $("#tessWallPicture").getAttribute("src");
  // Four across is asked for, and its answer is slow to come.
  hold(PLAN);
  type("#tessColumns", 4);
  await settle(1000);
  out.waiting = view();
  out.keptBack = held.length;
  // Three across is asked for meanwhile, and answered.
  type("#tessColumns", 3);
  await settle(1000);
  out.newer = view();
  const drawn = picture();
  await release();
  await settle(1000);
  out.after = view();
  out.samePicture = picture() === drawn;
  out.plan = wall.state().plan.facts.columns;
  out.asked = jobs().map((job) => job.columns);
"""
    )
    assert out["keptBack"] == 1
    # Until an answer comes the old wall stands, marked as out of date.
    waiting = out["waiting"]
    assert waiting["chip"] == ["Working…", "transient"] and waiting["working"] is True
    assert waiting["saveAll"] is False and waiting["tiles"].startswith("2 tiles")

    newer = out["newer"]
    assert newer["chip"] == ["Ready", "exact"] and newer["saveAll"] is True
    assert newer["title"] == "bump · 3 × 1 tiles" and newer["tiles"].startswith("3 tiles")
    assert newer["footnote"] == f"3 tiles and their print files {INTO_A_NEW_FOLDER}"
    # The slow answer lands last and changes nothing.
    assert out["asked"] == [2, 4, 3]
    assert out["after"] == newer
    assert out["samePicture"] is True and out["plan"] == 3


def test_in_inches_the_boxes_and_the_lines_follow_and_a_typed_size_is_inches(
    bump: rt.Relief,
) -> None:
    out = _run(
        r"""
  await smallWall(2, 1);
  const seen = () => ({
    ...view(),
    boxes: ["WallWidth", "WallHeight", "TileWidth", "TileHeight", "Joint", "ReliefDepth"]
      .map((name) => $(`#tess${name}`).value),
    widthIsNamed: $("#tessWallWidth").parentNode.querySelector("span").textContent,
    planned: jobs().length,
    width: wall.state().job.wall_width_mm,
    rows: wall.state().job.rows,
    // The coil the last plan was asked for: Mesh Mode's, in millimetres.
    coil: jobs().at(-1).coil_mm,
  });
  out.millimetres = seen();
  click('[data-unit-choice="in"]');
  await settle(1000);
  out.inches = seen();
  // A wall eight inches wide.
  type("#tessWallWidth", 8);
  await settle(1000);
  out.typed = seen();
  // Tiles two inches tall: the one row stays and the wall fits it.
  type("#tessTileHeight", 2);
  await settle(1000);
  out.tile = seen();
  click('[data-unit-choice="mm"]');
  await settle(1000);
  out.back = seen();
""",
        studio_controls=True,
    )
    depth = bump.depth_per_width

    # Boxes: Width, Height, Tile width, Tile height, Gap, Relief depth.
    start = out["millimetres"]
    assert start["wall"] == f"160 × 96 mm on the wall · relief {_mm(160 * depth)} mm deep"
    assert start["tiles"] == "2 tiles · each 79 × 96 mm fired"
    assert start["boxes"] == ["160", "96", "78.5", "96", "3", _box(160 * depth, 1)]
    assert start["widthIsNamed"] == "Width (mm)"

    # The same wall read in inches: nothing is planned again.
    inches = out["inches"]
    assert inches["planned"] == start["planned"] and inches["width"] == 160
    assert inches["wall"] == (
        f"{_inches(160)} × {_inches(96)} in on the wall · relief {_inches(160 * depth)} in deep"
    )
    assert inches["tiles"] == f"2 tiles · each {_inches(78.5)} × {_inches(96)} in fired"
    # Every box reads to three places in inches, worked out or typed
    # (requested 2026-12-08).
    assert inches["boxes"] == [
        _box(160 / 25.4, 3),
        _box(96 / 25.4, 3),
        _box(78.5 / 25.4, 3),
        _box(96 / 25.4, 3),
        _box(3 / 25.4, 3),
        _box(160 * depth / 25.4, 3),
    ]
    assert inches["widthIsNamed"] == "Width (in)"
    assert inches["chip"] == ["Ready", "exact"] and inches["saveAll"] is True

    # Eight typed in the Width box is eight inches: 203.2 mm, and 121.92 tall.
    typed = out["typed"]
    assert typed["width"] == pytest.approx(203.2) and typed["planned"] == start["planned"] + 1
    assert typed["wall"] == (
        f"8.00 × 4.80 in on the wall · relief {_inches(203.2 * depth)} in deep"
    )
    # Two tiles share one 3 mm gap: 100.1 mm each, and the one row is the wall's height.
    assert typed["tiles"] == f"2 tiles · each {_inches(100.1)} × {_inches(121.92)} in fired"
    assert typed["boxes"][:4] == ["8", "4.8", _box(100.1 / 25.4, 3), _box(121.92 / 25.4, 3)]
    # Mesh Mode's coil box reads inches now, and the plan still gets 5 mm.
    assert typed["coil"] == start["coil"] == 5

    # A tile two inches tall keeps the one row, so the wall is 50.8 mm tall
    # and, in the relief's proportions, 84.67 wide (requested 2026-12-06).
    tall = 50.8
    wide = tall / 0.6
    tile = out["tile"]
    assert tile["rows"] == 1 and tile["title"] == "bump · 2 × 1 tiles"
    assert tile["width"] == pytest.approx(wide)
    assert tile["planned"] == typed["planned"] + 1 and tile["coil"] == 5
    assert tile["tiles"] == f"2 tiles · each {_inches((wide - 3) / 2)} × {_inches(tall)} in fired"
    assert tile["boxes"][:4] == [
        _box(wide / 25.4, 3),
        _box(tall / 25.4, 3),
        _box((wide - 3) / 2 / 25.4, 3),
        _box(tall / 25.4, 3),
    ]
    assert tile["chip"] == ["Ready", "exact"]

    # Back in millimetres the wall is the one sized in inches.
    back = out["back"]
    assert back["planned"] == tile["planned"] and back["width"] == pytest.approx(wide)
    assert back["wall"] == f"85 × 51 mm on the wall · relief {_mm(wide * depth)} mm deep"
    assert back["tiles"] == "2 tiles · each 41 × 51 mm fired"
    assert back["boxes"] == ["84.67", "50.8", "40.8", "50.8", "3", _box(wide * depth, 1)]
    assert back["widthIsNamed"] == "Width (mm)"


def test_reset_puts_every_setting_of_the_wall_back_and_keeps_the_relief() -> None:
    out = _run(
        r"""
  await smallWall(2, 2);
  type("#tessShrinkage", 12);
  type("#tessReliefDepth", 8);
  await settle(1000);
  const seen = () => ({
    ...view(),
    boxes: ["WallWidth", "Columns", "Rows", "Shrinkage"].map((name) => $(`#tess${name}`).value),
    design: $('input[name="tessDesign"]:checked').value,
    depth: words("#tessReliefDepthFollow"),
    read: sent(RELIEF).length,
  });
  out.changed = seen();
  const before = jobs().length;
  click("#tessResetButton");
  await settle(1000);
  out.reset = seen();
  out.asked = jobs().slice(before).map((job) => [
    job.wall_width_mm, job.columns, job.rows, job.design, job.shrinkage_percent,
    job.relief_depth_mm,
  ]);
"""
    )
    changed = out["changed"]
    assert changed["boxes"] == ["160", "2", "2", "12"] and changed["design"] == "flat"
    assert changed["depth"] == "custom" and changed["title"] == "bump · 2 × 2 tiles"

    # A new job starts as a wall 914.4 wide, six cleat tiles across and four up,
    # with no shrinkage typed and the relief at its own depth.
    reset = out["reset"]
    assert out["asked"] == [[914.4, 6, 4, "cleat", 0, None]]
    assert reset["boxes"] == ["914.4", "6", "4", "0"] and reset["design"] == "cleat"
    assert reset["depth"] == "auto"
    # The relief is the one already loaded, and it is not read again.
    assert reset["file"] == "bump.obj" and reset["read"] == changed["read"] == 1
    assert reset["title"] == "bump · 6 × 4 tiles"
    assert reset["chip"] == ["Ready", "exact"] and reset["saveAll"] is True


def test_a_wall_the_tile_maker_cannot_make_is_not_ready_until_the_setting_is_fixed(
    bump: rt.Relief,
) -> None:
    out = _run(
        r"""
  type("#tessWallWidth", 160);
  type("#tessColumns", 2);
  await choose("bump.obj", BUMP);
  out.ready = view();
  const design = () => ({
    ...view(), warned: warned(), listed: listed(),
    said: $$("#tessWarningList p").map((item) => item.textContent),
    radio: $('input[name="tessDesign"]:checked').value,
    madeFlat: shown("#tessDesignMadeFlat"),
    rails: $$("#tessRailList li").length,
    built: wall.state().plan?.facts?.design ?? null,
    asked: wall.state().plan?.facts?.design_asked ?? null,
  });
  type("#tessRows", 2);
  await settle(1000);
  out.flat = design();
  out.fit = words('[data-fix="rows"]');
  click('[data-fix="rows"]');
  await settle(1000);
  out.corrected = design();
  type("#tessRows", 5);
  await settle(1000);
  out.tooShort = {
    ...view(), listed: listed(), message: words("#tessErrorMessage"),
    heading: words("#tessErrorTitle"),
  };
  click("#tessSaveAllButton");
  await settle(1000);
  out.saves = sent(EXPORT).length;
  type("#tessRows", 1);
  await settle(1000);
  out.fixed = design();
  type("#tessColumns", 0);
  await settle(1000);
  out.none = { ...view(), listed: listed() };
"""
    )
    # A cleat tile, as a new job starts: one row of tiles 96 tall hangs on its rail.
    assert out["ready"]["chip"] == ["Ready", "exact"] and out["ready"]["saveAll"] is True

    # Two rows on a wall 96 tall are 46.5 each, too short for the rail. The
    # tiles are made flat and the wall is ready, with a warning that says why
    # (requested 2026-12-06).
    made = rt.plan_wall(bump, rt.TileJob(wall_width_mm=160.0, columns=2, rows=2, design="cleat"))
    assert made.ok and len(made.warnings) == 1
    flat = out["flat"]
    assert flat["chip"] == ["Ready", "exact"] and flat["saveAll"] is True
    assert flat["listed"] == [] and flat["title"] == "bump · 2 × 2 tiles"
    assert flat["warned"] == ["Cleat won’t fit"]
    assert flat["said"] == [
        "This rail needs tiles at least 61 mm tall. These are 46.5 mm tall. "
        "The backs will print flat."
    ]
    # The cleat stays chosen; the note under it says these tiles are flat.
    assert flat["radio"] == "cleat" and flat["madeFlat"] is True and flat["rails"] == 0
    assert flat["built"] == "flat" and flat["asked"] == "cleat"
    assert out["fit"] == "Use 1 row"
    assert out["corrected"]["built"] == "cleat" and out["corrected"]["rails"] == 1

    # Five rows are 16.8 each: too short to print at all, flat or not.
    short_rows = rt.plan_wall(
        bump, rt.TileJob(wall_width_mm=160.0, columns=2, rows=5, design="cleat")
    )
    assert len(short_rows.problems) == 1 and "too small to print" in short_rows.problems[0]
    short = out["tooShort"]
    assert short["chip"] == ["Not ready", "warning"] and short["stage"] == ["Error"]
    assert short["heading"] == "This wall can't be made yet"
    assert short["message"] == "Change the settings on the left and the wall comes back."
    assert short["listed"] == list(short_rows.problems)
    assert short["saveAll"] is False and short["footnote"] == FIX_FIRST
    # The wall was worked out, so its numbers are still there to read.
    assert short["title"] == "bump · 2 × 5 tiles"
    assert short["tiles"] == "10 tiles · each 79 × 17 mm fired"
    assert out["saves"] == 0

    # One row hangs on its rail again: no warning or status note.
    fixed = out["fixed"]
    assert fixed["chip"] == ["Ready", "exact"] and fixed["stage"] == ["Wall"]
    assert fixed["saveAll"] is True
    assert fixed["footnote"] == f"2 tiles and their print files {INTO_A_NEW_FOLDER}"
    assert fixed["madeFlat"] is False and fixed["warned"] == []
    assert fixed["rails"] == 1 and fixed["built"] == fixed["asked"] == "cleat"

    # A number its box does not take is listed the same way, by the box's own name.
    none = out["none"]
    assert none["chip"] == ["Not ready", "warning"] and none["saveAll"] is False
    assert none["listed"] == ["Across must be a whole number from 1 to 200."]


LEDGE_HINT = (
    "A square notch along the back hooks over a plain wooden strip with square edges. "
    "One strip carries a whole row."
)
FLAT_HINT = (
    "A flat back with nothing on it, ready for a magnet or a hanger. Each tile hangs on its own."
)


def test_a_ledge_tile_hangs_on_a_plain_strip_and_a_flat_one_has_no_rail(
    bump: rt.Relief,
) -> None:
    """Requested 2026-12-06: a ledge tile beside the cleat."""

    out = _run(
        r"""
  await smallWall(2, 1);
  const seen = () => ({
    ...view(), warned: warned(),
    hint: words("#tessDesignHint"),
    radio: $('input[name="tessDesign"]:checked').value,
    railFields: shown("#tessRailFields"),
    clearance: shown("#tessRailClearanceField"),
    advanced: shown("#tessRailAdvanced"),
    lean: !$("#tessLean").closest("label").hidden,
    caution: shown("#tessShrinkageCaution"),
    madeFlat: shown("#tessDesignMadeFlat"),
    rails: $$("#tessRailList li").map((item) => item.textContent),
    asked: jobs().at(-1).design,
    built: wall.state().plan.facts.design,
  });
  out.flat = seen();
  click('input[name="tessDesign"][value="ledge"]');
  await settle(1000);
  out.ledge = seen();
  type("#tessShrinkage", 12);
  await settle(1000);
  out.shrinks = seen();
  click('input[name="tessDesign"][value="flat"]');
  await settle(1000);
  out.flatAgain = seen();
"""
    )
    # A flat tile has no rail to set, but how far a layer may lean is still there.
    flat = out["flat"]
    assert flat["hint"] == FLAT_HINT and flat["radio"] == "flat"
    assert (flat["railFields"], flat["clearance"]) == (False, False)
    assert flat["advanced"] is True and flat["lean"] is True
    assert flat["rails"] == [] and flat["warned"] == [] and flat["caution"] is False

    # The ledge is asked for and built, and its strip is listed a row at a time.
    made = rt.plan_wall(bump, rt.TileJob(wall_width_mm=160.0, columns=2, rows=1, design="ledge"))
    assert made.ok and not made.warnings
    edges = rt.wall_facts(made)["rail"]["top_edges_fired"]
    ledge = out["ledge"]
    assert ledge["hint"] == LEDGE_HINT and ledge["radio"] == "ledge"
    assert ledge["asked"] == ledge["built"] == "ledge" and ledge["madeFlat"] is False
    assert (ledge["railFields"], ledge["clearance"], ledge["advanced"]) == (True, True, True)
    assert ledge["rails"] == [f"Row {row + 1}: {_mm(edge)} mm" for row, edge in enumerate(edges)]
    assert ledge["chip"] == ["Ready", "exact"] and ledge["saveAll"] is True
    # Its hook fires too small at 0 shrinkage, as a cleat's does.
    assert ledge["warned"] == [] and ledge["caution"] is True

    shrinks = out["shrinks"]
    assert shrinks["warned"] == [] and shrinks["caution"] is False
    assert shrinks["built"] == "ledge" and len(shrinks["rails"]) == 1

    flat_again = out["flatAgain"]
    assert flat_again["hint"] == FLAT_HINT and flat_again["built"] == "flat"
    assert (flat_again["railFields"], flat_again["clearance"]) == (False, False)
    assert flat_again["advanced"] is True and flat_again["rails"] == []


def tallest_words(design: str, tallest: float, thinnest: float, *, inches: bool = False) -> str:
    """What the line under the rail boxes adds while the tiles hang (requested
    2026-12-08): the tallest rail every tile that hangs keeps its hook on, rounded down,
    and for a cleat the thinnest rail its sloped hook sits on, rounded up."""

    def said(mm: float, rounding: Any) -> str:
        if inches:
            return f"{rounding(mm / 25.4 * 100.0) / 100.0:.2f} in"
        return f"{rounding(mm * 2.0) / 2.0:g} mm"

    most = said(tallest + 1e-6, math.floor)
    wood, held = ("strip", "notch") if design == "ledge" else ("rail", "hook")
    words = f" Every tile that hangs by its {held} keeps it on a {wood} up to {most} tall"
    if design == "cleat" and thinnest > 0:
        words += f"; a sloped hook needs a rail only {said(thinnest - 1e-6, math.ceil)} out"
    return words + "."


def test_the_rail_boxes_are_named_for_the_hanger_and_say_what_it_needs(
    bump: rt.Relief,
) -> None:
    """Requested 2026-12-06: the cleat's size where a potter can find it.

    The rail's three boxes stand under a heading that names what they size,
    with a line under them saying how tall and deep the tiles must be, and the
    closed Tile design panel repeats the hanger and its rail.
    """

    out = _run(
        r"""
  type("#tessWallWidth", 160);
  type("#tessColumns", 2);
  await choose("bump.obj", BUMP);
  type("#tessRows", 1);
  await settle(1000);
  const seen = () => ({
    group: shown("#tessHangerSize"),
    heading: words("#tessHangerHeading"),
    needs: shown("#tessHangerNeeds") ? words("#tessHangerNeeds") : null,
    boxes: ["#tessRailFields", "#tessRailClearanceField"].map(shown),
    // The three boxes stand together, under the heading.
    together: ["#tessRailThickness", "#tessRailHeight", "#tessRailClearance"]
      .every((box) => $("#tessHangerSize").contains($(box))),
    summary: $('section[data-section="hanging"] .palette-summary').textContent,
    madeFlat: shown("#tessDesignMadeFlat"),
    facts: wall.state().plan.facts.hanger_needs,
    tallest: wall.state().plan.facts.rail?.tallest ?? null,
  });
  out.cleat = seen();
  click('input[name="tessDesign"][value="ledge"]');
  // Before the ledge's wall answers, the cleat's numbers are not said under it.
  out.switching = seen();
  await settle(1000);
  out.ledge = seen();
  type("#tessRailHeight", 50);
  await settle(1000);
  out.taller = seen();
  click('input[name="tessDesign"][value="flat"]');
  await settle(1000);
  out.flat = seen();
  click('input[name="tessDesign"][value="cleat"]');
  type("#tessRailHeight", 38);
  type("#tessRows", 2);
  await settle(1000);
  out.madeFlat = seen();
  click('[data-unit-choice="in"]');
  await settle(1000);
  out.inches = seen();
""",
        studio_controls=True,
    )
    # One row of tiles 96 tall: a cleat on the standard rail fits, and needs
    # tiles 61 tall (its bands thinned to a coil) and 31 deep, and a rail at
    # least two and a half coils thick, its real size (requested 2026-12-07).
    cleat = out["cleat"]
    assert cleat["facts"] == {
        "tile_height_fired": 61,
        "tile_depth_fired": 31,
        "rail_thickness": 12.5,
    }
    # While the tiles hang the line also names the tallest rail they keep
    # their hook on, and the thinnest a sloped hook sits on (requested
    # 2026-12-08).
    assert cleat["tallest"] > 38
    assert cleat == {
        "group": True,
        "heading": "Cleat size",
        "needs": "This cleat needs tiles at least 61 mm tall and 31 mm deep."
        + tallest_words("cleat", cleat["tallest"], 12.5),
        "boxes": [True, True],
        "together": True,
        "summary": "Cleat · rail 19 × 38 mm",
        "madeFlat": False,
        "facts": cleat["facts"],
        "tallest": cleat["tallest"],
    }

    # The ledge's board is called a rail in the folded heading too.
    switching = out["switching"]
    assert switching["heading"] == "Ledge size" and switching["needs"] is None
    assert switching["summary"] == "Ledge · rail 19 × 38 mm"

    ledge = out["ledge"]
    assert ledge["heading"] == "Ledge size" and ledge["group"] is True
    assert ledge["needs"] == "This ledge needs tiles at least 50 mm tall and 31 mm deep." + (
        tallest_words("ledge", ledge["tallest"], 0.0)
    )
    # A taller strip asks for taller tiles, by as much as it is taller; the
    # tallest strip the tiles keep their notch on stays where it was.
    taller = out["taller"]
    assert taller["tallest"] == pytest.approx(ledge["tallest"])
    assert taller["needs"] == "This ledge needs tiles at least 62 mm tall and 31 mm deep." + (
        tallest_words("ledge", taller["tallest"], 0.0)
    )
    assert taller["summary"] == "Ledge · rail 19 × 50 mm"
    # A ledge's notch takes any strip.
    assert taller["facts"]["rail_thickness"] == 0

    # A flat tile has no rail: no heading, no boxes, no line.
    flat = out["flat"]
    assert flat["group"] is False and flat["boxes"] == [False, False]
    assert flat["needs"] is None and flat["facts"] is None and flat["tallest"] is None
    assert flat["summary"] == "Flat"

    # Two rows of 46.5 are too short for the cleat, so the tiles are made flat;
    # the line still says what the cleat would take, and the folded heading
    # says they are made flat.
    made_flat = out["madeFlat"]
    assert made_flat["madeFlat"] is True and made_flat["heading"] == "Cleat size"
    assert made_flat["needs"] == "This cleat needs tiles at least 61 mm tall and 31 mm deep."
    assert made_flat["tallest"] is None
    assert made_flat["summary"] == "Cleat · rail 19 × 38 mm · made flat"

    # In inches the line rounds up to the hundredth, so the size named is enough,
    # and the folded heading gives the rail to two places, as the line does.
    inches = out["inches"]
    assert inches["needs"] == "This cleat needs tiles at least 2.41 in tall and 1.23 in deep."
    assert inches["summary"] == "Cleat · rail 0.75 × 1.50 in · made flat"


def test_a_rail_too_thin_for_the_sloped_hook_keeps_the_cleat() -> None:
    """Requested 2026-12-07: no rail is too thin for a cleat.

    On a rail thinner than the cleat's sloped hook can sit on, the hook's top
    is square and rests on the rail's top edge. The line under the boxes says
    so first, then names the tiles it needs as always.
    """

    out = _run(
        r"""
  type("#tessWallWidth", 160);
  type("#tessColumns", 2);
  await choose("bump.obj", BUMP);
  type("#tessRows", 1);
  await settle(1000);
  const seen = () => ({
    needs: shown("#tessHangerNeeds") ? words("#tessHangerNeeds") : null,
    tooltip: $("#tessHangerNeeds").title,
    madeFlat: shown("#tessDesignMadeFlat"),
    warned: warned(),
    summary: $('section[data-section="hanging"] .palette-summary').textContent,
    tallest: wall.state().plan.facts.rail?.tallest ?? null,
  });
  type("#tessRailThickness", 10);
  await settle(1000);
  out.thin = seen();
  click('[data-unit-choice="in"]');
  await settle(1000);
  out.inches = seen();
  click('[data-unit-choice="mm"]');
  await settle(1000);
  type("#tessRailThickness", 12.5);
  await settle(1000);
  out.enough = seen();
""",
        studio_controls=True,
    )
    # A cleat's sloped hook sits on what the rail is thicker than its
    # two-coil tip, so at a 5 mm coil it takes a rail 12.5 mm thick.  On 10 mm
    # the square notch is the rail and its room, 12 by 40, with a coil below
    # and above: tiles 50 tall and 22 deep.
    thin = out["thin"]
    assert thin["needs"] == (
        "On a rail this thin the hook rests flat on the rail's top edge. "
        "This cleat needs tiles at least 50 mm tall and 22 mm deep."
        + tallest_words("cleat", thin["tallest"], 12.5)
    )
    assert thin["madeFlat"] is False and thin["warned"] == []
    assert thin["summary"] == "Cleat · rail 10 × 38 mm"
    assert "on a thinner rail the hook's top is square" in thin["tooltip"]
    # In inches, rounded up to the hundredth so the size named is enough.
    assert out["inches"]["needs"] == (
        "On a rail this thin the hook rests flat on the rail's top edge. "
        "This cleat needs tiles at least 1.97 in tall and 0.87 in deep."
        + tallest_words("cleat", out["inches"]["tallest"], 12.5, inches=True)
    )

    # A rail just thick enough keeps the cleat, and the line names the tiles again:
    # a groove of 14.5 asks for tiles 54.5 tall and 24.5 deep.
    enough = out["enough"]
    assert enough["madeFlat"] is False and enough["warned"] == []
    assert enough["needs"] == "This cleat needs tiles at least 54.5 mm tall and 24.5 mm deep." + (
        tallest_words("cleat", enough["tallest"], 12.5)
    )
    assert enough["summary"] == "Cleat · rail 12.5 × 38 mm"


LINE_HINT = (
    "One coil thick, laid back and forth in one unbroken line. "
    "It may not stand on its own while it prints."
)
HANGER_EDGE_TITLE = (
    "A cleat or ledge tile prints standing on its left or right edge: "
    "on its bottom or top edge, the groove along its back would be printed over nothing."
)


def test_a_one_line_tile_has_brackets_to_wire_off_and_no_hanger_or_tile_depth() -> None:
    """Requested 2026-12-07: the one-line tile and its brackets, on the page.

    What the page shows and what it asks for. The wall a one-line tile makes
    is the tile maker's, and the next test reads it.
    """

    out = _run(
        r"""
  await smallWall(2, 1);
  const seen = () => ({
    radio: $('input[name="tessDesign"]:checked').value,
    hint: words("#tessDesignHint"),
    hanger: shown("#tessHangerSize"),
    depth: shown("#tessBodyDepthField"),
    brackets: shown("#tessBracketsGroup"),
    bracketsOn: $("#tessBrackets").checked,
    length: shown("#tessBracketLengthField"),
    box: $("#tessBracketLength").value,
    named: $("#tessBracketLength").parentNode.querySelector("span").textContent,
    lean: shown("#tessRailAdvanced"),
    summary: $('section[data-section="hanging"] .palette-summary').textContent,
    asked: (({ design, brackets, bracket_mm: length, stand_on: edge }) => (
      { design, brackets, length, edge }))(jobs().at(-1)),
    state: (({ design, brackets, bracket_mm: length }) => ({ design, brackets, length }))(
      wall.state().job),
  });
  out.flat = seen();
  out.experimental = $('input[name="tessDesign"][value="line"]').closest("label")
    .querySelector(".experimental-mark").textContent;
  click('input[name="tessDesign"][value="line"]');
  await settle(1000);
  out.line = seen();
  type("#tessBracketLength", 45);
  await settle(1000);
  out.longer = seen();
  toggle("#tessBrackets", false);
  await settle(1000);
  out.off = seen();
  toggle("#tessBrackets", true);
  await settle(1000);
  out.on = seen();
  click('[data-unit-choice="in"]');
  await settle(1000);
  out.inches = seen();
  type("#tessBracketLength", 2);
  await settle(1000);
  out.typed = seen();
  click('[data-unit-choice="mm"]');
  await settle(1000);
  click("#tessResetButton");
  await settle(1000);
  out.reset = seen();
""",
        studio_controls=True,
    )
    # A flat tile has no brackets; a new job's are on and 30 mm long.
    flat = out["flat"]
    assert flat["brackets"] is False and flat["length"] is False
    assert flat["depth"] is True and flat["summary"] == "Flat"
    assert flat["asked"] == {"design": "flat", "brackets": True, "length": 30, "edge": "left"}
    assert out["experimental"] == "experimental"

    # One-line: no rail, no tile depth; brackets on, with their length beside them.
    line = out["line"]
    assert line["radio"] == "line" and line["hint"] == LINE_HINT
    assert (line["hanger"], line["depth"]) == (False, False)
    assert (line["brackets"], line["bracketsOn"], line["length"]) == (True, True, True)
    assert line["box"] == "30" and line["named"] == "Bracket length (mm)"
    assert line["lean"] is True
    assert line["asked"] == {"design": "line", "brackets": True, "length": 30, "edge": "left"}
    assert line["summary"] == "One-line · brackets 30 mm"

    longer = out["longer"]
    assert longer["asked"]["length"] == 45 and longer["summary"] == "One-line · brackets 45 mm"

    # Brackets off: the length goes away and is kept for when they come back.
    off = out["off"]
    assert off["brackets"] is True and off["bracketsOn"] is False and off["length"] is False
    assert off["asked"]["brackets"] is False and off["asked"]["length"] == 45
    assert off["summary"] == "One-line · no brackets"
    on = out["on"]
    assert on["length"] is True and on["box"] == "45" and on["asked"]["brackets"] is True

    # In inches the box and the heading follow, and a typed length is inches.
    inches = out["inches"]
    assert inches["box"] == _box(45 / 25.4, 3) and inches["named"] == "Bracket length (in)"
    assert inches["summary"] == "One-line · brackets 1.77 in"
    assert inches["state"]["length"] == 45
    typed = out["typed"]
    assert typed["asked"]["length"] == pytest.approx(50.8)
    assert typed["summary"] == "One-line · brackets 2.00 in"

    # Reset puts the design, the brackets and their length back.
    reset = out["reset"]
    assert reset["radio"] == "cleat" and reset["state"] == {
        "design": "cleat",
        "brackets": True,
        "length": 30,
    }
    assert reset["box"] == "30" and reset["brackets"] is False
    assert reset["summary"] == "Cleat · rail 19 × 38 mm"


def test_the_edge_a_tile_prints_standing_on_and_a_hanger_stands_on_its_side() -> None:
    """Requested 2026-12-07: which edge a tile prints standing on."""

    out = _run(
        r"""
  await smallWall(2, 1);
  const seen = () => ({
    edges: $$('input[name="tessStandOn"]').map((radio) => [
      radio.value, radio.checked, radio.disabled, radio.closest("label").getAttribute("title"),
    ]),
    asked: jobs().at(-1).stand_on,
    plans: jobs().length,
    edge: wall.state().job.stand_on,
    summary: $('section[data-section="hanging"] .palette-summary').textContent,
  });
  out.tooltip = $("#tessStandOnControl").title;
  out.named = words("#tessStandOnLabel");
  out.flat = seen();
  click('input[name="tessStandOn"][value="bottom"]');
  await settle(1000);
  out.bottom = seen();
  // A cleat cannot stand on its bottom edge: it goes back to the left one.
  click('input[name="tessDesign"][value="cleat"]');
  await settle(1000);
  out.cleat = seen();
  click('input[name="tessStandOn"][value="top"]');
  await settle(1000);
  out.greyed = seen();
  click('input[name="tessStandOn"][value="right"]');
  await settle(1000);
  out.right = seen();
  click('input[name="tessDesign"][value="line"]');
  await settle(1000);
  out.line = seen();
  click('input[name="tessStandOn"][value="top"]');
  await settle(1000);
  out.top = seen();
  click("#tessResetButton");
  await settle(1000);
  out.reset = seen();
""",
        studio_controls=True,
    )
    assert out["named"] == "Prints standing on"
    assert "which way the relief leans" in out["tooltip"]
    assert "which way the coil lines run on the wall" in out["tooltip"]

    # A flat tile may stand on any edge; a new job stands on its left one.
    open_edges = [
        ["left", True, False, None],
        ["bottom", False, False, None],
        ["right", False, False, None],
        ["top", False, False, None],
    ]
    flat = out["flat"]
    assert flat["edges"] == open_edges and flat["asked"] == "left"
    assert flat["summary"] == "Flat"
    bottom = out["bottom"]
    assert bottom["asked"] == bottom["edge"] == "bottom"
    assert bottom["plans"] == flat["plans"] + 1
    assert bottom["summary"] == "Flat · bottom edge"

    # A cleat: bottom and top are greyed, each saying why, and the bottom edge
    # chosen for the flat tile has gone back to the left one.
    hanger_edges = [
        ["left", True, False, None],
        ["bottom", False, True, HANGER_EDGE_TITLE],
        ["right", False, False, None],
        ["top", False, True, HANGER_EDGE_TITLE],
    ]
    cleat = out["cleat"]
    assert cleat["edges"] == hanger_edges and cleat["asked"] == "left"
    assert cleat["summary"] == "Cleat · rail 19 × 38 mm"
    # A greyed edge can't be chosen, and nothing is asked.
    greyed = out["greyed"]
    assert greyed["edges"] == hanger_edges and greyed["plans"] == cleat["plans"]
    right = out["right"]
    assert right["asked"] == "right" and right["edges"][2] == ["right", True, False, None]
    assert right["summary"] == "Cleat · rail 19 × 38 mm · right edge"

    # A one-line tile keeps the right edge and may stand on any of the four.
    line = out["line"]
    assert line["asked"] == "right" and [edge[2] for edge in line["edges"]] == [False] * 4
    top = out["top"]
    assert top["asked"] == "top" and top["summary"] == "One-line · brackets 30 mm · top edge"

    # Reset stands the tile on its left edge again.
    reset = out["reset"]
    assert reset["asked"] == "left" and reset["edges"] == hanger_edges


def test_the_plan_names_the_edge_and_a_one_line_tiles_brackets(bump: rt.Relief) -> None:
    """Requested 2026-12-07: the facts the tile maker gives for these choices.

    A one-line tile is planned like any other, with its brackets among the
    facts. The card of a picked tile says which edge it prints standing on
    when that is not the usual left edge, and reminds to wire brackets off.
    """

    out = _run(
        r"""
  await smallWall(2, 1);
  point("click", 50, 50);
  const seen = () => ({
    ...view(), warned: warned(),
    rails: $$("#tessRailList li").length,
    needs: shown("#tessHangerNeeds"),
    card: words("#tessTileEdge"),
    facts: (({ design, design_asked: asked, stand_on: edge, brackets, hanger_needs: needs }) => (
      { design, asked, edge, brackets, needs }))(wall.state().plan.facts || {}),
  });
  out.flat = seen();
  click('input[name="tessDesign"][value="line"]');
  await settle(1000);
  out.line = seen();
  click('input[name="tessStandOn"][value="bottom"]');
  type("#tessBracketLength", 40);
  await settle(1000);
  out.bottom = seen();
  toggle("#tessBrackets", false);
  await settle(1000);
  out.bare = seen();
"""
    )
    flat = out["flat"]
    assert flat["facts"] == {
        "design": "flat",
        "asked": "flat",
        "edge": "left",
        "brackets": None,
        "needs": None,
    }
    assert flat["card"] == ""

    # The one-line tile's wall is ready: no hanger, no rail, nothing made flat.
    made = rt.plan_wall(bump, rt.TileJob(wall_width_mm=160.0, columns=2, rows=1, design="line"))
    assert made.ok, made.problems
    line = out["line"]
    assert line["chip"] == ["Ready", "exact"] and line["saveAll"] is True
    assert line["facts"] == {
        "design": "line",
        "asked": "line",
        "edge": "left",
        "brackets": {"on": True, "length_fired": 30},
        "needs": None,
    }
    assert "Made flat" not in line["warned"] and "Shrinkage is 0" not in line["warned"]
    assert line["rails"] == 0 and line["needs"] is False
    assert line["card"] == "Wire its brackets off once it is firm."

    bottom = out["bottom"]
    assert bottom["facts"]["edge"] == "bottom"
    assert bottom["facts"]["brackets"] == {"on": True, "length_fired": 40}
    assert bottom["card"] == (
        "It prints standing on its bottom edge. Wire its brackets off once it is firm."
    )

    bare = out["bare"]
    assert bare["facts"]["brackets"]["on"] is False
    assert bare["card"] == "It prints standing on its bottom edge."


def test_a_one_line_tiles_line_warnings_carry_their_own_titles() -> None:
    """Requested 2026-12-07: what a one-line tile's pattern does to its line is
    headed for what it is, never as one more thing about the wall."""

    out = _run(
        r"""
  // The plan is the studio app's, with the two warnings a one-line tile's
  // Weaves and Images can bring added, each with what it is about.
  const asked = window.fetch;
  window.fetch = async (url, init = {}) => {
    const answer = await asked(url, init);
    if (String(url).split("?")[0] !== PLAN) return answer;
    const body = await answer.json();
    if (body.ok) {
      body.warnings = [...body.warnings, "It leans.", "It breaks."];
      body.warning_kinds = [...body.warning_kinds, "lean", "breaks"];
    }
    return new Response(JSON.stringify(body), {
      status: answer.status, headers: { "Content-Type": "application/json" },
    });
  };
  await smallWall(2, 1);
  click('input[name="tessDesign"][value="line"]');
  await settle(1000);
  out.warned = warned();
  out.said = $$("#tessWarningList p").map((item) => item.textContent);
"""
    )
    assert out["warned"][:2] == ["Line steps past the lean", "Line breaks between layers"]
    assert out["said"][:2] == ["It leans.", "It breaks."]
    assert "About this wall" not in out["warned"] and "Made flat" not in out["warned"]


# -------------------------------------------------------------------- one tile


def test_clicking_a_tile_on_the_wall_picks_it_and_names_it() -> None:
    out = _run(
        r"""
  await smallWall(2, 2);
  out.names = $$("#tessWallGrid .tess-tile-name").map((name) => name.textContent);
  out.none = card();
  // The right half of the wall, near its top.
  point("pointermove", 200, 20);
  out.under = marked("hover");
  point("click", 200, 20);
  out.topRight = card();
  // The left half, near its bottom.
  point("click", 20, 140);
  out.bottomLeft = card();
  $("#tessWallGrid").dispatchEvent(new Event("pointerleave"));
  out.left = marked("hover");
"""
    )
    # Row 1 is the bottom row, column 1 the left column.
    assert out["names"] == ["r01c01", "r01c02", "r02c01", "r02c02"]
    # The card is there with every wall, asking for a tile, its buttons waiting
    # (review 2026-12-06: hidden, nothing said a tile could be picked).
    assert out["none"] == {
        "shown": True,
        "name": "Pick a tile",
        "place": "",
        "open": False,
        "save": False,
        "status": "",
        "chosen": None,
        "selected": None,
    }
    # A wall 160 by 96 in four tiles with a 3 mm gap between them: each mark
    # frames the tile's own clay, 78.5 wide and 46.5 tall, measured from the top.
    assert out["under"] == [81.5, 0, 78.5, 46.5]
    assert out["topRight"] == {
        "shown": True,
        "name": "Tile r02c02",
        "place": "row 2 of 2 · column 2 of 2",
        "open": True,
        "save": True,
        "status": "",
        "chosen": [81.5, 0, 78.5, 46.5],
        "selected": {"row": 1, "column": 1, "name": "r02c02"},
    }
    assert out["bottomLeft"] == {
        "shown": True,
        "name": "Tile r01c01",
        "place": "row 1 of 2 · column 1 of 2",
        "open": True,
        "save": True,
        "status": "",
        "chosen": [0, 49.5, 78.5, 46.5],
        "selected": {"row": 0, "column": 0, "name": "r01c01"},
    }
    assert out["left"] is None


def test_the_arrow_keys_walk_the_choice_over_the_wall() -> None:
    out = _run(
        r"""
  await smallWall(2, 2);
  const press = (key) => {
    const event = new KeyboardEvent("keydown", { key, bubbles: true });
    $("#tessWallGrid").dispatchEvent(event);
    return [key, wall.state().selected?.name ?? null, event.defaultPrevented];
  };
  out.walk = ["ArrowUp", "ArrowUp", "ArrowUp", "ArrowRight", "ArrowRight", "ArrowDown",
    "ArrowLeft", "Tab"].map(press);
  out.card = card();
"""
    )
    assert out["walk"] == [
        # The first press picks the bottom left tile; up is up the wall.
        ["ArrowUp", "r01c01", True],
        ["ArrowUp", "r02c01", True],
        # The edge of the wall stops the walk.
        ["ArrowUp", "r02c01", True],
        ["ArrowRight", "r02c02", True],
        ["ArrowRight", "r02c02", True],
        ["ArrowDown", "r01c02", True],
        ["ArrowLeft", "r01c01", True],
        # Any other key is left alone.
        ["Tab", "r01c01", False],
    ]
    assert out["card"]["name"] == "Tile r01c01"
    assert out["card"]["chosen"] == [0, 49.5, 78.5, 46.5]


def test_the_choice_is_kept_while_its_tile_is_still_on_the_wall() -> None:
    out = _run(
        r"""
  await smallWall(2, 2);
  point("click", 200, 140);
  out.picked = card();
  type("#tessColumns", 3);
  await settle(1000);
  out.kept = card();
  type("#tessColumns", 1);
  await settle(1000);
  out.gone = card();
"""
    )
    assert out["picked"]["name"] == "Tile r01c02"
    # Three across: the second tile of the bottom row is still there, a third of
    # the clay wide (160 less two 3 mm gaps), one tile and one gap in from the left.
    assert out["kept"]["name"] == "Tile r01c02"
    assert out["kept"]["place"] == "row 1 of 2 · column 2 of 3"
    assert out["kept"]["chosen"] == pytest.approx([54.333, 49.5, 51.333, 46.5], abs=1e-3)
    # One across: there is no second tile, and nothing is chosen. The card stays,
    # asking for a tile.
    assert out["gone"]["shown"] is True and out["gone"]["name"] == "Pick a tile"
    assert out["gone"]["selected"] is None and out["gone"]["chosen"] is None
    assert out["gone"]["open"] is False and out["gone"]["save"] is False


def test_open_in_mesh_mode_hands_over_the_chosen_tile_and_the_coil_it_is_drawn_for(
    bump: rt.Relief,
) -> None:
    out = _run(
        r"""
  await smallWall(2, 2);
  // The coil and the layers are Mesh Mode's own, set in its Printer panel
  // at the top of the wall's rail (requested 2026-12-06).
  type("#weaveBeadWidth", 4);
  type("#weaveLayerHeight", 1.2);
  await settle(1000);
  // Whatever kind of file is chosen for saving, Mesh Mode is handed a model it reads.
  click('input[name="tessFileType"][value="stl"]');
  point("click", 200, 20);
  const meshMode = window.claylineWeaveMode;
  const handed = [];
  window.claylineWeaveMode = {
    ...meshMode,
    openWallTile(file, facts) {
      handed.push({ file, facts });
      return meshMode.openWallTile(file, facts);
    },
  };
  click("#tessOpenTileButton");
  out.drawing = card();
  await settle(4000);
  window.claylineWeaveMode = meshMode;
  out.asked = bodies(TILE);
  out.relief = wall.state().relief.relief_id;
  out.job = wall.state().job;
  out.handed = await Promise.all(handed.map(async ({ file, facts }) => ({
    name: file.name, text: await file.text(), facts,
  })));
  out.meshMode = {
    mode: document.body.dataset.claylineMode,
    wallHidden: $("#tessellationsWorkspace").hidden,
    model: page.S.file?.name || null,
    mesh: Boolean(page.S.mesh),
    error: shown("#weaveErrorState"),
    line: words("#weaveProjectStatus"),
  };
"""
    )
    # While the tile is drawn both buttons wait.
    assert out["drawing"]["status"] == "Drawing the tile…"
    assert out["drawing"]["open"] is False and out["drawing"]["save"] is False

    assert out["job"]["coil_mm"] == 4 and out["job"]["layer_mm"] == 1.2
    assert out["asked"] == [
        {"relief_id": out["relief"], "job": out["job"], "row": 1, "column": 1, "file_type": "obj"}
    ]
    # The file handed over is the tile maker's own tile for that place on the wall.
    plan = rt.plan_wall(
        bump,
        rt.TileJob(
            wall_width_mm=160.0, columns=2, rows=2, design="flat", coil_mm=4.0, layer_mm=1.2
        ),
    )
    assert plan.ok, plan.problems
    (handed,) = out["handed"]
    assert handed["name"] == "bump-r02c02.obj"
    assert handed["text"] == rt.obj_text(rt.build_tile(plan, 1, 1), title="bump")
    # A wall with no Weaves or Images of its own says so, and Mesh Mode
    # switches its own off for the tile.
    facts = dict(handed["facts"])
    inside = facts.pop("inside")
    assert facts == {
        "name": "r02c02",
        "coilMm": 4,
        "layerMm": 1.2,
        "patterned": False,
        "oneLine": False,
        # Nothing pressed: no Stands out at most typed (requested 2026-12-08).
        "pressed": 1,
    }
    # And the tile takes the wall's own Inside with it (requested 2026-12-08):
    # no bottom, hollow, no vase mode and no supports.
    assert inside["boxes"]["#weaveBottomLayers"] == "0"
    assert inside["radios"]["weaveInterior"] == "hollow"
    assert inside["switches"]["#weaveZBlend"] is False
    assert inside["supports"]["enabled"] is False

    # And Mesh Mode has it. The wall was drawn for Mesh Mode's own coil and
    # layers, so there is nothing to set before slicing.
    mesh_mode = out["meshMode"]
    assert mesh_mode["mode"] == "weave" and mesh_mode["wallHidden"] is True
    assert mesh_mode["model"] == "bump-r02c02.obj"
    assert mesh_mode["mesh"] is True and mesh_mode["error"] is False
    assert mesh_mode["line"] == (
        "Wall tile r02c02 is here at the size it prints, with Weaves and Images off. "
        "Slice it as it stands."
    )


def test_a_one_line_tile_opens_in_mesh_mode_with_nothing_that_needs_a_closed_loop() -> None:
    """Requested 2026-12-07: Open in Mesh Mode sets a one-line tile up as its
    print files are made, with Bottom layers at 0, Interior on Hollow, and
    Supports and Vase mode off. Since 2026-12-08 a flat tile takes the wall's
    own settings with it; one Undo puts the pot's back either way."""

    out = _run(
        r"""
  await smallWall(2, 1);
  const meshMode = window.claylineWeaveMode;
  const handed = [];
  window.claylineWeaveMode = {
    ...meshMode,
    openWallTile(file, facts) {
      handed.push(facts);
      return meshMode.openWallTile(file, facts);
    },
  };
  const table = () => {
    const settings = page.patternObject().settings;
    return {
      model: page.S.file?.name || null,
      bottom: settings.bottom_layers,
      interior: $$('input[name="weaveInterior"]').find((input) => input.checked)?.value,
      // What the switch shows, and what the engine is sent.
      vase: $("#weaveZBlend").checked || settings.z_blend,
      supports: page.S.supports.enabled,
    };
  };
  // Picks the tile on the wall and opens it, then reads Mesh Mode.
  const opened = async () => {
    click("#tessellationsModeButton");
    await settle(1000);
    point("click", 50, 50);
    click("#tessOpenTileButton");
    await settle(4000);
    return { ...table(), mode: document.body.dataset.claylineMode };
  };
  const undone = async () => {
    weaveMode.undo();
    await settle(4000);
    return table();
  };
  const left = async () => {
    await settle(1000);
    weaveMode.commitPending();
    return table();
  };

  // Mesh Mode as a pot might have left it: a bottom and a base of supports.
  click("#weaveModeButton");
  await settle(500);
  type("#weaveBottomLayers", 3);
  page.S.supports = {
    ...page.S.supports, enabled: true, foot: { ...page.S.supports.foot, enabled: true },
  };
  out.left = await left();
  // The wall's own bottom, typed on its rail.
  click("#tessellationsModeButton");
  await settle(1000);
  type("#weaveBottomLayers", 2);
  await settle(1000);
  // A flat tile takes the wall's; one Undo puts the pot's back.
  out.flat = await opened();
  out.flatUndone = await undone();
  // A one-line tile has none, whatever the wall has; one Undo puts the pot's back.
  click("#tessellationsModeButton");
  click('input[name="tessDesign"][value="line"]');
  await settle(1000);
  out.line = await opened();
  out.undone = await undone();

  // Ribs inside the pot.
  click('input[name="weaveInterior"][value="infill"]');
  out.infillLeft = await left();
  out.infill = await opened();
  await undone();

  // Vase mode, with a hollow inside, on the pot.
  click('input[name="weaveInterior"][value="hollow"]');
  $("#weaveZBlend").checked = true;
  out.vaseLeft = await left();
  out.vase = await opened();
  window.claylineWeaveMode = meshMode;
  out.handed = handed;
"""
    )
    keys = ("bottom", "interior", "vase", "supports")
    off = {"bottom": 0, "interior": "hollow", "vase": False, "supports": False}
    left = {"bottom": 3, "interior": "hollow", "vase": False, "supports": True}
    assert _part(out["left"], *keys) == left
    assert _part(out["flat"], *keys) == {**off, "bottom": 2}
    assert out["flat"]["model"] == "bump-r01c01.obj"
    assert _part(out["flatUndone"], *keys) == left
    assert [facts["oneLine"] for facts in out["handed"]] == [False, True, True, True]

    line = out["line"]
    assert line["mode"] == "weave" and line["model"] == "bump-r01c01.obj"
    assert _part(line, *keys) == off
    assert _part(out["undone"], *keys) == left

    assert out["infillLeft"]["interior"] == "infill"
    assert _part(out["infill"], *keys) == off
    assert out["vaseLeft"]["vase"] is True and out["vaseLeft"]["interior"] == "hollow"
    assert _part(out["vase"], *keys) == off


def test_save_this_tile_downloads_the_chosen_tile_as_the_kind_of_file_chosen() -> None:
    out = _run(
        r"""
  await smallWall(2, 2);
  point("click", 20, 140);
  const downloads = [];
  const make = document.createElement;
  document.createElement = (tag) => {
    const made = make(tag);
    if (tag === "a") {
      made.addEventListener("click", () => {
        downloads.push({ name: made.download, from: made.href.split("/")[0] });
      });
    }
    return made;
  };
  const saveTile = async () => {
    const before = bodies(TILE).length;
    click("#tessSaveTileButton");
    await settle(1000);
    return {
      asked: bodies(TILE).slice(before).map((body) => [body.row, body.column, body.file_type]),
      downloads: downloads.splice(0),
      status: words("#tessTileStatus"),
    };
  };
  out.obj = await saveTile();
  click('input[name="tessFileType"][value="stl"]');
  out.stl = await saveTile();
  // Mesh Mode turning a tile away is said beside the buttons.
  const meshMode = window.claylineWeaveMode;
  window.claylineWeaveMode = { ...meshMode, openWallTile: () => false };
  click("#tessOpenTileButton");
  await settle(1000);
  window.claylineWeaveMode = meshMode;
  out.turnedAway = card();
"""
    )
    assert out["obj"] == {
        "asked": [[0, 0, "obj"]],
        "downloads": [{"name": "bump-r01c01.obj", "from": "blob:clayline"}],
        "status": "",
    }
    assert out["stl"] == {
        "asked": [[0, 0, "stl"]],
        "downloads": [{"name": "bump-r01c01.stl", "from": "blob:clayline"}],
        "status": "",
    }
    turned_away = out["turnedAway"]
    # Nothing is offered here that would leave a tile loaded by hand at the
    # wrong settings (review 2026-12-06): the line asks for another try.
    assert turned_away["status"] == "Mesh Mode couldn't open this tile. Try again."
    assert turned_away["open"] is True and turned_away["save"] is True


# ------------------------------------------------------------- save all tiles


def test_save_all_tiles_asks_for_the_wall_and_for_print_files_as_mesh_mode_is_set() -> None:
    out = _run(
        r"""
  await smallWall(2, 1);
  // Mesh Mode as the potter left it.
  type("#weaveFlow", 1.25);
  toggle("#weaveKeepFlowing", false);
  await settle(1000);
  type("#tessFolder", "/walls");
  click('input[name="tessFileType"][value="stl"]');
  const done = {
    state: "finished", done: 2, total: 2, folder: FOLDER, sheet: SHEET, picture: null,
    message: null, print_files: null,
  };
  save = { start: [{ export_id: "export_1", folder: FOLDER, total: 2 }], statuses: [[done]] };
  out.meshMode = JSON.parse(JSON.stringify(window.claylineWeaveMode.wallTileRequests()));
  click("#tessSaveAllButton");
  await settle(0);
  out.sayingOn = view().footnote;
  await settle(600);
  toggle("#tessPrintFiles", false);
  click('input[name="tessFileType"][value="obj"]');
  click("#tessSaveAllButton");
  await settle(0);
  out.sayingOff = view().footnote;
  await settle(600);
  out.posted = posted;
  out.relief = wall.state().relief.relief_id;
  out.job = wall.state().job;
  out.reachedTheApp = sent(EXPORT).length;
"""
    )
    asked = out["meshMode"]
    # What Mesh Mode says it would ask for a wall tile, as it stood at the click.
    assert asked["path"]["flow_multiplier"] == 1.25
    assert asked["path"]["keep_clay_flowing"] is False
    assert asked["path"]["pattern"]["settings"]["wave_on"] is False
    assert asked["slice"]["layer_range"] is None

    with_print_files, tiles_only = out["posted"]
    # Both keep the wall's clay settings, so the save counts every tile for
    # the sheet with Print files on or off (requested 2026-12-08).
    counted = with_print_files.pop("print")
    assert tiles_only.pop("print") == counted and counted["flow_multiplier"] == 1.25
    # Both keep the wall file in the folder (requested 2026-12-08).
    assert with_print_files == {
        "relief_id": out["relief"],
        "job": out["job"],
        "file_type": "stl",
        "folder": "/walls",
        "print_files": asked,
        "wall_file": True,
    }
    # With Print files off nothing is said about them at all.
    assert tiles_only == {
        "relief_id": out["relief"],
        "job": out["job"],
        "file_type": "obj",
        "folder": "/walls",
        "wall_file": True,
    }
    assert out["sayingOn"] == "Saving tile 1 of 2 and its print file…"
    assert out["sayingOff"] == "Saving tile 1 of 2…"
    assert out["reachedTheApp"] == 0


def _print_files(
    made: int, without: Sequence[str] = (), warned: Sequence[str] = ()
) -> dict[str, Any]:
    return {"made": made, "without": list(without), "warned": list(warned)}


def _finished(tiles: int, print_files: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "state": "finished",
        "done": tiles,
        "total": tiles,
        "sheet": SHEET,
        "message": None,
        "print_files": print_files,
    }


def _cut_short(
    state: str,
    done: int,
    message: str | None = None,
    *,
    total: int = 6,
    without: Sequence[str] = (),
    warned: Sequence[str] = (),
) -> dict[str, Any]:
    return {
        "state": state,
        "done": done,
        "total": total,
        "sheet": None,
        "message": message,
        "print_files": _print_files(done - len(without), without, warned),
    }


THE_MAP = f"Open {SHEET} there for the map of the wall."
THE_MAP_AND_NAMES = f"Open {SHEET} there for the map of the wall and the names of those tiles."
WHY_ONE = "open it in Mesh Mode to see why."
WHY_SOME = "open one in Mesh Mode to see why."
READ_ONE = "open that tile there and read it before you print."
READ_SOME = "open each of those tiles there and read them before you print."
FIVE = ["r01c01", "r01c03", "r02c02", "r03c01", "r03c04"]
# What Clayline says when the second tile of a wall could not be drawn, and the fourth.
SECOND_TILE_FAILED = "Clayline couldn't draw tile r01c02. The tiles before it are in the folder."
FOURTH_TILE_FAILED = "Clayline couldn't draw tile r02c01. The tiles before it are in the folder."

# How a save can end: what its last status says, the whole line under the Save
# button, and the chip's words and colour.
ENDINGS: dict[str, tuple[dict[str, Any], str, list[str]]] = {
    "every-print-file-made": (
        _finished(6, _print_files(6)),
        f"Saved 6 tiles and their print files into {FOLDER}. {THE_MAP}",
        ["Saved", "exact"],
    ),
    "one-tile-and-its-print-file": (
        _finished(1, _print_files(1)),
        f"Saved 1 tile and its print file into {FOLDER}. {THE_MAP}",
        ["Saved", "exact"],
    ),
    "one-tile-without": (
        _finished(6, _print_files(5, without=["r01c02"])),
        f"Saved 6 tiles into {FOLDER}. r01c02 has no print file: {WHY_ONE} {THE_MAP}",
        ["Saved", "warning"],
    ),
    "two-without": (
        _finished(6, _print_files(4, without=["r01c02", "r02c03"])),
        f"Saved 6 tiles into {FOLDER}. 2 of them have no print file (r01c02 and r02c03): "
        f"{WHY_SOME} {THE_MAP}",
        ["Saved", "warning"],
    ),
    "four-without": (
        _finished(6, _print_files(2, without=["r01c01", "r01c02", "r02c01", "r02c03"])),
        f"Saved 6 tiles into {FOLDER}. 4 of them have no print file "
        f"(r01c01, r01c02, r02c01 and r02c03): {WHY_SOME} {THE_MAP}",
        ["Saved", "warning"],
    ),
    "five-without-are-counted": (
        _finished(12, _print_files(7, without=FIVE)),
        f"Saved 12 tiles into {FOLDER}. 5 of them have no print file: {WHY_SOME} "
        f"{THE_MAP_AND_NAMES}",
        ["Saved", "warning"],
    ),
    "none-made": (
        _finished(6, _print_files(0, without=[*FIVE, "r03c06"])),
        f"Saved 6 tiles into {FOLDER}. None of their print files could be made: {WHY_SOME} "
        f"{THE_MAP}",
        ["Saved", "warning"],
    ),
    "the-only-tile-without": (
        _finished(1, _print_files(0, without=["r01c01"])),
        f"Saved 1 tile into {FOLDER}. Its print file could not be made: {WHY_ONE} {THE_MAP}",
        ["Saved", "warning"],
    ),
    "one-warned": (
        _finished(6, _print_files(6, warned=["r02c01"])),
        f"Saved 6 tiles and their print files into {FOLDER}. Mesh Mode has a warning about "
        f"the print file of r02c01: {READ_ONE} {THE_MAP}",
        ["Saved", "warning"],
    ),
    "three-warned": (
        _finished(6, _print_files(6, warned=["r01c01", "r01c03", "r02c02"])),
        f"Saved 6 tiles and their print files into {FOLDER}. Mesh Mode has warnings about "
        f"3 of the print files (r01c01, r01c03 and r02c02): {READ_SOME} {THE_MAP}",
        ["Saved", "warning"],
    ),
    "five-warned-are-counted": (
        _finished(12, _print_files(12, warned=FIVE)),
        f"Saved 12 tiles and their print files into {FOLDER}. Mesh Mode has warnings about "
        f"5 of the print files: {READ_SOME} {THE_MAP_AND_NAMES}",
        ["Saved", "warning"],
    ),
    "one-without-and-one-warned": (
        _finished(6, _print_files(5, without=["r01c02"], warned=["r02c01"])),
        f"Saved 6 tiles into {FOLDER}. r01c02 has no print file: {WHY_ONE} Mesh Mode has a "
        f"warning about the print file of r02c01: {READ_ONE} {THE_MAP}",
        ["Saved", "warning"],
    ),
    "no-print-files-asked-for": (
        _finished(6, None),
        f"Saved 6 tiles into {FOLDER}. {THE_MAP}",
        ["Saved", "exact"],
    ),
    "one-tile-and-no-print-files-asked-for": (
        _finished(1, None),
        f"Saved 1 tile into {FOLDER}. {THE_MAP}",
        ["Saved", "exact"],
    ),
    "stopped": (
        _cut_short("stopped", 2),
        f"Stopped. 2 tiles are in {FOLDER}.",
        ["Stopped", "warning"],
    ),
    "stopped-after-one-tile": (
        _cut_short("stopped", 1),
        f"Stopped. 1 tile is in {FOLDER}.",
        ["Stopped", "warning"],
    ),
    "failed-in-the-apps-words": (
        _cut_short("failed", 1, SECOND_TILE_FAILED),
        SECOND_TILE_FAILED,
        ["Not saved", "error"],
    ),
    "failed-with-no-words": (
        _cut_short("failed", 0),
        "Clayline couldn't save the tiles. Try again.",
        ["Not saved", "error"],
    ),
    # A save cut short wrote no sheet, so its line is the only place that names
    # a tile left without a print file, or one with a warning (review
    # 2026-12-06). It follows a sentence about something else, so it says which
    # tiles it means, and it names every one of them however many there are.
    "stopped-with-one-tile-without": (
        _cut_short("stopped", 3, without=["r01c02"]),
        f"Stopped. 3 tiles are in {FOLDER}. r01c02 has no print file: {WHY_ONE}",
        ["Stopped", "warning"],
    ),
    "stopped-with-its-only-tile-without": (
        _cut_short("stopped", 1, without=["r01c01"]),
        f"Stopped. 1 tile is in {FOLDER}. r01c01 has no print file: {WHY_ONE}",
        ["Stopped", "warning"],
    ),
    "stopped-with-none-made": (
        _cut_short("stopped", 3, without=["r01c01", "r01c02", "r01c03"]),
        f"Stopped. 3 tiles are in {FOLDER}. None of the 3 tiles saved has a print file: {WHY_SOME}",
        ["Stopped", "warning"],
    ),
    "stopped-with-five-without-names-them-all": (
        _cut_short("stopped", 7, total=12, without=FIVE),
        f"Stopped. 7 tiles are in {FOLDER}. 5 of the 7 tiles saved have no print file "
        f"(r01c01, r01c03, r02c02, r03c01 and r03c04): {WHY_SOME}",
        ["Stopped", "warning"],
    ),
    "stopped-with-a-warning": (
        _cut_short("stopped", 2, warned=["r01c01"]),
        f"Stopped. 2 tiles are in {FOLDER}. Mesh Mode has a warning about the print file "
        f"of r01c01: {READ_ONE}",
        ["Stopped", "warning"],
    ),
    "stopped-with-five-warned-names-them-all": (
        _cut_short("stopped", 7, total=12, warned=FIVE),
        f"Stopped. 7 tiles are in {FOLDER}. Mesh Mode has warnings about 5 of the print "
        f"files (r01c01, r01c03, r02c02, r03c01 and r03c04): {READ_SOME}",
        ["Stopped", "warning"],
    ),
    "failed-after-its-only-tile-went-without": (
        _cut_short("failed", 1, SECOND_TILE_FAILED, without=["r01c01"]),
        f"{SECOND_TILE_FAILED} r01c01 has no print file: {WHY_ONE}",
        ["Not saved", "error"],
    ),
    "failed-with-two-of-three-without": (
        _cut_short("failed", 3, FOURTH_TILE_FAILED, without=["r01c01", "r01c03"]),
        f"{FOURTH_TILE_FAILED} 2 of the 3 tiles saved have no print file "
        f"(r01c01 and r01c03): {WHY_SOME}",
        ["Not saved", "error"],
    ),
}


@pytest.fixture(scope="module")
def endings() -> dict[str, Any]:
    """One wall saved over and over, each save ending the way its status says."""

    return _run(
        r"""
  await smallWall(3, 2, 240);
  for (const [name, status] of Object.entries(STATUSES)) {
    save = {
      start: [{ export_id: "export_1", folder: FOLDER, total: status.total }],
      statuses: [[{ folder: FOLDER, picture: null, ...status }]],
    };
    click("#tessSaveAllButton");
    await settle(600);
    save = null;
    out[name] = {
      line: words("#tessSaveFootnote"),
      chip: chip(),
      saveAll: usable("#tessSaveAllButton"),
      saveLabel: words("#tessSaveAllLabel"),
      stop: shown("#tessStopButton"),
      saving: wall.state().exporting,
    };
  }
""",
        STATUSES={name: status for name, (status, _line, _chip) in ENDINGS.items()},
    )


@pytest.mark.parametrize("ending", list(ENDINGS))
def test_the_line_under_the_button_says_how_a_save_ended(
    endings: dict[str, Any], ending: str
) -> None:
    _status, line, chip = ENDINGS[ending]
    assert endings[ending] == {
        "line": line,
        "chip": chip,
        # Whichever way it ended, the next save can start.
        "saveAll": True,
        "saveLabel": "Save all tiles",
        "stop": False,
        "saving": False,
    }


# ------------------------------------------- the wall's clay and printing time


def _clay_figures(clay: dict[str, Any], *, inches: bool = False) -> str:
    """The figures the line above Save into gives (requested 2026-12-07)."""

    grams, ml = clay["wet_weight_g"], clay["volume_mm3"] / 1000
    if inches:
        pounds, quarts = grams / 453.59237, ml / 946.352946
        weight = f"{pounds:,.1f} lb" if pounds >= 1 else f"{grams / 28.349523:,.1f} oz"
        volume = f"{quarts:,.1f} qt" if quarts >= 1 else f"{ml / 29.57353:,.1f} fl oz"
    else:
        weight = f"{grams / 1000:,.1f} kg" if grams >= 1000 else f"{round(grams):,} g"
        volume = f"{ml / 1000:,.1f} L" if ml >= 1000 else f"{round(ml):,} ml"
    seconds = round(clay["print_seconds"])
    if seconds < 60:
        took = f"{seconds} s"
    elif seconds < 3600:
        took = f"{seconds // 60}m {seconds % 60}s"
    else:
        minutes = round(clay["print_seconds"] / 60)
        took = f"{minutes // 60:,}h {minutes % 60}m"
    return f"{weight} of wet clay ({volume}) · {took} to print"


def test_the_line_above_save_into_says_about_how_much_clay_the_wall_takes() -> None:
    out = _run(
        r"""
  // The line as it reads, and the figures the studio app gives for the plan
  // asked for last.
  const line = () => ({
    shown: shown("#tessClayReadout"),
    words: words("#tessClayReadout"),
    title: $("#tessClayReadout").title,
  });
  const asked = async () => {
    const body = bodies(PLAN).at(-1);
    const answer = await server(PLAN, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...body, picture: false }),
    });
    return { print: body.print, clay: (await answer.json()).clay };
  };
  out.empty = line();
  await smallWall(2, 1);
  out.first = { ...line(), ...(await asked()) };
  type("#tessWallWidth", 200);
  await settle(1000);
  out.wider = { ...line(), ...(await asked()) };
  type("#weaveFlow", 1.5);
  await settle(1000);
  out.flow = { ...line(), ...(await asked()) };
  click('[data-unit-choice="in"]');
  await settle(1000);
  out.inches = line();
  click('[data-unit-choice="mm"]');
  await settle(1000);
  // A solid inside, chosen in Mesh Mode for a pot while the wall is away.
  click("#weaveModeButton");
  await settle(500);
  click('input[name="weaveInterior"][value="solid"]');
  click("#tessellationsModeButton");
  await settle(1000);
  out.solid = { ...line(), ...(await asked()) };
""",
        studio_controls=True,
    )
    assert out["empty"]["shown"] is False
    first = out["first"]
    assert first["print"] == {
        "flow_multiplier": 1,
        "lead_in": {"laps": 2, "clearance_mm": 15},
        "interior": "hollow",
        "bottom_layers": 0,
        "overlap_fraction": 0.2,
        "infill_spacing_beads": 3,
        # Ribs' closed edges, and whether Supports are on, which the count
        # leaves out and a tile's card says (requested 2026-12-08).
        "infill_base_layers": 0,
        "infill_cap_layers": 0,
        "supports": False,
    }
    assert first["shown"] is True
    assert first["words"] == f"About {_clay_figures(first['clay'])}"
    assert first["title"].startswith(
        "All 2 tiles, printed one after another. Wet clay at 1.8 g per cm³. The time between "
        "tiles, to clear the bed and fill the printer, is not counted, nor the clay pushed out "
        "before each tile starts. Worked out from the wall as it stands; Save all tiles with "
        "Print files on adds up the print files exactly. The heaviest tile, r01c0"
    )
    assert "bracket" not in first["title"] and "30%" not in first["title"]
    # A wider wall takes more clay, and more Clay flow more again.
    wider, flow = out["wider"], out["flow"]
    assert wider["words"] == f"About {_clay_figures(wider['clay'])}"
    assert wider["clay"]["wet_weight_g"] > first["clay"]["wet_weight_g"]
    assert flow["print"]["flow_multiplier"] == 1.5
    assert flow["clay"]["volume_mm3"] > wider["clay"]["volume_mm3"] * 1.4
    assert flow["words"] == f"About {_clay_figures(flow['clay'])}"
    inches = out["inches"]
    assert inches["words"] == f"About {_clay_figures(flow['clay'], inches=True)}"
    assert "bags of 25 lb." in inches["title"]
    # Since 2026-12-08 the wall's inside is its own: a pot's solid inside in
    # Mesh Mode leaves the wall's count, and its print files, as they were.
    # What goes with the printer's settings is read from Mesh Mode's controls,
    # and on the wall's rail they hold the wall's hollow inside.
    pots = out["solid"]
    assert pots["print"]["interior"] == "hollow"
    assert pots["clay"]["solid_inside"] is False
    assert pots["clay"] == flow["clay"]
    assert pots["words"] == f"About {_clay_figures(pots['clay'])}"
    assert "30%" not in pots["title"]


def test_a_one_line_tiles_brackets_are_counted_and_said() -> None:
    out = _run(
        r"""
  await smallWall(2, 1);
  click('input[name="tessDesign"][value="line"]');
  await settle(1000);
  out.title = $("#tessClayReadout").title;
  out.shown = shown("#tessClayReadout");
"""
    )
    assert out["shown"] is True
    assert "The brackets count: they are printed, then wired off." in out["title"]


def test_a_save_whose_print_files_all_came_gives_the_exact_figures() -> None:
    clay = {
        "tiles": 6,
        "volume_mm3": 22_900_000.0,
        "wet_weight_g": 41_220.0,
        "print_seconds": 38 * 3600 + 20 * 60 + 10,
        "heaviest": {
            "name": "r02c03",
            "volume_mm3": 4e6,
            "wet_weight_g": 7200.0,
            "print_seconds": 7000.0,
        },
    }
    finished = _finished(6, {**_print_files(6), "clay": clay})
    missing = _finished(6, {**_print_files(5, ["r01c01"]), "clay": {**clay, "tiles": 5}})
    stopped = {
        **_cut_short("stopped", 3),
        "print_files": {**_print_files(3), "clay": {**clay, "tiles": 3}},
    }
    out = _run(
        r"""
  await smallWall(3, 2, 240);
  const ends = async (status) => {
    save = {
      start: [{ export_id: "export_1", folder: FOLDER, total: 6 }],
      statuses: [[{ folder: FOLDER, picture: null, ...status }]],
    };
    click("#tessSaveAllButton");
    await settle(600);
    save = null;
    return { words: words("#tessClayReadout"), title: $("#tessClayReadout").title };
  };
  out.missing = await ends(MISSING);
  out.stopped = await ends(STOPPED);
  out.off = await ends(OFF);
  out.all = await ends(FINISHED);
  out.footnote = words("#tessSaveFootnote");
  type("#tessWallWidth", 300);
  await settle(1000);
  out.resized = words("#tessClayReadout");
""",
        FINISHED=finished,
        MISSING=missing,
        STOPPED=stopped,
        OFF=_finished(6, None),
    )
    for ending in ("missing", "stopped", "off"):
        assert out[ending]["words"].startswith("About "), ending
        assert "print files in" not in out[ending]["title"], ending
    assert out["all"]["words"] == (
        "41.2 kg of wet clay (22.9 L) · 38h 20m to print, from the print files"
    )
    assert f"Added up from the 6 print files in {FOLDER}." in out["all"]["title"]
    assert "The heaviest tile, r02c03, takes about 7.2 kg and 1h 57m." in out["all"]["title"]
    # The line under the button is as it always was.
    assert out["footnote"] == ENDINGS["every-print-file-made"][1]
    # A change to the wall takes the exact figures back to the running ones.
    assert out["resized"].startswith("About ")


def test_a_save_that_cannot_start_or_is_lost_says_so_and_can_be_tried_again() -> None:
    out = _run(
        r"""
  await smallWall(2, 1);
  const ended = async () => {
    click("#tessSaveAllButton");
    await settle(600);
    save = null;
    return { ...view(), saving: wall.state().exporting };
  };
  // Asked of the studio app itself: it writes nothing for a folder it turns away.
  type("#tessFolder", "");
  out.noFolder = await ended();
  type("#tessFolder", "tiles");
  out.aNameOnItsOwn = await ended();
  type("#tessFolder", "/walls");
  // Turned away with no words of its own.
  save = { start: [{}, 500] };
  out.noWords = await ended();
  // Started, and then the studio app has no such save.
  save = { start: [{ export_id: "export_gone", folder: FOLDER, total: 2 }] };
  out.gone = await ended();
  save = { start: [{ export_id: "export_1", folder: FOLDER, total: 2 }], statuses: [[{}, 500]] };
  out.lost = await ended();
"""
    )
    lines = {
        "noFolder": "Choose a folder to save the tiles into.",
        "aNameOnItsOwn": "Clayline can't save into that folder. Choose another folder.",
        "noWords": "Clayline couldn't save the tiles. Try again.",
        "gone": "Clayline no longer has that save. Any tiles it wrote are still in their folder.",
        "lost": "Clayline lost track of this save. The tiles it wrote are in their folder.",
    }
    for name, line in lines.items():
        assert out[name]["footnote"] == line, name
        assert out[name]["chip"] == ["Not saved", "error"], name
        assert out[name]["saveAll"] is True and out[name]["stop"] is False, name
        assert out[name]["saveLabel"] == "Save all tiles" and out[name]["saving"] is False, name


def test_print_files_wait_when_mesh_mode_cannot_say_how_it_is_set() -> None:
    out = _run(
        r"""
  await smallWall(2, 1);
  const done = {
    state: "finished", done: 2, total: 2, folder: FOLDER, sheet: SHEET, picture: null,
    message: null, print_files: null,
  };
  save = { start: [{ export_id: "export_1", folder: FOLDER, total: 2 }], statuses: [[done]] };
  const meshMode = window.claylineWeaveMode;
  window.claylineWeaveMode = {
    ...meshMode,
    wallTileRequests() { throw new Error("Mesh Mode is not ready"); },
  };
  click("#tessSaveAllButton");
  await settle(600);
  out.refused = { ...view(), saving: wall.state().exporting, posted: posted.length };
  // With Print files off Mesh Mode is not asked, and the tiles are saved.
  toggle("#tessPrintFiles", false);
  out.switchedOff = view();
  click("#tessSaveAllButton");
  await settle(600);
  out.tilesOnly = { ...view(), posted: posted.length, printFiles: "print_files" in posted[0] };
  // With Mesh Mode itself again the same button saves the print files too.
  window.claylineWeaveMode = meshMode;
  toggle("#tessPrintFiles", true);
  click("#tessSaveAllButton");
  await settle(600);
  out.again = { posted: posted.length, printFiles: "print_files" in posted[1] };
  out.reachedTheApp = sent(EXPORT).length;
"""
    )
    refused = out["refused"]
    assert refused["footnote"] == NO_PRINT_SETTINGS
    assert refused["chip"] == ["Not saved", "error"]
    assert refused["posted"] == 0 and refused["saving"] is False
    assert refused["saveAll"] is True and refused["stop"] is False
    assert refused["saveLabel"] == "Save all tiles"

    assert out["switchedOff"]["chip"] == ["Ready", "exact"]
    assert out["switchedOff"]["footnote"] == f"2 files {INTO_A_NEW_FOLDER}"
    assert out["tilesOnly"]["posted"] == 1 and out["tilesOnly"]["printFiles"] is False
    assert out["tilesOnly"]["chip"] == ["Saved", "exact"]
    assert out["again"] == {"posted": 2, "printFiles": True}
    assert out["reachedTheApp"] == 0


def test_stop_shows_while_a_save_runs_asks_once_and_the_page_ends_on_stopped() -> None:
    out = _run(
        r"""
  await smallWall(3, 2, 240);
  const running = (done) => ({
    state: "running", done, total: 6, folder: FOLDER, sheet: null, picture: null,
    message: null, print_files: { made: done, without: [], warned: [] },
  });
  const seen = () => ({ ...view(), stopUsable: usable("#tessStopButton") });
  out.before = seen();
  save = {
    start: [{ export_id: "export_1", folder: FOLDER, total: 6 }],
    statuses: [[running(1)]],
    // The tile being written is finished first, so the save is still running.
    stop: [running(1)],
  };
  click("#tessSaveAllButton");
  await settle(0);
  out.started = seen();
  await settle(500);
  out.oneDone = seen();
  click("#tessStopButton");
  click("#tessStopButton");
  out.askedAtOnce = stops.length;
  await settle(0);
  out.stopping = seen();
  save.statuses = [[{ ...running(2), state: "stopped" }]];
  await settle(500);
  out.stopped = { ...seen(), saving: wall.state().exporting };
  out.stops = stops;
"""
    )
    assert out["before"]["stop"] is False

    started = out["started"]
    assert started["chip"] == ["Saving…", "transient"] and started["saveLabel"] == "Saving…"
    assert started["saveAll"] is False
    assert started["stop"] is True and started["stopUsable"] is True
    assert started["footnote"] == "Saving tile 1 of 6 and its print file…"
    assert out["oneDone"]["footnote"] == "Saving tile 2 of 6 and its print file…"

    # Pressed twice, asked once: the button waits for the save to wind up.
    assert out["askedAtOnce"] == 1
    assert out["stops"] == [
        {"method": "POST", "path": "/api/tessellations/export/export_1/stop", "body": None}
    ]
    stopping = out["stopping"]
    assert stopping["stop"] is True and stopping["stopUsable"] is False
    assert stopping["chip"] == ["Saving…", "transient"] and stopping["saveAll"] is False

    stopped = out["stopped"]
    assert stopped["footnote"] == f"Stopped. 2 tiles are in {FOLDER}."
    assert stopped["chip"] == ["Stopped", "warning"]
    assert stopped["stop"] is False and stopped["saving"] is False
    assert stopped["saveAll"] is True and stopped["saveLabel"] == "Save all tiles"


def test_one_small_wall_is_saved_with_its_print_file_into_the_folder_chosen(
    tmp_path: Path,
) -> None:
    out = _run(
        r"""
  await smallWall(1, 1, 60);
  type("#tessFolder", CHOSEN);
  // What the studio app says about the save, kept as the page hears it.
  const heard = [];
  const through = window.fetch;
  window.fetch = async (url, init) => {
    const response = await through(url, init);
    if (String(url).startsWith(`${EXPORT}/`)) heard.push(await response.json());
    return response;
  };
  out.before = view();
  click("#tessSaveAllButton");
  await settle(0);
  out.during = view();
  await saved();
  out.ended = { ...view(), saving: wall.state().exporting };
  out.status = heard[heard.length - 1];
  out.posted = bodies(EXPORT).map((body) => Object.keys(body).sort());
  out.clay = words("#tessClayReadout");
""",
        CHOSEN=str(tmp_path / "walls"),
    )
    assert out["before"]["footnote"] == f"1 tile and its print file {INTO_A_NEW_FOLDER}"
    during = out["during"]
    assert during["chip"] == ["Saving…", "transient"] and during["saveLabel"] == "Saving…"
    assert during["footnote"] == "Saving tile 1 of 1 and its print file…"
    assert during["saveAll"] is False and during["stop"] is True
    # The save keeps the wall file in the folder too (requested 2026-12-08).
    assert out["posted"] == [
        ["file_type", "folder", "job", "print", "print_files", "relief_id", "wall_file"]
    ]

    # A new folder inside the one chosen, named for the wall.
    folder = tmp_path / "walls" / "bump-1x1-flat"
    status = out["status"]
    assert status["state"] == "finished" and status["folder"] == str(folder)
    assert (status["done"], status["total"]) == (1, 1)
    assert status["print_files"]["made"] == 1 and status["print_files"]["without"] == []
    assert sorted(path.name for path in folder.iterdir()) == [
        "bump-r01c01.gcode",
        "bump-r01c01.obj",
        "bump-tile-sheet.html",
        "bump-wall.png",
        "bump.clayline",
    ]
    # The sheet says the wall file is there (requested 2026-12-08).
    sheet = (folder / "bump-tile-sheet.html").read_text(encoding="utf-8")
    assert "To make a tile again, open <b>bump.clayline</b> in Clayline." in sheet
    # The print file is the saved tile's own, at the wall's coil width and layer height.
    head = (folder / "bump-r01c01.gcode").read_text(encoding="utf-8")
    head = head[: head.index("; CLAYLINE_HEADER_END")]
    said = dict(line[2:].split("=", 1) for line in head.splitlines() if "=" in line)
    assert said["parameter.source_mesh"] == "bump-r01c01.obj"
    assert float(said["bead_width_mm"]) == 5.0 and float(said["layer_height_mm"]) == 1.5

    # Mesh Mode's own final check decides whether the tile carries a warning.
    warning, kind = "", "exact"
    if status["print_files"]["warned"]:
        assert status["print_files"]["warned"] == ["r01c01"]
        warning = f" Mesh Mode has a warning about the print file of r01c01: {READ_ONE}"
        kind = "warning"
    ended = out["ended"]
    assert ended["footnote"] == (
        f"Saved 1 tile and its print file into {folder}.{warning} "
        "Open bump-tile-sheet.html there for the map of the wall."
    )
    assert ended["chip"] == ["Saved", kind]
    assert ended["saving"] is False and ended["saveAll"] is True and ended["stop"] is False
    # The line above Save into now gives the print file's own figures
    # (requested 2026-12-07).
    clay = status["print_files"]["clay"]
    assert clay["tiles"] == 1 and clay["heaviest"]["name"] == "r01c01"
    assert out["clay"] == f"{_clay_figures(clay)}, from the print files"


# ------------------------------------------------- a relief Clayline let go of


def test_a_relief_clayline_has_let_go_of_is_sent_again_for_the_next_wall() -> None:
    out = _run(
        r"""
  await smallWall(2, 1);
  const first = wall.state().relief.relief_id;
  await forgotten();
  type("#tessColumns", 3);
  await settle(1000);
  out.after = view();
  out.sentAgain = sent(RELIEF).filter((request) => request.url.includes("bump.obj")).length;
  out.plans = bodies(PLAN).slice(-2).map((body) => body.relief_id === first);
  out.sameRelief = wall.state().relief.relief_id === first;
"""
    )
    # The potter sees the wall they asked for, and nothing about the relief.
    assert out["after"]["chip"] == ["Ready", "exact"] and out["after"]["stage"] == ["Wall"]
    assert out["after"]["title"] == "bump · 3 × 1 tiles" and out["after"]["saveAll"] is True
    assert out["sentAgain"] == 2 and out["sameRelief"] is False
    assert out["plans"] == [True, False]


def test_a_tile_is_still_saved_after_clayline_has_let_go_of_the_relief() -> None:
    out = _run(
        r"""
  await smallWall(2, 1);
  point("click", 20, 75);
  const first = wall.state().relief.relief_id;
  await forgotten();
  click("#tessSaveTileButton");
  await settle(1000);
  out.card = card();
  out.asked = bodies(TILE).map((body) => body.relief_id === first);
  out.sentAgain = sent(RELIEF).filter((request) => request.url.includes("bump.obj")).length;
"""
    )
    assert out["card"]["name"] == "Tile r01c01" and out["card"]["status"] == ""
    assert out["asked"] == [True, False]
    assert out["sentAgain"] == 2


def test_save_all_tiles_goes_ahead_after_clayline_has_let_go_of_the_relief(
    tmp_path: Path,
) -> None:
    out = _run(
        r"""
  await smallWall(1, 1, 60);
  toggle("#tessPrintFiles", false);
  type("#tessFolder", CHOSEN);
  const first = wall.state().relief.relief_id;
  await forgotten();
  click("#tessSaveAllButton");
  await saved();
  out.ended = view();
  out.asked = bodies(EXPORT).map((body) => body.relief_id === first);
  out.sentAgain = sent(RELIEF).filter((request) => request.url.includes("bump.obj")).length;
""",
        CHOSEN=str(tmp_path / "walls"),
    )
    # The potter sees one click save the wall. Behind it the relief is sent again,
    # as it is for a plan or a tile, and the save is asked for once more with the
    # relief Clayline now has.
    folder = tmp_path / "walls" / "bump-1x1-flat"
    seen = {
        "chip": out["ended"]["chip"],
        "line": out["ended"]["footnote"],
        "the relief was sent": out["sentAgain"],
        "each save was asked for with the first relief": out["asked"],
    }
    assert seen == {
        "chip": ["Saved", "exact"],
        "line": (
            f"Saved 1 tile into {folder}. Open bump-tile-sheet.html there for the map of the wall."
        ),
        "the relief was sent": 2,
        "each save was asked for with the first relief": [True, False],
    }
    assert (folder / "bump-r01c01.obj").is_file()


# ------------------------------------------------------------------ the folder


def test_the_folder_the_mac_app_hands_back_is_shown_and_an_old_line_goes(home: Path) -> None:
    out = _run(
        r"""
  out.start = { folder: $("#tessFolder").value, choose: shown("#tessChooseFolder") };
  await smallWall(2, 1);
  toggle("#tessPrintFiles", false);
  const done = {
    state: "finished", done: 2, total: 2, folder: FOLDER, sheet: SHEET, picture: null,
    message: null, print_files: null,
  };
  save = { start: [{ export_id: "export_1", folder: FOLDER, total: 2 }], statuses: [[done]] };
  click("#tessSaveAllButton");
  await settle(600);
  const seen = () => ({ folder: $("#tessFolder").value, ...view() });
  out.saved = seen();
  // No folder was chosen: the panel was closed, or answered with nothing to read.
  out.nothingChosen = [{ path: "" }, { path: "   " }, {}, null, undefined, { path: 7 }]
    .map((answer) => wall.folderChosen(answer));
  out.unchanged = seen();
  // A folder whose own name ends in a space.
  out.taken = wall.folderChosen({ path: "/Volumes/Studio/Walls " });
  out.chosen = seen();
  // Typing a folder does the same to a line about the last save.
  click("#tessSaveAllButton");
  await settle(600);
  out.savedAgain = seen();
  out.askedInto = posted.map((body) => body.folder);
  type("#tessFolder", "/Volumes/Studio/Other");
  out.typed = seen();
"""
    )
    # The panel starts with a folder in the potter's home. Outside the Mac app
    # there is no folder panel, so there is no button for one.
    assert out["start"] == {"folder": str(home / "Documents" / "Clayline tiles"), "choose": False}

    line = f"Saved 2 tiles into {FOLDER}. {THE_MAP}"
    assert out["saved"]["footnote"] == line and out["saved"]["chip"] == ["Saved", "exact"]
    assert out["nothingChosen"] == [False, False, False, False, False, False]
    assert out["unchanged"] == out["saved"]

    # The panel's answer is a folder that is there, so it goes in as it is and
    # the save is asked into it as it is: trimmed, a folder whose name ends in
    # a space could never be chosen (review 2026-12-06).
    assert out["taken"] is True
    chosen = out["chosen"]
    assert chosen["folder"] == "/Volumes/Studio/Walls "
    assert chosen["footnote"] == f"2 files {INTO_A_NEW_FOLDER}"
    assert chosen["chip"] == ["Ready", "exact"]

    assert out["savedAgain"]["footnote"] == line
    assert out["askedInto"] == [
        str(home / "Documents" / "Clayline tiles"),
        "/Volumes/Studio/Walls ",
    ]
    assert out["typed"]["folder"] == "/Volumes/Studio/Other"
    assert out["typed"]["footnote"] == f"2 files {INTO_A_NEW_FOLDER}"
    assert out["typed"]["chip"] == ["Ready", "exact"]


def test_in_the_mac_app_choose_asks_its_folder_panel_starting_from_the_folder_shown() -> None:
    out = _run(
        r"""
  out.choose = shown("#tessChooseFolder");
  type("#tessFolder", "/Volumes/Studio");
  click("#tessChooseFolder");
  out.asked = window.webkit.messageHandlers.claylineChooseFolder.asked;
  out.taken = wall.folderChosen({ path: "/Volumes/Studio/Walls" });
  out.folder = $("#tessFolder").value;
""",
        folder_panel=True,
    )
    assert out["choose"] is True
    assert out["asked"] == [{"current": "/Volumes/Studio"}]
    assert out["taken"] is True and out["folder"] == "/Volumes/Studio/Walls"


# ---------------------------------------------------------------- the menu bar


def test_the_menu_items_explain_themselves_and_save_only_a_wall_that_is_ready() -> None:
    out = _run(
        r"""
  const explained = (asked) => [asked, words("#tessSaveFootnote"), chip()];
  // File > Open asks for a relief, with the mark the Mac app picks its panel by.
  out.open = wall.open();
  out.asksFor = document.body.dataset.claylineFileRequest;
  out.nothingLoaded = wall.saveAll();
  out.gcode = explained(wall.explainGcode());
  // Save Project on the wall saves the wall, and says on the wall's own
  // project line when there is none yet (requested 2026-12-08).
  const keeping = () => [
    usable("#tessSaveProjectButton"), $("#tessSaveProjectButton").getAttribute("title"),
  ];
  out.project = [wall.saveProject(), words("#tessProjectStatus"), chip(), keeping()];

  type("#tessWallWidth", 160);
  type("#tessColumns", 2);
  await choose("bump.obj", BUMP);
  out.loaded = view().footnote;
  // Five rows of tiles too short to print.
  type("#tessRows", 5);
  await settle(1000);
  out.notReady = [wall.saveAll(), chip()];
  type("#tessRows", 1);
  await settle(1000);
  out.projectOverAWall = [wall.saveProject(), words("#tessSaveFootnote"), chip(), keeping()];

  const running = {
    state: "running", done: 0, total: 2, folder: FOLDER, sheet: null, picture: null,
    message: null, print_files: { made: 0, without: [], warned: [] },
  };
  save = { start: [{ export_id: "export_1", folder: FOLDER, total: 2 }], statuses: [[running]] };
  out.ready = wall.saveAll();
  await settle(0);
  out.saving = [chip(), words("#tessSaveFootnote"), posted.length];
  out.whileSaving = wall.saveAll();
  await settle(0);
  out.postedOnce = posted.length;
  // An explanation asked for from the menu is read even while a save runs.
  out.gcodeWhileSaving = explained(wall.explainGcode());
"""
    )
    assert out["open"] is True and out["asksFor"] == "relief"
    assert out["nothingLoaded"] is False
    assert out["gcode"] == [True, ABOUT_PRINT_FILES, ["Empty"]]
    assert out["project"] == [False, LOAD_FIRST, ["Empty"], [False, LOAD_FIRST]]

    # Loading a relief takes the explanation away: the line is about the wall again.
    assert out["loaded"] == f"2 tiles and their print files {INTO_A_NEW_FOLDER}"
    assert out["notReady"] == [False, ["Not ready", "warning"]]
    # Never said under Save all tiles: that line stays about the tiles.
    assert out["projectOverAWall"] == [
        True,
        f"2 tiles and their print files {INTO_A_NEW_FOLDER}",
        ["Ready", "exact"],
        [True, ABOUT_PROJECTS],
    ]

    assert out["ready"] is True
    assert out["saving"] == [
        ["Saving…", "transient"],
        "Saving tile 1 of 2 and its print file…",
        1,
    ]
    # One save at a time: Export Mesh pressed again starts nothing.
    assert out["whileSaving"] is False and out["postedOnce"] == 1
    assert out["gcodeWhileSaving"] == [True, ABOUT_PRINT_FILES, ["Saving…", "transient"]]


# ------------------------------------- a blank relief, and Weaves and Images


BLANK_FACTS = (
    "A flat face with no sculpture on it. Set its size under Wall, "
    "then lay Weaves and Images on it."
)
PATTERN_OFF = "Off: the wall prints as the relief alone."
PATTERN_EMPTY = "On. No Weave or Image is set yet: set one below."
PATTERN_NOT_SAVED = (
    "Weaves and Images are laid as the coil is laid, so they are only in the print files. "
    "With Print files off, each tile's file is the plain tile."
)
SUPPORTS_ON = (
    "This wall has Supports on. A wall with Weaves or Images prints without them: "
    "turn Supports off under Inside each tile before you save."
)

# A sine Weave so many millimetres deep, set in the panels the wall borrows.
_WEAVE = r"""
  const weave = async (amplitude) => {
    click('[data-wave-preset="sine"]');
    type("#weaveAmplitude", amplitude);
    await settle(1000);
  };
  const pattern = () => ({
    on: $("#tessPattern").checked,
    panels: shown("#tessPatternHost"),
    hint: words("#tessPatternHint"),
    caution: shown("#tessPrintFilesCaution") ? words("#tessPrintFilesCaution") : "",
  });
"""


def test_a_new_blank_relief_is_a_wall_of_any_size_cut_into_any_grid() -> None:
    """The example the feature was asked with (2026-12-06): 4 ft by 2 ft, 10 squares by 3."""

    out = _run(
        _WEAVE
        + r"""
  out.offered = [usable("#tessBlankButton"), usable("#tessEmptyBlankButton")];
  click("#tessEmptyBlankButton");
  await settle(1000);
  out.started = {
    ...view(),
    ...pattern(),
    height: $("#tessWallHeight").value,
    rows: $("#tessRows").value,
    depthBox: shown("#tessReliefDepthField"),
    turnRow: shown("#tessTurnRow"),
    blankHeight: wall.state().blankHeight,
    first: bodies(PLAN)[0],
  };
  type("#tessWallWidth", 1219.2);
  type("#tessWallHeight", 609.6);
  type("#tessColumns", 10);
  type("#tessRows", 3);
  await settle(1000);
  out.wall = { ...view(), facts: wall.state().plan.facts, asked: bodies(PLAN).at(-1) };
  out.warned = warned();
  out.filesRead = sent(RELIEF).length;
"""
    )
    assert out["offered"] == [True, True]

    # It starts at 36 by 24 inches, in tiles nearest
    # to square, with Weaves and Images on and their panels showing.
    started = out["started"]
    assert started["file"] == "New blank relief" and started["facts"] == BLANK_FACTS
    assert started["title"] == "Blank relief · 6 × 4 tiles"
    assert started["stage"] == ["Wall"] and started["chip"] == ["Ready", "exact"]
    assert started["wall"] == "914.4 × 609.6 mm on the wall"
    assert (started["height"], started["rows"], started["blankHeight"]) == ("609.6", "4", 609.6)
    assert started["depthBox"] is False and started["turnRow"] is False
    assert started["on"] is True and started["panels"] is True
    assert started["hint"] == PATTERN_EMPTY
    assert started["first"]["blank"] == {"height_mm": 609.6}
    assert started["first"]["job"]["wall_width_mm"] == 914.4
    assert "relief_id" not in started["first"] and "pattern" in started["first"]

    # Width and Height are each typed: a blank relief has no proportions to keep.
    wall = out["wall"]
    assert wall["asked"]["blank"] == {"height_mm": 609.6}
    job = wall["asked"]["job"]
    assert (job["wall_width_mm"], job["columns"], job["rows"]) == (1219.2, 10, 3)
    assert wall["facts"]["wall_fired"] == [1219.2, 609.6] and wall["facts"]["tiles"] == 30
    assert wall["title"] == "Blank relief · 10 × 3 tiles"
    assert wall["wall"] == "1,219 × 610 mm on the wall"
    assert wall["saveAll"] is True and out["warned"] == []
    # No file was ever read for it.
    assert out["filesRead"] == 0


def test_the_wall_borrows_mesh_modes_printer_weaves_and_images_and_hands_them_back() -> None:
    out = _run(
        r"""
  const panels = ["printer", "pattern", "images", "inside", "supports"]
    .map((name) => $(`section[data-weave-section="${name}"]`));
  const rail = $('section[data-weave-section="form"]').parentNode;
  // The wall's own rail: the Printer panel is the first thing in it, then Relief.
  const wallRail = $("#tessPrinterHost").parentNode;
  const top = () => wallRail.children.slice(0, 2)
    .map((place) => place.id || place.dataset.section);
  out.top = top();
  out.printerFirst = $("#tessPrinterHost").firstElementChild
    === $('section[data-weave-section="printer"]');
  const named = (key) => $(`[data-image-key="${key}"]`).closest("label").querySelector("span");
  const said = () => ({
    ribs: $('[data-twist-preset="0"]').title,
    spiral: $('[data-twist-preset="0.1"]').title,
    twist: $("#weaveTwistField").getAttribute("title"),
    wavelength: $("#weaveWavelengthField").getAttribute("title"),
    intro: words("#weaveImagesIntro"),
    placement: $('[data-image-key="placement"] option[value="repeat"]').textContent,
    copies: named("repeats").textContent,
    across: named("offset_around_deg").textContent,
  });
  const places = () => panels.map((panel) => panel.parentNode.id || "the rail it came from");
  const order = () => rail.children
    .filter((section) => section.dataset.weaveSection)
    .map((section) => section.dataset.weaveSection);
  // The preamble has already shown the wall. While the wave is flat the Twist
  // presets are greyed and say why, on the wall as in Mesh Mode.
  out.greyed = said().ribs;
  click('[data-wave-preset="sine"]');
  await settle(0);
  out.onTheWall = { places: places(), said: said(), left: order() };
  click("#weaveModeButton");
  out.inMeshMode = { places: places(), said: said(), order: order() };
  click("#tessellationsModeButton");
  out.again = places();
  click("#tilesModeButton");
  out.inDraw = { places: places(), order: order() };
"""
    )
    assert out["greyed"] == (
        "Amplitude, Wavelength, Twist and Wave depth have no visible effect while the wave is flat."
    )
    # Mesh Mode's Printer panel heads the wall's rail, over Relief (requested 2026-12-06).
    assert out["top"] == ["tessPrinterHost", "relief"] and out["printerFirst"] is True
    on_the_wall = out["onTheWall"]
    # Inside and Supports sit under Inside each tile, holding the wall's own
    # values (requested 2026-12-08).
    assert on_the_wall["places"] == [
        "tessPrinterHost",
        "tessPatternHost",
        "tessPatternHost",
        "tessInsideHost",
        "tessSupportsHost",
    ]
    assert on_the_wall["left"] == ["form", "wall", "print"]
    # A wall's ribs run level along it, and an Image repeats across it. On a
    # wall Twist sets how far apart the ridges lie, and Wavelength is that
    # spacing only at Twist 0 (found 2026-12-10).
    assert on_the_wall["said"] == {
        "ribs": (
            "Line the wave's peaks up from layer to layer: ridges that run level along the wall."
        ),
        "spiral": (
            "Step the wave a little further on each layer: ridges that climb across the wall."
        ),
        "twist": (
            "How far each layer's wave steps on from the layer before, in cycles. On a wall this "
            "alone sets how far apart the ridges lie across it: the layer height divided by "
            "Twist, so 15 mm at 0.1 with 1.5 mm layers. Wavelength then tilts the ridges, and "
            "once it is much longer than that spacing it changes little."
        ),
        "wavelength": (
            "Crest-to-crest spacing, in millimetres, straight up the wall while Rotate is 0. A "
            "wall keeps it exactly, with no rounding to a whole count. It is the spacing across "
            "the ridges only at Twist 0: Twist packs them closer."
        ),
        "intro": (
            "Repeat a depth map across the wall, or lay a single image on it. "
            "Images and Weaves add together."
        ),
        "placement": "Repeat across",
        "copies": "Copies across",
        "across": "Position across (°)",
    }

    # Mesh Mode has its panels back where they were, saying what they said.
    in_mesh_mode = out["inMeshMode"]
    everywhere = ["printer", "form", "wall", "pattern", "images", "inside", "supports", "print"]
    assert in_mesh_mode["places"] == ["the rail it came from"] * 5
    assert in_mesh_mode["order"] == everywhere
    assert in_mesh_mode["said"] == {
        "ribs": "Align neighbouring wave peaks into vertical ribs.",
        "spiral": "Turn the waveform gradually into a rising spiral.",
        "twist": "How many waveform cycles the pattern turns between neighbouring layers.",
        "wavelength": (
            "Physical crest-to-crest spacing in millimetres; each closed ring rounds to a whole "
            "wave count."
        ),
        "intro": (
            "Wrap a repeating depth map around the form, or lay a single image against "
            "the clay. Images and Weaves add together."
        ),
        "placement": "Repeat around",
        "copies": "Copies around",
        "across": "Position around (°)",
    }
    assert out["again"] == on_the_wall["places"]
    assert out["inDraw"] == {"places": ["the rail it came from"] * 5, "order": everywhere}


def test_weaves_and_images_are_switched_on_for_a_wall_and_shape_its_tiles() -> None:
    out = _run(
        _WEAVE
        + r"""
  await smallWall(2, 1);
  const depth = () => wall.state().plan.facts.tile_depth_fired[0];
  out.off = { ...pattern(), asked: "pattern" in bodies(PLAN).at(-1), depth: depth() };

  // Mesh Mode's weave is set first: the wall leaves it alone until its switch is on.
  await weave(2);
  out.stillOff = { ...pattern(), asked: "pattern" in bodies(PLAN).at(-1) };

  toggle("#tessPattern", true);
  await settle(1000);
  out.on = {
    ...pattern(),
    amplitude: bodies(PLAN).at(-1).pattern.settings.amplitude,
    swing: wall.state().plan.pattern,
    depth: depth(),
    standsOut: wall.state().plan.depth.stands_out,
    saveAll: view().saveAll,
  };

  // A change in the borrowed panels is the wall's at once.
  type("#weaveAmplitude", 3);
  await settle(1000);
  out.deeper = {
    hint: pattern().hint,
    amplitude: bodies(PLAN).at(-1).pattern.settings.amplitude,
    standsOut: wall.state().plan.depth.stands_out,
  };
  // A weave switched off lays nothing: the wall is plain again, and says so.
  toggle("#weaveUseWeave", false);
  await settle(1000);
  out.unused = { ...pattern(), swing: wall.state().plan.pattern, depth: depth() };
  toggle("#weaveUseWeave", true);
  type("#weaveAmplitude", 2);
  await settle(1000);

  // The Weaves and Images are only in the print files.
  toggle("#tessPrintFiles", false);
  out.tilesOnly = pattern().caution;
  toggle("#tessPrintFiles", true);
  out.withPrintFiles = pattern().caution;
  // What Mesh Mode is set to that a wall with a pattern cannot print with.
  const meshMode = window.claylineWeaveMode;
  const set = (more) => {
    window.claylineWeaveMode = {
      ...meshMode, wallPattern: () => ({ ...meshMode.wallPattern(), ...more }),
    };
    wall.patternChanged(true);
  };
  set({ vase: true });
  out.vase = pattern().caution;
  set({ vase: false, supports: true });
  out.supports = pattern().caution;
  window.claylineWeaveMode = meshMode;
  wall.patternChanged(true);
  out.neither = pattern().caution;
  // The wall's own Supports, turned on before its Weaves and Images: the
  // line says so, and its row stays usable so they can be turned off.
  toggle("#tessPattern", false);
  await settle(1000);
  toggle("#tessSupports", true);
  await settle(1000);
  toggle("#tessPattern", true);
  await settle(1000);
  out.wallsOwn = { caution: pattern().caution, usable: !$("#tessSupports").disabled };
  toggle("#tessSupports", false);
  await settle(1000);
  out.wallsOwnOff = {
    caution: pattern().caution,
    greyed: $("#tessSupports").disabled,
    hint: words("#tessSupportsHint"),
  };

  toggle("#tessPattern", false);
  await settle(1000);
  out.offAgain = { ...pattern(), asked: "pattern" in bodies(PLAN).at(-1), depth: depth() };
"""
    )
    off = out["off"]
    assert (off["on"], off["panels"], off["hint"]) == (False, False, PATTERN_OFF)
    assert off["asked"] is False
    still_off = out["stillOff"]
    assert still_off["on"] is False and still_off["asked"] is False

    # On, the wall is asked for with the pattern, and its tiles are drawn deeper
    # by as far as the face moves in.
    on = out["on"]
    assert on["on"] is True and on["panels"] is True
    assert on["amplitude"] == 2
    assert on["swing"] == {"inward_fired": 2, "outward_fired": 2}
    # Since 2026-12-08 the line says how far the wall stands out, not how much
    # deeper each tile is drawn.
    assert on["hint"] == (
        "On. The face moves up to 2 mm in and 2 mm out. "
        f"The wall stands out up to {round(on['standsOut'], 1):g} mm."
    )
    assert on["depth"] == pytest.approx(off["depth"] + 2)
    assert on["saveAll"] is True and on["caution"] == ""

    deeper = out["deeper"]
    assert deeper["amplitude"] == 3
    assert deeper["hint"] == (
        "On. The face moves up to 3 mm in and 3 mm out. "
        f"The wall stands out up to {round(deeper['standsOut'], 1):g} mm."
    )
    # Each millimetre more each way adds one to the trough and one to the crest.
    assert deeper["standsOut"] == pytest.approx(on["standsOut"] + 2, abs=0.05)
    unused = out["unused"]
    assert unused["hint"] == PATTERN_EMPTY and unused["swing"] is None
    assert unused["depth"] == pytest.approx(off["depth"])

    assert out["tilesOnly"] == PATTERN_NOT_SAVED and out["withPrintFiles"] == ""
    # Vase mode lays the pattern on the face as it climbs, so it needs no word,
    # and since 2026-12-08 Mesh Mode's Supports are a pot's, not the wall's.
    assert out["vase"] == "" and out["supports"] == ""
    assert out["neither"] == ""
    # The wall's own Supports are said beside Print files, and can be turned off.
    assert out["wallsOwn"] == {"caution": SUPPORTS_ON, "usable": True}
    assert out["wallsOwnOff"]["caution"] == ""
    # Off, the row is greyed and says the clay's reason in place.
    assert out["wallsOwnOff"]["greyed"] is True
    assert out["wallsOwnOff"]["hint"] == (
        "A wall with Weaves or Images prints without supports: they are built "
        "round the plain tile and would not fit its face."
    )

    off_again = out["offAgain"]
    assert (off_again["on"], off_again["panels"], off_again["hint"]) == (False, False, PATTERN_OFF)
    assert off_again["asked"] is False and off_again["depth"] == pytest.approx(off["depth"])


def test_a_one_line_walls_pattern_moves_its_coil_and_needs_no_word_about_vase_mode() -> None:
    """Requested 2026-12-07: a one-line tile has no body to make deeper, and
    its print files are made with Vase mode and Supports off, whatever Mesh
    Mode has, so the line under Print files says nothing about them."""

    out = _run(
        _WEAVE
        + r"""
  await smallWall(2, 1);
  click('input[name="tessDesign"][value="line"]');
  await weave(2);
  toggle("#tessPattern", true);
  await settle(1000);
  out.on = { ...pattern(), ok: wall.state().plan.ok, design: wall.state().plan.facts?.design };
  const meshMode = window.claylineWeaveMode;
  const set = (more) => {
    window.claylineWeaveMode = {
      ...meshMode, wallPattern: () => ({ ...meshMode.wallPattern(), ...more }),
    };
    wall.patternChanged(true);
  };
  set({ vase: true });
  out.vase = pattern().caution;
  set({ vase: false, supports: true });
  out.supports = pattern().caution;
  window.claylineWeaveMode = meshMode;
  wall.patternChanged(true);
  toggle("#tessPrintFiles", false);
  out.tilesOnly = pattern().caution;
"""
    )
    on = out["on"]
    assert on["ok"] is True and on["design"] == "line"
    assert on["hint"].startswith("On. The face moves up to") and "deeper" not in on["hint"]
    assert out["vase"] == "" and out["supports"] == ""
    # Weaves and Images are still only in the print files.
    assert out["tilesOnly"] == PATTERN_NOT_SAVED


def test_choosing_a_picture_for_an_image_switches_the_walls_weaves_and_images_on() -> None:
    """Requested 2026-12-06: a chosen picture turns its wall's Weaves and Images on."""

    out = _run(
        _WEAVE
        + r"""
  await smallWall(2, 1);
  out.off = pattern();
  const before = jobs().length;
  // What Mesh Mode calls when a picture is chosen while the wall is showing.
  wall.imageChosen();
  await settle(1000);
  out.on = {
    ...pattern(), planned: jobs().length - before, asked: "pattern" in bodies(PLAN).at(-1),
  };
  // Already on, a second picture changes nothing here.
  wall.imageChosen();
  await settle(1000);
  out.again = jobs().length - before;
  // Off again, an Image added in Mesh Mode's own panel turns it on the same way.
  toggle("#tessPattern", false);
  await settle(1000);
  out.offAgain = pattern().on;
  click("#weaveAddImage");
  await settle(1000);
  out.added = {
    ...pattern(),
    images: page.patternObject().images.length,
    asked: (bodies(PLAN).at(-1).pattern?.images || []).length,
  };
"""
    )
    off = out["off"]
    assert (off["on"], off["panels"]) == (False, False)
    on = out["on"]
    assert (on["on"], on["panels"], on["hint"]) == (True, True, PATTERN_EMPTY)
    assert on["planned"] == 1 and on["asked"] is True
    assert out["again"] == 1
    assert out["offAgain"] is False
    added = out["added"]
    assert added["on"] is True and added["panels"] is True
    assert added["images"] == 1 and added["asked"] == 1


def test_the_walls_printed_size_is_its_size_before_the_clay_shrinks() -> None:
    """The size an Image fitted to the wall is stretched to (requested 2026-12-06)."""

    out = _run(
        r"""
  out.none = wall.wallPrintedSize();
  click("#tessEmptyBlankButton");
  await settle(1000);
  out.blank = wall.wallPrintedSize();
  type("#tessShrinkage", 10);
  await settle(1000);
  out.shrunk = { size: wall.wallPrintedSize(), printed: wall.state().plan.facts.wall_printed };
  await smallWall(2, 1);
  out.relief = { size: wall.wallPrintedSize(), printed: wall.state().plan.facts.wall_printed };
"""
    )
    # No wall, no size.
    assert out["none"] is None
    # A blank wall starts at three feet by two; at 0 shrinkage it prints as it fires.
    assert out["blank"] == {"width_mm": 914.4, "height_mm": 609.6}
    # Clay that shrinks 10% is printed larger by 1 / 0.9, as the tile maker prints it.
    shrunk = out["shrunk"]
    assert shrunk["size"] == {
        "width_mm": pytest.approx(914.4 / 0.9),
        "height_mm": pytest.approx(609.6 / 0.9),
    }
    assert [shrunk["size"]["width_mm"], shrunk["size"]["height_mm"]] == pytest.approx(
        shrunk["printed"]
    )
    # A loaded relief keeps its proportions: 160 wide is 96 tall, printed larger the same way.
    relief = out["relief"]
    assert relief["size"] == {
        "width_mm": pytest.approx(160 / 0.9),
        "height_mm": pytest.approx(96 / 0.9),
    }
    assert [relief["size"]["width_mm"], relief["size"]["height_mm"]] == pytest.approx(
        relief["printed"]
    )


def test_a_printer_changed_on_the_wall_replans_it_and_mesh_mode_catches_up_on_return() -> None:
    """Requested 2026-12-06: the Printer panel heads the wall's rail.

    A new printer on the wall plans the wall again. Mesh Mode's own form is
    placed for it when Mesh Mode is shown, not in the background.
    """

    out = _run(
        r"""
  await smallWall(2, 1);
  // Mesh Mode has a form of its own.
  page.S.file = new File([Buffer.from(BUMP, "base64")], "vase.obj");
  const placed = () => sent("/api/weave/mesh").length;
  // Anything asked of the studio app for Mesh Mode's own form.
  const formWork = () => requests.filter((request) => (
    /^\/api\/weave\/(mesh|slice|modulate|finalize|support-analysis)\b/.test(request.url)
  )).length;
  const plans = jobs().length;
  type("#weaveProfile", "generic-marlin-paste");
  await settle(1000);
  out.onTheWall = {
    planned: jobs().length - plans,
    profile: jobs().at(-1).profile,
    placed: placed(),
    waiting: page.S.printerChangedOnWall,
    chip: view().chip,
  };
  // A coil typed and a nozzle chosen on the wall change the wall only.
  type("#weaveBeadWidth", 4.5);
  await settle(1000);
  type("#weaveNozzle", "4");
  await settle(1000);
  out.more = { coil: jobs().at(-1).coil_mm, work: formWork(), chip: view().chip };
  click("#weaveModeButton");
  await settle(1000);
  out.inMeshMode = { placed: placed(), waiting: page.S.printerChangedOnWall };
  // A layer height set in Mesh Mode is the wall's when the wall shows again.
  type("#weaveLayerHeight", 1.4);
  const before = jobs().length;
  click("#tessellationsModeButton");
  await settle(1000);
  out.back = {
    planned: jobs().length - before,
    layer: jobs().at(-1).layer_mm,
    coil: jobs().at(-1).coil_mm,
    profile: jobs().at(-1).profile,
  };
"""
    )
    on_the_wall = out["onTheWall"]
    assert on_the_wall["planned"] == 1 and on_the_wall["profile"] == "generic-marlin-paste"
    assert on_the_wall["placed"] == 0 and on_the_wall["waiting"] is True
    assert on_the_wall["chip"] == ["Ready", "exact"]
    # Nothing is asked for Mesh Mode's form while the wall is showing.
    assert out["more"] == {"coil": 4.5, "work": 0, "chip": ["Ready", "exact"]}
    # Back in Mesh Mode its form is placed once for the new printer.
    assert out["inMeshMode"] == {"placed": 1, "waiting": False}
    back = out["back"]
    assert back["planned"] == 1 and back["layer"] == 1.4 and back["coil"] == 4.5
    assert back["profile"] == "generic-marlin-paste"


def test_a_patterned_wall_is_saved_and_opened_with_its_weaves_and_images() -> None:
    out = _run(
        _WEAVE
        + r"""
  await smallWall(2, 1);
  toggle("#tessPattern", true);
  await weave(2);
  out.swing = wall.state().plan.pattern;

  const done = {
    state: "finished", done: 2, total: 2, folder: FOLDER, sheet: SHEET, picture: null,
    message: null, print_files: null,
  };
  save = { start: [{ export_id: "export_1", folder: FOLDER, total: 2 }], statuses: [[done]] };
  click("#tessSaveAllButton");
  await settle(600);
  save = null;

  // Mesh Mode is handed a tile of this wall, and told it carries the wall's pattern.
  const meshMode = window.claylineWeaveMode;
  const handed = [];
  window.claylineWeaveMode = {
    ...meshMode,
    openWallTile(file, facts) {
      handed.push(facts);
      return true;
    },
  };
  point("click", 10, 10);
  click("#tessOpenTileButton");
  await settle(4000);
  window.claylineWeaveMode = meshMode;
  out.handed = handed;
  out.tile = bodies(TILE).at(-1);
  out.posted = posted;
"""
    )
    assert out["swing"] == {"inward_fired": 2, "outward_fired": 2}
    (asked,) = out["posted"]
    assert sorted(asked) == [
        "file_type",
        "folder",
        "job",
        "pattern",
        "print",
        "print_files",
        "relief_id",
        "wall_file",
    ]
    assert asked["pattern"]["settings"]["amplitude"] == 2
    # The print files keep the weave on: it is the wall's.
    settings = asked["print_files"]["path"]["pattern"]["settings"]
    assert settings.get("wave_on", True) is True and settings["amplitude"] == 2

    (facts,) = out["handed"]
    assert facts["patterned"] is True
    assert out["tile"]["pattern"]["settings"]["amplitude"] == 2


def test_a_sculpture_loaded_after_a_blank_relief_arrives_as_itself() -> None:
    out = _run(
        _WEAVE
        + r"""
  click("#tessBlankButton");
  await settle(1000);
  out.blank = { ...pattern(), file: view().file };
  await choose("bump.obj", BUMP);
  out.loaded = {
    ...pattern(),
    file: view().file,
    asked: bodies(PLAN).at(-1),
    blankHeight: wall.state().blankHeight,
    depthBox: shown("#tessReliefDepthField"),
  };
  // And a blank one again takes the file's place.
  click("#tessBlankButton");
  await settle(1000);
  out.again = { ...pattern(), file: view().file, asked: bodies(PLAN).at(-1) };
"""
    )
    assert out["blank"]["on"] is True and out["blank"]["file"] == "New blank relief"
    loaded = out["loaded"]
    assert loaded["file"] == "bump.obj"
    assert (loaded["on"], loaded["panels"], loaded["hint"]) == (False, False, PATTERN_OFF)
    assert "pattern" not in loaded["asked"] and "blank" not in loaded["asked"]
    assert loaded["blankHeight"] is None and loaded["depthBox"] is True
    again = out["again"]
    assert again["on"] is True and again["file"] == "New blank relief"
    assert "relief_id" not in again["asked"] and "blank" in again["asked"]


# ------------------------------------------------------------ the wall in 3D

# Requested 2026-12-06: the whole wall in 3D beside today's flat picture, as
# two tabs. The page asks for the 3D view's heights only while 3D is showing.
# Every ask of the 3D route is kept in `asks`; while `answerWith` holds a
# [body, status] the route is answered from it instead of by the studio app.
# Under node there is no 3D drawing, so the stage shows the sentence that says
# so; `three()` reads what the page holds about the 3D view.
_THREE_D = r"""
  const SURFACE = "/api/tessellations/surface";
  const asks = [];
  let answerWith = null;
  const passOn = window.fetch;
  window.fetch = (url, init = {}) => {
    if (String(url).split("?")[0] === SURFACE) {
      asks.push(JSON.parse(init.body));
      if (answerWith) return reply(answerWith);
    }
    return passOn(url, init);
  };
  const tab = (selector) => [
    $(selector).getAttribute("aria-selected"),
    $(selector).classList.contains("is-active"),
    $(selector).getAttribute("tabindex"),
  ];
  const three = () => ({
    look: wall.state().look,
    wallTab: tab("#tessWallTab"),
    threeTab: tab("#tess3dTab"),
    stage: ["Empty", "Loading", "Error", "Wall", "3d"].filter((name) => shown(`#tess${name}State`)),
    note: shown("#tess3dNote"),
    working: shown("#tess3dWorking"),
    message: words("#tessErrorMessage"),
    heading: words("#tessErrorTitle"),
    listed: listed(),
    chip: chip(),
    hint: words("#tessTileHint"),
    surface: wall.state().surface,
    grid: wall.state().grid,
    asks: asks.length,
  });
  const OVERTAKEN = {
    ok: true, problems: [], overtaken: true, columns: null, rows: null, cell_mm: null,
    width_mm: null, height_mm: null, depth_mm: null, heights: null, joint: null, tiles: null,
  };
"""


def test_shrinkage_fits_the_grid_before_3d_can_show_an_error_and_undo_is_one_step() -> None:
    out = _run(
        _THREE_D
        + r"""
  // At 20% shrinkage the wet height of each tile would be 363.25 mm.
  type("#tessWallWidth", 195);
  click("#tessEmptyBlankButton");
  type("#tessWallHeight", 23 * 25.4);
  type("#tessColumns", 6);
  type("#tessRows", 2);
  click("#tess3dTab");
  await settle(1600);
  const snapshot = () => {
    const {job, steps, plan} = wall.state();
    return {
      grid: [job.columns, job.rows, job.shrinkage_percent],
      boxes: [$("#tessColumns").value, $("#tessRows").value],
      tiles: plan.facts.tiles, size: plan.facts.wall_fired, step: steps[0],
      ready: plan.ok && usable("#tessSaveAllButton"), stage: three().stage,
      note: shown("#tessGridFit") ? words("#tessGridFit") : "",
    };
  };
  out.before = snapshot();
  hold(PLAN);
  type("#tessShrinkage", 20);
  await settle(1200);
  out.waiting = [three().stage, chip(), usable("#tessSaveAllButton")];
  await release();
  await settle(2000);
  out.after = snapshot();
  out.finalRequests = [asks.at(-1).job.rows, jobs().at(-1).rows];
  wall.undo();
  await settle(1600);
  out.undo = snapshot();
  wall.redo();
  await settle(1600);
  out.redo = snapshot();
  type("#tessShrinkage", 10);
  await settle(1600);
  out.smaller = snapshot();
"""
    )
    before, after = out["before"], out["after"]
    assert before["grid"] == [6, 2, 0] and before["tiles"] == 12
    assert out["waiting"] == [["3d"], ["Working…", "transient"], False]
    assert after["grid"] == [6, 3, 20] and after["boxes"] == ["6", "3"]
    assert after["tiles"] == 18 and after["stage"] == ["3d"] and after["ready"]
    assert after["size"] == pytest.approx(before["size"])
    assert after["note"] == "Added 1 row to fit the printer."
    assert after["step"] == before["step"] + 1
    assert out["finalRequests"] == [3, 3]
    assert out["undo"] == before
    assert out["redo"] == {**after, "note": ""}
    assert out["smaller"]["grid"] == [6, 3, 10]


_PENDING_GRID_FIT = r"""
  type("#tessWallWidth", 120);
  type("#tessColumns", 2);
  click('input[name="tessDesign"][value="flat"]');
  click("#tessBlankButton");
  type("#tessWallHeight", 300);
  type("#tessRows", 1);
  await settle(1000);
  const snapshot = () => {
    const {job, plan} = wall.state();
    return [job.columns, job.rows, job.shrinkage_percent, plan.ok && usable("#tessSaveAllButton"),
      $('input[name="tessFileType"]:checked').value];
  };
  const before = wall.state().steps[0];
  hold(PLAN);
  type("#tessShrinkage", 20);
  await settle(1000);
  if (held.length !== 1 || !shown("#tessWorking")) throw new Error("Expected a pending grid check");
"""


def test_save_project_during_grid_fit_writes_the_corrected_wall_once() -> None:
    out = _run(
        _PENDING_GRID_FIT
        + r"""
  // Catch the snapshot taken for the project, before the file is encoded.
  const writes = [];
  window.ClaylineProjectFile = {
    ...codec,
    write: async ({settings}) => {
      const {columns, rows, shrinkage_percent} = settings.job;
      writes.push([columns, rows, shrinkage_percent, settings.blank.height_mm]);
      return new Blob(["wall"]);
    },
  };
  out.accepted = wall.saveProject();
  await settle(500);
  out.early = writes.length;
  await release();
  await settle(2000);
  out.writes = writes;
  out.final = snapshot();
"""
    )
    assert out["accepted"] is True
    assert out["early"] == 0
    assert out["writes"] == [[2, 2, 20, 300]]
    assert out["final"] == [2, 2, 20, True, "obj"]


def test_undo_during_grid_fit_discards_the_late_answer_and_redo_fits_again() -> None:
    out = _run(
        _PENDING_GRID_FIT
        + r"""
  wall.undo();
  await release();
  await settle(1500);
  out.undone = snapshot();
  wall.redo();
  await settle(2000);
  out.redone = snapshot();
  out.stepsAdded = wall.state().steps[0] - before;
  wall.undo();
  await settle(1500);
  out.again = snapshot();
"""
    )
    assert out["undone"] == out["again"] == [2, 1, 0, True, "obj"]
    assert out["redone"] == [2, 2, 20, True, "obj"]
    assert out["stepsAdded"] == 1


def test_a_file_type_change_during_grid_fit_undoes_separately_from_the_new_row() -> None:
    out = _run(
        _PENDING_GRID_FIT
        + r"""
  click('input[name="tessFileType"][value="stl"]');
  await settle(500);
  await release();
  await settle(2000);
  out.stepsAdded = wall.state().steps[0] - before;
  out.edited = snapshot();
  wall.undo();
  await settle(1500);
  out.formatUndone = snapshot();
  wall.undo();
  await settle(1500);
  out.shrinkageUndone = snapshot();
"""
    )
    assert out["stepsAdded"] == 2
    assert out["edited"] == [2, 2, 20, True, "stl"]
    assert out["formatUndone"] == [2, 2, 20, True, "obj"]
    assert out["shrinkageUndone"] == [2, 1, 0, True, "obj"]


def test_only_the_current_edit_can_add_columns_and_rows_to_a_loaded_relief() -> None:
    out = _run(
        r"""
  await smallWall(1, 1);
  const grid = () => {
    const {job, plan} = wall.state();
    return [job.columns, job.rows, job.wall_width_mm, plan.ok, shown("#tessErrorState")];
  };
  hold(PLAN);
  type("#tessWallWidth", 760);
  await settle(1000);
  type("#tessWallWidth", 180);
  await release();
  await settle(1600);
  out.stale = grid();
  type("#tessWallWidth", 760);
  await settle(1600);
  out.large = grid();
  out.note = words("#tessGridFit");
  type("#tessShrinkage", 55);
  await settle(1000);
  out.invalid = grid();
  out.problems = listed();
"""
    )
    assert out["stale"] == [1, 1, 180, True, False]
    assert out["large"] == [2, 2, 760, True, False]
    assert out["note"] == "Added 1 column and 1 row to fit the printer."
    assert out["invalid"] == [2, 2, 760, False, True]
    assert out["problems"] == ["Clay shrinkage must be from 0 to under 50%."]


def test_the_wall_starts_flat_and_3d_is_asked_for_only_while_it_shows(bump: rt.Relief) -> None:
    from clayline.webui import tessellations_work as tw

    out = _run(
        _THREE_D
        + r"""
  await smallWall(2, 1);
  out.start = three();
  // A change while Wall shows asks nothing of the 3D view.
  type("#tessColumns", 3);
  await settle(1000);
  out.wallChange = three();

  click("#tess3dTab");
  await settle(1000);
  out.chosen = three();
  out.planBody = bodies(PLAN).at(-1);
  out.surfaceBody = asks.at(-1);

  // A change while 3D shows asks again, with the plan; typing waits for the
  // same pause the plan waits for.
  type("#tessColumns", 2);
  await settle(1000);
  out.changed = three();
  const joint = $("#tessJoint");
  joint.value = "4";
  joint.dispatchEvent(new Event("input", { bubbles: true }));
  await settle(100);
  out.typing = { asks: asks.length, plans: bodies(PLAN).length };
  await settle(1000);
  out.paused = { asks: asks.length, plans: bodies(PLAN).length, joint: asks.at(-1).job.joint_mm };
  out.pausedGrid = wall.state().grid;

  // The 3D view drawn last stays while a newer one is on its way.
  hold(SURFACE);
  type("#tessColumns", 3);
  await settle(1000);
  out.waiting = three();
  await release();
  out.landed = three();

  // An answer overtaken by a newer ask from elsewhere is asked for once more.
  answerWith = [OVERTAKEN];
  type("#tessColumns", 4);
  await settle(1000);
  out.overtaken = three();
  answerWith = null;

  // A wall that can't be made lists its problems, as the flat picture does.
  type("#tessColumns", 0);
  await settle(1000);
  out.problems = three();

  // An answer that is an error says one sentence.
  answerWith = [{ detail: "no" }, 500];
  type("#tessColumns", 2);
  await settle(1000);
  out.failed = three();
  // So does one that comes with a sentence of the server's own.
  answerWith = [{ detail: { code: "tessellations_job_unreadable", message: "Not this." } }, 400];
  type("#tessJoint", 5);
  await settle(1000);
  out.coded = three();
  answerWith = null;

  // Back on Wall, nothing more is asked of the 3D view.
  click("#tessWallTab");
  await settle(1000);
  out.wallAgain = three();
  type("#tessColumns", 3);
  await settle(1000);
  out.wallAgainChange = three();

  // 3D again asks once for the wall as it is now.
  click("#tess3dTab");
  await settle(1000);
  out.again = three();
  out.againBody = asks.at(-1);
"""
    )
    start = out["start"]
    assert start["look"] == "wall" and start["stage"] == ["Wall"]
    assert start["wallTab"] == ["true", True, "0"] and start["threeTab"] == ["false", False, "-1"]
    assert start["asks"] == 0 and start["surface"] is None and start["grid"] is None
    assert out["wallChange"]["asks"] == 0 and out["wallChange"]["stage"] == ["Wall"]

    # 3D asks once, with exactly what the plan is asked with.
    chosen = out["chosen"]
    assert chosen["look"] == "3d" and chosen["asks"] == 1
    assert chosen["wallTab"] == ["false", False, "-1"] and chosen["threeTab"] == ["true", True, "0"]
    # The plan alone estimates clay and checks for a fitting grid.
    assert out["planBody"]["fit_grid"] is True
    plan_body = {
        key: value for key, value in out["planBody"].items() if key not in ("print", "fit_grid")
    }
    assert out["surfaceBody"] == plan_body
    # The stage shows the 3D view; with no 3D drawing here, its sentence.
    assert chosen["stage"] == ["3d"] and chosen["note"] is True and chosen["working"] is False
    assert chosen["surface"] == {"kind": "grid", "problems": [], "words": ""}
    # The grid is the engine's own, decoded sample for sample.
    made = rt.plan_wall(bump, rt.TileJob(**out["surfaceBody"]["job"]))
    drawn = rt.wall_surface(made, max_cells=tw.SURFACE_CELLS)
    heights = (drawn["heights"] / made.grow).astype("<f4").astype(float)
    grid = chosen["grid"]
    assert (grid["rows"], grid["columns"]) == heights.shape
    assert grid["width_mm"] == pytest.approx(made.fired(made.wall_w))
    assert grid["height_mm"] == pytest.approx(made.fired(made.wall_h))
    assert grid["depth_mm"] == pytest.approx(made.fired(made.body))
    assert grid["highest"] == pytest.approx(heights.max())
    weighed = sum(value * (at + 1) for at, value in enumerate(heights.ravel().tolist()))
    assert grid["weighed"] == pytest.approx(weighed, rel=1e-9)
    assert grid["first"] == pytest.approx(heights[0, 0])
    assert grid["gaps"] == int(drawn["joint"].sum()) and grid["gaps"] > 0
    # And what draws each tile whole (requested 2026-12-07): where the tiles
    # are, the flat back they share, the coil, and no rail for a flat tile.
    assert grid["tiles"] == made.job.columns * made.job.rows == 3
    assert grid["design"] == "flat" and grid["rail"] is None
    assert grid["coil_mm"] == pytest.approx(made.fired(made.job.coil_mm))
    assert np.array(grid["back"]) == pytest.approx(drawn["back"] / made.grow)

    changed = out["changed"]
    assert changed["asks"] == 2 and changed["stage"] == ["3d"]
    assert changed["grid"]["number"] > grid["number"]
    assert changed["grid"]["gaps"] < grid["gaps"]
    # Typing asks nothing until the keys are still, then asks once, with the plan.
    assert out["typing"]["asks"] == 2
    assert out["paused"]["asks"] == 3 and out["paused"]["joint"] == 4
    assert out["paused"]["plans"] == out["typing"]["plans"] + 1

    waiting = out["waiting"]
    assert waiting["asks"] == 4 and waiting["stage"] == ["3d"] and waiting["working"] is True
    assert waiting["grid"] == out["pausedGrid"]
    landed = out["landed"]
    assert landed["working"] is False and landed["stage"] == ["3d"]
    assert landed["grid"]["number"] == out["pausedGrid"]["number"] + 1
    # Three tiles across have one more gap between them than two.
    assert landed["grid"]["gaps"] > out["pausedGrid"]["gaps"]

    # After a second interruption the old preview must not look current.
    overtaken = out["overtaken"]
    assert overtaken["asks"] == landed["asks"] + 2
    assert overtaken["grid"] is None and overtaken["surface"]["kind"] == "failed"
    assert overtaken["stage"] == ["Error"] and overtaken["working"] is False

    problems = out["problems"]
    assert problems["stage"] == ["Error"]
    assert problems["heading"] == "This wall can't be made yet"
    assert problems["message"] == "Change the settings on the left and the wall comes back."
    assert problems["listed"] == ["Across must be a whole number from 1 to 200."]
    assert problems["surface"]["kind"] == "problems"

    # The wall itself is fine: only the 3D view could not be drawn, and the
    # heading says so beside the chip that says the wall is ready.
    failed = out["failed"]
    assert failed["stage"] == ["Error"] and failed["listed"] == []
    assert failed["heading"] == "The 3D view couldn't be drawn"
    assert failed["message"] == (
        "Clayline couldn't draw the wall in 3D. Change a setting to try again."
    )
    assert failed["chip"] == ["Ready", "exact"]
    # Any failure of the 3D view says the same one sentence.
    coded = out["coded"]
    assert coded["asks"] == failed["asks"] + 1 and coded["stage"] == ["Error"]
    assert (coded["heading"], coded["message"]) == (failed["heading"], failed["message"])

    # Back on Wall the heading is the wall's own again, for the next time it shows.
    wall_again = out["wallAgain"]
    assert wall_again["look"] == "wall" and wall_again["stage"] == ["Wall"]
    assert wall_again["heading"] == "This wall can't be made yet"
    assert wall_again["asks"] == coded["asks"]
    assert out["wallAgainChange"]["asks"] == coded["asks"]

    again = out["again"]
    assert again["asks"] == coded["asks"] + 1 and again["stage"] == ["3d"]
    assert out["againBody"]["job"]["columns"] == 3

    # A tile is picked on the flat picture, and the card says so while 3D shows.
    assert start["hint"] == "Click a tile on the wall to print it or save its file."
    assert chosen["hint"] == "On Wall, click a tile to print it or save its file."
    assert wall_again["hint"] == start["hint"]


def test_while_3d_shows_the_plan_is_asked_without_its_flat_picture() -> None:
    """Requested 2026-12-07: the flat picture is drawn only when it can be seen.

    While 3D shows, the plan is asked for its numbers alone; back on Wall it
    is asked again for the picture, once, and only if the picture is missing.
    """

    out = _run(
        _THREE_D
        + r"""
  await smallWall(2, 1);
  const pictures = () => bodies(PLAN).map((body) => body.picture);
  const drawn = () => $("#tessWallPicture").getAttribute("src");
  out.wall = { pictures: pictures(), drawn: drawn() };
  click("#tess3dTab");
  await settle(1000);
  type("#tessColumns", 3);
  await settle(1000);
  out.three = {
    pictures: pictures(), ok: wall.state().plan.ok, chip: chip(),
    planBody: bodies(PLAN).at(-1), surfaceBody: asks.at(-1),
  };
  click("#tessWallTab");
  await settle(1000);
  out.back = { pictures: pictures(), drawn: drawn(), chip: chip() };
  // Nothing changed since: there and back asks for nothing more.
  click("#tess3dTab");
  await settle(1000);
  click("#tessWallTab");
  await settle(1000);
  out.again = { pictures: pictures() };
  // A plan still on its way when Wall is chosen asks for its picture as it lands.
  click("#tess3dTab");
  await settle(1000);
  hold(PLAN);
  type("#tessColumns", 2);
  await settle(1000);
  click("#tessWallTab");
  await settle(0);
  out.waiting = { pictures: pictures() };
  await release();
  await settle(1000);
  out.landed = { pictures: pictures(), drawn: drawn(), columns: jobs().at(-1).columns };
"""
    )
    wall = out["wall"]
    assert wall["pictures"] and all(wall["pictures"])
    assert wall["drawn"].startswith("data:image/png;base64,")

    # In 3D the plan is asked once, without a picture, and not asked again for one.
    three = out["three"]
    assert three["pictures"] == [*wall["pictures"], False]
    assert three["ok"] is True and three["chip"] == ["Ready", "exact"]
    # The 3D view is still asked with the plan's own request.
    # The plan alone estimates clay and checks for a fitting grid.
    plan_body = {
        key: value
        for key, value in three["planBody"].items()
        if key not in ("picture", "print", "fit_grid")
    }
    surface_body = {key: value for key, value in three["surfaceBody"].items() if key != "picture"}
    assert plan_body == surface_body

    # Back on Wall the picture is asked for, and drawn.
    back = out["back"]
    assert back["pictures"] == [*three["pictures"], True]
    assert back["drawn"].startswith("data:image/png;base64,") and back["drawn"] != wall["drawn"]
    assert back["chip"] == ["Ready", "exact"]
    assert out["again"]["pictures"] == back["pictures"]

    # The plan asked in 3D lands after Wall is chosen, and asks once more, with the picture.
    assert out["waiting"]["pictures"] == [*back["pictures"], False]
    landed = out["landed"]
    assert landed["pictures"] == [*back["pictures"], False, True] and landed["columns"] == 2
    assert landed["drawn"].startswith("data:image/png;base64,")


def test_the_wall_3d_and_outline_tabs_take_the_keys_draws_tabs_take() -> None:
    """Requested 2026-12-07: Up, Down, Home and End as well as Left and Right."""

    out = _run(
        _THREE_D
        + r"""
  await smallWall(2, 1);
  const press = async (selector, key) => {
    const event = new KeyboardEvent("keydown", { key, bubbles: true });
    $(selector).dispatchEvent(event);
    await settle(1000);
    return [key, wall.state().look, document.activeElement.id, event.defaultPrevented];
  };
  out.keys = [
    await press("#tessWallTab", "ArrowDown"),
    await press("#tess3dTab", "ArrowDown"),
    await press("#tessOutlineTab", "ArrowDown"),
    await press("#tessWallTab", "ArrowUp"),
    await press("#tessOutlineTab", "Home"),
    await press("#tessWallTab", "End"),
    await press("#tessOutlineTab", "ArrowLeft"),
    await press("#tess3dTab", "ArrowRight"),
    await press("#tessOutlineTab", "End"),
    await press("#tessOutlineTab", "Enter"),
  ];
"""
    )
    assert out["keys"] == [
        # Down and Right step on, Up and Left step back, round from the end.
        ["ArrowDown", "3d", "tess3dTab", True],
        ["ArrowDown", "outline", "tessOutlineTab", True],
        ["ArrowDown", "wall", "tessWallTab", True],
        ["ArrowUp", "outline", "tessOutlineTab", True],
        # Home is the first tab and End the last.
        ["Home", "wall", "tessWallTab", True],
        ["End", "outline", "tessOutlineTab", True],
        ["ArrowLeft", "3d", "tess3dTab", True],
        ["ArrowRight", "outline", "tessOutlineTab", True],
        ["End", "outline", "tessOutlineTab", True],
        # Any other key is left alone.
        ["Enter", "outline", "tessOutlineTab", False],
    ]


def test_the_3d_view_is_handed_the_grid_and_let_go_of_when_left() -> None:
    out = _run(
        _THREE_D
        + r"""
  // A stand-in for the 3D drawing, keeping what the page asks of it.
  const told = { opened: 0, closed: 0, shown: [] };
  window.claylineTessView3d = {
    open(host) {
      told.opened += 1;
      told.host = host.id;
      return {
        show(grid) {
          told.shown.push([grid.columns, grid.rows, grid.heights.length, grid.joint.length]);
        },
        close() { told.closed += 1; },
      };
    },
  };
  const seen = () => ({
    ...JSON.parse(JSON.stringify(told)),
    open: wall.state().viewerOpen,
    note: shown("#tess3dNote"),
    view: shown("#tess3dView"),
    asks: asks.length,
  });
  await smallWall(2, 1);
  out.wall = seen();
  click("#tess3dTab");
  await settle(1000);
  out.chosen = seen();
  type("#tessColumns", 3);
  await settle(1000);
  out.changed = seen();
  click("#tessWallTab");
  await settle(1000);
  out.left = seen();
  // Chosen again with nothing changed: a new view, the same grid, nothing asked.
  click("#tess3dTab");
  await settle(1000);
  out.back = seen();
  // Away in Mesh Mode the view is let go of, and back on the wall it opens again.
  click("#weaveModeButton");
  await settle(1000);
  out.away = seen();
  click("#tessellationsModeButton");
  await settle(1000);
  out.home = seen();
  // A computer that can't draw in 3D gets the sentence.
  window.claylineTessView3d = { open: () => null };
  click("#tessWallTab");
  click("#tess3dTab");
  await settle(1000);
  out.none = seen();
"""
    )
    # Nothing is opened while the flat picture shows.
    assert out["wall"]["opened"] == 0 and out["wall"]["asks"] == 0
    chosen = out["chosen"]
    assert chosen["opened"] == 1 and chosen["host"] == "tess3dView" and chosen["open"] is True
    assert chosen["view"] is True and chosen["note"] is False
    ((columns, rows, samples, gaps),) = chosen["shown"]
    assert samples == gaps == columns * rows and columns > rows > 1

    # A newer wall is handed over in the same view.
    changed = out["changed"]
    assert changed["opened"] == 1 and len(changed["shown"]) == 2 and changed["closed"] == 0
    # Leaving 3D lets the view go.
    left = out["left"]
    assert left["closed"] == 1 and left["open"] is False
    back = out["back"]
    assert back["opened"] == 2 and back["asks"] == left["asks"] == changed["asks"]
    assert back["shown"][-1] == changed["shown"][-1] and len(back["shown"]) == 3

    away = out["away"]
    assert away["closed"] == 2 and away["open"] is False
    home = out["home"]
    assert home["opened"] == 3 and home["open"] is True and home["asks"] == back["asks"]
    assert home["shown"][-1] == changed["shown"][-1]

    none = out["none"]
    assert none["open"] is False and none["note"] is True and none["view"] is False


_GEOMETRY = r"""
const fs = require("node:fs");
const vm = require("node:vm");
globalThis.window = globalThis;
vm.runInThisContext(fs.readFileSync(process.argv[1], "utf8"), { filename: "tess-view3d.js" });
const view = window.claylineTessView3d;
// Four samples across and three up, 40 by 30 mm; the third column is a gap.
const grid = {
  columns: 4, rows: 3, width_mm: 40, height_mm: 30, depth_mm: 5,
  heights: Float32Array.from([5, 6, 0, 7, 5, 8, 0, 7, 5, 6, 0, 7]),
  joint: Uint8Array.from([0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0]),
};
const { positions, corners } = view.wallGeometry(grid);
const at = (index) => Array.from(positions.slice(index * 3, index * 3 + 3));
const facing = [];
for (let k = 0; k < corners.length; k += 3) {
  const [a, b, c] = [corners[k], corners[k + 1], corners[k + 2]].map(at);
  const u = [b[0] - a[0], b[1] - a[1]];
  const v = [c[0] - a[0], c[1] - a[1]];
  facing.push(u[0] * v[1] - u[1] * v[0]);
}
process.stdout.write(JSON.stringify({
  // With no three.js on the page the view cannot open, and says so quietly.
  opened: view.open({ append() {} }),
  first: at(0),
  last: at(11),
  corners: Array.from(corners),
  facing,
}));
"""


def test_the_3d_drawing_lays_the_clay_facing_out_and_leaves_the_gaps_open() -> None:
    import subprocess

    from weave_page_rig import STATIC

    done = subprocess.run(
        ["node", "-e", _GEOMETRY, str(STATIC / "tess-view3d.js")],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    seen = json.loads(done.stdout)
    assert seen["opened"] is None
    # Each sample sits at the middle of its cell, standing out by its height:
    # row 0 at the bottom, column 0 at the left.
    assert seen["first"] == [5, 5, 5]
    assert seen["last"] == [35, 25, 7]
    # Only the squares between the first two columns touch no gap: two squares,
    # two triangles each, every one turning the same way seen from the front.
    assert seen["corners"] == [0, 1, 5, 0, 5, 4, 4, 5, 9, 4, 9, 8]
    assert len(seen["facing"]) == 4 and all(turn > 0 for turn in seen["facing"])


def test_front_side_and_back_turn_the_3d_view() -> None:
    """Requested 2026-12-07: the tiles' backs and hangers can be looked at.

    Three small buttons beside the 3D picture, each with one plain tooltip,
    shown only while there is a 3D view to turn.
    """

    out = _run(
        _THREE_D
        + r"""
  const told = { views: [] };
  window.claylineTessView3d = {
    open() {
      return { show() {}, view(name) { told.views.push(name); }, close() {} };
    },
  };
  const buttons = () => $$("#tess3dViews [data-tess-view]").map((button) => (
    [
      button.dataset.tessView, button.textContent,
      button.getAttribute("title"), button.getAttribute("type"),
    ]
  ));
  await smallWall(2, 1);
  out.wall = shown("#tess3dViews");
  click("#tess3dTab");
  await settle(1000);
  out.three = shown("#tess3dViews");
  out.buttons = buttons();
  out.beside = $("#tess3dViews").parentElement.id;
  for (const name of ["back", "side", "front"]) click(`#tess3dViews [data-tess-view="${name}"]`);
  out.views = told.views.slice();
  // A view that cannot turn is left as it is.
  click("#tessWallTab");
  window.claylineTessView3d = { open: () => ({ show() {}, close() {} }) };
  click("#tess3dTab");
  await settle(1000);
  click('#tess3dViews [data-tess-view="back"]');
  out.still = { shown: shown("#tess3dViews"), views: told.views.length };
  // A computer that can't draw in 3D has nothing to turn.
  click("#tessWallTab");
  window.claylineTessView3d = { open: () => null };
  click("#tess3dTab");
  await settle(1000);
  out.none = { shown: shown("#tess3dViews"), note: shown("#tess3dNote") };
"""
    )
    assert out["wall"] is False and out["three"] is True
    # In the 3D tab's own panel, beside the picture they turn.
    assert out["beside"] == "tess3dState"
    assert out["buttons"] == [
        ["front", "Front", "Look at the wall straight on, from in front.", "button"],
        [
            "side",
            "Side",
            "Look along the wall from its right end, to see the backs of the tiles from the side.",
            "button",
        ],
        ["back", "Back", "Look at the wall from behind, to see the backs of the tiles.", "button"],
    ]
    assert out["views"] == ["back", "side", "front"]
    assert out["still"] == {"shown": True, "views": 3}
    assert out["none"] == {"shown": False, "note": True}


_SOLIDS = r"""
const fs = require("node:fs");
const vm = require("node:vm");
globalThis.window = globalThis;
vm.runInThisContext(fs.readFileSync(process.argv[1], "utf8"), { filename: "tess-view3d.js" });
const view = window.claylineTessView3d;
const answers = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));

// The page's grid from an answer of the 3D route, decoded as the page does.
function gridOf(sent) {
  const raw = Buffer.from(sent.heights, "base64");
  const heights = new Float32Array(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.length));
  return {
    columns: sent.columns, rows: sent.rows, width_mm: sent.width_mm, height_mm: sent.height_mm,
    depth_mm: sent.depth_mm, heights, joint: Uint8Array.from(Buffer.from(sent.joint, "base64")),
    tiles: sent.tiles, design: sent.design, back: sent.back, coil_mm: sent.coil_mm, rail: sent.rail,
  };
}

// Whether a shape is closed, every edge shared by exactly two triangles that
// run it opposite ways, as one closed solid's outward faces do; and its
// volume, which is more than 0 when they all face out.
function weigh({ positions, corners }) {
  const at = (index) => [positions[index * 3], positions[index * 3 + 1], positions[index * 3 + 2]];
  const key = (index) => at(index).join(",");
  const edges = new Map();
  let volume = 0;
  let flat = 0;
  for (let k = 0; k < corners.length; k += 3) {
    const [a, b, c] = [corners[k], corners[k + 1], corners[k + 2]];
    const [p, q, r] = [at(a), at(b), at(c)];
    const u = [q[0] - p[0], q[1] - p[1], q[2] - p[2]];
    const v = [r[0] - p[0], r[1] - p[1], r[2] - p[2]];
    const n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
    if (Math.hypot(...n) < 1e-9) flat += 1;
    volume += (p[0] * (q[1] * r[2] - q[2] * r[1]) - p[1] * (q[0] * r[2] - q[2] * r[0])
      + p[2] * (q[0] * r[1] - q[1] * r[0])) / 6;
    for (const [from, to] of [[a, b], [b, c], [c, a]]) {
      const edge = key(from) + ">" + key(to);
      edges.set(edge, (edges.get(edge) || 0) + 1);
    }
  }
  let open = 0;
  for (const [edge, count] of edges) {
    const [from, to] = edge.split(">");
    if (count !== 1 || edges.get(to + ">" + from) !== 1) open += 1;
  }
  return { triangles: corners.length / 3, points: positions.length / 3, open, flat, volume };
}

const seen = {};
for (const [name, sent] of Object.entries(answers)) {
  const grid = gridOf(sent);
  const whole = view.wallSolids(grid);
  seen[name] = {
    clay: weigh(whole.clay),
    wood: weigh(whole.wood),
    // Each tile on its own, so each is a closed solid of its own.
    tiles: sent.tiles.map((tile) => (
      weigh(view.wallSolids({ ...grid, tiles: [tile], rail: null }).clay)
    )),
    samples: grid.columns * grid.rows,
  };
}
// A wall of n by n tiles 150 mm apart with a 3 mm gap, sampled as the route
// samples it (no more than 60,000 samples, here 244 by 244), its face
// rippled, with the back, coil and rail of `sent`. The route itself takes
// too long at the most tiles a wall may have for a check to ask it.
function many(sent, n) {
  const columns = 244;
  const rows = 244;
  const pitch = 150;
  const gap = 3;
  const width = n * pitch;
  const heights = new Float32Array(columns * rows);
  const joint = new Uint8Array(columns * rows);
  const inGap = (place) => place % pitch > pitch - gap;
  for (let row = 0; row < rows; row += 1) {
    for (let column = 0; column < columns; column += 1) {
      const x = ((column + 0.5) * width) / columns;
      const y = ((row + 0.5) * width) / rows;
      const at = row * columns + column;
      if (inGap(x) || inGap(y)) joint[at] = 1;
      else heights[at] = sent.depth_mm + 2 * Math.sin(x / 7) * Math.cos(y / 11);
    }
  }
  const tiles = [];
  for (let row = 0; row < n; row += 1) {
    for (let column = 0; column < n; column += 1) {
      tiles.push({ x_mm: column * pitch, y_mm: row * pitch, w_mm: pitch - gap, h_mm: pitch - gap });
    }
  }
  const rail = sent.rail && {
    ...sent.rail,
    tops_mm: Array.from({ length: n }, (_, row) => row * pitch + sent.rail.tops_mm[0]),
  };
  return {
    columns, rows, width_mm: width, height_mm: width, depth_mm: sent.depth_mm, heights, joint,
    tiles, design: sent.design, back: sent.back, coil_mm: sent.coil_mm, rail,
  };
}
seen.many = {};
for (const [name, from, n] of [
  ["cleat40", "cleat", 40], ["cleat100", "cleat", 100], ["flat100", "flat", 100],
  ["line100", "line", 100],
]) {
  const grid = many(answers[from], n);
  const whole = view.wallSolids(grid);
  seen.many[name] = {
    clay: weigh(whole.clay),
    smooth: whole.clay.smooth,
    samples: grid.columns * grid.rows,
    tiles: grid.tiles.length,
  };
}
// The cleat's and the ledge's backs as the most tiles thin them: the coil's
// turns cut to corners, nothing else.
seen.thinned = {};
for (const name of ["cleat", "ledge"]) {
  const sent = answers[name];
  seen.thinned[name] = view.thinned(sent.back, 2, (sent.coil_mm * sent.coil_mm) / 8);
}
// An outline with a hook in it, every point of it used.
const hook = [[0, 0], [4, 0], [4, 1], [1, 1], [1, 2], [3, 2], [3, 3], [0, 3]];
seen.hook = view.earClip(hook);
process.stdout.write(JSON.stringify(seen));
"""


def test_the_3d_drawing_makes_every_tile_a_closed_solid_with_its_back(tmp_path: Path) -> None:
    """Requested 2026-12-07: the 3D view shows each tile whole, back and all.

    Drawn from the 3D route's own answers: every tile is one closed solid
    whose faces all face out, its back the tile's own (a cleat's groove, a
    flat back) or, for a one-line tile, its face again one coil nearer the
    wall; each row's rail is a closed strip of wood across the wall.
    """

    import subprocess

    from fastapi.testclient import TestClient
    from test_tessellations_api import SURFACE, woven
    from weave_page_rig import STATIC

    from clayline.webui.app import create_app

    client = TestClient(create_app())
    asks = {
        # A cleat wall on its right edge, shrinking, with a Weave on its face.
        "cleat": {
            "blank": {"height_mm": 200},
            "job": {
                "wall_width_mm": 160,
                "columns": 2,
                "rows": 2,
                "design": "cleat",
                "shrinkage_percent": 10,
                "stand_on": "right",
            },
            "pattern": woven(2.0),
        },
        # A plain ledge wall: its face is flat, so its volume is known.
        "ledge": {
            "blank": {"height_mm": 90},
            "job": {"wall_width_mm": 160, "columns": 2, "rows": 1, "design": "ledge"},
        },
        "flat": {
            "blank": {"height_mm": 120},
            "job": {
                "wall_width_mm": 120,
                "columns": 1,
                "rows": 2,
                "design": "flat",
                "stand_on": "bottom",
            },
            "pattern": woven(2.0),
        },
        "line": {
            "blank": {"height_mm": 90},
            "job": {"wall_width_mm": 160, "columns": 2, "rows": 1, "design": "line"},
            "pattern": woven(2.0),
        },
    }
    answers = {}
    for name, body in asks.items():
        answer = client.post(SURFACE, json=body)
        assert answer.status_code == 200 and answer.json()["ok"] is True, answer.text
        answers[name] = answer.json()
    assert answers["cleat"]["design"] == "cleat" and answers["ledge"]["design"] == "ledge"
    (tmp_path / "answers.json").write_text(json.dumps(answers))
    done = subprocess.run(
        ["node", "-e", _SOLIDS, str(STATIC / "tess-view3d.js"), str(tmp_path / "answers.json")],
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    seen = json.loads(done.stdout)

    for name, answer in answers.items():
        drawn = seen[name]
        # The whole wall and every tile on its own are closed, every face
        # facing out of the clay, with no triangle drawn flat.
        assert drawn["clay"]["open"] == 0 and drawn["clay"]["flat"] == 0, name
        assert len(drawn["tiles"]) == len(answer["tiles"])
        for tile in drawn["tiles"]:
            assert tile["open"] == 0 and tile["flat"] == 0 and tile["volume"] > 0.0, name
        assert drawn["clay"]["volume"] == pytest.approx(sum(t["volume"] for t in drawn["tiles"]))
        # The faces carry the grid's samples; the backs and sides add little.
        assert drawn["clay"]["points"] < 2.2 * drawn["samples"] + 4000

    # A one-line tile is one coil thick all over its face.
    for tile, solid in zip(answers["line"]["tiles"], seen["line"]["tiles"], strict=True):
        assert solid["volume"] == pytest.approx(
            answers["line"]["coil_mm"] * tile["w_mm"] * tile["h_mm"], rel=1e-4
        )
    assert seen["line"]["wood"]["triangles"] == 0

    # A plain tile's face is flat at its depth: its volume is its box less
    # what its back takes out of it, a groove the length of the tile.
    ledge = answers["ledge"]
    back = ledge["back"]
    cut = sum((u1 - u0) * (o0 + o1) / 2 for (u0, o0), (u1, o1) in itertools.pairwise(back))
    assert cut > 0.0
    for tile, solid in zip(ledge["tiles"], seen["ledge"]["tiles"], strict=True):
        box = tile["w_mm"] * tile["h_mm"] * ledge["depth_mm"]
        assert solid["volume"] == pytest.approx(box - tile["w_mm"] * cut, rel=1e-4)

    # Each row's rail is a closed strip the width of the wall, its end the
    # rail's own outline.
    for name in ("cleat", "ledge"):
        rail = answers[name]["rail"]
        section = rail["section"]
        corners = zip(section, section[1:] + section[:1], strict=True)
        end = abs(sum(u0 * o1 - u1 * o0 for (u0, o0), (u1, o1) in corners)) / 2
        wood = seen[name]["wood"]
        assert wood["open"] == 0 and wood["flat"] == 0
        assert wood["volume"] == pytest.approx(
            end * answers[name]["width_mm"] * len(rail["tops_mm"]), rel=1e-5
        )
    assert seen["flat"]["wood"]["triangles"] == 0

    # However many tiles a wall has, the sides and backs add little to the
    # faces (reviewed 2026-12-07: a cleat wall of 10,000 tiles drew 35 times
    # its samples). They are shaded flat and share the face's edge points and
    # one row across each tile at each point of its back's outline, and on a
    # wall of many tiles the outline gives up the coil's turns. The groove's
    # corners always stay, so a cleat wall of the most tiles a wall may have
    # goes past twice its samples by no more than the rows at those corners.
    # (Not covered here: tiles under two samples wide, whose faces are drawn
    # two points wide whatever the samples, so a one-line wall of them is
    # about three times its samples.)
    corners = len(seen["thinned"]["cleat"])
    for name, drawn in seen["many"].items():
        clay = drawn["clay"]
        assert clay["open"] == 0 and clay["flat"] == 0 and clay["volume"] > 0.0, name
        assert 0 < drawn["smooth"] < 3 * clay["triangles"], name
        bound = 2.2 * drawn["samples"] + 4000
        if name == "cleat100":
            bound += 2 * (corners - 2) * drawn["tiles"]
        assert clay["points"] < bound, (name, clay["points"], drawn["samples"])
    assert seen["many"]["cleat100"]["tiles"] == 10_000

    # Thinned for the most tiles, a cleat's or a ledge's back loses only the
    # coil's turns: every point it keeps is its own, its groove is as deep,
    # the room it leaves for the rail is within a hundredth of the same, and
    # the rail, which touches the clay, still does not enter it.
    from shapely.geometry import Polygon

    def hollow(points: list[list[float]]) -> float:
        return sum((u1 - u0) * (o0 + o1) / 2 for (u0, o0), (u1, o1) in itertools.pairwise(points))

    for name in ("cleat", "ledge"):
        answer = answers[name]
        full = answer["back"]
        thin = seen["thinned"][name]
        assert len(thin) < len(full) / 2, name
        assert thin[0] == full[0] and thin[-1] == full[-1]
        assert all(point in full for point in thin)
        assert max(out for _, out in thin) == max(out for _, out in full)
        assert hollow(thin) == pytest.approx(hollow(full), rel=0.01)
        tile = answer["tiles"][0]
        rail = answer["rail"]
        top = rail["tops_mm"][tile["row"]] - tile["y_mm"]
        tall = max(up for up, _ in rail["section"])
        wood = Polygon([(top - tall + up, out) for up, out in rail["section"]])
        for back in (full, thin):
            clay = Polygon([*back, [tile["h_mm"], answer["depth_mm"]], [0.0, answer["depth_mm"]]])
            assert clay.is_valid and wood.intersection(clay).area < 1e-6, name

    # The hook's outline is cut into triangles that use every one of its
    # points and cover it exactly, each turning the same way.
    hook = [[0, 0], [4, 0], [4, 1], [1, 1], [1, 2], [3, 2], [3, 3], [0, 3]]
    triangles = seen["hook"]
    assert len(triangles) == len(hook) - 2
    assert {corner for triangle in triangles for corner in triangle} == set(range(len(hook)))

    def turn(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    turns = [turn(hook[a], hook[b], hook[c]) for a, b, c in triangles]
    assert all(value > 0.0 for value in turns)
    assert sum(turns) / 2 == pytest.approx(4 * 1 + 1 * 1 + 3 * 1)


def test_a_turned_weave_shows_its_ridges_on_the_wall_view() -> None:
    """Rotate (requested 2026-12-07): the Wall view draws each turned weave's
    ridges through the wall's middle, the point it turns about, as far as the
    wall's edges and under the tiles' names, and says which weave it is just
    above the wall, where no tile's name is."""

    out = _run(
        _WEAVE
        + r"""
  await smallWall(2, 1);
  toggle("#tessPattern", true);
  await weave(2);
  const turns = () => ({
    caption: shown("#tessTurnCaption") ? words("#tessTurnCaption") : null,
    lines: $$("#tessWallGrid .tess-turn-line").map((line) =>
      ["x1", "y1", "x2", "y2"].map((key) => Number(line.getAttribute(key)))),
    dots: $$("#tessWallGrid .tess-turn-dot").length,
    // The drawing's marks in order: the turn lies under every tile's name.
    order: [...$("#tessWallGrid svg").children].map((mark) => mark.getAttribute("class")),
  });
  out.unturned = turns();
  type("#weaveWaveRotate", 30);
  await settle(1000);
  out.turned = turns();
  out.box = $("#tessWallGrid svg").getAttribute("viewBox");
  for (const turn of [90, 45, -150]) {
    type("#weaveWaveRotate", turn);
    await settle(1000);
    out["at" + turn] = turns();
  }
  // A wall that lays no weave shows no turn: Weaves and Images off, or a
  // flat wave, however far Rotate is turned.
  toggle("#tessPattern", false);
  await settle(1000);
  out.off = turns();
  toggle("#tessPattern", true);
  await settle(1000);
  out.on = turns();
  click('[data-wave-preset="flat"]');
  await settle(1000);
  out.flat = turns();
  click('[data-wave-preset="sine"]');
  type("#weaveWaveRotate", 0);
  await settle(1000);
  out.back = turns();
"""
    )
    assert out["unturned"]["caption"] is None
    assert out["unturned"]["lines"] == [] and out["unturned"]["dots"] == 0
    assert out["turned"]["caption"] == "Weave 1's ridges run along the dashed line, turned 30°."
    assert out["turned"]["dots"] == 1
    order = out["turned"]["order"]
    assert order.index("tess-turn") < order.index("tess-tile-name")
    _, _, wide, tall = (float(value) for value in out["box"].split())
    for key, turn in (("turned", 30.0), ("at90", 90.0), ("at45", 45.0), ("at-150", -150.0)):
        ((x1, y1, x2, y2),) = out[key]["lines"]
        # Through the middle, rising to the right as the wall hangs (the
        # drawing runs down from the top), at the turn ...
        assert (x1 + x2) / 2 == pytest.approx(wide / 2, abs=0.01)
        assert (y1 + y2) / 2 == pytest.approx(tall / 2, abs=0.01)
        angle = math.degrees(math.atan2(y1 - y2, x2 - x1))
        assert math.remainder(angle - turn, 180.0) == pytest.approx(0.0, abs=0.1)
        # ... ending on the wall's edges, never out over the stage.
        for x, y in ((x1, y1), (x2, y2)):
            assert -0.01 <= x <= wide + 0.01 and -0.01 <= y <= tall + 0.01
        on_edge = min(abs(x1), abs(wide - x1), abs(y1), abs(tall - y1))
        assert on_edge == pytest.approx(0.0, abs=0.01)
    for key in ("off", "flat", "back"):
        assert out[key]["caption"] is None, key
        assert out[key]["lines"] == [] and out[key]["dots"] == 0, key
    assert out["on"]["caption"] == "Weave 1's ridges run along the dashed line, turned -150°."
    assert len(out["on"]["lines"]) == 1
