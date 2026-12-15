"""A wall kept in a file (requested 2026-12-08, docs/plan-size-fields-and-outline-shapes.md, 13.1).

A wall is weeks of printing and firing, and a cracked tile can't be made
again, so Tessellations saves the whole wall as a Clayline project: the relief,
the wall's settings, its own Inside, the test bar's figures and Mesh Mode's
whole snapshot. Opening it gives back the same wall: the same plan, the same
tiles and the same print files.

The codec is the page's, so its cases run under node. The wall's own reader
and the save run whole in the page rig against the studio app
(tests/weave_page_rig.py). Every relief is made in code.
"""

from __future__ import annotations

import base64
import dataclasses
import io
import json
import re
import subprocess
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_tessellations_api import (
    ELSEWHERE,
    EXPORT,
    JOB,
    RAW,
    bump_obj,
    follow,
    light_over_dark_png,
    loaded,
)
from test_tessellations_pins import _plain_gcode
from weave_page_rig import run_page

from clayline.relief_tiles import TileJob
from clayline.webui.app import create_app

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "clayline" / "webui" / "static"
CODEC = STATIC / "project-file.js"
# The reader and writer exactly as Clayline 0.24.0 shipped them.
OLD_CODEC = ROOT / "tests" / "fixtures" / "project-file-0.24.0.js"

DAMAGED = "That isn't a Clayline project file, or it's damaged."
NEWER = "This project was saved by a newer Clayline. Update Clayline to open it."
TOO_LARGE = "This project is too large to open here."


def _node(script: str, *args: str) -> Any:
    completed = subprocess.run(
        ["node", "-e", script, str(CODEC), str(OLD_CODEC), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise AssertionError(f"node refused the script:\n{completed.stderr.strip()}")
    return json.loads(completed.stdout)


# A wall's settings as the page writes them, cut down to what the codec reads:
# the codec checks the schema, and the wall's own reader the rest.
_WALL = {
    "schema": "clayline.wall-settings.v1",
    "relief": {"path": "sources/bump.obj", "flip": False, "turns": 0},
    "blank": None,
    "job": {"wall_width_mm": 160},
}


def test_pots_and_drawings_are_written_byte_for_byte_as_before() -> None:
    """Pots and drawings stay clayline.project.v1, the same bytes 0.24.0 wrote."""

    out = _node(
        """
        const now = require(process.argv[1]);
        const old = require(process.argv[2]);
        const PATTERN = JSON.stringify({
          schema: "clayline.weave-pattern", version: 1, settings: {},
        });
        (async () => {
          const when = new Date("2026-12-09T10:00:00Z");
          const mesh = new TextEncoder().encode("v 0 0 0\\nv 1 0 0\\nv 0 1 0\\nf 1 2 3\\n");
          const jobs = {
            draw: {
              mode: "draw",
              settings: {
                schema: "clayline.draw-settings.v2", passes: [], job: { profile: "potterbot-xl" },
              },
              savedAt: when, savedWith: "0.24.0", state: { sliced: true },
            },
            weave: {
              mode: "weave",
              settings: {
                schema: "clayline.weave-settings.v1",
                pattern_json: PATTERN,
                placement: {}, slice: { profile: "potterbot-xl" }, export: {},
              },
              sources: [{ name: "pot.obj", bytes: mesh }],
              savedAt: when, savedWith: "0.24.0",
            },
          };
          const same = {};
          for (const [mode, job] of Object.entries(jobs)) {
            const a = new Uint8Array(await (await now.write(job)).arrayBuffer());
            const b = new Uint8Array(await (await old.write(job)).arrayBuffer());
            same[mode] = a.length === b.length && a.every((byte, at) => byte === b[at]);
            const read = await now.read(a);
            same[`${mode}-reads`] = read.mode;
          }
          console.log(JSON.stringify(same));
        })().catch((error) => { console.error(error); process.exit(1); });
        """
    )
    assert out == {"draw": True, "draw-reads": "draw", "weave": True, "weave-reads": "weave"}


def test_a_wall_is_project_v2_and_an_older_clayline_says_it_is_newer() -> None:
    """Every Clayline published, 0.24.0 included, calls an unknown mode damaged
    but a newer project schema newer: a wall is v2 so it says newer."""

    out = _node(
        """
        const now = require(process.argv[1]);
        const old = require(process.argv[2]);
        const wall = JSON.parse(process.argv[3]);
        (async () => {
          const relief = new TextEncoder().encode("v 0 0 0\\nv 1 0 0\\nv 0 1 0\\nf 1 2 3\\n");
          const blob = await now.write({
            mode: "tessellations", settings: wall, sources: [{ name: "bump.obj", bytes: relief }],
          });
          const bytes = new Uint8Array(await blob.arrayBuffer());
          const archive = await now.zip.read(bytes);
          const inside = await archive.bytes("project.json");
          const manifest = JSON.parse(new TextDecoder().decode(inside));
          const read = await now.read(bytes);
          let older = null;
          try {
            await old.read(bytes);
            older = "opened";
          } catch (error) {
            older = { message: error.message, code: error.code };
          }
          console.log(JSON.stringify({
            schema: manifest.schema,
            settings: manifest.settings.schema,
            mode: read.mode,
            relief: [read.sources[0].path, read.sources[0].name, read.sources[0].size],
            older,
          }));
        })().catch((error) => { console.error(error); process.exit(1); });
        """,
        json.dumps(_WALL),
    )
    assert out["schema"] == "clayline.project.v2"
    assert out["settings"] == "clayline.wall-settings.v1"
    assert out["mode"] == "tessellations"
    assert out["relief"] == ["sources/bump.obj", "bump.obj", 32]
    assert out["older"] == {"message": NEWER, "code": "newer-version"}


def test_the_reader_takes_v1_for_pots_and_drawings_and_v2_for_walls_only(
    tmp_path: Path,
) -> None:
    def archive(name: str, manifest: dict[str, Any], *entries: tuple[str, bytes]) -> str:
        path = tmp_path / name
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as handle:
            handle.writestr("project.json", json.dumps(manifest))
            for entry, payload in entries:
                handle.writestr(entry, payload)
        return str(path)

    def wall(schema: str = "clayline.project.v2", settings: str = "clayline.wall-settings.v1"):
        return {
            "schema": schema,
            "mode": "tessellations",
            "settings": {**_WALL, "schema": settings, "relief": None},
            "sources": [],
            "references": [],
        }

    cases = {
        "wall": (archive("wall.clayline", wall()), "opened"),
        # A wall written as v1 never came from Clayline.
        "wall-as-v1": (archive("v1.clayline", wall("clayline.project.v1")), DAMAGED),
        # A later wall-settings, or a later project schema, is a newer Clayline's.
        # (v2 is a wall using a wave setting added 2026-12-10, so v3 is newer.)
        "newer-wall-settings": (
            archive("ws3.clayline", wall(settings="clayline.wall-settings.v3")),
            NEWER,
        ),
        "project-v3": (archive("v3.clayline", wall("clayline.project.v3")), NEWER),
        "unknown-settings": (
            archive("other.clayline", wall(settings="clayline.mural-settings.v1")),
            DAMAGED,
        ),
    }
    out = _node(
        """
        const fs = require("node:fs");
        const now = require(process.argv[1]);
        const cases = JSON.parse(process.argv[3]);
        (async () => {
          const seen = {};
          for (const [name, path] of Object.entries(cases)) {
            try {
              const read = await now.read(new Uint8Array(fs.readFileSync(path)));
              seen[name] = read.mode === "tessellations" ? "opened" : read.mode;
            } catch (error) {
              seen[name] = error.message;
            }
          }
          console.log(JSON.stringify(seen));
        })().catch((error) => { console.error(error); process.exit(1); });
        """,
        json.dumps({name: path for name, (path, _) in cases.items()}),
    )
    assert out == {name: expected for name, (_, expected) in cases.items()}


def test_a_wall_may_be_its_relief_and_a_whole_mesh_mode_project_together() -> None:
    """The reader takes any wall the save can write: the relief is held to the
    bound a mesh is, and Mesh Mode's snapshot comes on top of it. A pot is
    still held to the bound alone."""

    out = _node(
        """
        const now = require(process.argv[1]);
        const PATTERN = JSON.stringify({
          schema: "clayline.weave-pattern", version: 1, settings: {},
        });
        (async () => {
          // Bytes that do not pack down, so the file is as large as they are.
          const relief = new Uint8Array(require("node:crypto").randomBytes(4000));
          const mesh = { name: "bump.obj", bytes: relief };
          const wall = await now.write({
            mode: "tessellations",
            settings: { schema: "clayline.wall-settings.v1", padding: "x".repeat(3000) },
            sources: [mesh],
          });
          const pot = await now.write({
            mode: "weave",
            settings: {
              schema: "clayline.weave-settings.v1",
              pattern_json: PATTERN,
              placement: {}, slice: {}, export: {}, padding: "x".repeat(3000),
            },
            sources: [mesh],
          });
          const seen = {};
          for (const [name, blob] of Object.entries({ wall, pot })) {
            const bytes = new Uint8Array(await blob.arrayBuffer());
            try {
              const read = await now.read(bytes, { maxBytes: 4200 });
              seen[name] = { opened: read.mode, size: bytes.length };
            } catch (error) {
              seen[name] = { refused: error.message, size: bytes.length };
            }
          }
          console.log(JSON.stringify(seen));
        })().catch((error) => { console.error(error); process.exit(1); });
        """
    )
    assert out["wall"]["size"] > 4200 and out["wall"]["opened"] == "tessellations"
    assert out["pot"]["size"] > 4200 and out["pot"]["refused"] == TOO_LARGE


# --------------------------------------------------------------- job keys


def test_every_field_of_the_tile_makers_job_has_a_row_in_the_job_key_table() -> None:
    """One table reads every job key, for the page's jobFrom and the wall
    file's reader alike. A field of TileJob with no row fails here, and so
    does a key the page holds that the table can't read."""

    out = run_page("out.keys = window.claylineTessellations.jobKeys();", tessellations=True)
    rows = out["keys"]["rows"]
    fields = {field.name for field in dataclasses.fields(TileJob)}
    assert fields - set(rows) == set(), "a field of TileJob has no row"
    assert set(rows) - fields == set(), "a row names no field of TileJob"
    held = set(out["keys"]["held"])
    assert {key for key, where in rows.items() if where == "page"} == held
    assert set(rows.values()) == {"page", "Mesh Mode", "worked out", "places"}


# A value for every job key the page holds, other than the one a wall starts
# with, as a wall file writes it. A piece that adds a key adds its value here.
_JOB_VALUES: dict[str, Any] = {
    "wall_width_mm": 432.5,
    "columns": 7,
    "rows": 5,
    "design": "ledge",
    "joint_mm": 3.5,
    "shrinkage_percent": 11.5,
    "relief_depth_mm": 12.5,
    "body_depth_mm": 30.5,
    "lean_coils": 2.5,
    "rail_thickness_mm": 19.5,
    "rail_height_mm": 45.5,
    "rail_clearance_mm": 2.25,
    "rail_up_mm": 33.5,
    "stand_on": "top",
    "alternate": "rows",
    "brackets": False,
    "bracket_mm": 7.5,
    "shape": "hexagon",
    "brick_kind": "leaning",
    "brick_angle_deg": 25,
    "point_flat_mm": 4.5,
    "diamond_kind": "wide",
    "tile_sizes": "steps",
    "grow_fields": [
        {"kind": "point", "x": 40.5, "y": 20.5, "reach": 30.5},
        {"kind": "box", "x": 90, "y": 40, "w": 20, "h": 10, "turn": 15, "round": 0.25, "reach": 12},
    ],
    "sizes": 3,
    "outline": "drawn",
    "outline_points": [[0, 0], [100, 0], [50, 80.5]],
    "outline_smooth": True,
    "outline_shapes": [
        {"kind": "polygon", "x": 0.5, "y": 0.5, "w": 0.2, "h": 0.3, "turn": 10, "sides": 6}
        | {"round": 0}
    ],
    "openings": [
        {"kind": "box", "left": 20.5, "bottom": 30.5, "width": 40, "height": 25.5}
        | {"turn": 15, "round": 0.25}
    ],
    "gaps": [[0.25, 0.5]],
    "smallest_mm": 40,
    "smooth_fit": True,
    "bottom_layers": 2,
    "interior": "infill",
    "roof_layers": 1,
    "supports": True,
    "vase": True,
    "stand_out_mm": 12.5,
    "weave_lays": ["across", "same"],
    "image_lays": ["same"],
    "weave_skips": ["tile", "wall"],
    "image_skips": ["wall"],
    "tile_settings": {
        "r01c02": {"weaves": [None, {"wave_on": False}], "images": [{"lay": "across"}]},
        "r02c01": {"weaves": [{"amplitude": 3.5, "lay": "same"}]},
    },
}


def test_every_job_key_is_written_and_read_back_by_the_file_reader() -> None:
    """Each key the page holds goes through the wall file's reader as written:
    a value other than the start, and a blank depth where one follows. A key
    this Clayline doesn't know says newer; a value it can't take, or a key the
    page never holds, says damaged; a key left out takes Reset's value."""

    out = run_page(
        r"""
  const wall = window.claylineTessellations;
  const keys = wall.jobKeys();
  out.start = keys.start;
  out.each = {};
  for (const [key, value] of Object.entries(VALUES)) {
    const sent = JSON.parse(JSON.stringify({ ...keys.start, [key]: value }));
    out.each[key] = wall.jobFromFile(sent);
  }
  out.all = wall.jobFromFile(JSON.parse(JSON.stringify({ ...keys.start, ...VALUES })));
  out.blank = {};
  for (const key of ["relief_depth_mm", "body_depth_mm", "point_flat_mm", "sizes", "smallest_mm",
    "rail_up_mm", "stand_out_mm", "grow_fields", "outline_points", "outline_shapes", "openings",
    "gaps", "tile_settings"]) {
    out.blank[key] = wall.jobFromFile({ ...keys.start, ...VALUES, [key]: null });
  }
  out.later = wall.jobFromFile({ ...keys.start, a_later_key: 1 });
  out.unread = wall.jobFromFile({ ...keys.start, columns: "seven" });
  out.unreadLays = wall.jobFromFile({ ...keys.start, weave_lays: ["sideways"] });
  out.unreadSkips = wall.jobFromFile({ ...keys.start, image_skips: ["sideways"] });
  const { smooth_fit: _fit, ...olderAuto } = keys.start;
  out.olderAuto = wall.jobFromFile({ ...olderAuto, tile_sizes: "smooth" });
  out.invalidFit = wall.jobFromFile({ ...keys.start, smooth_fit: "yes" });
  // A wall kept before Skip layers and fades could run along the wall
  // (requested 2026-12-10) has no choice for them: each counts on each tile.
  const { weave_skips: _weaves, image_skips: _images, ...beforeSkips } = keys.start;
  out.beforeSkips = wall.jobFromFile({ ...beforeSkips, weave_lays: ["same"] });
  out.unreadOwn = wall.jobFromFile({ ...keys.start, tile_settings: { r01c01: { weaves: 3 } } });
  out.never = wall.jobFromFile({ ...keys.start, coil_mm: 5 });
  const { columns: _left, ...without } = keys.start;
  out.leftOut = wall.jobFromFile({ ...without, rows: 4 });
""".replace("VALUES", json.dumps(_JOB_VALUES)),
        tessellations=True,
    )
    start = out["start"]
    assert set(_JOB_VALUES) == set(start), "every key the page holds has a value here"
    for key, value in _JOB_VALUES.items():
        assert value != start[key], key
        assert out["each"][key]["job"][key] == value, key
    assert out["all"]["job"] == _JOB_VALUES
    for key, read in out["blank"].items():
        assert read["job"][key] is None, key
    assert out["later"] == {"refused": "newer-version"}
    assert out["unread"] == {"refused": "not-a-project"}
    assert out["unreadLays"] == {"refused": "not-a-project"}
    assert out["unreadSkips"] == {"refused": "not-a-project"}
    assert out["olderAuto"]["job"]["smooth_fit"] is False
    assert out["invalidFit"] == {"refused": "not-a-project"}
    assert start["weave_skips"] == [] and start["image_skips"] == []
    assert out["beforeSkips"]["job"]["weave_skips"] == []
    assert out["beforeSkips"]["job"]["image_skips"] == []
    assert out["beforeSkips"]["job"]["weave_lays"] == ["same"]
    assert out["unreadOwn"] == {"refused": "not-a-project"}
    assert out["never"] == {"refused": "not-a-project"}
    assert out["leftOut"]["job"]["columns"] == start["columns"]
    assert out["leftOut"]["job"]["rows"] == 4


# ------------------------------------------------------------ in the page

# The page's helpers for a wall file: waiting in real time for what the page
# cannot hurry (the file's hashing, the server's save), Save project caught
# as its download, Save all tiles into a folder, and the open app.js does.
_WALL_PAGE = r"""
  const wall = window.claylineTessellations;
  const words = (selector) => $(selector).textContent;
  const blobs = [];
  URL.createObjectURL = (blob) => { blobs.push(blob); return `blob:wall/${blobs.length}`; };
  const until = async (done, what) => {
    const deadline = Date.now() + 120000;
    while (!done() && Date.now() < deadline) {
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 25);
      await settle(500);
    }
    if (!done()) throw new Error(`waited too long for ${what}`);
  };
  const choose = async (name, base64) => {
    const input = $("#tessFileInput");
    input.files = [new File([Buffer.from(base64, "base64")], name)];
    input.dispatchEvent(new Event("change", { bubbles: true }));
    await settle(1000);
  };
  const ready = () => {
    const now = wall.state();
    return !now.exporting && Boolean(now.plan) && now.plan.ok && !$("#tessSaveAllButton").disabled;
  };
  const keep = async () => {
    const before = blobs.length;
    if (!wall.saveProject()) throw new Error("Save project kept nothing");
    await until(() => blobs.length > before, "the wall file");
    return Buffer.from(await blobs.at(-1).arrayBuffer()).toString("base64");
  };
  const saveInto = async (folder) => {
    type("#tessFolder", folder);
    await settle(500);
    click("#tessSaveAllButton");
    await settle(0);
    await until(() => !wall.state().exporting, "the tiles");
    await settle(1000);
  };
  // As app.js opens one: the line cleared, the file read, a wall handed to
  // the wall, and a refusal said on the line the potter is looking at.
  const openFile = async (base64, name, change = null) => {
    wall.projectStatus("");
    const project = await codec.read(Buffer.from(base64, "base64"));
    if (change) change(project);
    try {
      return { opened: await wall.openProject(project, name) };
    } catch (error) {
      wall.projectStatus(error.message);
      return { refused: error.message, code: error.code ?? null };
    }
  };
  const seen = () => {
    const now = wall.state();
    return { job: now.job, facts: now.plan && now.plan.facts, flip: now.flip, turns: now.turns,
      blank: now.blankHeight, patternOn: now.patternOn };
  };
  // The pot's own Inside and flow, as Mesh Mode's controls hold them.
  const pot = () => ({
    bottom: $("#weaveBottomLayers").value,
    interior: $$('input[name="weaveInterior"]').find((input) => input.checked)?.value,
    flow: $("#weaveFlow").value,
  });
"""


def _page(body: str, **constants: Any) -> dict[str, Any]:
    head = "".join(f"const {name} = {json.dumps(value)};\n" for name, value in constants.items())
    return run_page(head + _WALL_PAGE + body, tessellations=True)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _only_folder(chosen: Path) -> Path:
    (folder,) = list(chosen.iterdir())
    return folder


def _same_tiles(first: Path, second: Path) -> list[str]:
    """Every file two saves wrote, alike: meshes, picture and sheet byte for
    byte, print files as the pins read them. The wall files are both there;
    each says when it was saved, so they are not compared."""

    names = sorted(path.name for path in first.iterdir())
    assert names == sorted(path.name for path in second.iterdir())
    for name in names:
        a, b = (first / name).read_bytes(), (second / name).read_bytes()
        if name.endswith(".clayline"):
            continue
        if name.endswith(".gcode"):
            assert _plain_gcode(a) == _plain_gcode(b), name
        else:
            assert a == b, name
    return names


@pytest.fixture(scope="module", autouse=True)
def home(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """The potter's home folder, a scratch one here: nothing is ever saved into it."""

    folder = tmp_path_factory.mktemp("home")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("HOME", str(folder))
        yield folder


def _round_trip(tmp_path: Path, build: str, reopen: str = "", **constants: Any) -> dict[str, Any]:
    """A wall built by hand in one page, its tiles saved into a folder and the
    wall into a file; then that file opened there with the change ``build``
    defines as CHANGE made to it (settings no control here sets as quickly),
    and saved the same two ways.
    A fresh page (after ``reopen``, which leaves Mesh Mode as a pot might)
    opens each file and saves the tiles again: every file of each pair of
    saves alike, the same job and plan, and what each page saw."""

    first = _page(
        build
        + r"""
  await until(ready, "the wall");
  out.handSeen = seen();
  await saveInto(HAND);
  out.handFile = await keep();
  out.kept = words("#tessProjectStatus");
  const changed = await openFile(out.handFile, "wall.clayline", CHANGE);
  if (!changed.opened) throw new Error(JSON.stringify(changed));
  await settle(1000);
  await until(ready, "the changed wall");
  out.seen = seen();
  await saveInto(INTO);
  out.file = await keep();
""",
        HAND=str(tmp_path / "hand"),
        INTO=str(tmp_path / "first"),
        **constants,
    )
    second = _page(
        reopen
        + r"""
  out.potBefore = pot();
  out.handOpened = await openFile(HAND_FILE, "wall.clayline");
  await settle(1000);
  await until(ready, "the opened wall");
  out.mode = document.body.dataset.claylineMode;
  out.status = words("#tessProjectStatus");
  out.layer = $("#weaveLayerHeight").value;
  out.handSeen = seen();
  await saveInto(HAND);
  out.opened = await openFile(FILE, "wall.clayline");
  await settle(1000);
  await until(ready, "the opened changed wall");
  out.seen = seen();
  await saveInto(INTO);
  click("#weaveModeButton");
  await settle(500);
  out.potAfter = pot();
""",
        HAND_FILE=first["handFile"],
        FILE=first["file"],
        HAND=str(tmp_path / "hand-again"),
        INTO=str(tmp_path / "second"),
    )
    assert first["kept"] == "Project file downloaded"
    assert second["handOpened"] == {"opened": True} and second["opened"] == {"opened": True}
    assert second["mode"] == "tessellations"
    assert second["status"] == (
        "Opened wall.clayline. Its printer, coil width, layer height, Weaves and Images "
        "are Mesh Mode's now too; your flow and start are as you had them."
    )
    # The wall built by hand, and opened from its file.
    assert second["handSeen"] == first["handSeen"]
    hand = _same_tiles(_only_folder(tmp_path / "hand"), _only_folder(tmp_path / "hand-again"))
    # The wall as the changed file brought it, and opened again from its own file.
    assert second["seen"] == first["seen"]
    names = _same_tiles(_only_folder(tmp_path / "first"), _only_folder(tmp_path / "second"))
    for each in (hand, names):
        assert any(name.endswith(".gcode") for name in each)
        assert sum(name.endswith(".clayline") for name in each) == 1
    # The pot's own Inside and flow are as it left them.
    assert second["potAfter"] == second["potBefore"]
    return {"first": first, "second": second, "hand": hand, "names": names}


# Two parts of a Drawn outline, as fractions of the wall, one in each
# column, each with straight sides to stand on.
_PARTS = [
    {"kind": "box", "x": 0.25, "y": 0.5, "w": 0.4, "h": 0.8, "turn": 0, "round": 0},
    {"kind": "box", "x": 0.75, "y": 0.45, "w": 0.36, "h": 0.6, "turn": 0, "round": 0},
]


def test_a_relief_flipped_and_turned_opens_again_as_the_same_wall(tmp_path: Path) -> None:
    """A relief flipped and turned, cut to a Drawn outline in two parts, with
    Ribs closed at both edges, Supports on, every other tile on another edge
    and shrinkage typed; opened from Mesh Mode with
    another pot's Inside and another layer height there, it gives back the
    same plan, tiles and print files, and the pot keeps its own."""

    trip = _round_trip(
        tmp_path,
        r"""
  click("#tessellationsModeButton");
  type("#tessWallWidth", 120);
  type("#tessColumns", 2);
  click('input[name="tessDesign"][value="flat"]');
  await choose("two-faced.obj", TWO_FACED);
  click("#tessFlipButton");
  await settle(1000);
  click("#tessTurnButton");
  await settle(1000);
  type("#tessRows", 1);
  type("#tessShrinkage", 10);
  await settle(1000);
  click('input[name="weaveInterior"][value="infill"]');
  await settle(1000);
  type("#weaveInfillBaseLayers", 2);
  type("#weaveInfillCapLayers", 1);
  await settle(1000);
  click('input[name="tessAlternate"][value="tiles"]');
  toggle("#tessSupports", true);
  click('input[name="tessFileType"][value="stl"]');
  await settle(1000);
  // The Drawn outline in two parts, as a wall file brings it.
  const CHANGE = (project) => {
    Object.assign(project.settings.job, { outline: "drawn", outline_shapes: PARTS });
  };
""",
        reopen=r"""
  // Mesh Mode as a pot left it: its own Inside, and another layer height.
  click("#weaveModeButton");
  await settle(500);
  type("#weaveBottomLayers", 3);
  type("#weaveLayerHeight", 2);
  await settle(500);
""",
        TWO_FACED=_b64(bump_obj(back=3.0)),
        PARTS=_PARTS,
    )
    seen = trip["first"]["seen"]
    assert seen["flip"] is True and seen["turns"] == 1
    job = seen["job"]
    assert job["interior"] == "infill" and job["bottom_layers"] == 2 and job["roof_layers"] == 1
    assert job["outline"] == "drawn" and job["outline_shapes"] == _PARTS
    assert job["alternate"] == "tiles" and job["supports"] is True
    # Built by hand it had no outline, which the page sends as none.
    assert "outline" not in trip["first"]["handSeen"]["job"]
    assert any(name.endswith(".stl") for name in trip["hand"] + trip["names"])
    # The layer height the tiles were drawn for is Mesh Mode's again.
    assert trip["second"]["layer"] == "1.5"
    assert "two-faced.clayline" in trip["names"]


def test_a_picture_on_a_blank_wall_with_two_weaves_and_an_image_opens_again(
    tmp_path: Path,
) -> None:
    """A picture made into a blank wall, with a noise weave, a second weave
    and a catalogue Image; places, Up the tile typed and Stands out at most
    typed. Opened with Mesh Mode's Weave off and none
    of its Images, it gives back the same wall."""

    trip = _round_trip(
        tmp_path,
        r"""
  globalThis.FileReader = class {
    readAsDataURL() {
      this.result = `data:image/png;base64,${PICTURE}`;
      queueMicrotask(() => this.onload?.());
    }
  };
  click("#tessellationsModeButton");
  type("#tessWallWidth", 240);
  type("#tessColumns", 3);
  await choose("shade.png", PICTURE);
  await settle(1000);
  type("#tessRows", 2);
  click('[data-wave-preset="noise"]');
  type("#weaveAmplitude", 2);
  await settle(1000);
  click("#weaveAddWeave");
  await settle(1000);
  type("#weaveAmplitude", 2);
  click("#weaveAddImage");
  await settle(2000);
  type("#tessRailUp", 30);
  type("#tessStandOut", 20);
  await settle(1000);
  out.images = page.patternObject().images.length;
  out.extra = (page.patternObject().extra_weaves || []).length;
  // Places, as a wall file brings them.
  const CHANGE = (project) => {
    Object.assign(project.settings.job, {
      tile_sizes: "steps", sizes: 2,
      grow_fields: [{ kind: "point", x: 0.3, y: 0.5, reach: 0.4 }],
    });
  };
""",
        reopen=r"""
  // Mesh Mode with its Weave off and no Images: the file brings the wall's back.
  click("#weaveModeButton");
  await settle(500);
  toggle("#weaveUseWeave", false);
  await settle(500);
""",
        PICTURE=_b64(light_over_dark_png()),
    )
    first = trip["first"]
    assert first["images"] == 2 and first["extra"] == 1
    job = first["seen"]["job"]
    assert first["seen"]["blank"] is not None and first["seen"]["patternOn"] is True
    assert job["rail_up_mm"] == 30 and job["stand_out_mm"] == 20
    assert job["tile_sizes"] == "steps"
    assert trip["first"]["handSeen"]["job"]["tile_sizes"] == "same"
    # A blank wall's files are named for the wall, the wall file too.
    assert "wall.clayline" in trip["names"]


def test_a_wall_laid_both_ways_with_a_tile_of_its_own_opens_again_as_the_same_wall(
    tmp_path: Path,
) -> None:
    """Weave 1 the same on every tile and Weave 2 across the wall on one wall;
    then, as a wall file brings them, both Weaves the same on every tile and
    one tile with an Amplitude of its own for Weave 1 and Weave 2 switched off
    (requested 2026-12-09). Each kept in the wall file and opened again gives
    back the same choices, the same tile's own settings, and the same tiles
    and print files, shared where the tiles are alike."""

    trip = _round_trip(
        tmp_path,
        r"""
  click("#tessellationsModeButton");
  type("#tessWallWidth", 240);
  type("#tessColumns", 3);
  click('input[name="tessDesign"][value="flat"]');
  click("#tessBlankButton");
  await settle(1000);
  type("#tessRows", 2);
  click('[data-wave-preset="sine"]');
  type("#weaveAmplitude", 2);
  await settle(1000);
  // Weave 1 the same on every tile; Weave 2, added after it, across the wall.
  click('input[name="tessWeaveLay"][value="same"]');
  await settle(1000);
  click("#weaveAddWeave");
  await settle(1000);
  type("#weaveAmplitude", 1.5);
  await settle(1000);
  out.extra = (page.patternObject().extra_weaves || []).length;
  out.handLay = wall.state().plan.lay;
  // Both Weaves the same on every tile and one tile's own settings, as a
  // wall file brings them.
  const CHANGE = (project) => {
    project.settings.job.weave_lays = ["same", "same"];
    project.settings.job.tile_settings = OWN;
  };
""",
        OWN={"r01c02": {"weaves": [{"amplitude": 1}, {"wave_on": False}]}},
    )
    first, second = trip["first"], trip["second"]
    assert first["extra"] == 1
    assert first["handLay"] and first["handLay"]["steps"]
    hand = first["handSeen"]["job"]
    assert hand["weave_lays"][0] == "same" and "same" not in hand["weave_lays"][1:]
    assert "tile_settings" not in hand
    # Weave 2 runs across the wall, so every tile is its own and prints alone.
    assert sum(name.endswith(".gcode") for name in trip["hand"]) == 6
    assert not any("-print-" in name for name in trip["hand"])
    # The choices and the tile's own settings, as the file brought them back.
    job = second["seen"]["job"]
    assert job["weave_lays"] == ["same", "same"]
    assert job["tile_settings"] == {"r01c02": {"weaves": [{"amplitude": 1}, {"wave_on": False}]}}
    # The five tiles alike share one print file; the tile of its own prints alone.
    assert sum(name.endswith("-A-print-5.gcode") for name in trip["names"]) == 1
    assert sum(name.endswith("-r01c02.gcode") for name in trip["names"]) == 1
    assert sum(name.endswith(".gcode") for name in trip["names"]) == 2
    # The sheet says how the shared files are named, and names the wall file
    # to open to make a tile again.
    for saved in ("first", "second"):
        (sheet,) = _only_folder(tmp_path / saved).glob("*-tile-sheet.html")
        words = sheet.read_text(encoding="utf-8")
        assert "Tiles that are the same share one file, named for the letter" in words
        assert "To make a tile again, open <b>wall.clayline</b> in Clayline." in words


def test_a_wall_file_opened_over_a_tile_held_in_mesh_mode_keeps_its_own_settings() -> None:
    """A tile of one wall with settings of its own in Mesh Mode's panels goes
    back to its own wall when a wall file is opened over it, never into the
    wall the file brings (requested 2026-12-09: a tile's own settings change
    that tile alone)."""

    from test_tessellations_page import _WEAVE, _run
    from test_tessellations_same_pattern import WALL_PAGE

    out = _run(
        _WEAVE
        + WALL_PAGE
        + r"""
  await weave(2);
  // The wall kept as it stands, before any tile has settings of its own.
  let kept = null;
  const realCodec = window.ClaylineProjectFile;
  URL.createObjectURL = () => "blob:wall/1";
  URL.revokeObjectURL = () => {};
  window.ClaylineProjectFile = {
    ...realCodec,
    write: async (asked) => {
      kept = asked;
      return new Blob(["wall"]);
    },
  };
  out.saved = wall.saveProject();
  await settle(300);
  window.ClaylineProjectFile = realCodec;
  // A tile opened in Mesh Mode and given an Amplitude of its own there.
  point("click", 25, 125);
  await settle(300);
  await openTile();
  type("#weaveAmplitude", 1);
  await settle(1000);
  weaveMode.commitPending();
  await settle(300);
  out.held = window.claylineWeaveMode.tileHeld();
  const project = JSON.parse(JSON.stringify({ mode: kept.mode, settings: kept.settings }));
  project.sources = [];
  out.opened = await wall.openProject(project, "wall.clayline");
  await settle(3000);
  out.after = {
    mode: document.body.dataset.claylineMode,
    own: wall.state().job.tile_settings ?? null,
    held: window.claylineWeaveMode.tileHeld(),
    status: words("#tessProjectStatus"),
  };
""",
        studio_controls=True,
    )
    assert out["saved"] is True
    assert out["held"] and out["held"]["name"]
    assert out["opened"] is True
    after = out["after"]
    assert after["mode"] == "tessellations" and after["held"] is None
    assert after["status"].startswith("Opened wall.clayline.")
    # The wall the file brought has no tile with settings of its own.
    assert after["own"] is None


# A wall's own choices and each tile's own settings, made on the page as the
# potter makes them: a second Weave and an Image the same on every tile, one
# tile's Weave changed in Mesh Mode, one tile's Weave laid the same on every
# tile for it alone in Mesh Mode, and one tile's Image switched off on its
# card.  Then kept, opened in a fresh page and kept again, each time saving
# its tiles.
_OWN_PAGE = r"""
  const blobs = [];
  URL.createObjectURL = (blob) => { blobs.push(blob); return `blob:wall/${blobs.length}`; };
  URL.revokeObjectURL = () => {};
  const until = async (done, what) => {
    const deadline = Date.now() + 120000;
    while (!done() && Date.now() < deadline) {
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 25);
      await settle(500);
    }
    if (!done()) throw new Error(`waited too long for ${what}`);
  };
  const ready = () => {
    const now = wall.state();
    return !now.exporting && Boolean(now.plan) && now.plan.ok && !$("#tessSaveAllButton").disabled;
  };
  const keep = async () => {
    const before = blobs.length;
    if (!wall.saveProject()) throw new Error("Save project kept nothing");
    await until(() => blobs.length > before, "the wall file");
    return Buffer.from(await blobs.at(-1).arrayBuffer()).toString("base64");
  };
  const saveInto = async (folder) => {
    type("#tessFolder", folder);
    await settle(500);
    click("#tessSaveAllButton");
    await settle(0);
    await until(() => !wall.state().exporting, "the tiles");
    await settle(1000);
  };
  const radios = () => ["tessWeaveLay", "tessImageLay"]
    .map((name) => $(`input[name="${name}"]:checked`)?.value ?? null);
"""

_OWN_BUILT = r"""
  click("#tessEmptyBlankButton");
  await settle(1000);
  click('input[name="tessDesign"][value="flat"]');
  type("#tessWallWidth", 240);
  type("#tessWallHeight", 100);
  type("#tessColumns", 3);
  type("#tessRows", 2);
  await settle(1000);
  await weave(2);
  click("#weaveAddWeave");
  await settle(1000);
  type("#weaveAmplitude", 1.2);
  await settle(1000);
  click("#weaveAddImage");
  await settle(1000);
  type('[data-image-key="placement"]', "once");
  await settle(300);
  type('[data-image-key="width_mm"]', 60);
  await settle(1500);
  click('input[name="tessImageLay"][value="same"]');
  await settle(1000);
  const PLACES = { r01c01: [25, 125], r01c02: [150, 125], r02c02: [150, 50] };
  const pick = async (name) => {
    point("click", ...PLACES[name]);
    await settle(300);
  };
  const openTile = async (name) => {
    await pick(name);
    click("#tessOpenTileButton");
    await settle(4000);
  };
  // A tile's Weave changed in Mesh Mode, back by the line at the top.
  await openTile("r01c01");
  type("#weaveAmplitude", 0.6);
  await settle(1000);
  weaveMode.commitPending();
  await settle(300);
  click("#weaveBackToWall");
  await settle(1500);
  // A tile's Weave laid the same on every tile for it alone, back by the tab.
  await openTile("r01c02");
  click('input[name="weaveTileLay"][value="same"]');
  await settle(1000);
  click("#tessellationsModeButton");
  await settle(1500);
  // A tile's Image off on its card.
  await pick("r02c02");
  toggle('#tessTileTermList input[data-term-kind="images"]', false);
  await settle(1000);
  await until(ready, "the wall");
  out.radios = radios();
  out.job = wall.state().job;
  out.file = await keep();
  await saveInto(INTO);
"""

_OWN_OPENED = r"""
  click("#tessellationsModeButton");
  await settle(500);
  const project = await codec.read(Buffer.from(FILE, "base64"));
  out.opened = await wall.openProject(project, "wall.clayline");
  await settle(1000);
  await until(ready, "the opened wall");
  out.radios = radios();
  out.job = wall.state().job;
  out.file = await keep();
  await saveInto(INTO);
"""


def _project_json(kept: str) -> dict[str, Any]:
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(kept))) as handle:
        return json.loads(handle.read("project.json"))


def test_a_walls_choices_and_each_tiles_own_made_on_the_page_open_again_exactly(
    tmp_path: Path,
) -> None:
    """Each Weave's and Image's choice and every tile's own settings, made on
    the page in Mesh Mode and on a tile's card, are kept in the wall file and
    opened again in a fresh page exactly: the same choices, the same tile's
    own settings, the same Weaves and Images, and the same print files
    (requested 2026-12-09)."""

    from test_tessellations_page import _WEAVE, _run

    first = _run(
        _WEAVE + _OWN_PAGE + _OWN_BUILT, studio_controls=True, INTO=str(tmp_path / "first")
    )
    second = _run(
        _WEAVE + _OWN_PAGE + _OWN_OPENED,
        studio_controls=True,
        FILE=first["file"],
        INTO=str(tmp_path / "second"),
    )
    assert second["opened"] is True
    kept = _project_json(first["file"])["settings"]
    again = _project_json(second["file"])["settings"]
    own = kept["job"]["tile_settings"]
    # Each tile's own as it was made: its Weave's Amplitude, its Weave's
    # choice, its Image off; the wall's Image the same on every tile.
    assert sorted(own) == ["r01c01", "r01c02", "r02c02"]
    assert own["r02c02"] == {"images": [{"enabled": False}]}
    assert any("lay" in (change or {}) for change in own["r01c02"]["weaves"])
    assert kept["job"]["image_lays"] == ["same"]
    assert "same" not in kept["job"]["weave_lays"]
    # Opened and kept again, exactly as it was kept.
    assert again["job"] == kept["job"]
    assert again["weave"]["pattern_json"] == kept["weave"]["pattern_json"]
    assert second["radios"] == first["radios"]
    assert second["job"] == first["job"]
    names = _same_tiles(_only_folder(tmp_path / "first"), _only_folder(tmp_path / "second"))
    assert sum(name.endswith(".gcode") for name in names) >= 4


# A round opening inside the middle tile of the bottom row, fired, and the top
# right tile left out (13.6), on a blank wall 240 wide and 120 tall.
_OPENINGS = [{"kind": "oval", "left": 105.0, "bottom": 17.0, "width": 30.0, "height": 24.0}]
_GAPS = [[0.83, 0.75]]


def test_a_wall_with_an_opening_and_a_tile_left_out_opens_again(tmp_path: Path) -> None:
    """A blank wall with an opening cut through a tile and a tile left out
    (requested 2026-12-08, section 13.6), as a wall file brings them: opened
    again it gives back the same openings and tiles left out, the same plan
    and the same files, and no file is written for the tile left out."""

    openings = [one | {"turn": 0} for one in _OPENINGS]
    trip = _round_trip(
        tmp_path,
        r"""
  click("#tessellationsModeButton");
  type("#tessWallWidth", 240);
  type("#tessColumns", 3);
  click('input[name="tessDesign"][value="flat"]');
  click("#tessBlankButton");
  await settle(1000);
  type("#tessRows", 2);
  await settle(1000);
  // The opening and the tile left out, as a wall file brings them.
  const CHANGE = (project) => {
    Object.assign(project.settings.job, { openings: OPENINGS, gaps: GAPS });
  };
""",
        OPENINGS=openings,
        GAPS=_GAPS,
    )
    seen = trip["first"]["seen"]
    assert seen["job"]["openings"] == openings and seen["job"]["gaps"] == _GAPS
    assert seen["facts"]["openings"]["holes"] == 1
    assert seen["facts"]["openings"]["split"] == ["r01c02"]
    assert seen["facts"]["gaps"]["left_out"] == ["r02c03"]
    # Built by hand it had neither, which the page sends as none.
    assert "openings" not in trip["first"]["handSeen"]["job"]
    assert "gaps" not in trip["first"]["handSeen"]["job"]

    # The pieces round the opening each have a file; the tile left out has none.
    def tiles(names: list[str]) -> set[str]:
        return {
            found.group(1)
            for name in names
            if (found := re.search(r"-(r\d+c\d+(?:-\d+)?)\.obj$", name))
        }

    assert {"r01c02", "r01c02-2", "r01c02-3", "r01c02-4", "r02c02"} <= tiles(trip["names"])
    assert "r02c03" not in tiles(trip["names"])
    assert "r02c03" in tiles(trip["hand"]) and "r01c02-2" not in tiles(trip["hand"])


def test_open_lets_go_of_the_last_walls_tiles_left_out_and_their_undo() -> None:
    """A tile left out on the wall showing is that wall's (section 13.6): a
    wall opened over it has none left out, and Undo in the Wall view never
    puts the last wall's tile left out back on it."""

    out = _page(
        r"""
  click("#tessellationsModeButton");
  type("#tessWallWidth", 240);
  type("#tessColumns", 3);
  click('input[name="tessDesign"][value="flat"]');
  click("#tessBlankButton");
  await settle(1000);
  type("#tessRows", 2);
  await settle(1000);
  await until(ready, "the wall");
  const file = await keep();
  // The bottom left tile, left out: one step of the Wall view's Undo. The
  // grid stands in a box 300 wide and 150 tall here.
  const at = { bubbles: true, clientX: 20, clientY: 140 };
  $("#tessWallGrid").firstElementChild.dispatchEvent(new MouseEvent("click", at));
  click("#tessLeaveTileButton");
  await settle(1000);
  await until(ready, "the wall with a tile left out");
  out.leftOut = [wall.state().job.gaps, wall.state().places.steps];
  out.opened = await openFile(file, "wall.clayline");
  await settle(1000);
  await until(ready, "the opened wall");
  out.after = [wall.state().job.gaps ?? null, wall.state().places.steps];
  wall.undo();
  await settle(1000);
  out.undone = [wall.state().job.gaps ?? null, (wall.state().plan.gaps || []).length];
"""
    )
    gaps, steps = out["leftOut"]
    assert len(gaps) == 1 and steps == [1, 0]
    assert out["opened"] == {"opened": True}
    assert out["after"] == [None, [0, 0]]
    assert out["undone"] == [None, 0]


def test_a_measured_shrinkage_saves_the_fitted_grid_and_open_respects_saved_counts() -> None:
    out = _page(
        r"""
  click("#tessellationsModeButton");
  type("#tessWallWidth", 120);
  type("#tessColumns", 2);
  click('input[name="tessDesign"][value="flat"]');
  click("#tessBlankButton");
  type("#tessWallHeight", 300);
  type("#tessRows", 1);
  await settle(1000);
  const grid = () => {
    const { job, blankHeight, plan } = wall.state();
    return [job.columns, job.rows, job.shrinkage_percent, blankHeight, plan.ok];
  };
  out.start = grid();
  type("#tessBarFiredLength", 96);
  await settle(1500);
  out.measured = grid();
  const file = await keep();
  out.opened = await openFile(file, "fitted.clayline");
  await settle(1500);
  out.saved = grid();
  // Opening a project does not rewrite an intentionally saved draft.
  await openFile(file, "draft.clayline", (project) => { project.settings.job.rows = 1; });
  await settle(1500);
  out.draft = grid();
  type("#tessShrinkage", 21);
  await settle(1500);
  out.edited = grid();
  wall.undo();
  await settle(1500);
  out.undone = grid();
"""
    )
    assert out["start"] == [2, 1, 0, 300, True]
    assert out["measured"] == [2, 2, 20, 300, True]
    assert out["opened"] == {"opened": True}
    assert out["saved"] == out["measured"]
    assert out["draft"] == [2, 1, 20, 300, False]
    assert out["edited"] == [2, 2, 21, 300, True]
    assert out["undone"] == out["draft"]


def test_an_opened_wall_says_the_shrinkage_it_was_made_for() -> None:
    """Open never writes the file's test bar into the studio's: a wall made
    for 10% opened after a bar measured 12% says both, and once Clay
    shrinkage is typed it says only the bar's (left for 13.1 by 13.3)."""

    out = _page(
        r"""
  click("#tessellationsModeButton");
  type("#tessWallWidth", 160);
  type("#tessColumns", 2);
  click('input[name="tessDesign"][value="flat"]');
  click("#tessBlankButton");
  await settle(1000);
  type("#tessRows", 1);
  await settle(1000);
  await until(ready, "the wall");
  const file = await keep();
  // The studio's test bar: 120 long, fired 105.6, so 12%.
  type("#tessBarFiredLength", 105.6);
  await settle(1000);
  const hint = () => words("#tessShrinkageHint");
  out.measured = { shrinkage: wall.state().job.shrinkage_percent, hint: hint() };
  out.opened = await openFile(file, "wall.clayline", (project) => {
    project.settings.job.shrinkage_percent = 10;
    project.settings.test_bar = { ...project.settings.test_bar, set: 10 };
  });
  await settle(1000);
  await until(ready, "the opened wall");
  const now = wall.state();
  out.made = { shrinkage: now.job.shrinkage_percent, hint: hint(), bar: now.bar.set };
  type("#tessShrinkage", 11);
  await settle(1000);
  out.typed = hint();
"""
    )
    assert out["measured"] == {"shrinkage": 12, "hint": "Set from your test bar: 12%."}
    assert out["opened"] == {"opened": True}
    assert out["made"] == {
        "shrinkage": 10,
        "hint": "This wall was made for 10%. Your last test bar measured 12%.",
        "bar": 12,
    }
    assert out["typed"] == "Your last test bar measured 12%."


def test_a_wall_file_refused_changes_nothing_and_says_why() -> None:
    """An unknown job key or wall setting, or a printer this Clayline doesn't
    have, says newer; a value it can't take or a relief it can't read says
    damaged. Each leaves the wall and Mesh Mode as they were. A file whose flow
    differs from Mesh Mode's opens, and says so."""

    out = _page(
        r"""
  click("#tessellationsModeButton");
  type("#tessWallWidth", 120);
  type("#tessColumns", 2);
  click('input[name="tessDesign"][value="flat"]');
  await choose("bump.obj", BUMP);
  type("#tessRows", 1);
  await settle(1000);
  await until(ready, "the wall");
  const file = await keep();
  const before = JSON.stringify({ wall: seen(), layer: $("#weaveLayerHeight").value });
  const cases = {
    jobKey: (project) => { project.settings.job.a_later_key = 1; },
    wallKey: (project) => { project.settings.a_later_setting = true; },
    printer: (project) => { project.settings.weave.slice.profile = "a-printer-from-later"; },
    value: (project) => { project.settings.job.columns = "two"; },
    relief: (project) => { project.sources[0].bytes = new TextEncoder().encode("not a model"); },
  };
  out.refused = {};
  for (const [name, change] of Object.entries(cases)) {
    const answer = await openFile(file, "bump.clayline", change);
    await settle(1000);
    out.refused[name] = {
      ...answer,
      same: JSON.stringify({ wall: seen(), layer: $("#weaveLayerHeight").value }) === before,
      line: words("#tessProjectStatus"),
    };
  }
  // A tile's own settings this Clayline can't lay, in a file whose Weaves
  // and Images are on, opened over a wall whose are off: refused all the same.
  toggle("#tessPattern", false);
  await settle(1000);
  const here = () => JSON.stringify({ wall: seen(), layer: $("#weaveLayerHeight").value });
  const plain = here();
  out.patternedHere = wall.state().patterned;
  out.tileOwn = await openFile(file, "bump.clayline", (project) => {
    project.settings.pattern_on = true;
    project.settings.job.tile_settings = { r01c01: { weaves: [{ a_later_setting: 1 }] } };
  });
  await settle(1000);
  out.tileOwn.same = here() === plain;
  // Refused after its relief was sent, twice more: the wall still plans,
  // though Clayline keeps only the last two reliefs it read.
  for (const again of [1, 2]) await openFile(file, "bump.clayline", cases.printer);
  type("#tessColumns", 3);
  await settle(1000);
  await until(ready, "the wall after two refusals");
  out.afterRefusals = wall.state().plan.facts.tiles;
  // Mesh Mode's own clay tuning, other than the file's, which Open leaves be.
  type("#weaveStartStyle", "pile");
  type("#weaveStartCharge", 700);
  toggle("#weaveKeepFlowing", false);
  toggle("#weaveIgnoreHollows", true);
  await settle(1000);
  const tuning = () => ({
    flow: $("#weaveFlow").value,
    start: $("#weaveStartStyle").value,
    charge: $("#weaveStartCharge").value,
    flowing: $("#weaveKeepFlowing").checked,
    hollows: $("#weaveIgnoreHollows").checked,
  });
  out.tuningBefore = tuning();
  // Mesh Mode's own layer height, other than the one the file brings.
  type("#weaveLayerHeight", 2);
  await settle(1000);
  out.layerBefore = $("#weaveLayerHeight").value;
  out.flow = await openFile(file, "bump.clayline", (project) => {
    project.settings.weave.export.flow_multiplier = 1.1;
  });
  await settle(1000);
  out.flowLine = words("#tessProjectStatus");
  out.tuningAfter = tuning();
  out.layerOpened = $("#weaveLayerHeight").value;
  // What the file put back in Mesh Mode is one of its Undo steps.
  click("#weaveModeButton");
  await settle(500);
  weaveMode.undo();
  await settle(1000);
  out.layerUndone = $("#weaveLayerHeight").value;
  // A relief chosen while a file that would be refused opens: the open says
  // nothing, and its line no longer says it opens.
  click("#tessellationsModeButton");
  await settle(500);
  const unreadable = await codec.read(Buffer.from(file, "base64"));
  cases.relief(unreadable);
  const overtaken = wall.openProject(unreadable, "bump.clayline").then(
    (opened) => ({ opened }),
    (error) => ({ refused: error.message }),
  );
  out.opening = words("#tessProjectStatus");
  await choose("bump.obj", BUMP);
  out.overtaken = await overtaken;
  await settle(1000);
  out.overtakenLine = words("#tessProjectStatus");
""",
        BUMP=_b64(bump_obj()),
    )
    refused = out["refused"]
    for name in ("jobKey", "wallKey", "printer"):
        assert refused[name]["refused"] == NEWER, name
        assert refused[name]["code"] == "newer-version", name
    for name in ("value", "relief"):
        assert refused[name]["refused"] == DAMAGED, name
        assert refused[name]["code"] == "not-a-project", name
    for name, answer in refused.items():
        assert answer["same"] is True, name
        assert answer["line"] == answer["refused"], name
    assert out["patternedHere"] is False
    assert out["tileOwn"] == {"refused": DAMAGED, "code": "not-a-project", "same": True}
    assert out["afterRefusals"] == 3
    assert out["flow"] == {"opened": True}
    assert out["flowLine"].endswith(
        " It was printed with flow 1.10 and the printer's own start charge."
    )
    # Flow, start charge, Start, Keep clay flowing and Ignore hollows are the
    # potter's, as Mesh Mode had them.
    assert out["tuningBefore"]["start"] == "pile" and out["tuningBefore"]["charge"] == "700"
    assert out["tuningAfter"] == out["tuningBefore"]
    # The printer and the pattern came back in one Mesh Mode Undo step.
    assert out["layerBefore"] == "2" and out["layerOpened"] == "1.5"
    assert out["layerUndone"] == "2"
    assert out["opening"] == "Opening bump.clayline…"
    assert out["overtaken"] == {"opened": False}
    assert out["overtakenLine"] == ""


def test_open_is_one_mesh_mode_undo_step_and_a_newer_open_takes_its_place() -> None:
    """Opened from Mesh Mode, a wall's Weaves and Images and its layer height
    are Mesh Mode's in one step: one Undo there brings back the pot's Weave,
    switched off at another Amplitude, and its own layer height, and Redo the
    wall's. An open that a newer one took the place of says nothing, even
    when its own file would have been refused."""

    out = _page(
        r"""
  click("#tessellationsModeButton");
  type("#tessWallWidth", 160);
  type("#tessColumns", 2);
  click('input[name="tessDesign"][value="flat"]');
  click("#tessBlankButton");
  await settle(1000);
  type("#tessRows", 1);
  await settle(1000);
  toggle("#tessPattern", true);
  await settle(1000);
  toggle("#weaveUseWeave", true);
  type("#weaveAmplitude", 2);
  await settle(1000);
  await until(ready, "the wall");
  const file = await keep();
  const mesh = () => ({
    weave: $("#weaveUseWeave").checked,
    amplitude: $("#weaveAmplitude").value,
    layer: $("#weaveLayerHeight").value,
  });
  out.saved = mesh();
  // Mesh Mode as a pot left it since: its Weave off at another Amplitude,
  // and another layer height.
  click("#weaveModeButton");
  await settle(500);
  type("#weaveAmplitude", 3);
  toggle("#weaveUseWeave", false);
  type("#weaveLayerHeight", 2);
  await settle(1000);
  out.pot = mesh();
  // Two opens at once: the first brings a printer from a later Clayline.
  const later = await codec.read(Buffer.from(file, "base64"));
  later.settings.weave.slice.profile = "a-printer-from-later";
  const same = await codec.read(Buffer.from(file, "base64"));
  const answer = (opening) => opening.then(
    (opened) => ({ opened }),
    (error) => ({ refused: error.message }),
  );
  const first = answer(wall.openProject(later, "later.clayline"));
  const second = answer(wall.openProject(same, "wall.clayline"));
  out.both = [await first, await second];
  await settle(1000);
  await until(ready, "the opened wall");
  out.mode = document.body.dataset.claylineMode;
  out.line = words("#tessProjectStatus");
  out.opened = mesh();
  click("#weaveModeButton");
  await settle(500);
  weaveMode.undo();
  await settle(1000);
  out.undone = mesh();
  weaveMode.redo();
  await settle(1000);
  out.redone = mesh();
"""
    )
    assert out["saved"]["weave"] is True and out["saved"]["amplitude"] == "2"
    assert out["pot"] == {"weave": False, "amplitude": "3", "layer": "2"}
    assert out["both"] == [{"opened": False}, {"opened": True}]
    assert out["mode"] == "tessellations"
    assert out["line"].startswith("Opened wall.clayline.")
    assert out["opened"] == out["saved"]
    assert out["undone"] == out["pot"]
    assert out["redone"] == out["saved"]


def test_a_wall_saved_while_its_numbers_stop_it_opens_as_it_was() -> None:
    """Save project keeps a wall whatever its numbers: one with no tile
    across opens again as that wall, with the same reason beside it, never as
    a damaged file."""

    out = _page(
        r"""
  click("#tessellationsModeButton");
  type("#tessWallWidth", 160);
  type("#tessColumns", 2);
  click('input[name="tessDesign"][value="flat"]');
  click("#tessBlankButton");
  await settle(1000);
  type("#tessRows", 1);
  await settle(1000);
  await until(ready, "the wall");
  type("#tessColumns", 0);
  await settle(1500);
  const stopped = () => {
    const now = wall.state();
    return { columns: now.job.columns, ok: now.plan.ok, problems: now.plan.problems };
  };
  out.saved = stopped();
  const file = await keep();
  type("#tessColumns", 3);
  await settle(1000);
  await until(ready, "a wall that can be made");
  out.opened = await openFile(file, "wall.clayline");
  await settle(1500);
  out.reopened = stopped();
  out.line = words("#tessProjectStatus");
"""
    )
    assert out["saved"]["columns"] == 0 and out["saved"]["ok"] is False
    assert out["saved"]["problems"]
    assert out["opened"] == {"opened": True}
    assert out["reopened"] == out["saved"]
    assert out["line"].startswith("Opened wall.clayline.")


def test_a_wall_kept_with_a_slip_of_the_key_opens_again_as_it_was() -> None:
    """Whatever the page holds, Save project keeps and Open project gives
    back: a test bar's size typed below nothing, a blank wall's height typed
    as no wall can be, and reliefs whose file names start with a space or
    hold a backslash. None of them is called damaged."""

    out = _page(
        r"""
  click("#tessellationsModeButton");
  type("#tessWallWidth", 160);
  type("#tessColumns", 2);
  click('input[name="tessDesign"][value="flat"]');
  click("#tessBlankButton");
  await settle(1000);
  type("#tessRows", 1);
  await settle(1000);
  await until(ready, "the wall");
  const again = async (name) => {
    const before = JSON.stringify({ wall: seen(), bar: wall.state().bar });
    const file = await keep();
    const answer = await openFile(file, name);
    await settle(1500);
    return { ...answer, same: JSON.stringify({ wall: seen(), bar: wall.state().bar }) === before };
  };
  // A slip of the key in the test bar's boxes.
  type("#tessBarPrintedLength", -1);
  type("#tessBarFiredLength", -5);
  await settle(1000);
  out.bar = { ...(await again("bar.clayline")), fired: wall.state().bar.fired };
  type("#tessBarPrintedLength", "");
  type("#tessBarFiredLength", "");
  await settle(1000);
  // A blank wall's height no wall can be: it opens with its reason.
  type("#tessWallHeight", 0);
  await settle(1500);
  out.height = { ...(await again("height.clayline")), problems: wall.state().plan.problems };
  // A relief whose file name starts with a space.
  await choose(" bump.obj", BUMP);
  type("#tessRows", 1);
  await settle(1000);
  await until(ready, "the relief");
  out.spaced = await again("spaced.clayline");
  out.relief = wall.state().relief.name;
  // A relief whose file name holds a backslash, as a Mac file name may.
  await choose("old\\new bump.obj", BUMP);
  type("#tessRows", 1);
  await settle(1000);
  await until(ready, "the relief named with a backslash");
  out.slashed = { ...(await again("slashed.clayline")), relief: wall.state().relief.name };
""",
        BUMP=_b64(bump_obj()),
    )
    assert out["bar"] == {"opened": True, "same": True, "fired": [-5, None]}
    assert out["height"]["opened"] is True and out["height"]["same"] is True
    assert out["height"]["problems"] == ["Height must be between 20 and 100,000 mm."]
    assert out["spaced"] == {"opened": True, "same": True}
    assert out["relief"] == "bump"
    assert out["slashed"] == {"opened": True, "same": True, "relief": "old\\new bump"}


def test_a_wall_file_that_cant_go_in_the_folder_says_why(tmp_path: Path) -> None:
    """Save all tiles goes on without the wall file when it can't be made or
    can't be written, and the wall's project line says which: Save project
    keeps the wall only when a file can be made of it."""

    out = _page(
        r"""
  click("#tessellationsModeButton");
  type("#tessWallWidth", 160);
  type("#tessColumns", 2);
  click('input[name="tessDesign"][value="flat"]');
  click("#tessBlankButton");
  await settle(1000);
  type("#tessRows", 1);
  toggle("#tessPrintFiles", false);
  await settle(1000);
  await until(ready, "the wall");
  // The wall file can't be made.
  const real = window.ClaylineProjectFile;
  window.ClaylineProjectFile = { ...real, write: async () => { throw new Error("no file"); } };
  await saveInto(UNMADE);
  out.unmade = words("#tessProjectStatus");
  window.ClaylineProjectFile = real;
  // It is made, but the folder doesn't take it.
  const realFetch = window.fetch;
  window.fetch = (url, init) => (String(url).endsWith("/wall-file")
    ? realFetch(url, { ...init, headers: { "Content-Type": "text/plain" } })
    : realFetch(url, init));
  await saveInto(UNWRITTEN);
  out.unwritten = words("#tessProjectStatus");
  window.fetch = realFetch;
""",
        UNMADE=str(tmp_path / "unmade"),
        UNWRITTEN=str(tmp_path / "unwritten"),
    )
    assert out["unmade"] == "Clayline couldn't make a project file from this wall."
    assert out["unwritten"] == (
        "The wall's project file couldn't go in the folder with its tiles. Save project keeps it."
    )
    for name in ("unmade", "unwritten"):
        folder = _only_folder(tmp_path / name)
        assert not list(folder.glob("*.clayline")), name
        (sheet,) = folder.glob("*.html")
        assert "To make a tile again" not in sheet.read_text(encoding="utf-8"), name


def test_a_saved_wall_dropped_or_chosen_goes_to_the_one_open() -> None:
    out = _page(
        r"""
  const asked = [];
  window.claylineProjectFiles = {
    open: (file, name) => { asked.push(["open", name]); return Promise.resolve(false); },
    chooser: () => { asked.push(["chooser"]); },
    appVersion: () => null,
  };
  click("#tessellationsModeButton");
  const drop = new Event("drop", { bubbles: true });
  drop.dataTransfer = { files: [new File([new Uint8Array([80, 75])], "swallows.clayline")] };
  $("#tessDropZone").dispatchEvent(drop);
  click("#tessOpenProjectButton");
  click("#tessEmptyOpenProjectButton");
  await settle(0);
  out.asked = asked;
  const keeper = $("#tessSaveProjectButton");
  out.save = [keeper.disabled, keeper.getAttribute("title")];
  out.drop = words("#tessDropZone small");
"""
    )
    assert out["asked"] == [["open", "swallows.clayline"], ["chooser"], ["chooser"]]
    assert out["save"] == [True, "Load a relief or start a blank one first."]
    assert out["drop"] == "a 3D model · a picture, as an Image · or a saved wall"


def test_save_all_tiles_writes_the_wall_file_beside_the_tiles_once(tmp_path: Path) -> None:
    """The page sends the wall file once the save's folder is made: it is
    written there once, under the plan's name, and the sheet says so. A save
    that didn't ask for one, a second copy and a page from elsewhere are
    refused; a page from elsewhere doesn't stop the save waiting for the
    page's own, and a file that can't come lets the sheet go on without it."""

    client = TestClient(create_app())
    relief = loaded(client)
    body = {"relief_id": relief["relief_id"], "job": JOB, "file_type": "obj"}
    kept = b"PK a wall file, as the page writes it"

    def started(folder: str, **more: Any) -> str:
        answer = client.post(EXPORT, json={**body, "folder": str(tmp_path / folder), **more})
        assert answer.status_code == 200, answer.text
        return answer.json()["export_id"]

    def wall_file(export_id: str, content: bytes, **headers: str) -> Any:
        return client.post(
            f"{EXPORT}/{export_id}/wall-file", content=content, headers={**RAW, **headers}
        )

    def sheet(status: dict[str, Any]) -> str:
        (page,) = Path(status["folder"]).glob("*.html")
        return page.read_text(encoding="utf-8")

    asked = started("asked", wall_file=True)
    assert wall_file(asked, kept, **ELSEWHERE).status_code == 403
    written = wall_file(asked, kept)
    assert written.status_code == 200, written.text
    name = written.json()["written"]
    assert name.endswith(".clayline")
    assert wall_file(asked, kept).status_code == 404
    status = follow(client, asked)
    assert status["state"] == "finished"
    assert (Path(status["folder"]) / name).read_bytes() == kept
    assert f" To make a tile again, open <b>{name}</b> in Clayline." in sheet(status)

    # Not asked for: refused, and the sheet is as it always was.
    plain = started("plain")
    assert wall_file(plain, kept).status_code == 404
    status = follow(client, plain)
    assert not list(Path(status["folder"]).glob("*.clayline"))
    assert "To make a tile again" not in sheet(status)

    # The page couldn't make it: the save finishes without it.
    missing = started("missing", wall_file=True)
    assert wall_file(missing, b"").status_code == 422
    status = follow(client, missing)
    assert status["state"] == "finished"
    assert not list(Path(status["folder"]).glob("*.clayline"))
    assert "To make a tile again" not in sheet(status)
