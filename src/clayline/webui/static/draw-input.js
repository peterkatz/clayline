"use strict";

// Clayline · Draw in Clay — the pointer and keyboard gesture machine.
//
// Lines decides whether to draw, bend or move a point from what is under the
// pointer. Move holds one or more whole lines or shapes.
//
//   on empty bed   tap   starts a chain, or adds the next point to one
//                  drag  draws freehand, fitted to points and arcs on release;
//                        while a chain is open it continues that SAME chain
//   on a line      drag  pulls it into a circular arc through the pointer
//                  ⌥tap  inserts a point without changing the shape
//   on a point     drag  moves it, snapping onto another anchor so ends weld
//   on the chain   tap on its FIRST point closes the loop
//                  tap on its LAST point finishes it open
//   ring tool      drag from the centre; the radius snaps so the new ring
//                  touches its neighbour and the pair prints as one stroke
//   box tool       drag from one corner to the other; ⇧ keeps it square
//   polygon tool   drag from the centre, out to a corner; ⇧ steadies the turn
//   mirror tool    drag to lay the axis; on release every line is reflected
//                  across it, in one step; ⇧ steadies the axis
//   repeat tool    the pointer carries the rosette; a click plants its centre
//                  and lays the copies, in one step. Esc puts Mirror or Repeat away.
//   move tool      click to select, Shift-click to toggle, or drag a box on
//                  empty bed. Cmd/Ctrl+A selects all. [ and ] step through
//                  individual shapes. Drag the frame's corner for proportional
//                  size, a side to stretch, or the round handle to rotate.
//                  Hold Space to pan. Esc cancels the current drag.
//   sharp corner   in the Lines tool, a click on a sharp-corner mark replaces
//                  the kink with the largest arc that fits
//   space          the one grab modifier.  Held while a ring, box or polygon
//                  is being dragged, it carries the shape at the size it has;
//                  let it go and the drag sizes again from where the shape now
//                  is.  Held over a placed line or shape, it puts a frame with
//                  four corner grips round it: drag inside to move the whole
//                  thing, drag a grip to resize it about the opposite corner.
//                  A ring and a polygon always resize uniformly; a box may
//                  stretch; a plain line scales with its bulges untouched, so
//                  its bends survive.  Over empty bed it still pans.
//   F              fills the closed area under the pointer: Concentric, then
//                  Straight rows, then empty — one undo step a press.  A press
//                  the area cannot take changes nothing and says why at the
//                  cursor; that answer IS the "is it really closed?" check.
//   armed pointer  the Fill button arms the pointer with a pattern (or with
//                  Clear): the next click inside an area applies it and hands
//                  the pointer back, and never starts a line; Esc disarms
//   keys           Enter, Escape and a double-click finish an open chain;
//                  ⌫ removes the point under the cursor, or the whole line when
//                  the cursor is not on a point, or else the fill of the area
//                  under it; middle-drag pans;
//                  the wheel zooms at the cursor; cmd/ctrl+0 frames the bed
//
// An anchor within ANCHOR_PX always beats a line within HIT_PX.  That
// precedence is what keeps a pull near an endpoint from feeling twitchy, so it
// is load-bearing, not an implementation detail.
//
// A repeat and a mirror lay ORDINARY STROKES, never a parametric object (PRD
// §9.4).  That is what keeps the Strokes and Travels readout honest: a rosette
// whose petals touch is counted as the geometry it is, and reports the merge it
// will actually print.
//
// This module owns no pixels and no app state.  It reads the document, edits it
// through draw-core's operations, and hands the view the transient layer to
// paint:
//
//   createInput({canvas, view, doc, actions, settings}) -> input
//   input.setTool("draw" | "move" | "ring" | "box" | "polygon" | "mirror" | "repeat" | "resize")
//   input.setShapeSides(n)      how many sides the polygon tool lays (>= 3)
//   input.setRepeatCount(n)     arms in a repeat, the original included (>= 2)
//   input.setCornerRadius(mm)   the corner fix's radius; null for the offer,
//                               which is the largest arc that fits, capped at
//                               four nozzles
//   input.setSelection(strokes) what a repeat or a mirror acts on; null (the
//                               default) means the whole drawing
//   input.armFill(pattern)      "concentric", "rows" or "clear" arms the pointer
//                               for one click inside an area; null disarms
//   input.activeTool() / input.isChaining()    what the surface can say aloud
//   input.finishLine()          finish the current line, as Enter does
//   input.shapeSides() / input.repeatCount() / input.cornerRadius()
//   input.fillArmed()           what the pointer is armed with, or null
//   input.destroy()
//
//   doc       the draw-core document being edited, or a function returning it
//             (a host that can switch pages passes the getter, so a gesture can
//             never edit the page the artist just left).
//   actions   {onCommit(label, {draft}), onDocChanged(), onFillState(state)}.
//             onDocChanged fires on every mutation, many times per drag — the
//             host coalesces it.  onCommit fires ONCE per gesture and only when
//             the document changed. A draft changes only a lone start point
//             that is never written to SVG. onFillState, optional, fires when
//             what the Fill button should show changes: {armed, pattern},
//             armed being what the pointer carries and pattern the fill of the
//             area under it (both null when there is none). onChainChange(open)
//             tells the shell when the next point will continue an open line,
//             including when Enter finishes it without an edit. exitAction() hands
//             the pointer back to the tool the shell remembers before Mirror
//             or Repeat was armed. exitResize() returns to line editing.
//   settings  optional {tol, weldTol, bead, overlap, snap, placement, fill}, or
//             a function returning them; the engine's own defaults when omitted.
//             bead and overlap are read at gesture time because ring contact is
//             bead × overlap and must never be a hardcoded millimetre.
//             `placement` is the active page's turn, offset and scale on the bed —
//             the same number handed to view.setScene — and it is what turns a
//             pointer position into DOCUMENT millimetres.  `fill`, optional,
//             is {tol, weldTol, bead, overlap} as the host measures fills,
//             taken as given, zeros included.
//
// The view is draw-canvas.js, and this uses exactly its published surface:
//
//   view.camera.toMM(x, y)       canvas-local CSS pixels -> bed millimetres.
//        Those pixels are clientX/clientY minus getBoundingClientRect(), the
//        only mapping that survives page zoom and devicePixelRatio != 1
//        (measured, PRD §7) — the pointer's element-relative offset properties
//        are never read in this file.
//   view.camera.mm(px)           a SCREEN length in millimetres, live: the hit
//        radii are quoted in pixels and converted on every use.
//   view.camera.panBy(dx, dy)    screen pixels
//   view.camera.zoomAt(x, y, k)  zooms about a screen point, which stays put;
//        the camera owns the scale limits, so no clamp is duplicated here.
//   view.camera.fit()            frames the bed (cmd/ctrl+0)
//   view.setOverlay(overlay)     the transient gesture layer, REPLACED whole.
//        Its arrays and points are LIVE state, valid for the coming frame only.
//        Coordinates are the active document's frame, the one hit-tested here.
//   view.requestDraw()           one redraw per animation frame.  This module
//        calls it on every change and never paints; coalescing is the view's
//        rAF, never a redraw per pointer event (PRD §7).
//
// ONE GESTURE IS ONE UNDO STEP.  Every path that can change the document runs
// inside a gesture record, marks it changed, and ends through finishGesture(),
// which calls actions.onCommit(label) exactly once and only when something
// actually moved.  A click that moves nothing commits nothing: the prototype
// takes a speculative snapshot and pops it again on a dead click
// (draw-in-clay.html:699-702); taking none at all is the same guarantee with
// nothing left to unwind.
//
// Every gesture is cancel-safe.  pointercancel, a lost capture and Escape
// mid-drag all revert what the drag had written and commit nothing, so the
// document is never left half-edited.
//
// The maths is draw-core's, which was measured in
// docs/prototypes/draw-in-clay.html rather than argued.  Departures from the
// prototype's BEHAVIOUR are marked PORT NOTE and each says what forced it.

((root, factory) => {
  // draw-core.js is loaded before this file in index.html; under node it is
  // required by name, so the gates can drive the machine with a stub canvas.
  const core = typeof module === "object" && module.exports
    ? require("./draw-core.js")
    : (root.ClaylineDrawCore || root.claylineDrawCore);
  const api = factory(core);
  if (typeof module === "object" && module.exports) module.exports = api;
  // Both casings, as draw-core.js publishes them.
  if (root) { root.ClaylineDrawInput = api; root.claylineDrawInput = api; }
})(typeof window !== "undefined" ? window : globalThis, (core) => {
  const { HIT_PX, ANCHOR_PX, DRAG_PX, SNAP_PX } = core;

  // Wheel delta to zoom factor, from the prototype.  The scale LIMITS are the
  // camera's, not this module's — one place, or they drift.
  const ZOOM_RATE = 0.0016;

  // A ring is four quarter arcs: an exact circle with four editable points.
  // A quarter turn is theta = pi/2, and bulge = tan(theta / 4).
  const QUARTER_BULGE = Math.tan(Math.PI / 8);

  // The tools the surface can be in.  Everything except "draw" owns the pointer
  // outright: what the gesture does is the tool's, not what happens to be under
  // the finger.
  const TOOLS = new Set(["draw", "move", "ring", "box", "polygon", "mirror", "repeat", "resize"]);

  // ⇧ steadies a dragged direction to 15° steps — twelve to the half turn, so a
  // mirror axis lands square and on the diagonals without being hunted for.
  const AXIS_STEP = Math.PI / 12;

  // What the corner fix uses when the artist has not typed a radius: the largest
  // arc that fits, but never wider than four nozzles.  Past that the corner they
  // pointed at has become a curve they did not draw.
  const CORNER_CAP = 4;

  // A ghost is rebuilt on every pointer move, and a repeat multiplies whatever
  // it is given.  Past this many strokes the copies are still laid on release —
  // it is the GHOST that steps aside, and the label says so, because a preview
  // that silently thins out is worse than one that admits it is off.
  const GHOST_MAX = 600;

  // What the polygon tool calls what it is about to lay.  Past twelve sides
  // nobody asks for a shape by name.
  const SHAPE_NAMES = {
    3: "Triangle", 4: "Square", 5: "Pentagon", 6: "Hexagon", 7: "Heptagon",
    8: "Octagon", 9: "Nonagon", 10: "Decagon", 11: "Hendecagon", 12: "Dodecagon",
  };

  const shapeName = (n) => SHAPE_NAMES[n] || `${n} sides`;

  // How wide the shape sits on the bed, measured through its centre: flat to
  // flat where the sides come in pairs, corner to flat where they do not.  It is
  // the number an artist reaches for a ruler to check, unlike the radius out to
  // a corner that the drag itself is made of.
  const acrossFlats = (r, n) => (
    n % 2 === 0 ? 2 * r * Math.cos(Math.PI / n) : r * (1 + Math.cos(Math.PI / n))
  );

  const ORIGIN = Object.freeze({ x: 0, y: 0 });

  const dist = (a, b) => Math.hypot(b.x - a.x, b.y - a.y);

  // What the pointer says about a fill, at the cursor.  The press itself is
  // the answer to "is it really closed?": the area shades at once, or one of
  // these says why it did not, and a refused press changes nothing.  They are
  // read on the bed while the artist's eyes are on the clay, so they are short
  // and say what to do about it.
  const FILL_SAYS = Object.freeze({
    open: "Not closed — there's a gap here",
    outside: "Nothing closed here to fill",
    "on-line": "Point inside the area, not on its line",
    chain: "Finish this line first — Enter",
    "no-fill": "No fill here to clear",
    waiting: "This fill is waiting: its area isn't closed any more",
  });

  // A refusal stays at the cursor until the pointer moves this far on, so it
  // can be read without chasing it and is gone once the artist has moved on.
  const NOTE_PX = 24;

  // The pointer, armed: a crosshair whose centre is the spot that will fill,
  // carrying a swatch of what it will lay — nested edges for Concentric, rows
  // for Straight rows, a slash for Clear.  The page's colours, written in
  // because a cursor is drawn by the system, not the canvas.
  const FILL_GLYPHS = Object.freeze({
    concentric: "<rect x='13.5' y='13.5' width='6' height='6'/><rect x='15.5' y='15.5' width='2' height='2'/>",
    rows: "<path d='M11 17l6-6M11 22l11-11M16 22l6-6'/>",
    clear: "<path d='M11 22l11-11'/>",
  });

  function fillCursor(arm) {
    const ink = arm === "clear" ? "#a14c23" : "#7f3421";
    const svg = "<svg xmlns='http://www.w3.org/2000/svg' width='24' height='24' fill='none' stroke-linecap='round'>"
      + "<path d='M6 1v10M1 6h10' stroke='#fbfaf6' stroke-width='3'/>"
      + "<path d='M6 1v10M1 6h10' stroke='#1f211f' stroke-width='1.2'/>"
      + "<rect x='10.5' y='10.5' width='12' height='12' rx='1' fill='#fbfaf6' stroke='#7f3421' stroke-width='1.2'/>"
      + `<g stroke='${ink}' stroke-width='1.2'>${FILL_GLYPHS[arm]}</g></svg>`;
    return `url("data:image/svg+xml,${encodeURIComponent(svg)}") 6 6, crosshair`;
  }

  // What F lays next after a pattern, or null when the next press empties it.
  function nextPattern(pattern) {
    const at = core.FILL_PATTERNS.indexOf(pattern);
    return at >= 0 && at + 1 < core.FILL_PATTERNS.length ? core.FILL_PATTERNS[at + 1] : null;
  }

  const ARMS = new Set([...core.FILL_PATTERNS, "clear"]);

  function createInput({ canvas, view, doc, actions = {}, settings } = {}) {
    // The window is reached through the canvas rather than the global, so the
    // machine can be driven headless with a stub element.
    const win = canvas && canvas.ownerDocument ? canvas.ownerDocument.defaultView : null;

    const state = {
      tool: "draw",
      chain: null,      // the stroke being tapped out, or null
      gesture: null,    // the drag in flight, or null
      cursor: null,     // last pointer position in bed mm — what ⌫ acts on
      hover: null,      // {stroke, anchor} under the pointer
      grab: null,       // in Move or with Space held: the frame under the pointer
      picked: null,     // Move keeps the selected shapes and their common axes
      detail: null,     // a point or segment explicitly clicked in Lines
      menuPreview: null, // keep the right-click target lit while using its menu
      snap: null,       // the snap the artist can see, and whether it welds
      corner: null,     // the sharp-corner mark under the pointer, and its fix
      selection: null,  // what a repeat or a mirror acts on, or null for all
      sides: 6,         // the polygon tool's side count, until the shell says
      copies: 6,        // arms in a repeat, the original included
      radius: null,     // the corner fix's radius in mm, or null for the offer
      fillArm: null,    // what the Fill button armed the pointer with, or null
      fillHint: null,   // what the pointer says about the fill under it
      fillNote: null,   // a refused press's answer, held at the cursor
      space: false,
      destroyed: false,
    };
    // What the Fill button was last told, so it hears only of a change.
    let reported = { armed: null, pattern: null };
    let reportedChain = false;

    const docOf = () => (typeof doc === "function" ? doc() : doc);

    // Physics the gestures need: what a freehand trace settles to, how near an
    // end has to be to weld, the bead/overlap pair that decides where a ring
    // must sit to print as one stroke, and the hole the clay comes out of, which
    // is what caps the corner fix.  A host that does not say what nozzle is
    // fitted gets the coil width, which is the closest true number there is —
    // never a constant that would outlive a change of nozzle in silence.
    const pageScale = () => view.camera.pageScale || 1;
    const dimension = (mm, digits = 1) => win?.claylineUnits?.fmt?.(mm, digits)
      ?? `${mm.toFixed(digits)} mm`;
    const bare = (mm) => win?.claylineUnits?.fmtBare?.(mm, 1) ?? mm.toFixed(1);

    function physics() {
      const given = (typeof settings === "function" ? settings() : settings) || {};
      const pick = (value, fallback) => (Number.isFinite(value) && value > 0 ? value : fallback);
      const at = given.placement;
      const bead = pick(given.bead, core.DEFAULT_BEAD);
      return {
        tol: pick(given.tol, core.DEFAULT_TOL),
        weldTol: pick(given.weldTol, core.DEFAULT_WELD_TOL),
        bead: bead / pageScale(),
        nozzle: pick(given.nozzle, bead) / pageScale(),
        overlap: pick(given.overlap, core.DEFAULT_OVERLAP),
        snap: given.snap === undefined ? true : Boolean(given.snap),
        placement: at && Number.isFinite(at.x) && Number.isFinite(at.y) ? at : ORIGIN,
      };
    }

    // Hit radii are quoted in SCREEN pixels and converted through the live view
    // scale on every use, so the target does not shrink when the artist zooms
    // out (PRD §7).
    const mmOf = (px) => view.camera.mm(px) / pageScale();

    // What a fill is measured with, and the line hit radius, so a press ON a
    // line is refused rather than guessing which side of it was meant.  A host
    // that measures fills itself hands its numbers over as settings().fill,
    // and they are taken as given — the shell's are the rail's own, the ones
    // the slice reads, zeros and the pass's Size included — so the pointer
    // answers for the very areas the bed shades.  Without one, the gesture
    // physics stand in.
    function fillOptions() {
      const given = (typeof settings === "function" ? settings() : settings) || {};
      const own = given.fill && typeof given.fill === "object" ? given.fill : physics();
      return {
        tol: own.tol, weldTol: own.weldTol, bead: own.bead, overlap: own.overlap, hit: mmOf(HIT_PX),
      };
    }

    // Canvas-local CSS pixels: clientX/clientY minus the element rect, and
    // nothing else, at any page zoom or device pixel ratio.
    function localOf(event) {
      const rect = canvas.getBoundingClientRect();
      return { x: event.clientX - rect.left, y: event.clientY - rect.top };
    }

    // The camera inverts the same rotation, scale and translation it painted.
    function bedOf(event) {
      const local = localOf(event);
      const bed = view.camera.toMM(local.x, local.y);
      if (view.camera.toPage) return view.camera.toPage(bed);
      // Simple cameras without a page transform use the host's offset.
      const at = physics().placement;
      return { x: bed.x / pageScale() - at.x, y: bed.y / pageScale() - at.y };
    }

    // Ends are the only thing the planner welds (PRD §3.5): an open stroke's
    // first or last point.  A snap onto a mid-point still lands the two points
    // together, but it joins nothing — so the view must not promise a join.
    const freeEnd = (stroke, i) => !stroke.closed && (i === 0 || i === stroke.pts.length - 1);

    /* ---------- the transient layer the view paints --------------------- */

    function overlay() {
      const g = state.gesture;
      const chain = state.chain;
      const active = [];
      if (state.hover && state.hover.stroke) active.push(state.hover.stroke);
      if (chain && !active.includes(chain)) active.push(chain);
      if (g && g.stroke && !active.includes(g.stroke)) active.push(g.stroke);

      let rubber = null;
      if (g && g.kind === "mirror" && g.moved) {
        // The mirror's band is the axis itself, and it reads in degrees: a
        // length would say nothing about where the reflection lands.
        const load = sourceStrokes().length;
        rubber = {
          from: g.a, to: g.b, mm: dist(g.a, g.b),
          label: `Mirror · ${axisAngle(g).toFixed(0)}°${heavyNote(load)}`,
        };
      } else if (chain && chain.pts.length && state.cursor && (!g || g.kind === "pending")) {
        const from = chain.pts[chain.pts.length - 1];
        const to = state.snap ? state.snap.p : state.cursor;
        rubber = { from, to, mm: dist(from, to) };
      }

      const shown = preview(g);
      const mark = state.corner && state.corner.stroke.pts[state.corner.i];

      // The grab frame, in the document's own millimetres and live: while the
      // gesture runs it is measured off the stroke as it moves, so the frame the
      // artist is holding is the frame round what is actually there. Move
      // adds the selection's oriented box to the four ordinary corner grips.
      const whole = state.tool === "resize";
      const held = g && (g.kind === "grab" || g.kind === "resize") ? g : null;
      const marquee = g?.kind === "marquee" && g.rect ? g : null;
      const picked = state.tool === "move" && !state.fillArm && !marquee ? state.picked : null;
      const framed = picked?.stroke || (held ? held.stroke : state.grab?.stroke);
      const frame = whole ? actions.passFrame() : picked?.strokes.length > 1 ? groupFrame(picked.box)
        : framed ? grabFrame(framed, physics().tol) : null;

      // A refused press's answer wins over what the pointer says in passing,
      // and neither speaks over a drag.
      const hint = state.fillHint;
      const note = g ? null : (state.fillNote || (hint && hint.note));
      const target = state.menuPreview || state.detail;

      return {
        tool: state.tool,
        gesture: g ? g.kind : null,
        cursor: state.cursor,
        hover: state.hover,
        chain,
        drag: g && g.stroke ? g.stroke : null,
        active,
        selection: target ? target.highlight || target.strokes
          : marquee ? marquee.strokes : picked?.strokes || state.selection,
        editTarget: Boolean(target),
        editPoint: target?.point != null ? target.stroke.pts[target.point] : null,
        marquee: marquee?.rect || null,
        // Always present, even as null: the renderer treats a missing `rubber`
        // as "derive one from the chain", and a freehand drag continuing a chain
        // must show the trace, not a band to wherever the pointer is.
        rubber,
        freehand: g && g.kind === "freehand" ? g.raw : null,
        ring: g && g.kind === "ring" && g.moved
          ? { centre: g.centre, r: g.r, tangent: g.tangent }
          : null,
        // The clay a release would lay, and what it measures.
        preview: shown ? shown.strokes : null,
        previewLabel: shown && shown.label && shown.at
          ? { text: shown.label, at: shown.at }
          : null,
        grab: frame && !state.menuPreview
          ? {
            stroke: framed,
            rect: {
              minX: frame.minX, minY: frame.minY, maxX: frame.maxX, maxY: frame.maxY,
            },
            grips: frame.corners,
            grip: held ? held.grip : (whole || state.grab?.stroke === framed) ? state.grab?.grip : null,
            box: picked?.box,
            motion: held?.motion,
            hoverOnly: state.tool === "move" && !picked,
            kind: whole ? "pass" : picked?.strokes.length > 1 ? "group" : core.shapeKind(framed),
            held: Boolean(held),
          }
          : null,
        // The offered fix, on the mark the artist can already see.
        corner: mark
          ? {
            p: { ...mark },
            radius: state.corner.radius,
            label: `Round this corner · ${dimension(state.corner.radius * pageScale())}`,
          }
          : null,
        snap: state.snap,
        // The fill layer.  The pill at the cursor; the loose ends a "not
        // closed" answer rings; and, while the pointer is armed, the area the
        // click would fill.  All in the active document's frame.
        fillNote: note ? { text: note.text, at: note.at, warn: note.warn } : null,
        fillGaps: note && note.gaps ? note.gaps : null,
        fillTarget: !g && hint && hint.target ? hint.target : null,
        fillArm: state.fillArm,
      };
    }

    // The Fill button shows what the pointer is armed with, or the fill of the
    // area under it; it hears of a change, never of every pointer move.
    function reportFill() {
      const pattern = state.fillHint ? state.fillHint.pattern : null;
      if (reported.armed === state.fillArm && reported.pattern === pattern) return;
      reported = { armed: state.fillArm, pattern };
      if (actions.onFillState) actions.onFillState({ ...reported });
    }

    let reportedDetail = null;
    function publish() {
      view.setOverlay(overlay());
      view.requestDraw();
      reportFill();
      if (lastBox !== state.picked?.box || reportedDetail !== state.detail) {
        lastBox = state.picked?.box;
        reportedDetail = state.detail;
        actions.onTransformChange?.();
      }
      if (reportedChain !== Boolean(state.chain)) {
        reportedChain = Boolean(state.chain);
        actions.onChainChange?.(reportedChain);
      }
    }

    /* ---------- gestures, and the one place an undo step is made -------- */

    function noteChange(label, { draft = false, deletion = null } = {}) {
      const g = state.gesture;
      if (g) {
        g.draft = draft && (!g.changed || g.draft);
        g.changed = true;
        if (deletion) g.deletion = deletion;
        if (label) g.label = label;
      }
      if (actions.onDocChanged) actions.onDocChanged();
    }

    function releaseCapture(pointerId) {
      if (pointerId === null || pointerId === undefined) return;
      try { canvas.releasePointerCapture(pointerId); } catch { /* already released */ }
    }

    function startGesture(g) {
      state.gesture = g;
      return g;
    }

    function finishGesture() {
      const g = state.gesture;
      state.gesture = null;
      if (!g) return;
      releaseCapture(g.pointerId);
      if (g.changed && g.motion) {
        const { a, b, c, d, e, f } = g.motion.matrix;
        if (Math.max(Math.abs(1 - a), Math.abs(b), Math.abs(c), Math.abs(1 - d),
          Math.abs(e), Math.abs(f)) < 1e-9) {
          restoreTransform(g);
          actions.onCancel?.();
          return;
        }
      }
      if (g.changed) actions.onCommit?.(g.label, { draft: g.draft, motion: g.motion, deletion: g.deletion });
      if (g.motion) rememberFrame();
    }

    // Revert whatever the drag had already written.  A cancelled gesture leaves
    // the document exactly as it was and commits nothing.
    function cancelGesture() {
      const g = state.gesture;
      if (!g) return;
      if (g.kind === "anchor" && g.moved) core.moveAnchor(g.stroke, g.i, g.origin);
      if (g.kind === "bend" && g.moved) {
        g.stroke.bulges[g.span] = g.origin;
        core.touch(g.stroke);
      }
      // Point edits forget a shape's resize rules. Cancelling restores those
      // too, so a ring still resizes as a circle on the next Space-drag.
      if (g.moved && g.originalShape) g.stroke.shape = g.originalShape;
      // A grab is undone by the call that made it, with nothing in it: every
      // point goes back to the snapshot the gesture started from.
      if (g.kind === "grab" && g.moved) {
        if (g.box) restoreTransform(g);
        else core.reshapeStroke(g.stroke, g.base, {});
      }
      if (g.kind === "resize") actions.placePass(null);
      state.gesture = null;
      state.snap = null;
      releaseCapture(g.pointerId);
      // Nothing is held any more, so the closed hand goes: a cancelled grab
      // must not leave the pointer saying it still has the stroke.
      canvas.style.cursor = cursorFor();
      if (g.moved && g.kind !== "resize" && actions.onDocChanged) actions.onDocChanged();
      // The gesture is over even though nothing was committed: the host must
      // hear that, or the gate it raised for the drag stays shut and no later
      // change is ever recorded (Escape, a lost window, a tool change).
      if (g.kind !== "marquee" && actions.onCancel) actions.onCancel();
      publish();
    }

    // Keyboard edits are gestures too — one key, one undo step.
    function keyEdit(label, run) {
      startGesture({ kind: "key", label, changed: false, pointerId: null });
      run();
      finishGesture();
    }

    /* ---------- the chain ------------------------------------------------ */

    // Undo, a page switch or a reload replaces the whole document; a chain that
    // is no longer in it must not keep taking points.
    function liveChain() {
      if (state.chain && !docOf().strokes.includes(state.chain)) {
        state.chain = null;
        state.snap = null;
      }
      return state.chain;
    }

    // PORT NOTE: the prototype leaves a one-point chain in the document when it
    // is finished (draw-in-clay.html:743).  That point draws nothing, saves
    // nothing — toSVG skips strokes under two points — but it does count as a
    // stroke in the Strokes readout, which is the one number this surface exists
    // to keep honest.  So a chain that never got a second point is removed.
    function finishChain() {
      const chain = liveChain();
      state.chain = null;
      state.snap = null;
      if (!chain) return;
      if (chain.pts.length < 2 && core.removeStroke(docOf(), chain)) {
        noteChange("Finish line", { draft: true });
      }
    }

    // A freehand drag begun while a chain is open continues that SAME chain: the
    // span from the chain's last point to where the drag started is a straight
    // connector, and the fitted points carry their own bulges after it.
    function appendFit(chain, fit) {
      chain.pts.push({ ...fit.pts[0] });
      chain.bulges.push(0);
      for (let i = 1; i < fit.pts.length; i++) {
        chain.pts.push({ ...fit.pts[i] });
        chain.bulges.push(fit.bulges[i - 1] || 0);
      }
      if (fit.closed) {
        // The trace came back to where it started.  The chain's own start is
        // somewhere else, so keep the drawn loop by walking back to the first
        // fitted point instead of closing the chain.
        chain.pts.push({ ...fit.pts[0] });
        chain.bulges.push(fit.bulges[fit.pts.length - 1] || 0);
      }
      core.touch(chain);
    }

    function ringStroke(centre, radius) {
      const pts = [];
      const bulges = [];
      for (let i = 0; i < 4; i++) {
        const t = (i / 4) * Math.PI * 2;
        pts.push({ x: centre.x + radius * Math.cos(t), y: centre.y + radius * Math.sin(t) });
        bulges.push(QUARTER_BULGE);
      }
      return core.createStroke(pts, bulges, true, { kind: "ring" });
    }

    /* ---------- the shape tools, the repeat and the mirror --------------- */

    // ⇧ on a corner drag: the box keeps the longer side and squares up on it, so
    // the corner stays in the quadrant the pointer is in rather than jumping
    // across the drag.
    function squareOff(a, p, on) {
      if (!on) return p;
      const dx = p.x - a.x;
      const dy = p.y - a.y;
      const side = Math.max(Math.abs(dx), Math.abs(dy));
      return { x: a.x + (dx < 0 ? -side : side), y: a.y + (dy < 0 ? -side : side) };
    }

    // ⇧ on a direction: the same length, turned to the nearest 15° on the bed.
    function steadyAngle(a, p, on) {
      if (!on) return p;
      const length = dist(a, p);
      const offset = (view.camera.pageDegrees || 0) * Math.PI / 180;
      const angle = Math.atan2(p.y - a.y, p.x - a.x) + offset;
      const turn = Math.round(angle / AXIS_STEP) * AXIS_STEP - offset;
      return { x: a.x + length * Math.cos(turn), y: a.y + length * Math.sin(turn) };
    }

    // The shape a box or polygon drag currently describes.  One call, used by
    // the ghost and by the release alike, so what the artist is looking at is
    // exactly what lands.
    function shapeOf(g) {
      if (g.kind === "box") return core.rectStroke(g.a, g.b);
      const radius = dist(g.a, g.b);
      const turn = Math.atan2(g.b.y - g.a.y, g.b.x - g.a.x);
      // The pointer holds a CORNER, the same quantity the ring tool drags out,
      // so swapping tool mid-thought does not change what the drag means.
      return core.polygonStroke(g.a, radius, state.sides, turn);
    }

    // What a repeat or a mirror acts on: the host's selection while it holds
    // strokes that are still in the drawing, the whole drawing otherwise.  Undo
    // or a page switch can retire a selected stroke without telling us, and
    // copying a stroke the document no longer has would put back what the artist
    // just removed.
    function sourceStrokes() {
      const active = docOf();
      if (state.selection) {
        // Through a set, not through indexOf per selected stroke: this runs on
        // every pointer move, and a selection inside a lattice would otherwise
        // cost the two multiplied together.
        const held = new Set(active.strokes);
        const live = state.selection.filter((stroke) => held.has(stroke));
        if (live.length) return live;
      }
      return active.strokes;
    }

    // Both of these build the copies in full before anything is added, so the
    // list they walk is never the list they are about to grow.
    function mirrorAll(a, b) {
      const made = [];
      for (const stroke of sourceStrokes()) {
        const copy = core.mirrorStroke(stroke, a, b);
        if (copy) made.push(copy);
      }
      return made;
    }

    const copiesAbout = (centre) => core.radialCopies(sourceStrokes(), centre, state.copies);

    // A mirror axis has no direction: the line at 200° is the line at 20°, and
    // the reading must not flip over when the drag crosses the upright.
    function axisAngle(g) {
      const deg = (Math.atan2(g.b.y - g.a.y, g.b.x - g.a.x) * 180) / Math.PI
        + (view.camera.pageDegrees || 0);
      return ((deg % 180) + 180) % 180;
    }

    const tooHeavy = (count) => count > GHOST_MAX;
    const heavyNote = (count) => (tooHeavy(count) ? " · too many lines to preview" : "");

    // The ghost of what the release will commit, and the words for it: the same
    // calls the commit makes, on the same numbers, so the preview is never a
    // promise the document does not keep.  Null when there is nothing to show.
    function preview(g) {
      if (g?.kind === "grab" && g.box && g.moved && g.grip !== null) {
        const { width, height } = state.picked.box;
        const label = g.grip === ROTATE
          ? `${Math.round((g.turn || 0) * 180 / Math.PI)}°`
          : `${bare(width * pageScale())} × ${dimension(height * pageScale())}`;
        return { strokes: null, label, at: state.cursor };
      }
      if (g && (g.kind === "box" || g.kind === "polygon")) {
        if (!g.moved) return null;
        const shape = shapeOf(g);
        if (!shape) return null;
        if (g.kind === "box") {
          const w = Math.abs(g.b.x - g.a.x) * pageScale();
          const h = Math.abs(g.b.y - g.a.y) * pageScale();
          return {
            strokes: [shape],
            label: `${bare(w)} × ${dimension(h)}`,
            at: { x: (g.a.x + g.b.x) / 2, y: Math.max(g.a.y, g.b.y) },
          };
        }
        const radius = dist(g.a, g.b);
        return {
          strokes: [shape],
          label: `${shapeName(state.sides)} · ${dimension(acrossFlats(radius * pageScale(), state.sides))} across`,
          at: { x: g.a.x, y: g.a.y + radius },
        };
      }

      if (g && g.kind === "mirror") {
        // The axis carries its own reading, on the band; the ghost is the
        // reflection itself.
        if (!g.moved) return null;
        const load = sourceStrokes().length;
        return { strokes: tooHeavy(load) ? null : mirrorAll(g.a, g.b), label: null, at: null };
      }

      // The rosette follows the pointer until the click plants it.
      const centre = g && g.kind === "repeat" ? g.centre : (state.tool === "repeat" ? state.cursor : null);
      if (!centre) return null;
      const load = sourceStrokes().length * Math.max(0, state.copies - 1);
      return {
        strokes: tooHeavy(load) ? null : copiesAbout(centre),
        label: `${state.copies} copies${heavyNote(load)}`,
        at: centre,
      };
    }

    /* ---------- the corner fix ------------------------------------------- */

    // What "Round this corner" would use here: the largest arc that fits, capped
    // by the radius the artist typed, or by four nozzles when they have typed
    // none.  Zero when there is no corner at this anchor at all.
    function cornerFix(stroke, i, feel) {
      const largest = core.maxCornerRadius(stroke, i);
      const wanted = state.radius === null ? feel.nozzle * CORNER_CAP : state.radius / pageScale();
      const radius = Math.min(largest, wanted);
      // draw-core will not build a fillet finer than the tolerance the path is
      // flattened at, because one could not show up in what prints — so below it
      // there is no fix to offer, and offering one would be a dead promise.
      return radius >= core.DEFAULT_TOL ? radius : 0;
    }

    // The fix for this anchor, or 0 when the anchor is not one of the sharp-
    // corner marks.  The findings are draw-core's own — the same call the canvas
    // marks its dots from — so the target the artist clicks is the mark they can
    // see, never a second opinion about what a corner is.  Points are copied
    // into the findings, so the coordinates match exactly.
    function cornerAnchor(stroke, i, feel) {
      const p = stroke.pts[i];
      if (!p) return 0;
      const found = core.findings(stroke, { nozzle: feel.nozzle });
      for (const mark of found.corners) {
        if (mark.x === p.x && mark.y === p.y) return cornerFix(stroke, i, feel);
      }
      return 0;
    }

    /* ---------- the grab frame: Move or Space over a placed shape -------- */

    // An explicit one-click Fill temporarily borrows the pointer.
    const grabbing = () => state.space || (state.tool === "move" && !state.fillArm);
    const ROTATE = 8;
    let lastBox;

    // A grip is as big a target as a point is, so the corner an artist can see
    // is the corner they can hit.
    const GRIP_PX = ANCHOR_PX;

    // These two always resize uniformly: a ring must stay a circle and a
    // polygon must stay regular, so neither one ever takes two scale factors.
    const UNIFORM = new Set(["ring", "polygon"]);

    // A shape in flight that Space can carry.
    const CARRIED = new Set(["ring", "box", "polygon"]);

    const grabWord = (stroke) => core.shapeKind(stroke) || "line";

    // Hovering in Move visits every stroke. Measure each just once, until the
    // artist changes that stroke or the curve tolerance.
    const grabFrames = new WeakMap();
    function grabFrame(stroke, tol) {
      const held = grabFrames.get(stroke);
      if (held && held.rev === stroke.rev && held.tol === tol) return held.frame;
      const frame = core.strokeFrame(stroke, tol);
      grabFrames.set(stroke, { rev: stroke.rev, tol, frame });
      return frame;
    }

    // Move uses one frame per selection. Changing membership starts a new
    // frame. Grabbing another member of a turned selection keeps its axes.
    function pick(stroke) {
      pickMany(stroke ? [stroke] : []);
    }

    function pickMany(strokes) {
      if (!strokes.length) { state.picked = null; return; }
      const current = state.picked;
      if (strokes.length === current?.strokes.length && strokes.every(s => current.members.has(s))) return;
      const stroke = strokes[strokes.length - 1];
      const tol = physics().tol;
      const frame = strokes.length === 1 ? grabFrame(stroke, tol) : core.documentBounds({ strokes }, tol);
      state.picked = {
        stroke, strokes, members: new Set(strokes),
        frames: new Map(),
        box: { center: frame.center, width: frame.maxX - frame.minX,
          height: frame.maxY - frame.minY, angle: 0 },
      };
      rememberFrame();
    }

    function toggleStroke(stroke) {
      const current = state.picked;
      if (!current) pick(stroke);
      else if (current.members.has(stroke)) pickMany(current.strokes.filter(s => s !== stroke));
      else pickMany([...current.strokes, stroke]);
    }

    function groupFrame(box) {
      const corners = core.transformHandles(box, 0).slice(0, 4);
      const x = corners.map(p => p.x), y = corners.map(p => p.y);
      return { corners, minX: Math.min(...x), minY: Math.min(...y),
        maxX: Math.max(...x), maxY: Math.max(...y) };
    }

    function selectAll(on = true) {
      if (state.tool !== "move" || state.gesture || state.fillArm) return false;
      pickMany(on ? docOf().strokes.filter(s => s.pts.length >= 2) : []);
      if (state.cursor) updateHover(state.cursor);
      else state.grab = null;
      publish();
      return true;
    }

    function selectionIsLive(selected) {
      const current = docOf().strokes;
      if (selected.strokes.length === 1) return current.includes(selected.stroke);
      const live = new Set(current);
      return selected.strokes.every(s => live.has(s));
    }

    // A click in Lines selects only the piece under the pointer. The short
    // preview has its real arc and endpoints, even for the last span of a loop.
    function lineTarget(stroke, span, point) {
      const target = { stroke, strokes: [stroke] };
      if (point != null && stroke.pts.length > 2) {
        target.point = point;
      } else if (span != null && core.spanCount(stroke) > 1) {
        target.span = span;
        target.highlight = [core.createStroke(core.spanEnds(stroke, span), [stroke.bulges[span] || 0])];
      }
      target.highlight ??= target.strokes;
      return target;
    }

    function deleteTarget() {
      if (state.fillArm) return null;
      if (state.tool === "move") return state.picked;
      return state.tool === "draw" ? state.detail : null;
    }

    function deleteLabel(target = deleteTarget()) {
      if (!target) return "";
      if (target.strokes.length > 1) return `Delete ${target.strokes.length} shapes`;
      if (target.point != null) return "Delete point";
      if (target.span != null) return "Delete segment";
      return target.stroke.closed ? "Delete shape" : "Delete line";
    }

    function removeTarget(target = deleteTarget()) {
      if (!target || state.destroyed || state.gesture || state.fillArm || !selectionIsLive(target)) return false;
      const doc = docOf();
      const { stroke, strokes, span, point } = target;
      const label = target.strokes.length === 1 && point == null && span == null
        ? "Delete line" : deleteLabel(target);
      keyEdit(label, () => {
        if (point != null) {
          if (!core.deleteAnchor(stroke, point)) return;
        } else if (span != null) {
          if (!core.deleteSpan(doc, stroke, span)) return;
        } else if (strokes.length > 1) {
          const gone = new Set(strokes);
          doc.strokes = doc.strokes.filter(s => !gone.has(s));
        } else if (!core.removeStroke(doc, stroke)) return;

        if (strokes.includes(state.chain)) state.chain = null;
        state.cursor = state.detail = state.hover = state.corner = state.snap = state.grab = null;
        pick(null);
        const draft = stroke.pts.length < 2;
        noteChange(null, {
          draft, deletion: { removed: point == null && span == null ? strokes : [], point: point != null },
        });
      });
      canvas.style.cursor = cursorFor();
      publish();
      return true;
    }

    function selectLine(stroke) {
      if (!stroke || state.gesture || !docOf().strokes.includes(stroke)) return;
      if (state.tool !== "move" && !actions.enterMove?.()) return;
      pick(stroke);
      if (state.cursor) updateHover(state.cursor);
      publish();
    }

    // Never infer a destructive target from the interior of a bounding box.
    // Right-clicks use their own location, independent of the previous hover.
    function contextTarget(event) {
      if (state.gesture || state.destroyed) return;
      if (!event) return deleteTarget();
      const p = bedOf(event);
      const feel = physics();
      const hit = core.hitSpan(docOf(), p, Math.max(mmOf(HIT_PX), feel.bead / 2), feel.tol);
      if (!hit) return null;
      if (state.tool === "move" && state.picked?.strokes.length > 1
          && state.picked.members.has(hit.stroke)) {
        return { stroke: hit.stroke, strokes: state.picked.strokes };
      }
      const at = core.hitAnchor({ strokes: [hit.stroke] }, p, mmOf(ANCHOR_PX));
      return lineTarget(hit.stroke, hit.span, at?.i);
    }

    // Undo re-parses a page, replacing all the stroke objects. Only follow
    // this selection into a version we actually transformed. Keep its axes
    // private to this selection, out of the SVG and the project format.
    function rememberFrame() {
      const key = actions.shapeVersion?.();
      if (!state.picked || !key) return;
      const { strokes, box, frames } = state.picked;
      const current = docOf().strokes;
      const indices = new Map(current.map((s, i) => [s, i]));
      frames.set(key, { box, indices: strokes.map(s => indices.get(s)) });
      if (frames.size > 100) frames.delete(frames.keys().next().value);
    }

    function restoreFrame() {
      const selected = state.picked;
      const strokes = docOf().strokes;
      if (!selected || selectionIsLive(selected)) return;
      const saved = selected.frames.get(actions.shapeVersion?.());
      if (saved && saved.indices.every(i => strokes[i])) {
        selected.strokes = saved.indices.map(i => strokes[i]);
        selected.members = new Set(selected.strokes);
        selected.stroke = selected.strokes[selected.strokes.length - 1];
        selected.box = saved.box;
      } else pick(null);
    }

    // Keyboard and inspector access to paths that coincide or are too
    // small to target. Stepping only changes the selection, never the file.
    function stepSelection(direction, extend = false) {
      if (state.tool !== "move" || state.gesture || state.fillArm) return false;
      const strokes = docOf().strokes;
      let i = state.picked ? strokes.indexOf(state.picked.stroke) : -1;
      if (i < 0 && direction < 0) i = 0;
      for (let n = 0; n < strokes.length; n++) {
        i = (i + direction + strokes.length) % strokes.length;
        if (strokes[i].pts.length < 2) continue;
        if (extend && state.picked?.members.has(strokes[i])) continue;
        if (extend) toggleStroke(strokes[i]);
        else pick(strokes[i]);
        if (state.cursor) updateHover(state.cursor);
        publish();
        return true;
      }
      return false;
    }

    function selectionHit(p) {
      const { stroke, box } = state.picked;
      const handles = core.transformHandles(box, mmOf(1));
      const middle = dist(p, box.center);
      let nearest = Infinity;
      let grip = null;
      for (let i = 0; i < handles.length; i++) {
        if (!handles[i]) continue;
        const distance = dist(p, handles[i]);
        // Leave a place to grab even a very small shape.
        if (distance < nearest && distance <= mmOf(i === ROTATE ? 12 : GRIP_PX)
            && distance < middle) {
          grip = i;
          nearest = distance;
        }
      }
      if (grip !== null) return { stroke, grip };
      const cos = Math.cos(box.angle), sin = Math.sin(box.angle);
      const dx = p.x - box.center.x, dy = p.y - box.center.y;
      const inside = Math.abs(dx * cos + dy * sin) <= box.width / 2 + mmOf(HIT_PX)
        && Math.abs(dy * cos - dx * sin) <= box.height / 2 + mmOf(HIT_PX);
      return inside ? { stroke, grip: null } : null;
    }

    // In Move, a visible handle wins. A line under the pointer then beats
    // empty space inside a larger frame, so nested designs stay selectable.
    // The quick Space gesture keeps its original corner-first picking.
    function grabTarget(active, p, individual = false) {
      const grip = mmOf(GRIP_PX);
      const pad = mmOf(HIT_PX);
      const feel = physics();
      const move = state.tool === "move";
      const selected = move && state.picked ? selectionHit(p) : null;
      if (selected && selected.grip !== null && (!individual || selected.grip === ROTATE)) return selected;
      let interior = null;
      let nearest = null;
      for (let i = active.strokes.length - 1; i >= 0; i--) {
        const stroke = active.strokes[i];
        if (stroke.pts.length < 2) continue;
        const frame = grabFrame(stroke, feel.tol);
        const hit = core.frameHit(frame, p, grip, pad);
        if (!hit) continue;
        if (!move && hit.grip !== null) return { stroke, frame, grip: hit.grip };
        if (move) {
          const span = core.hitSpan({ strokes: [stroke] }, p, pad, feel.tol);
          // At an intersection, let the artist carry the highlighted paths
          // without accidentally replacing them with a crossing line.
          if (span && (!nearest || span.d < nearest.d
              || (span.d === nearest.d && state.picked?.members.has(stroke)))) nearest = span;
          if (!individual && state.picked?.members.has(stroke)) continue;
        }
        if (!interior) interior = { stroke, frame, grip: null };
      }
      if (nearest) return { stroke: nearest.stroke, grip: null };
      return individual ? interior : selected || interior;
    }

    // The marquee stays aligned with the screen even on a rotated pass.
    // Project the actual curves once per drag. A turned bounding rectangle
    // would reject paths whose empty corners fall outside the marquee.
    function marqueeBounds() {
      const { camera } = view;
      const { placement, tol } = physics();
      const scale = pageScale();
      const bounds = [];
      for (const stroke of docOf().strokes) {
        if (stroke.pts.length < 2) continue;
        let left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity;
        for (const p of core.flattenStroke(stroke, tol).pts) {
          const bed = camera.toBed ? camera.toBed(p)
            : { x: (p.x + placement.x) * scale, y: (p.y + placement.y) * scale };
          const { x, y } = camera.toPx(bed);
          left = Math.min(left, x);
          right = Math.max(right, x);
          top = Math.min(top, y);
          bottom = Math.max(bottom, y);
        }
        bounds.push({ stroke, left, top, right, bottom });
      }
      return bounds;
    }

    function updateMarquee(g, event) {
      const a = g.from, b = localOf(event);
      if (!g.rect && dist(a, b) < DRAG_PX) return;
      const left = Math.min(a.x, b.x), right = Math.max(a.x, b.x);
      const top = Math.min(a.y, b.y), bottom = Math.max(a.y, b.y);
      g.rect = { left, top, right, bottom };
      g.bounds ||= marqueeBounds();
      g.strokes = g.additive && state.picked ? state.picked.strokes.slice() : [];
      for (const item of g.bounds) {
        if (g.additive && state.picked?.members.has(item.stroke)) continue;
        if (item.left >= left && item.right <= right && item.top >= top && item.bottom <= bottom) {
          g.strokes.push(item.stroke);
        }
      }
    }

    // Space mid-drag: the shape stops sizing and starts being carried.  Its
    // anchor moves by the pointer's OWN movement, so the pointer keeps the hold
    // it had on the rim — which is why letting Space go resumes sizing with
    // nothing to jump.
    function carryBy(g, dx, dy) {
      if (g.kind === "ring") {
        g.centre = { x: g.centre.x + dx, y: g.centre.y + dy };
        return;
      }
      g.a = { x: g.a.x + dx, y: g.a.y + dy };
      g.b = { x: g.b.x + dx, y: g.b.y + dy };
    }

    // What a grab gesture writes, from the snapshot it took when it started:
    // a shift for a move, a scale about the opposite corner for a resize.  Both
    // go through the same call, so Escape is that call with nothing in it.
    function applyGrab(g, p, shiftKey) {
      if (g.box) return dragSelection(g, p, shiftKey);
      if (g.grip === null) {
        return core.reshapeStroke(g.stroke, g.base, { dx: p.x - g.from.x, dy: p.y - g.from.y });
      }
      const uniform = UNIFORM.has(core.shapeKind(g.stroke)) || Boolean(shiftKey);
      const scale = core.grabResize(g.frame, g.grip, p, { uniform, min: mmOf(2) });
      return scale ? core.reshapeStroke(g.stroke, g.base, scale) : false;
    }

    function selectionWord() {
      const { strokes, stroke } = state.picked;
      return strokes.length > 1 ? `${strokes.length} shapes` : grabWord(stroke);
    }

    function selectionBase() {
      const { box, stroke, strokes, members } = state.picked;
      const items = strokes.map(s => ({
        stroke: s, source: core.createStroke(s.pts, s.bulges, s.closed, s.shape),
      }));
      return { box, stroke, items, members };
    }

    function restoreTransform(g) {
      const identity = core.shapeTransform(ORIGIN);
      for (const { stroke, source } of g.items) core.transformStroke(stroke, source, identity);
      state.picked.box = g.box;
    }

    function transform(g, { anchor = g.box.center, sx = 1, sy = 1, turn = 0, dx = 0, dy = 0,
      axis = g.box.angle }) {
      const matrix = core.shapeTransform(anchor, { sx, sy, axis, turn, dx, dy });
      const { width, height, center, angle } = g.box;
      const tol = physics().tol / pageScale();
      for (const item of g.items) {
        if (core.transformStroke(item.stroke, item.source, matrix, tol)) continue;
        // If one path cannot be transformed, keep the entire selection at
        // the last valid preview. Never commit a partial move.
        const previous = g.motion?.matrix || core.shapeTransform(ORIGIN);
        for (const { stroke, source } of g.items) core.transformStroke(stroke, source, previous, tol);
        return false;
      }
      g.motion = { stroke: g.stroke, strokes: g.members, matrix };
      g.turn = turn;
      state.picked.box = {
        center: core.transformPoint(matrix, center),
        width: width * Math.abs(sx), height: height * Math.abs(sy),
        angle: sx * sy < 0 ? 2 * axis - angle : angle + turn,
      };
      return true;
    }

    function dragSelection(g, p, shiftKey) {
      const { center } = g.box;
      const dx = p.x - g.from.x;
      const dy = p.y - g.from.y;
      if (g.grip === null) return transform(g, { dx, dy });
      if (g.grip === ROTATE) {
        if (dist(p, center) < mmOf(2)) return false;
        const a = Math.atan2(g.from.y - center.y, g.from.x - center.x);
        const b = Math.atan2(p.y - center.y, p.x - center.x);
        const turn = Math.atan2(Math.sin(b - a), Math.cos(b - a));
        return transform(g, { turn: shiftKey ? Math.round(turn / AXIS_STEP) * AXIS_STEP : turn });
      }
      // Measure the pointer's displacement rather than snapping the grip to
      // its centre on press. The opposite side or corner stays fixed.
      const handles = core.transformHandles(g.box, 0);
      const handle = handles[g.grip];
      const anchor = handles[g.grip ^ 2]; // opposite corner or side
      if (!handle || !anchor) return false;
      const vx = handle.x - anchor.x, vy = handle.y - anchor.y;
      const length = Math.hypot(vx, vy);
      if (length < 1e-9) return false;
      const minimum = Math.min(1, mmOf(2) / length);
      const factor = Math.max(minimum, 1 + (vx * dx + vy * dy) / (length * length));
      const sx = g.grip === 4 || g.grip === 6 ? 1 : factor;
      const sy = g.grip === 5 || g.grip === 7 ? 1 : factor;
      return transform(g, { anchor, sx, sy });
    }

    const arrows = new Map([
      ["ArrowLeft", [-1, 0]], ["ArrowRight", [1, 0]], ["ArrowUp", [0, 1]], ["ArrowDown", [0, -1]],
    ]);

    // The inspector and keyboard go through the same path as a drag. Typed
    // sizes and nudges use print dimensions. Arrows and flips follow the screen.
    function transformSelection(action, value) {
      if (state.tool !== "move" || !state.picked || state.gesture || state.fillArm
        || !selectionIsLive(state.picked)) return false;
      const { box } = state.picked;
      let change, label;
      const axis = -(view.camera.pageDegrees || 0) * Math.PI / 180;
      if (arrows.has(action)) {
        const [x, y] = arrows.get(action);
        const units = win?.claylineUnits;
        const mm = units?.current === "in" ? units.toMm(0.01) : 1;
        const step = mm * (value ? 10 : 1) / pageScale();
        change = { dx: step * (x * Math.cos(axis) - y * Math.sin(axis)),
          dy: step * (x * Math.sin(axis) + y * Math.cos(axis)) };
        label = `Move ${selectionWord()}`;
      } else if (action === "flipX" || action === "flipY") {
        change = action === "flipX" ? { sx: -1, axis } : { sy: -1, axis };
        label = `Flip ${selectionWord()} ${action === "flipX" ? "horizontally" : "vertically"}`;
      } else if (action === "turn") {
        if (!Number.isFinite(value) || value % 360 === 0) return false;
        change = { turn: (value % 360) * Math.PI / 180 };
        label = `Rotate ${selectionWord()}`;
      } else if (action === "width" || action === "height") {
        const span = box[action] * pageScale();
        if (!(span > 1e-9) || !Number.isFinite(value) || value <= 0 || Math.abs(span - value) < 1e-9) return false;
        const factor = value / span;
        change = action === "width" ? { sx: factor } : { sy: factor };
        label = `Stretch ${selectionWord()}`;
      } else return false;
      let changed = false;
      keyEdit(label, () => {
        const g = Object.assign(state.gesture, selectionBase());
        changed = transform(g, change);
        if (changed) noteChange();
      });
      if (state.cursor) updateHover(state.cursor);
      publish();
      return changed;
    }

    /* ---------- fills: F, the armed pointer, and what the pointer says ---- */

    // A fill is not drawn — it is asked for, on an area the lines already
    // close.  So nothing here lays a stroke: each edit is draw-core's (setFill,
    // cycleFill, clearFill), pure, answering with the fills the drawing should
    // have, and this machine writes them inside ONE gesture so the press is
    // one undo step.  Following the lines as they are edited later is the
    // shell's commit, not this file's.

    const noteAt = (text, p, warn, gaps) => ({
      text, at: { x: p.x, y: p.y }, warn: Boolean(warn), gaps: gaps && gaps.length ? gaps : null,
    });

    function tooNarrow(need) {
      const mm = need * pageScale();
      const width = dimension(mm, Math.round(mm * 10) % 10 ? 1 : 0);
      return `Too narrow for a fill coil — needs about ${width} across`;
    }

    // An area narrower than the line's own hit radius has no inside that is
    // not "on its line", so for that one the honest answer is its width.
    function refusal(answer, opts) {
      if (answer.status === "too-narrow") return tooNarrow(answer.need);
      if (answer.status === "on-line" && answer.area) {
        const spacing = core.fillSpacing(opts);
        if (!(core.deepestPoint(answer.area).clearance > spacing)) return tooNarrow(2 * spacing);
      }
      return FILL_SAYS[answer.status] || FILL_SAYS.outside;
    }

    // What each fill is doing, measured once per edit rather than once per
    // pointer move: draw-core keeps the areas cached on the lines' revisions,
    // and this keeps the fills' answer beside them for as long as the areas,
    // the fills and the coil spacing all stand.
    let shadeMemo = null;
    function shadesOf(active, opts) {
      const areas = core.closedAreas(active, opts);
      const spacing = core.fillSpacing(opts);
      if (shadeMemo && shadeMemo.areas === areas && shadeMemo.fills === active.fills
        && shadeMemo.spacing === spacing) {
        return shadeMemo;
      }
      const shades = core.classifyFills(active, opts);
      const byArea = new Map();
      for (const shade of shades) if (shade.area && !byArea.has(shade.area)) byArea.set(shade.area, shade);
      shadeMemo = { areas, fills: active.fills, spacing, shades, byArea };
      return shadeMemo;
    }

    // The fill under the pointer, by draw-core's own rule (fillAt): the fill
    // of the smallest area holding p, else a waiting fill whose mark is within
    // a coil's spacing.  Answered from the measured fills, so a pointer move
    // over a big drawing walks its areas once instead of once per fill.
    function fillUnder(active, p, opts) {
      const memo = shadesOf(active, opts);
      let home = null;
      for (const area of memo.areas.areas) {
        if (core.pointInArea(area, p) && (!home || area.area < home.area)) home = area;
      }
      const shade = home ? memo.byArea.get(home) : null;
      if (shade) return { index: shade.index, fill: active.fills[shade.index], status: "filled", area: home };
      let best = null;
      for (const waiting of memo.shades) {
        if (waiting.status !== "waiting") continue;
        const d = dist(p, waiting);
        if (d <= memo.spacing && (!best || d < best.d)) best = { shade: waiting, d };
      }
      return best
        ? { index: best.shade.index, fill: active.fills[best.shade.index], status: "waiting", area: null }
        : null;
    }

    // The pill over a fill: its pattern, and what the next F does to it.
    function hoverWords(at, opts) {
      if (at.status === "waiting") return FILL_SAYS.waiting;
      const name = core.FILL_NAMES[at.fill.pattern];
      if (!(core.deepestPoint(at.area).clearance > core.fillSpacing(opts))) {
        return `${name} — too narrow for a fill coil`;
      }
      const next = nextPattern(at.fill.pattern);
      return next ? `${name} — F for ${core.FILL_NAMES[next]}` : `${name} — F to clear`;
    }

    // What the pointer says about fills at p, and what the Fill button should
    // show: {note, target, pattern}, or null when there is nothing to say.
    // Unarmed, it speaks only over a fill and only on open clay — unfilled
    // areas are never outlined, so the bed stays quiet while drawing.  Armed,
    // it says what the click will do and outlines the area it will do it to.
    function fillHover(p) {
      const active = docOf();
      const arm = state.fillArm;
      const any = Array.isArray(active.fills) && active.fills.length > 0;
      // No fill and nothing armed: nothing is measured.  A drawing without a
      // fill pays nothing for this feature on a pointer move.
      if (!arm && !any) return null;
      const opts = fillOptions();
      const at = any ? fillUnder(active, p, opts) : null;
      const pattern = at && at.status === "filled" ? at.fill.pattern : null;
      if (!arm) {
        // A line, a point or a line in hand under the pointer has a meaning of
        // its own, and says it.
        if (!at || state.hover || state.chain) return { note: null, target: null, pattern };
        return { note: noteAt(hoverWords(at, opts), p, at.status === "waiting"), target: null, pattern };
      }
      if (arm === "clear") {
        return at
          ? { note: noteAt("Click to clear this fill", p, false), target: at.area, pattern }
          : { note: noteAt(FILL_SAYS["no-fill"], p, true), target: null, pattern };
      }
      const hit = core.areaAt(active, p, opts);
      if (hit.status !== "closed") {
        return { note: noteAt(refusal(hit, opts), p, true, hit.gapEnds), target: null, pattern };
      }
      const name = core.FILL_NAMES[arm];
      const has = at && at.status === "filled" && at.area === hit.area ? at.fill.pattern : null;
      const text = has === arm
        ? `Already ${name}`
        : (has ? `Click to change to ${name}` : `Click to fill with ${name}`);
      return { note: noteAt(text, p, false), target: hit.area, pattern };
    }

    // One fill edit at p, inside the gesture already running: "cycle" is F,
    // a pattern or "clear" is the armed click.  True when the area took it.
    //
    // A line in hand with two or more points comes first: F on a half-drawn
    // outline would fill the area it is about to close, or refuse one it is
    // about to make.  A LONE starting point is different — it is what a tap to
    // aim at the area leaves behind — so it goes in the same step as the fill,
    // exactly as finishing the chain would take it.  A refused press takes
    // nothing, not even that point.
    function fillEdit(kind, p) {
      const active = docOf();
      const chain = liveChain();
      if (chain && chain.pts.length > 1) {
        state.fillNote = noteAt(FILL_SAYS.chain, p, true);
        return false;
      }
      const opts = fillOptions();
      let answer;
      if (kind === "cycle") answer = core.cycleFill(active, p, opts);
      else if (kind === "clear") answer = core.clearFill(active, p, opts);
      else answer = core.setFill(active, p, kind, opts);
      if (!answer.ok) {
        state.fillNote = noteAt(refusal(answer, opts), p, true, answer.gapEnds);
        return false;
      }
      state.fillNote = null;
      if (chain) {
        if (core.removeStroke(active, chain)) noteChange(null, { draft: true });
        state.chain = null;
        state.snap = null;
      }
      if (answer.changed) {
        active.fills = answer.fills;
        noteChange(answer.label);
      } else {
        state.fillNote = noteAt(`Already ${core.FILL_NAMES[answer.pattern]}`, p, false);
      }
      return true;
    }

    // Arming is never an undo step: it changes what the next click does, not
    // the drawing.
    function setArm(arm) {
      state.fillArm = ARMS.has(arm) ? arm : null;
      if (state.fillArm) state.detail = null;
    }

    /* ---------- hover ---------------------------------------------------- */

    const GRIP_CURSORS = ["nesw-resize", "ns-resize", "nwse-resize", "ew-resize"];
    function gripCursor(grip) {
      if (grip === ROTATE) return "crosshair";
      const angle = state.picked?.box.angle || 0;
      const steps = Math.round(((view.camera.pageDegrees || 0) + angle * 180 / Math.PI) / 45);
      const direction = grip < 4 ? grip * 2 : grip % 2 ? 3 : 1;
      return GRIP_CURSORS[(direction + steps % 4 + 4) % 4];
    }

    function cursorFor() {
      const held = state.gesture;
      if (held && (held.kind === "pan" || held.kind === "grab")) return "grabbing";
      if (held?.kind === "marquee") return "crosshair";
      if (state.tool === "resize" && !state.space) {
        const target = held || state.grab;
        if (!target) return "default";
        if (target.grip === null) return held ? "grabbing" : "grab";
        return gripCursor(target.grip);
      }
      if (grabbing()) {
        if (state.tool === "move" && !state.space && !state.grab) return "crosshair";
        if (state.grab && state.grab.grip !== null) {
          return gripCursor(state.grab.grip);
        }
        return "grab";
      }
      // Armed, the pointer says what it carries, whatever tool is out.
      if (state.fillArm) return fillCursor(state.fillArm);
      // Every tool but Lines lays its own shape wherever the drag starts, so
      // nothing under the pointer changes what the cursor is about to do.
      if (state.tool !== "draw") return "crosshair";
      // A corner with a fix on offer is a target, not a handle.
      if (state.corner) return "pointer";
      if (state.hover) return state.hover.anchor === null ? "crosshair" : "grab";
      return state.chain ? "crosshair" : "default";
    }

    function updateHover(p) {
      const active = docOf();
      const feel = physics();

      if (state.tool === "resize") {
        state.grab = state.space ? null : core.frameHit(actions.passFrame(), p, mmOf(12), mmOf(HIT_PX));
        state.hover = state.snap = state.corner = state.fillHint = null;
        canvas.style.cursor = cursorFor();
        return;
      }

      // In Move or with Space down the frame is the only target. The
      // anchors and spans that are live the rest of the time would be offering
      // edits this gesture does not do.
      if (grabbing()) {
        if (state.gesture?.kind !== "grab") {
          state.grab = state.space && state.tool === "move" ? null : grabTarget(active, p);
        }
        state.hover = null;
        state.corner = null;
        state.snap = null;
        state.fillHint = null;
        canvas.style.cursor = cursorFor();
        return;
      }
      state.grab = null;

      // Armed, the pointer aims at areas and nothing else: a line or a point
      // under it is not what the click will act on, so neither lights up.
      if (state.fillArm) {
        state.hover = null;
        state.corner = null;
        state.snap = null;
        state.fillHint = fillHover(p);
        canvas.style.cursor = cursorFor();
        return;
      }

      const anchor = core.hitAnchor(active, p, mmOf(ANCHOR_PX));
      const span = anchor ? null : core.hitSpan(active, p, mmOf(HIT_PX), feel.tol);
      state.hover = anchor
        ? { stroke: anchor.stroke, anchor: anchor.i }
        : (span ? { stroke: span.stroke, anchor: null } : null);
      // A sharp-corner mark is live while the Lines tool is out: hover it and
      // the fix it offers says what clicking will do to the clay.
      state.corner = null;
      if (anchor && state.tool === "draw") {
        const radius = cornerAnchor(anchor.stroke, anchor.i, feel);
        if (radius > 0) state.corner = { stroke: anchor.stroke, i: anchor.i, radius };
      }

      const chain = liveChain();
      state.snap = chain && feel.snap
        ? decorateSnap(
            core.snapTarget(active, p, mmOf(SNAP_PX), { stroke: chain, i: chain.pts.length - 1 }),
            null,
          )
        : null;

      state.fillHint = fillHover(p);
      canvas.style.cursor = cursorFor();
    }

    // The marker says what will actually happen.  Two points landing together
    // only become one stroke when both are free ends — anywhere else the planner
    // joins nothing, and "joins here" would be the exact class of lie this
    // surface exists to remove.
    function decorateSnap(snap, dragged) {
      if (!snap) return null;
      const welds = freeEnd(snap.stroke, snap.i) && (!dragged || freeEnd(dragged.stroke, dragged.i));
      return {
        p: snap.p,
        kind: "point",
        welds,
        label: welds ? "joins here" : "lands here — no join",
        stroke: snap.stroke,
        i: snap.i,
      };
    }

    /* ---------- pointer -------------------------------------------------- */

    function onPointerDown(event) {
      if (state.destroyed || state.gesture) return;              // one gesture at a time
      if (event.button !== 0 && event.button !== 1) return;      // right button is not ours
      if (event.button === 0 && event.ctrlKey) return;            // Mac Control-click opens the menu
      canvas.focus?.({ preventScroll: true });
      const p = bedOf(event);
      state.cursor = p;
      // A refusal answers the pointer at rest; a press is the artist moving on.
      state.fillNote = null;

      const capture = () => {
        try { canvas.setPointerCapture(event.pointerId); } catch { /* synthetic pointer */ }
      };
      // Some gestures are finished the moment the pointer goes down — closing a
      // loop, finishing a chain, ⌥-inserting a point.  They still run through a
      // gesture record so the single commit happens in one place.
      const settled = (label, run) => {
        startGesture({ kind: "tap", pointerId: event.pointerId, changed: false, label });
        run();
        finishGesture();
        publish();
      };

      // Move owns ordinary drags. Holding Space in Move pans even when the
      // selection covers the whole bed. Other tools keep their quick grab.
      const move = state.tool === "move";
      if (grabbing() && event.button === 0 && state.tool !== "resize" && !(move && state.space)) {
        const toggle = move && event.shiftKey;
        const target = grabTarget(docOf(), p, toggle);
        // Wait for release to distinguish a Shift-click from a Shift-drag.
        // This lets a box start inside an enclosing path or the current frame.
        if (move && (!target || (toggle && target.grip !== ROTATE))) {
          capture();
          state.grab = state.hover = null;
          startGesture({ kind: "marquee", pointerId: event.pointerId, from: localOf(event),
            additive: toggle, candidate: target?.stroke });
          canvas.style.cursor = "crosshair";
          publish();
          return;
        }
        if (target) {
          capture();
          if (move && !state.picked?.members.has(target.stroke)) pick(target.stroke);
          const verb = target.grip === null ? "Move" : target.grip === ROTATE ? "Rotate"
            : target.grip >= 4 ? "Stretch" : "Resize";
          startGesture({
            kind: "grab", pointerId: event.pointerId, changed: false,
            label: `${verb} ${move ? selectionWord() : grabWord(target.stroke)}`,
            stroke: target.stroke, grip: target.grip, frame: target.frame,
            // Where the points were when the grab started: every move writes
            // from this, so nothing accumulates and Escape has somewhere to go.
            ...(move ? selectionBase() : { base: target.stroke.pts.map((q) => ({ x: q.x, y: q.y })) }),
            from: p, moved: false, downX: event.clientX, downY: event.clientY,
          });
          state.grab = target;
          state.hover = null;
          canvas.style.cursor = "grabbing";
          publish();
          return;
        }
      }

      // Space or the middle button pans.
      if (grabbing() || event.button === 1) {
        capture();
        state.grab = null;
        startGesture({
          kind: "pan", pointerId: event.pointerId, changed: false, label: null,
          lastX: event.clientX, lastY: event.clientY,
        });
        canvas.style.cursor = "grabbing";
        publish();
        return;
      }
      if (event.button !== 0) return;
      state.detail = null;

      if (state.tool === "resize") {
        const frame = actions.passFrame();
        const hit = core.frameHit(frame, p, mmOf(12), mmOf(HIT_PX));
        if (!hit) return;
        capture();
        startGesture({
          kind: "resize", pointerId: event.pointerId, grip: hit.grip,
          axis: hit.grip === null ? null : resizeAxis(frame, hit.grip),
          downX: event.clientX, downY: event.clientY,
        });
        canvas.style.cursor = cursorFor();
        return;
      }

      capture();
      // Armed by the Fill button: this click is aimed at an area, so it fills
      // and never starts a line — whatever tool is out, and whatever is under
      // the pointer.
      if (state.fillArm) {
        startGesture({
          kind: "fill", pointerId: event.pointerId, changed: false, label: null,
          moved: false, downX: event.clientX, downY: event.clientY,
        });
        publish();
        return;
      }

      const active = docOf();
      const chain = liveChain();
      const feel = physics();

      if (state.tool === "ring") {
        startGesture({
          kind: "ring", pointerId: event.pointerId, changed: false, label: "Add ring",
          centre: p, r: 0, tangent: false, moved: false, downX: event.clientX, downY: event.clientY,
        });
        publish();
        return;
      }

      // Every other tool owns the pointer outright: the drag lays the shape it
      // is named after wherever it starts, and what happens to be under the
      // finger is not part of the gesture.
      if (state.tool === "box" || state.tool === "polygon") {
        startGesture({
          kind: state.tool, pointerId: event.pointerId, changed: false,
          label: state.tool === "box" ? "Add box" : "Add polygon",
          a: p, b: p, moved: false, downX: event.clientX, downY: event.clientY,
        });
        publish();
        return;
      }

      if (state.tool === "mirror") {
        startGesture({
          kind: "mirror", pointerId: event.pointerId, changed: false, label: "Mirror",
          a: p, b: p, moved: false, downX: event.clientX, downY: event.clientY,
        });
        publish();
        return;
      }

      if (state.tool === "repeat") {
        // The one gesture with no drag in it: the pointer has been carrying the
        // rosette since it arrived, and the click plants its centre (PRD §9.4).
        startGesture({
          kind: "repeat", pointerId: event.pointerId, changed: false, label: "Repeat",
          centre: p, moved: false, downX: event.clientX, downY: event.clientY,
        });
        publish();
        return;
      }

      // 1 · an anchor under the pointer wins over a line (R7's precedence).
      const anchor = core.hitAnchor(active, p, mmOf(ANCHOR_PX));
      if (anchor) {
        if (chain && anchor.stroke === chain && anchor.i === 0 && chain.pts.length > 2) {
          // Tapping the first point closes the loop — and closure is what lets
          // the stroke use Seamless spiral, so it is a real edit.
          settled("Close loop", () => {
            if (core.closeStroke(chain)) noteChange("Close loop");
            state.chain = null;
            state.snap = null;
          });
          return;
        }
        if (chain && anchor.stroke === chain && anchor.i === chain.pts.length - 1) {
          // Tapping the point you just laid finishes the chain, open.
          settled("Finish line", finishChain);
          return;
        }
        startGesture({
          kind: "anchor", pointerId: event.pointerId, changed: false, label: "Move point",
          stroke: anchor.stroke, i: anchor.i, origin: { ...anchor.stroke.pts[anchor.i] },
          originalShape: anchor.stroke.shape,
          // Drag it and the point moves; click it and, if it is a sharp-corner
          // mark, it takes the fix that mark offers.  Read at the press, so the
          // fix is the one the artist was being shown when they pressed.
          corner: cornerAnchor(anchor.stroke, anchor.i, feel),
          moved: false, downX: event.clientX, downY: event.clientY,
        });
        publish();
        return;
      }

      // 2 · a line under the pointer — ⌥ inserts a point, otherwise pull it.
      // While a chain is open the chain owns the pointer, exactly as the
      // prototype does (draw-in-clay.html:583), so tapping across an existing
      // line continues the chain instead of grabbing that line.
      const span = !chain ? core.hitSpan(active, p, mmOf(HIT_PX), feel.tol) : null;
      if (span) {
        if (event.altKey) {
          settled("Add point", () => {
            if (core.insertAnchor(span.stroke, span.span) >= 0) noteChange("Add point");
          });
          return;
        }
        startGesture({
          kind: "bend", pointerId: event.pointerId, changed: false, label: "Bend line",
          stroke: span.stroke, span: span.span, origin: span.stroke.bulges[span.span] || 0,
          originalShape: span.stroke.shape,
          moved: false, downX: event.clientX, downY: event.clientY,
        });
        publish();
        return;
      }

      // 3 · empty bed — a tap chains, a drag past DRAG_PX draws freehand.
      startGesture({
        kind: "pending", pointerId: event.pointerId, changed: false, label: null,
        p, moved: false, downX: event.clientX, downY: event.clientY,
      });
    }

    // Capture the painted corner's direction in bed coordinates before the
    // preview starts changing scale. The rotated bounds of an asymmetric
    // drawing can have a different centre from its unturned frame.
    function resizeAxis(frame, grip) {
      const at = physics().placement;
      const scale = pageScale();
      const toBed = (p) => view.camera.toBed ? view.camera.toBed(p)
        : { x: (p.x + at.x) * scale, y: (p.y + at.y) * scale };
      const corner = toBed(frame.corners[grip]);
      const center = at.anchor
        ? { x: (at.anchor.x + at.x) * scale, y: (at.anchor.y + at.y) * scale }
        : toBed(frame.center);
      return { x: corner.x - center.x, y: corner.y - center.y };
    }

    // Project the pointer delta onto the original corner diagonal. The centre
    // stays put, so shrinking an oversized import brings BOTH edges onto the bed.
    function placePass(g, event, commit) {
      const x = event.clientX - g.downX;
      const y = g.downY - event.clientY;
      if (!g.moved && Math.hypot(x, y) <= DRAG_PX) return;
      g.moved = true;
      const dx = view.camera.mm(x);
      const dy = view.camera.mm(y);
      if (g.grip === null) return actions.placePass({ dx, dy }, commit);
      const { x: vx, y: vy } = g.axis;
      const lengthSq = vx * vx + vy * vy;
      if (!lengthSq) return;
      const factor = 1 + (dx * vx + dy * vy) / lengthSq;
      actions.placePass({ factor }, commit);
    }

    function onPointerMove(event) {
      if (state.destroyed) return;
      const g = state.gesture;
      if (!g) {
        const p = bedOf(event);
        state.cursor = p;
        if (state.fillNote && dist(state.fillNote.at, p) > mmOf(NOTE_PX)) state.fillNote = null;
        updateHover(p);
        publish();
        return;
      }
      if (event.pointerId !== g.pointerId) return;

      if (g.kind === "resize") {
        placePass(g, event, false);
        return;
      }

      if (g.kind === "marquee") {
        updateMarquee(g, event);
        state.cursor = bedOf(event);
        publish();
        return;
      }

      if (g.kind === "pan") {
        view.camera.panBy(event.clientX - g.lastX, event.clientY - g.lastY);
        g.lastX = event.clientX;
        g.lastY = event.clientY;
        state.cursor = bedOf(event);
        publish();
        return;
      }

      const p = bedOf(event);
      state.cursor = p;
      const feel = physics();

      // Space is carrying the shape: it keeps the size it has and follows the
      // pointer.  This comes before the drag threshold because carrying IS the
      // movement while it lasts.
      if (g.carry && CARRIED.has(g.kind)) {
        carryBy(g, p.x - g.carry.x, p.y - g.carry.y);
        g.carry = p;
        publish();
        return;
      }

      // PORT NOTE: the prototype counts the first pointermove as movement
      // (draw-in-clay.html:631, 638), so a click with one stray pixel of jitter
      // commits an undo step for a sub-pixel edit.  The 3 px threshold that
      // already separates tap from drag applies to every drag here.
      const past = g.moved || Math.hypot(event.clientX - g.downX, event.clientY - g.downY) > DRAG_PX;

      if (g.kind === "ring") {
        if (!past) return;
        g.moved = true;
        g.r = Math.max(mmOf(2), dist(g.centre, p));
        g.tangent = false;
        if (feel.snap) {
          // Snap so the two centrelines OVERLAP by the fuse squish, rather than
          // stopping short of each other.
          //
          // Two things have to be true at once and this target is the only one
          // that gets both.  Physically, the app's own overlap control means
          // "how deeply touching beads squish together"; rings left exactly
          // tangent meet over a single point and crack apart at that point
          // while drying, which is what the Fuse squish tooltip warns about.
          // Mechanically, the planner only chains loops into one stroke when
          // their centrelines come within kiss_tol (plan.py:427), and it
          // measures that on FLATTENED arcs — so any target that merely
          // approaches kiss_tol can be pushed over the boundary by the sagitta
          // a chord loses inside its arc, and the canvas would promise "one
          // stroke" for a slice that emits two.  Crossing the neighbour's
          // centreline by the squish puts the measured distance at zero, which
          // is deep inside the boundary no matter how the arcs flatten, and
          // lays the joint Pete builds by hand.
          const fuse = core.fuseTolerance({ bead: feel.bead, overlap: feel.overlap });
          const snapped = core.tangentRadius(docOf(), g.centre, g.r, mmOf(SNAP_PX), -fuse, feel.tol);
          g.r = snapped.r;
          g.tangent = snapped.hit;
        }
        publish();
        return;
      }

      if (g.kind === "box" || g.kind === "polygon" || g.kind === "mirror") {
        if (!past) return;
        g.moved = true;
        g.b = g.kind === "box"
          ? squareOff(g.a, p, event.shiftKey)
          : steadyAngle(g.a, p, event.shiftKey);
        publish();
        return;
      }

      if (g.kind === "grab") {
        if (!past) return;
        g.moved = true;
        if (applyGrab(g, p, event.shiftKey)) noteChange();
        publish();
        return;
      }

      if (g.kind === "repeat") {
        // No threshold here: the gesture is a click, and the rosette follows the
        // pointer until it lands.
        g.centre = p;
        publish();
        return;
      }

      // An armed click lands where it is let go, like a repeat's centre; the
      // drag in between draws nothing.
      if (g.kind === "fill") return;

      if (g.kind === "anchor") {
        if (!past) return;
        g.moved = true;
        const snap = feel.snap
          ? decorateSnap(core.snapTarget(docOf(), p, mmOf(SNAP_PX), { stroke: g.stroke, i: g.i }), g)
          : null;
        state.snap = snap;
        core.moveAnchor(g.stroke, g.i, snap ? snap.p : p);
        noteChange(null, { draft: g.stroke.pts.length < 2 });
        publish();
        return;
      }

      if (g.kind === "bend") {
        if (!past) return;
        g.moved = true;
        core.setBulgeThrough(g.stroke, g.span, p);
        noteChange();
        publish();
        return;
      }

      if (g.kind === "pending") {
        if (!past) return;
        g.kind = "freehand";
        g.moved = true;
        g.label = "Draw freehand";
        g.raw = [g.p, p];
        publish();
        return;
      }

      if (g.kind === "freehand") {
        g.raw.push(p);
        publish();
      }
    }

    function onPointerUp(event) {
      if (state.destroyed) return;
      const g = state.gesture;
      if (!g || event.pointerId !== g.pointerId) return;
      if (g.kind === "resize") {
        finishGesture();
        placePass(g, event, true);
        // An import opens in Place. A click on the ink should still pick
        // that line. A drag continues to position the entire pass.
        if (!g.moved && actions.enterMove) selectLine(contextTarget(event)?.stroke);
        updateHover(bedOf(event));
        publish();
        return;
      }
      const p = bedOf(event);
      state.cursor = p;
      const feel = physics();

      if (g.kind === "ring") {
        // PORT NOTE: the prototype lays a ring even when the pointer never
        // moved (draw-in-clay.html:670-679), which drops a 2 px dot on the bed
        // and an undo step with it.  A ring needs a drag.
        if (g.moved && g.r > mmOf(2)) {
          core.addStroke(docOf(), ringStroke(g.centre, g.r));
          noteChange("Add ring");
        }
      } else if (g.kind === "box" || g.kind === "polygon") {
        // A drag that never passed the threshold lays nothing: a box is a drag,
        // not a click, exactly as a ring is.
        if (g.moved) {
          g.b = g.kind === "box"
            ? squareOff(g.a, p, event.shiftKey)
            : steadyAngle(g.a, p, event.shiftKey);
          const shape = shapeOf(g);
          if (shape) {
            core.addStroke(docOf(), shape);
            noteChange(g.label);
          }
        }
      } else if (g.kind === "marquee") {
        updateMarquee(g, event);
        if (g.rect) pickMany(g.strokes);
        else if (g.candidate) toggleStroke(g.candidate);
        else if (!g.additive) pick(null);
      } else if (g.kind === "grab") {
        // ⇧ is read on the release as well as the move: the artist reaches for
        // it once they can see what they are about to leave behind.
        if (g.moved && applyGrab(g, p, event.shiftKey)) noteChange();
      } else if (g.kind === "mirror") {
        if (g.moved) {
          g.b = steadyAngle(g.a, p, event.shiftKey);
          // The same call the ghost was built from, on the same axis: what was
          // on screen is what lands, and all of it is ONE undo step.
          const made = mirrorAll(g.a, g.b);
          for (const stroke of made) core.addStroke(docOf(), stroke);
          if (made.length) noteChange("Mirror");
        }
      } else if (g.kind === "fill") {
        // One click, one answer: the area takes the fill and the pointer is
        // handed back, or the pill says why not and the pointer stays armed
        // for the click that was meant.
        if (fillEdit(state.fillArm, p)) setArm(null);
      } else if (g.kind === "repeat") {
        g.centre = p;
        const made = copiesAbout(g.centre);
        for (const stroke of made) core.addStroke(docOf(), stroke);
        // Real strokes, not a parametric object: the readout counts the merge
        // the rosette will actually print (PRD §3.3, §9.4).
        if (made.length) noteChange("Repeat");
      } else if (g.kind === "bend" && !g.moved) {
        state.detail = lineTarget(g.stroke, g.span);
      } else if (g.kind === "anchor") {
        // A click on a sharp-corner mark takes the fix it offers (PRD §3.6): the
        // kink where the head stops dead and pivots becomes the largest arc that
        // fits, which the head can walk without stopping at all.
        if (!g.moved && g.corner > 0 && core.roundCorner(g.stroke, g.i, g.corner)) {
          noteChange("Round corner");
        } else if (!g.moved && !liveChain()) {
          state.detail = lineTarget(g.stroke, null, g.i);
        }
      } else if (g.kind === "freehand") {
        const fit = core.fitFreehand(g.raw, feel.tol, { weldTol: feel.weldTol });
        if (fit) {
          const chain = liveChain();
          if (chain) appendFit(chain, fit);
          else core.addStroke(docOf(), fit);
          noteChange("Draw freehand");
        }
      } else if (g.kind === "pending") {
        // A clean tap.
        const chain = liveChain();
        const skip = chain ? { stroke: chain, i: chain.pts.length - 1 } : null;
        const snap = feel.snap ? core.snapTarget(docOf(), p, mmOf(SNAP_PX), skip) : null;
        const at = snap ? { x: snap.p.x, y: snap.p.y } : { x: p.x, y: p.y };
        if (chain) {
          // A tap on the point just laid is the same place, and a zero-length
          // span is not a segment — this is what a double-click's second click
          // would otherwise leave behind.
          if (dist(at, chain.pts[chain.pts.length - 1]) > mmOf(DRAG_PX)) {
            chain.pts.push(at);
            chain.bulges.push(0);
            core.touch(chain);
            noteChange("Add point");
          }
        } else {
          state.chain = core.addStroke(docOf(), core.createStroke([at], [], false));
          noteChange("Start a line", { draft: true });
        }
      }

      state.snap = null;
      finishGesture();
      // Committing a placed shape can convert the page to print millimetres.
      state.cursor = bedOf(event);
      updateHover(state.cursor);
      publish();
    }

    // pointercancel and a lost capture both mean the gesture is over without the
    // artist having finished it — revert, exactly as Escape does.
    function onPointerCancel(event) {
      const g = state.gesture;
      if (!g || (event && event.pointerId !== g.pointerId)) return;
      cancelGesture();
    }

    function onLostCapture(event) {
      // Fired on every normal pointerup too, by which time the gesture is
      // already finished — so this only ever sees a capture yanked mid-drag.
      onPointerCancel(event);
    }

    function onPointerLeave() {
      if (state.gesture) return;   // a captured drag keeps running off-canvas
      state.cursor = null;
      state.hover = null;
      state.snap = null;
      state.corner = null;
      state.grab = null;
      state.fillHint = null;
      state.fillNote = null;
      canvas.style.cursor = cursorFor();
      publish();
    }

    function finishLine() {
      if (state.destroyed || state.gesture) return;
      keyEdit("Finish line", finishChain);
      publish();
    }

    function onWheel(event) {
      if (state.destroyed) return;
      event.preventDefault();
      if (["resize", "grab", "marquee"].includes(state.gesture?.kind)) return;
      // The camera keeps the millimetre under the cursor under the cursor, and
      // owns the scale limits; the gesture only says where and by how much.
      const local = localOf(event);
      view.camera.zoomAt(local.x, local.y, Math.exp(-event.deltaY * ZOOM_RATE));
      state.cursor = bedOf(event);
      if (!state.gesture && grabbing()) updateHover(state.cursor);
      publish();
    }

    /* ---------- keyboard ------------------------------------------------- */

    function onKeyDown(event) {
      if (state.destroyed || event.defaultPrevented || event.isComposing) return;
      // A focused control owns its keys, including buttons, disclosures and
      // custom controls. Escape can still put down a drag or an armed tool.
      const target = event.target;
      const onBed = !target || target === canvas || target === canvas.ownerDocument.body
        || target === canvas.ownerDocument.documentElement;
      const cancelTool = event.key === "Escape" && (state.gesture
        || (["resize", "move"].includes(state.tool) && target?.dataset?.drawTool === state.tool)
        || target?.dataset?.drawAction === state.tool);
      if ((!onBed || target?.isContentEditable) && !cancelTool) return;

      if ((event.metaKey || event.ctrlKey) && !event.altKey && event.key === "0") {
        event.preventDefault();
        if (state.gesture) return;
        view.camera.fit();
        // The previous hover point no longer sits under the pointer.
        onPointerLeave();
        return;
      }
      if ((event.metaKey || event.ctrlKey) && !event.altKey && !event.shiftKey
        && event.key?.toLowerCase() === "a" && state.tool === "move" && !state.fillArm) {
        event.preventDefault();
        if (!event.repeat) selectAll();
        return;
      }
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (state.tool === "move" && state.picked && !state.fillArm && arrows.has(event.key)) {
        event.preventDefault();
        if (!state.gesture && !event.repeat) transformSelection(event.key, event.shiftKey);
        return;
      }
      if (!state.gesture && !event.repeat && !state.fillArm) {
        const key = event.key?.toLowerCase();
        if (key === "v" && !event.shiftKey && actions.enterMove) {
          if (actions.enterMove()) event.preventDefault();
          return;
        }
        if (key === "[" || key === "]" || key === "{" || key === "}") {
          const next = key === "]" || key === "}";
          if (stepSelection(next ? 1 : -1, event.shiftKey)) event.preventDefault();
          return;
        }
        if (state.tool === "move" && state.picked) {
          if (event.shiftKey && (key === "h" || key === "v")) {
            event.preventDefault();
            transformSelection(key === "h" ? "flipX" : "flipY");
            return;
          }
          if (key === "r") {
            event.preventDefault();
            transformSelection("turn", event.shiftKey ? 90 : -90);
            return;
          }
        }
      }
      if (event.code === "Space") {
        event.preventDefault();   // repeated Space presses would scroll the page
        if (state.space) return;
        state.space = true;
        const g = state.gesture;
        // Mid-drag it takes hold of the shape being sized; with no drag in
        // flight the frame under the pointer appears at once, without the
        // artist having to move to find it.
        if (g && CARRIED.has(g.kind)) g.carry = state.cursor ? { ...state.cursor } : null;
        else if (!g && state.cursor) updateHover(state.cursor);
        canvas.style.cursor = cursorFor();
        publish();
        return;
      }

      if (event.key === "Escape") {
        // One-shot actions must not leave a copy waiting on the next click.
        if (!state.fillArm && (state.tool === "mirror" || state.tool === "repeat")
          && (!state.gesture || state.gesture.kind === state.tool) && actions.exitAction) {
          actions.exitAction();
          return;
        }
        // Mid-drag, Escape abandons the drag rather than the chain.
        if (state.gesture) { cancelGesture(); return; }
        if (state.detail) { state.detail = null; publish(); return; }
        // An armed pointer is put down, and that is all this Escape does.
        if (state.fillArm) {
          setArm(null);
          state.fillNote = null;
          if (state.cursor) updateHover(state.cursor);
          canvas.style.cursor = cursorFor();
          publish();
          return;
        }
        if (state.tool === "move" && state.picked?.strokes.length > 1) {
          selectAll(false);
          return;
        }
        if (state.tool === "move" || state.tool === "resize") {
          if (!event.repeat) actions.exitResize();
          return;
        }
        finishLine();
        return;
      }

      if (state.tool === "resize") {
        if (event.key === "Backspace" || event.key === "Delete") event.preventDefault();
        return;
      }

      // F fills the closed area under the pointer: Concentric, then Straight
      // rows, then empty.  Never with ⌘, Ctrl or ⌥ held (⌘F is Find), and
      // never on key repeat, so holding F down is one press.  Shift is let
      // through: F and f are the same key to the artist.
      if (event.key === "f" || event.key === "F") {
        if (event.repeat || state.gesture || !state.cursor) return;
        event.preventDefault();
        const p = state.cursor;
        keyEdit(null, () => fillEdit("cycle", p));
        updateHover(p);
        publish();
        return;
      }

      if (event.key === "Enter") {
        finishLine();
        return;
      }

      // ⌘Z / ⇧⌘Z are deliberately not handled here: undo/redo belong to the
      // header's existing global handler, and this canvas is not an editing
      // target, so the event reaches it untouched.

      if (event.key === "Backspace" || event.key === "Delete") {
        // An explicit selection survives pointer leave. In Move we never
        // fall through to deleting an unrelated line beneath the pointer.
        event.preventDefault();
        if (event.repeat || state.gesture || state.fillArm) return;
        if (deleteTarget()) { removeTarget(); return; }
        if (state.tool !== "draw" || !state.cursor) return;
        const p = state.cursor;
        const active = docOf();
        const anchor = core.hitAnchor(active, p, mmOf(ANCHOR_PX));
        // A point on a two-point line is the line. Pressing Delete over
        // a fill still clears the fill when no line or point is underneath.
        const target = anchor
          ? { stroke: anchor.stroke }
          : core.hitSpan(active, p, mmOf(HIT_PX), physics().tol);
        if (!target) {
          // No point and no line under the cursor: the fill under it is what
          // goes — its area's, or a waiting fill's mark.  Over bare bed with no
          // fill anywhere this is exactly the nothing it always was.
          if (!Array.isArray(active.fills) || !active.fills.length) return;
          if (!fillUnder(active, p, fillOptions())) return;
          keyEdit("Clear fill", () => {
            const answer = core.clearFill(active, p, fillOptions());
            if (!answer.ok || !answer.changed) return;
            active.fills = answer.fills;
            state.fillNote = null;
            noteChange(answer.label);
          });
          updateHover(p);
          publish();
          return;
        }
        removeTarget(lineTarget(target.stroke, null, anchor?.i));
      }
    }

    function onKeyUp(event) {
      if (event.code !== "Space" || !state.space) return;
      state.space = false;
      const g = state.gesture;
      // Sizing resumes from where the shape now is, and because the carry moved
      // it by the pointer's own movement there is nothing to jump.
      if (g && CARRIED.has(g.kind)) g.carry = null;
      // A grab in flight belongs to the POINTER, not to the key: letting Space
      // go mid-drag does not abandon a move half-made.
      if (!g && state.cursor) updateHover(state.cursor);
      else if (!g) state.grab = null;
      canvas.style.cursor = cursorFor();
      publish();
    }

    function onBlur() {
      // A window that loses focus keeps no keys down, and a drag it can no
      // longer see must not stay half-made.
      state.space = false;
      state.grab = null;
      if (state.gesture && state.gesture.kind !== "pan") cancelGesture();
      else if (state.gesture) { finishGesture(); publish(); }
      else publish();
    }

    /* ---------- lifecycle ------------------------------------------------ */

    canvas.addEventListener("pointerdown", onPointerDown);
    canvas.addEventListener("pointermove", onPointerMove);
    canvas.addEventListener("pointerup", onPointerUp);
    canvas.addEventListener("pointercancel", onPointerCancel);
    canvas.addEventListener("lostpointercapture", onLostCapture);
    canvas.addEventListener("pointerleave", onPointerLeave);
    canvas.addEventListener("dblclick", finishLine);
    canvas.addEventListener("wheel", onWheel, { passive: false });
    if (win) {
      win.addEventListener("keydown", onKeyDown);
      win.addEventListener("keyup", onKeyUp);
      win.addEventListener("blur", onBlur);
      // Safety net: if setPointerCapture silently no-ops, a release outside the
      // canvas must still end the gesture.
      win.addEventListener("pointerup", onPointerUp);
      win.addEventListener("pointercancel", onPointerCancel);
    }

    publish();

    return Object.freeze({
      setTool(tool, { keepSelection = false } = {}) {
        if (!TOOLS.has(tool)) return;
        // Picking a tool, even the one already out, puts an armed pointer
        // down: the next click belongs to the tool the artist just chose.
        if (state.fillArm) {
          setArm(null);
          state.fillNote = null;
          canvas.style.cursor = cursorFor();
          publish();
        }
        if (tool === state.tool) {
          if (tool === "resize" && !keepSelection) pick(null);
          return;
        }
        if (state.gesture) cancelGesture();   // the tool changed under the drag
        state.tool = tool;
        state.detail = null;
        if (tool !== "move" && !keepSelection) pick(null);
        state.grab = state.hover = state.snap = state.fillHint = null;
        // The corner marks are only targets while the Lines tool is out; every
        // other tool wants the click for itself.
        state.corner = null;
        keyEdit("Finish line", finishChain);
        if (tool === "move") {
          restoreFrame();
          const strokes = docOf().strokes;
          if (strokes.length === 1 && strokes[0].pts.length > 1) pick(strokes[0]);
          if (state.cursor) updateHover(state.cursor);
        }
        canvas.style.cursor = cursorFor();
        publish();
      },

      // Fewer than three sides is not a shape, and fewer than two arms is not a
      // repeat.  Both numbers come from a field the artist types into, so they
      // are REFUSED rather than quietly clamped into something never asked for —
      // the field keeps the value the surface is really using.
      setShapeSides(sides) {
        const n = Math.floor(Number(sides));
        if (!(n >= 3)) return;
        state.sides = n;
        publish();
      },

      setRepeatCount(count) {
        const n = Math.floor(Number(count));
        if (!(n >= 2)) return;
        state.copies = n;
        publish();
      },

      // The corner fix's radius in millimetres; anything that is not a positive
      // number puts it back on the offer — the largest arc that fits, capped at
      // four nozzles — which is what an emptied field means.
      setCornerRadius(mm) {
        const value = Number(mm);
        state.radius = Number.isFinite(value) && value > 0 ? value : null;
        // The mark under the pointer must say the new number straight away: the
        // click already uses it, and a marker still offering the old radius
        // would be describing a fix nobody is about to take.
        if (state.corner) {
          const radius = cornerAnchor(state.corner.stroke, state.corner.i, physics());
          state.corner = radius > 0
            ? { stroke: state.corner.stroke, i: state.corner.i, radius }
            : null;
        }
        publish();
      },

      // What a repeat or a mirror acts on.  Copied on the way in: the artist's
      // selection must not change under a gesture because the host reused its
      // array.
      setSelection(strokes) {
        const list = Array.isArray(strokes)
          ? strokes.filter((stroke) => stroke && Array.isArray(stroke.pts))
          : null;
        state.selection = list && list.length ? list : null;
        publish();
      },

      // Arms the pointer for ONE click inside an area — "concentric", "rows"
      // or "clear" — or puts it down with null.  A line in hand is finished
      // first, exactly as picking a tool finishes it: the click that follows
      // is the fill's, and a chain left open would take it as a point.
      armFill(pattern) {
        const want = ARMS.has(pattern) ? pattern : null;
        if (want === state.fillArm) return;
        if (state.gesture) cancelGesture();
        if (want) keyEdit("Finish line", finishChain);
        setArm(want);
        state.fillNote = null;
        if (state.cursor) updateHover(state.cursor);
        canvas.style.cursor = cursorFor();
        publish();
      },

      // What the host needs to label the surface honestly without reaching in.
      activeTool: () => state.tool,
      transformSelection,
      stepSelection,
      selectAll,
      selectLine,
      deleteLabel,
      removeTarget,
      contextTarget,
      previewTarget(target) {
        state.menuPreview = target || null;
        publish();
      },
      selectedCount: () => state.picked?.strokes.length || 0,
      selectedIndex: () => state.picked ? docOf().strokes.indexOf(state.picked.stroke) : -1,
      rebaseSelection(scale) {
        const box = state.picked?.box;
        if (!box) return;
        const scaled = (p) => ({ x: p.x * scale, y: p.y * scale });
        state.picked.box = { center: scaled(box.center), angle: box.angle,
          width: box.width * scale, height: box.height * scale };
        if (state.cursor) state.cursor = scaled(state.cursor);
      },
      selectedShape() {
        if (state.tool !== "move") return null;
        const box = state.picked?.box;
        return box ? { width: box.width * pageScale(), height: box.height * pageScale() } : null;
      },
      refreshPass() {
        if (state.detail && !selectionIsLive(state.detail)) {
          state.detail = null;
          publish();
        }
        if (state.gesture?.kind === "resize") cancelGesture();
        if (state.tool === "move" && !state.gesture) {
          restoreFrame();
          if (state.cursor) updateHover(state.cursor);
          else state.grab = null;
          publish();
        }
        if (state.tool === "resize" || (reportedChain && !liveChain())) publish();
      },
      fillArmed: () => state.fillArm,
      isChaining: () => Boolean(liveChain()),
      finishLine,
      shapeSides: () => state.sides,
      repeatCount: () => state.copies,
      cornerRadius: () => state.radius,

      destroy() {
        if (state.destroyed) return;
        if (state.gesture) cancelGesture();
        // A dangling start point must not outlive the surface.
        keyEdit("Finish line", finishChain);
        state.destroyed = true;
        canvas.removeEventListener("pointerdown", onPointerDown);
        canvas.removeEventListener("pointermove", onPointerMove);
        canvas.removeEventListener("pointerup", onPointerUp);
        canvas.removeEventListener("pointercancel", onPointerCancel);
        canvas.removeEventListener("lostpointercapture", onLostCapture);
        canvas.removeEventListener("pointerleave", onPointerLeave);
        canvas.removeEventListener("dblclick", finishLine);
        canvas.removeEventListener("wheel", onWheel);
        if (win) {
          win.removeEventListener("keydown", onKeyDown);
          win.removeEventListener("keyup", onKeyUp);
          win.removeEventListener("blur", onBlur);
          win.removeEventListener("pointerup", onPointerUp);
          win.removeEventListener("pointercancel", onPointerCancel);
        }
        state.hover = null;
        state.snap = null;
        state.cursor = null;
        state.corner = null;
        state.grab = null;
        state.picked = null;
        state.detail = state.menuPreview = null;
        state.selection = null;
        state.fillArm = null;
        state.fillHint = null;
        state.fillNote = null;
        publish();
      },
    });
  }

  return Object.freeze({ createInput, ZOOM_RATE });
});
