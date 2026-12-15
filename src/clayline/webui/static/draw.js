"use strict";

// Clayline · Draw in Clay — the drawing surface's shell.
//
// Mounts the canvas, owns the four ways in and the one way out (PRD §4a), and
// is the only place an edit is written back into the studio's page list.  The
// geometry lives in draw-core.js, the pixels in draw-canvas.js and the gestures
// in draw-input.js; this file is the wiring between those three and the app,
// reached through the one narrow bridge app.js publishes (claylineDrawHost).
//
// Coordinates are BED-RELATIVE millimetres — origin at the printer work-bounds
// bottom-left, Y UP — the frame draw-core holds and the artist reads off the
// machine.  A page's own document sits on that bed at `placement`, the
// millimetre offset that mirrors where the slicer will actually put it.
//
// Drawing gestures stay local. Place and Done ask the host to measure the
// latest revision, and only the existing Slice job action builds a print.
// Keep the tools above the bed, the current gesture below it and the active
// pass's controls and live checks together in the inspector.
//
// Mirror and Repeat are ACTIONS: the gesture machine wears them as tools while
// the pointer carries one, and this file hands the pointer back the moment the
// copies land (PRD §9.4 — a repeat is applied, not live-parametric, so what it
// lays are ordinary lines the Strokes and Travels readout counts like any
// other).  Every control that cannot act right now is disabled with the reason
// beside it; none of them is ever left looking live and doing nothing.

(() => {
  const core = window.ClaylineDrawCore;
  const canvasModule = window.ClaylineDrawCanvas;
  const inputModule = window.ClaylineDrawInput;
  const host = window.claylineDrawHost;
  if (!core || !canvasModule || !inputModule || !host) return;

  const $ = (selector) => document.querySelector(selector);

  // Every string the artist reads lives here, so the charter's language is
  // checkable in one place instead of scattered through the wiring.
  const EDIT_TIP = "Edit on the bed — draw, bend and move this design's lines";
  const EDIT_LINES_TIP = "Editing keeps your changes. Undo returns the lines Clayline made.";
  const SAVE_LINES_TIP = "Saves the lines Clayline made as a new file. Your original file is not changed.";
  const FIRST_RUN_MESSAGE =
    "Draw on the bed or bring in an SVG. You can adjust the size and placement before printing.";
  const DIRTY_MESSAGE = "Design changed. Slice again before export.";

  // What a control that cannot act right now says INSTEAD of going quietly
  // dead, and what the strip says the tool in hand is waiting for.  A disabled
  // button gets no tooltip in a browser, so the reason is also written beside
  // the controls in plain sight rather than left on a hover nobody can reach.
  const NOTHING_TO_MIRROR =
    "Draw a line first — there is nothing on the bed to lay a second copy of.";
  const NOTHING_TO_REPEAT =
    "Draw a line first — there is nothing on the bed to lay around a centre.";
  const SIDES_NEED_POLYGON =
    "Pick Polygon first — this is how many sides the shape it drags onto the bed has.";
  const NOTHING_DRAWN_YET =
    "Mirror and Repeat copy lines that are already on the bed — draw one first.";
  const TOOL_HINTS = Object.freeze({
    mirror: "Drag the line to mirror across the bed — every line here is laid again on its far side.",
    repeat: "Click the bed where the centre goes; the copies land as lines you can keep drawing on.",
  });
  // The Fill button and its menu.  A fill is coil Clayline lays inside lines
  // that close round an area, the way a cup's bottom is laid inside its wall;
  // the shading on the bed says which pattern, and Slice lays the real coils.
  const NOTHING_TO_FILL =
    "Draw a closed shape on the bed first — a fill goes inside lines that close round an area.";
  const FILL_WORDS = Object.freeze({ concentric: "Concentric", rows: "Straight rows", clear: "Clear" });
  // The readout's fill rows.  The Strokes and Travels the readout predicts are
  // the drawn lines' own; a fill adds strokes and travels the slice works out,
  // so with one on the bed those two numbers say so rather than guess.
  const FILLS_COUNTED = " Fills add strokes and travels of their own; Slice job counts them exactly.";
  const FILLED_TIP =
    "Closed areas Clayline fills with coil for you. A waiting fill's area has a gap, so it prints nothing until the lines close round it again.";
  const FIX_ONE = "Round this corner";
  const fixLabel = (count) => (count > 1 ? `Round these ${count} corners` : FIX_ONE);
  const REFERENCE_UNREADABLE =
    "That photo could not be read — Reference takes a PNG, JPEG, WebP or HEIC.";

  // Mirror and Repeat are ACTIONS in a tool's clothing: the pointer carries one
  // until it lands, and then it goes back to the tool that was out.  Leaving it
  // armed would lay a second rosette on the next click that meant nothing of
  // the sort.
  const ACTION_TOOLS = new Set(["mirror", "repeat"]);

  // Which page came from a pen rather than a file, kept on the root <svg>: it
  // rides inside the SVG text so it survives save and relaunch for free, and
  // ingest ignores unknown attributes by construction (PRD §4).
  const ORIGIN_ATTR = "data-clayline-origin";
  const ORIGIN_RE = new RegExp(`${ORIGIN_ATTR}="([a-z]+)"`);

  const ORIGIN = Object.freeze({ x: 0, y: 0, scale: 1 });
  // Handed to the gesture machine between sessions: it reads the document on
  // every pointer event, and "no page open" is a document with nothing in it
  // rather than a null it would have to guard on every path.
  const NO_DOC = core.createDocument();
  const number = (value, fallback = 0) => (Number.isFinite(Number(value)) ? Number(value) : fallback);
  const round3 = (value) => Math.round(value * 1000) / 1000;

  let view = null;
  let input = null;
  let session = null;              // {index, doc, anchor, svg, created, fillBase}
  let pagesTimer = 0;
  let readoutFrame = 0;
  let trayOpen = false;            // the one disclosure the secondary tools live behind
  let reviewing = false;           // same camera, pan and zoom, no editable grips
  let shapeTool = "draw";          // what an action goes back to once it has landed
  let sharpCorners = 0;            // findings the fix is currently on offer for
  let referenceNote = "";          // why the last photo did not land, for the readout
  let arranging = false;           // the photo's handles are out and the pen is held
  let arrangeDrag = null;          // the manipulation in flight — exactly one undo step
  let arrangeLabel = "";           // the live size reading while a grip is dragged
  let arrangeCatch = null;         // the sheet that takes the pointer while arranging
  let fadeGesture = false;         // a slider drag being one undo step
  let fillMenuOpen = false;        // the Fill button's menu is showing
  let contextMenu = null;          // captures the exact line hit, never the later hover
  let fillShown = { armed: null, pattern: null };   // what the Fill button says
  let fillTally = null;            // the readout's fill counts, keyed on the file

  // The tooltip each control was shipped with, so one that goes disabled can say
  // why and get its own sentence back the moment it can act again.
  const tips = new WeakMap();

  // One parsed document per page, dropped the moment its SVG text stops
  // matching: undo hands back brand-new file objects, so nothing may be keyed
  // on object identity.
  const docs = new Map();

  /* ---------- what the rail currently says the clay will do -------------- */

  function railMm(selector) {
    const control = $(selector);
    if (!control) return NaN;
    const value = Number(control.value);
    if (!Number.isFinite(value)) return NaN;
    return control.dataset.unit === "mm" ? window.claylineUnits.toMm(value) : value;
  }

  function settings() {
    const positive = (value, fallback) => (Number.isFinite(value) && value > 0 ? value : fallback);
    const overlap = Number($("#overlap")?.value) / 100;
    return {
      tol: positive(railMm("#flattenTol"), core.DEFAULT_TOL),
      weldTol: positive(railMm("#weldTol"), core.DEFAULT_WELD_TOL),
      bead: positive(host.effectiveBeadWidth?.(), core.DEFAULT_BEAD),
      overlap: Number.isFinite(overlap) && overlap >= 0 && overlap <= 1
        ? overlap
        : core.DEFAULT_OVERLAP,
      nozzle: positive(Number($("#nozzle")?.value), core.DEFAULT_BEAD),
      kiss: Boolean($("#kiss")?.checked),
    };
  }

  // What the closed-area finder and the fills are measured with: the same
  // rail numbers the slice will use — "Follow curves within", "Join ends
  // within", the coil and the side-by-side join that set a fill's spacing —
  // and ONE set of them, handed to the pointer and the canvas too, so the
  // shading, the readout and what F says can never disagree about an area.
  //
  // Two things here are the slice's and not the drawing's.  The slice finds a
  // pass's areas and spaces their coils after the pass's Size has scaled the
  // page, so in the page's own millimetres the coil is the coil over that
  // scale: at 200% a 5 mm coil is 2.5 of them wide.  (The ends are welded
  // before the scaling, so "Join ends within" stays as typed.)  And the rail's
  // zeros are real settings: a 0% join spaces fill coils a whole coil apart,
  // and joining ends within 0 joins none — the slice reads both as typed.
  function fillOptions(feel = settings(), file = session ? host.files()[session.index] : null) {
    const weld = railMm("#weldTol");
    return {
      tol: feel.tol,
      weldTol: Number.isFinite(weld) && weld >= 0 ? weld : core.DEFAULT_WELD_TOL,
      bead: feel.bead / (file ? totalScale(file) : 1),
      overlap: feel.overlap,
    };
  }

  // Which way this pass's Straight rows run, in the page's own frame, for the
  // hatching that names them: 45° on the bed for the first pass and every
  // other one after it, 135° for the passes between — the crossing a cup's
  // bottom is laid with — turned back by the pass's own Rotate, because the
  // page is drawn here unturned.
  function fillAngleOf(file, index) {
    return (index % 2 === 0 ? 45 : 135) - number(file && file.rotation);
  }

  /* ---------- the numbers the shape tools and the repeats are driven by --- */

  // Read off the fields and pushed into the gesture machine on every change, and
  // read again on mount: the pointer and the field must never disagree about
  // what the next drag lays.
  function boundedInt(control, lo, hi, fallback) {
    const value = Math.round(Number(control ? control.value : NaN));
    if (!Number.isFinite(value)) return fallback;
    return Math.max(lo, Math.min(hi, value));
  }

  const shapeSides = () => boundedInt($("#drawSides"), 3, 12, 6);
  const repeatCount = () => boundedInt($("#drawCopies"), 2, 24, 6);

  // Null is what an emptied field means: each corner takes the widest bend its
  // own lines have room for, which is what the fix offers before the artist
  // types a number of their own.
  function cornerRadius() {
    const field = $("#drawCornerRadius");
    const value = field ? railMm("#drawCornerRadius") : NaN;
    return Number.isFinite(value) && value > 0 ? value : null;
  }

  // The real bed, from the selected printer's work bounds — the canvas can draw
  // it before any slice exists because the client already holds the profile.
  function bedSize() {
    const profile = host.profile();
    const bounds = profile && profile.work_bounds;
    if (bounds) {
      return { width: bounds.max_x - bounds.min_x, height: bounds.max_y - bounds.min_y };
    }
    // Profile metadata unavailable (the local route failed): fall back to the
    // open document's own page so the drawing is still to scale, and say
    // nothing about a bed we cannot vouch for.
    const doc = session ? session.doc : null;
    return { width: doc ? doc.width : 0, height: doc ? doc.height : 0 };
  }

  /* ---------- placement: what is drawn is what prints -------------------- */

  // emit_job re-anchors every page on the bed centre at slice time
  // (stack.py:279-292), so authored coordinates are discarded and only the
  // design's bounding-box centre and its nudge survive.  Writing
  // nudge = centre − (W/2, H/2) puts the drawing back exactly where it was
  // drawn — verified against the real layout at six positions across the bed,
  // 0.000000 mm error.
  //
  // Like stack._layout_stack_job, align matching physical pages by their SVG
  // frame. With different pages or a single pass use the rotated artwork.
  // Rotation is about the origin here. Subtracting the rotated anchor cancels
  // the choice of pivot, leaving the same translation as the print planner.
  function sharedFrames(feel) {
    if (!host.sharedFrame?.()) return false;
    let first;
    return host.files().every((file, index) => {
      const doc = docFor(index, file, feel);
      if (!(doc.width > 0 && doc.height > 0)) return false;
      const scale = totalScale(file);
      const angle = number(file.rotation) * Math.PI / 180;
      const c = Math.abs(Math.cos(angle)) * scale;
      const s = Math.abs(Math.sin(angle)) * scale;
      const w = doc.width * c + doc.height * s;
      const h = doc.height * c + doc.width * s;
      if (!first) first = { w, h };
      return Math.abs(first.w - w) <= 1e-9 && Math.abs(first.h - h) <= 1e-9;
    });
  }

  function placedAnchor(doc, file, feel, shared = sharedFrames(feel)) {
    const rad = (number(file.rotation) % 360) * Math.PI / 180;
    const cos = Math.cos(rad);
    const sin = Math.sin(rad);
    if (shared) {
      return { x: (doc.width * cos - doc.height * sin) / 2,
        y: (doc.width * sin + doc.height * cos) / 2 };
    }
    if (!rad) return core.documentBounds(doc, feel.tol)?.center || null;
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (const stroke of doc.strokes) {
      for (const p of core.flattenStroke(stroke, feel.tol).pts) {
        const x = p.x * cos - p.y * sin;
        const y = p.x * sin + p.y * cos;
        minX = Math.min(minX, x);
        minY = Math.min(minY, y);
        maxX = Math.max(maxX, x);
        maxY = Math.max(maxY, y);
      }
    }
    return Number.isFinite(minX) ? { x: (minX + maxX) / 2, y: (minY + maxY) / 2 } : null;
  }

  // Schema-2 sizing has one authority: absolute requested Size divided by the
  // backend's untransformed planned longest side. The drawing surface never
  // substitutes its own XML/document bounds for that divisor.
  function totalScale(file) {
    const size = Number(file.sizeMm);
    // Editing invalidates the measurement until Place or Done. Keep the previous
    // measured scale under the pointer until the new measurement arrives.
    const source = Number(file.sourceLongestMm) ||
      (session && file === host.files()[session.index] && file.svg === session.svg
        ? session.sourceLongestMm : null);
    return Number.isFinite(size) && size > 0 && Number.isFinite(source) && source > 0
      ? size / source
      : 1;
  }

  // Where this page's own millimetres sit on the bed.  Held stable across an
  // edit by the pin in commit(); re-derived here whenever the artist types a
  // Nudge X/Y, which moves the page under them — correct, and visible.
  function placementOf(file, anchor, box) {
    if (!anchor) return ORIGIN;
    const scale = totalScale(file);
    // Both the renderer and the pointer use bed = (point + offset) * scale.
    return {
      x: (box.width / 2 + number(file.nudgeX)) / scale - anchor.x,
      y: (box.height / 2 + number(file.nudgeY)) / scale - anchor.y,
      scale,
      anchor,
      turn: file.rotation ? { degrees: file.rotation, cx: 0, cy: 0 } : null,
    };
  }

  /* ---------- the whole drawing, in print units ------------------------- */

  function resizing() {
    return !reviewing && input?.activeTool() === "resize";
  }

  // A project or a restored undo step may have a requested size but no
  // measurement yet. Editing at 1:1 in that interval would permanently
  // change the size of every surviving line. Place can already wait for
  // the engine, so keep the requested tool ready until the size is known.
  function needsScale() {
    return Boolean(session?.file.sizePinned && session.file.sizeMm > 0
      && !(session.file.sourceLongestMm > 0 || session.sourceLongestMm > 0)
      && lineCount(session.doc) > 0 && host.measurePass);
  }

  function resizeFrame() {
    const file = session && host.files()[session.index];
    if (reviewing || file?.measurementStatus !== "ready") return null;
    if (!session.frame) session.frame = core.boundsFrame(core.documentBounds(session.doc, settings().tol));
    return session.frame;
  }

  function sizeHint(text, warn = false) {
    const hint = $("#drawSizeHint");
    if (hint.textContent !== text) hint.textContent = text;
    hint.classList.toggle("is-warning", warn);
  }

  function showDimensions(file) {
    const ready = file?.measurementStatus === "ready";
    const units = window.claylineUnits;
    const unit = units.label();
    $("#drawSizeUnit").textContent = `(${unit})`;
    for (const [field, source] of [
      [$("#drawSizeWidth"), file?.sourceWmm], [$("#drawSizeHeight"), file?.sourceHmm],
    ]) {
      field.disabled = !ready || !(source > 0);
      if (field !== document.activeElement) {
        field.value = ready ? String(round3(units.fromMm(source * totalScale(file)))) : "";
      }
    }
    for (const [id, value] of [["#drawOffsetX", file?.nudgeX], ["#drawOffsetY", file?.nudgeY],
      ["#drawTurn", file?.rotation]]) {
      const field = $(id);
      field.disabled = !ready;
      if (field !== document.activeElement) {
        field.value = String(round3(id === "#drawTurn" ? number(value) : units.fromMm(number(value))));
      }
    }
    $("#drawCenterButton").disabled = !ready || (!file.nudgeX && !file.nudgeY);
    $("#drawFitButton").disabled = !ready || !host.fitSize(file);
    if (!ready) {
      sizeHint(file?.measurementError || "Measuring the drawing…", Boolean(file?.measurementError));
      return;
    }
    const box = bedSize();
    const at = placementOf(file, session.anchor, box);
    const off = overhang(session.doc, at, box, settings().tol);
    sizeHint(off > 0 ? `Up to ${units.fmt(off)} beyond the bed. Move or resize the drawing.`
      : "Width and height stay in proportion. Offsets start at the bed centre.", off > 0);
  }

  // Only the preview changes during a drag. On release the host writes the
  // same absolute size and offsets as the Passes fields, in one history step.
  function placePass(change, commit = false) {
    const file = session && host.files()[session.index];
    if (!file || file.measurementStatus !== "ready") return;
    const next = { ...file };
    if (change?.factor != null) {
      const scale = Math.min(100, Math.max(0.01, totalScale(file) * change.factor));
      next.sizeMm = scale * file.sourceLongestMm;
    } else if (change) {
      next.nudgeX = round3(number(file.nudgeX) + change.dx);
      next.nudgeY = round3(number(file.nudgeY) + change.dy);
    }
    if (commit) {
      const refusal = host.placePass(file, next);
      if (!refusal) return;
      placePass(null);
      sizeHint(refusal, true);
      return;
    }
    const placement = placementOf(next, session.anchor, bedSize());
    view.setScene({ placement, nozzle: settings().nozzle / placement.scale });
    showDimensions(next);
  }

  function showSettings() {
    const panel = $("#drawInspector");
    if ($("#tilesWorkspace").classList.contains("inspector-collapsed")) {
      panel.querySelector("[data-inspector-toggle]")?.click();
    }
    panel.scrollTop = 0;
  }

  function frameDrawing(file) {
    view.camera.fit();
    // Leave all four grips in reach, including for oversized or turned art.
    const frame = core.boundsFrame(core.documentBounds(session.doc, settings().tol));
    if (!frame) return;
    const box = bedSize();
    const at = placementOf(file, session.anchor, box);
    let k = 1;
    for (const corner of frame.corners) {
      const p = canvasModule.pagePoint(at, corner);
      k = Math.min(k, box.width / Math.abs(2 * p.x - box.width),
        box.height / Math.abs(2 * p.y - box.height));
    }
    if (k < 1) view.camera.fit(k);
  }

  function chooseTool(tool) {
    if (!input || !session) return;
    closeContextMenu();
    if (needsScale() && tool !== "resize") {
      session.afterMeasure = tool;
      if (resizing()) return;
      tool = "resize";
    } else {
      session.afterMeasure = null;
    }
    setArrange(false);
    setFillMenu(false);
    $("#drawTransformError").hidden = true;
    reviewing = tool === "review";
    // Done parks the pointer in Place with no frame. Remember the last tool
    // so Edit drawing goes straight back to the user's work.
    if (!reviewing) shapeTool = tool;
    input.setTool(reviewing ? "resize" : shapeTool, { keepSelection: reviewing });
    input.refreshPass();
    const check = reviewing || shapeTool === "resize";
    if (check || tool === "polygon" || tool === "move") showSettings();
    if (check) {
      setTray(false);
      const file = host.files()[session.index];
      host.holdLayoutCheck(false);
      if (file.measurementStatus !== "ready") session.measuring = host.measurePass(file);
      if (!reviewing && !needsScale()) frameDrawing(file);
    } else {
      host.holdLayoutCheck(true);
    }
    syncHeader();
    syncReadout();
    $("#drawCanvas").focus?.({ preventScroll: true });
  }

  async function fitDrawing() {
    if (!session) return;
    const file = host.files()[session.index];
    if (!resizing()) chooseTool("resize");
    const svg = file.svg;
    if (file.measurementStatus !== "ready") await session.measuring;
    if (!session || host.files()[session.index] !== file || file.svg !== svg || !resizing()) return;
    const sizeMm = host.fitSize(file);
    if (!sizeMm) return sizeHint(file.measurementError || "This drawing cannot fit with a margin.", true);
    const refusal = host.placePass(file, { sizeMm, nudgeX: 0, nudgeY: 0 });
    if (refusal) sizeHint(refusal, true);
    else view.camera.fit();
  }

  /* ---------- the reference: a photo to trace over ------------------------ */

  // One photo per pass, a digital lightbox: it fades under the lines and never
  // prints — the slice request builder maps pass fields explicitly and leaves
  // it out.  Placement rides in the pass ({image_id, x, y, width_mm,
  // rotation_deg, opacity}, bed millimetres of the photo's centre); the pixels
  // live in the reference store, never in the settings envelope.
  const REFERENCE_TYPES = new Set([
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/heic",
    "image/heif",
  ]);
  // A dragged HEIC file's MIME type is inconsistent across platforms (often
  // empty), so a drop also matches on extension.
  const REFERENCE_EXTENSIONS = /\.(png|jpe?g|webp|heic|heif)$/i;

  // The packaged app's native picker filters by this one-shot marker — the
  // Swift delegate reads and clears it before presenting the panel, so the
  // photo formats are selectable there; the input's accept list does the
  // same job in an ordinary browser.
  function openReferencePicker() {
    document.body.dataset.claylineFileRequest = "reference-photo";
    $("#drawReferenceInput")?.click();
  }

  function referenceImageFrom(dataTransfer) {
    const files = dataTransfer ? dataTransfer.files : null;
    if (!files) return null;
    for (const file of files) {
      if (REFERENCE_TYPES.has(file.type) || REFERENCE_EXTENSIONS.test(file.name || "")) {
        return file;
      }
    }
    return null;
  }

  function activeReference() {
    const file = session ? host.files()[session.index] : null;
    return file && file.reference ? file.reference : null;
  }

  // One change is one undo step, and no dirty mark: the photo never prints,
  // so the sliced result is exactly as valid after the swap as before it.
  function setActiveReference(reference) {
    const file = session ? host.files()[session.index] : null;
    if (!file) return false;
    host.beginGesture();
    file.reference = reference || null;
    host.endGesture();
    syncScene();
    // A photo that just left takes its handles with it, and one that just
    // arrived hands the strip its fade.
    syncArrange();
    return true;
  }

  const removeActiveReference = () => setActiveReference(null);

  // Importing is async (decode, shrink, store); the gesture wraps only the
  // placement write, so one photo lands as one undo step.
  function placeReference(imageFile) {
    if (!session) return;
    const store = window.ClaylineReferenceStore;
    if (!store) return;
    const target = session;
    referenceNote = "";
    store.importImage(imageFile).then((imported) => {
      if (session !== target || host.files()[session.index] !== target.file) return;
      if (input.activeTool() === "resize") chooseTool("draw");
      showSettings();
      const box = bedSize();
      if (!(box.width > 0 && box.height > 0)) return;
      setActiveReference({
        image_id: imported.imageId,
        x: round3(box.width / 2),
        y: round3(box.height / 2),
        width_mm: round3(box.width * 0.6),
        rotation_deg: 0,
        opacity: 0.4,
      });
      scheduleReadout();
      // A photo just placed is a photo about to be arranged: its handles come
      // out at once — unless the pen is mid-line, which owns the bed. Press
      // Reference again any time to bring them back.
      if (!input || !input.isChaining()) setArrange(true);
    }).catch(() => {
      if (session !== target) return;
      referenceNote = REFERENCE_UNREADABLE;
      scheduleReadout();
    });
  }

  // What the canvas needs to draw the active pass's photo: placement from the
  // pass, pixels from the store.  While the bitmap is still loading the canvas
  // draws nothing; the store re-syncs the scene the moment it lands.
  function referenceScene(file) {
    const ref = file ? file.reference : null;
    if (!ref) return null;
    const store = window.ClaylineReferenceStore;
    return {
      bitmap: store ? store.bitmap(ref.image_id, () => syncScene()) : null,
      x: ref.x,
      y: ref.y,
      widthMm: ref.width_mm,
      rotationDeg: ref.rotation_deg,
      opacity: ref.opacity,
      handles: arranging,
      label: arranging && arrangeDrag && arrangeLabel ? arrangeLabel : null,
    };
  }

  /* ---------- arranging the reference ------------------------------------ */

  // While the photo's handles are out, a transparent sheet over the canvas
  // takes every pointer: a drag lands on the photo and can never draw a line,
  // and outside this mode the photo is completely inert — the pen never
  // fights it.  It is a mode the Reference button toggles, the same one-press
  // lifecycle Mirror and Repeat wear, and entering or leaving it is never an
  // undo step.  The photo's placement stays BED millimetres (its centre), so
  // none of these gestures subtracts the active page's own offset.
  const HANDLE_HIT_PX = 12;        // a grip's target, screen pixels at any zoom
  const ROTATE_LIFT_PX = Number(canvasModule.REFERENCE_ROTATE_LIFT_PX) || 26;
  const ROTATE_SNAP_DEG = 4;       // the turn settles square within this
  const MIN_REFERENCE_MM = 5;      // a photo can shrink no further than this wide
  const ARRANGE_CURSORS = Object.freeze({ move: "move", scale: "nwse-resize", rotate: "grab" });

  // The photo's frame for hit-testing.  Nothing to grab until the bitmap is
  // drawable: a grip the artist cannot see must not eat a press.
  function referenceGeometry() {
    const ref = activeReference();
    if (!ref || !(ref.width_mm > 0)) return null;
    const store = window.ClaylineReferenceStore;
    const bitmap = store ? store.bitmap(ref.image_id, () => syncReference()) : null;
    if (!bitmap || !(bitmap.width > 0)) return null;
    return { ref, aspect: bitmap.height / bitmap.width };
  }

  // The light half of syncScene: only the photo changed, so only the photo's
  // scene key is merged — a drag must not re-derive every ghost per move.
  function syncReference() {
    if (!view) return;
    view.setScene({
      reference: referenceScene(session ? host.files()[session.index] : null),
    });
  }

  // clientX/clientY minus the element rect — the only mapping that survives
  // page zoom and devicePixelRatio != 1, exactly as the canvas reads it.
  function arrangePoint(event) {
    const rect = arrangeCatch.getBoundingClientRect();
    return view.camera.toMM(event.clientX - rect.left, event.clientY - rect.top);
  }

  const bearingDeg = (ref, p) => (Math.atan2(p.y - ref.y, p.x - ref.x) * 180) / Math.PI;

  // The turn settles onto the square within ROTATE_SNAP_DEG, and reads back in
  // the half-turn-friendly range so 350° never stands where -10° is meant.
  function snapSquare(deg) {
    let turn = ((deg % 360) + 360) % 360;
    const square = Math.round(turn / 90) * 90;
    if (Math.abs(turn - square) <= ROTATE_SNAP_DEG) turn = square % 360;
    if (turn > 180) turn -= 360;
    return round3(turn);
  }

  // What is under the pointer, in the photo's own frame: the rotate grip wins
  // over a corner, a corner over the body — the same near-thing-first
  // precedence the anchors keep — and every radius is screen pixels through
  // the live camera, so the targets hold their size at any zoom.
  function arrangeHit(p) {
    const geo = referenceGeometry();
    if (!geo) return null;
    const ref = geo.ref;
    const rad = (ref.rotation_deg * Math.PI) / 180;
    const cos = Math.cos(rad);
    const sin = Math.sin(rad);
    const dx = p.x - ref.x;
    const dy = p.y - ref.y;
    const lx = dx * cos + dy * sin;
    const ly = dy * cos - dx * sin;
    const grip = view.camera.mm(HANDLE_HIT_PX);
    const cx = ref.width_mm / 2;
    const cy = (ref.width_mm * geo.aspect) / 2;
    if (Math.hypot(lx, ly - (cy + view.camera.mm(ROTATE_LIFT_PX))) <= grip) {
      return { kind: "rotate", aspect: geo.aspect, p };
    }
    if (Math.hypot(Math.abs(lx) - cx, Math.abs(ly) - cy) <= grip) {
      return { kind: "scale", aspect: geo.aspect, p };
    }
    if (Math.abs(lx) <= cx && Math.abs(ly) <= cy) {
      return { kind: "move", aspect: geo.aspect, p };
    }
    return null;
  }

  // The live reading while a grip is held, through the unit toggle so it says
  // inches when the studio does.  A turn carries its degrees beside the size.
  function arrangeReadout(ref, drag) {
    const units = window.claylineUnits;
    const size = `${units.fmtBare(ref.width_mm)} × ${units.fmt(ref.width_mm * drag.aspect)}`;
    if (drag.kind !== "rotate") return size;
    return `${size} · ${Math.round(((ref.rotation_deg % 360) + 360) % 360) % 360}°`;
  }

  // A cancelled manipulation puts the photo back exactly where the press found
  // it and commits nothing: the flush finds an unchanged snapshot, and history
  // keeps no step for it.
  function cancelArrangeDrag() {
    const drag = arrangeDrag;
    if (!drag) return;
    arrangeDrag = null;
    arrangeLabel = "";
    if (arrangeCatch) {
      try { arrangeCatch.releasePointerCapture(drag.pointerId); } catch { /* released */ }
      arrangeCatch.style.cursor = "default";
    }
    if (drag.kind === "pan") return;
    const ref = activeReference();
    if (ref && drag.was) Object.assign(ref, drag.was);
    host.endGesture();
    syncReference();
    scheduleReadout();
  }

  function onArrangeDown(event) {
    if (!arranging || !session || !view || arrangeDrag) return;
    // The middle button still pans, exactly as it does on the canvas below.
    if (event.button === 1) {
      arrangeDrag = { kind: "pan", pointerId: event.pointerId, lastX: event.clientX, lastY: event.clientY };
      try { arrangeCatch.setPointerCapture(event.pointerId); } catch { /* synthetic pointer */ }
      arrangeCatch.style.cursor = "grabbing";
      return;
    }
    if (event.button !== 0) return;
    const ref = activeReference();
    const hit = ref ? arrangeHit(arrangePoint(event)) : null;
    if (!hit) return;
    const drag = {
      kind: hit.kind,
      pointerId: event.pointerId,
      aspect: hit.aspect,
      // What a cancel puts back, field by field.
      was: { ...ref },
    };
    if (hit.kind === "move") {
      drag.grabX = hit.p.x - ref.x;
      drag.grabY = hit.p.y - ref.y;
    } else if (hit.kind === "rotate") {
      // Grabbing the grip must not jerk the photo to the pointer: the turn is
      // measured from where the press found it.
      drag.grip = bearingDeg(ref, hit.p) - ref.rotation_deg;
    }
    arrangeDrag = drag;
    // One manipulation is one undo step: the gesture opens on the press and
    // the settled writer flushes exactly once on the release.
    host.beginGesture();
    try { arrangeCatch.setPointerCapture(event.pointerId); } catch { /* synthetic pointer */ }
    arrangeCatch.style.cursor = ARRANGE_CURSORS[hit.kind];
  }

  function onArrangeMove(event) {
    if (!arranging || !view || !arrangeCatch) return;
    const drag = arrangeDrag;
    if (!drag) {
      const p = arrangePoint(event);
      showCursor(p);
      const hit = arrangeHit(p);
      arrangeCatch.style.cursor = hit ? ARRANGE_CURSORS[hit.kind] : "default";
      return;
    }
    if (event.pointerId !== drag.pointerId) return;
    if (drag.kind === "pan") {
      view.camera.panBy(event.clientX - drag.lastX, event.clientY - drag.lastY);
      drag.lastX = event.clientX;
      drag.lastY = event.clientY;
      return;
    }
    const ref = activeReference();
    if (!ref) return;
    const p = arrangePoint(event);
    showCursor(p);
    if (drag.kind === "move") {
      ref.x = round3(p.x - drag.grabX);
      ref.y = round3(p.y - drag.grabY);
    } else if (drag.kind === "scale") {
      // A corner holds its own distance from the centre, and the aspect never
      // moves: uniform, always — d = (w/2)·hypot(1, aspect), solved for w.
      const spread = Math.hypot(p.x - ref.x, p.y - ref.y);
      ref.width_mm = round3(Math.max(MIN_REFERENCE_MM, (2 * spread) / Math.hypot(1, drag.aspect)));
    } else {
      ref.rotation_deg = snapSquare(bearingDeg(ref, p) - drag.grip);
    }
    arrangeLabel = arrangeReadout(ref, drag);
    syncReference();
    scheduleReadout();
  }

  function onArrangeUp(event) {
    const drag = arrangeDrag;
    if (!drag || event.pointerId !== drag.pointerId) return;
    arrangeDrag = null;
    arrangeLabel = "";
    if (arrangeCatch) {
      try { arrangeCatch.releasePointerCapture(drag.pointerId); } catch { /* released */ }
      arrangeCatch.style.cursor = "default";
    }
    if (drag.kind === "pan") return;
    // The release closes the undo step; a press that moved nothing flushes an
    // unchanged snapshot and history keeps no step for it.
    host.endGesture();
    syncReference();
    scheduleReadout();
  }

  function onArrangeCancel(event) {
    const drag = arrangeDrag;
    if (!drag || (event && event.pointerId !== drag.pointerId)) return;
    cancelArrangeDrag();
  }

  // Escape puts a held grip back, then puts the handles away; the keys that
  // edit lines never reach the suspended gesture machine underneath.  Capture
  // phase, so this reads the key before the machine's own window listener.
  function onArrangeKeydown(event) {
    if (!arranging) return;
    const el = event.target;
    if (el instanceof Element && el.closest("input, textarea, select, [contenteditable]")) return;
    if (event.key === "Escape") {
      event.stopPropagation();
      if (arrangeDrag) cancelArrangeDrag();
      else setArrange(false);
      return;
    }
    // F too: the sheet has the pointer, so the bed's own idea of where the
    // pointer is has gone stale, and a fill must never land where it is not.
    if (event.key === "Backspace" || event.key === "Delete" || event.key === "Enter"
      || event.key === "f" || event.key === "F") {
      event.stopPropagation();
    }
  }

  // The mode switch itself: never an undo step, and never left half-on — the
  // sweep below recomputes everything the mode touches from current state.
  function setArrange(open) {
    const want = Boolean(open) && Boolean(session) && Boolean(activeReference());
    // A dropped photo needs its own handles and controls.
    if (want && (resizing() || reviewing || input?.activeTool() === "move")) chooseTool("draw");
    if (want === arranging) {
      syncArrange();
      return;
    }
    if (!want) cancelArrangeDrag();
    arranging = want;
    // The photo owns the pointer while it is being arranged.
    if (arranging) {
      setTray(false);
      setFillMenu(false);
      input?.armFill(null);
    }
    syncArrange();
    syncControls();
    syncReference();
  }

  // ONE sweep of everything arrange mode touches, exactly as syncControls
  // sweeps the tray's controls — run after ANY change, so a photo undone away
  // mid-arrange can never leave its handles out.
  function syncArrange() {
    if (arranging && !(session && activeReference())) {
      cancelArrangeDrag();
      arranging = false;
    }
    const strip = $("#drawArrangeStrip");
    if (strip) strip.hidden = !arranging;
    if (arrangeCatch) {
      arrangeCatch.hidden = !arranging;
      if (!arranging) arrangeCatch.style.cursor = "default";
    }
    // The Reference button reads pressed while the handles are out — the same
    // aria-pressed lifecycle Mirror and Repeat wear.
    $("#drawReferenceButton")?.setAttribute("aria-pressed", String(arranging));
    const fade = $("#drawArrangeFade");
    const ref = activeReference();
    if (fade && ref && !fadeGesture) {
      const shown = String(Math.round(ref.opacity * 100));
      if (fade.value !== shown) fade.value = shown;
    }
  }

  /* ---------- documents -------------------------------------------------- */

  function docFor(index, file, feel) {
    const cached = docs.get(index);
    if (cached && cached.svg === file.svg) return cached.doc;
    const doc = core.fromSVG(file.svg, { tol: feel.tol });
    docs.set(index, { svg: file.svg, doc });
    return doc;
  }

  function editable(doc, file) {
    // An empty page made here is still a valid place to draw. For a foreign
    // file, no readable paths means we cannot safely rewrite the source.
    return !doc.hasUnexpandedUse && (doc.strokes.length > 0 || Boolean(originOf(file.svg)));
  }

  function originOf(svg) {
    const match = ORIGIN_RE.exec(String(svg || ""));
    return match ? match[1] : "";
  }

  function withOrigin(svg, origin) {
    return svg.replace("<svg ", `<svg ${ORIGIN_ATTR}="${origin}" `);
  }

  // Keep the converted mark across edits so reopen, Undo and the suggested
  // filename still recognise lines made by Clayline.
  function isConverted(svg) {
    return Boolean(window.ClaylineShapeLines?.isConverted(svg));
  }

  function withConverted(svg) {
    return svg.replace("<svg ", '<svg data-clayline-converted="1" ');
  }

  function nextDrawingName(files) {
    let highest = 0;
    for (const file of files) {
      const match = /^drawing-(\d+)\.svg$/i.exec(String(file.name || ""));
      if (match) highest = Math.max(highest, Number(match[1]));
    }
    return `drawing-${highest + 1}.svg`;
  }

  /* ---------- the canvas ------------------------------------------------- */

  function mount() {
    const canvas = $("#drawCanvas");
    if (!canvas) return false;
    if (!view) view = canvasModule.createCanvasView(canvas, { core, tol: settings().tol });
    if (input) return true;
    // A brand-new machine is holding the Lines tool, so what an action hands the
    // pointer back to starts there too.
    shapeTool = "draw";
    input = inputModule.createInput({
      canvas,
      view,
      doc: () => (session ? session.doc : NO_DOC),
      actions: {
        // Fires many times per drag; the host coalesces.  No markDirty here —
        // a half-finished drag is not an undo step and must not reach the
        // planner's staleness token.
        onDocChanged() {
          host.beginGesture();
          scheduleReadout();
        },
        onCommit(_label, { draft = false, motion = null, deletion = null } = {}) {
          // One point makes no printable line. Starting it or discarding it
          // must not replace an untouched import or change its placement.
          if (draft) host.endGesture();
          else commit(motion, deletion);
        },
        // A cancelled drag put the drawing back as it was: it ends its
        // gesture, recording nothing new, so the next change is a step again.
        onCancel() { host.endGesture(); },
        passFrame: resizeFrame,
        placePass,
        enterMove() {
          if (!session || reviewing || arranging || !lineCount(session.doc)) return false;
          chooseTool("move");
          return input.activeTool() === "move";
        },
        shapeVersion: () => session && host.shapeVersion?.(session.file),
        onTransformChange() {
          if (!session || !input) return;
          syncDelete();
          if (input.activeTool() === "draw") syncToolGuide("draw");
          if (input.activeTool() !== "move") return;
          $("#drawTransformError").hidden = true;
          syncTransform();
          syncToolGuide("move");
        },
        exitResize() { if (!reviewing) chooseTool("draw"); },
        exitAction: () => { input.setTool(shapeTool); syncControls(); },
        // What the Fill button shows: the pattern the pointer is armed
        // with, or else the fill of the area under it.
        onFillState(state) { syncFillButton(state); },
        onChainChange() { syncControls(); },
      },
      settings() {
        const feel = settings();
        const box = bedSize();
        return {
          tol: feel.tol,
          weldTol: feel.weldTol,
          bead: feel.bead,
          // The hole the clay comes out of caps how wide a rounded corner can
          // be, so the corner fix reads the same nozzle the findings do.
          nozzle: feel.nozzle,
          overlap: feel.overlap,
          snap: true,
          placement: session ? placementOf(host.files()[session.index] || {}, session.anchor, box) : ORIGIN,
          fill: fillOptions(feel),
        };
      },
    });
    // The fields exist before the machine does, so what they say is pushed in
    // once on mount rather than waiting for the artist to touch them.
    input.setShapeSides(shapeSides());
    input.setRepeatCount(repeatCount());
    input.setCornerRadius(cornerRadius());
    // Read-only: the millimetre under the pointer, for the readout.  The
    // gesture machine owns everything else about this canvas.
    canvas.addEventListener("pointermove", onCanvasPointerMove);
    canvas.addEventListener("pointerleave", onCanvasPointerLeave);
    return true;
  }

  function onCanvasPointerMove(event) {
    if (!view) return;
    const rect = event.currentTarget.getBoundingClientRect();
    // clientX/clientY minus the element rect, never offsetX/offsetY — the only
    // mapping that survives page zoom and devicePixelRatio != 1 (PRD §7).
    showCursor(view.camera.toMM(event.clientX - rect.left, event.clientY - rect.top));
  }

  function onCanvasPointerLeave() {
    showCursor(null);
  }

  // A hover shouldn't recompute continuity or announce checks to screen readers.
  function showCursor(p) {
    const units = window.claylineUnits;
    const text = p ? `X ${units.fmtBare(p.x, 0)}   Y ${units.fmt(p.y, 0)}` : "";
    const el = $("#drawCursor");
    if (el.textContent !== text) el.textContent = text;
  }

  function syncScene() {
    if (!view) return;
    const feel = settings();
    const box = bedSize();
    const files = host.files();
    const ghosts = [];
    const shared = sharedFrames(feel);
    files.forEach((file, index) => {
      if (session && index === session.index) return;
      const doc = docFor(index, file, feel);
      ghosts.push({ doc, placement: placementOf(file, placedAnchor(doc, file, feel, shared), box) });
    });
    const active = session ? host.files()[session.index] : null;
    const placement = session && active ? placementOf(active, session.anchor, box) : ORIGIN;
    view.setScene({
      doc: session ? session.doc : null,
      ghosts,
      placement,
      bead: feel.bead,
      nozzle: feel.nozzle / placement.scale,
      bedWidth: box.width,
      bedHeight: box.height,
      reference: referenceScene(active),
      tol: feel.tol,
      fill: fillOptions(feel),
      fillAngle: session && active ? fillAngleOf(active, session.index) : 45,
    });
  }

  /* ---------- the readout ------------------------------------------------ */

  function scheduleReadout() {
    if (readoutFrame) return;
    readoutFrame = window.requestAnimationFrame(() => {
      readoutFrame = 0;
      syncReadout();
    });
  }

  // Maximum physical overhang of the path, independent of how densely
  // the curves were sampled. The inspector labels this as a drawing check.
  function overhang(doc, placement, box, tol) {
    if (!(box.width > 0 && box.height > 0)) return 0;
    let beyond = 0;
    for (const stroke of doc.strokes) {
      for (const p of core.flattenStroke(stroke, tol).pts) {
        const { x, y } = canvasModule.pagePoint(placement, p);
        beyond = Math.max(beyond, -x, -y, x - box.width, y - box.height);
      }
    }
    return beyond > 1e-6 ? beyond : 0;
  }

  // How many fills the drawing holds, how many wait for their area to close,
  // and how many will lay clay — read off the drawing as it was last WRITTEN:
  // the file's text is the key, so a drag in flight never remeasures the
  // areas a frame at a time.  The counts move when the edit lands, which is
  // when the fills have followed it.  Null when there is no fill at all.
  function tallyFills(doc, feel) {
    if (!Array.isArray(doc.fills) || !doc.fills.length) return null;
    const options = fillOptions(feel);
    const key = [session.svg, options.tol, options.weldTol, options.bead, options.overlap].join("|");
    if (fillTally && fillTally.doc === doc && fillTally.key === key) return fillTally.counts;
    const counts = { filled: 0, waiting: 0, laying: 0 };
    for (const shade of core.classifyFills(doc, options)) {
      if (shade.status === "waiting") {
        counts.waiting += 1;
      } else if (shade.status === "filled") {
        counts.filled += 1;
        if (!shade.narrow) counts.laying += 1;
      }
    }
    fillTally = { doc, key, counts };
    return counts;
  }

  function readoutRow(label, value, title, warn) {
    const row = document.createElement("div");
    if (warn) row.className = "is-warning";
    row.title = title;
    const key = document.createElement("span");
    key.className = "k";
    key.textContent = label;
    const amount = document.createElement("span");
    amount.className = "v";
    amount.textContent = String(value);
    row.append(key, amount);
    return row;
  }

  function lineCount(doc) {
    // The first click of an open chain is a point. It has no printable path yet.
    return doc.strokes.reduce((n, stroke) => n + (stroke.pts.length > 1 ? 1 : 0), 0);
  }

  function syncReadout() {
    const panel = $("#drawReadoutRows");
    if (!panel) return;
    if (!session) {
      panel.replaceChildren();
      delete panel.dataset.key;
      sharpCorners = 0;
      syncControls();
      return;
    }
    const feel = settings();
    const box = bedSize();
    const file = host.files()[session.index];
    const doc = session.doc;
    const lines = lineCount(doc);
    const placement = placementOf(file || {}, session.anchor, box);
    // While editing, estimate locally. The size check already plans every
    // source, including joins and splits the canvas cannot predict.
    const measured = host.pathCounts?.(file);
    const chain = measured || core.continuity(doc, {
      bead: feel.bead / placement.scale,
      overlap: feel.overlap,
      weldTol: feel.weldTol,
      tol: feel.tol,
      kiss: feel.kiss,
    });
    let tight = 0;
    let corners = 0;
    for (const stroke of doc.strokes) {
      const found = core.findings(stroke, { nozzle: feel.nozzle / placement.scale });
      tight += found.tight.length;
      corners += found.corners.length;
    }
    const off = overhang(doc, placement, box, feel.tol);
    const fit = $("#drawFitWarning");
    if (fit) fit.hidden = !off || arranging || resizing();
    // A fill that will lay clay adds strokes and travels only the slice works
    // out, so those two rows say "+ fills" rather than claim a number they
    // cannot predict.  With no fill on the bed every row is what it was.
    const fills = tallyFills(doc, feel);
    const plus = fills && fills.laying ? " + fills" : "";
    const counted = plus ? FILLS_COUNTED : "";

    const rows = [
      readoutRow("Strokes", plus ? `${chain.strokes}${plus}` : chain.strokes,
        "Continuous strokes this design prints as — 1 means it draws without stopping." + counted),
      readoutRow("Travels", plus ? `${chain.travels}${plus}` : chain.travels,
        "Non-printing hops between strokes. Paste printers ooze during travels — fewer is better." + counted),
      readoutRow("Lines drawn", lines,
        "Separate lines in this drawing. Lines that touch still print as one stroke."),
    ];
    if (fills) {
      rows.push(readoutRow("Filled areas",
        fills.waiting ? `${fills.filled} · ${fills.waiting} waiting` : fills.filled,
        FILLED_TIP, fills.waiting > 0));
    }
    if (tight) {
      rows.push(readoutRow("Curves too tight", tight,
        "The bead can't follow a bend this sharp cleanly — soften the curve or fit a smaller nozzle.", true));
    }
    if (corners) {
      rows.push(readoutRow("Sharp corners", corners,
        "The head stops dead and pivots here, and clay piles up. Ease the angle or round the corner.", true));
    }
    if (off) {
      rows.push(readoutRow("Off the bed", window.claylineUnits.fmt(off),
        "Clay laid outside the work area never prints. Move the design onto the bed.", true));
    }
    const warnings = tight + corners + (off ? 1 : 0) + (fills?.waiting || 0);
    $("#drawCheckBadge").hidden = !warnings;
    $("#drawCheckBadge").textContent = String(warnings);
    $("#drawCheckBadge").title = "Drawing checks that need attention";
    const summary = !lines ? "Draw a line or shape to check its path."
      : off ? "Part of the drawing is outside the bed. Move it or reduce its size."
      : tight ? "Soften the highlighted bends or use a smaller nozzle."
      : corners ? "Rounding sharp corners helps keep clay from piling up."
      : fills?.waiting ? "Close gaps in the dashed outlines to print their fills."
      : plus ? "Slice the job to include the paths inside filled areas."
      : chain.travels ? "Connecting line ends can reduce moves between strokes."
      : !measured ? (reviewing || resizing() ? "Checking how these lines connect…" : "Choose Done to check how these lines connect.")
      : "The nozzle can follow these lines in one continuous stroke.";
    const note = referenceNote || summary;
    if ($("#drawCheckSummary").textContent !== note) $("#drawCheckSummary").textContent = note;
    const countNote = $("#drawCountNote");
    countNote.hidden = !lines || (Boolean(measured) && !(file.copies > 1));
    const countText = measured ? "Counts are for one pass."
      : "Stroke and travel counts are estimates for one pass.";
    if (countNote.textContent !== countText) countNote.textContent = countText;
    $("#drawReadoutRows").hidden = !lines && !referenceNote;
    if (referenceNote) {
      rows.push(readoutRow("Reference", "not placed", referenceNote, true));
    }
    // Pointer movement alone must not announce the same checks repeatedly.
    const key = rows.map((row) => row.children[0].textContent + row.children[1].textContent).join("|");
    if (panel.dataset.key !== key) {
      panel.dataset.key = key;
      panel.replaceChildren(...rows);
    }
    // The finding and the fix it offers are one thing: the count is what puts
    // the fix on the readout, and the count going to zero is what takes it away.
    sharpCorners = corners;
    syncControls();
  }

  /* ---------- round this corner ------------------------------------------ */

  // findings hands back the corner POINTS; roundCorner needs the anchor INDEX.
  // The two are walked together — findings scans anchors in ascending order, so
  // one forward pass matches them on the coordinates it copied and nothing else,
  // which is exact even when a drawing has two anchors in the same place.
  function cornerIndices(stroke, feel) {
    const corners = core.findings(stroke, { nozzle: feel.nozzle }).corners;
    const out = [];
    let at = stroke.closed ? 0 : 1;
    for (const corner of corners) {
      while (at < stroke.pts.length
        && !(stroke.pts[at].x === corner.x && stroke.pts[at].y === corner.y)) at += 1;
      if (at >= stroke.pts.length) break;
      out.push(at);
      at += 1;
    }
    return out;
  }

  // The fix the sharp-corner finding offers (PRD §3.6), taken on every kink at
  // once.  One corner at a time is the canvas's own click on the mark; this is
  // the button on the finding, and a box the artist just laid has four.
  function roundSharpCorners() {
    if (!session) return;
    const feel = settings();
    const radius = cornerRadius();
    const wanted = radius === null ? Infinity : radius / totalScale(host.files()[session.index]);
    let fixed = 0;
    for (const stroke of session.doc.strokes) {
      // Backwards along the line: the fix splices a point in where the kink was,
      // so an index read before the edit is stale for every corner after it.
      // A fillet may spend only half of each arm it shares, so no corner can
      // eat the room the next one needs, whichever order they are taken in.
      const indices = cornerIndices(stroke, feel);
      for (let k = indices.length - 1; k >= 0; k -= 1) {
        if (core.roundCorner(stroke, indices[k], wanted)) fixed += 1;
      }
    }
    if (!fixed) return;
    // One press is one undo step, exactly as one gesture is.
    host.beginGesture();
    commit();
  }

  /* ---------- writing an edit back into the page ------------------------- */

  // Once a shape is edited at its placed size, the old longest-side target
  // would scale the entire drawing back to that length after Done. Write
  // the current physical dimensions into the editable copy instead. This also
  // keeps other shapes fixed on save, reopen, undo and redo before measurement.
  function keepPlacedSize(file) {
    if (!file.sizePinned) return;
    const scale = totalScale(file);
    if (scale !== 1) {
      const doc = session.doc;
      const matrix = core.shapeTransform({ x: 0, y: 0 }, { sx: scale, sy: scale });
      for (const stroke of doc.strokes) core.transformStroke(stroke, stroke, matrix);
      doc.width *= scale;
      doc.height *= scale;
      for (const fill of doc.fills) {
        fill.x *= scale;
        fill.y *= scale;
      }
      session.anchor = core.transformPoint(matrix, session.anchor);
      input?.rebaseSelection(scale);
    }
    file.sizeMm = null;
    file.sizePinned = false;
    session.sourceLongestMm = null;
  }

  function commit(motion = null, deletion = null) {
    if (!session) return;
    const file = host.files()[session.index];
    if (!file) return;
    const feel = settings();
    const box = bedSize();
    // Fills follow the edit inside the edit's own commit, so whatever they
    // do — re-centre, split, merge, wait for a gap to close — is part of this
    // one undo step.  A drawing with no fills skips this entirely and is
    // written exactly as it always was.
    if (session.doc.fills && session.doc.fills.length) {
      session.doc.fills = core.followFills(session.doc, session.fillBase, {
        ...fillOptions(feel), motion, removed: deletion?.removed,
      });
    }
    if (motion || deletion) keepPlacedSize(file);
    session.fillBase = core.fillSnapshot(session.doc, fillOptions(feel));
    // Repeated passes register on the SVG page. Replacing an imported page
    // with the bed dimensions would shift every copy after the first edit.
    const written = withOrigin(
      core.toSVG(session.doc, {
        width: session.doc.width > 0 ? session.doc.width : box.width,
        height: session.doc.height > 0 ? session.doc.height : box.height,
        bead: feel.bead,
      }),
      session.created ? "drawn" : "edited",
    );
    const svg = session.converted || isConverted(file.svg) ? withConverted(written) : written;

    // The pin.  An edit that moves the design's bounding-box centre would slide
    // the whole page on the bed, because layout re-anchors every page on that
    // centre — so the nudge moves by the same delta and every point the edit
    // did not touch keeps printing exactly where it was.
    //
    // Known bounded seam, documented rather than fixed: this centre is measured
    // on the PRE-weld drawing while layout measures the post-weld plan
    // (plan.py:492, 509), so the two can differ by up to weld_tol / 2 —
    // 0.125 mm at the shipped default.  The Sliced view is the arbiter.
    const anchor = placedAnchor(session.doc, file, feel)
      || { x: box.width / 2 + number(file.nudgeX), y: box.height / 2 + number(file.nudgeY) };
    const scale = totalScale(file);
    file.nudgeX = round3(number(file.nudgeX) + (anchor.x - session.anchor.x) * scale);
    file.nudgeY = round3(number(file.nudgeY) + (anchor.y - session.anchor.y) * scale);
    session.anchor = anchor;

    file.svg = svg;
    session.svg = svg;
    docs.set(session.index, { svg, doc: session.doc });
    // Neither cache is invalidated anywhere else in the app: without this the
    // row keeps its pre-edit thumbnail and the design-size hint stays stale
    // for the rest of the session.
    if (file.thumbUrl) {
      URL.revokeObjectURL(file.thumbUrl);
      file.thumbUrl = null;
    }
    file.declaredSize = undefined;
    if (file.sourceLongestMm > 0) session.sourceLongestMm = file.sourceLongestMm;
    host.invalidateMeasurement?.(file);

    host.markDirty(DIRTY_MESSAGE);
    // One gesture, one undo step: the settled writer's 600 ms debounce is
    // flushed now, so the gesture pushes exactly one history entry instead of
    // merging with the next one.
    host.endGesture();
    if (deletion) {
      const count = deletion.removed.length;
      session.removal = count > 1 ? `${count} shapes deleted.`
        : count === 1 ? (deletion.removed[0].closed ? "Shape deleted." : "Line deleted.")
        : deletion.point ? "Point deleted." : "Segment deleted.";
    }
    // An action that has landed hands the pointer back.  Mirror and Repeat are
    // one press each, not places to stay: leaving one armed would lay a second
    // rosette on the next click that meant nothing of the sort.
    if (input && ACTION_TOOLS.has(input.activeTool())) input.setTool(shapeTool);
    schedulePages();
    syncScene();
    syncReadout();
  }

  // The row rebuild is the expensive part of a commit (it re-renders every
  // thumbnail), so it trails the gesture by a frame or two while file.svg and
  // the dirty mark land immediately.
  function schedulePages() {
    if (pagesTimer) return;
    pagesTimer = window.setTimeout(() => {
      pagesTimer = 0;
      host.renderPages();
    }, 120);
  }

  /* ---------- open and close --------------------------------------------- */

  function openFile(index, { fresh = false, replaced = null } = {}) {
    const file = host.files()[index];
    if (!file) return false;
    // Its lines are on their way, or it has none: the row says what to do instead.
    if (host.passHeld?.(file)) return false;
    if (session && session.index === index) {
      if (reviewing) chooseTool(shapeTool);
      syncVisibility();
      return true;
    }
    const feel = settings();
    const doc = docFor(index, file, feel);
    if (!fresh && !editable(doc, file)) {
      host.editUnavailable?.(file);
      return false;
    }
    if (!mount()) return false;
    if (session) {
      closeSession({ keepView: true });
      // Leaving a fresh, empty page can remove a row before this one.
      index = host.files().indexOf(file);
      if (index < 0) return false;
    }
    const box = bedSize();
    session = {
      index,
      file,
      doc,
      svg: file.svg,
      sourceLongestMm: file.sourceLongestMm,
      created: originOf(file.svg) === "drawn",
      // Only a page this session just made: a saved drawing the artist has
      // emptied out stays a page, because deleting it under them would be a
      // surprise, while an untouched "Start a drawing" is just a change of mind.
      fresh,
      // The pass a Trace over it took the place of, for the same change of mind.
      replaced,
      // Keep the conversion marker even when undo restores an earlier SVG.
      converted: isConverted(file.svg),
      // An empty page anchors on its own nudge, so its placement is the origin
      // and the first stroke is drawn straight into bed coordinates.
      anchor: placedAnchor(doc, file, feel)
        || { x: box.width / 2 + number(file.nudgeX), y: box.height / 2 + number(file.nudgeY) },
      // The areas as they stand, for the first edit's fills to follow from.
      fillBase: core.fillSnapshot(doc, fillOptions(feel, file)),
    };
    host.holdLayoutCheck(true);
    syncScene();
    // Show the panel BEFORE fitting.  A hidden panel measures 0 x 0, and the
    // canvas rightly refuses to fit a camera against a box that is not a real
    // surface — so fitting first left the deferred fit waiting on a resize
    // notification that never has to arrive.  When it did not, the camera
    // stayed at 1 px per mm with its origin in the corner, and the first
    // stroke of a new drawing landed hundreds of millimetres off the bed.
    syncVisibility();
    host.selectFile(index);
    view.camera.fit();
    if (needsScale() || (host.measurePass && !fresh && doc.strokes.length && originOf(file.svg) !== "drawn")) {
      chooseTool("resize");
    }
    syncHeader();
    syncReadout();
    return true;
  }

  function openNew() {
    if (!mount()) return false;
    // Before the page exists, not after: a page with nothing drawn on it yet
    // has no geometry for the bed-fit check to measure.
    host.holdLayoutCheck(true);
    const feel = settings();
    const box = bedSize();
    const doc = core.createDocument({ width: box.width, height: box.height });
    const svg = withOrigin(
      core.toSVG(doc, { width: box.width, height: box.height, bead: feel.bead }),
      "drawn",
    );
    host.addFile({
      name: nextDrawingName(host.files()),
      svg,
      nudgeX: 0,
      nudgeY: 0,
      rotation: 0,
      sizeMm: null,
      sizePinned: false,
      measurementStatus: "pending",
    });
    return openFile(host.files().length - 1, { fresh: true });
  }

  // Trace over it: a fresh page with the picture underneath as its reference, the
  // same photo layer Reference places. The new page takes the place of the pass it
  // replaces, so Undo brings that back, and carries the mark that keeps a save off
  // the file it came from. Left undrawn, the pass it replaced comes back.
  async function traceOver(picture, { name, replacing = null } = {}) {
    const store = window.ClaylineReferenceStore;
    if (!store || !mount()) return false;
    const imported = await store.importImage(picture);
    const files = host.files();
    if (replacing && !files.includes(replacing)) return false;
    host.holdLayoutCheck(true);
    const feel = settings();
    const box = bedSize();
    const doc = core.createDocument({ width: box.width, height: box.height });
    const svg = withConverted(withOrigin(
      core.toSVG(doc, { width: box.width, height: box.height, bead: feel.bead }),
      "drawn",
    ));
    const room = 0.9;
    const aspect = imported.width / Math.max(1, imported.height);
    const page = {
      name,
      svg,
      nudgeX: 0,
      nudgeY: 0,
      rotation: 0,
      sizeMm: null,
      sizePinned: false,
      measurementStatus: "pending",
      reference: {
        image_id: imported.imageId,
        x: round3(box.width / 2),
        y: round3(box.height / 2),
        width_mm: round3(Math.min(box.width * room, box.height * room * aspect)),
        rotation_deg: 0,
        opacity: 0.4,
      },
    };
    if (replacing) host.replaceFile(replacing, page);
    else host.addFile(page);
    return openFile(host.files().indexOf(page), { fresh: true, replaced: replacing });
  }

  // Ends the edit session. input.destroy() discards a dangling start point.
  function closeSession({ keepView = false } = {}) {
    if (!session) return;
    closeContextMenu();
    // The photo's handles do not outlive the page they were arranged on.
    setArrange(false);
    setFillMenu(false);
    setTray(false);
    reviewing = false;
    if (input) input.destroy();
    input = null;
    fillTally = null;
    const index = session.index;
    const abandoned = session.fresh && host.files()[index] === session.file && session.doc.strokes.length === 0;
    const replaced = session.replaced;
    session = null;
    showCursor(null);
    // A drawing nobody drew on is not a page: leaving it would slice into "no
    // geometry" and read as a broken export rather than a change of mind.
    if (abandoned && replaced) host.replaceFile(host.files()[index], replaced);
    else if (abandoned) host.removeFile(index);
    if (!keepView) {
      if (view) view.destroy();
      view = null;
      docs.clear();
    } else {
      mount();
    }
  }

  function close() {
    if (!session) return;
    closeSession();
    host.holdLayoutCheck(false);
    syncVisibility();
    // The stage was hidden layer by layer while the surface owned it, so give
    // it back in the state it was in rather than leaving it blank.
    host.restoreStage();
    syncHeader();
    syncReadout();
  }

  /* ---------- visibility and the header ---------------------------------- */

  // The drawing surface is orthogonal to app.js's four-state machine rather
  // than a fifth state: while it is open every other layer is hidden whatever
  // showState was asked for, so an invalidated slice, a loading spinner or an
  // error cannot steal the surface out from under a gesture.
  function syncVisibility() {
    const drawView = $("#drawView");
    if (!drawView) return;
    const open = Boolean(session);
    drawView.hidden = !open;
    const sliced = Boolean(host.hasSlice?.());
    $("#tilesWorkspace").classList.toggle("is-starting", !open && !host.files().length);
    $("#tilesWorkspace").classList.toggle("is-drawing", open);
    $("#drawInspector").hidden = !open;
    $("#drawReport").hidden = open;
    $("#drawFooter").hidden = !open;
    $("#coordinateReadout").hidden = open;
    $("#drawBedTitle").hidden = !reviewing && (open || sliced);
    $("#drawSurfaceSwitch").hidden = open || !host.files().length;
    $('[data-draw-surface="sliced"]').hidden = !sliced;
    document.querySelector(".preview-toolbar .tabs").hidden = open || !sliced;
    if (!open) return;
    ["#emptyState", "#linesPreview", "#loadingState", "#errorState", "#planView", "#toolpathView"].forEach((selector) => {
      const el = $(selector);
      if (el) el.hidden = true;
    });
    if (view) view.requestDraw();
  }

  function syncHeader() {
    const open = Boolean(session);
    document.querySelectorAll("[data-draw-surface]").forEach((button) => {
      const active = (button.dataset.drawSurface === "draw") === open;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", String(active));
    });
    const toolSwitch = $("#drawToolSwitch");
    const coil = $("#drawCoilField");
    const reference = $("#drawReferenceButton");
    const tray = $("#drawTrayButton");
    const fill = $("#drawFillButton");
    if (toolSwitch) toolSwitch.hidden = !open || reviewing;
    if (open) $("#drawBedTitle").hidden = !reviewing;
    $("#drawShortcuts").hidden = reviewing;
    const sizing = open && resizing();
    const drawing = open && !sizing && !reviewing;
    $("#drawView").classList.toggle("is-resizing", sizing);
    $("#drawSizeControls").hidden = !sizing;
    $("#drawSizeHint").hidden = !sizing;
    $("#drawToolOptions").hidden = !drawing;
    $("#drawReview").hidden = !reviewing;
    if (sizing) showDimensions(session.file);
    if (reviewing) syncReview();
    if (open) {
      $("#drawPassLabel").textContent = host.passLabel?.(session.index) || "Drawing";
      $("#drawFileName").textContent = session.file.name.replace(/\.svg$/i, "");
      $("#drawFileName").title = session.file.name;
    }
    coil.hidden = reference.hidden = tray.hidden = !drawing;
    fill.hidden = !open || reviewing;
    // The nominal chip describes which Z geometry the SLICED preview shows; it
    // has nothing to say about a drawing, and the header has no room to spare.
    const chip = $("#nominalChip");
    if (chip) chip.hidden = open;
    // The laid-twice legend rides beside the chip: only for a result that has
    // such stretches, and not over the drawing surface.
    const twiceLegend = $("#laidTwiceLegend");
    if (twiceLegend) twiceLegend.hidden = open || twiceLegend.dataset.has !== "1";
    if (!open) {
      setTray(false);
      setArrange(false);
      setFillMenu(false);
    }
    syncControls();
    syncCoil();
  }

  function syncReview() {
    const status = host.review();
    const units = window.claylineUnits;
    const box = bedSize();
    const bed = units.fmtBare(box.width, 0) + " × " + units.fmt(box.height, 0);
    const count = status.passes === 1 ? "1 pass" : `${status.passes} passes`;
    $("#drawReviewSummary").textContent = `${count} · ${units.fmt(settings().bead)} coil · ${bed} bed`;
    const fit = $("#drawReviewFit");
    fit.textContent = status.problem || status.overflow || (status.fit
      ? `${status.passes === 1 ? "The drawing fits" : "All passes fit"} on the bed. Choose Slice job to see the print path.`
      : "Checking the size and position of each design…");
    fit.classList.toggle("is-warning", Boolean(status.problem || status.overflow));
    $("#drawRetry").hidden = !status.retry;
  }

  // Small gesture examples live with the properties, never over the artwork.
  // The solid line is the result and the dashed line is where the drag began.
  const DIAGRAMS = {
    transform: ["M16 22H68V52H16ZM42 22V13M46 9a4 4 0 1 1-8 0 4 4 0 1 1 8 0", "M55 22V52", "M54 36H80m-5-5 5 5-5 5"],
    draw: ["M10 44Q42 -17 74 44", "M10 44H74", "M42 37V19m-5 5 5-5 5 5"],
    move: ["M63 26a16 16 0 1 1-32 0 16 16 0 1 1 32 0", "M35 36a14 14 0 1 1-28 0 14 14 0 1 1 28 0", "M20 36 45 26m-7-3 7 3-3 7"],
    ring: ["M65 31a23 23 0 1 1-46 0 23 23 0 1 1 46 0", "", "M42 31 58 15m-7 0h7v7"],
    box: ["M13 11h58v40H13Z", "", "M18 15 66 47m-8 0h8v-8"],
    polygon: ["M42 7 66 24 57 53H27L18 24Z", "", "M42 32 64 24m-7-3 7 3-3 7"],
    mirror: ["M51 12 72 45H51Z", "M33 12 12 45H33Z", "M42 5V55m-5-5 5 5 5-5"],
    repeat: ["M42 25Q24 6 42 5Q60 6 42 25Z", "M42 37Q24 56 42 57Q60 56 42 37ZM36 31Q17 13 16 31Q17 49 36 31ZM48 31Q67 13 68 31Q67 49 48 31Z", "M40 31h4"],
    fill: ["M18 10h48v42H18z", "", "M18 26 34 10M18 42 50 10M24 52 66 10M40 52 66 26M56 52 66 42"],
  };

  const GUIDES = {
    move: ["Move", "Click a shape or drag a box around several. Hold Space to pan.", "Shift-click to add or remove a shape. Drag inside the frame to move your selection."],
    transform: ["Transform", "Drag a corner to resize, a side to stretch or the round handle to rotate.", "Shift-click to add or remove a shape. Hold Shift while rotating for 15° steps."],
    group: ["Move together", "Drag inside the frame to move the selection. Shift-click to add or remove a shape.", "Use the handles to resize, stretch or rotate all selected shapes together."],
    draw: ["Lines", "Click to join points or drag to draw freehand.", "Pull a line to bend it. Click a segment to select it or right-click for more options."],
    ring: ["Rings", "Drag from the centre out to size a ring.", "Touching rings can print in one stroke. Hold Space while dragging to move a ring."],
    box: ["Box", "Drag between opposite corners. Hold Shift for a square.", "Hold Space while dragging to move the box. You can round its corners after you draw."],
    polygon: ["Polygon", "Drag from the centre to a corner. Rotate as you drag.", "Choose the number of sides before you draw. Hold Space while dragging to move the shape."],
    mirror: ["Mirror", "Drag a line to mirror the drawing across it.", "Every line in this design will be copied. Press Esc to cancel."],
    repeat: ["Repeat", "Click to set the centre of the pattern. Esc cancels.", "Total copies includes the original drawing. The other designs stay in place."],
    resize: ["Place", "Drag inside the frame to move. Drag a corner to resize."],
    review: ["Print layout", "Choose Edit drawing to make changes. Hold Space and drag to pan."],
    photo: ["Reference photo", "Drag to move, resize with a corner or turn with the top handle.", "The photo stays behind your drawing and never prints."],
    fill: ["Fill", "Click inside a closed area. Esc cancels.", "The shading shows where the coil will go. Slice the job to see the actual path."],
  };

  function syncToolGuide(active) {
    const key = arranging ? "photo" : fillShown.armed ? "fill"
      : active === "move" && input?.selectedCount() > 1 ? "group"
      : active === "move" && input?.selectedShape() ? "transform" : active;
    const [name, hint, guide] = GUIDES[key];
    const diagram = $("#drawDiagram");
    if (diagram.dataset.tool !== key) {
      diagram.dataset.tool = key;
      const paths = DIAGRAMS[key === "group" ? "transform" : key];
      diagram.style.display = paths ? "" : "none";
      const [line, ghost, arrow] = paths || ["", "", ""];
      $("#drawGuideLine").setAttribute("d", line);
      $("#drawGuideCoil").setAttribute("d", line);
      $("#drawGuideGhost").setAttribute("d", ghost);
      $("#drawGuideArrow").setAttribute("d", arrow);
    }
    const action = key === "draw" && input?.isChaining()
      ? "Click to continue, click the first point to close, or press Enter to finish."
      : key === "draw" && input?.deleteLabel() ? "Press Delete to remove the selection. Esc deselects."
      : hint;
    for (const [id, value] of [["#drawToolName", name], ["#drawToolGuide", guide || ""],
      ["#drawGestureHint", session?.removal || action]]) {
      if ($(id).textContent !== value) $(id).textContent = value;
    }
  }

  // ONE sweep of every control the surface owns, run after ANY change — which
  // is the only way a control cancelled out by something else cannot be left
  // looking live while doing nothing.
  function syncControls() {
    const active = reviewing ? "review" : input ? input.activeTool() : "draw";
    document.querySelectorAll("[data-draw-tool]").forEach((button) => {
      const on = !arranging && !fillShown.armed && button.dataset.drawTool === active;
      button.classList.toggle("is-active", on);
      button.setAttribute("aria-pressed", String(on));
    });
    // Mirror and Repeat read pressed while the pointer is carrying them, and
    // the tool set reads none-of-the-four for exactly as long: what the next
    // press on the bed does is one answer, so it is shown in one place.
    document.querySelectorAll("[data-draw-action]").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.drawAction === active));
    });

    const hasPath = Boolean(session && lineCount(session.doc));
    syncDelete();
    $("#drawDoneButton").hidden = !hasPath || reviewing;
    $("#drawResumeButton").hidden = !reviewing;
    const exit = $("#drawExitButton");
    exit.hidden = !session || (hasPath && !(reviewing && host.hasSlice?.()));
    exit.textContent = hasPath ? "Back to slice" : "Cancel";
    exit.title = hasPath ? "Return to the last sliced preview." : "Leave this empty drawing and return to the previous bed view.";
    $("#drawSidesField").hidden = active !== "polygon" || arranging || Boolean(fillShown.armed);
    $("#drawFinishLine").hidden = active !== "draw" || !input?.isChaining() || arranging;
    ableButton($('[data-draw-tool="move"]'), hasPath, "Draw a line or shape first to move it on the bed.");
    $("#drawCopiesField").hidden = active !== "repeat";
    $("#drawSmoothField").hidden = !hasPath || ACTION_TOOLS.has(active);
    ableButton($('[data-draw-tool="resize"]'), hasPath, "Draw a line or open an SVG to resize it.");
    // Nothing drawn is nothing to copy: a mirror of an empty bed lays an empty
    // bed, and a repeat of it lays six of them.
    ableButton($("#drawMirrorButton"), hasPath, NOTHING_TO_MIRROR);
    ableButton($("#drawRepeatButton"), hasPath, NOTHING_TO_REPEAT);
    ableField($("#drawCopiesField"), $("#drawCopies"), hasPath, NOTHING_TO_REPEAT);
    // The side count belongs to one tool; with any other in hand it is a number
    // that changes nothing the artist can see.
    ableField($("#drawSidesField"), $("#drawSides"), active === "polygon", SIDES_NEED_POLYGON);
    // A fill goes inside lines that close round an area: an empty bed has
    // nothing to fill, and a pointer armed over one is put down — unless a
    // fill is still waiting on it, which the menu's Clear has to reach.
    const fillCount = session && Array.isArray(session.doc.fills) ? session.doc.fills.length : 0;
    const fillable = hasPath || fillCount > 0;
    ableButton($("#drawFillButton"), fillable, NOTHING_TO_FILL);
    if (!fillable) {
      if (input && input.fillArmed()) input.armFill(null);
      if (fillMenuOpen) setFillMenu(false);
    }

    // The corner controls exist only while there is a corner to fix.
    const cornerField = $("#drawCornerField");
    const hideCornerFix = reviewing || sharpCorners === 0 || needsScale();
    if (cornerField) cornerField.hidden = hideCornerFix;
    const fix = $("#drawFixButton");
    if (fix) {
      fix.hidden = hideCornerFix;
      const label = fixLabel(sharpCorners);
      if (fix.textContent !== label) fix.textContent = label;
    }

    const moving = active === "move" && !arranging && !fillShown.armed;
    $("#drawTransform").hidden = !moving;
    $("#drawSelection").hidden = !moving || session.doc.strokes.length < 2;
    $("#drawSelectionActions").hidden = $("#drawSelection").hidden;
    if (moving) syncTransform();
    if (session) syncToolGuide(active);
    const hint = $("#drawTrayHint");
    if (hint) {
      const text = !hasPath ? NOTHING_DRAWN_YET : ACTION_TOOLS.has(active)
        ? TOOL_HINTS[active] : "These tools affect every line in this design.";
      if (hint.textContent !== text) hint.textContent = text;
    }
  }

  // Disabled, and saying why.  The sentence the control shipped with is kept so
  // it comes back the moment the control can act again — READ BEFORE anything
  // is written, because the first sweep of a fresh drawing disables both copy
  // actions, and a tooltip captured after that would be the reason it was
  // disabled, kept for the rest of the session.
  function shippedTip(el) {
    if (!tips.has(el)) tips.set(el, el.title || "");
    return tips.get(el);
  }

  function ableButton(button, can, reason) {
    if (!button) return;
    const shipped = shippedTip(button);
    button.disabled = !can;
    button.title = can ? shipped : reason;
  }

  function ableField(field, control, can, reason) {
    if (!field || !control) return;
    const shipped = shippedTip(field);
    control.disabled = !can;
    field.classList.toggle("is-disabled", !can);
    // The tooltip rides on the label rather than the input, so a disabled field
    // can still be hovered for the reason it is disabled.
    field.title = can ? shipped : reason;
  }

  // Mirror, Repeat and Smooth share the More tools disclosure.
  function setTray(open) {
    trayOpen = Boolean(open) && Boolean(session);
    if (trayOpen) setFillMenu(false);
    const tray = $("#drawTray");
    const button = $("#drawTrayButton");
    if (tray) tray.hidden = !trayOpen;
    if (button) button.setAttribute("aria-expanded", String(trayOpen));
    syncControls();
  }

  /* ---------- the Fill button ------------------------------------------- */

  // What the Fill button shows: its swatch takes the pattern the pointer is
  // armed with, and the button reads pressed while it is; else the swatch
  // takes the fill of the area under the pointer.  The button never changes
  // width — the row beside it has none to spare and must never shift as the
  // pointer crosses the bed — so the pattern's name rides in its label for a
  // screen reader and in the pill at the pointer for everyone.
  function syncFillButton(state = fillShown) {
    const wasArmed = fillShown.armed;
    fillShown = { armed: state.armed || null, pattern: state.pattern || null };
    if (wasArmed !== fillShown.armed && session && input) syncControls();
    const button = $("#drawFillButton");
    if (!button) return;
    const show = fillShown.armed || fillShown.pattern || "none";
    if (button.dataset.fillShow !== show) button.dataset.fillShow = show;
    button.setAttribute("aria-pressed", String(Boolean(fillShown.armed)));
    button.setAttribute("aria-label", show === "none" ? "Fill" : `Fill: ${FILL_WORDS[show]}`);
  }

  // The menu hangs inside the bed, under the button: the header row can
  // scroll, and a menu hung from it would be cut off by the very scroll that
  // keeps the row whole.
  function setFillMenu(open) {
    const menu = $("#drawFillMenu");
    const button = $("#drawFillButton");
    fillMenuOpen = Boolean(open) && Boolean(session) && Boolean(menu) && !(button && button.disabled);
    if (button) button.setAttribute("aria-expanded", String(fillMenuOpen));
    if (!menu) return;
    menu.hidden = !fillMenuOpen;
    if (!fillMenuOpen || !button) return;
    const bed = $("#drawView").getBoundingClientRect();
    const at = button.getBoundingClientRect();
    const left = Math.min(at.left - bed.left, bed.width - menu.offsetWidth - 8);
    menu.style.left = `${Math.max(8, Math.round(left))}px`;
  }

  // Picking from the menu arms the pointer for ONE click inside an area.  An
  // action still carried (Mirror, Repeat) goes back to the tool that was out
  // first: the click is the fill's.
  function armFill(arm) {
    setFillMenu(false);
    if (!input || needsScale()) return;
    setArrange(false);
    if (arm && input.activeTool() === "resize") chooseTool("draw");
    if (arm && ACTION_TOOLS.has(input.activeTool())) input.setTool(shapeTool);
    input.armFill(arm);
    syncControls();
    $("#drawCanvas").focus?.({ preventScroll: true });
  }

  function syncDelete() {
    const button = $("#drawDeleteButton");
    const label = input?.deleteLabel();
    const undo = $("#drawUndoRemoval");
    undo.hidden = !session?.removal || $("#undoButton").disabled;
    button.hidden = !undo.hidden || !session || reviewing || arranging || !session.doc.strokes.length;
    button.disabled = !label;
    button.title = label ? `${label} (Delete or Backspace)`
      : "Select a shape in Move, click a segment in Lines or right-click a line.";
    const text = $("#drawDeleteLabel");
    if (text.textContent !== (label || "Delete")) text.textContent = label || "Delete";
  }

  function closeContextMenu(focus = false) {
    if (!contextMenu) return;
    contextMenu = null;
    $("#drawContextMenu").hidden = true;
    input?.previewTarget(null);
    if (focus) $("#drawCanvas").focus({ preventScroll: true });
  }

  function previewRemoval(key = contextMenu?.primary) {
    if (!contextMenu) return;
    contextMenu.preview = key;
    $("#drawPartKey").hidden = key !== "part";
    $("#drawWholeKey").hidden = key !== "whole";
    input.previewTarget(contextMenu[key]);
  }

  function showContextMenu(event) {
    if (!session || !input || arranging || needsScale()) return;
    const hit = input.contextTarget(event);
    if (hit === undefined) return; // a captured drag still owns the canvas
    setFillMenu(false);
    const whole = hit && { stroke: hit.stroke, strokes: hit.strokes };
    const part = hit?.point != null || hit?.span != null ? hit : null;
    contextMenu = { whole, part, primary: part && input.activeTool() === "draw" ? "part" : "whole" };
    const hasLines = lineCount(session.doc) > 0;
    $("#drawContextFinish").hidden = !input.isChaining();
    $("#drawContextMove").hidden = !hit;
    $("#drawContextMoveLabel").textContent = hit?.strokes.length > 1 ? "Select only this line"
      : hit?.stroke.closed ? "Select shape" : "Select line";
    $("#drawContextAll").hidden = !hasLines || Boolean(hit && session.doc.strokes.length === 1);
    $("#drawContextFit").hidden = Boolean(hit);
    $("#drawContextUndo").hidden = Boolean(hit) || $("#undoButton").disabled;
    $("#drawContextRedo").hidden = Boolean(hit) || $("#redoButton").disabled;
    $("#drawContextDivider").hidden = !hit;
    $("#drawContextPart").hidden = !part;
    $("#drawContextPartLabel").textContent = input.deleteLabel(part);
    $("#drawContextDelete").hidden = !whole;
    $("#drawContextDeleteLabel").textContent = input.deleteLabel(whole);
    previewRemoval();

    const menu = $("#drawContextMenu");
    const rect = $("#drawView").getBoundingClientRect();
    menu.hidden = false;
    const x = event ? event.clientX - rect.left : rect.width / 2;
    const y = event ? event.clientY - rect.top : rect.height / 2;
    // Open away from the clicked line, even at the bottom or right edge.
    const position = (at, size, limit) => Math.max(6,
      Math.min(limit - size - 6, at + size + 10 > limit ? at - size - 4 : at + 4));
    menu.style.left = position(x, menu.offsetWidth, rect.width) + "px";
    menu.style.top = position(y, menu.offsetHeight, rect.height) + "px";
    menu.querySelector("button:not([hidden])")?.focus({ preventScroll: true });
  }

  function bindContextMenu() {
    const canvas = $("#drawCanvas");
    const menu = $("#drawContextMenu");
    // Keep Undo next to the confirmation until the next interaction.
    // In particular an empty bed after the last deletion has a way back.
    const undo = $("#drawUndoRemoval");
    const clearNotice = (event) => {
      if (!session?.removal || undo.contains(event.target) || event.key === "Tab" || event.repeat) return;
      session.removal = null;
      syncDelete();
      syncToolGuide(input.activeTool());
    };
    for (const type of ["pointerdown", "keydown", "input", "change"]) {
      document.addEventListener(type, clearNotice, true);
    }
    undo.addEventListener("click", () => {
      if (!session?.removal) return;
      session.removal = null;
      $("#undoButton").click();
      canvas.focus({ preventScroll: true });
    });
    $("#drawDeleteButton").addEventListener("click", () => {
      input?.removeTarget();
      canvas.focus({ preventScroll: true });
    });
    canvas.addEventListener("contextmenu", (event) => {
      event.preventDefault();
      showContextMenu(event);
    });
    menu.addEventListener("contextmenu", (event) => event.preventDefault());
    const action = (selector, run) => {
      $(selector).addEventListener("click", () => {
        if (!contextMenu || !input || $(selector).hidden) return;
        const target = contextMenu;
        closeContextMenu(true);
        run(target);
      });
    };
    action("#drawContextFinish", () => input.finishLine());
    action("#drawContextMove", ({ whole }) => {
      chooseTool("move");
      input.selectLine(whole.stroke);
    });
    action("#drawContextAll", () => { chooseTool("move"); input.selectAll(); });
    action("#drawContextFit", () => view.camera.fit());
    action("#drawContextUndo", () => $("#undoButton").click());
    action("#drawContextRedo", () => $("#redoButton").click());
    for (const [id, key] of [["#drawContextPart", "part"], ["#drawContextDelete", "whole"]]) {
      const preview = () => previewRemoval(key);
      $(id).addEventListener("pointerenter", preview);
      $(id).addEventListener("focus", preview);
      $(id).addEventListener("blur", () => previewRemoval());
      $(id).addEventListener("pointerleave", () => previewRemoval());
      action(id, (target) => {
        if (input.fillArmed() || !["move", "draw"].includes(input.activeTool())) chooseTool("move");
        input.removeTarget(target[key]);
      });
    }
    document.addEventListener("pointerdown", (event) => {
      if (!contextMenu || menu.contains(event.target)) return;
      closeContextMenu();
      // Dismissing the menu over the bed must not lay the next point.
      if (event.target === canvas && event.button === 0 && !event.ctrlKey) {
        event.stopPropagation();
        canvas.focus({ preventScroll: true });
      }
    }, true);
    document.addEventListener("focusin", (event) => {
      if (contextMenu && !menu.contains(event.target)) closeContextMenu();
    });
    window.addEventListener("blur", () => closeContextMenu());
    window.addEventListener("resize", () => closeContextMenu());
    canvas.addEventListener("wheel", () => closeContextMenu(), { passive: true });
    window.addEventListener("keydown", (event) => {
      if (event.target === canvas && (event.key === "ContextMenu" || (event.shiftKey && event.key === "F10"))) {
        event.preventDefault();
        showContextMenu();
        return;
      }
      if (!contextMenu) return;
      const key = event.key;
      if (event.metaKey || event.ctrlKey || event.altKey) {
        closeContextMenu(true);
        return;
      }
      if (key === "Escape" || key === "Tab") {
        event.preventDefault();
        event.stopPropagation();
        closeContextMenu(true);
      } else if (["ArrowDown", "ArrowUp", "Home", "End"].includes(key)) {
        event.preventDefault();
        const items = [...menu.querySelectorAll("button:not([hidden])")];
        const step = key === "ArrowDown" ? 1 : -1;
        const i = (items.indexOf(document.activeElement) + step + items.length) % items.length;
        items[key === "Home" ? 0 : key === "End" ? items.length - 1 : i].focus();
      } else if (key === "Backspace" || key === "Delete" || key === "v") {
        event.preventDefault();
        event.stopPropagation();
        if (event.repeat || !contextMenu.whole) return;
        if (key === "v") $("#drawContextMove").click();
        else if (contextMenu.preview === "part") $("#drawContextPart").click();
        else $("#drawContextDelete").click();
      }
    }, true);
  }

  const SHAPE_FIELDS = [
    ["#drawMoveWidth", "width"], ["#drawMoveHeight", "height"], ["#drawMoveAngle", "turn"],
  ];

  function syncTransform() {
    if (!session || !input) return;
    const selected = input.selectedShape();
    $("#drawTransform").disabled = !selected;
    const count = $("#drawSelectionCount");
    const total = session.doc.strokes.length;
    const n = input.selectedCount();
    $("#drawSelectAll").disabled = n === total;
    $("#drawDeselect").disabled = !n;
    const position = n > 1 ? `${n} selected`
      : selected ? `${input.selectedIndex() + 1} of ${total}` : `${total} ${total === 1 ? "shape" : "shapes"}`;
    if (count.textContent !== position) count.textContent = position;
    const units = window.claylineUnits;
    const unit = units.label();
    for (const [id, axis] of SHAPE_FIELDS) {
      const field = $(id);
      if (axis !== "turn") {
        const label = $(id + "Label");
        const text = (axis === "width" ? "Width" : "Height") + " (" + unit + ")";
        if (label.textContent !== text) label.textContent = text;
        field.disabled = !selected || !(selected[axis] > 1e-9);
      }
      if (field === document.activeElement) continue;
      const value = selected && axis !== "turn" ? String(round3(units.fromMm(selected[axis]))) : "";
      if (field.value !== value) field.value = value;
    }
  }

  function bindTransform() {
    const error = $("#drawTransformError");
    for (const [id, all] of [["#drawSelectAll", true], ["#drawDeselect", false]]) {
      $(id).addEventListener("click", () => {
        input?.selectAll(all);
        $("#drawCanvas").focus?.({ preventScroll: true });
      });
    }
    for (const [id, step] of [["#drawPrevShape", -1], ["#drawNextShape", 1]]) {
      $(id).addEventListener("click", (event) => {
        input?.stepSelection(step, event.shiftKey);
        if (event.detail) $("#drawCanvas").focus?.({ preventScroll: true });
      });
    }
    for (const [selector, command, amount] of [
      ["#drawFlipX", "flipX"], ["#drawFlipY", "flipY"],
      ["#drawRotateLeft", "turn", 90], ["#drawRotateRight", "turn", -90],
    ]) {
      $(selector).addEventListener("click", () => {
        error.hidden = true;
        input?.transformSelection(command, amount);
        $("#drawCanvas").focus?.({ preventScroll: true });
      });
    }
    for (const [selector, axis] of SHAPE_FIELDS) {
      const field = $(selector);
      field.addEventListener("focus", () => {
        field.defaultValue = field.value;
        error.hidden = true;
      });
      field.addEventListener("change", () => {
        if (!input?.selectedShape() || field.value === field.defaultValue) return;
        const value = field.value === "" ? NaN : Number(field.value);
        const turn = axis === "turn";
        const amount = turn ? value : window.claylineUnits.toMm(value);
        // Reject sizes below SVG precision and enormous exponents before
        // the path checker starts sampling the new line at coil spacing.
        const max = host.maxDrawingMm;
        if (!Number.isFinite(amount) || (!turn && (amount < 0.001 || amount > max))) {
          error.textContent = turn ? "Enter a rotation in degrees." : amount > max
            ? `Enter a size up to ${window.claylineUnits.fmt(max)}.`
            : amount > 0 ? "This size is too small to save. Enter a larger size."
            : "Enter a size greater than zero.";
          error.hidden = false;
          field.value = field.defaultValue;
          return;
        }
        error.hidden = true;
        input.transformSelection(axis, amount);
        if (turn) field.value = "";
      });
      field.addEventListener("keydown", (event) => {
        if (event.key === "Escape") field.value = field.defaultValue;
        if (event.key === "Enter" || event.key === "Escape") {
          event.preventDefault();
          $("#drawCanvas").focus?.({ preventScroll: true });
        }
      });
      field.addEventListener("blur", syncTransform);
    }
  }

  // The drawing header shows the effective coil width. Typing it is an
  // explicit measurement, so it selects the rail's Measured mode and writes
  // the same backing field.
  function syncCoil() {
    const field = $("#drawCoil");
    const width = Number(host.effectiveBeadWidth?.());
    if (!field || document.activeElement === field || !Number.isFinite(width)) return;
    const shown = field.dataset.unit === "mm" ? window.claylineUnits.fromMm(width) : width;
    const rendered = String(Math.round(shown * 1000) / 1000);
    if (field.value !== rendered) field.value = rendered;
  }

  function syncEmptyState() {
    const actions = $("#emptyActions");
    if (!actions) return;
    // Keyed on the page list, never on the copy: removing the last design and
    // restoring an empty session both leave a different message behind.
    const empty = host.files().length === 0;
    actions.hidden = !empty;
    if (!empty) return;
    const title = $("#emptyTitle");
    const message = $("#emptyMessage");
    if (title) title.textContent = "Your bed is clear";
    if (message) message.textContent = FIRST_RUN_MESSAGE;
  }

  /* ---------- reacting to the rest of the studio ------------------------- */

  function noteFilesChanged() {
    const files = host.files();
    for (const [index, entry] of [...docs]) {
      if (!files[index] || files[index].svg !== entry.svg) docs.delete(index);
    }
    if (session) {
      // Undo reconstructs the file objects. Name and SVG can be identical
      // on multiple copies, or the SVG itself can be what Undo just changed.
      const active = session.file;
      const moved = files.findIndex((file) => file === active
        || (active.historyId != null && file.historyId === active.historyId));
      if (moved < 0) {
        // An adjacent row must start its own session. In particular it must
        // never inherit the removed drawing's fresh/abandoned state.
        const next = Math.min(session.index, files.length - 1);
        close();
        if (next >= 0) openFile(next);
        syncEmptyState();
        return;
      }
      session.index = moved;
      const file = files[session.index];
      session.file = file;
      if (host.selectedFile() !== session.index) host.selectFile(session.index);
      session.frame = null;
      if (file.svg !== session.svg) {
        session.removal = null;
        closeContextMenu();
        // Undo, redo or a relaunch handed this page a different document.  The
        // surface stays open on the same page and re-reads it; draw-input drops
        // an open chain that is no longer in the document by itself.
        const feel = settings();
        const doc = docFor(session.index, file, feel);
        if (!editable(doc, file)) {
          session.fresh = false;
          close();
          host.editUnavailable?.(file);
          return;
        }
        const box = bedSize();
        session.doc = doc;
        session.svg = file.svg;
        session.sourceLongestMm = file.sourceLongestMm;
        session.anchor = placedAnchor(doc, file, feel)
          || { x: box.width / 2 + number(file.nudgeX), y: box.height / 2 + number(file.nudgeY) };
        // Undo hands back the fills with the file they were saved in; the
        // next edit follows them from here.
        session.fillBase = core.fillSnapshot(doc, fillOptions(feel));
      }
    }
    if (session) {
      // Print count, rotation and a resolved measurement can change the
      // registration frame even if the source SVG hasn't changed.
      session.anchor = placedAnchor(session.doc, session.file, settings()) || session.anchor;
      if (needsScale() && !resizing()) {
        chooseTool(reviewing ? "review" : shapeTool);
      } else if (session.afterMeasure && !needsScale()) {
        frameDrawing(session.file);
        chooseTool(session.afterMeasure);
      }
      if (!lineCount(session.doc) && ["resize", "move"].includes(input?.activeTool())) chooseTool("draw");
    }
    // Undo can take the photo away or hand its fade a different number while
    // the handles are out; the sweep corrects both before the scene is drawn.
    syncArrange();
    syncScene();
    input?.refreshPass();
    syncReadout();
    syncEmptyState();
    syncHeader();
  }

  // The bed is the printer's work bounds, and until the profile table lands
  // there is no bed to draw on or to measure a nudge against.  It arrives once,
  // early; the canvas re-frames the moment it does.
  function noteProfileChanged() {
    if (session) {
      const file = host.files()[session.index];
      const feel = settings();
      const box = bedSize();
      if (file) {
        session.anchor = placedAnchor(session.doc, file, feel)
          || { x: box.width / 2 + number(file.nudgeX), y: box.height / 2 + number(file.nudgeY) };
      }
    }
    syncScene();
    if (session && view) view.camera.fit();
    syncReadout();
  }

  // What the page row says about where this design came from.  Editing never
  // touches the file on disk, so a loaded SVG that has been drawn on says so.
  function pageMark(file) {
    const origin = originOf(file && file.svg);
    if (origin === "drawn") return "drawn here";
    if (origin === "edited") return "edited here";
    return isConverted(file && file.svg) ? "lines made from your drawing" : "";
  }

  /* ---------- saving a design to disk ------------------------------------ */

  function saveTip(file) {
    return isConverted(file?.svg) ? SAVE_LINES_TIP : "Save a copy of this design as an SVG file.";
  }

  // A source name is only a starting point for a new save. Reopening a
  // copy increments its suffix without accumulating "copy-copy" names.
  function svgCopyName(file) {
    const stem = file.name.replace(/\.svg$/i, "") || "drawing";
    if (session?.fresh && session.file === file && session.created) return stem + ".svg";
    if (isConverted(file.svg) && !/-lines(?:-copy(?:-\d+)?)?$/i.test(stem)) {
      return stem + "-lines.svg";
    }
    const copy = /-copy(?:-(\d+))?$/i.exec(stem);
    if (copy) {
      const n = Number(copy[1] || 1);
      if (Number.isSafeInteger(n)) return stem.slice(0, copy.index) + "-copy-" + (n + 1) + ".svg";
    }
    return stem + "-copy.svg";
  }

  // The project needs the exact page for registration across passes. An
  // edited path can extend past that page, however, and an SVG image clips
  // at its viewport. Expand only the displayed or saved copy, preserving
  // the centre and the 1:1 millimetre scale of our own SVG writer.
  function visibleSVG(file) {
    const svg = file.svg;
    if (!originOf(svg)) return svg;
    const frame = /width="[\d.]+mm" height="[\d.]+mm" viewBox="0 0 [\d.]+ [\d.]+"/;
    const root = svg.slice(0, svg.indexOf(">"));
    if (!frame.test(root)) return svg;
    const index = host.files().indexOf(file);
    if (index < 0) return svg;
    const doc = docFor(index, file, settings());
    const bounds = core.documentBounds(doc);
    if (!bounds) return svg;
    const { width, height } = doc;
    const pad = Number(root.match(/stroke-width="([\d.]+)"/)?.[1] || 0) + core.DEFAULT_TOL;
    const dx = Math.ceil(Math.max(0, pad - bounds.minX, bounds.maxX + pad - width));
    const dy = Math.ceil(Math.max(0, pad - bounds.minY, bounds.maxY + pad - height));
    if (!dx && !dy) return svg;
    const w = round3(width + 2 * dx), h = round3(height + 2 * dy);
    return svg.replace(frame, `width="${w}mm" height="${h}mm" viewBox="${-dx} ${-dy} ${w} ${h}"`);
  }

  // The Mac shell presents a save panel for the same download a browser
  // receives. Neither path hands an import location to the writer.
  function saveSVG(index) {
    const file = host.files()[index];
    if (!file?.svg) return false;
    const blob = new Blob([visibleSVG(file)], { type: "image/svg+xml" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = svgCopyName(file);
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
    return true;
  }

  /* ---------- wiring ------------------------------------------------------ */

  function bindNumber(selector, lo, hi, apply) {
    const field = $(selector);
    if (!field) return;
    field.addEventListener("input", () => {
      const value = Math.round(Number(field.value));
      if (Number.isFinite(value) && value >= lo && value <= hi) apply(value);
    });
    field.addEventListener("change", () => {
      const value = boundedInt(field, lo, hi, Number(field.defaultValue));
      field.value = String(value);
      apply(value);
    });
  }

  function bind() {
    bindContextMenu();
    bindTransform();
    document.querySelectorAll("[data-draw-surface]").forEach((button) => {
      button.addEventListener("click", () => {
        if (button.dataset.drawSurface === "sliced") {
          close();
          return;
        }
        if (session) return;
        const files = host.files();
        if (!files.length) {
          openNew();
          return;
        }
        const selected = host.selectedFile();
        const target = selected !== null && files[selected] ? selected : 0;
        // Only skip passes pending conversion. A failed import must leave
        // this pass selected with its explanation, never open a blank page.
        const open = host.passHeld?.(files[target])
          ? files.findIndex((file) => !host.passHeld?.(file)) : target;
        if (open >= 0) openFile(open);
        else openNew();
      });
    });
    document.querySelectorAll("[data-draw-tool]").forEach((button) => {
      button.addEventListener("click", () => {
        if (!input) return;
        // Picking a drawing tool puts the photo's handles away: the pointer
        // can only ever belong to one of them.
        chooseTool(button.dataset.drawTool);
      });
    });
    $("#drawFinishLine").addEventListener("click", () => {
      input?.finishLine();
      $("#drawCanvas").focus?.({ preventScroll: true });
    });
    $("#drawDoneButton").addEventListener("click", () => chooseTool("review"));
    $("#drawResumeButton").addEventListener("click", () => chooseTool(shapeTool));
    $("#drawReviewPlace").addEventListener("click", () => chooseTool("resize"));
    $("#drawRetry").addEventListener("click", async () => {
      $("#drawRetry").disabled = true;
      try { await host.retryLayout(); }
      finally { $("#drawRetry").disabled = false; }
    });
    $("#drawViewFit").addEventListener("click", () => {
      view?.camera.fit();
      $("#drawCanvas").focus?.({ preventScroll: true });
    });
    for (const [id, factor] of [["#drawZoomIn", 1.25], ["#drawZoomOut", 0.8]]) {
      $(id).addEventListener("click", () => {
        const rect = $("#drawCanvas").getBoundingClientRect();
        view?.camera.zoomAt(rect.width / 2, rect.height / 2, factor);
        $("#drawCanvas").focus?.({ preventScroll: true });
      });
    }
    $("#drawCenterButton").addEventListener("click", () => {
      if (!resizing()) return;
      host.placePass(session.file, { ...session.file, nudgeX: 0, nudgeY: 0 });
    });
    $("#drawFitButton")?.addEventListener("click", fitDrawing);
    $("#drawFitWarning")?.addEventListener("click", fitDrawing);
    for (const [selector, axis] of [["#drawSizeWidth", "w"], ["#drawSizeHeight", "h"],
      ["#drawOffsetX", "nudgeX"], ["#drawOffsetY", "nudgeY"], ["#drawTurn", "rotation"]]) {
      const field = $(selector);
      field?.addEventListener("change", () => {
        if (!session || !resizing()) return;
        const file = host.files()[session.index];
        const n = field.value === "" ? NaN : Number(field.value);
        const side = axis === "rotation" ? n : window.claylineUnits.toMm(n);
        const sizing = axis === "w" || axis === "h";
        const value = sizing ? host.sizeFromSide(file, axis, side) : side;
        const refusal = !Number.isFinite(value) || (sizing && value <= 0)
          ? (sizing ? "Enter a size greater than zero." : "Enter a number.")
          : host.placePass(file, { ...file, [sizing ? "sizeMm" : axis]: value });
        if (refusal) {
          field.value = field.defaultValue;
          sizeHint(refusal, true);
        }
      });
      field?.addEventListener("keydown", (event) => {
        if (event.key === "Escape") field.value = field.defaultValue;
        if (event.key === "Enter" || event.key === "Escape") field.blur();
      });
      field?.addEventListener("focus", () => { field.defaultValue = field.value; });
    }
    // Mirror and Repeat toggle: press one and the pointer carries it, press it
    // again and the tool that was out comes back.
    document.querySelectorAll("[data-draw-action]").forEach((button) => {
      button.addEventListener("click", () => {
        if (!input || button.disabled) return;
        setArrange(false);
        const action = button.dataset.drawAction;
        input.setTool(input.activeTool() === action ? shapeTool : action);
        $("#drawCanvas").focus?.({ preventScroll: true });
        syncControls();
      });
    });
    $("#drawTrayButton")?.addEventListener("click", () => {
      setArrange(false);
      if (trayOpen && ACTION_TOOLS.has(input.activeTool())) input.setTool(shapeTool);
      setTray(!trayOpen);
    });
    // Fill: one press opens its menu; pressed again while the pointer is
    // armed, it puts the pointer down.  Neither button keeps the keyboard, so
    // F reaches the bed the moment the pointer is back over it.
    $("#drawFillButton")?.addEventListener("click", (event) => {
      const button = event.currentTarget;
      button.blur();
      if (!input || button.disabled) return;
      if (input.fillArmed()) {
        armFill(null);
        return;
      }
      setFillMenu(!fillMenuOpen);
      if (fillMenuOpen) $("#drawFillMenu button").focus();
    });
    document.querySelectorAll("[data-draw-fill]").forEach((item) => {
      item.addEventListener("click", () => {
        item.blur();
        armFill(item.dataset.drawFill);
      });
    });
    // The menu goes when the artist looks elsewhere: a press anywhere outside
    // it, or Esc — which then does nothing else.
    document.addEventListener("pointerdown", (event) => {
      if (!fillMenuOpen) return;
      const target = event.target;
      if (target instanceof Element && target.closest("#drawFillMenu, #drawFillButton")) return;
      setFillMenu(false);
    }, true);
    window.addEventListener("keydown", (event) => {
      if (!fillMenuOpen) return;
      if (event.key === "Escape" || event.key === "Tab") {
        event.stopPropagation();
        setFillMenu(false);
        $("#drawFillButton").focus();
      } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        const items = [...document.querySelectorAll("[data-draw-fill]")];
        const step = event.key === "ArrowDown" ? 1 : -1;
        items[(items.indexOf(document.activeElement) + step + items.length) % items.length].focus();
      }
    }, true);
    // The Reference button, one press with one answer: no photo yet — pick
    // one; a photo placed — its handles come out; handles out — put them away.
    $("#drawReferenceButton")?.addEventListener("click", () => {
      if (!session) return;
      if (arranging) {
        setArrange(false);
        return;
      }
      if (activeReference()) {
        setArrange(true);
        return;
      }
      openReferencePicker();
    });
    $("#drawReferenceInput")?.addEventListener("change", (event) => {
      const file = event.target.files && event.target.files[0];
      // Cleared so the same photo can be picked again after an undo.
      event.target.value = "";
      if (file) placeReference(file);
    });
    // A photo dropped on the bed while drawing lands as the reference; SVG
    // artwork still goes through the drop zone in the rail.  The arrange
    // sheet accepts the same drop, so a photo swap works mid-arrange too.
    function wireReferenceDrop(surface) {
      ["dragenter", "dragover"].forEach((type) => {
        surface.addEventListener(type, (event) => {
          if (session && event.dataTransfer?.types?.includes("Files")) event.preventDefault();
        });
      });
      surface.addEventListener("drop", (event) => {
        if (!session) return;
        event.preventDefault();
        const image = referenceImageFrom(event.dataTransfer);
        if (image) {
          placeReference(image);
        } else {
          referenceNote = REFERENCE_UNREADABLE;
          scheduleReadout();
        }
      });
    }
    const dropCanvas = $("#drawCanvas");
    if (dropCanvas) wireReferenceDrop(dropCanvas);

    // The arrange strip's own controls.
    $("#drawArrangeDoneButton")?.addEventListener("click", () => setArrange(false));
    $("#drawArrangeReplaceButton")?.addEventListener("click", () => openReferencePicker());
    // Removing never touches the stored pixels: undo may still want the photo
    // back this session, and the boot sweep collects true orphans later.
    $("#drawArrangeRemoveButton")?.addEventListener("click", () => removeActiveReference());
    const fade = $("#drawArrangeFade");
    if (fade) {
      // One slider adjustment, press to release, is ONE undo step — the same
      // shape every canvas gesture has.  A keyboard nudge arrives as a lone
      // input event and closes its own step.
      fade.addEventListener("pointerdown", () => {
        if (!activeReference()) return;
        fadeGesture = true;
        host.beginGesture();
      });
      fade.addEventListener("input", () => {
        const ref = activeReference();
        const value = Number(fade.value);
        if (!ref || !Number.isFinite(value)) return;
        const lone = !fadeGesture;
        if (lone) host.beginGesture();
        ref.opacity = Math.min(1, Math.max(0, Math.round(value) / 100));
        if (lone) host.endGesture();
        syncReference();
      });
      const settleFade = () => {
        if (!fadeGesture) return;
        fadeGesture = false;
        host.endGesture();
      };
      fade.addEventListener("pointerup", settleFade);
      fade.addEventListener("pointercancel", settleFade);
      fade.addEventListener("change", settleFade);
    }
    // The sheet that owns the pointer while the photo's handles are out.
    arrangeCatch = $("#drawArrangeCatch");
    if (arrangeCatch) {
      arrangeCatch.addEventListener("pointerdown", onArrangeDown);
      arrangeCatch.addEventListener("pointermove", onArrangeMove);
      arrangeCatch.addEventListener("pointerup", onArrangeUp);
      arrangeCatch.addEventListener("pointercancel", onArrangeCancel);
      arrangeCatch.addEventListener("lostpointercapture", onArrangeCancel);
      arrangeCatch.addEventListener("pointerleave", () => {
        if (arrangeDrag) return;
        showCursor(null);
      });
      // The wheel still zooms while the photo is being arranged — the same
      // rate, and the same point-under-the-pointer promise the canvas keeps.
      arrangeCatch.addEventListener("wheel", (event) => {
        if (!view) return;
        event.preventDefault();
        const rect = arrangeCatch.getBoundingClientRect();
        view.camera.zoomAt(
          event.clientX - rect.left,
          event.clientY - rect.top,
          Math.exp(-event.deltaY * inputModule.ZOOM_RATE),
        );
      }, { passive: false });
      wireReferenceDrop(arrangeCatch);
    }
    window.addEventListener("keydown", onArrangeKeydown, true);
    // Safety nets, exactly as the gesture machine keeps them: a release the
    // sheet never saw still ends the manipulation, and a window that loses
    // focus mid-drag puts the photo back rather than leaving it half-moved.
    window.addEventListener("pointerup", onArrangeUp);
    window.addEventListener("pointercancel", onArrangeCancel);
    window.addEventListener("blur", () => cancelArrangeDrag());
    // Smooth: a wobbly drawn or imported line relaxes, corners the artist
    // meant stay put.  The slider previews live from the geometry the press
    // found; release commits ONE undo step and the slider returns to rest —
    // an action taken, not a place to stay.
    const smoothSlider = $("#drawSmooth");
    if (smoothSlider) {
      let smoothOrigin = null;
      const takeOrigin = () => {
        smoothOrigin = session.doc.strokes.map((stroke) => ({
          stroke,
          pts: stroke.pts.map((p) => ({ x: p.x, y: p.y })),
          bulges: [...stroke.bulges],
          closed: stroke.closed,
          shape: stroke.shape ? { ...stroke.shape } : null,
        }));
        host.beginGesture();
      };
      const previewSmooth = () => {
        const amount = Number(smoothSlider.value);
        for (const saved of smoothOrigin) {
          let next = null;
          if (amount > 0) {
            next = core.smoothStroke(
              core.createStroke(
                saved.pts.map((p) => ({ x: p.x, y: p.y })),
                [...saved.bulges],
                saved.closed,
              ),
              amount,
            );
          }
          const source = next || saved;
          const target = saved.stroke;
          target.pts.length = 0;
          for (const p of source.pts) target.pts.push({ x: p.x, y: p.y });
          target.bulges.length = 0;
          for (const bulge of source.bulges) target.bulges.push(bulge);
          // Smoothing rewrites the points, so a ring that has been relaxed is
          // not a ring any more and must stop saying it is.  Back at rest the
          // points are the ones it started with, so the memory comes back.
          if (next) core.forgetShape(target);
          else if (saved.shape) target.shape = { ...saved.shape };
          core.touch(target);
        }
        syncScene();
        scheduleReadout();
      };
      smoothSlider.addEventListener("pointerdown", () => {
        if (!session || smoothOrigin) return;
        takeOrigin();
      });
      smoothSlider.addEventListener("input", () => {
        if (!session) return;
        // A keyboard nudge arrives without a press and settles on `change`.
        if (!smoothOrigin) takeOrigin();
        previewSmooth();
      });
      const settleSmooth = () => {
        if (!smoothOrigin) return;
        smoothOrigin = null;
        if (session && Number(smoothSlider.value) > 0) commit();
        host.endGesture();
        smoothSlider.value = "0";
      };
      smoothSlider.addEventListener("pointerup", settleSmooth);
      smoothSlider.addEventListener("pointercancel", settleSmooth);
      smoothSlider.addEventListener("change", settleSmooth);
    }
    $("#drawFixButton")?.addEventListener("click", () => roundSharpCorners());
    // A typed number reaches the tool only when the tool can use it, and the
    // field is put right on the way out: a field reading 1 while the shape being
    // laid has three sides is the surface lying about what it will print.
    bindNumber("#drawSides", 3, 12, (value) => input?.setShapeSides(value));
    bindNumber("#drawCopies", 2, 24, (value) => input?.setRepeatCount(value));
    // An emptied radius is not an error: it is the offer — the widest bend that
    // fits — so it is pushed through as it stands.
    $("#drawCornerRadius")?.addEventListener("input", () => input?.setCornerRadius(cornerRadius()));
    $("#drawExitButton").addEventListener("click", () => close());
    $("#startDrawingButton")?.addEventListener("click", () => openNew());
    $("#addSvgsButton")?.addEventListener("click", () => $("#fileInput")?.click());
    $("#newDrawingButton")?.addEventListener("click", () => openNew());

    const coil = $("#drawCoil");
    const rail = $("#beadWidth");
    if (coil && rail) {
      coil.addEventListener("blur", syncCoil);
      coil.addEventListener("input", () => {
        const typed = coil.value;
        const measured = $("input[name='beadWidthMode'][value='measured']");
        rail.value = typed;
        if (measured && !measured.checked) {
          measured.checked = true;
          measured.dispatchEvent(new Event("input", { bubbles: true }));
        }
        // The rail's own blanket listener is what marks the job dirty; firing
        // its event keeps one path for "a setting changed" instead of two.
        rail.dispatchEvent(new Event("input", { bubbles: true }));
        syncScene();
        syncReadout();
      });
      rail.addEventListener("input", () => {
        syncCoil();
        syncScene();
        syncReadout();
      });
      document.querySelectorAll("input[name='beadWidthMode']").forEach((control) => {
        control.addEventListener("input", () => {
          syncCoil();
          syncScene();
          syncReadout();
        });
      });
    }
    ["#flattenTol", "#weldTol", "#overlap", "#nozzle", "#kiss", "#profile"]
      .forEach((selector) => {
        $(selector)?.addEventListener("input", () => {
          syncCoil();
          syncScene();
          syncReadout();
        });
      });

    // Asking for the audited path is asking to see it: Slice leaves the
    // drawing surface rather than planning behind a canvas that covers it.
    // Capture phase, so a page created but never drawn on is dropped BEFORE
    // slice() reads the page list and sends it geometry that isn't there.
    $("#sliceButton")?.addEventListener("click", () => close(), true);

    // Double-click a design in the 2D plan to edit it (PRD §4a entry 3).  The
    // plan already resolves a click to a page index through the scrubber's own
    // hit test — claylineDrawHost records the answer, and this only reads it.
    $("#planView")?.addEventListener("dblclick", () => {
      const hit = host.lastPlanHit();
      if (hit === null) return;
      openFile(hit);
    });

    // Any other mode hides the whole Draw workspace; a drawing left open behind
    // it would still be taking keystrokes.
    new MutationObserver(() => {
      if (document.body.dataset.claylineMode !== "tiles") close();
    }).observe(document.body, { attributes: true, attributeFilter: ["data-clayline-mode"] });
  }

  bind();
  syncVisibility();
  syncEmptyState();
  syncHeader();

  window.claylineDraw = Object.freeze({
    openFile,
    openNew,
    traceOver,
    close,
    isOpen: () => Boolean(session),
    activeFileIndex: () => (session ? session.index : null),
    editorState: () => session && { index: session.index, tool: shapeTool, reviewing },
    resumeEditor({ index, tool, reviewing: finished }) {
      if (!Number.isInteger(index) || !openFile(index)) return;
      const hasLines = lineCount(session.doc) > 0;
      if (["draw", "box", "ring", "polygon"].includes(tool)
        || (hasLines && ["move", "resize"].includes(tool))) chooseTool(tool);
      if (finished && hasLines) chooseTool("review");
    },
    syncVisibility,
    syncEmptyState,
    noteFilesChanged,
    noteProfileChanged,
    pageMark,
    editTip: (file) => (isConverted(file && file.svg) ? EDIT_LINES_TIP : EDIT_TIP),
    saveTip,
    visibleSVG,
    saveSVG,
    // The reference surface the arrange controls build on: read, replace or
    // clear the open pass's photo — each change one undo step, canvas synced.
    activeReference,
    setActiveReference,
    removeActiveReference,
  });
})();
