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
import json
import math
import threading
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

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
ABOUT_PROJECTS = (
    "Tessellations has no project file yet. Save all tiles writes the wall's files; "
    "the relief and these settings are not kept when you quit."
)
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

    # A slab 100 by 60 on the wall a new job starts as: 600 wide, six tiles across.
    # It is 360 tall, and four rows leave its tiles nearest to square. The wall's
    # size is the clay's own, so the 3 mm gaps come out between the tiles only:
    # five across leave tiles 97.5 wide, three up leave them 87.75 tall.
    depth = bump.depth_per_width
    assert out["loaded"] == {
        "file": "bump.obj",
        "facts": f"1.7 times as wide as it is tall · relief {_short(100 * depth)}% of its width",
        "title": "bump · 6 × 4 tiles",
        "chip": ["Ready", "exact"],
        "stage": ["Wall"],
        "working": False,
        "wall": f"600 × 360 mm on the wall · relief {_mm(600 * depth)} mm deep",
        "tiles": "24 tiles · each 98 × 88 mm fired",
        "saveAll": True,
        "saveLabel": "Save all tiles",
        "stop": False,
        "footnote": f"24 tiles and their print files {INTO_A_NEW_FOLDER}",
    }
    # A model can be faced the other way and turned; it was read once and planned once.
    assert out["turnRow"] is True
    assert out["read"] == ["/api/tessellations/relief?filename=bump.obj&flip=0&turns=0"]
    assert out["asked"] == [[600, 6, 4, "cleat"]]
    # A cleat tile hangs on a rail, one rail a row. The list says how high each
    # rail's top edge goes, measured up from the bottom of the wall.
    made = rt.plan_wall(bump, rt.TileJob(wall_width_mm=600.0, columns=6, rows=4))
    edges = rt.wall_facts(made)["rail"]["top_edges_fired"]
    assert out["rails"] == [f"Row {row}: {_mm(edge)} mm" for row, edge in enumerate(edges, 1)]
    # No shrinkage is typed yet, and without it a cleat's groove fires too small.
    assert out["warned"] == ["Shrinkage is 0"]
    # The line says what Save all tiles will write, with Print files on and off.
    assert out["tilesOnly"] == f"24 files {INTO_A_NEW_FOLDER}"
    assert out["again"] == f"24 tiles and their print files {INTO_A_NEW_FOLDER}"


def test_a_picture_dropped_on_the_panel_is_a_relief_with_a_depth_to_choose() -> None:
    out = _run(
        r"""
  type("#tessWallWidth", 120);
  type("#tessColumns", 2);
  click('input[name="tessDesign"][value="flat"]');
  const zone = $("#tessDropZone");
  zone.dispatchEvent(new Event("dragover", { bubbles: true }));
  out.dragging = zone.classList.contains("is-dragging");
  const picture = new File([Buffer.from(PICTURE, "base64")], "shade.png");
  zone.dispatchEvent(new Event("drop", { bubbles: true, dataTransfer: { files: [picture] } }));
  out.dropped = zone.classList.contains("is-dragging");
  await settle(1000);
  out.loaded = view();
  out.turnRow = shown("#tessTurnRow");
  out.warned = warned();
  out.guess = $$("#tessWarningList p").map((item) => item.textContent)[out.warned.indexOf(
    "Relief depth is a starting guess")];
  out.follows = words("#tessReliefDepthFollow");
  type("#tessReliefDepth", 8);
  await settle(1000);
  out.typed = { ...view(), warned: warned(), follows: words("#tessReliefDepthFollow") };
  click("#tessReliefDepthFollow");
  await settle(1000);
  out.givenBack = {
    ...view(), warned: warned(), follows: words("#tessReliefDepthFollow"),
    depth: $("#tessReliefDepth").value,
  };
""",
        PICTURE=_b64(light_over_dark_png()),
    )
    assert out["dragging"] is True and out["dropped"] is False
    # A picture 24 across and 16 down, on a wall 120 wide: 80 tall. One 3 mm gap
    # between its two tiles leaves each 58.5 wide, and the one row is the wall's height.
    loaded = out["loaded"]
    assert loaded["file"] == "shade.png" and loaded["title"] == "shade · 2 × 1 tiles"
    assert loaded["facts"] == (
        "A picture: its lightest parts stand highest. Set Relief depth under Wall."
    )
    assert loaded["chip"] == ["Ready", "exact"] and loaded["saveAll"] is True
    assert loaded["tiles"] == "2 tiles · each 59 × 80 mm fired"
    # A picture has no back to face and no way up but its own.
    assert out["turnRow"] is False
    # Its depth starts at three coil widths of 5 mm, and the panel says that is a guess.
    assert loaded["wall"] == "120 × 80 mm on the wall · relief 15 mm deep"
    assert out["guess"] == (
        "A picture has no depth of its own, so the relief starts three coil widths deep. "
        "Type a Relief depth under Wall to choose your own."
    )
    assert out["follows"] == "auto"
    # A depth typed is the potter's own: the wall takes it and the warning goes.
    assert out["typed"]["wall"] == "120 × 80 mm on the wall · relief 8 mm deep"
    assert "Relief depth is a starting guess" not in out["typed"]["warned"]
    assert out["typed"]["follows"] == "custom"
    assert out["typed"]["chip"] == ["Ready", "exact"]
    # The word beside the box is a button: it gives the depth back to Clayline's guess.
    back = out["givenBack"]
    assert back["wall"] == "120 × 80 mm on the wall · relief 15 mm deep"
    assert back["follows"] == "auto" and back["depth"] == "15"
    assert "Relief depth is a starting guess" in back["warned"]
    assert back["chip"] == ["Ready", "exact"]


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
  // A picture is chosen meanwhile, and read.
  await choose("shade.png", PICTURE);
  out.newer = view();
  await release();
  await settle(1000);
  out.after = view();
  out.read = sent(RELIEF).map((request) => request.url.split("?")[1].split("&")[0]);
  out.planned = jobs().length;
""",
        PICTURE=_b64(light_over_dark_png()),
    )
    reading = out["reading"]
    assert reading["keptBack"] == 1
    assert reading["chip"] == ["Reading…", "transient"] and reading["stage"] == ["Loading"]
    assert reading["label"] == "Reading the relief…"
    assert reading["footnote"] == "Reading the relief…"
    assert reading["file"] == "No relief loaded" and reading["saveAll"] is False

    newer = out["newer"]
    assert newer["file"] == "shade.png" and newer["title"] == "shade · 2 × 1 tiles"
    assert newer["chip"] == ["Ready", "exact"] and newer["saveAll"] is True
    # The bump's answer lands last and changes nothing: the picture is still the
    # relief, and its wall the only one that was planned.
    assert out["read"] == ["filename=bump.obj", "filename=shade.png"]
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
    await change("#tessTileHeight", 40),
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
        rt.TileJob(wall_width_mm=250.0, columns=2, rows=3, design="flat", shrinkage_percent=10.0),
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
            # Two tiles come nearest to 100 wide on a wall 200 wide, and are 98.5 each.
            "a tile 100 wide",
            [200, 2, 2],
            ("bump · 2 × 2 tiles", "200 × 120", "4 tiles · each 99 × 59 mm fired"),
            ["200", "120", "2", "2", "98.5", "58.5"],
        ),
        (
            # Three rows come nearest to 40 tall on a wall 120 tall, and are 38 each.
            "a tile 40 tall",
            [200, 2, 3],
            ("bump · 2 × 3 tiles", "200 × 120", "6 tiles · each 99 × 38 mm fired"),
            ["200", "120", "2", "3", "98.5", "38"],
        ),
        (
            # The relief keeps its proportions, so a wall 150 tall is 250 wide.
            "a wall 150 tall",
            [250, 2, 3],
            ("bump · 2 × 3 tiles", "250 × 150", "6 tiles · each 124 × 48 mm fired"),
            ["250", "150", "2", "3", "123.5", "48"],
        ),
        (
            # The fired sizes stay, and the tiles line adds the size each is printed.
            "clay that shrinks 10%",
            [250, 2, 3],
            (
                "bump · 2 × 3 tiles",
                "250 × 150",
                f"6 tiles · each 124 × 48 mm fired · printed {printed} mm",
            ),
            ["250", "150", "2", "3", "123.5", "48"],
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
    boxes: ["WallWidth", "WallHeight", "TileWidth", "TileHeight", "Joint", "ReliefDepth", "Coil"]
      .map((name) => $(`#tess${name}`).value),
    widthIsNamed: $("#tessWallWidth").parentNode.querySelector("span").textContent,
    planned: jobs().length,
    width: wall.state().job.wall_width_mm,
    rows: wall.state().job.rows,
  });
  out.millimetres = seen();
  click('[data-unit-choice="in"]');
  await settle(1000);
  out.inches = seen();
  // A wall eight inches wide.
  type("#tessWallWidth", 8);
  await settle(1000);
  out.typed = seen();
  // Tiles two inches tall, or as near as a whole number of rows comes.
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

    # Boxes: Width, Height, Tile width, Tile height, Gap, Relief depth, Coil width.
    start = out["millimetres"]
    assert start["wall"] == f"160 × 96 mm on the wall · relief {_mm(160 * depth)} mm deep"
    assert start["tiles"] == "2 tiles · each 79 × 96 mm fired"
    assert start["boxes"] == ["160", "96", "78.5", "96", "3", _box(160 * depth, 1), "5"]
    assert start["widthIsNamed"] == "Width (mm)"

    # The same wall read in inches: nothing is planned again. A coil is always
    # measured in millimetres, so that box keeps its number.
    inches = out["inches"]
    assert inches["planned"] == start["planned"] and inches["width"] == 160
    assert inches["wall"] == (
        f"{_inches(160)} × {_inches(96)} in on the wall · relief {_inches(160 * depth)} in deep"
    )
    assert inches["tiles"] == f"2 tiles · each {_inches(78.5)} × {_inches(96)} in fired"
    assert inches["boxes"] == [
        _box(160 / 25.4, 3),
        _box(96 / 25.4, 2),
        _box(78.5 / 25.4, 2),
        _box(96 / 25.4, 2),
        _box(3 / 25.4, 3),
        _box(160 * depth / 25.4, 2),
        "5",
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
    assert typed["boxes"][:4] == ["8", "4.8", _box(100.1 / 25.4, 2), _box(121.92 / 25.4, 2)]

    # Two rows come nearest to tiles two inches tall, and are 59.46 mm each.
    tile = out["tile"]
    assert tile["rows"] == 2 and tile["title"] == "bump · 2 × 2 tiles"
    assert tile["tiles"] == f"4 tiles · each {_inches(100.1)} × {_inches(59.46)} in fired"
    assert tile["boxes"][3] == _box(59.46 / 25.4, 2)
    assert tile["chip"] == ["Ready", "exact"]

    # Back in millimetres the wall is the one typed in inches.
    back = out["back"]
    assert back["planned"] == tile["planned"] and back["width"] == pytest.approx(203.2)
    assert back["wall"] == f"203 × 122 mm on the wall · relief {_mm(203.2 * depth)} mm deep"
    assert back["tiles"] == "4 tiles · each 100 × 59 mm fired"
    assert back["boxes"] == ["203.2", "121.9", "100.1", "59.5", "3", _box(203.2 * depth, 1), "5"]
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

    # A new job starts as a wall 600 wide, six cleat tiles across and three up,
    # with no shrinkage typed and the relief at its own depth.
    reset = out["reset"]
    assert out["asked"] == [[600, 6, 3, "cleat", 0, None]]
    assert reset["boxes"] == ["600", "6", "3", "0"] and reset["design"] == "cleat"
    assert reset["depth"] == "auto"
    # The relief is the one already loaded, and it is not read again.
    assert reset["file"] == "bump.obj" and reset["read"] == changed["read"] == 1
    assert reset["title"] == "bump · 6 × 3 tiles"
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
  type("#tessRows", 2);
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
  out.fixed = view();
  type("#tessColumns", 0);
  await settle(1000);
  out.none = { ...view(), listed: listed() };
"""
    )
    # A cleat tile, as a new job starts: one row of tiles 96 tall hangs on its rail.
    assert out["ready"]["chip"] == ["Ready", "exact"] and out["ready"]["saveAll"] is True

    # Two rows on a wall 96 tall are 46.5 each, too short for the rail.
    made = rt.plan_wall(bump, rt.TileJob(wall_width_mm=160.0, columns=2, rows=2, design="cleat"))
    assert len(made.problems) == 1 and "A cleat tile for this rail" in made.problems[0]
    short = out["tooShort"]
    assert short["chip"] == ["Not ready", "warning"] and short["stage"] == ["Error"]
    assert short["heading"] == "This wall can't be made yet"
    assert short["message"] == "Change the settings on the left and the wall comes back."
    assert short["listed"] == list(made.problems)
    assert short["saveAll"] is False and short["footnote"] == FIX_FIRST
    # The wall was worked out, so its numbers are still there to read.
    assert short["title"] == "bump · 2 × 2 tiles"
    assert short["tiles"] == "4 tiles · each 79 × 47 mm fired"
    assert out["saves"] == 0

    fixed = out["fixed"]
    assert fixed["chip"] == ["Ready", "exact"] and fixed["stage"] == ["Wall"]
    assert fixed["saveAll"] is True
    assert fixed["footnote"] == f"2 tiles and their print files {INTO_A_NEW_FOLDER}"

    # A number its box does not take is listed the same way, by the box's own name.
    none = out["none"]
    assert none["chip"] == ["Not ready", "warning"] and none["saveAll"] is False
    assert none["listed"] == ["Across must be a whole number from 1 to 200."]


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
  type("#tessCoil", 4);
  type("#tessLayer", 1.2);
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
    assert handed["facts"] == {"name": "r02c02", "coilMm": 4, "layerMm": 1.2, "patterned": False}

    # And Mesh Mode has it, saying which coil it is drawn for.
    mesh_mode = out["meshMode"]
    assert mesh_mode["mode"] == "weave" and mesh_mode["wallHidden"] is True
    assert mesh_mode["model"] == "bump-r02c02.obj"
    assert mesh_mode["mesh"] is True and mesh_mode["error"] is False
    assert mesh_mode["line"] == (
        "Wall tile r02c02 is here at the size it prints, with Weaves and Images off. "
        "It is drawn for a 4 mm coil and 1.2 mm layers: set Coil width and Layer height "
        "to match before you slice, or it prints at the wrong size."
    )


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
    assert with_print_files == {
        "relief_id": out["relief"],
        "job": out["job"],
        "file_type": "stl",
        "folder": "/walls",
        "print_files": asked,
    }
    # With Print files off nothing is said about them at all.
    assert tiles_only == {
        "relief_id": out["relief"],
        "job": out["job"],
        "file_type": "obj",
        "folder": "/walls",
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
""",
        CHOSEN=str(tmp_path / "walls"),
    )
    assert out["before"]["footnote"] == f"1 tile and its print file {INTO_A_NEW_FOLDER}"
    during = out["during"]
    assert during["chip"] == ["Saving…", "transient"] and during["saveLabel"] == "Saving…"
    assert during["footnote"] == "Saving tile 1 of 1 and its print file…"
    assert during["saveAll"] is False and during["stop"] is True
    assert out["posted"] == [["file_type", "folder", "job", "print_files", "relief_id"]]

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
    ]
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
  out.project = explained(wall.explainProject());

  type("#tessWallWidth", 160);
  type("#tessColumns", 2);
  await choose("bump.obj", BUMP);
  out.loaded = view().footnote;
  // Two rows of cleat tiles too short for their rail.
  type("#tessRows", 2);
  await settle(1000);
  out.notReady = [wall.saveAll(), chip()];
  type("#tessRows", 1);
  await settle(1000);
  out.projectOverAWall = explained(wall.explainProject());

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
    assert out["project"] == [True, ABOUT_PROJECTS, ["Empty"]]

    # Loading a relief takes the explanation away: the line is about the wall again.
    assert out["loaded"] == f"2 tiles and their print files {INTO_A_NEW_FOLDER}"
    assert out["notReady"] == [False, ["Not ready", "warning"]]
    assert out["projectOverAWall"] == [True, ABOUT_PROJECTS, ["Ready", "exact"]]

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
VASE_MODE_ON = (
    "Mesh Mode has Vase mode on. A wall with Weaves or Images prints in layers: "
    "turn Vase mode off there before you save."
)
SUPPORTS_ON = (
    "Mesh Mode has Supports on. A wall with Weaves or Images prints without them: "
    "turn Supports off there before you save."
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

    # It starts as wide as the wall was set and half as tall, in tiles nearest
    # to square, with Weaves and Images on and their panels showing.
    started = out["started"]
    assert started["file"] == "New blank relief" and started["facts"] == BLANK_FACTS
    assert started["title"] == "Blank relief · 6 × 3 tiles"
    assert started["stage"] == ["Wall"] and started["chip"] == ["Ready", "exact"]
    assert started["wall"] == "600 × 300 mm on the wall"
    assert (started["height"], started["rows"], started["blankHeight"]) == ("300", "3", 300)
    assert started["depthBox"] is False and started["turnRow"] is False
    assert started["on"] is True and started["panels"] is True
    assert started["hint"] == PATTERN_EMPTY
    assert started["first"]["blank"] == {"height_mm": 300}
    assert "relief_id" not in started["first"] and "pattern" in started["first"]

    # Width and Height are each typed: a blank relief has no proportions to keep.
    wall = out["wall"]
    assert wall["asked"]["blank"] == {"height_mm": 609.6}
    job = wall["asked"]["job"]
    assert (job["wall_width_mm"], job["columns"], job["rows"]) == (1219.2, 10, 3)
    assert wall["facts"]["wall_fired"] == [1219.2, 609.6] and wall["facts"]["tiles"] == 30
    assert wall["title"] == "Blank relief · 10 × 3 tiles"
    assert wall["wall"] == "1,219 × 610 mm on the wall"
    assert wall["saveAll"] is True and out["warned"] == ["Shrinkage is 0"]
    # No file was ever read for it.
    assert out["filesRead"] == 0


def test_the_wall_borrows_mesh_modes_weaves_and_images_and_hands_them_back() -> None:
    out = _run(
        r"""
  const panels = ["pattern", "images"].map((name) => $(`section[data-weave-section="${name}"]`));
  const rail = $('section[data-weave-section="form"]').parentNode;
  const named = (key) => $(`[data-image-key="${key}"]`).closest("label").querySelector("span");
  const said = () => ({
    ribs: $('[data-twist-preset="0"]').title,
    spiral: $('[data-twist-preset="0.1"]').title,
    intro: words("#weaveImagesIntro"),
    placement: $('[data-image-key="placement"] option[value="repeat"]').textContent,
    copies: named("repeats").textContent,
    across: named("offset_around_deg").textContent,
  });
  const places = () => panels.map((panel) => panel.parentNode.id || "the rail it came from");
  const order = () => rail.children.map((section) => section.dataset.weaveSection);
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
    on_the_wall = out["onTheWall"]
    assert on_the_wall["places"] == ["tessPatternHost", "tessPatternHost"]
    assert on_the_wall["left"] == ["form", "printer", "wall", "inside", "supports", "print"]
    # A wall's ribs run level along it, and an Image repeats across it.
    assert on_the_wall["said"] == {
        "ribs": (
            "Line the wave's peaks up from layer to layer: ridges that run level along the wall."
        ),
        "spiral": (
            "Step the wave a little further on each layer: ridges that climb across the wall."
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
    everywhere = ["form", "printer", "wall", "pattern", "images", "inside", "supports", "print"]
    assert in_mesh_mode["places"] == ["the rail it came from"] * 2
    assert in_mesh_mode["order"] == everywhere
    assert in_mesh_mode["said"] == {
        "ribs": "Align neighbouring wave peaks into vertical ribs.",
        "spiral": "Turn the waveform gradually into a rising spiral.",
        "intro": (
            "Wrap a repeating depth map around the form, or lay a single image against "
            "the clay. Images and Weaves add together."
        ),
        "placement": "Repeat around",
        "copies": "Copies around",
        "across": "Position around (°)",
    }
    assert out["again"] == ["tessPatternHost", "tessPatternHost"]
    assert out["inDraw"] == {"places": ["the rail it came from"] * 2, "order": everywhere}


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
    saveAll: view().saveAll,
  };

  // A change in the borrowed panels is the wall's at once.
  type("#weaveAmplitude", 3);
  await settle(1000);
  out.deeper = { hint: pattern().hint, amplitude: bodies(PLAN).at(-1).pattern.settings.amplitude };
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
    assert on["hint"] == (
        "On. The face moves up to 2 mm in and 2 mm out, so each tile is drawn 2 mm deeper."
    )
    assert on["depth"] == pytest.approx(off["depth"] + 2)
    assert on["saveAll"] is True and on["caution"] == ""

    assert out["deeper"] == {
        "hint": "On. The face moves up to 3 mm in and 3 mm out, so each tile is drawn 3 mm deeper.",
        "amplitude": 3,
    }
    unused = out["unused"]
    assert unused["hint"] == PATTERN_EMPTY and unused["swing"] is None
    assert unused["depth"] == pytest.approx(off["depth"])

    assert out["tilesOnly"] == PATTERN_NOT_SAVED and out["withPrintFiles"] == ""
    assert out["vase"] == VASE_MODE_ON and out["supports"] == SUPPORTS_ON
    assert out["neither"] == ""

    off_again = out["offAgain"]
    assert (off_again["on"], off_again["panels"], off_again["hint"]) == (False, False, PATTERN_OFF)
    assert off_again["asked"] is False and off_again["depth"] == pytest.approx(off["depth"])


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
    assert sorted(asked) == ["file_type", "folder", "job", "pattern", "print_files", "relief_id"]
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
