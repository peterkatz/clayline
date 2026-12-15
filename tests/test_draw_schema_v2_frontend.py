from __future__ import annotations

import json
import re
import subprocess
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "clayline" / "webui" / "static"
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
APP = (STATIC / "app.js").read_text(encoding="utf-8")
DRAW = (STATIC / "draw.js").read_text(encoding="utf-8")


class _Ids(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del tag
        value = dict(attrs).get("id")
        if value:
            self.ids.add(value)


def _allowlist(name: str) -> list[str]:
    match = re.search(
        rf"const {name} = Object\.freeze\((\[.*?\])\);",
        APP,
        flags=re.DOTALL,
    )
    assert match is not None
    return json.loads(re.sub(r",\s*]", "]", match.group(1)))


def _block(start: str, end: str) -> str:
    return APP.split(start, 1)[1].split(end, 1)[0]


def _function(name: str) -> str:
    """One top-level function of app.js, whole, as it ships."""
    start = APP.index(f"function {name}(")
    return APP[start : APP.index("\n}\n", start) + 3]


def test_schema_v2_snapshot_uses_the_exact_prd_allowlists() -> None:
    assert 'const DRAW_SETTINGS_SCHEMA = "clayline.draw-settings.v2";' in APP
    assert _allowlist("DRAW_ROOT_KEYS") == ["schema", "passes", "job"]
    assert _allowlist("DRAW_PASS_KEYS") == [
        "name",
        "svg",
        "size_mm",
        "size_pinned",
        "nudge_x",
        "nudge_y",
        "rotation_deg",
        "reference",
    ]
    assert _allowlist("DRAW_JOB_KEYS") == [
        "flatten_tol",
        "profile",
        "nozzle",
        "bead_width_mode",
        "bead_width_mm",
        "weld_tol",
        "kiss",
        "overlap_fraction",
        "pause_between_passes_seconds",
        "layer_height",
        "layer_height_follows_nozzle",
        "first_layer_height",
        "first_layer_follows_coil_height",
        "z_mode",
        "standoff_z",
        "z_step_per_layer",
        "z_step_follows_layer_height",
        "bed_offset",
        "alternate",
        "helical",
        "settle_valleys",
        "flow_modulation",
        "z_modulation",
        "modulation_wavelength",
        "joint_boost",
        "thread_protection_model",
        "flow_multiplier",
        "start_charge_e",
        # Added with the lead-in ring (2026-11-29); an envelope saved before it
        # has no such key, still opens, and is not altered by being read.
        "lead_in",
        "reproducible",
        "filename",
    ]
    snapshot = _block("function drawSettingsSnapshot()", "function sameKeys")
    for forbidden in ("scale_factor", "page_mode", "split_pages", "payload:", "historyId"):
        assert forbidden not in snapshot
    # A row's Passes number (Pete, 2026-12-06) is written only when it prints
    # more than once, so every job without one stays the same envelope.
    assert "...(rowPasses(file) > 1 ? { copies: rowPasses(file) } : {})" in snapshot
    # Save as and Reproducible output are gone from the rail; both keys stay in
    # the envelope as constants so every stored snapshot and project still opens.
    assert 'filename: "",' in snapshot
    assert "reproducible: true," in snapshot
    assert '$("#filename")' not in APP
    assert '$("#reproducible")' not in APP


def test_reference_rides_the_pass_snapshot_and_never_reaches_a_slice_request() -> None:
    # The reference (a photo traced over, never printed) round-trips through
    # the pass snapshot: captured on write, normalized back on restore.
    snapshot = _block("function drawSettingsSnapshot()", "function sameKeys")
    assert "reference: normalizeReference(file.reference)" in snapshot
    apply_settings = _block("function applyDrawSettings", "function restoreDrawSettings")
    assert "reference: normalizeReference(pass.reference)" in apply_settings
    assert "normalizeDrawSettings(snapshot)" in apply_settings

    # The slice request builder maps pass fields explicitly, and the reference
    # is not one of them — it must never leak into a slice request.
    request = _block("function requestPayload", "function applyDrawSettings")
    assert "reference" not in request

    # Envelopes written before the reference existed carry seven-key passes;
    # they load as passes with no photo instead of failing the strict key check.
    normalize = _block("function normalizeDrawSettings", "function validDrawSettings")
    assert 'if (!("reference" in pass)) pass.reference = null;' in normalize

    # The envelope stays pixel-free: the pass carries placement only, keyed by
    # image_id into the IndexedDB store, and every load path normalizes it.
    reference_shape = _block("function normalizeReference", "function normalizePassFile")
    for field in ("image_id", "x", "y", "width_mm", "rotation_deg", "opacity"):
        assert field in reference_shape
    assert "bitmap" not in reference_shape
    assert "file.reference = normalizeReference(file.reference);" in APP
    assert '<script src="/static/reference-store.js" defer></script>' in HTML

    # Orphaned photos are swept at boot only — never mid-session, so an undo
    # can always bring a removed reference back.
    assert "ClaylineReferenceStore?.sweep" in APP

    # A photo just placed opens its own arrange handles (unless the pen is
    # mid-line) — the potter is never left guessing how to move, resize or
    # turn it, and the button's tooltip teaches the press-again path.
    place = DRAW.split("function placeReference", 1)[1].split("function referenceScene", 1)[0]
    assert "if (!input || !input.isChaining()) setArrange(true);" in place
    assert "press again to move, resize or turn it" in HTML

    # The packaged app's native picker filters on this one-shot marker; the
    # Swift delegate (ClaylineWebView.swift) reads and clears the exact same
    # string, so the two sides must never drift.
    draw = (STATIC / "draw.js").read_text(encoding="utf-8")
    assert 'document.body.dataset.claylineFileRequest = "reference-photo"' in draw
    swift = (
        STATIC.parents[3] / "app" / "ClaylineMac" / "Sources" / "Clayline" / "ClaylineWebView.swift"
    ).read_text(encoding="utf-8")
    assert "body.dataset.claylineFileRequest" in swift
    assert '== "reference-photo"' in (
        STATIC.parents[3]
        / "app"
        / "ClaylineMac"
        / "Sources"
        / "Clayline"
        / "ClaylineFileTypes.swift"
    ).read_text(encoding="utf-8")

    # The photo is drawn between the bed and the ghosted passes, so every
    # line — ghost or live — reads on top of it.
    canvas = (STATIC / "draw-canvas.js").read_text(encoding="utf-8")
    draw_now = canvas.split("function drawNow()", 1)[1].split("function requestDraw()", 1)[0]
    assert draw_now.index("drawReference()") < draw_now.index("for (const ghost of S.ghosts)")


def test_history_to_request_derives_only_schema_v2_compatibility_adapters() -> None:
    request = _block("function requestPayload", "function applyDrawSettings")
    assert "draw_schema_version: 2" in request
    assert "scale_factor: scaleFactor" in request
    assert "requestedSize / sourceLongest" in request
    assert "scale: null" in request
    assert 'page_mode: "stack"' in request
    assert "layers: 1" in request
    assert "split_pages: false" in request
    # The drawing travels once with its Passes number, and only when it repeats.
    assert "...(pass.copies > 1 ? { copies: pass.copies } : {})" in request
    # The bed-fit check measures each row once; a repeat sits in the same spot.
    layout = _block("async function runLayoutCheck", "function bedMapFrame")
    assert "copies" not in layout
    assert 'if (job.bead_width_mode === "measured") payload.bead_width' in request
    assert "payload.thread_protection_model = job.thread_protection_model" in request
    assert "job.pause_between_passes_seconds > 0" in request


def test_pass_rows_repeat_by_button_or_count_and_size_keeps_full_precision() -> None:
    row = _block("function pageRow", "function renderPages")
    repeat = _block("function repeatPass", "function pageRow")
    resize = _block("function renderBedMapHandles", "function renderBedMap")
    box = _block("function shapeBoxSizeView", "// --- live bed fit")
    field = _function("passNumberField")
    from_side = _function("shapeSizeFromSide")
    assert 'repeat.textContent = "Duplicate design"' in row
    assert 'caption.textContent = "Print count"' in repeat
    assert "files.splice(index + 1, 0, repeated)" in repeat
    assert "thumbUrl" not in repeat
    # Size lives in the shape box under the bed map (requested 2026-12-06):
    # Width and Height once the design is measured, one Size box for the
    # longest side while its lines wait on a size, and the row's old words
    # while it is measured.
    assert "`Size (${window.claylineUnits.label()})`" in box
    assert "`${word} (${window.claylineUnits.label()})`" in box
    assert 'view.placeholder = "Measuring design…"' in box
    assert "field.control.placeholder = view.placeholder;" in box
    # A typed Width or Height is stored as the longest side, unrounded and pinned.
    assert "write: (sideMm) => shapeSizeFromSide(file, axis, sideMm)," in box
    assert "return (sideMm * longest) / source;" in from_side
    assert "Math.round" not in from_side
    assert "file[key] = next;" in field
    assert "Math.round" not in field
    assert "file.sizePinned = true;" in field
    assert "file.sizeMm = startSize * factor" in resize
    assert "Math.round(startSize * factor" not in resize
    assert "file.sizePinned = true" in resize
    assert "displayOrder.reverse" not in APP
    # Changing the count updates every range without replacing the typed field.
    assert "fields.append(passesField(file))" in row
    assert "const MAX_PASSES = 100;" in APP
    assert "pages >= MAX_PASSES" in _function("updatePageMeta")
    assert "renderPages()" not in _function("passesField")


def test_print_ranges_follow_each_design_when_a_count_changes() -> None:
    script = (
        _function("rowPasses")
        + _function("effectivePageCount")
        + _function("pagesRangeForFile")
        + _function("passRangeLabel")
        + _function("fileIndexForPage")
        + """
const assert = require("node:assert/strict");
const state = { files: [{name: "a"}, {name: "b", copies: 2}, {name: "a"}] };
assert.equal(effectivePageCount(), 4);
assert.deepEqual(state.files.map((_, i) => passRangeLabel(i)),
    ["Pass 1", "Passes 2\u20133", "Pass 4"]);
state.files[0].copies = 10;
assert.equal(effectivePageCount(), 13);
assert.deepEqual(state.files.map((_, i) => passRangeLabel(i)),
    ["Passes 1\u201310", "Passes 11\u201312", "Pass 13"]);
assert.deepEqual([0, 9, 10, 11, 12].map(fileIndexForPage), [0, 0, 1, 1, 2]);
"""
    )
    subprocess.run(["node", "-e", script], check=True)


def test_pass_identity_lives_only_in_undo_history() -> None:
    assert "historyId" not in _function("drawSettingsSnapshot")
    assert "historyId" not in _function("requestPayload")
    assert "historyId: historyIds[index]" in _function("applyDrawSettings")
    script = (
        _function("drawHistoryEntry")
        + _function("applyDrawHistorySnapshot")
        + """
const assert = require("node:assert/strict");
const state = { files: [{historyId: 8}, {historyId: 3}] };
const drawSettingsSnapshot = () => ({ passes: [{name: "a.svg"}, {name: "a.svg"}] });
const drawStateWriter = { suspend: run => run() };
const drawHistory = { amend: change => assert.deepEqual(change(), entry) };
const saveDrawSettingsSnapshot = value => assert.deepEqual(value, drawSettingsSnapshot());
const applyDrawSettings = (settings, ids) => {
  assert.deepEqual(settings, drawSettingsSnapshot());
  state.files = ids.map(historyId => ({ historyId }));
};
const setProjectStatus = () => {}, syncHistoryButtons = () => {};
const entry = drawHistoryEntry();
state.files.reverse();
assert.deepEqual(drawHistoryEntry().historyIds, [3, 8]);
applyDrawHistorySnapshot(entry);
assert.deepEqual(drawHistoryEntry().historyIds, [8, 3]);
"""
    )
    subprocess.run(["node", "-e", script], check=True)


def test_the_row_no_longer_carries_size_place_or_turn_and_the_box_sits_outside_the_map() -> None:
    row = _block("function pageRow", "function renderPages")
    for gone in (
        "Size (",
        "Nudge X",
        "Nudge Y",
        "Rotate °",
        '"sizeMm"',
        '"nudgeX"',
        '"nudgeY"',
        '"rotation"',
        "Re-center",
        "addField",
        "passNumberField(",
    ):
        assert gone not in row, gone
    box = _function("renderShapeBox")
    for kept in (
        '"Width"',
        '"Height"',
        '"Left/right"',
        '"Front/back"',
        '"Turn (°)"',
        '"Re-center"',
    ):
        assert kept in box, kept
    # A design too big for the bed hides the map and still needs a smaller
    # Width, so the box is not inside the map; the hint about the handles is.
    panel = HTML.index('id="bedMapPanel"')
    figure_end = HTML.index("</figure>", panel)
    assert panel < HTML.index('id="bedMapHint"') < figure_end
    assert figure_end < HTML.index('id="shapeBox"') < HTML.index('id="fitBanner"')
    # It follows every redraw (an emptied list included) and every new pick,
    # and a number still being typed is committed before the pick moves.
    assert _function("renderPages").count("renderShapeBox();") == 2
    select = _function("selectFile")
    assert (
        select.index("commitFocusedField();")
        < select.index("state.selectedFile =")
        < select.index("renderShapeBox();")
    )


# A stand-in page for the shape box: just enough DOM, and the box's neighbours
# stubbed. The box's own code is lifted from app.js as it ships.
_SHAPE_BOX_RIG = """
const assert = require("node:assert/strict");
class FakeElement {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.parent = null;
    this.dataset = {};
    this.style = {};
    this.attrs = {};
    this.listeners = {};
    this.hidden = false;
    this.disabled = false;
    this.value = "";
    this.placeholder = "";
    this.title = "";
    this.textContent = "";
    this.className = "";
    const classes = new Set();
    this.classList = { add: (name) => classes.add(name), contains: (name) => classes.has(name) };
  }
  append(...items) {
    items.forEach((item) => {
      item.parent = this;
      this.children.push(item);
    });
  }
  replaceChildren() {
    this.children.forEach((child) => { child.parent = null; });
    this.children = [];
  }
  setAttribute(name, value) { this.attrs[name] = String(value); }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  fire(type) { (this.listeners[type] || []).forEach((fn) => fn({ isTrusted: true, type })); }
  contains(node) {
    for (let at = node; at; at = at.parent) if (at === this) return true;
    return false;
  }
  setCustomValidity(message) { this.validationMessage = message; }
  reportValidity() { return !this.validationMessage; }
}
class FakeInput extends FakeElement {}
globalThis.HTMLInputElement = FakeInput;
globalThis.document = {
  activeElement: null,
  createElement: (tag) => (tag === "input" ? new FakeInput(tag) : new FakeElement(tag)),
};
globalThis.window = {
  claylineUnits: { label: () => "mm", toMm: (value) => value, fromMm: (value) => value },
  setTimeout: () => 0,
};
const box = new FakeElement("div");
const $ = (selector) => (selector === "#shapeBox" ? box : null);
const state = { files: [], selectedFile: null };
let drawHistoryGestureActive = false;
const counts = { render: 0, flush: 0, dirty: 0, remade: 0 };
const drawStateWriter = { flush() { counts.flush += 1; } };
const markDirty = () => { counts.dirty += 1; };
const renderPages = () => { counts.render += 1; renderShapeBox(); };
const remakeLinesIfStale = () => { counts.remade += 1; };
const linesSizeRefusal = () => null;
let askedFile = null;
const passSizeStaysOpen = (file) => file === askedFile;
const passHeldByLines = (file) => file === askedFile;
const linesProblemOf = () => null;
const passScaledToFit = () => false;
const pageColor = () => "#a94f32";
const beginDrawGesture = () => { drawHistoryGestureActive = true; };
const endDrawGesture = () => { drawHistoryGestureActive = false; drawStateWriter.flush(); };
const SIZE_TIP = "The longest side of this pass.";
"""

_SHAPE_BOX_STEPS = """
const inputsIn = (node, found = []) => {
  if (node instanceof FakeInput) found.push(node);
  node.children.forEach((child) => inputsIn(child, found));
  return found;
};
const buttonsIn = (node, found = []) => {
  if (node.tagName === "BUTTON") found.push(node);
  node.children.forEach((child) => buttonsIn(child, found));
  return found;
};
const fields = () => Object.fromEntries(
  inputsIn(box).map((input) => [input.parent.children[0].textContent, input]),
);

// Nothing loaded: no box.
renderShapeBox();
assert.equal(box.hidden, true);

// Two passes and none picked: one line saying how to pick one.
const leaf = {
  name: "leaf.svg", measurementStatus: "ready", sourceWmm: 50, sourceHmm: 120,
  sourceLongestMm: 120, sizeMm: 240, sizePinned: false, nudgeX: 0, nudgeY: 0, rotation: 0,
};
const fern = {
  name: "fern.svg", measurementStatus: "pending", sourceWmm: null, sourceHmm: null,
  sourceLongestMm: null, sizeMm: null, sizePinned: false, nudgeX: 0, nudgeY: 0, rotation: 0,
};
state.files = [leaf, fern];
renderShapeBox();
assert.equal(box.hidden, false);
assert.equal(inputsIn(box).length, 0);
assert.match(box.children[0].textContent, /Click a shape or its row/);

// A picked pass: its name, the design's own Width and Height, where it sits
// and its turn.
state.selectedFile = 0;
renderShapeBox();
assert.equal(box.children[0].children[1].textContent, "leaf");
let shown = fields();
assert.deepEqual(Object.keys(shown), [
  "Width (mm)", "Height (mm)", "Left/right (mm)", "Front/back (mm)", "Turn (°)",
]);
assert.equal(shown["Width (mm)"].value, "100");
assert.equal(shown["Height (mm)"].value, "240");
assert.equal(shown["Width (mm)"].disabled, false);

// A typed width keeps the shape: the longest side follows, unrounded and
// pinned, and the typed value is one step, recorded by its own change.
const width = shown["Width (mm)"];
const height = shown["Height (mm)"];
document.activeElement = width;
width.fire("focus");
assert.equal(drawHistoryGestureActive, true);
width.value = "33.3333";
width.fire("input");
width.fire("change");
assert.equal(leaf.sizeMm, (33.3333 * 120) / 50);
assert.equal(leaf.sizePinned, true);
assert.equal(counts.remade, 1);
assert.equal(counts.dirty, 1);
assert.equal(counts.render, 1);
assert.equal(counts.flush, 1);
assert.equal(drawHistoryGestureActive, false);
// Enter keeps focus: the box is not rebuilt under it, Height follows in
// place, and the typed box keeps what was typed.
assert.equal(fields()["Width (mm)"], width);
assert.equal(width.value, "33.3333");
assert.equal(height.value, "80");
document.activeElement = null;
width.fire("blur");
assert.equal(counts.flush, 1);

// A typed height is a step of its own, and Width follows.
document.activeElement = height;
height.fire("focus");
height.value = "60";
height.fire("input");
height.fire("change");
assert.equal(leaf.sizeMm, 60);
assert.equal(counts.flush, 2);
assert.equal(width.value, "25");
document.activeElement = null;
height.fire("blur");
assert.equal(counts.flush, 2);

// Where it sits, typed from the middle of the bed; Re-center brings it back.
const across = shown["Left/right (mm)"];
document.activeElement = across;
across.fire("focus");
across.value = "-12.5";
across.fire("change");
assert.equal(leaf.nudgeX, -12.5);
assert.equal(counts.flush, 3);
document.activeElement = null;
across.fire("blur");
assert.equal(counts.flush, 3);
const recenter = buttonsIn(box).find((button) => button.textContent === "Re-center");
assert.equal(recenter.disabled, false);
recenter.fire("click");
assert.equal(leaf.nudgeX, 0);
assert.equal(recenter.disabled, true);
assert.equal(across.value, "0");
assert.equal(counts.flush, 4);

// A pass still being measured waits, with the row's old words.
state.selectedFile = 1;
renderShapeBox();
assert.equal(box.children[0].children[1].textContent, "fern");
shown = fields();
assert.equal(shown["Width (mm)"].disabled, true);
assert.equal(shown["Width (mm)"].placeholder, "Measuring design…");
assert.equal(shown["Width (mm)"].value, "");
assert.equal(shown["Height (mm)"].disabled, true);
assert.equal(shown["Turn (°)"].disabled, false);

// Lines that wait on a typed size have nothing measured to keep a shape by:
// one Size box takes the longest side, and it is open.
askedFile = fern;
fern.sizeMm = 30;
fern.sizePinned = true;
renderShapeBox();
shown = fields();
assert.deepEqual(Object.keys(shown), [
  "Size (mm)", "Left/right (mm)", "Front/back (mm)", "Turn (°)",
]);
assert.equal(shown["Size (mm)"].disabled, false);
assert.equal(shown["Size (mm)"].value, "30");

// Never rebuilt under a box being typed in, even when the pick changes; it
// catches up once focus has gone.
const size = shown["Size (mm)"];
document.activeElement = size;
state.selectedFile = 0;
renderShapeBox();
assert.equal(fields()["Size (mm)"], size);
document.activeElement = null;
renderShapeBox();
assert.equal(Object.keys(fields())[0], "Width (mm)");
console.log("ok");
"""


def test_the_shape_box_types_size_place_and_turn_into_the_selected_pass() -> None:
    start = APP.index("let shapeBoxView = ")
    lifted = "\n".join(
        [
            _function("passMeasurementReady"),
            _function("passScaleFactor"),
            _function("passInputValue"),
            _function("shapeSideMm"),
            _function("shapeSizeFromSide"),
            _function("passNumberField"),
            _function("shapeBoxSizeView"),
            _function("shapeSizeTip"),
            APP[start : APP.index("\n", start) + 1],
            _function("renderShapeBox"),
        ]
    )
    completed = subprocess.run(
        ["node", "-e", _SHAPE_BOX_RIG + lifted + _SHAPE_BOX_STEPS],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == "ok"


def test_authoritative_measurement_blocks_slice_and_never_uses_xml_as_scale() -> None:
    layout = _block("async function runLayoutCheck", "function bedMapFrame")
    dependencies = _block("function updateDependencies", "const DRAW_SETTINGS_SCHEMA")
    assert "source_longest_mm" in layout
    assert 'file.measurementStatus = "ready"' in layout
    assert 'file.measurementStatus = "error"' in layout
    assert "allPassMeasurementsReady()" in dependencies
    assert "passScaleFactor(file" in APP
    assert "declaredDesignSize" in APP  # informational hint remains
    total_scale = DRAW.split("function totalScale", 1)[1].split("function placementOf", 1)[0]
    assert "sourceLongestMm" in total_scale
    assert "documentBounds" not in total_scale


def test_layout_checks_only_settle_the_current_drawing_and_can_retry() -> None:
    script = (
        _function("passMeasurementReady")
        + _function("passScaleFactor")
        + _function("layoutSignature")
        + _function("scheduleLayoutCheck")
        + "async "
        + _function("runLayoutCheck")
        + """
const assert = require("node:assert/strict");
const file = { name: "leaf.svg", svg: "first", measurementStatus: "pending" };
const state = { files: [file], layoutToken: 0, sourceMeasurements: new Map(), layout: null };
const layoutFiles = () => state.files.slice();
const anyPassMakingLines = () => false;
const Lines = { withoutOriginal: svg => svg };
const sourceMeasurementKey = row => row.svg;
const $ = () => ({ value: "1" });
const numberValue = () => 1, overlapFraction = () => 0.2, boxWantsANumber = () => false;
const selectedBeadWidthMode = () => "auto", selectedZMode = () => "calibrated";
const structuredErrorFrom = payload => payload;
const renderLayoutCheck = () => {}, renderPages = () => {}, updateDependencies = () => {};
const drawSettingsSnapshot = () => {}, saveDrawSettingsSnapshot = () => {};
const amendDrawMeasurements = () => {};
let settled = 0;
const sliceOpenedProjectWhenReady = () => { settled++; };
let timer = null;
const window = {
  clearTimeout: id => { if (id === timer) timer = null; },
  setTimeout: fn => (timer = fn),
};
const requests = [];
const fetch = () => new Promise((resolve, reject) => requests.push({ resolve, reject }));
const page = { source_w_mm: 40, source_h_mm: 30, source_longest_mm: 40 };
const ok = { ok: true, json: async () => ({ pages: [page] }) };
(async () => {
  // Opening the size controls now should consume the scheduled check.
  scheduleLayoutCheck();
  assert.equal(timer, runLayoutCheck);
  const first = runLayoutCheck();
  assert.equal(timer, null);
  // A failed request during the next edit's debounce cannot mark that edit failed.
  file.svg = "second";
  requests.shift().reject(new Error("offline"));
  await first;
  assert.equal(file.measurementStatus, "pending");
  assert.equal(settled, 0);

  // Undo can restore identical file bytes into a different pass object.
  const second = runLayoutCheck();
  state.files = [{ ...file }];
  requests.shift().resolve(ok);
  await second;
  assert.equal(settled, 0);
  assert.equal(state.layout, null);

  const obsolete = runLayoutCheck();
  const current = runLayoutCheck();
  requests.shift().resolve({ ok: false, json: async () => ({ message: "Obsolete" }) });
  await obsolete;
  assert.equal(state.files[0].measurementStatus, "pending");
  assert.equal(settled, 0);
  requests.shift().resolve(ok);
  await current;
  assert.equal(state.files[0].sizeMm, 40);
  await runLayoutCheck();
  assert.equal(requests.length, 0);

  // A cached bed map alone cannot supply a freshly restored pass's source size.
  state.files = [{ ...file }];
  const restored = runLayoutCheck();
  requests.shift().resolve({ ok: false, json: async () => ({ message: "Try again" }) });
  await restored;
  assert.equal(state.files[0].measurementStatus, "error");
  const offline = runLayoutCheck();
  requests.shift().reject(new Error("offline"));
  await offline;
  assert.match(state.files[0].measurementError, /couldn't measure/);
  const retry = runLayoutCheck();
  requests.shift().resolve(ok);
  await retry;
  assert.equal(state.files[0].measurementStatus, "ready");
  assert.equal(state.files[0].measurementError, null);
  assert.equal(state.layout.data.pages[0], page);
  console.log("ok");
})();
"""
    )
    result = subprocess.run(["node", "-e", script], check=False, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


def test_same_session_undo_reuses_measurement_without_consuming_redo() -> None:
    apply_settings = _block("function applyDrawSettings", "function restoreDrawSettings")
    layout = _block("async function runLayoutCheck", "function bedMapFrame")
    assert "hydratePassMeasurement(pendingPassFile" in apply_settings
    assert "state.sourceMeasurements.set" in layout
    assert "completedPendingMeasurement && measuring.every(passMeasurementReady)" in layout
    assert "saveDrawSettingsSnapshot(drawSettingsSnapshot())" in layout
    assert (
        "drawStateWriter?.schedule();"
        not in layout.split(
            "if (completedPendingMeasurement && measuring.every(passMeasurementReady))", 1
        )[1].split("}", 1)[0]
    )


def test_measurement_history_units_protection_and_pause_regressions() -> None:
    dirty = _block("function markDirty", "function structuredErrorFrom")
    set_files = _block("function setFiles", "async function readFiles")
    end_gesture = _block("function endDrawGesture", "window.claylineHistoryControls")
    apply_settings = _block("function applyDrawSettings", "function restoreDrawSettings")
    snapshot = _block("function drawSettingsSnapshot", "function sameKeys")
    validation = _block("function validDrawSettings", "function saveDrawSettingsSnapshot")
    events = _block("function bindEvents", "async function loadFixtureFromQuery")

    assert "drawStateWriter?.schedule();" in dirty
    assert "allPassMeasurementsReady()" not in dirty
    assert "drawStateWriter?.flush();" in set_files
    assert "allPassMeasurementsReady()" not in set_files
    assert "drawStateWriter?.flush();" in end_gesture
    assert "allPassMeasurementsReady()" not in end_gesture
    assert "Number(control.value) === Number(job.joint_boost)" in apply_settings
    assert 'pause_between_passes_seconds: nonnegativeNumberValue("#pagePause")' in snapshot
    assert "Number.isFinite(snapshot.job.pause_between_passes_seconds)" in validation
    assert "snapshot.job.pause_between_passes_seconds >= 0" in validation
    assert '$("#pagePause").addEventListener("change", normalizePause)' in events
    assert '$("#pagePause").addEventListener("blur", normalizePause)' in events


def test_rail_order_width_overlap_and_protection_copy_match_the_prd() -> None:
    positions = [
        HTML.index(f'data-section="{section}"')
        for section in (
            "printer",
            "design",
            "passes",
            "layers",
            "path",
            "character",
        )
    ]
    assert 'data-section="export"' not in HTML
    assert positions == sorted(positions)
    for removed in ("scaleMode", "scaleValue", "layers", "beadWidthFollowChip"):
        assert f'id="{removed}"' not in HTML
    assert 'name="beadWidthMode" value="auto" checked' in HTML
    assert 'name="beadWidthMode" value="measured"' in HTML
    assert 'id="overlap" type="number" value="20"' in HTML
    assert 'id="overlapComputed"' in HTML
    assert "Protect the thread" in HTML
    assert 'name="jointBoost" value="0.5" checked' in HTML
    assert "extra-clay-slowdown-v1" in APP


def test_removed_controls_have_no_dangling_static_script_queries() -> None:
    parser = _Ids()
    parser.feed(HTML)
    for source in (APP, DRAW):
        queried = set(re.findall(r'\$\("#([A-Za-z0-9_-]+)"\)', source))
        assert queried <= parser.ids, sorted(queried - parser.ids)
    restore = _block("function restoreDrawSettings", "function syncHistoryButtons")
    assert ".removeItem?.(" in restore
    assert "validDrawSettings" not in restore
    assert "applyDrawSettings" not in restore


def test_every_unit_aware_dimension_field_exists() -> None:
    """Fields registered for mm/in display must all be real elements.

    The registry loop guards with ``if (control)``, so a selector matching
    nothing registers silently: the field never gets ``data-unit="mm"``, keeps
    its millimetre value while shell.js swaps its label to "(in)", and is then
    read back as inches.  ``#modulationWavelength`` sat there against a field
    whose id is ``wavelength``, sending a ripple length ~25.4x short from inch
    display.  The dangling-query test above cannot see these — they are array
    entries handed to querySelector, not ``$("#id")`` calls.
    """

    parser = _Ids()
    parser.feed(HTML)
    block = re.search(
        r"Draw-mode dimension fields display the chosen unit\.\s*\n\[(.*?)\]\.forEach",
        APP,
        re.S,
    )
    assert block is not None, "the unit-aware field registry moved or changed shape"
    registered = set(re.findall(r'"#([A-Za-z0-9_-]+)"', block.group(1)))
    assert registered, "the unit-aware field registry parsed empty"
    assert registered <= parser.ids, sorted(registered - parser.ids)
    assert "wavelength" in registered

    # Defaults must go through the unit-aware writer, or a reset drops raw
    # millimetres into a field the user is reading in inches.
    assert 'setMmField("#wavelength"' in APP
    assert '$("#wavelength").value = ' not in APP


def test_result_surfaces_use_one_global_pass_axis() -> None:
    trace_payload = _block("function buildDrawTracePayload", "function renderToolpathTrace")
    tooltip = _block("function showToolpathTooltip", "function clampNumber")
    click = _block("function handleToolpathPointerUp", "function handleToolpathPointerCancel")
    report = _block("function renderReport", "function warningCopyFor")
    sequence = _block("function renderPassSequence", "function clearReport")

    assert "scrubber.passRGB(norm.PASS[i])" in trace_payload
    assert "designColorByPage" not in trace_payload
    assert "`Pass ${info.layer + 1}`" in tooltip
    assert "fileIndexForPage(info.layer)" in click
    assert "stats.passes ?? totals.pass_count ?? totals.page_count" in report
    assert '"first to last"' in sequence
    assert "`Pass ${index + 1} · ${name}`" in sequence
    assert "layers" not in sequence
    assert "<h3>Pass sequence</h3>" in HTML
    assert "<h3>Page sequence</h3>" not in HTML
    assert "<span>Pages</span>" not in HTML
    assert "<span>Pass pitch</span>" in HTML


def test_slice_footnote_says_which_pass_failed_instead_of_still_measuring() -> None:
    dependencies = _block("function updateDependencies", "const DRAW_SETTINGS_SCHEMA")
    assert 'passMeasurementFailure() || "Measuring every pass before Slice can run."' in (
        dependencies
    )
    assert "measure this planned centerline" not in APP

    # Lift the shipped function and run it: a pass whose size check refused it
    # supplies the footnote; passes still being measured do not.
    failure = _block("function passMeasurementFailure", "function sourceMeasurementKey")
    script = (
        'const assert = require("node:assert/strict");\n'
        "const state = { files: [] };\n"
        f"function passMeasurementFailure{failure}\n"
        """
state.files = [{ measurementStatus: "ready" }, { measurementStatus: "pending" }];
assert.equal(passMeasurementFailure(), null);
state.files = [
  { measurementStatus: "pending" },
  { measurementStatus: "error", measurementError: "Pass 2 has nothing to print." },
];
assert.equal(passMeasurementFailure(), "Pass 2 has nothing to print.");
state.files = [{ measurementStatus: "error", measurementError: null }];
assert.equal(passMeasurementFailure(), "Clayline could not measure this pass.");
console.log("ok");
"""
    )
    result = subprocess.run(["node", "-e", script], check=False, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "ok" in result.stdout
