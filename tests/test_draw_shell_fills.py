"""The shell's fill wiring, run headless.

``draw.js`` is the one file that hands the pointer, the canvas and the readout
the numbers a fill is measured with, and the one that writes the readout.  Its
other tests read its source; these run it — the real ``draw.js`` over the real
core, canvas and gesture modules, in node, on a stand-in page that has every
element the shell asks for and draws nothing.

* Without a fill, the readout says exactly what it said before fills existed:
  the rows below were recorded from the ``draw.js`` this branch started from
  (92becaf), on the same drawings, through this same harness.
* With one, every part of the surface measures it with ONE set of numbers —
  the rail's own, zeros included, in the page's own millimetres.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "clayline" / "webui" / "static"
EXAMPLES = ROOT / "examples"

# A page with every element: any selector the shell asks for is answered with
# an element that remembers what it was told, so the shell runs its real paths.
PRELUDE = """
globalThis.window = globalThis;
const frames = [];
globalThis.requestAnimationFrame = (fn) => { frames.push(fn); return frames.length; };
globalThis.cancelAnimationFrame = () => {};
function flush() {
  for (let round = 0; round < 8 && frames.length; round++) for (const fn of frames.splice(0)) fn(0);
}
globalThis.devicePixelRatio = 1;
globalThis.getComputedStyle = () => ({ getPropertyValue: () => "" });
globalThis.ResizeObserver = class { observe() {} disconnect() {} };
globalThis.MutationObserver = class { observe() {} disconnect() {} };
globalThis.Path2D = class { moveTo() {} lineTo() {} closePath() {} arc() {} addPath() {} };
const ctx = new Proxy({}, {
  get: (t, k) => (k in t ? t[k] : () => ({ width: 10 })),
  set: (t, k, v) => { t[k] = v; return true; },
});
const windowListeners = new Map();
globalThis.addEventListener = (type, fn) => {
  if (!windowListeners.has(type)) windowListeners.set(type, []);
  windowListeners.get(type).push(fn);
};
globalThis.removeEventListener = () => {};

class FakeElement {
  constructor(id, tag = "div") {
    this.id = id;
    this.tagName = tag.toUpperCase();
    this.value = "";
    this.defaultValue = "";
    this.checked = false;
    this.disabled = false;
    this.hidden = false;
    this.title = "";
    this.textContent = "";
    this.className = "";
    this.dataset = {};
    this.style = {};
    this.children = [];
    this.attrs = new Map();
    this.listeners = new Map();
    this.width = 0;
    this.height = 0;
    this.offsetWidth = 0;
    this.offsetHeight = 0;
    this.scrollLeft = 0;
    this.scrollWidth = 0;
    this.parentElement = null;
    const classes = new Set();
    this.classList = {
      toggle: (name, on) => {
        const want = on === undefined ? !classes.has(name) : Boolean(on);
        if (want) classes.add(name); else classes.delete(name);
        return want;
      },
      add: (...names) => names.forEach((name) => classes.add(name)),
      remove: (...names) => names.forEach((name) => classes.delete(name)),
      contains: (name) => classes.has(name),
    };
  }
  get ownerDocument() { return document; }
  setAttribute(key, value) { this.attrs.set(key, String(value)); }
  getAttribute(key) { return this.attrs.has(key) ? this.attrs.get(key) : null; }
  removeAttribute(key) { this.attrs.delete(key); }
  hasAttribute(key) { return this.attrs.has(key); }
  addEventListener(type, fn) {
    if (!this.listeners.has(type)) this.listeners.set(type, []);
    this.listeners.get(type).push(fn);
  }
  removeEventListener() {}
  dispatchEvent(event) {
    for (const fn of this.listeners.get(event.type) || []) fn(event);
    return true;
  }
  getBoundingClientRect() {
    return { left: 0, top: 0, width: 900, height: 700, right: 900, bottom: 700 };
  }
  replaceChildren(...children) { this.children = children; }
  append(...children) { this.children.push(...children); }
  appendChild(child) { this.children.push(child); return child; }
  remove() {}
  closest() { return null; }
  contains() { return false; }
  matches() { return false; }
  focus() {}
  blur() {}
  click() {}
  querySelector() { return null; }
  querySelectorAll() { return []; }
  getContext() { return ctx; }
  setPointerCapture() {}
  releasePointerCapture() {}
}
globalThis.Element = FakeElement;
const elements = new Map();
const el = (selector) => {
  if (!elements.has(selector)) elements.set(selector, new FakeElement(selector));
  return elements.get(selector);
};
globalThis.document = {
  defaultView: globalThis,
  querySelector: (selector) => el(selector),
  querySelectorAll: () => [],
  createElement: (tag) => new FakeElement("", tag),
  addEventListener() {},
  removeEventListener() {},
  body: new FakeElement("body", "body"),
  documentElement: new FakeElement("html", "html"),
  activeElement: null,
};

// The rail as shipped: Follow curves within 0.1, Join ends within 0.25, a 20%
// side-by-side join, a 5 mm nozzle and coil, kiss on.
const RAIL = { "#flattenTol": "0.1", "#weldTol": "0.25", "#overlap": "20", "#nozzle": "5",
  "#drawSides": "6", "#drawCopies": "6", "#drawCornerRadius": "" };
for (const [selector, value] of Object.entries(RAIL)) el(selector).value = value;
el("#kiss").checked = true;
globalThis.claylineUnits = { toMm: (v) => v, fromMm: (v) => v, label: () => "mm",
  fmt: v => v.toFixed(1) + " mm", fmtBare: (v, digits = 1) => v.toFixed(digits) };

const files = [];
globalThis.claylineDrawHost = {
  files: () => files,
  profile: () => ({ work_bounds: { min_x: 0, max_x: 381, min_y: 0, max_y: 381 } }),
  effectiveBeadWidth: () => 5,
  beginGesture() {}, endGesture() {}, markDirty() {}, selectFile() {}, holdLayoutCheck() {},
  invalidateMeasurement() {}, renderPages() {}, removeFile() {}, restoreStage() {},
  addFile(file) { files.push(file); }, lastPlanHit: () => null, selectedFile: () => 0,
};

require(__CORE__);
require(__CANVAS__);
require(__INPUT__);
// Listen in on what the shell hands the canvas and the gesture machine.
const scenes = [];
const handed = {};
const realView = window.ClaylineDrawCanvas.createCanvasView;
window.ClaylineDrawCanvas = { ...window.ClaylineDrawCanvas, createCanvasView(...args) {
  const view = realView(...args);
  const setScene = view.setScene;
  view.setScene = (scene) => { scenes.push(scene); setScene(scene); };
  return view;
} };
const realInput = window.ClaylineDrawInput.createInput;
window.ClaylineDrawInput = { ...window.ClaylineDrawInput, createInput(options) {
  handed.settings = options.settings;
  return realInput(options);
} };
require(__SHELL__);

const readout = () => el("#drawReadoutRows").children.map((row) => [
  row.children[0].textContent, row.children[1].textContent, row.title, row.className,
]);
function open(svg, extra = {}) {
  files.length = 0;
  files.push({ name: "a.svg", svg, nudgeX: 0, nudgeY: 0, rotation: 0, sizeMm: null, ...extra });
  window.claylineDraw.close();
  window.claylineDraw.openFile(0);
  flush();
  return readout();
}
"""


def _run(script: str, static: Path = STATIC) -> object:
    prelude = (
        PRELUDE.replace("__CORE__", json.dumps(str(static / "draw-core.js")))
        .replace("__CANVAS__", json.dumps(str(static / "draw-canvas.js")))
        .replace("__INPUT__", json.dumps(str(static / "draw-input.js")))
        .replace("__SHELL__", json.dumps(str(static / "draw.js")))
    )
    done = subprocess.run(
        ["node", "-e", prelude + script + "\nprocess.exit(0);"],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr.strip().splitlines()[:12]
    return json.loads(done.stdout)


# Drawings the readout is pinned on: a drawn page with every shape the tools
# lay, and gallery files with circles, cubic paths and long polylines.
BASELINE_FILES = (
    "gallery/rings-grid.svg",
    "gallery/petal-flower.svg",
    "clayline-tiles/asanoha-star.svg",
)

DRAWN = (
    '<svg data-clayline-origin="drawn" xmlns="http://www.w3.org/2000/svg" width="381mm" '
    'height="381mm" viewBox="0 0 381 381"\n     fill="none" stroke="#000" stroke-width="5" '
    'stroke-linecap="round">\n'
    '  <path d="M 80 311 A 20 20 0 0 0 60 291 A 20 20 0 0 0 40 311 A 20 20 0 0 0 60 331 '
    'A 20 20 0 0 0 80 311 Z" data-clayline-shape="ring"/>\n'
    '  <path d="M 120.25 341 L 180 341 L 180 285.875 L 120.25 285.875 Z" '
    'data-clayline-shape="box"/>\n'
    '  <path d="M 30 81 A 48.798 48.798 0 0 0 90 50.5 A 94.106 94.106 0 0 1 150 91"/>\n'
    '  <path d="M 200 200 L 260 200 L 230 150 L 230 230"/>\n'
    "</svg>"
)

# What the readout said for each drawing before fills existed: recorded from
# draw.js, draw-core.js, draw-canvas.js and draw-input.js at 92becaf, through
# this harness.  Label and value per row, then a digest of every row in full
# (label, value, tooltip, warning class).
BASELINE_ROWS = {
    "drawn": [["Strokes", "4"], ["Travels", "3"], ["Lines drawn", "4"], ["Sharp corners", "2"]],
    "gallery/rings-grid.svg": [
        ["Strokes", "1"],
        ["Travels", "0"],
        ["Lines drawn", "21"],
        ["Curves too tight", "4"],
        ["Sharp corners", "8"],
    ],
    "gallery/petal-flower.svg": [
        ["Strokes", "2"],
        ["Travels", "1"],
        ["Lines drawn", "45"],
        ["Curves too tight", "48"],
        ["Sharp corners", "8"],
    ],
    "clayline-tiles/asanoha-star.svg": [["Strokes", "7"], ["Travels", "6"], ["Lines drawn", "8"]],
}
BASELINE_DIGEST = "cc40832eb6d5a3270205e989139cb35fa744cbc87e7b7da122f6e3ba5b86522e"


def _readouts(static: Path = STATIC) -> dict[str, list[list[str]]]:
    sources = {name: (EXAMPLES / name).read_text(encoding="utf-8") for name in BASELINE_FILES}
    return _run(
        f"""
        const sources = {json.dumps({"drawn": DRAWN, **sources})};
        const out = {{}};
        for (const [name, svg] of Object.entries(sources)) out[name] = open(svg);
        console.log(JSON.stringify(out));
        """,
        static,
    )


def test_without_a_fill_the_readout_is_the_one_it_always_was() -> None:
    rows = _readouts()
    assert {name: [row[:2] for row in found] for name, found in rows.items()} == BASELINE_ROWS
    digest = hashlib.sha256(json.dumps(rows, sort_keys=True).encode("utf-8")).hexdigest()
    assert digest == BASELINE_DIGEST


def test_illustrator_import_keeps_its_lines_through_a_single_tap_done_and_a_real_edit() -> None:
    # Illustrator puts the line colour in a stylesheet inside defs. A stray tap
    # starts a line, but leaving discards that point without rewriting the import.
    result = _run(
        """
        const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 120">
          <defs><style>
            .st0 {
              fill: none;
              stroke: #000;
              stroke-linejoin: round;
              stroke-width: .70866px;
            }
          </style></defs>
          <path class="st0" d="M20 20l60 0 0 60-60 0Z"/>
        </svg>`;
        const canvas = el("#drawCanvas");
        const tap = (x, y) => {
          for (const type of ["pointerdown", "pointerup"]) canvas.dispatchEvent({
            type, currentTarget: canvas, clientX: x, clientY: y, button: 0,
            pointerId: 1, pointerType: "mouse", preventDefault() {},
          });
          flush();
        };
        const leave = () => { claylineDraw.close(); flush(); };
        let writes = 0;
        let inGesture = false;
        claylineDrawHost.beginGesture = () => { inGesture = true; };
        claylineDrawHost.endGesture = () => { inGesture = false; };
        claylineDrawHost.markDirty = claylineDrawHost.invalidateMeasurement = () => writes++;
        const rows = open(svg, {
          nudgeX: 7, nudgeY: -3, copies: 10, sizeMm: 60, sourceLongestMm: 60, sizePinned: true,
        });
        const before = JSON.stringify(files[0]);
        const original = scenes.at(-1)?.doc?.strokes[0];
        const geometry = (stroke) => JSON.stringify([stroke.pts, stroke.closed]);
        const outline = original && geometry(original);
        tap(620, 330);
        leave();
        const untouched = {same: JSON.stringify(files[0]) === before, writes, inGesture};

        claylineDraw.openFile(0);
        // Add a line inside the existing outline, then read the committed SVG afresh.
        tap(440, 340);
        tap(480, 365);
        leave();
        claylineDraw.openFile(0);
        flush();
        const {strokes, width, height} = scenes.at(-1).doc;
        console.log(JSON.stringify({
          first: rows[0].slice(0, 2), untouched,
          frame: [width, height],
          reopened: strokes.length, kept: strokes.some((s) => geometry(s) === outline),
          edited: files[0].svg !== svg && writes > 0,
        }));
        """
    )
    assert result == {
        "first": ["Strokes", "1"],
        "untouched": {"same": True, "writes": 0, "inGesture": False},
        "frame": [100, 120],
        "reopened": 2,
        "kept": True,
        "edited": True,
    }


def test_oversized_import_resizes_the_whole_pass_without_rewriting_the_svg() -> None:
    result = _run(
        """
        const svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 400">'
          + '<path d="M0 0H400V400H0Z M100 100H200V200Z" stroke="black" fill="none"/></svg>';
        const canvas = el("#drawCanvas");
        Object.assign(claylineUnits, {label: () => "mm", fmt: String, fmtBare: String});
        let writes = 0;
        Object.assign(claylineDrawHost, {
          measurePass() { throw new Error("already measured"); },
          fitSize: () => 360,
          placePass(file, {sizeMm, nudgeX, nudgeY}) {
            writes++;
            Object.assign(file, {sizeMm, nudgeX, nudgeY, sizePinned: true});
            claylineDraw.noteFilesChanged();
          },
        });
        open(svg, {measurementStatus: "ready", copies: 10, sizeMm: 400,
          sourceWmm: 400, sourceHmm: 400, sourceLongestMm: 400});
        const pointer = (type, x, y) => {
          canvas.dispatchEvent({type, clientX:x, clientY:y, currentTarget:canvas,
            pointerId: 4, button: 0, preventDefault() {}});
          flush();
        };
        // 900 by 700 viewport, 34 px padding. The full 400 mm frame is visible.
        pointer("pointerdown", 766, 34);
        pointer("pointermove", 608, 192);
        const preview = [writes, files[0].sizeMm, el("#drawSizeWidth").value];
        pointer("pointercancel", 608, 192);
        const cancelled = [writes, el("#drawSizeWidth").value];
        pointer("pointerdown", 766, 34);
        pointer("pointermove", 608, 192);
        pointer("pointerup", 608, 192);
        const dragged = [writes, files[0].sizeMm, files[0].nudgeX, files[0].nudgeY];
        pointer("pointerdown", 450, 350);
        pointer("pointermove", 481.6, 334.2);
        pointer("pointerup", 481.6, 334.2);
        const moved = [writes, files[0].sizeMm, files[0].nudgeX, files[0].nudgeY];
        el("#drawFitButton").dispatchEvent({type:"click"});
        flush();
        const f = files[0];
        console.log(JSON.stringify({preview, cancelled, dragged, moved,
          fit:[writes, f.sizeMm, f.nudgeX, f.nudgeY, f.svg === svg, f.copies]}));
        """
    )
    assert result == {
        "preview": [0, 400, "200"],
        "cancelled": [0, "400"],
        "dragged": [1, 200, 0, 0],
        "moved": [2, 200, 20, 10],
        "fit": [3, 360, 0, 0, True, 10],
    }


def test_rotated_placement_registers_repeated_passes_on_the_svg_page() -> None:
    result = _run(
        """
        const svg = '<svg width="100mm" height="100mm" viewBox="0 0 100 100">'
          + '<path d="M10 10H50V30H10Z" stroke="black" fill="none"/></svg>';
        claylineDrawHost.sharedFrame = () => files[0].copies > 1;
        open(svg, {sizeMm:80, sourceLongestMm:40, rotation:90, copies:1});
        const center = () => {
          const at = handed.settings().placement;
          const p = ClaylineDrawCanvas.pagePoint(at, {x:30, y:80});
          return [p.x, p.y].map(v => Number(v.toFixed(4)));
        };
        const single = center();
        files[0].copies = 2;
        claylineDraw.noteFilesChanged();
        const stack = center();
        files[0].copies = 1;
        claylineDraw.noteFilesChanged();
        console.log(JSON.stringify([single, stack, center()]));
        """
    )
    assert result == [[190.5, 190.5], [130.5, 150.5], [190.5, 190.5]]


def test_checked_paths_replace_local_estimates_only_for_a_current_measurement() -> None:
    result = _run(
        """
        let counts = null;
        claylineDrawHost.pathCounts = () => counts;
        open('<svg viewBox="0 0 40 40"><path d="M0 0H40" stroke="black"/></svg>');
        const stats = () => [readout()[0][1], readout()[1][1], el("#drawCountNote").hidden];
        const estimate = stats();
        counts = {strokes: 4, travels: 3};
        claylineDraw.noteFilesChanged();
        const measured = stats();
        counts = null;
        claylineDraw.noteFilesChanged();
        console.log(JSON.stringify([estimate, measured, stats()]));
        """
    )
    assert result == [["1", "0", False], ["4", "3", True], ["1", "0", False]]


def test_done_puts_tools_away_without_closing_editing_or_slicing_the_drawing() -> None:
    result = _run(
        """
        const svg = '<svg viewBox="0 0 100 100">'
          + '<path d="M0 0H100V100H0Z" stroke="black" fill="none"/></svg>';
        let held = false, writes = 0;
        Object.assign(claylineDrawHost, {
          holdLayoutCheck(on) { held = on; },
          measurePass() { throw new Error("already measured"); },
          review: () => ({passes: 1, fit: true}),
          fitSize: () => 360,
          markDirty() { writes++; },
          placePass() { writes++; },
        });
        open(svg, {measurementStatus: "ready", sizeMm:100, sourceWmm:100,
          sourceHmm:100, sourceLongestMm:100});
        const place = !el("#drawSizeControls").hidden;
        el("#drawDoneButton").dispatchEvent({type:"click"});
        flush();
        const canvas = el("#drawCanvas");
        for (const key of ["Escape", "v", "r", "f"]) {
          for (const fn of windowListeners.get("keydown")) {
            fn({key, target:canvas, preventDefault() {}});
          }
        }
        for (const [type,x] of [["pointerdown",450],["pointermove",480],["pointerup",490]]) {
          canvas.dispatchEvent({type, clientX:x, clientY:350, currentTarget:canvas,
            pointerId: 1, button: 0, preventDefault() {}});
          flush();
        }
        const finished = !el("#drawView").hidden && !el("#drawReview").hidden
          && el("#drawSizeControls").hidden && el("#drawToolSwitch").hidden
          && el("#drawDoneButton").hidden && el("#drawExitButton").hidden
          && !el("#drawResumeButton").hidden && el("#drawShortcuts").hidden
          && el("#drawReviewFit").textContent.includes("Slice job");
        el("#drawResumeButton").dispatchEvent({type:"click"});
        const resumed = !el("#drawSizeControls").hidden && !el("#drawToolSwitch").hidden
          && !el("#drawDoneButton").hidden && el("#drawResumeButton").hidden;
        el("#drawDoneButton").dispatchEvent({type:"click"});
        el("#drawReviewPlace").dispatchEvent({type:"click"});
        console.log(JSON.stringify({place, finished, resumed, held, writes,
          adjust: !el("#drawSizeControls").hidden, unchanged: files[0].svg === svg}));
        """
    )
    assert result == {
        "place": True,
        "finished": True,
        "resumed": True,
        "adjust": True,
        "held": False,
        "writes": 0,
        "unchanged": True,
    }


def test_transform_a_pinned_import_keeps_other_shapes_at_print_size_and_resumes() -> None:
    result = _run(
        """
        const svg = '<svg width="120mm" height="60mm" viewBox="0 0 120 60" stroke="#000">'
          + '<path d="M0 0H65V20H42V60H0Z"/><path d="M90 30H120V60H90Z"/></svg>';
        let writes = 0, held = false;
        Object.assign(claylineDrawHost, {
          holdLayoutCheck(on) { held = on; },
          shapeVersion: f => f.svg,
          maxDrawingMm: 10000,
          invalidateMeasurement(f) { f.sourceLongestMm = null; f.measurementStatus = "pending"; },
          measurePass() {},
          review: () => ({passes: 1, fit: true}),
          fitSize: () => 360,
          markDirty() { writes++; },
        });
        open(svg, {historyId: 3, measurementStatus: "ready", sizeMm:240, sizePinned:true,
          sourceWmm:120, sourceHmm:60, sourceLongestMm:120});
        const previous = {...files[0]};
        const bed = el("#drawCanvas");
        for (const fn of windowListeners.get("keydown")) {
          fn({key:"v", target:bed, preventDefault() {}});
        }
        for (const type of ["pointerdown","pointerup"]) {
          bed.dispatchEvent({type, clientX:450 - 55*632/381, clientY:350, currentTarget:bed,
            pointerId: 1, button: 0, preventDefault() {}});
          flush();
        }
        const sizes = () => [el("#drawMoveWidth").value, el("#drawMoveHeight").value];
        const chosen = sizes();
        const height = el("#drawMoveHeight");
        height.dispatchEvent({type:"focus"});
        const invalid = ["", "0", "-12", "1e-10", "1e12"].every(value => {
          height.value = value;
          height.dispatchEvent({type:"change"});
          return !el("#drawTransformError").hidden && height.value === "120" && !writes;
        });
        height.value = "290";
        height.dispatchEvent({type:"change"});
        flush();
        const changed = {...files[0]};
        const doc = ClaylineDrawCore.fromSVG(changed.svg);
        const boxes = doc.strokes.map(s => ClaylineDrawCore.strokeFrame(s));
        const bounds = boxes.map(b => [b.minX, b.minY, b.maxX, b.maxY]);
        const preview = claylineDraw.visibleSVG(files[0]);
        const copy = ClaylineDrawCore.fromSVG(preview);
        const page = [doc.width, doc.height, copy.width, copy.height];
        const visible = copy.strokes.every(stroke => stroke.pts.every(p =>
          p.x > 0 && p.x < copy.width && p.y > 0 && p.y < copy.height));
        const printed = copy.strokes.map(s => ClaylineDrawCore.strokeFrame(s))
          .map(b => [b.maxX-b.minX, b.maxY-b.minY].map(v=>Number(v.toFixed(6))));
        let blob, downloaded;
        URL.createObjectURL = content => { blob = content; return "blob:svg"; };
        globalThis.Blob = class {
          constructor([svg], {type}) { Object.assign(this, {svg, type}); }
        };
        FakeElement.prototype.click = function() { downloaded = this; };
        window.webkit = {messageHandlers:{
          claylineSaveSVG:{postMessage(){ throw Error("write back"); }},
        }};
        claylineDraw.saveSVG(0);
        const exported = downloaded.download === "a-copy.svg" && downloaded.href === "blob:svg"
          && blob.type === "image/svg+xml" && blob.svg === preview && files[0].svg === changed.svg;
        const click = id => { el(id).dispatchEvent({type:"click"}); flush(); };
        click("#drawDoneButton");
        const finished = !held && el("#drawTransform").hidden && el("#drawToolSwitch").hidden;
        click("#drawResumeButton");
        const resumed = held && !el("#drawTransform").hidden && !el("#drawTransform").disabled;
        const after = sizes();
        const restore = file => {
          files[0] = {...file};
          claylineDraw.noteFilesChanged();
          flush();
          return sizes();
        };
        console.log(JSON.stringify({chosen, after, writes, finished, resumed, bounds, invalid,
          page, visible, printed, exported,
          placement:[changed.sizeMm, changed.sizePinned, changed.nudgeX, changed.nudgeY],
          undo:restore(previous), redo:restore(changed)}));
        """
    )
    assert result == {
        "chosen": ["130", "120"],
        "after": ["130", "290"],
        "writes": 1,
        "finished": True,
        "resumed": True,
        "invalid": True,
        "page": [240, 120, 252, 302],
        "visible": True,
        "printed": [[130, 290], [60, 60]],
        "exported": True,
        "bounds": [[0, -85, 130, 205], [180, 0, 240, 60]],
        "placement": [None, False, 0, 0],
        "undo": ["130", "120"],
        "redo": ["130", "290"],
    }


def test_group_move_rebases_pinned_art_and_fills_as_one_edit_across_history_and_done() -> None:
    result = _run(
        """
        const svg = '<svg width="120mm" height="60mm" viewBox="0 0 120 60" stroke="#000"'
          + ' data-clayline-fill="rows 15 15;concentric 60 15;rows 105 45">'
          + '<path d="M0 0H30V30H0Z"/><path d="M45 0H75V30H45Z"/>'
          + '<path d="M90 30H120V60H90Z"/></svg>';
        let writes = 0;
        Object.assign(claylineDrawHost, {
          shapeVersion: f => f.svg,
          invalidateMeasurement(f) { f.sourceLongestMm = null; f.measurementStatus = "pending"; },
          measurePass() {},
          review: () => ({passes:1,fit:true}),
          fitSize: () => 360,
          markDirty() { writes++; },
        });
        open(svg,{historyId:4, measurementStatus:"ready", sizeMm:240, sizePinned:true,
          sourceWmm:120,sourceHmm:60,sourceLongestMm:120});
        const original = {...files[0]};
        const bed = el("#drawCanvas");
        const click = id => { el(id).dispatchEvent({type:"click"}); flush(); };
        const selection = () => [el("#drawSelectionCount").textContent,
          el("#drawMoveWidth").value,el("#drawMoveHeight").value,
          el("#drawSelectAll").disabled,el("#drawDeselect").disabled];
        for (const fn of windowListeners.get("keydown")) {
          fn({key:"v",target:bed,preventDefault() {}});
        }
        const drag = (x,y,X,Y) => {
          for (const type of ["pointerdown","pointermove","pointerup"]) {
            bed.dispatchEvent({type, currentTarget:bed, pointerId:1, button:0, preventDefault(){},
              clientX:type==="pointerdown"?x:X, clientY:type==="pointerdown"?y:Y});
            flush();
          }
        };
        click("#drawSelectAll");
        const all = selection();
        click("#drawDeselect");
        const none = selection();
        drag(230,220,518,370);
        const pair = selection();
        drag(300,295,300+15*632/381,295-10*632/381);
        const edited = {...files[0]};
        const doc = ClaylineDrawCore.fromSVG(edited.svg);
        const centres = doc.strokes.map(s => ClaylineDrawCore.strokeFrame(s).center);
        const fills = doc.fills.map(f => [f.pattern,doc.strokes.indexOf(
          ClaylineDrawCore.areaAt(doc,f).area.strokes[0])]);
        click("#drawDoneButton");
        const parked = el("#drawSelectionActions").hidden;
        click("#drawResumeButton");
        const resumed = selection();
        const restore = file => {
          files[0]={...file};
          claylineDraw.noteFilesChanged();
          flush();
          return selection();
        };
        console.log(JSON.stringify({writes,all,none,pair,centres,fills,parked,resumed,
          undo:restore(original),redo:restore(edited),pinned:edited.sizePinned}));
        """
    )
    pair = ["2 selected", "150", "60", False, False]
    assert result == {
        "writes": 1,
        "all": ["3 selected", "240", "120", True, False],
        "none": ["3 shapes", "", "", False, True],
        "pair": pair,
        "centres": [{"x": 45, "y": 100}, {"x": 135, "y": 100}, {"x": 210, "y": 30}],
        "fills": [["rows", 0], ["concentric", 1], ["rows", 2]],
        "parked": True,
        "resumed": pair,
        "undo": pair,
        "redo": pair,
        "pinned": False,
    }


def test_editing_follows_the_pass_across_reorder_and_undo() -> None:
    result = _run(
        """
        const svg = '<svg viewBox="0 0 80 80">'
          + '<path d="M0 0H80V80Z" stroke="black" fill="none"/></svg>';
        let selected = 0;
        claylineDrawHost.selectedFile = () => selected;
        claylineDrawHost.selectFile = (index) => { selected = index; };
        open(svg, {historyId: 11});
        const first = files[0], second = {...first, historyId: 12, name:"other.svg"};
        files.unshift(second);
        claylineDraw.noteFilesChanged();
        const reordered = [claylineDraw.activeFileIndex(), selected];
        files.splice(0, 2, {...first}, {...second});
        claylineDraw.noteFilesChanged();
        console.log(JSON.stringify([reordered, [claylineDraw.activeFileIndex(), selected]]));
        """
    )
    assert result == [[1, 1], [0, 0]]


def test_editing_stays_on_a_duplicate_even_when_undo_changes_its_svg() -> None:
    result = _run(
        """
        const svg = '<svg viewBox="0 0 80 80">'
          + '<path d="M0 0H80V80Z" stroke="black" fill="none"/></svg>';
        let selected = 0;
        claylineDrawHost.selectedFile = () => selected;
        claylineDrawHost.selectFile = (index) => { selected = index; };
        open(svg, {historyId: 31});
        const copy = {...files[0], historyId: 32};
        files.push(copy);
        claylineDraw.openFile(1);
        const seen = [];
        const restore = (...rows) => {
          files.splice(0, files.length, ...rows);
          claylineDraw.noteFilesChanged();
          seen.push([claylineDraw.activeFileIndex(), selected]);
        };
        const original = {...files[0]};
        restore({...copy}, {...original});
        restore({...original}, {...copy, svg:svg.replace("H80", "H50")});
        restore({...original}, {...copy});
        restore({...original});
        console.log(JSON.stringify(seen));
        """
    )
    assert result == [[0, 0], [1, 1], [1, 1], [0, 0]]


def test_context_delete_on_placed_svg_preserves_the_other_line_fill_and_undo() -> None:
    result = _run(
        """
        const svg = '<svg width="120mm" height="60mm" viewBox="0 0 120 60" stroke="#000"'
          + ' data-clayline-fill="rows 15 15;concentric 105 45">'
          + '<path d="M0 0H30V30H0Z"/><path d="M90 30H120V60H90Z"/></svg>';
        let writes = 0;
        Object.assign(claylineDrawHost, {
          shapeVersion: f => f.svg,
          invalidateMeasurement(f) { f.sourceLongestMm = null; f.measurementStatus = "pending"; },
          measurePass() {}, fitSize: () => 360, review: () => ({passes:1,fit:true}),
          markDirty() { writes++; },
        });
        open(svg, {historyId:1,measurementStatus:"ready",sizeMm:240,sizePinned:true,
          sourceWmm:120,sourceHmm:60,sourceLongestMm:120});
        const original = {...files[0]};
        const canvas = el("#drawCanvas");
        const click = id => { el(id).dispatchEvent({type:"click"}); flush(); };
        let prevented = 0;
        const menu = (x,y) => {
          canvas.dispatchEvent({type:"contextmenu",button:2,currentTarget:canvas,
            clientX:450 + x * 632 / 381,clientY:350 - y * 632 / 381,
            preventDefault() {prevented++;}});
          flush();
          return [el("#drawContextDelete").hidden, el("#drawContextPart").hidden];
        };
        const empty = menu(0,0);
        const hit = menu(-90,60);
        const untouched = files[0].svg === svg;
        click("#drawContextDelete");
        const edited = {...files[0]};
        const doc = ClaylineDrawCore.fromSVG(edited.svg);
        const remaining = ClaylineDrawCore.strokeFrame(doc.strokes[0]).center;
        const fill = doc.fills[0];
        const place = scenes.at(-1).placement;
        const centre = ClaylineDrawCanvas.pagePoint(place,remaining);
        const restore = file => {
          files[0]={...file};
          claylineDraw.noteFilesChanged();
          flush();
          return scenes.at(-1).doc.strokes.length;
        };
        const undo = restore(original);
        const redo = restore(edited);
        click("#drawSelectAll");
        const single = [el("#drawDeleteButton").hidden, el("#drawDeleteButton").disabled,
          el("#drawDeleteLabel").textContent];
        click("#drawDeleteButton");
        const cleared = [claylineDraw.isOpen(),scenes.at(-1).doc.strokes.length,
          scenes.at(-1).doc.fills.length,el("#drawUndoRemoval").hidden,
          el("#drawGestureHint").textContent];
        console.log(JSON.stringify({empty,hit,untouched,prevented,writes,remaining,centre,
          fills:[doc.fills.length,fill.pattern],pinned:edited.sizePinned,
          undo,redo,single,cleared,restored:restore(edited)}));
        """
    )
    assert result == {
        "empty": [True, True],
        "hit": [False, False],
        "untouched": True,
        "prevented": 2,
        "writes": 2,
        "remaining": {"x": 210, "y": 30},
        "centre": {"x": 280.5, "y": 160.5},
        "fills": [1, "concentric"],
        "pinned": False,
        "undo": 2,
        "redo": 1,
        "single": [False, False, "Delete shape"],
        "cleared": [True, 0, 0, False, "Shape deleted."],
        "restored": 1,
    }


def test_undo_into_a_pinned_drawing_waits_for_scale_before_allowing_an_edit() -> None:
    result = _run(
        """
        const svg = '<svg width="120mm" height="60mm" viewBox="0 0 120 60" stroke="#000">'
          + '<path d="M0 0H30V30H0Z"/><path d="M90 30H120V60H90Z"/></svg>';
        let measures = 0;
        Object.assign(claylineDrawHost, {
          measurePass() {measures++;}, fitSize: () => 360,
          review: () => ({passes:1,fit:true}),
        });
        open(svg.replace("M0 0H30V30H0Z","M0 0H10V10H0Z"), {
          historyId:4,sizeMm:120,sizePinned:false,sourceLongestMm:120,
          sourceWmm:120,sourceHmm:60,measurementStatus:"ready"});
        const bed=el("#drawCanvas");
        const key = key => {
          for (const fn of windowListeners.get("keydown")) fn({key,target:bed,preventDefault(){}});
          flush();
        };
        key("v");
        // Undo after a reload hands back the requested print size without
        // the measured original. An early Delete must not fix it at 1:1.
        files[0] = {...files[0],svg,sizeMm:240,sizePinned:true,
          sourceLongestMm:null,measurementStatus:"pending"};
        claylineDraw.noteFilesChanged();
        key("]");
        key("Delete");
        const waiting=[files[0].svg===svg,files[0].sizePinned,el("#drawSizeWidth").disabled];
        Object.assign(files[0], {sourceLongestMm:120,measurementStatus:"ready"});
        claylineDraw.noteFilesChanged();
        key("]");
        console.log(JSON.stringify({measures,waiting,mode:claylineDraw.editorState().tool,
          width:el("#drawMoveWidth").value}));
        """
    )
    assert result == {"measures": 1, "waiting": [True, True, True], "mode": "move", "width": "60"}


def test_pinned_import_uses_one_scale_for_bed_fit_pointer_and_pending_measurement() -> None:
    result = _run(
        """
        const svg = '<svg viewBox="0 0 420 420" stroke="#000"><path d="M10 10H410V410H10Z"/></svg>';
        const transforms = [];
        ctx.scale = (x, y) => transforms.push([x, y]);
        const rows = open(svg, {
          sizeMm: 350, sourceLongestMm: 400, sizePinned: true, nudgeX: 5, nudgeY: -4,
        });
        claylineDrawHost.invalidateMeasurement = file => { file.sourceLongestMm = null; };
        // On the 900 x 700 test surface the 381 mm bed fits between 34 px margins.
        const canvas = el("#drawCanvas");
        const pointer = (type, x, y) => canvas.dispatchEvent({
          type, currentTarget: canvas, clientX: 450 + (x + 5) * 632 / 381,
          clientY: 350 - (y - 4) * 632 / 381, button: 0, pointerId: 1,
          pointerType: "mouse", preventDefault() {},
        });
        pointer("pointerdown", -175, 175);
        pointer("pointermove", -140, 140);
        pointer("pointerup", -140, 140);
        flush();
        const doc = ClaylineDrawCore.fromSVG(files[0].svg);
        console.log(JSON.stringify({
          onBed: !rows.some(row => row[0] === "Off the bed"),
          scaled: transforms.some(([x, y]) => x === 0.875 && y === x),
          scaleAfter: scenes.at(-1).placement.scale,
          lines: doc.strokes.length, first: doc.strokes[0].pts[0],
          nudge: [files[0].nudgeX, files[0].nudgeY],
        }));
        """
    )
    assert result == {
        "onBed": True,
        "scaled": True,
        "scaleAfter": 0.875,
        "lines": 1,
        "first": {"x": 50, "y": 370},
        "nudge": [5, -4],
    }


def test_unreadable_import_cannot_open_a_blank_or_partial_drawing() -> None:
    result = _run(
        """
        const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
          <defs><path id="line" stroke="#000" fill="none" d="M20 20L80 80"/></defs>
          <use href="#line"/>
        </svg>`;
        files.push({name: "copy.svg", svg, nudgeX: 8, nudgeY: 2});
        const unavailable = [];
        claylineDrawHost.editUnavailable = (file) => unavailable.push(file.name);
        const first = claylineDraw.openFile(0);
        const closed = !claylineDraw.isOpen();
        files.push({name: "line.svg", svg: '<svg stroke="#000"><path d="M0 0L60 0"/></svg>'});
        claylineDraw.openFile(1);
        flush();
        const active = scenes.at(-1).doc;
        const again = claylineDraw.openFile(0);
        // A readable first path does not make dropping the other paths safe.
        const mixed = svg.replace("</svg>", '<path stroke="#000" d="M0 0H80"/></svg>');
        files.push({name: "mixed.svg", svg: mixed});
        const partial = claylineDraw.openFile(2);
        flush();
        console.log(JSON.stringify({
          first, closed, again, partial, unavailable, index: claylineDraw.activeFileIndex(),
          same: scenes.at(-1).doc === active,
          intact: files[0].svg === svg && files[2].svg === mixed,
        }));
        """
    )
    assert result == {
        "first": False,
        "closed": True,
        "again": False,
        "partial": False,
        "unavailable": ["copy.svg", "copy.svg", "mixed.svg"],
        "index": 1,
        "same": True,
        "intact": True,
    }


def _page(paths: str, fills: str = "") -> str:
    """A drawn page on the 381 mm bed, its paths in file units (y down)."""
    filled = f' data-clayline-fill="{fills}"' if fills else ""
    return (
        '<svg data-clayline-origin="drawn" xmlns="http://www.w3.org/2000/svg" width="381mm" '
        'height="381mm" viewBox="0 0 381 381"\n     fill="none" stroke="#000" stroke-width="5" '
        f'stroke-linecap="round"{filled}>\n{paths}\n</svg>'
    )


def test_the_pointer_the_canvas_and_the_readout_measure_a_fill_with_one_set_of_numbers() -> None:
    # The rail at a 0% join and "Join ends within 0", on a pass whose Size
    # prints it at twice its drawn size: the slice welds the ends as typed,
    # spaces fill coils a whole coil apart, and measures the area after the
    # Size has doubled it — so in the page's own millimetres the coil is 2.5.
    page = _page('  <path d="M 100 100 L 160 100 L 160 160 L 100 160 Z"/>', "concentric 130 130")
    result = _run(
        f"""
        el("#weldTol").value = "0";
        el("#overlap").value = "0";
        open({json.dumps(page)}, {{sizeMm: 120, sourceLongestMm: 60}});
        const given = handed.settings();
        console.log(JSON.stringify({{
          pointer: given.fill, canvas: scenes.at(-1).fill,
          lines: {{weldTol: given.weldTol, overlap: given.overlap, bead: given.bead}},
        }}));
        """
    )
    numbers = {"tol": 0.1, "weldTol": 0, "bead": 2.5, "overlap": 0}
    assert result["pointer"] == numbers
    assert result["canvas"] == numbers
    # What the lines themselves are welded and joined at is not the fill's to
    # change: the gesture physics read the rail exactly as they always did.
    assert result["lines"] == {"weldTol": 0.25, "overlap": 0, "bead": 5}


def test_the_readout_counts_what_the_slice_will_fill() -> None:
    box = '  <path d="M 100 100 L 112 100 L 112 160 L 100 160 Z"/>'
    two = _page(
        '  <path d="M 100 100 L 160 100 L 160 160 L 100 160 Z"/>',
        "concentric 130 130;rows 120 120",
    )
    result = _run(
        f"""
        const row = (rows, label) => (rows.find((r) => r[0] === label) || [null, null])[1];
        const look = (rows) => ({{
          strokes: row(rows, "Strokes"), filled: row(rows, "Filled areas"),
        }});
        console.log(JSON.stringify({{
          // A 12 mm box: room for a coil at its drawn size, none at half of it.
          full: look(open({json.dumps(_page(box, "concentric 106 130"))})),
          half: look(open({json.dumps(_page(box, "concentric 106 130"))},
            {{sizeMm: 30, sourceLongestMm: 60}})),
          // Two fills in one area: the slice lays the first one written.
          two: look(open({json.dumps(two)})),
        }}));
        """
    )
    assert result["full"] == {"strokes": "1 + fills", "filled": "1"}
    assert result["half"] == {"strokes": "1", "filled": "1"}
    assert result["two"] == {"strokes": "1 + fills", "filled": "1"}


def test_a_fill_left_waiting_on_an_empty_page_can_still_be_cleared() -> None:
    # The last line deleted, the fill still in the file: the Fill button stays
    # live so its menu's Clear can reach the waiting ring.  An empty page with
    # no fill keeps the button off, with the reason, as before.
    result = _run(
        f"""
        const button = el("#drawFillButton");
        open({json.dumps(_page("", "concentric 130 130"))});
        const waiting = {{disabled: button.disabled, rows: readout().map((r) => r.slice(0, 2))}};
        open({json.dumps(_page(""))});
        const empty = {{disabled: button.disabled, title: button.title}};
        console.log(JSON.stringify({{waiting, empty}}));
        """
    )
    assert result["waiting"]["disabled"] is False
    assert ["Filled areas", "0 · 1 waiting"] in result["waiting"]["rows"]
    assert result["empty"] == {
        "disabled": True,
        "title": (
            "Draw a closed shape on the bed first — a fill goes inside lines that close round "
            "an area."
        ),
    }
