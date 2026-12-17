"use strict";

// Weave mode is intentionally isolated from app.js. Its only shared browser
// surfaces are the top mode switch and the existing exact-trace scrubber.
(() => {
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const now = () => (window.performance ? window.performance.now() : Date.now());

  // Keep the localhost transport contract in one place. UI code below never
  // invents alternate geometry or decimates backend samples itself.
  const API = Object.freeze({
    defaults: "/api/defaults",
    profiles: "/api/profiles",
    textures: "/api/weave/textures",
    mesh: "/api/weave/mesh",
    slice: "/api/weave/slice",
    supportAnalysis: "/api/weave/support-analysis",
    modulate: "/api/weave/modulate",
    finalize: "/api/weave/finalize",
    cancel: "/api/weave/cancel",
    imageCatalogue: "/api/images/catalogue",
    imageUpload: "/api/images/upload",
    imagePreview: "/api/images/preview",
    imageExtrusionPreset: "/api/images/extrusion-preset",
    pattern: "/api/weave/pattern",
    restore: "/api/weave/restore",
    restoreForm: "/api/weave/restore/form",
    gcode: (resultId) => `/api/weave/result/${encodeURIComponent(resultId)}/gcode`,
    obj: (resultId) => `/api/weave/result/${encodeURIComponent(resultId)}/obj`,
  });
  window.ClaylineWeaveEndpoints = API;

  const WAVE_PRESETS = Object.freeze({
    flat: [[0, 0], [0.5, 0]],
    sine: Array.from({ length: 16 }, (_, index) => [index / 16, Math.sin(2 * Math.PI * index / 16)]),
    triangle: [[0, 0], [0.25, 1], [0.5, 0], [0.75, -1]],
    sawtooth: [[0, -1], [0.25, -0.5], [0.5, 0], [0.75, 0.5], [0.95, 0.9]],
    "rounded-square": Array.from(
      { length: 16 },
      (_, index) => [index / 16, Math.tanh(3 * Math.sin(2 * Math.PI * index / 16)) / Math.tanh(3)],
    ),
    pulse: [[0, -1], [0.2, -1], [0.35, -0.5], [0.45, 1], [0.55, 1], [0.65, -0.5], [0.8, -1]],
    // Four more shapes (requested 2026-12-10), point for point the engine's
    // preset_pattern; tests/test_wave_shapes.py holds the two lists together.
    square: [[0, 0], [0.04, 1], [0.46, 1], [0.54, -1], [0.96, -1]],
    scallop: [
      [0, -1], [0.0625, -0.6098], [0.125, -0.2346], [0.1875, 0.1111],
      [0.25, 0.4142], [0.3125, 0.6629], [0.375, 0.8478], [0.4375, 0.9616],
      [0.5, 1], [0.5625, 0.9616], [0.625, 0.8478], [0.6875, 0.6629],
      [0.75, 0.4142], [0.8125, 0.1111], [0.875, -0.2346], [0.9375, -0.6098],
    ],
    steps: [[0.05, 0], [0.08, 1], [0.42, 1], [0.45, 0], [0.55, 0], [0.58, -1], [0.92, -1], [0.95, 0]],
    double: [
      [0, -1], [0.0625, -0.7071], [0.125, 0], [0.1875, 0.7071],
      [0.25, 1], [0.3125, 0.7071], [0.375, 0], [0.4375, -0.7071],
      [0.5, -1], [0.5625, -0.8243], [0.625, -0.4], [0.6875, 0.0243],
      [0.75, 0.2], [0.8125, 0.0243], [0.875, -0.4], [0.9375, -0.8243],
    ],
  });
  // The Sharpness each shape was drawn for (requested 2026-12-10), the
  // engine's preset_pattern's own: Square and Steps run straight between
  // their points, and Scallop's one point at each crease turns a corner while
  // its many points keep the bumps round. A shape not named here is smooth.
  const WAVE_PRESET_SHARPNESS = Object.freeze({ square: 1, scallop: 1, steps: 1 });
  // Ridge-boost and trough-boost are deliberately absent: their points
  // depend on the active wave's crest (or trough), so they always come
  // from the engine (see applyEngineExtrusionPreset) — a local copy here
  // is how the stale quarter-cycle-early curve shipped for a month.
  const EXTRUSION_PRESETS = Object.freeze({
    flat: [[0, 1], [0.5, 1]],
  });
  const DISABLED_REASONS = Object.freeze({
    amplitude: "Amplitude has no visible effect while the wave is flat.",
    wavelength: "Wavelength has no visible effect while the wave is flat.",
    twist: "Amplitude, Wavelength, Twist and Wave depth have no visible effect while the wave is flat.",
    rotate: "Rotate has no visible effect while the wave is flat.",
    sharp: "Sharpness has no visible effect while the wave is flat.",
    lean: "Wave skew has no visible effect while the wave is flat.",
    followForm: "Form following has no visible effect while the wave is flat.",
    extrusionPhase: "Phase has no effect while the clay track is flat.",
    // A shaped clay track still swells the clay at the weave's own count
    // with a flat wave, so only both flat leave the switch nothing to do.
    holdWaveCount:
      "Keep the same number of waves has no visible effect while the wave and its clay track are flat.",
    // Overlap sets the spacing of DENSE fill only: the bottom, a solid
    // interior, and an infill's base and cap skins. A sparse infill rib is
    // spaced by infill_spacing_beads and never touches overlap_fraction —
    // measured in weave_interior._build_infill, where the rib spacing is
    // `bead_width * step.spacing_beads` (2026-08-02).
    bottomOverlap:
      "Fill overlap spaces dense fill only — the bottom, a solid interior, or an infill's base and cap skins. Nothing here is laying dense fill.",
    // The engine's own refusals, said before the artist can build the job:
    // weave_models._validate_interior_exclusions.
    solidBottom: "A solid form has no separate bottom — the interior owns the base.",
    infillBottom: "An infill form has no separate bottom — use Base layers to close the base.",
    // Said next to whichever of the two above applies, because the spinner is
    // cleared as well as disabled and the artist has to be told which number
    // is now in the box and how to get their own back.
    bottomCleared: "Bottom layers is now 0; choose Hollow to give the form a bottom of its own.",
    infillAngle:
      "No effect with Concentric.",
    // The engine's INFILL_NO_RIBS warning, said at the two controls it makes
    // idle rather than only after the job is built. Base and cap skins that
    // between them claim every printed layer leave no sparse body at all, so
    // neither the rib spacing nor the rib angle shapes any clay.
    infillNoRibs:
      "No effect: every layer is a dense skin.",
    // profile_blend is the one exclusion with NO control in this rail: it
    // rides in on a loaded or restored pattern's exact bytes, and the engine
    // refuses it beside a filled interior naming a knob the artist cannot see
    // (weave_models._validate_interior_exclusions). applyInteriorSettings
    // strips it for the same reason it strips the bottom and vase mode, and
    // this is where the strip is said out loud.
    interiorProfileBlendCleared:
      "This texture raises and lowers the wall as it climbs, which a filled interior can't follow. That part is off for this print; choose Hollow to have it back.",
    vaseModeNeedsHollow:
      "Vase mode climbs in one unbroken coil, and a filled interior would break out of it "
      + "once every turn. Choose a hollow interior to climb in one coil again.",
    interiorNeedsLayers:
      "A solid or infill interior needs discrete layers. Turn Vase mode · spiral rise off to fill the interior.",
    infillRamp: "No effect while Roof layers is 0.",
    // Stack pieces is refused by the engine beside vase mode and profile
    // blend (weave_models._validate_stack_exclusions); the switch says why.
    stackNeedsLayers:
      "Vase mode climbs in one unbroken coil, so there are no layers of one piece to print ahead. Turn Vase mode off to stack pieces.",
    stackProfileBlend:
      "This texture raises and lowers the wall as it climbs, so a layer has no one height for the nozzle to clear. Choose another pattern to stack pieces.",
  });
  // Rotate's one line under its slider (requested 2026-12-07); its tooltip
  // says how it differs from Twist.
  const ROTATE_HINT = "Rotate turns the whole weave, keeping its waves the same size.";
  // Sharpness's one line under its slider (requested 2026-12-10); its tooltip
  // says what smooth and sharp are.
  const SHARP_HINT = "Sharp runs straight from point to point. Add points to keep a stretch round.";
  // Lean's and Stretch's lines (requested 2026-12-10; Lean suggested in the
  // plan). Stretch's says where Linear and Logarithmic meet on a closed pot.
  const LEAN_HINT = "Negative values narrow the middle of each wave. Positive values narrow the ends.";
  const STRETCH_HINT = "Stretch makes the waves grow or shrink along the coil.";
  const STRETCH_SEAM_HINT = "The longest wave meets the shortest at the seam.";
  const STRETCH_MODES = Object.freeze(["linear", "log", "cyclic"]);
  // Swell's line, and the one shown when it runs round a closed layer the
  // only way that closes there (requested 2026-12-10).
  const SWELL_HINT = "Swell makes the waves deeper and shallower along the wall.";
  const SWELL_SEAM_HINT = "Round a closed layer only Cyclic closes at the seam.";
  const SWELL_MODES = Object.freeze(["linear", "log", "cyclic"]);
  // Twirl's line (requested 2026-12-10).
  const TWIRL_MODES = Object.freeze(["linear", "log", "cyclic"]);
  // Stretch's three numbers, Lean and Swell's four, as a pattern names them.
  const PHASE_SHAPING_KEYS = Object.freeze([
    "wave_lean", "stretch_mode", "stretch_ratio", "stretch_repeats",
    "swell_mode", "swell_axis", "swell_amount", "swell_repeats",
    "twirl_mode", "twirl_amount", "twirl_repeats",
  ]);

  // How far the nozzle sticks out when the potter has not measured it, and
  // the range the engine accepts (weave_models.NOZZLE_CLEARANCE_*).
  const NOZZLE_CLEARANCE_DEFAULT_MM = 10;
  const NOZZLE_CLEARANCE_MIN_MM = 3;
  const NOZZLE_CLEARANCE_MAX_MM = 100;

  // The tightest rib spacing this control offers, in coil widths. The engine
  // refuses anything at or below 1.0 bead width — ribs a coil apart or closer
  // touch, which is a dense fill under another name — so the spinner's floor
  // sits on the first step above that refusal. One constant backs the readout,
  // and `min="1.1"` plus the tooltip in index.html carry the same number, so
  // the box, its tooltip, and the engine cannot state three different floors.
  // The engine's own rule, not a prettier number near it. A UI floor of 1.1
  // clamped anything typed or RESTORED below it, so a capsule recorded at 1.05
  // — which the engine accepts — reprinted at 1.1 and did not reproduce its
  // own clay. The floor an artist reads is now the floor the engine enforces.
  const RIB_SPACING_FLOOR_BEADS = 1.0;

  const SUPPORT_CURTAIN_LIMIT = 12;
  const SUPPORT_LIMIT_MESSAGE = "Twelve supports is the most. Take one away to add another.";
  const SUPPORT_STYLE_DEFAULTS = Object.freeze({
    bases_apply_weaves: false,
    bases_apply_images: false,
    curtains_apply_weaves: false,
    curtains_apply_images: false,
  });

  function supportSettings(saved = {}) {
    return {
      schema_version: 1,
      enabled: saved.enabled ?? false,
      metric: "unsupported_bead_width_v1",
      max_unsupported_fraction: saved.max_unsupported_fraction ?? 0.4,
      base_max_unsupported_fraction: saved.base_max_unsupported_fraction ?? saved.max_unsupported_fraction ?? 0.4,
      curtain_max_unsupported_fraction: saved.curtain_max_unsupported_fraction ?? saved.max_unsupported_fraction ?? 0.4,
      foot: {
        enabled: false, extent_mode: "auto", extra_width_mm: 10, height_mm: 10, outline: "smooth",
        ...saved.foot,
      },
      repeated_curtains: {
        enabled: false, count: 4, distribution: "perimeter", offset: 0,
        extent_mode: "auto", reach_mm: 15, top_height_mm: null, thickness_mm: 5,
        ...saved.repeated_curtains,
      },
      placements: Array.isArray(saved.placements)
        ? saved.placements.map((row) => curtainPlacement(row.id, row.origin, row))
        : [],
      style: { ...SUPPORT_STYLE_DEFAULTS, ...saved.style },
      mapping_version: 1,
    };
  }

  function curtainPlacement(id, origin, saved = {}) {
    return {
      id,
      origin,
      enabled: saved.enabled ?? true,
      anchor: saved.anchor ? { ...saved.anchor } : null,
      direction_deg: saved.direction_deg ?? null,
      reach_mm: saved.reach_mm ?? null,
      top_height_mm: saved.top_height_mm ?? null,
      thickness_mm: saved.thickness_mm ?? null,
      automatic_fields: Array.isArray(saved.automatic_fields) ? [...saved.automatic_fields] : [],
    };
  }

  const DEFAULT_SUPPORT_SETTINGS_JSON = JSON.stringify(supportSettings());

  const metrics = {
    "event→JSON": null,
    "event→render": null,
    eventToJSONMs: null,
    eventToRenderMs: null,
    samples: [],
    reset() {
      this["event→JSON"] = null;
      this["event→render"] = null;
      this.eventToJSONMs = null;
      this.eventToRenderMs = null;
      this.samples.length = 0;
    },
  };
  window.__claylineMetrics = metrics;

  const S = {
    activeMode: "tiles",
    file: null,
    // Which model file on the undo shelf S.file is. Every history step names
    // the model it was made on, so Undo past a model load brings the earlier
    // model back with its own placement.
    modelToken: null,
    // The slice on screen came back from the undo cache, not a fresh slice:
    // if the engine has let go of it, Clayline slices again by itself.
    sliceFromCache: false,
    // A model, its slice, or its final path is landing for an Undo or Redo:
    // what the engine says about it must not rewrite the restored settings.
    landingFromHistory: false,
    // A project is landing: its one undo step is written when it has all
    // landed, so nothing may be written into the step before it meanwhile.
    holdBookkeeping: false,
    defaults: null,
    profiles: new Map(),
    textures: new Map(),
    texturePreset: null,
    texturePattern: null,
    exactPattern: null,
    // Weaves 2 and 3, one record each (multi-weave plan §9): the weave's
    // exact values as its pattern file entry, which wave and clay-track preset
    // and which texture chip it shows, and whether a control was touched on
    // its tab (then the controls hold its truth until the tab is left). Never
    // inside exactPattern or texturePattern, which stay Weave 1's.
    extraWeaves: [],
    images: [],
    imageCatalogue: [],
    imageCatalogueStatus: "idle",
    selectedImage: 0,
    imageFits: [],
    supports: supportSettings(),
    supportAnalysis: null,
    supportEstimate: null,
    supportEstimateKey: null,
    supportEstimatePromise: null,
    supportEstimateWorkId: null,
    supportError: "",
    supportPreview: { guides: [], curtainMoves: new Map(), hasSupportPath: false },
    supportSpanIndex: 0,
    supportPlacementId: "",
    supportPick: null,
    supportPickMessage: "",
    supportedRestore: null,
    // The wall tile from Tessellations that is on the table, with the coil
    // and layer it is drawn for and the line said about it. Null once that
    // line is over. Never saved and never an Undo step.
    wallTile: null,
    // Whose Inside, Supports and Vase mode the controls show (requested
    // 2026-12-08): "pot" for Mesh Mode's own, "wall" while they sit on a
    // Tessellations wall's rail, "tile" while a wall tile opened from it is
    // on the table. While they show another's, the pot's own are held in
    // potInside, and only the pot's are ever saved. tileModels names each
    // model loaded as a wall tile, by its token, with the tile's name.
    insideOwner: "pot",
    potInside: null,
    tileModels: new Map(),
    // A wall tile from a wall pressed to Stands out at most: the share of
    // its Weaves' and Images' Amplitudes its print file keeps, by model
    // (requested 2026-12-08).
    tilePress: new Map(),
    // A wall tile from a wall whose Weaves and Images are the same on every
    // tile: the wall's two steps, by model, so they are nudged as its print
    // files are (requested 2026-12-08).
    tileLay: new Map(),
    tileSources: new Map(),
    // A wall tile from Tessellations with the wall's Weaves and Images
    // (requested 2026-12-09): the models opened so, by token; while one is on
    // the table here, the wall's Weaves and Images as Mesh Mode held them when
    // it came, held aside while the tile's own are in the panels, with each
    // Weave's and Image's choice for it (tileHeld); and the numbers each
    // prints with on it, from the engine's last answer (wallLaid). Never
    // saved and never an Undo step.
    tilePatterned: new Set(),
    tileHeld: null,
    wallLaid: null,
    // The wall's own of each Weave or Image taken off while a tile's own
    // were in the panels, newest last, so Undo brings it back to the wall as
    // the wall had it (requested 2026-12-09). Never saved.
    tileTermsTaken: [],
    // Which weave the Pattern controls show, counted from 0 (Weave 1). Never
    // saved and never an Undo step.
    selectedWeave: 0,
    // Weave 1's own controls, exactly as they were left, while another weave
    // is on screen.
    weaveOneParked: null,
    // The weave an Undo or Redo is landing on.
    landingWeave: null,
    // The last "Weaves 2 and 3 came off" sentence, which a landing takes down.
    weavesTakenOffSaid: "",
    mesh: null,
    slice: null,
    placing: false, // inspecting the source form while its slice is still valid
    result: null,
    exactResult: null,
    wavePreset: "flat",
    extrusionPreset: "flat",
    wave: [],
    extrusion: [],
    selectedWavePoint: null,
    selectedExtrusionPoint: null,
    patternSeed: null,
    patternVersion: 1,
    previousSeam: "chained",
    sequence: { mesh: 0, slice: 0, modulate: 0, supportAnalysis: 0 },
    controllers: { mesh: null, slice: null, modulate: null, supportAnalysis: null },
    workClientId: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
    workId: null,
    checkProgress: null,
    timers: { mesh: null, slice: null, modulate: null, settle: null },
    eventStartedAt: null,
    quality: null,
    busy: false,
    zBlendHint: null,
    // Vase mode has two independent blockers: the sliced mesh/range (backend
    // capabilities) and a filled interior (the artist's own choice). Keeping
    // the backend's verdict here lets syncControls own the checkbox without
    // forgetting why it was unavailable.
    zBlendUnavailable: false,
    // The backend's Bottom verdict for the current slice, weighed against the
    // print range and the interior in syncBottomAvailability.
    bottomHint: null,
    // The backend's verdict on a FILLED interior for the current slice, from
    // the same capabilities payload (weave_range.interior_disabled_hint, which
    // prepare_weave_result enforces). Recorded here and weighed against vase
    // mode in syncInteriorControls, so a slice-time refusal is said before the
    // artist builds a job the engine will not print.
    interiorHint: null,
    scope: null,
    unrolled: null,
    sliceDirty: false,
    firstLayerFollows: true,
    sampleSpacingAuto: true,
    // Pete 2026-07-18: layer height and coil thickness follow the profile
    // nozzle (30% / 1:1) until the artist types a value; the ratio itself is
    // served by the backend defaults table so UI and CLI derive identically.
    layerHeightFollows: true,
    beadWidthFollows: true,
    // Same follow-chip pattern for the wave's starting scale (2026-07-20 UX
    // pass): served wavelength follows coil thickness; amplitude is a plain
    // 1 mm default (an aesthetic choice, no auto — Pete 2026-07-20).
    wavelengthFollows: true,
    // Weave 1's rotation mode. An angle alone belongs to the original
    // rotation, even after opening a project and editing another control.
    rotateDesign: false,
    bandSpacingMm: null,
    layerRatio: 0.3,
    rangeTotal: null,
    pendingRange: null,
    // The name this form's project file was last opened from or saved as, so
    // the next save suggests it again.  Null until one has been through here.
    projectName: null,
    // Item 2: this is a studio-only default proposal, never a replacement
    // for the full cached slice.  Keeping it separate lets an upward range
    // edit say plainly that the live thread will drag between the pieces.
    islandEmergence: null,
    rangeAutoIslandStop: false,
    // The artist switched "Print selected layers" off: the whole form is the
    // job, and no slice or settle may propose the island stop again.  Without
    // this the server re-proposed it on every re-slice and the range came back
    // on by itself.  Cleared when a new model is chosen.
    islandStopDeclined: false,
    // How the form's top is sliced. Every job puts a top layer on when half a
    // layer or more of form is left above the last one ("nearest"). A print
    // file 0.5.1 saved comes back as "below", only the layers under the top,
    // and keeps it while that job is on the table, model included, so it
    // slices to the layers it was saved with.
    topLayer: "nearest",
    // How each layer's outlines become walls. "keep" gives every outline the
    // model has its own wall, hollows inside it included. "ignore" walls only
    // the outside of each layer: a hollow, or a place where the surface
    // crosses itself, gets no wall and the Interior runs straight across it.
    hollows: "keep",
    // A print file's settings landed before its model, or over a model that is
    // not the one it names: the next model loaded is that job's own, so it
    // keeps the file's print-range choice and top rule.
    restoreAwaitingMesh: false,
    // The model a print file Clayline saved still needs, when no model was
    // loaded: { model, file } names for the empty preview, else null, with
    // the one sentence that says why when no form could be made from it.
    restoreAwaitingModel: null,
    // The print file a form is being made from, while the empty preview
    // waits for it: { file, model, swap } names, else null.
    restoreRebuilding: null,
    // Moves on with every change of the model or the job (a model chosen, a
    // project opened, another print file, Reset, Undo and Redo), so a form
    // that comes back after one of them is dropped without a word.
    formGeneration: 0,
    // Forms made from a print file, by the model token they were loaded
    // under: the file's own placement, range, top rule, island stop and
    // weave switches, so choosing the model it names puts the job back as it
    // printed. A model chosen that way keeps a record too, for its line. Held
    // for the session, like the undo shelf; never saved.
    fromPrint: new Map(),
    // The engine's own answer to "is every printed layer a dense skin?": the
    // last settled result carried its infill_no_ribs warning. Only a settled
    // answer says so; the studio never works it out by counting layers.
    settledNoRibs: false,
    crownFinish: null,
    // W16: a user edit that shapes local extrusion arms flow color by
    // default. A deliberate toolbar choice then wins for the rest of the
    // session; neither value belongs in the printable recipe/history.
    flowColorAutoArmed: false,
    flowColorUserOverride: null,
    lastTrace: null,
    editorDraft: null,
    lastDims: null,
    lastMeshPreview: null,
    // Import-time inches banner: evaluated once per loaded file, right when
    // mesh inspection completes, then never re-shown for that same file
    // (reset only when a new file is set in setMeshFile).
    inchesBannerEvaluated: false,
    // Quiet pre-slice inspector (interface charter, 2026-07-20): the
    // "Before you print" panel shows only a placeholder line until the
    // first slice/report exists, then stays revealed for the rest of the
    // session — a one-way flag, never reset by later edits.
    inspectorRevealed: false,
    settingsRestored: false,
  };
  let weaveStateWriter = null;
  let weaveHistory = null;
  let weaveHistoryGestureActive = false;
  // Undo keeps the model files of the last few steps in memory, never on disk,
  // so a model load is one step like any other (Pete 2026-10-06).
  const WEAVE_MODEL_LIMIT = 3;
  // Earlier models stay undoable only while the files held for them come to
  // no more than this. A large scan is often 100-200 MB, and the shelf holds
  // every file in memory on a laptop that may already be short of it; the
  // model on the table is always kept.
  const WEAVE_MODEL_BYTES = 300 * 1024 * 1024;
  let weaveModelShelf = null;
  // Slices made this session, by the model, placement and slice settings that
  // made them, so an Undo or Redo back to one brings it straight back.
  let weaveSliceShelf = null;
  let weaveMeshShelf = null;
  const weaveSlicedKeys = new Set();
  let expiredRecoveries = 0;
  // What the line under Restore pattern from G-code… says until a print file
  // has something to say there, read from the page once.
  let restoreStatusDefault = "";

  function clonePoints(points) {
    return points.map(([u, value], index) => ({ id: `${index}-${u}`, u, value }));
  }

  function numberValue(id, fallback = null) {
    const control = $(id);
    const value = Number(control?.value);
    if (!Number.isFinite(value)) return fallback;
    // data-unit inputs display the artist's unit; payload math is always mm.
    if (control?.dataset.unit !== "mm") return value;
    // A box shown to three places in inches gives the exact length it was
    // given until a different number is typed in it.
    return window.claylineUnits.exactMm?.(control, value) ?? window.claylineUnits.toMm(value);
  }

  // Optional boxes whose blank state means "follow the printer profile".
  // Number("") is 0, so numberValue() would turn an empty box into a real 0,
  // and a 0 start charge skips the barrel charge: the print starts dry.
  function optionalNumberValue(id) {
    const raw = String($(id)?.value ?? "").trim();
    if (raw === "") return null;
    const value = Number(raw);
    return Number.isFinite(value) && value >= 0 ? value : null;
  }

  // The lead-in ring as a request and the saved settings carry it: null while
  // Start is the pile at the bed centre, so a job without a ring says nothing
  // and every project saved before the ring existed reads exactly as it did.
  function leadInValue() {
    if ($("#weaveStartStyle")?.value !== "ring") return null;
    const laps = Math.round(Number($("#weaveLeadInLaps").value));
    const distance = Number($("#weaveLeadInDistance").value);
    return {
      laps: Number.isFinite(laps) ? Math.min(10, Math.max(1, laps)) : 2,
      clearance_mm: Number.isFinite(distance) && distance > 0 ? Math.min(100, distance) : 15,
    };
  }

  function syncLeadInFields() {
    const ring = $("#weaveStartStyle").value === "ring";
    $("#weaveLeadInLapsField").hidden = !ring;
    $("#weaveLeadInDistanceField").hidden = !ring;
  }

  function setLeadIn(value) {
    const ring = value && typeof value === "object" ? value : null;
    $("#weaveStartStyle").value = ring ? "ring" : "pile";
    if (ring && Number.isFinite(Number(ring.laps))) {
      $("#weaveLeadInLaps").value = String(ring.laps);
    }
    if (ring && Number.isFinite(Number(ring.clearance_mm))) {
      $("#weaveLeadInDistance").value = String(ring.clearance_mm);
    }
    syncLeadInFields();
  }

  function checkedValue(name, fallback = "chained") {
    return $(`input[name='${name}']:checked`)?.value || fallback;
  }

  function setControlValue(id, value) {
    const control = $(id);
    if (!control || value === undefined) return;
    if (value === null) {
      control.value = "";
      return;
    }
    // The old inline slider also stores the editor's depth. Expand it before
    // assigning a typed or restored value, or the browser truncates the job.
    if (id === "#weaveAmplitude" && value > Number(control.max)) control.max = String(value);
    // A narrow wall repeat may advance more than a turn within one
    // sloping print layer. Keep the full value for restore and export.
    if (id === "#weaveTwist") {
      if (value > Number(control.max)) control.max = String(value);
      if (value < Number(control.min)) control.min = String(value);
    }
    const units = window.claylineUnits;
    const length = control.dataset.unit === "mm" && Number.isFinite(Number(value));
    const short = length ? units.shortInches?.(control, Number(value)) ?? null : null;
    if (short === null) delete control.dataset.exactMm;
    control.value = short ?? (length
      ? String(units.roundDisplay(units.fromMm(Number(value))))
      : String(value));
  }

  function setDependencyDisabled(selector, disabled, reason, hintSelector) {
    const control = $(selector);
    if (!control) return;
    const owner = control.closest("label, fieldset");
    if (owner && owner.dataset.enabledTitle === undefined) {
      owner.dataset.enabledTitle = owner.getAttribute("title") || "";
    }
    control.disabled = disabled;
    control.title = disabled ? reason : (owner?.dataset.enabledTitle || "");
    if (owner) owner.title = disabled ? reason : owner.dataset.enabledTitle;
    const hint = hintSelector ? $(hintSelector) : null;
    if (hint) {
      hint.textContent = reason;
      hint.hidden = !disabled;
    }
  }

  function beginMetric() {
    S.eventStartedAt = now();
  }

  function markJsonReceived() {
    if (S.eventStartedAt === null) return;
    const elapsed = now() - S.eventStartedAt;
    metrics["event→JSON"] = elapsed;
    metrics.eventToJSONMs = elapsed;
  }

  function markRender(quality) {
    if (S.eventStartedAt === null) return;
    const elapsed = now() - S.eventStartedAt;
    metrics["event→render"] = elapsed;
    metrics.eventToRenderMs = elapsed;
    metrics.samples.push(Object.freeze({ quality, eventToJSONMs: metrics.eventToJSONMs, eventToRenderMs: elapsed }));
    if (metrics.samples.length > 30) metrics.samples.shift();
    S.eventStartedAt = null;
  }

  // Plain-language caption for the export line once the exact path has
  // settled and passed its export checks. The file's hash stays off the
  // screen: it means nothing to a potter.
  function supportReviewState(payload) {
    const analysis = payload?.support_analysis;
    if (analysis?.unresolved || analysis?.complete === false
        || analysis?.target_results?.some((target) => target.unresolved)) return "unresolved";
    if (analysis?.targets_met === false
        || (analysis?.diagnostic_count || analysis?.diagnostics?.length || 0) > 0) return "remaining";
    return "clear";
  }

  function exportReadyText(_hash, payload) {
    const review = supportReviewState(payload);
    const note = review === "unresolved" ? "Supports could not be checked. "
      : review === "remaining" ? "Some places still lean out. " : "";
    return `${note}This is the file you'll download.`;
  }

  function setFinalPathStatus(payload) {
    if (payload.support_error) setStatus("Supports could not be built", "error");
    else if (supportReviewState(payload) === "unresolved") setStatus("Final path · supports not checked", "warning");
    else if (payload.support_analysis?.targets_met === false) setStatus("Final path · a curtain falls short", "warning");
    else if (supportReviewState(payload) === "remaining") setStatus("Ready to print · some places still lean out", "warning");
    else setStatus("Ready to print · final path", "exact");
  }

  function errorMessage(payload, response) {
    const detail = payload && payload.detail;
    if (detail && typeof detail === "object") return detail.message || "Something went wrong. Try again.";
    if (typeof detail === "string" && detail) return detail;
    if (payload && typeof payload.message === "string") return payload.message;
    // The status code goes to the console, never the screen.
    console.error(`Mesh Mode request failed (${response.status}).`);
    return "Something went wrong. Try again.";
  }

  // A failure shows one plain sentence. A sentence written for the potter is
  // shown as it is: one this page made with plainError, or a refusal the
  // server sends as a structured detail with its own message (app.py words
  // those for the artist). Anything else, a bare server reason or a script
  // error, goes to the console only.
  function plainError(message) {
    const error = new Error(message);
    error.plain = true;
    return error;
  }

  function refusalIsWorded(payload) {
    const detail = payload && payload.detail;
    return Boolean(detail && typeof detail === "object"
      && typeof detail.message === "string" && detail.message);
  }

  function failureText(sentence, error) {
    if (error?.plain && error.message) return error.message;
    if (error) console.error(error);
    return sentence;
  }

  async function jsonResponse(response) {
    // A read stopped part way is a stopped request, never an empty answer: an
    // empty answer would land as a slice with no id.
    const payload = await response.json().catch((error) => {
      if (error.name === "AbortError") throw error;
      return {};
    });
    if (!response.ok) {
      const error = new Error(errorMessage(payload, response));
      error.plain = refusalIsWorded(payload);
      error.status = response.status;
      error.code = payload?.detail?.code || null;
      error.data = (payload?.detail && typeof payload.detail === "object" && payload.detail.data) || null;
      throw error;
    }
    return payload;
  }

  function abortStage(stage) {
    if (stage === "modulate") endCheckProgress();
    const workId = stage === "modulate" ? S.workId
      : stage === "supportAnalysis" ? S.supportEstimateWorkId : null;
    if (S.controllers[stage] && workId) {
      // Explicit cancellation also works if WebKit keeps the connection alive.
      // The identity prevents a delayed cancel from stopping a newer edit.
      fetch(API.cancel, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ work_id: workId,
          ...(stage === "supportAnalysis" ? { kind: "support-analysis" } : {}) }), keepalive: true,
      }).catch(() => {});
    }
    S.controllers[stage]?.abort();
    S.controllers[stage] = null;
  }

  // Stops the slice and the final path of a placement that has changed.
  // Aborting does not stop an answer the engine has already sent; only a new
  // sequence number does. Without it an old tilted slice lands on the new
  // placement and reads Ready to print.
  function dropSliceAndPath() {
    abortStage("slice");
    S.sequence.slice += 1;
    abortStage("supportAnalysis");
    S.sequence.supportAnalysis += 1;
    S.supportEstimate = null;
    S.supportEstimateKey = null;
    dropFinalPath();
  }

  function dropFinalPath() {
    abortStage("modulate");
    S.sequence.modulate += 1;
    endCheckProgress();
    // The final path's own clean-up no longer runs for it.
    setRoughPreviewWorking(false);
  }

  function newStage(stage) {
    abortStage(stage);
    const controller = new AbortController();
    S.controllers[stage] = controller;
    S.sequence[stage] += 1;
    return { controller, sequence: S.sequence[stage] };
  }

  function moveScrubber(mode) {
    const dock = $("#scrubDock");
    const shell = mode === "weave"
      ? $("#weaveWorkspace .weave-preview-shell")
      : $("#tilesWorkspace .preview-shell");
    const footer = shell?.querySelector(".preview-footer");
    if (dock && shell && footer) shell.insertBefore(dock, footer);
  }

  function activateMode(mode) {
    if (!["tiles", "weave", "tessellations"].includes(mode)) return;
    setPlacementView(false);
    cancelLayFlat();
    cancelSupportPick();
    const cameFrom = S.activeMode;
    // A wall tile's own Weaves and Images go back to its wall before the wall
    // is seen again (requested 2026-12-09).
    if (cameFrom === "weave" && mode !== "weave") giveTileBack();
    if (mode === "tessellations" && cameFrom !== mode) enterWallSurface();
    if (cameFrom === "tessellations" && mode !== cameFrom && window.claylineWallStudio) {
      commitPendingWeaveEdit();
      wallSurface = captureSurface();
    }
    S.activeMode = mode;
    // Tessellations borrows the Pattern and Images panels while it is showing,
    // and hands them back before Mesh Mode is seen again.
    window.claylineTessellations?.shown?.(mode === "tessellations");
    if (cameFrom === "tessellations" && mode !== cameFrom && formSurface) {
      if (!S.openingTile) showSurface(formSurface);
      formSurface = null;
    } else if (cameFrom === "tessellations" && mode !== cameFrom && !S.openingTile) {
      // Creating or opening another wall detaches the previous tile. Show
      // its last edit without borrowing the new wall's surface or tile ID.
      const source = S.tileSources.get(S.modelToken);
      if (source?.snapshot && !source.linked()) showSurface(source.snapshot);
    }
    // A wall tile still on the table shows its own again.
    if (mode === "weave" && cameFrom !== "weave" && !S.openingTile) holdTileAgain();
    if (mode === "tessellations" && cameFrom !== "tessellations") {
      // What the form's rings fitted an Image to says nothing about a wall.
      S.formImageFits = S.imageFits;
      S.imageFits = [];
    } else if (mode !== "tessellations" && cameFrom === "tessellations") {
      S.imageFits = S.formImageFits || [];
      S.formImageFits = null;
      renderImageFit();
    }
    if (mode === "weave" && S.printerChangedOnWall) {
      // The printer was changed on a wall: the form here is placed for it
      // now that it is seen again, as it would have been at the change.
      S.printerChangedOnWall = false;
      scheduleMesh();
    }
    if (mode === "weave" && S.patternChangedOnWall) {
      // The Weaves and Images were changed on a wall: the form here is
      // checked against them now that it is seen again.
      S.patternChangedOnWall = false;
      if (S.slice) scheduleModulation("settle");
    }
    $("#tilesWorkspace").hidden = mode !== "tiles";
    $("#weaveWorkspace").hidden = mode !== "weave";
    const wallWorkspace = $("#tessellationsWorkspace");
    if (wallWorkspace) wallWorkspace.hidden = mode !== "tessellations";
    $$("[data-clayline-mode]").forEach((button) => {
      const active = button.dataset.claylineMode === mode;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", String(active));
    });
    document.body.dataset.claylineMode = mode;
    window.claylineSurfaceEditor?.modeChanged?.(mode);
    window.claylineSurfaceEditor?.notify?.();
    window.claylineScrubber?.detach();
    // Tessellations shows a wall of tiles, not a path: it has no scrubber, and
    // the dock waits in the workspace it was last in.
    if (mode === "tessellations") {
      window.claylineHistoryControls?.sync();
      return;
    }
    moveScrubber(mode);
    if (mode === "tiles") window.claylineTilesMode?.restoreScrubber();
    else {
      // Draw borrows this renderer or clears its trace on an empty bed.
      // Put the form's own path back before attaching its scrubber.
      const view = window.claylineViewport3d;
      const host = weaveToolpathHost();
      if (cameFrom !== "weave" && S.mesh && S.slice && view?.getCanvas?.() && !view.showsTraceIn(host)) {
        view.init(host);
        renderTrace(S.lastTrace || S.slice.centerline);
        updateSupportMarkers();
        updateSupportGuides();
      }
      attachWeaveScrubber();
    }
    window.claylineHistoryControls?.sync();
  }

  // The Weaves and Images the studio's defaults start Mesh Mode with, kept as
  // the page comes up, for the wall's Reset (requested 2026-12-09).
  let startWeaves = "";

  function applyWeaveDefaults(root) {
    if (!root || typeof root !== "object") return;
    S.defaults = root;
    // The studio's own starting pattern has one weave, on, each ring rounding
    // its own count.
    dropExtraWeaves();
    $("#weaveUseWeave").checked = true;
    $("#weaveHoldWaveCount").checked = false;
    setControlValue("#weaveProfile", root.profile);
    setControlValue("#weaveUpAxis", root.up_axis ?? root.up);
    setControlValue("#weaveScale", root.scale === null ? 1 : root.scale);
    setControlValue("#weaveFitHeight", root.fit_height);
    setControlValue("#weaveScaleX", root.scale_x ?? 1);
    setControlValue("#weaveScaleY", root.scale_y ?? 1);
    setControlValue("#weaveScaleZ", root.scale_z ?? 1);
    setControlValue("#weaveOffsetX", root.offset_x ?? 0);
    setControlValue("#weaveOffsetY", root.offset_y ?? 0);
    setControlValue("#weaveRotate", root.rotation_deg ?? 0);
    setControlValue("#weaveRotateX", root.rotation_x_deg ?? 0);
    setControlValue("#weaveRotateY", root.rotation_y_deg ?? 0);
    setControlValue("#weaveNozzle", root.nozzle ?? 5);
    setControlValue("#weaveLayerHeight", root.layer_height);
    setControlValue("#weaveFirstLayer", root.first_layer_height ?? root.layer_height);
    setControlValue("#weaveSampleSpacing", root.sample_spacing);
    setControlValue("#weaveBeadWidth", root.bead_width);
    setControlValue("#weaveBottomOverlap", root.overlap_fraction);
    setControlValue("#weaveFlow", root.flow_multiplier);
    setControlValue("#weaveAmplitude", root.amplitude);
    setControlValue("#weaveFollowLobes", (root.follow_lobes ?? 1) - 1);
    setControlValue("#weaveFollowCoves", (root.follow_coves ?? 1) - 1);
    setControlValue("#weaveFlowLobes", (root.flow_lobes ?? 1) - 1);
    setControlValue("#weaveFlowCoves", (root.flow_coves ?? 1) - 1);
    setControlValue("#weaveWavelength", root.wavelength);
    setControlValue("#weaveTwist", root.twist);
    setControlValue("#weaveWaveRotate", root.rotate_deg ?? 0);
    S.rotateDesign = root.rotate_design === true;
    S.bandSpacingMm = root.band_spacing_mm ?? null;
    setControlValue("#weaveExtrusionPhase", root.extrusion_phase_offset);
    setControlValue("#weaveBottomLayers", root.bottom_layers);
    $("#weaveBottomAlternate").checked = root.bottom_alternate === true;
    $("#weaveKeepFlowing").checked = root.keep_clay_flowing !== false;
    setLeadIn(root.lead_in);
    setStackControls(root);
    setInteriorControls(root);
    $("#weaveLayerSkipEnabled").checked = Boolean(root.layer_skip_enabled);
    setControlValue("#weaveLayerSkipStart", root.layer_skip_start ?? 0);
    setControlValue("#weaveLayerSkipOn", root.layer_skip_on ?? 2);
    setControlValue("#weaveLayerSkipOff", root.layer_skip_off ?? 2);
    setControlValue("#weaveLayerSkipEnd", root.layer_skip_end ?? 0);
    setControlValue("#weaveFadeIn", root.fade_in_layers ?? 0);
    setControlValue("#weaveFadeOut", root.fade_out_layers ?? 0);
    setControlValue("#weaveTopFollowSlope", root.top_follow_slope_multiplier ?? 1);
    setControlValue("#weavePinnedAngle", root.pinned_seam_angle);
    S.patternVersion = 1;
    S.firstLayerFollows = root.first_layer_follows_layer_height !== false;
    S.sampleSpacingAuto = root.sample_spacing_auto !== false;
    S.layerRatio = Number(root.layer_ratio) > 0 ? Number(root.layer_ratio) : 0.3;
    S.layerHeightFollows = root.layer_height_follows_nozzle !== false;
    S.beadWidthFollows = root.bead_width_follows_nozzle !== false;
    if (typeof root.wavelength_follows_nozzle === "boolean") {
      S.wavelengthFollows = root.wavelength_follows_nozzle;
    }
    $("#weaveZBlend").checked = Boolean(root.z_blend);
    $("#weaveFollowTop").checked = root.follow_top_edge !== false;
    $("#weaveLevelRim").checked = root.level_rim !== false;
    const seam = $(`input[name='weaveSeam'][value='${root.seam || "chained"}']`);
    if (seam) seam.checked = true;
    const waveName = WAVE_PRESETS[root.wave] ? root.wave : "flat";
    const extrusionName = EXTRUSION_PRESETS[root.extrusion] ? root.extrusion : "flat";
    setWavePreset(waveName, { quiet: true });
    setExtrusionPreset(extrusionName, { quiet: true });
    if (S.profiles?.size) rebuildNozzleOptions();
    syncControls();
  }

  async function loadDefaults() {
    try {
      const payload = await jsonResponse(await fetch(API.defaults));
      applyWeaveDefaults(payload.defaults?.weave);
      // Kept once, as the page comes up and before anything is changed.
      if (S.defaults) startWeaves = JSON.stringify(patternObject());
    } catch (error) {
      console.error(error);
      $("#weaveSettleFootnote").textContent = "Couldn't read the starting settings, so the ones shown are standard values. Close and reopen Clayline if something looks off.";
    }
  }

  async function loadProfiles() {
    try {
      const payload = await jsonResponse(await fetch(API.profiles));
      S.profiles = new Map((payload.profiles || []).map((profile) => [profile.name, profile]));
      const select = $("#weaveProfile");
      const selected = select.value;
      select.replaceChildren();
      (payload.profiles || []).forEach((profile) => {
        const option = document.createElement("option");
        option.value = profile.name;
        option.textContent = `${profile.label} · ${profile.verified ? "tested by Clayline" : "not tested yet"}`;
        select.append(option);
      });
      if ([...select.options].some((option) => option.value === selected)) select.value = selected;
      syncProfileFacts();
      rebuildNozzleOptions();
    } catch {
      syncProfileFacts();
    }
  }

  // A stretch field left blank means "no stretch", so it reads as 1 rather
  // than numberValue's blank-is-0; anything non-positive is also 1 so the
  // engine never sees a factor it would refuse.
  function stretchValue(selector) {
    const raw = $(selector)?.value;
    if (raw === undefined || raw === "") return 1;
    const value = Number(raw);
    return Number.isFinite(value) && value > 0 ? value : 1;
  }

  function meshQuery() {
    const query = new URLSearchParams({
      filename: S.file?.name || "form.mesh",
      up: $("#weaveUpAxis").value,
      profile: $("#weaveProfile").value,
    });
    if (S.supportedRestore?.id) query.set("restore_id", S.supportedRestore.id);
    const fit = numberValue("#weaveFitHeight");
    const scale = numberValue("#weaveScale", 1);
    if (fit !== null && fit > 0) query.set("fit_height", String(fit));
    else query.set("scale", String(scale));
    // Bed-axis stretch (Width ×, Depth ×, Height ×): a blank field is 1, not 0.
    query.set("scale_x", String(stretchValue("#weaveScaleX")));
    query.set("scale_y", String(stretchValue("#weaveScaleY")));
    query.set("scale_z", String(stretchValue("#weaveScaleZ")));
    query.set("offset_x", String(numberValue("#weaveOffsetX", 0)));
    query.set("offset_y", String(numberValue("#weaveOffsetY", 0)));
    query.set("rotation_deg", String(numberValue("#weaveRotate", 0)));
    query.set("rotation_x_deg", String(numberValue("#weaveRotateX", 0)));
    query.set("rotation_y_deg", String(numberValue("#weaveRotateY", 0)));
    return query;
  }

  function slicePayload() {
    // Empty layer/bead fields fall back to null so the backend derives them
    // from the nozzle through the same single defaults table as the CLI.
    const request = {
      mesh_id: S.mesh?.mesh_id || S.mesh?.id,
      nozzle: numberValue("#weaveNozzle"),
      layer_height: numberValue("#weaveLayerHeight"),
      first_layer_height: numberValue("#weaveFirstLayer"),
      sample_spacing: numberValue("#weaveSampleSpacing"),
      bead_width: numberValue("#weaveBeadWidth"),
      // Range selection is Stage B only: the backend still caches the full
      // slice, but returns preview warnings/capabilities for the selected
      // band.  This is essential when restoring a rim-trimmed z-blend job.
      // Keep an untouched safe proposal implicit on the next slice.  The
      // server can re-evaluate it for changed geometry, while modulation
      // still receives the displayed selected range below.
      // A project opens before there is a slice, so the saved range is still
      // parked and the controls are empty.  A job the artist chose the last
      // layer of goes to the server with that range, or the server proposes
      // its own stop and the job comes back different from the saved one.
      layer_range: S.rangeAutoIslandStop ? null : (rangePayload() || parkedRangePayload()),
    };
    // Said only when it is true, so a request from an artist who never turned
    // the range off is the request it always was. A saved range switched on
    // over the whole form asks for the whole form again, however many layers
    // this slice has, and no stop in it, because the artist printed through.
    if (S.islandStopDeclined || parkedWholeFormSelected()) request.island_stop = false;
    if (S.topLayer === "below") request.top_layer = "below";
    // Said only when it is on, so a request from an artist who never touched it
    // is the request it always was.
    if (S.hollows === "ignore") request.hollows = "ignore";
    // Vase mode's one continuous spiral cannot print past a split of any
    // length, so the server reads the form strictly while it is on.
    if ($("#weaveZBlend").checked) request.z_blend = true;
    if (S.supports.enabled) request.supports_enabled = true;
    if (S.supportedRestore?.id) request.restore_id = S.supportedRestore.id;
    return request;
  }

  // Whether a parked range was the whole form when it was saved: from layer 1
  // to the saved layer count.
  function parkedRangeIsWholeForm(parked) {
    return Boolean(parked)
      && Number.isInteger(parked.total)
      && Math.trunc(Number(parked.from)) === 1
      && Math.trunc(Number(parked.to)) === parked.total;
  }

  function parkedWholeFormSelected() {
    return !S.rangeAutoIslandStop
      && S.pendingRange?.enabled === true
      && parkedRangeIsWholeForm(S.pendingRange);
  }

  // The parked range of a restored settings snapshot, and only that: a
  // restored G-code recipe parks its range without this flag and keeps
  // asking the server the way it always has. The whole form is not sent as
  // numbers: a slice that now has a top layer would be cut back to the old
  // count and leave it off.
  function parkedRangePayload() {
    const parked = S.pendingRange;
    if (!parked || parked.enabled !== true || parkedRangeIsWholeForm(parked)) return null;
    const from = Math.trunc(Number(parked.from));
    const to = Math.trunc(Number(parked.to));
    if (!Number.isInteger(from) || !Number.isInteger(to) || from < 1 || to < from) return null;
    return [from, to];
  }

  function rangePayload() {
    if (!$("#weaveRangeEnabled")?.checked || !Number.isInteger(S.rangeTotal)) return null;
    const from = Math.min(
      S.rangeTotal,
      Math.max(1, Math.trunc(numberValue("#weaveRangeFrom", 1))),
    );
    const to = Math.min(
      S.rangeTotal,
      Math.max(from, Math.trunc(numberValue("#weaveRangeTo", S.rangeTotal))),
    );
    return [from, to];
  }

  // How many layers this job will print, from the selected range — the count
  // the engine's own base/cap skin arithmetic runs over. Null until a slice
  // makes it knowable, because a guessed layer count is worse than none.
  function printedLayerCount() {
    if (!Number.isInteger(S.rangeTotal)) return null;
    const [from, to] = rangePayload() || [1, S.rangeTotal];
    return to - from + 1;
  }

  function patternObject() {
    return readPattern(true);
  }

  function readPattern(includeImages) {
    // A restored or backend-canonical pattern may carry more precision than
    // the artist sliders display.  Preserve those exact bytes until the user
    // deliberately edits a pattern control; the first edit clears this
    // snapshot through setActiveTexture(null).
    if (S.exactPattern || (S.texturePreset && S.texturePattern)) {
      const pattern = cloneJson({ ...(S.exactPattern || S.texturePattern), images: undefined });
      pattern.settings.wavelength_follows_nozzle = S.wavelengthFollows;
      if ($("#weaveBottomAlternate").checked) pattern.settings.bottom_alternate = true;
      else delete pattern.settings.bottom_alternate;
      // How a bottom is laid was a switch from 0.13.1 to 0.13.4; it is how
      // every bottom is laid now, so a restored file's old key is not kept.
      delete pattern.settings.bottom_outward;
      overlayHeldInside(pattern.settings, S.exactPattern ? "exact" : "texture");
      applyLayerRhythmSettings(pattern.settings);
      applyInteriorSettings(pattern.settings);
      applyStackSettings(pattern.settings);
      applyWeaveOneSwitch(pattern.settings);
      writeBandSpacing(pattern.settings, S.bandSpacingMm);
      return withExtraWeaves(pattern, includeImages);
    }
    // Weave 1's own controls are read where they are: on screen, or as they
    // were left while another weave is chosen. The rest is the whole wall's.
    const one = weaveOneSurface();
    const followLobes = 1 + weaveOneNumber("#weaveFollowLobes", 0);
    const followCoves = 1 + weaveOneNumber("#weaveFollowCoves", 0);
    const flowLobes = 1 + weaveOneNumber("#weaveFlowLobes", 0);
    const flowCoves = 1 + weaveOneNumber("#weaveFlowCoves", 0);
    const topFollowSlope = numberValue("#weaveTopFollowSlope", 1);
    const version = (
      S.patternVersion === 3 || flowLobes !== 1 || flowCoves !== 1
        ? 3
        : S.patternVersion === 2 || followLobes !== 1 || followCoves !== 1
          ? 2
          : 1
    );
    const settings = {
      amplitude: weaveOneNumber("#weaveAmplitude", 0),
      wavelength: weaveOneNumber("#weaveWavelength", 18),
      twist: weaveOneNumber("#weaveTwist", 0),
      extrusion_phase_offset: weaveOneNumber("#weaveExtrusionPhase", 0),
      z_blend: $("#weaveZBlend").checked,
      follow_top_edge: $("#weaveFollowTop").checked,
      level_rim: $("#weaveLevelRim").checked,
      bottom_layers: Math.max(0, Math.trunc(numberValue("#weaveBottomLayers", 0))),
      seam: checkedValue("weaveSeam"),
      pinned_seam_angle: numberValue("#weavePinnedAngle", 0),
      overlap_fraction: numberValue("#weaveBottomOverlap", 0.2),
      wavelength_follows_nozzle: S.wavelengthFollows,
    };
    if ($("#weaveBottomAlternate").checked) settings.bottom_alternate = true;
    applyLayerRhythmSettings(settings);
    applyInteriorSettings(settings);
    applyStackSettings(settings);
    // 1.00x is the frozen engine default. Omit it so legacy pattern files,
    // restore capsules, and default G-code headers remain byte-identical.
    if (topFollowSlope !== 1) {
      settings.top_follow_slope_multiplier = topFollowSlope;
    }
    if (version >= 2) {
      settings.follow_lobes = followLobes;
      settings.follow_coves = followCoves;
    }
    if (version >= 3) {
      settings.flow_lobes = flowLobes;
      settings.flow_coves = flowCoves;
    }
    applyWeaveOneSwitch(settings);
    // Rotate (requested 2026-12-07) is written only when Weave 1 is turned, so
    // every unturned pattern sends the bytes it always did.
    writeRotation(settings, weaveOneNumber("#weaveWaveRotate", 0), S.rotateDesign, S.bandSpacingMm);
    // Sharpness (requested 2026-12-10), likewise only above smooth.
    const sharp = weaveOneNumber("#weaveWaveSharp", 0);
    if (sharp !== 0) settings.wave_sharp = sharp;
    applyPhaseShaping(settings, weaveOneNumber, weaveOneRaw);
    applySwell(settings, weaveOneNumber, weaveOneRaw);
    applyTwirl(settings, weaveOneNumber, weaveOneRaw);
    return withExtraWeaves({
      schema: "clayline.weave-pattern",
      version,
      name: one.wavePreset === "custom" ? "custom" : one.wavePreset,
      seed: one.patternSeed,
      interpolation: "monotone_cubic_periodic",
      wave: sortedPoints(one.wave).map((point) => ({ u: point.u, value: point.value })),
      extrusion: sortedPoints(one.extrusion).map((point) => ({ u: point.u, value: point.value })),
      settings,
    }, includeImages);
  }

  // A wall band can cross a single printed layer on an angled tile. In that
  // case the editor can't use the tile's layer count as a measure of coverage.
  function tileWallCounts() {
    const lay = modelIsWallTile() && S.tileLay.get(S.modelToken);
    if (!lay?.skips || $("#weaveZBlend").checked) return null;
    return {
      weaves: !("across" in lay) || lay.skips.weaves?.[S.selectedWeave] === "wall",
      images: !("across" in lay) || lay.skips.images?.[S.selectedImage] === "wall",
    };
  }

  function modulationPayload(quality) {
    const autoCrown = Boolean(
      S.rangeAutoIslandStop
      && S.islandEmergence
      && $("#weaveZBlend").checked
      && $("#weaveFollowTop").checked
      && !$("#weaveLevelRim").checked
    );
    const request = {
      slice_id: S.slice?.slice_id || S.slice?.id,
      quality,
      pattern: patternObject(),
      profile: $("#weaveProfile").value,
      flow_multiplier: numberValue("#weaveFlow", 1),
      start_charge_e: optionalNumberValue("#weaveStartCharge"),
      ...(leadInValue() ? { lead_in: leadInValue() } : {}),
      keep_clay_flowing: $("#weaveKeepFlowing").checked,
      // The print file carries no timestamp, ever: the same job writes the
      // same file, so two prints of one form can be compared byte for byte.
      reproducible: true,
      layer_range: autoCrown ? null : rangePayload(),
      island_range_auto: S.rangeAutoIslandStop,
      support_settings: supportSettings(S.supports),
    };
    if (S.islandStopDeclined) request.island_stop = false;
    // A tile from a wall pressed to Stands out at most prints its Weaves and
    // Images pressed as the wall's own print file does (requested 2026-12-08).
    const press = modelIsWallTile() ? S.tilePress.get(S.modelToken) : undefined;
    if (Number.isFinite(press)) request.wall_press = press;
    const lay = modelIsWallTile() ? S.tileLay.get(S.modelToken) : undefined;
    if (lay) {
      request.wall_lay = { ...lay };
      // Smooth tiles carry a count without a repeat lattice. Rebuild it for
      // this tile's current artwork, including effects added in Mesh Mode.
      if (request.pattern.settings.z_blend) delete request.wall_lay.skips;
      else if (lay.skips && !("across" in lay)) {
        request.wall_lay.skips = window.claylineTessellations.smoothSkips(request.pattern);
      }
      // Each Weave's and Image's choice as set for this tile here
      // (requested 2026-12-09).
      const held = heldTile();
      if (held && held.lays) {
        request.wall_lay.weaves = [...held.lays.weaves];
        request.wall_lay.images = [...held.lays.images];
      }
    }
    if (quality === "settle" && S.supportedRestore?.id) {
      request.restore_id = S.supportedRestore.id;
      request.verify_supported_restore = true;
    }
    return request;
  }

  // The weave on screen's rhythm, or, given Weave 1's readers, Weave 1's
  // wherever its controls are.
  function layerRhythmValues(read = numberValue, enabled = $("#weaveLayerSkipEnabled").checked) {
    return {
      enabled,
      start: Math.max(0, Math.trunc(read("#weaveLayerSkipStart", 0))),
      on: Math.max(1, Math.trunc(read("#weaveLayerSkipOn", 2))),
      off: Math.max(0, Math.trunc(read("#weaveLayerSkipOff", 2))),
      end: Math.max(0, Math.trunc(read("#weaveLayerSkipEnd", 0))),
      fadeIn: Math.max(0, Math.trunc(read("#weaveFadeIn", 0))),
      fadeOut: Math.max(0, Math.trunc(read("#weaveFadeOut", 0))),
    };
  }

  // Weave 1's rhythm, wherever its controls are: patternObject's two branches
  // are its only callers.
  function applyLayerRhythmSettings(settings, rhythm = weaveOneRhythm()) {
    [
      "layer_skip_enabled",
      "layer_skip_start",
      "layer_skip_on",
      "layer_skip_off",
      "layer_skip_end",
      "fade_in_layers",
      "fade_out_layers",
    ].forEach((key) => delete settings[key]);
    if (rhythm.fadeIn) settings.fade_in_layers = rhythm.fadeIn;
    if (rhythm.fadeOut) settings.fade_out_layers = rhythm.fadeOut;
    if (!rhythm.enabled) return;
    settings.layer_skip_enabled = true;
    settings.layer_skip_start = rhythm.start;
    settings.layer_skip_on = rhythm.on;
    settings.layer_skip_off = rhythm.off;
    settings.layer_skip_end = rhythm.end;
  }

  // Stack pieces: the switch and how far the nozzle sticks out. Clamped here,
  // at the one place the request and every sync read, to the range the engine
  // accepts, so a typed 2 is sent as 3 rather than refused.
  function stackValues() {
    const typed = numberValue("#weaveNozzleClearance", NOZZLE_CLEARANCE_DEFAULT_MM);
    return {
      on: $("#weaveStackPieces").checked && !$("#weaveStackPieces").disabled,
      sticksOut: Math.min(NOZZLE_CLEARANCE_MAX_MM, Math.max(NOZZLE_CLEARANCE_MIN_MM, typed)),
    };
  }

  // The layer-rhythm discipline again: both keys are deleted, then written
  // only when the switch is on, and the length only when it is not the 10 mm
  // default, so a pattern with stacking off keeps its bytes. Never written
  // beside vase mode or profile blend, which the engine refuses it with.
  function applyStackSettings(settings) {
    delete settings.stack_pieces;
    delete settings.nozzle_clearance_mm;
    const stack = stackValues();
    if (!stack.on || settings.z_blend || settings.profile_blend) return;
    settings.stack_pieces = true;
    if (stack.sticksOut !== NOZZLE_CLEARANCE_DEFAULT_MM) {
      settings.nozzle_clearance_mm = stack.sticksOut;
    }
  }

  function setStackControls(settings) {
    $("#weaveStackPieces").checked = Boolean(settings.stack_pieces);
    setControlValue(
      "#weaveNozzleClearance",
      settings.nozzle_clearance_mm ?? NOZZLE_CLEARANCE_DEFAULT_MM,
    );
  }

  // Beside the slice controls the switch reads only vase mode and the loaded
  // pattern's profile blend, the two things the engine refuses it with. Vase
  // mode wins: turning it on clears and grays the switch, and the hint says why.
  function syncStackControls() {
    const vase = $("#weaveZBlend").checked;
    const profileBlend = loadedProfileBlend() && checkedValue("weaveInterior", "hollow") === "hollow";
    const blocked = vase || profileBlend;
    const control = $("#weaveStackPieces");
    if (blocked && control.checked) control.checked = false;
    setDependencyDisabled(
      "#weaveStackPieces",
      blocked,
      vase ? DISABLED_REASONS.stackNeedsLayers : DISABLED_REASONS.stackProfileBlend,
    );
    $("#weaveStackPiecesHint").textContent = blocked
      ? (vase ? DISABLED_REASONS.stackNeedsLayers : DISABLED_REASONS.stackProfileBlend)
      : "Prints a few layers of one piece before moving to the next, as far as the nozzle clears.";
    $("#weaveStackPiecesNest").hidden = !control.checked;
    control.setAttribute("aria-expanded", String(control.checked));
  }

  function interiorValues() {
    return {
      interior: checkedValue("weaveInterior", "hollow"),
      solidPattern: checkedValue("weaveSolidPattern", "crossing"),
      infillPattern: checkedValue("weaveInfillPattern", "lines"),
      // The floor the control advertises is the floor that prints. `min` on a
      // number input stops the spinner and nothing else, so a typed 1.05 used
      // to be sent verbatim: the engine takes it (it refuses only <= 1.0) and
      // the piece prints at a spacing the box, its tooltip and the readout all
      // said was unavailable. Clamped here, at the one place the request and
      // every sync read, and the readout says so out loud whenever the typed
      // number is below it.
      spacingBeads: numberValue("#weaveInfillSpacing", 3),
      angleDeg: numberValue("#weaveInfillAngle", 45),
      baseLayers: Math.max(0, Math.trunc(numberValue("#weaveInfillBaseLayers", 0))),
      capLayers: Math.max(0, Math.trunc(numberValue("#weaveInfillCapLayers", 0))),
      rampLayers: Math.max(0, Math.trunc(numberValue("#weaveInfillRampLayers", 3))),
    };
  }

  // The eight keys the interior owns in the pattern JSON, in the codec's own
  // names. One list, so the delete below and the snapshot beside it can never
  // name different keys.
  const INTERIOR_SETTINGS_KEYS = Object.freeze([
    "interior",
    "solid_pattern",
    "infill_pattern",
    "infill_spacing_beads",
    "infill_angle_deg",
    "infill_base_layers",
    "infill_cap_layers",
    "infill_ramp_layers",
  ]);

  // What the artist has SET, read whatever the interior is. This is a control
  // snapshot and deliberately not a serialization: applyInteriorSettings below
  // deletes the whole group for hollow so a hollow pattern's JSON keeps the
  // bytes it had before interiors existed, and taking a snapshot through that
  // function returned an empty object for every hollow artist — a texture
  // click then hydrated the five typed infill sub-settings from the engine
  // defaults, under a hint promising their interior was untouched.
  function interiorControlSettings() {
    const interior = interiorValues();
    return {
      interior: interior.interior,
      solid_pattern: interior.solidPattern,
      infill_pattern: interior.infillPattern,
      infill_spacing_beads: interior.spacingBeads,
      infill_angle_deg: interior.angleDeg,
      infill_base_layers: interior.baseLayers,
      infill_cap_layers: interior.capLayers,
      infill_ramp_layers: interior.rampLayers,
    };
  }

  // The pattern this request will actually be built from carries settings the
  // Weave rail has no control for. profile_blend is one of them, so the
  // Interior section reads it from the same snapshot patternObject reads —
  // what the section announces is exactly what applyInteriorSettings strips.
  function loadedProfileBlend() {
    const pattern = S.exactPattern || S.texturePattern;
    return Boolean(pattern?.settings?.profile_blend);
  }

  // The layer-rhythm discipline, applied to the interior group: delete all
  // eight keys, then write them only when the interior is not hollow. Hollow
  // is the frozen default, so a hollow pattern's JSON stays byte-for-byte
  // what it was before interiors existed — matching wave.py, which serializes
  // the same eight as one optional group.
  function applyInteriorSettings(settings) {
    const kept = interiorControlSettings();
    INTERIOR_SETTINGS_KEYS.forEach((key) => delete settings[key]);
    if (kept.interior === "hollow") return;
    // The three keys a filled interior takes over, written here because this is
    // the one function BOTH patternObject branches call — the exact-bytes
    // branch of a restored or texture pattern would otherwise carry a stale
    // bottom, a stale vase mode or a stale profile blend into a request the
    // engine refuses on every keystroke
    // (weave_models._validate_interior_exclusions), naming controls the UI has
    // just grayed out. The interior owns the base, so the request carries no
    // bottom; a fill pass breaks out of the continuous spiral once a turn, so
    // it carries no vase mode; and a flat fill pass beside a Z-morphed wall
    // bead is a nozzle-drag risk, so it carries no profile blend. All three are
    // said in the UI too — syncBottomAvailability zeroes the spinner,
    // syncControls unchecks the switch, and syncInteriorControls shows the
    // profile-blend sentence, because that one has no control in this rail to
    // clear. So what the artist reads is what is sent.
    settings.bottom_layers = 0;
    settings.z_blend = false;
    // profile_blend is a v4 REQUIRED key, not an optional one: wave.py accepts
    // it on a version-4 pattern and refuses it on v1–v3 (_OPTIONAL_SETTINGS_KEYS
    // does not list it). So it is overwritten where the pattern already carries
    // it and never added where it does not — absent already means false.
    if ("profile_blend" in settings) settings.profile_blend = false;
    Object.assign(settings, kept);
  }

  // One hydration path for both sources of truth — the backend defaults table
  // and a loaded/restored canonical pattern. A hollow pattern carries none of
  // these keys, so every fallback is the engine's own default.
  function setInteriorControls(settings) {
    const interior = $(`input[name='weaveInterior'][value='${settings.interior || "hollow"}']`);
    if (interior) interior.checked = true;
    const solid = $(
      `input[name='weaveSolidPattern'][value='${settings.solid_pattern || "crossing"}']`,
    );
    if (solid) solid.checked = true;
    const infill = $(
      `input[name='weaveInfillPattern'][value='${settings.infill_pattern || "lines"}']`,
    );
    if (infill) infill.checked = true;
    setControlValue("#weaveInfillSpacing", settings.infill_spacing_beads ?? 3);
    setControlValue("#weaveInfillAngle", settings.infill_angle_deg ?? 45);
    setControlValue("#weaveInfillBaseLayers", settings.infill_base_layers ?? 0);
    setControlValue("#weaveInfillCapLayers", settings.infill_cap_layers ?? 0);
    setControlValue("#weaveInfillRampLayers", settings.infill_ramp_layers ?? 3);
  }

  const WEAVE_SETTINGS_SCHEMA = "clayline.weave-settings.v1";
  // A job with extra weaves, with Weave 1 switched off, or with a weave that
  // keeps the same number of waves, is saved as the second version, which
  // Clayline from before them refuses as newer; one weave printing keeps the
  // first, byte for byte (multi-weave plan §4, steady wave count plan §3).
  // This studio opens both.
  const WEAVE_SETTINGS_SCHEMA_V2 = "clayline.weave-settings.v2";
  const WEAVE_SETTINGS_SCHEMA_V3 = "clayline.weave-settings.v3";
  // Any weave sharpened (requested 2026-12-10) is the fourth version, with or
  // without supports: 0.25.4 and every studio before it read a saved
  // pattern's settings here in the page, passing over keys they do not know,
  // so only a version they do not know makes them refuse the job rather than
  // open it smooth.
  const WEAVE_SETTINGS_SCHEMA_V4 = "clayline.weave-settings.v4";
  // Older studios would silently print a rotated design instead of bands.
  const WEAVE_SETTINGS_SCHEMA_V5 = "clayline.weave-settings.v5";
  const WEAVE_SETTINGS_SCHEMAS = Object.freeze([
    WEAVE_SETTINGS_SCHEMA, WEAVE_SETTINGS_SCHEMA_V2, WEAVE_SETTINGS_SCHEMA_V3,
    WEAVE_SETTINGS_SCHEMA_V4, WEAVE_SETTINGS_SCHEMA_V5,
  ]);

  // Sharpness, Lean and Stretch require at least v4.
  function patternNeedsV4(weaves) {
    return weaves.some((weave) => ["wave_sharp", ...PHASE_SHAPING_KEYS].some((key) => {
      const value = weave?.settings?.[key];
      return value !== undefined && value !== null && value !== 0;
    }));
  }

  // v2 exactly when the pattern carries something Clayline 0.8.3 cannot read:
  // extra weaves, Weave 1's own switch turned off, any weave keeping the same
  // number of waves, or Weave 1 turned by Rotate (with extra weaves it is v2
  // already, so Weave 1's own settings are the ones left to ask).
  function weaveSettingsSchemaFor(patternJson, supports = null) {
    let pattern;
    try {
      pattern = JSON.parse(patternJson);
    } catch (_error) {
      // An unreadable pattern contributes no weave settings.
    }
    const weaves = [pattern, ...(Array.isArray(pattern?.extra_weaves) ? pattern.extra_weaves : [])];
    if (weaves.some((weave) => weave?.settings?.band_spacing_mm != null)) return WEAVE_SETTINGS_SCHEMA_V5;
    if (patternNeedsV4(weaves)) return WEAVE_SETTINGS_SCHEMA_V4;
    if (supports && typeof supports === "object") return WEAVE_SETTINGS_SCHEMA_V3;
    return weaves.length > 1 || pattern?.settings?.wave_on === false
      || pattern?.settings?.hold_wave_count === true
      || (Number(pattern?.settings?.rotate_deg) || 0) !== 0
      ? WEAVE_SETTINGS_SCHEMA_V2
      : WEAVE_SETTINGS_SCHEMA;
  }

  function weaveSettingsSnapshot() {
    const snapshot = {
      schema: WEAVE_SETTINGS_SCHEMA,
      // The complete canonical pattern model is settings truth; preset and
      // texture labels are presentation and can be reconstructed from it.
      pattern_json: JSON.stringify(patternObject()),
      placement: {
        up_axis: $("#weaveUpAxis").value,
        scale: $("#weaveScale").value === "" ? null : numberValue("#weaveScale", 1),
        fit_height: $("#weaveFitHeight").value === "" ? null : numberValue("#weaveFitHeight"),
        scale_x: stretchValue("#weaveScaleX"),
        scale_y: stretchValue("#weaveScaleY"),
        scale_z: stretchValue("#weaveScaleZ"),
        offset_x: numberValue("#weaveOffsetX", 0),
        offset_y: numberValue("#weaveOffsetY", 0),
        rotation_deg: numberValue("#weaveRotate", 0),
        rotation_x_deg: numberValue("#weaveRotateX", 0),
        rotation_y_deg: numberValue("#weaveRotateY", 0),
      },
      slice: {
        profile: $("#weaveProfile").value,
        nozzle: numberValue("#weaveNozzle"),
        layer_height: numberValue("#weaveLayerHeight"),
        first_layer_height: numberValue("#weaveFirstLayer"),
        sample_spacing: numberValue("#weaveSampleSpacing"),
        bead_width: numberValue("#weaveBeadWidth"),
        range_enabled: $("#weaveRangeEnabled").checked,
        range_from: numberValue("#weaveRangeFrom", 1),
        range_to: numberValue("#weaveRangeTo", 1),
        range_total: S.rangeTotal,
        // Whether the last layer was the studio's own island proposal or a
        // number the artist typed is part of the job: the two ask for
        // different rim work, so a saved job that comes back without it comes
        // back as a different job.
        range_auto_island_stop: S.rangeAutoIslandStop,
        // Switching the range off is a choice about the whole job, so it is
        // saved with it; a project saved before this key reopens as it did.
        island_stop_declined: S.islandStopDeclined,
        // Saved only for a job restored from a 0.5.1 print file, so every
        // other project file is written exactly as before.
        ...(S.topLayer === "below" ? { top_layer: "below" } : {}),
        // Saved only when it is on, so every other project file is written
        // exactly as before and one saved before this existed reopens as "keep".
        ...(S.hollows === "ignore" ? { hollows: "ignore" } : {}),
        first_layer_follows: S.firstLayerFollows,
        sample_spacing_auto: S.sampleSpacingAuto,
        layer_height_follows_nozzle: S.layerHeightFollows,
        bead_width_follows_nozzle: S.beadWidthFollows,
        wavelength_follows_nozzle: S.wavelengthFollows,
      },
      export: {
        flow_multiplier: numberValue("#weaveFlow", 1),
        start_charge_e: optionalNumberValue("#weaveStartCharge"),
        // Saved only for a job that starts from a lead-in ring.
        ...(leadInValue() ? { lead_in: leadInValue() } : {}),
        // Saved only when it is off: on is the studio's way, so every project
        // and snapshot saved before the switch existed reopens with it on.
        ...($("#weaveKeepFlowing").checked ? {} : { keep_clay_flowing: false }),
        // Both are constants now that the studio names the file after the
        // form and never stamps it with the hour. They stay in the envelope
        // so every project file and stored snapshot still opens unchanged.
        reproducible: true,
        filename: "",
      },
    };
    // The version follows the very pattern it carries, read in one place.
    const supports = supportSettings(S.supports);
    if (JSON.stringify(supports) !== DEFAULT_SUPPORT_SETTINGS_JSON) {
      snapshot.support_settings = supports;
    }
    snapshot.schema = weaveSettingsSchemaFor(snapshot.pattern_json, snapshot.support_settings);
    return snapshot;
  }

  function validWeaveSettings(snapshot) {
    if (
      !snapshot
      || !WEAVE_SETTINGS_SCHEMAS.includes(snapshot.schema)
      || typeof snapshot.pattern_json !== "string"
      || !snapshot.placement
      || !snapshot.slice
      || !snapshot.export
      || (snapshot.schema === WEAVE_SETTINGS_SCHEMA_V3 && !snapshot.support_settings)
      || ([WEAVE_SETTINGS_SCHEMA, WEAVE_SETTINGS_SCHEMA_V2].includes(snapshot.schema)
        && snapshot.support_settings)
      || (snapshot.support_settings && (
        snapshot.support_settings.schema_version !== 1
        || (snapshot.support_settings.mapping_version ?? 1) !== 1
      ))
    ) return false;
    try {
      const pattern = JSON.parse(snapshot.pattern_json);
      return pattern?.schema === "clayline.weave-pattern" && [1, 2, 3, 4].includes(pattern.version);
    } catch (_error) {
      return false;
    }
  }

  // One undo step: the settings snapshot (what a project file and the stored
  // settings hold) plus two things only the session knows: which model file it
  // was made on and which texture chip was lit. Neither ever reaches storage.
  function weaveHistoryEntry(snapshot = historyWeaveSnapshot()) {
    const textures = formSurface?.textures ?? S.extraWeaves.map((record) => record.texture || null);
    return {
      ...snapshot,
      slice: withParkedRange(snapshot.slice),
      model: S.modelToken || null,
      texture: formSurface ? formSurface.texture : S.texturePreset || null,
      // The texture chip each extra weave has lit, there only when one has.
      ...(textures.some(Boolean) ? { weave_textures: textures } : {}),
    };
  }

  // A print range waiting for its slice shows switched off, because there is
  // no layer count yet to hold it against, but it is still the step's own
  // range. The step keeps it as it was chosen, so landing on that step again
  // and again, and slicing after, always brings it back.
  function withParkedRange(slice) {
    const parked = S.pendingRange;
    if (!parked || !slice) return slice;
    return {
      ...slice,
      range_enabled: parked.enabled !== false,
      range_total: Number.isInteger(parked.total) ? parked.total : null,
    };
  }

  // What decides whether vase mode can be on, besides the slice itself: the
  // layers that are printed.
  function printRangeOf(entry) {
    const slice = entry?.slice || {};
    return JSON.stringify([
      slice.range_enabled ? [slice.range_from, slice.range_to] : null,
      slice.range_auto_island_stop === true,
    ]);
  }

  function settingsOfEntry(entry) {
    const { model: _model, texture: _texture, weave_textures: _weaveTextures, ...settings } = entry;
    return settings;
  }

  // What a slice depends on: the model, how it sits on the bed, and the slice
  // numbers. The same rule an edit uses to drop the slice on screen, so a slice
  // is reused exactly where an edit would have kept it. The nozzle is not in it:
  // a new nozzle keeps the slice unless the layer height or coil width follows
  // it, and those are in it.
  const SLICE_KEY_FIELDS = [
    "profile", "layer_height", "first_layer_height", "sample_spacing", "bead_width",
  ];

  function meshKeyOf(entry) {
    return JSON.stringify({
      model: entry.model || null,
      placement: entry.placement,
      profile: entry.slice?.profile ?? null,
    });
  }

  function sliceKeyOf(entry) {
    const slice = entry.slice || {};
    return JSON.stringify({
      mesh: meshKeyOf(entry),
      slice: SLICE_KEY_FIELDS.map((key) => slice[key] ?? null),
      top: slice.top_layer === "below" ? "below" : "nearest",
      hollows: slice.hollows === "ignore" ? "ignore" : "keep",
    });
  }

  // The print range a slice fills in for itself: its layer count, and the
  // island stop it proposes. They belong to the step the slice was made for,
  // so they are written into that step and never make one of their own. A
  // number the potter is still typing is theirs, not the slice's.
  const SLICE_BOOKKEEPING_KEYS = [
    "range_enabled", "range_from", "range_to", "range_total", "range_auto_island_stop",
  ];

  function amendRebuiltSettings() {
    if (!weaveHistory || S.holdBookkeeping) return;
    const live = weaveHistoryEntry();
    weaveHistory.amend((entry) => {
      const amended = {
        ...entry,
        // The pattern went plain and Weaves 2 and 3 went with it, so the
        // step's version and the chips its other weaves had lit go too.
        schema: live.schema,
        pattern_json: live.pattern_json,
        slice: {
          ...entry.slice,
          layer_height: live.slice.layer_height,
          first_layer_height: live.slice.first_layer_height,
          layer_height_follows_nozzle: live.slice.layer_height_follows_nozzle,
          first_layer_follows: live.slice.first_layer_follows,
        },
      };
      if ("weave_textures" in live) amended.weave_textures = live.weave_textures;
      else delete amended.weave_textures;
      return amended;
    });
  }

  function amendSliceBookkeeping() {
    if (!weaveHistory || S.holdBookkeeping) return;
    const live = weaveHistoryEntry().slice;
    const typing = {
      range_from: document.activeElement === $("#weaveRangeFrom"),
      range_to: document.activeElement === $("#weaveRangeTo"),
    };
    weaveHistory.amend((entry) => {
      if (!entry?.slice) return entry;
      const slice = { ...entry.slice };
      SLICE_BOOKKEEPING_KEYS.forEach((key) => {
        if (!typing[key]) slice[key] = live[key];
      });
      return { ...entry, slice };
    });
  }

  // Runs a change the studio makes by itself, such as vase mode taken off a
  // form that cannot climb in one coil, with the texture chip that goes with
  // it, and writes exactly what it changed into the step the potter is on. It
  // is never a step of its own: Undo and Redo find nothing new to record, and
  // a number the potter is still typing stays out of it.
  function amendStudioChange(change) {
    if (!weaveHistory || S.holdBookkeeping) return change();
    const before = weaveHistoryEntry();
    const result = change();
    const after = weaveHistoryEntry();
    weaveHistory.amend((entry) => window.ClaylineStudioState.carryStudioChange(entry, before, after));
    return result;
  }

  // Records whatever the potter changed last, now, as its own step. Every
  // commit point calls it: a gizmo release, a control's change, a button, a
  // model load, and Undo and Redo before they step.
  function commitWeaveStep() {
    weaveHistoryGestureActive = false;
    weaveStateWriter?.flush();
  }

  function commitPendingWeaveEdit() {
    if (!weaveHistoryGestureActive) weaveStateWriter?.flush();
  }

  function applyWeaveSettings(snapshot, {
    settle = false, modelChanged = false, land = null, supportedRestore = null,
  } = {}) {
    const current = weaveSettingsSnapshot();
    const placement = snapshot.placement;
    const slice = snapshot.slice;
    const exportSettings = snapshot.export;
    let restoreAction = window.ClaylineStudioState.weaveRestoreAction(current, snapshot, {
      hasFile: Boolean(S.file),
      hasSlice: Boolean(S.slice),
    });
    // Another model came back with this step: it is placed afresh, whatever
    // its numbers say.
    if ((modelChanged || supportedRestore) && S.file) restoreAction = "mesh";
    cancelSupportPick();
    S.supports = supportSettings(snapshot.support_settings);
    S.supportPlacementId = "";
    S.supportedRestore = supportedRestore;
    syncSupportSettings({ force: true });

    ensureRestoreProfileOption(slice.profile);
    setControlValue("#weaveProfile", slice.profile);
    S.firstLayerFollows = slice.first_layer_follows !== false;
    S.sampleSpacingAuto = slice.sample_spacing_auto !== false;
    S.layerHeightFollows = slice.layer_height_follows_nozzle !== false;
    S.beadWidthFollows = slice.bead_width_follows_nozzle !== false;
    S.wavelengthFollows = slice.wavelength_follows_nozzle !== false;
    rebuildNozzleOptions();

    setControlValue("#weaveUpAxis", placement.up_axis);
    setControlValue("#weaveScale", placement.scale);
    setControlValue("#weaveFitHeight", placement.fit_height);
    // Projects saved before Width/Depth/Height × existed carry no keys:
    // they open unstretched rather than keeping whatever was typed last.
    setControlValue("#weaveScaleX", placement.scale_x ?? 1);
    setControlValue("#weaveScaleY", placement.scale_y ?? 1);
    setControlValue("#weaveScaleZ", placement.scale_z ?? 1);
    setControlValue("#weaveOffsetX", placement.offset_x);
    setControlValue("#weaveOffsetY", placement.offset_y);
    setControlValue("#weaveRotate", placement.rotation_deg);
    setControlValue("#weaveRotateX", placement.rotation_x_deg);
    setControlValue("#weaveRotateY", placement.rotation_y_deg);
    setControlValue("#weaveNozzle", slice.nozzle);
    setControlValue("#weaveLayerHeight", slice.layer_height);
    setControlValue("#weaveFirstLayer", slice.first_layer_height);
    setControlValue("#weaveSampleSpacing", slice.sample_spacing);
    setControlValue("#weaveBeadWidth", slice.bead_width);
    setControlValue("#weaveRangeFrom", slice.range_from);
    setControlValue("#weaveRangeTo", slice.range_to);
    // A snapshot written before this key existed is a job whose last layer the
    // artist owns: treat it as typed, so restoring it never asks for rim work
    // nobody chose.
    const autoIslandStop = slice.range_auto_island_stop === true;
    S.rangeAutoIslandStop = autoIslandStop;
    // A project 0.5.1 saved has no word on declining. A range it saved switched
    // off, with no automatic stop and a known layer count, was the whole form
    // by the artist's choice: that is a declined stop, or every re-slice would
    // propose it again and switch the range back on.
    S.islandStopDeclined = "island_stop_declined" in slice
      ? slice.island_stop_declined === true
      : slice.range_enabled === false && !autoIslandStop && Number.isInteger(slice.range_total);
    S.topLayer = slice.top_layer === "below" ? "below" : "nearest";
    setHollows(slice.hollows);
    if (S.slice && Number.isInteger(S.rangeTotal)) {
      S.pendingRange = null;
      $("#weaveRangeEnabled").disabled = false;
      $("#weaveRangeEnabled").checked = Boolean(slice.range_enabled);
    } else {
      // The two numbers are parked whether or not the range was switched on,
      // because they are part of the saved job either way: dropping them made
      // the re-slice write 1 and the layer count over what the artist typed,
      // so opening a saved project and saving it again changed it.
      S.pendingRange = {
        from: slice.range_from,
        to: slice.range_to,
        total: slice.range_total,
        enabled: Boolean(slice.range_enabled),
        autoIslandStop,
      };
      $("#weaveRangeEnabled").checked = false;
      $("#weaveRangeEnabled").disabled = true;
    }

    applyCanonicalPattern(snapshot.pattern_json);
    armFlowColorForCurrentPattern();
    // The mode snapshot is authoritative even for old canonical patterns
    // whose settings did not yet carry this follow flag.
    S.wavelengthFollows = slice.wavelength_follows_nozzle !== false;
    setControlValue("#weaveFlow", exportSettings.flow_multiplier);
    $("#weaveStartCharge").value = Number.isFinite(exportSettings.start_charge_e)
      ? String(exportSettings.start_charge_e)
      : "";
    setLeadIn(exportSettings.lead_in);
    $("#weaveKeepFlowing").checked = exportSettings.keep_clay_flowing !== false;
    insideLanded();
    syncControls();
    syncProfileFacts();
    if (settle && land) {
      land(restoreAction);
    } else if (settle && restoreAction === "mesh") {
      beginMetric();
      uploadMesh();
    } else if (settle && restoreAction === "slice") {
      invalidateSlice();
    } else if (settle && restoreAction === "settle") {
      scheduleModulation("settle");
    } else {
      invalidateExact("Settings restored — slice the form when you're ready.");
    }
  }

  function restoreWeaveSettings() {
    // Restart is a clean slate in both rails. In-session snapshots still
    // power undo/redo; they are simply not applied after relaunch.
    S.settingsRestored = true;
    return false;
  }

  // Puts the model a step was made on back on the table. A step from before
  // any model was loaded empties the table again.
  function switchWeaveModel(token) {
    const file = token ? weaveModelShelf?.get(token) : null;
    window.clearTimeout(S.timers.mesh);
    S.timers.mesh = null;
    window.clearTimeout(S.timers.modulate);
    cancelPendingSettle();
    // Aborting does not stop an answer the engine has already sent; only a new
    // sequence number does. Without it a slice that finished just after the
    // model left would land and put the model's rings back on the table.
    Object.keys(S.sequence).forEach((stage) => {
      abortStage(stage);
      S.sequence[stage] += 1;
    });
    S.modelToken = file ? token : null;
    S.file = file || null;
    S.mesh = null;
    S.slice = null;
    S.result = null;
    S.exactResult = null;
    S.sliceFromCache = false;
    // The question about inches was asked when this model first came in.
    S.inchesBannerEvaluated = true;
    $("#weaveInchesBanner").hidden = true;
    syncWeaveProjectControls();
    syncFormFromPrint();
    renderBaseLine();
    if (file) return;
    S.lastMeshPreview = null;
    S.lastDims = null;
    forgetSliceReadouts();
    window.claylineViewport3d?.clearTrace();
    window.claylineViewport3d?.setMesh?.([], []);
    window.claylineScrubber?.detach();
    $("#weaveFileSummary").textContent = "No model loaded";
    $("#weaveModelFacts").textContent = "The model's size and any holes in it show once it loads.";
    $("#weaveModelSize").hidden = true;
    forgetModelPanels();
    invalidateExact("Create or open a form to begin.");
    showWeaveState("empty");
    setStatus("Waiting for mesh");
    idle();
  }

  // Everything on the page that describes the model that left. A later step
  // with a model puts its own back from its mesh and its slice.
  function forgetModelPanels() {
    S.sliceDirty = false;
    S.islandEmergence = null;
    S.rangeAutoIslandStop = false;
    S.settledNoRibs = false;
    S.crownFinish = null;
    S.zBlendHint = null;
    S.zBlendUnavailable = false;
    S.bottomHint = null;
    S.interiorHint = null;
    S.pendingRange = null;
    S.rangeTotal = null;
    S.restoreAwaitingMesh = false;
    S.restoreAwaitingModel = null;
    S.weavesTakenOffSaid = "";
    $("#weaveRangeEnabled").checked = false;
    $("#weaveRangeEnabled").disabled = true;
    setControlValue("#weaveRangeFrom", 1);
    setControlValue("#weaveRangeTo", 1);
    $("#weaveFitButton").disabled = true;
    $("#weavePreviewTitle").textContent = "No form on the bed";
    $("#weaveSliceFacts").replaceChildren(factSpan("Layers —"));
    $("#weavePhysicalReadout").textContent = "Slice the form to see how many waves fit each ring.";
    $("#weaveAmplitudeReadout").textContent = swingReadoutText(null);
    $("#weaveRestoreStatus").textContent = restoreStatusDefault;
    setWeaveProjectStatus("");
    renderCombinedSwing(null);
    renderZBlendReachReadout(null);
    renderWarnings([], false);
    renderPatternVisuals(null);
    syncControls();
    // The panel on the right goes back to its quiet line until the next slice.
    setInspectorRevealed(false);
    syncGcodeButton();
    // The same file can be picked again: a file input fires no change for the
    // file it already holds.
    $("#weaveFileInput").value = "";
  }

  // Takes the model off the bed, as one step. Undo brings it back through the
  // model shelf, placed as it was; the engine's own copy is left alone for that.
  function removeWeaveModel() {
    if (!S.file) return;
    // Whatever was waiting to be recorded is its own step.
    window.claylineHistoryControls?.commitField?.();
    commitPendingWeaveEdit();
    bumpFormGeneration();
    weaveStateWriter?.suspend(() => {
      switchWeaveModel(null);
      // A wall tile taken off gives the pot's own Inside back (requested
      // 2026-12-08).
      releaseInside();
      syncWallTileBanner();
      // Rotation, nudge and stretch belong to the model that left: the next
      // one must not arrive tilted by its angles. Written straight to the
      // boxes, because their input events would ask for a placement of nothing.
      ["#weaveOffsetX", "#weaveOffsetY", "#weaveRotate", "#weaveRotateX", "#weaveRotateY"]
        .forEach((selector) => setControlValue(selector, 0));
      ["#weaveScaleX", "#weaveScaleY", "#weaveScaleZ"]
        .forEach((selector) => setControlValue(selector, 1));
    });
    commitWeaveStep();
    window.claylineHistoryControls?.sync();
  }

  // How an Undo or Redo brings the slice back. A slice this session already
  // made for the same model, placement and slice numbers comes straight back
  // from the undo cache; one made earlier but no longer cached is sliced again
  // by itself; anything else goes the ordinary way.
  function historyLanding(entry) {
    if (!S.file) return null;
    const key = sliceKeyOf(entry);
    if (S.slice && sliceKeyOf(weaveHistoryEntry()) === key) {
      // The slice on screen is this step's slice too (a nozzle swap with
      // nothing following it keeps it going forward, so it does going back):
      // only the final path is checked again.
      const keep = () => scheduleModulation("settle");
      keep.keepsSlice = true;
      // Whether vase mode can be on depends on the slice and the layers
      // printed. With both the same as now, the answer the last check gave
      // holds for this step too.
      keep.vaseVerdictHolds = printRangeOf(entry) === printRangeOf(weaveHistoryEntry());
      return keep;
    }
    const cached = weaveSliceShelf?.get(key) || null;
    if (cached) return () => landCachedSlice(cached);
    const sameMesh = Boolean(S.mesh) && meshKeyOf(weaveHistoryEntry()) === meshKeyOf(entry);
    const mesh = sameMesh ? null : (weaveMeshShelf?.get(meshKeyOf(entry)) || null);
    // The model, placed for this step: from the cache when this session
    // already placed it so, otherwise sent again.
    const placeModel = () => {
      beginMetric();
      return mesh ? landCachedMesh(mesh) : uploadMesh({ fromHistory: true }).then(() => Boolean(S.mesh));
    };
    if (!weaveSlicedKeys.has(key)) {
      if (!mesh) return null;
      return (action) => {
        if (action === "mesh") placeModel();
        else if (action === "slice") invalidateSlice();
        else invalidateExact("Settings restored — slice the form when you're ready.");
      };
    }
    // Sliced earlier this session but no longer cached: sliced again by itself.
    return (action) => {
      if (action === "mesh") {
        placeModel().then((placed) => { if (placed && S.mesh && !S.slice) runSlice(); });
      } else {
        if (action === "slice") invalidateSlice();
        if (S.mesh) runSlice();
      }
    };
  }

  function applyWeaveHistorySnapshot(entry) {
    if (!entry) return false;
    // A form still being made from a print file belongs to the step being left.
    bumpFormGeneration();
    const snapshot = settingsOfEntry(entry);
    // Undo and Redo land on the weave they changed, except under a slider
    // still held: the rest of that drag belongs to the weave it grabbed.
    S.landingWeave = weaveHistoryGestureActive
      ? S.selectedWeave
      : landingWeaveFor(weaveSettingsSnapshot().pattern_json, snapshot.pattern_json);
    // Nothing still on its way for the step being left may land on this one. A
    // slice runs on: it holds for a step with the same slice numbers, and a landing
    // with other numbers stops it. While the loading view shows, S.busy is still its.
    dropFinalPath();
    if ($("#weaveLoadingState").hidden) idle();
    window.clearTimeout(S.timers.modulate);
    cancelPendingSettle();
    const modelChanged = (entry.model || null) !== (S.modelToken || null);
    // The wall's own Weaves and Images as they stand before a step on
    // another model lands, so a wall tile the step brings back is held
    // against them (requested 2026-12-09).
    const wallBefore = modelChanged ? wallPattern().pattern : null;
    // Which Weaves and Images are on screen before the step lands, so one
    // the step takes off or brings back takes its wall choices and every
    // tile's own settings with it (requested 2026-12-09). Read on one model.
    const termsBefore = modelChanged ? null : termKeys(patternObject());
    // A step on a wall tile holds the tile's Inside: the pot's own are held
    // aside while it shows, and a step on any other model has them back.
    const toTile = Boolean(entry.model) && S.tileModels.has(entry.model);
    if (toTile) holdThePot();
    const potHeld = S.potInside;
    if (modelChanged) switchWeaveModel(entry.model);
    // A step from before any model was loaded leaves the table empty.
    const land = S.file ? historyLanding(entry) : (modelChanged ? () => {} : null);
    // A slice coming back replaces the one on screen, so the print range is
    // parked for it exactly as it is for a project opening.
    if (land && !land.keepsSlice && S.slice && !modelChanged) S.slice = null;
    S.landingFromHistory = true;
    try {
      weaveStateWriter?.suspend(() => {
        applyWeaveSettings(snapshot, { settle: true, modelChanged, land });
        if (modelChanged) holdLandedTile(wallBefore);
      });
    } finally {
      S.landingFromHistory = false;
      S.landingWeave = null;
    }
    if (termsBefore) {
      const shifts = termShifts(termsBefore, termKeys(patternObject()));
      shifts.forEach(({ kind, index, removed, term }) => {
        if (removed) tileTermRemoved(kind, index, term);
        else tileTermRestored(kind, index, term);
      });
      // The tile's choice row shows the choices as they now stand.
      if (shifts.length) syncTileLay();
    }
    if (toTile) {
      S.potInside = potHeld;
      S.insideOwner = "tile";
    }
    syncWallTileBanner();
    restoreTextureChip(entry.texture, snapshot.pattern_json);
    restoreWeaveTextureChips(entry.weave_textures);
    // A step recorded before its slice could say vase mode is on for a form
    // the slice then found cannot take it. Landing it with that same slice
    // takes vase mode off, as the slice did, instead of asking for a final
    // path the form cannot have.
    if (land?.keepsSlice && land.vaseVerdictHolds && dropUnavailableVase()) syncControls();
    // The project line describes the form that is loaded.  An undo or a redo
    // puts a different one there, so the sentence about the project goes with
    // it rather than outliving the work it named.
    setWeaveProjectStatus("");
    forgetWeavesTakenOff();
    window.ClaylineStudioState?.saveMode(
      window.ClaylineStudioState.settingsStorage(window),
      "weave",
      // A step on a wall tile holds the tile's Inside: what is saved is the
      // pot's own (requested 2026-12-08), and the wall's Weaves and Images
      // while a tile's own are in the panels (requested 2026-12-09).
      S.potInside || heldTile() ? storedWeaveSnapshot() : snapshot,
    );
    // What the controls now say is this step, word for word, so the next
    // click that changes nothing finds nothing to record and Redo stays.
    weaveHistory?.amend(() => weaveHistoryEntry());
    window.claylineHistoryControls?.sync();
    return true;
  }

  // The texture chip is presentation, rebuilt from the step that lit it: the
  // pattern bytes are already the step's own, and the chip keeps them exact.
  function restoreTextureChip(slug, patternJson) {
    if (!slug || !S.textures.has(slug)) return;
    try {
      setActiveTexture(slug, JSON.parse(patternJson));
    } catch (_error) {
      setActiveTexture(null);
    }
  }

  function stepWeaveHistory(direction) {
    return window.ClaylineStudioState.stepHistory({
      writer: weaveStateWriter,
      history: weaveHistory,
      direction,
      // A field still holding a typed number, or a held flag nobody released,
      // must not keep the edit out of history: it is recorded first.
      beforeStep: () => {
        const focused = document.activeElement;
        if (!(focused instanceof HTMLInputElement && focused.type === "range")) {
          weaveHistoryGestureActive = false;
        }
      },
      apply: applyWeaveHistorySnapshot,
    });
  }

  function undoWeaveSettings() {
    return stepWeaveHistory("undo");
  }

  function redoWeaveSettings() {
    return stepWeaveHistory("redo");
  }

  // Quiet pre-slice inspector: the "Before you print" panel shows only a
  // placeholder line until the first slice/report exists, then reveals the
  // stat grid, print-variability guidance, warnings block, and Download button —
  // and stays revealed until the model is taken off the bed.
  function setInspectorRevealed(revealed) {
    S.inspectorRevealed = revealed;
    const quiet = $("#weaveInspectorQuiet");
    if (quiet) quiet.hidden = revealed;
    if (!revealed) $("#weaveSupportInspection").hidden = true;
    ["#weaveSafetyCallout", "#weaveReportSummary", "#weaveWarningSection", "#weaveExportActions"]
      .forEach((selector) => {
        const el = $(selector);
        if (el) el.hidden = !revealed;
      });
  }

  function revealInspector() {
    if (!S.inspectorRevealed) setInspectorRevealed(true);
  }

  function setRoughPreviewWorking(working) {
    const stamp = $("#weaveTransientStamp");
    const indicator = $("#weaveTransientWorking");
    if (!stamp || !indicator) return;
    const active = Boolean(working && !stamp.hidden);
    indicator.hidden = !active;
    stamp.setAttribute("aria-busy", String(active));
  }

  function showRoughPreview(visible) {
    const stamp = $("#weaveTransientStamp");
    if (!stamp) return;
    stamp.hidden = !visible;
    if (!visible) setRoughPreviewWorking(false);
  }

  // After a print file Clayline saved brings its settings back with no model
  // loaded, the empty preview names the model it still needs and offers the
  // picker: the line under the Form box alone was easy to miss (Pete,
  // 2026-10-20: "it says you can drop gcode but nothing happens when I do").
  function syncWeaveEmptyState() {
    // While a form is made from the print file, the model it names can still
    // be chosen instead; one it names that was itself made from a print was
    // never on disk, so it is not asked for.
    const making = S.restoreRebuilding;
    const waiting = S.restoreAwaitingModel;
    $("#weaveEmptyShapeMaker").hidden = Boolean(making || waiting);
    $("#weaveEmptyOpenModel").hidden = Boolean(making || waiting);
    syncShapeMaker();
    if (making) {
      $("#weaveEmptyTitle").textContent = `Making the form from ${making.file}…`;
      $("#weaveEmptyText").textContent = making.model
        ? `Every setting is back. If you have ${making.model}, choose it instead.`
        : "Every setting is back.";
      $("#weaveEmptyChooseModelButton").hidden = !making.swap;
      return;
    }
    // A file whose model was never on disk asks for no model by name; the
    // button still opens one written beside the print.
    let title = "Start with a form";
    if (waiting) title = waiting.model ? `Load ${waiting.model}` : "Load a model";
    $("#weaveEmptyTitle").textContent = title;
    $("#weaveEmptyText").textContent = waiting
      ? (waiting.sentence || (waiting.model
        ? `Every setting came back from ${waiting.file}. Load the model it was sliced from to go on with the job.`
        : `Every setting came back from ${waiting.file}. Open the project it was made in, or load a model, to go on with the job.`))
      : "Make your own vessel or open a model you already have.";
    $("#weaveEmptyChooseModelButton").hidden = !waiting;
  }

  function showWeaveState(
    kind,
    message = "",
    failureStatus = null,
    recoveryAction = null,
    technicalLine = null,
  ) {
    $("#weaveEmptyState").hidden = kind !== "empty";
    if (kind === "empty") syncWeaveEmptyState();
    $("#weaveLoadingState").hidden = kind !== "loading";
    $("#weaveErrorState").hidden = kind !== "error";
    $("#weaveActiveState").hidden = kind !== "active";
    if (kind !== "active") {
      setPlacementView(false);
      showRoughPreview(false);
      cancelLayFlat();
      cancelSupportPick();
    }
    syncLayFlatButton();
    syncSettleButton();
    if (kind === "empty" || kind === "error") scheduleBaseLine();
    if (kind === "loading" && message) $("#weaveLoadingLabel").textContent = message;
    if (kind === "error") {
      $("#weaveErrorMessage").textContent = message;
      // The raw internal finding (when the server sent one) rides along in
      // its own small, secondary line — never the headline an artist reads
      // first. See docs/interface-charter.md: engine terms never surface.
      const technical = $("#weaveErrorTechnical");
      if (technical) {
        technical.textContent = technicalLine || "";
        technical.hidden = !technicalLine;
      }
      // A 4xx is a deterministic refusal of these exact inputs (too big,
      // unsupported, doesn't fit) — retrying identically is a dead end, so
      // the button only shows for transient failures (network, 5xx).
      const deterministic = typeof failureStatus === "number"
        && failureStatus >= 400 && failureStatus < 500;
      $("#weaveRetryButton").hidden = deterministic;
      const recoveryButton = $("#weaveErrorRecoveryButton");
      recoveryButton.hidden = !recoveryAction;
      if (recoveryAction) {
        recoveryButton.textContent = recoveryAction.label || "Fix and re-slice";
        recoveryButton.onclick = () => applyErrorRecoveryAction(recoveryAction);
      } else {
        recoveryButton.onclick = null;
      }
      setStatus("Stopped", "error");
    }
  }

  // A refusal caused by a setting (not the mesh itself) must always carry a
  // way out of it — the artist-first pattern shared with the pinch
  // warning's inline "apply" action (Pete 2026-07-22: a restored Vase mode
  // toggle can refuse a fresh mesh before the toggle that could clear it
  // ever renders, since the pattern rail only reveals after a slice
  // succeeds). This clears the offending setting, persists that, and
  // re-runs whichever step was refused.
  function applyErrorRecoveryAction(action) {
    if (action?.kind === "disable_z_blend") {
      $("#weaveZBlend").checked = false;
      applyCapabilities({ capabilities: { z_blend_eligible: true } });
      weaveStateWriter?.flush();
      if (S.slice) runModulation("settle");
      else if (S.mesh) runSlice();
      else if (S.file) uploadMesh();
      return;
    }
    // Layer 3 (no dead ends): the climb check refused this reach even after
    // the repair rebuild tried easing it. One notch down is the same value
    // the #weaveTopFollowSlope slider itself would land on (min 1, step
    // 0.25), moved through the same control the artist would have dragged —
    // so the readout, the pattern preview, and history all agree with what
    // is about to rebuild.
    if (action?.kind === "lower_zblend_reach") {
      const nextReach = action.top_follow_slope_multiplier;
      if (typeof nextReach === "number" && Number.isFinite(nextReach)) {
        setControlValue("#weaveTopFollowSlope", nextReach);
      }
      syncControls();
      weaveStateWriter?.flush();
      if (S.slice) runModulation("settle");
      else if (S.mesh) runSlice();
      else if (S.file) uploadMesh();
      return;
    }
  }

  function setStatus(text, kind = "") {
    window.claylineSurfaceEditor?.notify?.();
    const chip = $("#weaveResponseState");
    chip.textContent = text;
    chip.classList.toggle("is-transient", kind === "transient");
    chip.classList.toggle("is-exact", kind === "exact");
    chip.classList.toggle("is-error", kind === "error");
    chip.classList.toggle("is-warning", kind === "warning");
  }

  function endCheckProgress(sequence = null) {
    if (sequence !== null && S.checkProgress?.sequence !== sequence) return;
    window.clearTimeout(S.checkProgress?.timer);
    S.checkProgress = null;
    $("#weaveCheckButton").hidden = true;
  }

  function startCheckProgress(sequence, phase) {
    endCheckProgress();
    const startedAt = performance.now();
    const update = () => {
      if (sequence !== S.sequence.modulate) return;
      const seconds = Math.floor((performance.now() - startedAt) / 1000);
      setStatus(`${phase}…${seconds >= 3 ? ` ${seconds}s` : ""}`, "exact");
      S.checkProgress.timer = window.setTimeout(update, 1000);
    };
    const button = $("#weaveCheckButton");
    button.hidden = false;
    button.textContent = "Stop check";
    S.checkProgress = { sequence, timer: null };
    update();
  }

  function stopCheck() {
    window.clearTimeout(S.timers.modulate);
    cancelPendingSettle();
    abortStage("supportAnalysis");
    S.sequence.supportAnalysis += 1;
    S.supportEstimateKey = null;
    invalidateExact("Check stopped. Your settings are kept. Choose Check again when ready.");
    idle();
    setStatus("Check stopped");
    const status = "Check stopped. Choose Check again to carry on.";
    $("#weaveSupportStatus").textContent = status;
    renderSupportInspection(status, 0, false);
    const button = $("#weaveCheckButton");
    button.hidden = false;
    button.textContent = "Check again";
  }

  function invalidateExact(message = "Something changed — updating the print.") {
    dropFinalPath();
    S.exactResult = null;
    clearSupportResult();
    setExactExportsEnabled(false);
    $("#weaveExportIdentity").textContent = message;
    if (S.activeMode === "weave") window.claylineScrubber?.detach();
    syncSettleButton();
  }

  function setExactExportsEnabled(enabled) {
    $("#weaveDownloadButton").disabled = !enabled;
    const coils = $("#weaveExportCoils");
    if (coils) coils.disabled = !enabled;
  }

  function busy(label) {
    window.claylineSurfaceEditor?.notify?.();
    S.busy = true;
    showWeaveState("loading", label);
    syncSettleButton();
  }

  function idle() {
    S.busy = false;
    syncSettleButton();
    window.claylineSurfaceEditor?.notify?.();
  }

  let meshUploadPromise = null;
  function uploadMesh(options) {
    const pending = uploadMeshNow(options);
    meshUploadPromise = pending;
    return pending.finally(() => {
      if (meshUploadPromise === pending) meshUploadPromise = null;
    });
  }

  async function uploadMeshNow({ fromHistory = S.landingFromHistory } = {}) {
    if (!S.file) return;
    // A direct upload supersedes one still waiting out its debounce, so a fast
    // Undo after a move sends the model once, not twice.
    window.clearTimeout(S.timers.mesh);
    S.timers.mesh = null;
    dropSliceAndPath();
    const { controller, sequence } = newStage("mesh");
    invalidateExact("Mesh placement changed — slice the form again.");
    S.mesh = null;
    S.slice = null;
    S.sliceFromCache = false;
    forgetSliceReadouts();
    renderBaseLine();
    busy("Reading your model…");
    // The step this placement belongs to, read now: the model may be moved
    // again before the engine answers.
    const meshKey = meshKeyOf(weaveHistoryEntry());
    try {
      const response = await fetch(`${API.mesh}?${meshQuery()}`, {
        method: "POST",
        headers: { "Content-Type": "application/octet-stream" },
        body: S.file,
        signal: controller.signal,
      });
      const payload = await jsonResponse(response);
      if (sequence !== S.sequence.mesh) return;
      markJsonReceived();
      if (S.supportedRestore?.source && payload.source_sha256 !== S.supportedRestore.source) {
        showWeaveState("error", "This print file was made with supports from a different form. Load that form to open it for editing.");
        return;
      }
      S.mesh = payload;
      renderMeshFacts(payload, { adopt: !fromHistory });
      noteChosenModel(payload);
      wallTileLanded();
      // Another slicer's print file rebuilt into a form brings its own layer
      // height and a plain pattern: part of loading it, not a step of its own.
      if (!fromHistory && payload.rebuilt_from_print_file) amendRebuiltSettings();
      rememberMesh(meshKey, payload);
      S.sliceDirty = false;
      showWeaveState("active");
      const plot = await renderMeshPreview(payload.preview);
      if (sequence !== S.sequence.mesh) return;
      $("#weaveFitButton").disabled = !plot;
      setStatus("Mesh ready · slice required");
      $("#weaveExportIdentity").textContent = "Mesh ready — choose Slice form when you're set.";
      markRender("mesh");
    } catch (error) {
      if (error.name !== "AbortError" && sequence === S.sequence.mesh) {
        // A wall tile that could not be read never arrived: nothing says it did.
        forgetWallTile();
        showWeaveState("error", error.message, error.status);
      }
    } finally {
      if (sequence === S.sequence.mesh) idle();
    }
  }

  // A lost mesh/slice cache id is machine bookkeeping (a reborn desktop
  // session), never the artist's error — it must never surface as a red
  // "Weave couldn't finish". If we still hold the dropped file, rebuild
  // silently; otherwise fall back to the load-mesh state with settings
  // intact (Pete 2026-07-22: relaunch left a phantom-sliced state that
  // errored on the first edit). Returns true when it handled the error.
  async function recoverFromExpiredSession(error, { reslice = S.sliceFromCache } = {}) {
    const code = error?.code;
    if (code !== "weave_mesh_expired" && code !== "weave_slice_expired") return false;
    if (S.file) {
      S.mesh = null;
      S.slice = null;
      await uploadMesh();
      // A slice the potter asked for, or one an Undo brought back, is made
      // again by itself. Twice at most, so a lost engine never loops.
      expiredRecoveries += 1;
      if (reslice && S.mesh && expiredRecoveries <= 2) await runSlice();
      return true;
    }
    S.mesh = null;
    S.slice = null;
    S.result = null;
    S.exactResult = null;
    showWeaveState("empty");
    setStatus("Load your mesh to pick up where you left off");
    return true;
  }

  // An editor needs rings to show the surface. Let an upload, project restore
  // or cached Undo finish first, since it may supply or request its own slice.
  let editorSliceTimer = null;
  function ensureEditorSlice() {
    if (editorSliceTimer !== null || !S.mesh || S.slice || S.busy) return;
    editorSliceTimer = window.setTimeout(() => {
      editorSliceTimer = null;
      if (S.activeMode !== "weave" || !window.claylineSurfaceEditor?.isOpen?.()
          || !S.mesh || S.slice || S.busy || S.timers.mesh !== null || meshUploadPromise
          || S.restoreAwaitingModel || S.restoreRebuilding || !$("#weaveErrorState").hidden) return;
      beginMetric();
      runSlice();
    }, 0);
  }

  async function runSlice() {
    if (!S.mesh) return;
    abortStage("modulate");
    const { controller, sequence } = newStage("slice");
    invalidateExact("Slice settings changed — slice the form again.");
    S.slice = null;
    S.sliceFromCache = false;
    forgetSliceReadouts();
    busy("Slicing the form into layers…");
    const sliceKey = sliceKeyOf(weaveHistoryEntry());
    try {
      const body = JSON.stringify(slicePayload());
      const payload = await jsonResponse(await fetch(API.slice, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body,
        signal: controller.signal,
      }));
      if (sequence !== S.sequence.slice) return;
      markJsonReceived();
      if (await landSlice(payload, sequence)) {
        expiredRecoveries = 0;
        rememberSlice(sliceKey, payload);
      }
    } catch (error) {
      if (error.name !== "AbortError" && sequence === S.sequence.slice) {
        // The potter asked for this slice, so a model the engine let go of is
        // sent again and sliced, not left waiting on a second click.
        if (!(await recoverFromExpiredSession(error, { reslice: true }))) {
          showWeaveState("error", error.message, error.status);
        }
      }
    } finally {
      finishSlice(sequence);
    }
  }

  function finishSlice(sequence) {
    if (sequence !== S.sequence.slice) return;
    S.controllers.slice = null;
    idle();
  }

  // A slice landing, fresh from the engine or back from the undo cache.
  async function landSlice(payload, sequence, { fromCache = false } = {}) {
    S.slice = payload;
    S.sliceDirty = false;
    renderSliceFacts(payload);
    // Vase mode taken off a form that cannot climb in one coil belongs to the
    // step this slice was made for, like its layer count: never a step of its own.
    amendStudioChange(() => applyCapabilities(payload));
    showWeaveState("active");
    const plot = await renderTrace(payload.centerline);
    if (sequence !== S.sequence.slice) return false;
    $("#weaveFitButton").disabled = !plot;
    // Validate the slice (including undo-cache hits) and show the curves now.
    // The automatic settle below supplies the full spiral and its readouts.
    const patternPreview = await canonicalPatternRequest(patternObject(), { defer_path: true });
    // Asked first: finding this slice gone has already moved the sequence on.
    if (patternPreview.sliceCleared && patternPreview.clearedSequence === sequence) {
      // The engine no longer holds this slice: make it again.
      if (fromCache && S.mesh) runSlice();
      return false;
    }
    if (sequence !== S.sequence.slice) return false;
    S.scope = patternPreview.pattern;
    renderPatternVisuals(patternPreview.pattern);
    setStatus("Sliced · pattern ready");
    $("#weaveExportIdentity").textContent = "Slice ready — checking the final path…";
    revealInspector();
    markRender("slice");
    requestSupportEstimate();
    // Auto-settle (interface charter, 2026-07-20): a slice used to leave
    // the artist staring at a "Build final path" button. The exact pass
    // now runs on its own right after slicing; the status chip row is the
    // only surface for that state. The slice is not a step of its own: what
    // it fills in (the layer count, the island stop) is written into the step
    // it was made for, so it never adds an Undo or cuts off Redo.
    scheduleReleaseSettle({ commit: false });
    amendSliceBookkeeping();
    return true;
  }

  // The undo cache. A mesh the engine placed, and a slice it made, are kept
  // under the step they belong to; the engine keeps its own copies only for a
  // while, so every reuse is checked by the next request that names them.
  function rememberMesh(key, payload) {
    if (!payload || !S.file) return;
    weaveMeshShelf?.put(key, payload);
  }

  function rememberSlice(key, payload) {
    if (!payload || !S.mesh || !S.file) return;
    weaveSliceShelf?.put(key, { mesh: S.mesh, slice: payload });
    weaveSlicedKeys.add(key);
  }

  // Images and Clay flow can reuse a draft while the pattern changes on the
  // same rings. Once those rings are gone, draw the new mesh or contours
  // until its own path arrives. A cached pattern view also holds image fits.
  function forgetSliceReadouts() {
    setPlacementView(false);
    $("#weaveStatWaveLabel").textContent = "Waves";
    S.lastTrace = null;
    S.editorDraft = null;
    S.result = null;
    S.scope = null;
    S.unrolled = null;
    S.imageFits = [];
    renderImageFit();
    drawUnrolled(null);
    syncFlowControls();
    [
      "#weaveStatLayers", "#weaveStatWaves", "#weaveStatStrokes", "#weaveStatTravels",
      "#weaveStatTime", "#weaveStatVolume", "#weaveStatWeight", "#weaveStatStack",
    ].forEach((selector) => {
      const element = $(selector);
      if (element) element.textContent = "—";
    });
    const grid = $("#weaveAuditGrid");
    if (grid) {
      const term = document.createElement("span");
      const definition = document.createElement("strong");
      term.textContent = "Status";
      definition.textContent = "Not sliced yet";
      grid.replaceChildren(term, definition);
    }
    $("#weaveParameterDump")?.replaceChildren();
    if (GPANEL.open) {
      // The panel comes back by itself once there is a file to show again.
      GPANEL.reopen = true;
      closeGcodePanel();
    }
    GPANEL.lines = null;
    GPANEL.resultId = null;
  }

  // An Undo or Redo back to a placement this session already loaded: the
  // engine's placed mesh comes back without sending the model again.
  async function landCachedMesh(payload) {
    dropSliceAndPath();
    window.clearTimeout(S.timers.mesh);
    S.timers.mesh = null;
    const { sequence } = newStage("mesh");
    invalidateExact("Mesh placement changed — slice the form again.");
    S.mesh = payload;
    S.slice = null;
    S.sliceFromCache = false;
    forgetSliceReadouts();
    renderMeshFacts(payload, { adopt: false });
    S.sliceDirty = false;
    showWeaveState("active");
    const plot = await renderMeshPreview(payload.preview);
    if (sequence !== S.sequence.mesh) return false;
    $("#weaveFitButton").disabled = !plot;
    setStatus("Mesh ready · slice required");
    $("#weaveExportIdentity").textContent = "Mesh ready — choose Slice form when you're set.";
    idle();
    return true;
  }

  // An Undo or Redo back to a slice this session already made: the slice and
  // its final path come back without the potter asking. If the engine has let
  // go of them, the next request says so and Clayline slices again by itself.
  async function landCachedSlice(record) {
    if (!(await landCachedMesh(record.mesh))) return;
    const { sequence } = newStage("slice");
    S.sliceFromCache = true;
    try {
      await landSlice(record.slice, sequence, { fromCache: true });
    } catch (error) {
      if (error.name !== "AbortError" && sequence === S.sequence.slice) {
        if (!(await recoverFromExpiredSession(error, { reslice: true }))) {
          showWeaveState("error", error.message, error.status);
        }
      }
    } finally {
      finishSlice(sequence);
    }
  }

  async function refreshTileSource(held, signal) {
    const source = S.tileSources.get(held.token);
    if (!source) return false;
    const request = source.prepare(JSON.parse(held.wall), patternObject(), held.lays);
    if (!request || request.key === source.key) return false;
    const { blob } = await request.draw(signal);
    if (signal.aborted || held !== heldTile() || !source.linked()) return true;
    const [before, after] = await Promise.all([S.file.arrayBuffer(), blob.arrayBuffer()]);
    if (signal.aborted || held !== heldTile() || !source.linked()) return true;
    source.key = request.key;
    if (before.byteLength === after.byteLength) {
      const bytes = new Uint8Array(before);
      if (new Uint8Array(after).every((byte, i) => byte === bytes[i])) return false;
    }
    // Keep the document and Undo identity. The old placed mesh and slice
    // are valid only for the previous depth of this particular tile.
    S.file = new File([blob], S.file.name, { type: S.file.type });
    weaveModelShelf.put(held.token, S.file);
    weaveMeshShelf?.drop((_value, key) => JSON.parse(key).model === held.token);
    weaveSliceShelf?.drop((_value, key) => JSON.parse(JSON.parse(key).mesh).model === held.token);
    await uploadMesh({ fromHistory: true });
    if (held === heldTile() && S.mesh) await runSlice();
    return true;
  }

  // Only the surface editor consumes these provisional strokes. In particular
  // they must never replace the inspected path, report, print range or history.
  let sampling = null;
  async function sampleSurface(request, controller, sequence) {
    const pending = { sequence, again: false };
    sampling = pending;
    try {
      const response = await fetch(API.modulate, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...request, quality: "drag", surface_only: true }),
        signal: controller.signal,
      });
      if (!response.ok) return;
      const sample = await response.json();
      if (sequence !== S.sequence.modulate || !sample.trace?.moves?.length) return;
      S.editorDraft = sample.trace;
      window.claylineSurfaceEditor?.notify?.();
    } catch {
      // A cancelled or unavailable draft leaves the exact check in charge.
    } finally {
      if (sampling === pending) sampling = null;
      if (pending.again && sequence === S.sequence.modulate) {
        S.timers.modulate = window.setTimeout(() => runModulation("drag"), 0);
      }
    }
  }

  async function runModulation(quality = "settle") {
    if (wallHasThePattern(true)) return;
    if (!S.slice) return;
    const { controller, sequence } = newStage("modulate");
    const workId = `${S.workClientId}-${sequence}`;
    S.workId = workId;
    S.quality = quality;
    if (quality === "settle") {
      // The exact re-check follows committed edits or a pause. It must NOT tear
      // the live preview down to the loading placeholder — the current trace
      // already shows the geometry, so blanking it on each change read as a
      // full reload every few seconds (Pete 2026-07-23). Keep the preview on
      // screen with a quiet status chip; renderResult swaps in the refined
      // trace in place when the exact pass lands. Only slicing (which
      // genuinely invalidates the geometry) still drops to the placeholder.
      S.busy = true;
      setExactExportsEnabled(false);
      renderSupportResult(null);
      startCheckProgress(sequence, S.supports.enabled ? "Building supports" : "Building the print");
      syncSettleButton();
      // If a rough trace is still on screen, show that its exact replacement
      // is actively being calculated. No rough stamp means the toolbar's
      // Checking… state is already the right indicator.
      setRoughPreviewWorking(true);
    } else {
      setStatus("Rough preview", "transient");
      showRoughPreview(true);
      setRoughPreviewWorking(true);
    }
    try {
      // Let the small mesh estimate land before the full builder competes
      // for the engine. Reuse the request already started by this edit.
      if (quality === "settle" && heldTile() && await refreshTileSource(heldTile(), controller.signal)) return;
      if (quality === "settle") await requestSupportEstimate();
      if (controller.signal.aborted || sequence !== S.sequence.modulate) return;
      const request = { ...modulationPayload(quality), work_id: workId };
      // A hollow form's floor can take much longer than the decorated shell.
      // Show the shell first while keeping the exact request intact.
      const settings = request.pattern.settings;
      if (window.claylineSurfaceEditor?.needsSamples?.() &&
          (quality === "drag" || (settings.bottom_layers > 0 && !settings.stack_pieces
            && (!settings.interior || settings.interior === "hollow")))) {
        await sampleSurface(request, controller, sequence);
        if (quality === "drag" || sequence !== S.sequence.modulate || controller.signal.aborted) return;
      }
      const body = JSON.stringify(request);
      const payload = await jsonResponse(await fetch(API.modulate, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body,
        signal: controller.signal,
      }));
      if (sequence !== S.sequence.modulate) return;
      markJsonReceived();
      S.editorDraft = null;
      S.result = payload;
      if (quality === "settle") S.exactResult = payload;
      await renderResult(payload, quality, { sequence });
      if (sequence !== S.sequence.modulate) return;
      markRender(quality);
      if (quality === "settle" && payload.finalizing === true) {
        await finalizeExact(payload, controller, sequence, workId);
      }
    } catch (error) {
      if (error.name !== "AbortError" && sequence === S.sequence.modulate) {
        if (error.code === "weave_work_cancelled") { stopCheck(); return; }
        if (!(await recoverFromExpiredSession(error))) {
          recordInteriorRefusal(error);
          // The engine's own finding is for the console only; the potter
          // reads the one plain sentence above it.
          const technical = error.data?.technical?.message || null;
          if (technical) console.error(technical);
          showWeaveState(
            "error",
            error.message,
            error.status,
            error.data?.recovery_action || null,
            null,
          );
        }
      }
    } finally {
      if (sequence === S.sequence.modulate) {
        // An aborted, superseded request must not clear the indicator owned
        // by the newer request.
        setRoughPreviewWorking(false);
        endCheckProgress(sequence);
        S.controllers.modulate = null;
        S.workId = null;
        if (quality === "settle") idle();
      }
    }
  }

  // weave_workflow refuses a filled interior on a range that does not start at
  // source layer 1, and prefixes weave_range's own sentence with this phrase.
  const INTERIOR_REFUSAL_PREFIX = "The interior cannot be filled: ";

  // The gray-out has to work in BOTH orders. Choose a filled interior first
  // and then lift the print range, and the refusal is raised before app.py
  // ever reaches the quality branch that carries capabilities — so the
  // capabilities payload never arrives, S.interiorHint stays null, the radios
  // never gray, and the artist gets the same refusal on every keystroke with
  // nothing telling them why. The refusal itself carries the sentence, so it
  // feeds the same state the capabilities payload feeds; there is no second
  // mechanism, and the next successful modulate overwrites it from the
  // backend's own verdict in applyCapabilities.
  function recordInteriorRefusal(error) {
    const message = String(error?.message || "");
    if (!message.startsWith(INTERIOR_REFUSAL_PREFIX)) return;
    S.interiorHint = message.slice(INTERIOR_REFUSAL_PREFIX.length);
    syncControls();
  }

  async function finalizeExact(preparedPayload, controller, sequence, workId) {
    if (controller.signal.aborted || sequence !== S.sequence.modulate) return;
    if (!preparedPayload?.prepared_id) {
      throw new Error("The print file check didn't finish. Try again.");
    }
    startCheckProgress(sequence, "Checking the print file");
    $("#weaveExportIdentity").textContent = "Checking the print file. Download unlocks when it passes.";
    const payload = await jsonResponse(await fetch(API.finalize, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prepared_id: preparedPayload.prepared_id,
        work_id: workId,
      }),
      signal: controller.signal,
    }));
    if (sequence !== S.sequence.modulate) return;
    // Preserve the already-rendered exact trace and canonical pattern.  The
    // finalize response only adds artifacts produced from those same cached
    // immutable objects; it never sends or renders another geometry copy.
    const finalized = { ...preparedPayload, ...payload, geometry_timing_ms: preparedPayload.timing_ms };
    S.result = finalized;
    S.exactResult = finalized;
    if (payload.geometry_repaired === true) {
      // The final check eased the Z-blend and rebuilt the path instead of
      // refusing the job. What is on screen has to become the path that
      // downloads, so the replacement trace is drawn before anything else.
      await renderResult(finalized, "settle", { sequence });
      if (sequence !== S.sequence.modulate) return;
    } else {
      renderWarnings(pathWarnings(finalized), true, finalized.support_analysis, finalized.support_error);
      renderReport(finalized.report, finalized);
    }
    const exportable = finalized.exportable === true && Boolean(finalized.result_id);
    if (exportable) S.supportedRestore = null;
    setExactExportsEnabled(exportable);
    $("#weaveExportIdentity").textContent = exportable
      ? exportReadyText(finalized.gcode_sha256, finalized)
      : (finalized.support_error
        ? "Supports could not be built with these settings. Change one and they build again."
        : "The print file didn't pass its check, so there is nothing to download yet. See the warnings below.");
    if (exportable) setFinalPathStatus(finalized);
    else setStatus(finalized.support_error ? "Supports could not be built" : "Check stopped", "error");
    syncGcodeButton();
    if ((GPANEL.open || GPANEL.reopen) && exportable && GPANEL.resultId !== finalized.result_id) {
      GPANEL.reopen = false;
      openGcodePanel();
    }
    if (exportable && S.activeMode === "weave") attachWeaveScrubber();
    renderSupportResult(finalized);
  }

  // A job reopened from a 0.5.1 print file keeps that file's top, the layers
  // under it only, while it is still that job. Once the artist changes how the
  // form is placed or sliced it is a new slice, and a new slice gets the top
  // layer every job gets. Called from the artist's own edits only, never from
  // a restore, which sets the rule it brings.
  function releaseOldTopRule() {
    S.topLayer = "nearest";
  }

  // The one place the hollows rule is set, so the switch always shows what the
  // next slice will do. Anything but "ignore" (an older save has no word on it)
  // is the rule every job has always had.
  function setHollows(value) {
    S.hollows = value === "ignore" ? "ignore" : "keep";
    const control = $("#weaveIgnoreHollows");
    if (control) control.checked = S.hollows === "ignore";
  }

  function scheduleMesh() {
    S.supportedRestore = null;
    releaseOldTopRule();
    window.clearTimeout(S.timers.mesh);
    if (S.file) S.timers.mesh = window.setTimeout(uploadMesh, 120);
    // On the first placement edit the previous path is no longer a view
    // we can return to, even during the short wait for the new mesh.
    if (S.placing) invalidateSlice();
    else invalidateExact();
    weaveStateWriter?.schedule();
  }

  function invalidateSlice() {
    S.supportedRestore = null;
    dropSliceAndPath();
    S.slice = null;
    // Reveal the placed mesh, still live underneath.
    window.claylineViewport3d?.clearTrace();
    showRoughPreview(false);
    S.sliceDirty = Boolean(S.mesh);
    S.sliceFromCache = false;
    forgetSliceReadouts();
    invalidateExact("Slice settings changed — choose Slice form to slice again.");
    if (S.mesh) {
      // What was just stopped no longer ends itself, so its view and its greyed
      // buttons end here. A model still being read has no S.mesh yet and keeps both.
      if (!$("#weaveLoadingState").hidden) showWeaveState("active");
      idle();
      setStatus("Slice required");
    }
    syncSettleButton();
    weaveStateWriter?.schedule();
    resayWallTile();
  }

  function scheduleModulation(quality) {
    S.supportedRestore = null;
    resayWallTile();
    // Coalesce pointer motion into a single trailing sample. Cancelling the
    // in-flight sample on every input would starve Images during a drag.
    const editor = window.claylineSurfaceEditor;
    const live = quality === "drag" && S.activeMode === "weave" && editor?.isOpen?.();
    if (live && S.quality === "drag" && sampling?.sequence === S.sequence.modulate) {
      sampling.again = true;
      scheduleDebouncedSettle();
      return;
    }
    invalidateExact();
    // A drag is passed on as it moves; the wall waits for a pause before it redraws.
    if (wallHasThePattern(quality !== "drag")) return;
    requestSupportEstimate();
    window.clearTimeout(S.timers.modulate);
    if (quality === "settle") {
      // The editors send committed values on release or when a box is left.
      // The main panel also sends keystrokes, so group those into one check.
      if (editor?.isOpen?.()) {
        scheduleReleaseSettle({ commit: false });
        weaveStateWriter?.schedule();
      } else scheduleDebouncedSettle(160);
      return;
    }
    // Every rough preview is followed by the exact check — even if the field
    // never blurs (no change event). The debounce keeps re-arming while the
    // artist is still moving, so it fires once, after the last touch.
    scheduleDebouncedSettle();
    if (!S.slice) return;
    if (live) {
      // Weaves can redraw directly from the current contours.
      if (editor.needsSamples?.()) S.timers.modulate = window.setTimeout(() => runModulation("drag"), 0);
      return;
    }
    S.timers.modulate = window.setTimeout(() => runModulation(quality), quality === "drag" ? 55 : 0);
  }

  function scheduleReleaseSettle({ commit = true } = {}) {
    // Cancel the delayed 55 ms rough request before starting the exact pass.
    // Otherwise a very quick release can start settle now, then let the stale
    // rough callback begin later and abort the exact request through newStage.
    window.clearTimeout(S.timers.modulate);
    S.timers.modulate = null;
    cancelPendingSettle();
    if (wallHasThePattern(true)) {
      if (commit) weaveStateWriter?.flush();
      return;
    }
    // Pointer release is already the debounce boundary.  Starting the exact
    // settle immediately preserves the W9.3 budget for real work instead of
    // spending 180 ms of it waiting after the artist has stopped dragging.
    if (S.slice) queueSettle(0);
    if (commit) weaveStateWriter?.flush();
  }

  // A queued exact check still counts as work when the studio is polled
  // between the slice landing and the next turn of the event loop.
  function cancelPendingSettle() {
    window.clearTimeout(S.timers.settle);
    S.timers.settle = null;
  }

  function queueSettle(delay) {
    S.timers.settle = window.setTimeout(() => {
      S.timers.settle = null;
      return runModulation("settle");
    }, delay);
  }

  function scheduleDebouncedSettle(delay = 600) {
    if (wallHasThePattern(true)) return;
    cancelPendingSettle();
    // A drag without a release still gets an exact check after a pause.
    if (S.slice) queueSettle(delay);
    weaveStateWriter?.schedule();
  }

  function renderModelSize(width, depth, height) {
    const line = $("#weaveModelSize");
    if (![width, depth, height].every(Number.isFinite)) {
      line.hidden = true;
      return;
    }
    line.hidden = false;
    S.lastDims = { width, depth, height };
    const units = window.claylineUnits;
    $("#weaveSizeText").textContent =
      `${units.fmtBare(width, 0)} × ${units.fmtBare(depth, 0)} ×`;
    // Rounded as the preview title rounds it, or a laid-flat form's 80.0000036
    // clips in the box. Only the potter's own typing is read back from here, and
    // S.lastDims keeps the full height.
    $("#weaveHeightEdit").value = String(Number(units.fmtBare(height, 1)));
    $("#weaveHeightUnit").textContent = units.label();
  }

  // STL and OBJ carry no units. A form barely an inch tall is almost always
  // an inch-modeled file, not a thimble. Ask once, right when mesh
  // inspection completes on a freshly loaded file, then never again for
  // that same file (W1.2 — offer the visible Scale fill, never a silent
  // rescale). S.inchesBannerEvaluated is reset only in setMeshFile.
  function maybeOfferInchesBanner(width, depth, height) {
    const banner = $("#weaveInchesBanner");
    if (!banner || S.inchesBannerEvaluated) return;
    S.inchesBannerEvaluated = true;
    if (![width, depth, height].every(Number.isFinite)) return;
    const scale = numberValue("#weaveScale", 1);
    const fit = numberValue("#weaveFitHeight");
    const maxDimension = Math.max(width, depth, height);
    const unstretched = ["#weaveScaleX", "#weaveScaleY", "#weaveScaleZ"].every((selector) => stretchValue(selector) === 1);
    const suspicious = maxDimension > 0 && maxDimension < 30 && scale === 1 && unstretched && (fit === null || fit <= 0);
    if (!suspicious) return;
    const units = window.claylineUnits;
    $("#weaveInchesBannerText").textContent =
      `Only ${units.fmt(height, 1)} tall — was this modeled in inches?`;
    $("#weaveInchesBannerApplyValue").textContent = units.fmt(height * 25.4, 0);
    banner.hidden = false;
  }

  // The mesh-loaded preview title carries the placed size (e.g. "227 × 228
  // × 127.0 mm"); reused so the header re-renders through the current
  // display unit on every mm/in toggle, not just at load time.
  function renderMeshPreviewTitle() {
    if (!S.mesh || S.slice) return;
    const units = window.claylineUnits;
    const dims = S.lastDims;
    const dimsLabel = dims && [dims.width, dims.depth, dims.height].every(Number.isFinite)
      ? ` · ${units.fmtBare(dims.width, 0)} × ${units.fmtBare(dims.depth, 0)} × ${units.fmt(dims.height, 1)}`
      : "";
    $("#weavePreviewTitle").textContent = `${S.mesh.filename || S.file?.name || "Mesh"}${dimsLabel} · mesh loaded`;
  }

  // A form rebuilt from another slicer's print file: its layer height and
  // first layer are the file's own, the pattern starts plain because the
  // file's texture is already in the surface, and every guess is said.
  function applyRebuiltPrintFile(rebuilt) {
    if (!rebuilt) return null;
    // The file's texture is already in the surface: Weave 1 is chosen and
    // Weaves 2 and 3 go before the pattern is set plain.
    dropExtraWeaves();
    syncWeaveStrip();
    const layer = Number(rebuilt.layer_height_mm);
    if (Number.isFinite(layer) && layer > 0) {
      setControlValue("#weaveLayerHeight", layer);
      setControlValue("#weaveFirstLayer", layer);
      S.layerHeightFollows = false;
      S.firstLayerFollows = false;
    }
    setControlValue("#weaveAmplitude", 0);
    const facts = [
      `rebuilt from ${rebuilt.source_name}`,
      `${rebuilt.layer_count} layers at ${layer.toFixed(2)} mm`,
      Number.isFinite(Number(rebuilt.bead_width_mm))
        ? `its flow suggests ${Number(rebuilt.bead_width_mm).toFixed(1)} mm coils`
        : null,
      "pattern off",
    ].filter(Boolean).join(" · ");
    const notes = Array.isArray(rebuilt.notes) ? rebuilt.notes.join(" ") : "";
    setWeaveProjectStatus(
      `Made a form from ${rebuilt.source_name}: ${rebuilt.layer_count} layers of ${layer.toFixed(2)} mm. The pattern is off because the print file already has its own texture. ${notes}`.trim(),
    );
    return facts;
  }

  function renderMeshFacts(payload, { adopt = true } = {}) {
    const honesty = payload.honesty || {};
    const bounds = payload.bounds_mm || {};
    const height = Number(bounds.max_z) - Number(bounds.min_z);
    const width = Number(bounds.max_x) - Number(bounds.min_x);
    const depth = Number(bounds.max_y) - Number(bounds.min_y);
    renderModelSize(width, depth, height);
    const madeHere = window.claylineShapeMaker?.owns(S.file);
    if (!madeHere) maybeOfferInchesBanner(width, depth, height);
    $("#weaveFileSummary").textContent = payload.filename || S.file?.name || "Mesh loaded";
    $("#weaveModelFacts").textContent = [
      // A model coming back for an Undo or Redo keeps the step's own numbers.
      adopt ? applyRebuiltPrintFile(payload.rebuilt_from_print_file) : null,
      Number.isFinite(height) && !madeHere ? `${height.toFixed(1)} mm tall` : null,
      honesty.watertight ? null : "has holes in the surface",
      madeHere
        ? "Edit the original form in Shape Maker. Your Weaves and Images stay in place."
        : honesty.assumed_units ? `assumed ${honesty.assumed_units}` : null,
    ].filter(Boolean).join(" · ");
    renderWarnings(payload.warnings || [], false);
    renderMeshPreviewTitle();
  }

  function renderSliceFacts(payload) {
    const stats = payload.stats || {};
    const facts = stats.slice || {};
    $("#weaveSliceFacts").replaceChildren(
      factSpan(`Layers ${facts.layer_count ?? "—"}`),
    );
    $("#weaveStatLayers").textContent = String(facts.layer_count ?? "—");
    $("#weavePreviewTitle").textContent = `${S.file?.name || "Mesh"} · ${facts.layer_count ?? "—"} sliced layers`;
    S.islandEmergence = payload.island_emergence || null;
    // A new slice is a new job until the engine says otherwise: an all-skin
    // verdict from the last one is not this one's.
    S.settledNoRibs = false;
    S.pendingRange = rereadParkedRange(S.pendingRange, payload);
    // A parked range is a saved job landing again.  Whether its last layer was
    // the studio's proposal or the artist's own choice was saved with it, so it
    // survives this slice instead of being read back off the server.
    S.rangeAutoIslandStop = typeof S.pendingRange?.autoIslandStop === "boolean"
      ? S.pendingRange.autoIslandStop
      : Boolean(S.islandEmergence?.default_applied);
    S.crownFinish = null;
    applyPrintRange(payload.print_range || {
      from: 1,
      to: Number(facts.layer_count),
      total: Number(facts.layer_count),
    });
    renderWarnings(stats.warning_details || [], false);
  }

  // A parked range that the studio worked out, rather than layers the artist
  // picked, was a reading of the slice it was saved against: the automatic
  // island stop, or the whole form as it then was. It is read again against
  // this slice. The stop holds only where this slice proposes the same stop
  // over the same layer count, and the whole form holds where no stop is
  // proposed, stretched to this slice's count; otherwise the job follows this
  // slice. A project 0.5.1 saved at "1-2 of 19, automatic" over a two-layer
  // skirt the studio now prints through comes back as the whole form.
  function rereadParkedRange(parked, payload) {
    if (!parked) return parked;
    // Parked from a step that was never sliced and never switched on: its two
    // numbers are only the empty boxes of an unsliced form, not a choice, so an
    // Undo back to it and a slice after must not show "to layer 1".
    if (!Number.isInteger(parked.total) && parked.enabled !== true) return null;
    const total = Number(payload.print_range?.total);
    const emergence = payload.island_emergence;
    const proposedStop = emergence?.default_applied ? emergence.default_stop_to_layer : null;
    const sameCount = total === parked.total;
    if (parked.autoIslandStop === true) {
      return sameCount && proposedStop !== null && Math.trunc(Number(parked.to)) === proposedStop
        ? parked
        : null;
    }
    if (parkedRangeIsWholeForm(parked)) {
      if (proposedStop !== null) return null;
      return sameCount || !Number.isInteger(total) ? parked : { ...parked, to: total, total };
    }
    return parked;
  }

  function applyPrintRange(printRange) {
    const total = Number(printRange?.total);
    if (!Number.isInteger(total) || total < 1) return;
    S.rangeTotal = total;
    const requested = S.pendingRange;
    const from = Math.max(1, Math.min(total, Number(requested?.from ?? printRange.from ?? 1)));
    const to = Math.max(from, Math.min(total, Number(requested?.to ?? printRange.to ?? total)));
    setControlValue("#weaveRangeFrom", Math.trunc(from));
    setControlValue("#weaveRangeTo", Math.trunc(to));
    ["#weaveRangeFrom", "#weaveRangeTo"].forEach((selector) => {
      $(selector).max = String(total);
    });
    // A parked range says for itself whether it was switched on; a restored
    // recipe carries no such flag and is a selection by the fact of existing.
    const restoredSelection = Boolean(requested) && requested.enabled !== false;
    $("#weaveRangeEnabled").disabled = false;
    $("#weaveRangeEnabled").checked = requested
      ? restoredSelection
      : from !== 1 || to !== total;
    S.pendingRange = null;
    syncRangeControls(printRange);
  }

  // Three things can take Bottom away, and they are all live at once: the
  // sliced mesh (the backend's hint), a print range that starts above source
  // layer 1, and a filled interior that already owns the base. One function
  // decides, so no later sync can hand Bottom back while another still holds
  // it — say which one it is, in that order.
  function syncBottomAvailability() {
    const interior = interiorValues().interior;
    const interiorOwnsBase = interior === "solid"
      ? DISABLED_REASONS.solidBottom
      : interior === "infill"
        ? DISABLED_REASONS.infillBottom
        : "";
    // Clearing the spinner is the point, not decoration. Disabling it alone
    // left a typed 3 sitting behind a dead control while patternObject still
    // read it, so the engine refused every keystroke with a message whose only
    // named escape — Bottom layers — was the control the artist could no
    // longer touch. A filled interior owns the base, so the number in the box
    // goes to 0 exactly as the request does, and the hint says so.
    if (interiorOwnsBase && Math.trunc(numberValue("#weaveBottomLayers", 0)) !== 0) {
      setControlValue("#weaveBottomLayers", 0);
    }
    const onWall = insideOnWall();
    const reason = interiorOwnsBase
      ? `${interiorOwnsBase} ${DISABLED_REASONS.bottomCleared}`
      : S.bottomHint && !onWall
        ? S.bottomHint
        : !onWall && (rangePayload() || [1])[0] > 1
          ? "Bottom is available only when the print range starts at source layer 1."
          : "";
    setDependencyDisabled(
      "#weaveBottomLayers",
      Boolean(reason),
      reason,
      "#weaveBottomLayersHint",
    );
  }

  function syncRangeControls(serverRange = null) {
    const enabled = $("#weaveRangeEnabled").checked && Number.isInteger(S.rangeTotal);
    syncBottomAvailability();
    $("#weaveRangeFrom").disabled = !enabled;
    $("#weaveRangeTo").disabled = !enabled;
    const selected = rangePayload() || [1, S.rangeTotal];
    if (!Number.isInteger(selected[1])) {
      $("#weaveRangeReadout").textContent = "Slice the form to choose a print range.";
      return;
    }
    if (enabled) {
      setControlValue("#weaveRangeFrom", selected[0]);
      setControlValue("#weaveRangeTo", selected[1]);
    }
    const firstZ = numberValue("#weaveFirstLayer", 1.5);
    const step = numberValue("#weaveLayerHeight", 1.5);
    const sourceFirstZ = firstZ + (selected[0] - 1) * step;
    const sourceLastZ = firstZ + (selected[1] - 1) * step;
    // The engine's own range sentence is written into the print file's
    // header, so it keeps its words there; the screen says the same range
    // in plain words, with the engine's layer count when its range matches.
    const rangeTotal = serverRange?.truth && serverRange.from === selected[0]
      && serverRange.to === selected[1] && Number.isInteger(serverRange.total)
      ? serverRange.total
      : S.rangeTotal;
    let truth = `printing layers ${selected[0]}–${selected[1]} of ${rangeTotal}, starting on the bed`;
    const emergence = S.islandEmergence;
    const crownActive = Boolean(
      S.crownFinish?.applied
      && selected[1] >= S.crownFinish.to_layer
    );
    if (crownActive) {
      truth = S.crownFinish.message;
    } else if (emergence && selected[0] === 1 && selected[1] === emergence.default_stop_to_layer) {
      truth = emergence.message;
    } else if (emergence && selected[1] >= emergence.layer && selected[0] <= emergence.last_layer) {
      const span = emergence.last_layer > emergence.layer
        ? `Layers ${emergence.layer}–${emergence.last_layer} split`
        : `Layer ${emergence.layer} splits`;
      truth = emergence.override_message
        || `${span} into ${emergence.outer_count} separate pieces. This selected range includes them, so the thread will drag between the pieces.`;
    }
    $("#weaveRangeReadout").textContent = `${sourceFirstZ.toFixed(1)}–${sourceLastZ.toFixed(1)} mm of the form · ${truth}`;
  }

  function factSpan(text) {
    const span = document.createElement("span");
    span.textContent = text;
    return span;
  }

  function capabilityHint(payload) {
    const capabilities = payload.capabilities || {};
    return capabilities.z_blend_disabled_hint || capabilities.z_blend_hint || null;
  }

  function applyCapabilities(payload) {
    const capabilities = payload.capabilities || {};
    S.zBlendHint = capabilityHint(payload);
    const zBlend = $("#weaveZBlend");
    const unavailable = capabilities.z_blend_eligible === false || Boolean(S.zBlendHint);
    // Record the backend's verdict; syncControls owns the checkbox and its
    // hint, because a filled interior blocks vase mode too and can change at
    // any time without a fresh capabilities payload.
    S.zBlendUnavailable = unavailable;
    zBlend.disabled = unavailable;
    dropUnavailableVase();
    const bottomHint = capabilities.bottom_disabled_hint;
    // Recorded, not applied here: syncBottomAvailability weighs it against the
    // print range and the interior, and it must survive an interior toggle
    // that arrives long after this slice's capabilities did.
    S.bottomHint = capabilities.bottom_eligible === false && bottomHint ? bottomHint : null;
    // The interior's own gate, read exactly the way Bottom's is. Both come
    // from weave_range's shared print-range rule: fill laid on a range that
    // does not start at source layer 1 would be laid on air. Recorded, not
    // applied here — syncInteriorControls weighs it against vase mode, and it
    // must outlive an interior toggle that arrives long after this slice.
    const interiorHint = capabilities.interior_disabled_hint;
    S.interiorHint = capabilities.interior_eligible === false && interiorHint
      ? interiorHint
      : null;
    syncControls();
  }

  // Vase mode comes off a form the last check said cannot take it. The switch
  // and what is sent agree: a pattern kept exactly as it came back (from a
  // step, a project or a print file) loses its vase mode too, or the switch
  // would show off while the next final path still asked for it.
  function dropUnavailableVase() {
    const zBlend = $("#weaveZBlend");
    if (!S.zBlendUnavailable || !zBlend.checked) return false;
    zBlend.checked = false;
    if (S.texturePreset) {
      const texture = S.textures.get(S.texturePreset);
      const label = texture?.label || S.texturePreset;
      setActiveTexture(null);
      $("#weaveTextureHint").textContent = `${label} was adapted: vase mode is unavailable on this mesh/range, so the fitted preset is no longer active.`;
    }
    if (S.exactPattern?.settings?.z_blend) S.exactPattern.settings.z_blend = false;
    return true;
  }

  function traceFlowRange(trace) {
    const moves = Array.isArray(trace?.moves) ? trace.moves : [];
    // Settled deposits include the printer's automatic first-layer boost.
    // Compare the combined pattern without that boost, including the first
    // layer itself. Drag samples already carry the unboosted pattern.
    const boost = trace?.meta?.transient ? 1 : S.defaults?.first_layer_flow_factor ?? 1;
    // A vase's first climbing turn lays a taper even at constant flow.
    // Each [start, stop, min, max] gives its pattern before that taper.
    const rises = trace?.meta?.vase_rise_flow ?? [];
    let nextRise = 0;
    let min = Infinity;
    let max = -Infinity;
    let patternMin = Infinity;
    let patternMax = -Infinity;
    moves.forEach((move, index) => {
      if (Number(move[3]) !== 1) return;
      const flow = Number(move[8] ?? 1);
      const rise = rises[nextRise];
      if (rise && index >= rise[0]) {
        if (rise[2] < patternMin) patternMin = rise[2];
        if (rise[3] > patternMax) patternMax = rise[3];
        if (index + 1 === rise[1]) nextRise++;
      } else {
        const pattern = move[4] === 0 ? flow / boost : flow;
        if (pattern < patternMin) patternMin = pattern;
        if (pattern > patternMax) patternMax = pattern;
      }
      if (flow < min) min = flow;
      if (flow > max) max = flow;
    });
    // For a varying pattern the legend and colors still describe the exact
    // delivered multipliers. Movement and print data are never rescaled.
    if (!Number.isFinite(min) || max - min < 0.005 || patternMax - patternMin < 0.005) return null;
    return { min, max };
  }

  function flowColorRequested() {
    return S.flowColorUserOverride ?? S.flowColorAutoArmed;
  }

  function armAutomaticFlowColor() {
    // The clay shader can show flow without switching to path inspection.
    if (S.flowColorUserOverride === null) S.flowColorAutoArmed = true;
  }

  function syncFlowControls() {
    const button = $("#weaveFlowColorButton");
    const legend = $("#weaveFlowLegend");
    if (!button || !legend) return;
    const range = traceFlowRange(S.lastTrace);
    const active = flowColorRequested();
    button.disabled = !S.lastTrace;
    button.classList.toggle("is-active", active && !button.disabled);
    button.setAttribute("aria-pressed", String(active && !button.disabled));
    if (range === null) {
      button.title = !S.lastTrace ? "Flow is available after slicing."
        : "The pattern has even flow. Shading appears when the flow varies.";
      legend.hidden = true;
      return;
    }
    button.title = "Show clay flow. Darker clay means less flow, lighter clay means more.";
    legend.innerHTML = `${range.min.toFixed(2)}× <i class="flow-scale"></i> ${range.max.toFixed(2)}×`;
    legend.title = button.title;
    legend.hidden = !active;
  }

  function activeWorkBounds() {
    const profile = S.profiles?.get($("#weaveProfile").value);
    const bounds = profile?.work_bounds;
    if (!bounds) return null;
    const values = [bounds.min_x, bounds.max_x, bounds.min_y, bounds.max_y].map(Number);
    if (!values.every(Number.isFinite)) return null;
    return { minX: values[0], maxX: values[1], minY: values[2], maxY: values[3] };
  }

  // --- Trace payload builders: viewport3d is the only Weave renderer -------
  // Both the sliced-toolpath trace and the pre-slice centerline preview go
  // through window.claylineViewport3d.setTrace(), never a second (plotly)
  // geometry path. The bed itself (surface/grid/rulers) is drawn by
  // viewport3d.setBed() — see bedBoundsForViewport() below — so there is no
  // Weave-side equivalent of the old bedTraces/bedScene helpers to build.

  // kind[i] on the server/scrubber trace: 0=travel, 1=deposit, 2=tail (see
  // scrubber.js's header comment — the canonical documentation of this
  // shape). viewport3d.setTrace's TRACE_KIND is DEPOSIT=0, TAIL=1, TRAVEL=2.
  // This table is the one and only place that remaps between them.
  const SERVER_TO_VIEWPORT_KIND = [2, 0, 1];

  function hexToRgb01(hex) {
    const value = parseInt(hex.slice(1), 16);
    return [((value >> 16) & 255) / 255, ((value >> 8) & 255) / 255, (value & 255) / 255];
  }
  const CLAY_RGB = hexToRgb01("#a94f32");

  // Per-point deposit colors for a normalized trace (see
  // window.claylineNormalizeTraceMoves — the SAME columnar extraction the
  // scrubber's attach() uses; this is the only place Weave reads move
  // columns to color the line, so there is exactly one reading of the
  // server's trace.moves, never two). Sized norm.n + 1 to match
  // buildTracePayload's positions (a leading true-start point plus one
  // entry per move) — this is also the exact shape setTraceColors expects
  // back from the flow-color toggle, so the two call sites share one
  // function instead of two slightly different color passes.
  function supportColorsRequested() {
    return $("#weaveSupportColors")?.checked === true;
  }

  function depositColors(norm, flowRange) {
    const colors = new Float32Array((norm.n + 1) * 3);
    const supportColor = supportColorsRequested();
    for (let i = 0; i < norm.n; i += 1) {
      const o = (i + 1) * 3;
      const rgb = supportColor && norm.SUPPORT?.[i] ? SUPPORT_RGB
        : flowRange && norm.KIND[i] === 1 ? window.claylineFinish.flowColorRgb(norm.FLOW[i], flowRange) : CLAY_RGB;
      colors[o] = rgb[0]; colors[o + 1] = rgb[1]; colors[o + 2] = rgb[2];
    }
    // Point 0 is the true start (no preceding move to classify it by) —
    // mirror the first move's color rather than leaving it black.
    colors[0] = norm.n ? colors[3] : CLAY_RGB[0];
    colors[1] = norm.n ? colors[4] : CLAY_RGB[1];
    colors[2] = norm.n ? colors[5] : CLAY_RGB[2];
    return colors;
  }

  const SUPPORT_RGB = hexToRgb01("#2F6F8F");

  function recolorWeaveTrace() {
    if (!S.lastTrace || !window.claylineViewport3d) return;
    const norm = window.claylineNormalizeTraceMoves(S.lastTrace);
    const flowRange = flowColorRequested() ? traceFlowRange(S.lastTrace) : null;
    window.claylineViewport3d.setTraceColors(depositColors(norm, flowRange));
    window.claylineViewport3d.setInspectionColors?.(Boolean(flowRange), supportColorsRequested());
  }

  // Builds the setTrace() payload for a sliced toolpath (trace.moves).
  function buildTracePayload(trace) {
    const norm = window.claylineNormalizeTraceMoves(trace);
    const positions = new Float32Array((norm.n + 1) * 3);
    const kind = new Uint8Array(norm.n + 1);
    positions[0] = norm.startX; positions[1] = norm.startY; positions[2] = norm.startZ;
    for (let i = 0; i < norm.n; i += 1) {
      const o = (i + 1) * 3;
      positions[o] = norm.X[i]; positions[o + 1] = norm.Y[i]; positions[o + 2] = norm.Z[i];
      kind[i + 1] = SERVER_TO_VIEWPORT_KIND[norm.KIND[i]] ?? 0;
    }
    // Store the tones even when hidden, so the droplet can switch them
    // on without constructing a new mesh or losing the camera position.
    const range = traceFlowRange(trace);
    const flowRange = flowColorRequested() ? range : null;
    const ghostSegments = Array.isArray(trace?.ghost_top?.segments)
      ? trace.ghost_top.segments
      : [];
    const ghostPositions = new Float32Array(ghostSegments.length * 6);
    ghostSegments.forEach((segment, index) => {
      const start = segment?.[0] || [];
      const end = segment?.[1] || [];
      const offset = index * 6;
      ghostPositions[offset] = Number(start[0]);
      ghostPositions[offset + 1] = Number(start[1]);
      ghostPositions[offset + 2] = Number(start[2]);
      ghostPositions[offset + 3] = Number(end[0]);
      ghostPositions[offset + 4] = Number(end[1]);
      ghostPositions[offset + 5] = Number(end[2]);
    });
    return {
      positions,
      kind,
      colors: depositColors(norm, flowRange),
      ghostPositions,
      // Only a path with an intentionally omitted source top gets the Cura-
      // style source-form ghost. Ordinary traces retain their current clean
      // path-only view; the contour line above remains as the stronger edge.
      showSourceMeshGhost: ghostSegments.length > 0,
      beadWidth: Number(trace?.meta?.bead_width),
      layerHeight: Number(trace?.meta?.layer_height),
      inspectionColors: Boolean(flowRange),
      flow: norm.FLOW,
      flowRange: range,
      support: norm.SUPPORT,
      colorSupports: supportColorsRequested(),
      openWork: S.lastLayersOpen === true,
      start: [norm.startX, norm.startY, norm.startZ],
    };
  }

  // Builds the setTrace() payload for the pre-slice centerline preview
  // (rings of [x,y,z] points, no kind/pass columns from the server at all).
  // Treat a new contour as a pen lift. There is no planned motion between
  // these rings yet, even when two islands are on the same layer.
  function buildCenterlinePayload(centerline) {
    const rings = Array.isArray(centerline?.rings) ? centerline.rings : [];
    const flatPoints = [], starts = [];
    rings.forEach((ring) => {
      const points = ring.points;
      if (!points?.length) return;
      starts.push(flatPoints.length);
      points.forEach((point) => flatPoints.push(point));
      if (ring.closed && points[0].some((value, i) => value !== points[points.length - 1][i])) {
        flatPoints.push(points[0]);
      }
    });
    if (!flatPoints.length) return null;
    const count = flatPoints.length;
    const breaks = new Uint8Array(count);
    for (const start of starts) breaks[start] = 1;
    const positions = new Float32Array(count * 3);
    const kind = new Uint8Array(count); // every entry stays 0 = deposit
    const colors = new Float32Array(count * 3);
    flatPoints.forEach((point, index) => {
      const o = index * 3;
      positions[o] = Number(point[0]); positions[o + 1] = Number(point[1]); positions[o + 2] = Number(point[2]);
      colors[o] = CLAY_RGB[0]; colors[o + 1] = CLAY_RGB[1]; colors[o + 2] = CLAY_RGB[2];
    });
    return {
      positions,
      kind,
      colors,
      breaks,
      beadWidth: Number(centerline?.meta?.bead_width),
      layerHeight: Number(centerline?.meta?.layer_height),
      openWork: rings.some((ring) => ring.closed === false),
      start: [positions[0], positions[1], positions[2]],
    };
  }

  // --- Form preview host: one viewport, mesh and trace share it -----------
  // #weaveToolpathHost holds exactly one live surface: viewport3d (three.js)
  // for the whole Weave session. A re-prep is a geometry swap on that one
  // scene/camera (setMesh / setTrace / clearTrace) — never a second pane,
  // never a second renderer, never a second camera.
  function weaveToolpathHost() {
    return $("#weaveToolpathHost");
  }

  function bedBoundsForViewport() {
    // viewport3d wants the same {minX,maxX,minY,maxY} shape activeWorkBounds
    // already produces — no reshaping needed at the call site.
    return activeWorkBounds();
  }

  async function renderMeshPreview(preview) {
    const source = preview || S.lastMeshPreview;
    const vertices = Array.isArray(source?.vertices) ? source.vertices : [];
    const faces = Array.isArray(source?.faces) ? source.faces : [];
    // viewport3d.js computes its own bounds for the gizmo internally; this
    // copy stays for anything else that inspects S.lastMeshPreview.
    S.lastMeshPreview = source
      ? { ...source, bounds: vertices.length ? computeVertexBounds(vertices) : null }
      : null;
    scheduleBaseLine();
    const host = weaveToolpathHost();
    if (!window.THREE || !window.claylineViewport3d) {
      host.replaceChildren();
      const empty = document.createElement("p");
      empty.className = "quiet-empty";
      empty.textContent = "The 3D view couldn't start. Close and reopen Clayline.";
      host.append(empty);
      return null;
    }
    // init() only builds the renderer once per page session and reports it —
    // that's the sole moment this auto-frames; every later call preserves
    // the artist's own orbit/zoom.
    const freshViewport = window.claylineViewport3d.init(host);
    window.claylineViewport3d.clearTrace();
    window.claylineViewport3d.setBed(bedBoundsForViewport(), (mm) => window.claylineUnits.fmtBare(mm, 0));
    host.querySelector(".quiet-empty")?.remove();
    if (!vertices.length || !faces.length) {
      window.claylineViewport3d.setMesh([], []);
      const empty = document.createElement("p");
      empty.className = "quiet-empty";
      empty.textContent = "The form couldn't be drawn. Try loading it again.";
      host.append(empty);
      return null;
    }
    window.claylineViewport3d.setMesh(vertices, faces);
    if (freshViewport) window.claylineViewport3d.resetView();
    return host;
  }

  function computeVertexBounds(vertices) {
    const min = [Infinity, Infinity, Infinity];
    const max = [-Infinity, -Infinity, -Infinity];
    vertices.forEach((point) => {
      for (let axis = 0; axis < 3; axis += 1) {
        const value = Number(point[axis]);
        if (value < min[axis]) min[axis] = value;
        if (value > max[axis]) max[axis] = value;
      }
    });
    return { min, max };
  }

  // --- Viewport interaction wiring: the 3D gizmo drives these rail fields --
  // viewport3d.js owns picking/dragging/the gizmo's own live transform; it
  // only ever hands back raw numbers (mm, degrees, a scale factor). Every
  // commit here writes the existing rail fields and fires their real
  // `input` event — those fields stay the single source of truth, and the
  // resulting re-prep is what actually rebuilds the geometry.

  function signedMm(mm) {
    const value = Number(mm) || 0;
    const text = window.claylineUnits.fmtBare(value, 0);
    return value >= 0 ? `+${text}` : text;
  }

  function clamp(value, lo, hi) {
    return Math.min(hi, Math.max(lo, value));
  }

  function round1(value) {
    return Math.round(value * 10) / 10;
  }

  // A ring writes tenths of a degree, but a form laid flat holds thousandths.
  // Tenths would tilt it again on a plain turn about Z: 0.22 mm across 190 mm.
  function ringRounding() {
    const fine = ["#weaveRotateX", "#weaveRotateY", "#weaveRotate"].some((selector) => {
      const value = numberValue(selector, 0);
      return Math.abs(value - round1(value)) > 1e-9;
    });
    return fine ? (value) => Math.round(value * 1000) / 1000 : round1;
  }

  function rotationMatrixX(deg) {
    const r = (deg * Math.PI) / 180;
    const c = Math.cos(r);
    const s = Math.sin(r);
    return [[1, 0, 0], [0, c, -s], [0, s, c]];
  }

  function rotationMatrixY(deg) {
    const r = (deg * Math.PI) / 180;
    const c = Math.cos(r);
    const s = Math.sin(r);
    return [[c, 0, s], [0, 1, 0], [-s, 0, c]];
  }

  function rotationMatrixZ(deg) {
    const r = (deg * Math.PI) / 180;
    const c = Math.cos(r);
    const s = Math.sin(r);
    return [[c, -s, 0], [s, c, 0], [0, 0, 1]];
  }

  function axisRotationMatrix(axis, deg) {
    if (axis === "x") return rotationMatrixX(deg);
    if (axis === "y") return rotationMatrixY(deg);
    return rotationMatrixZ(deg);
  }

  function matMul3(a, b) {
    const result = [[0, 0, 0], [0, 0, 0], [0, 0, 0]];
    for (let i = 0; i < 3; i += 1) {
      for (let j = 0; j < 3; j += 1) {
        let sum = 0;
        for (let k = 0; k < 3; k += 1) sum += a[i][k] * b[k][j];
        result[i][j] = sum;
      }
    }
    return result;
  }

  // R = Rz(rz) @ Ry(ry) @ Rx(rx) — the exact convention documented on
  // load_mesh_form (src/clayline/mesh.py:38-59) and implemented by
  // _rotation_matrix_zyx (mesh.py:221-230+): extrinsic, fixed-world-axis
  // rotation applied X, then Y, then Z. Built from the three CURRENT field
  // values, so a gizmo ring drag composes on top of whatever placement is
  // already live.
  function currentRotationMatrix() {
    const rx = numberValue("#weaveRotateX", 0);
    const ry = numberValue("#weaveRotateY", 0);
    const rz = numberValue("#weaveRotate", 0);
    return matMul3(rotationMatrixZ(rz), matMul3(rotationMatrixY(ry), rotationMatrixX(rx)));
  }

  // Inverse of the compose above: given R = Rz(rz) @ Ry(ry) @ Rx(rx),
  // recover (rx, ry, rz) in degrees. Standard closed-form ZYX/Tait-Bryan
  // decomposition:
  //   R00=cc*cb  R01=cc*sb*sa-sc*ca  R02=cc*sb*ca+sc*sa
  //   R10=sc*cb  R11=sc*sb*sa+cc*ca  R12=sc*sb*ca-cc*sa
  //   R20=-sb    R21=cb*sa           R22=cb*ca
  // (a=rx, b=ry, c=rz), so ry = asin(-R20), and away from the ry=+-90
  // gimbal edge rx = atan2(R21,R22), rz = atan2(R10,R00). At the edge
  // (cos(ry) ~ 0) rx and rz alias one another; clamp rx to 0 and read rz
  // off R01/R11 with sin(rx)=0, cos(rx)=1 substituted (R01=-sc, R11=cc),
  // i.e. rz = atan2(-R01, R11).
  function decomposeRotationZYX(matrix) {
    const sinRy = clamp(-matrix[2][0], -1, 1);
    const ry = Math.asin(sinRy);
    const cosRy = Math.cos(ry);
    let rx;
    let rz;
    if (Math.abs(cosRy) < 1e-6) {
      rx = 0;
      rz = Math.atan2(-matrix[0][1], matrix[1][1]);
    } else {
      rx = Math.atan2(matrix[2][1], matrix[2][2]);
      rz = Math.atan2(matrix[1][0], matrix[0][0]);
    }
    const toDeg = (rad) => rad * (180 / Math.PI);
    return { rx: toDeg(rx), ry: toDeg(ry), rz: toDeg(rz) };
  }

  function formatGizmoReadout(data) {
    if (!data) return null;
    const units = window.claylineUnits;
    if (data.kind === "move") {
      return `X ${signedMm(data.dxMm)} · Y ${signedMm(data.dyMm)} ${units.label()}`;
    }
    if (data.kind === "rotate") {
      const deg = Math.round(data.deg);
      return `Rotate ${data.axis.toUpperCase()} ${deg >= 0 ? "+" : ""}${deg}°`;
    }
    if (data.kind === "scale") {
      return `×${data.factor.toFixed(2)} · ${units.fmtBare(data.heightMm, 0)} ${units.label()} tall`;
    }
    return null;
  }

  function setGizmoReadout(data) {
    const el = $("#weavePreviewToolReadout");
    if (!el) return;
    const text = formatGizmoReadout(data);
    el.hidden = text === null;
    el.textContent = text || "";
  }

  function commitGizmoMove(dxMm, dyMm) {
    setControlValue("#weaveOffsetX", numberValue("#weaveOffsetX", 0) + dxMm);
    setControlValue("#weaveOffsetY", numberValue("#weaveOffsetY", 0) + dyMm);
    beginMetric();
    $("#weaveOffsetX").dispatchEvent(new Event("input", { bubbles: true }));
    $("#weaveOffsetY").dispatchEvent(new Event("input", { bubbles: true }));
    // A release is the end of the gesture: one move, one step, now.
    commitWeaveStep();
  }

  function commitGizmoRotate(axis, deltaDeg) {
    const current = currentRotationMatrix();
    const delta = axisRotationMatrix(axis, deltaDeg);
    const next = matMul3(delta, current);
    const euler = decomposeRotationZYX(next);
    const round = ringRounding();
    setControlValue("#weaveRotateX", round(euler.rx));
    setControlValue("#weaveRotateY", round(euler.ry));
    setControlValue("#weaveRotate", round(euler.rz));
    beginMetric();
    // Three dispatches share scheduleMesh's own debounce timer slot (each
    // clears the previous), so this is one re-prep round trip, not three.
    $("#weaveRotateX").dispatchEvent(new Event("input", { bubbles: true }));
    $("#weaveRotateY").dispatchEvent(new Event("input", { bubbles: true }));
    $("#weaveRotate").dispatchEvent(new Event("input", { bubbles: true }));
    commitWeaveStep();
  }

  function commitGizmoScale(factor) {
    // Keep a typed target height authoritative. Dropping it and applying
    // the drag ratio directly to the source file would jump in size.
    const fit = numberValue("#weaveFitHeight");
    const field = fit > 0 ? "#weaveFitHeight" : "#weaveScale";
    const value = fit > 0 ? fit : numberValue("#weaveScale", 1) || 1;
    setControlValue(field, Math.max(0.0001, Number((value * factor).toFixed(6))));
    beginMetric();
    $(field).dispatchEvent(new Event("input", { bubbles: true }));
    commitWeaveStep();
  }

  function bindViewportInteraction() {
    window.claylineViewport3d?.setInteractionHandlers({
      onExitPlacement: () => setPlacementView(false),
      rotationPlacement() {
        return {
          stretch: ["#weaveScaleX", "#weaveScaleY", "#weaveScaleZ"].map(stretchValue),
          fitHeight: numberValue("#weaveFitHeight") > 0,
        };
      },
      angleForAxis(axis, delta) {
        if (!delta) return numberValue({ x: "#weaveRotateX", y: "#weaveRotateY", z: "#weaveRotate" }[axis], 0);
        const next = matMul3(axisRotationMatrix(axis, delta), currentRotationMatrix());
        return decomposeRotationZYX(next)["r" + axis];
      },
      onReadout: setGizmoReadout,
      onMoveCommit: commitGizmoMove,
      onRotateCommit: commitGizmoRotate,
      onScaleCommit: commitGizmoScale,
    });
  }

  // Switching views alone leaves the slice, exports, history and scrub
  // position intact. A real edit goes through the same fields as before.
  function setPlacementView(placing) {
    if (placing === S.placing) return;
    if (placing) {
      if (!S.slice || !S.mesh || S.timers.mesh !== null || $("#weaveActiveState").hidden) return;
      cancelLayFlat();
      cancelSupportPick();
    }
    const switched = window.claylineViewport3d?.setPlacementView?.(placing);
    if (placing && !switched) return;
    S.placing = placing;
    $("#weaveWorkspace").classList.toggle("is-placing", placing);
    window.claylineScrubber?.setSuspended?.(placing);
    syncSettleButton();
  }

  // --- Lay flat and Flatten base (docs/plan-mesh-mode-fixes.md, section 3) --
  // The geometry is in lay-flat.js. This writes the existing rotation fields, as
  // a ring does, and the mesh those fields bring back is the proof of it. No
  // project format changes: the fields already save.
  const layFlat = {
    picking: false,
    vertices: null, // the display copy `mesh` was prepared from
    mesh: null,
    region: null, // the area last lit
    verdict: null,
    verdictCoil: null,
    timer: null,
  };

  function layFlatMesh() {
    const preview = S.lastMeshPreview;
    const tools = window.ClaylineLayFlat;
    if (!tools || !preview?.vertices?.length || !preview.faces?.length) {
      layFlat.vertices = null;
      layFlat.mesh = null;
      layFlat.region = null;
      layFlat.verdict = null;
      return null;
    }
    if (layFlat.vertices !== preview.vertices) {
      layFlat.vertices = preview.vertices;
      layFlat.mesh = tools.prepareMesh(preview.vertices, preview.faces);
      layFlat.region = null;
      layFlat.verdict = null;
    }
    return layFlat.mesh;
  }

  function baseVerdict() {
    const mesh = layFlatMesh();
    if (!mesh) return null;
    const coil = numberValue("#weaveBeadWidth") || selectedNozzle();
    if (!layFlat.verdict || layFlat.verdictCoil !== coil) {
      layFlat.verdict = window.ClaylineLayFlat.analyzeBase(mesh, { coilWidth: coil });
      layFlat.verdictCoil = coil;
    }
    return layFlat.verdict;
  }

  function renderBaseLine() {
    window.clearTimeout(layFlat.timer);
    const line = $("#weaveBaseLine");
    if (!line) return;
    const report = S.mesh && !layFlat.picking
      ? window.ClaylineLayFlat?.baseLine(baseVerdict(), (mm) => window.claylineUnits.fmt(mm, 1))
      : null;
    line.hidden = !report;
    $("#weaveBaseText").textContent = report?.text || "";
    $("#weaveFlattenBase").hidden = !report?.flatten;
  }

  // After the mesh has landed, never in its way: at 150k faces this is a tenth of
  // a second.
  function scheduleBaseLine() {
    window.clearTimeout(layFlat.timer);
    layFlat.timer = window.setTimeout(renderBaseLine, 0);
  }

  // The fields lead the mesh on screen by a debounce. The faces being picked from
  // have to be the fields' own.
  async function placedMeshSettled() {
    if (S.timers.mesh !== null) await uploadMesh();
    else if (meshUploadPromise) await meshUploadPromise;
    return Boolean(S.mesh) && Boolean(layFlatMesh());
  }

  function layDown(normal) {
    const tools = window.ClaylineLayFlat;
    const stretch = ["#weaveScaleX", "#weaveScaleY", "#weaveScaleZ"].map(stretchValue);
    const answer = tools.fieldsForFace({
      normal,
      stretch,
      fields: {
        rx: numberValue("#weaveRotateX", 0),
        ry: numberValue("#weaveRotateY", 0),
        rz: numberValue("#weaveRotate", 0),
      },
    });
    if (!answer.turned) return false;
    // A held height rescales the form to it. This one holds the scale instead.
    const fit = numberValue("#weaveFitHeight");
    let heldHeight = null;
    if (fit !== null && fit > 0) {
      const bounds = S.mesh?.bounds_mm || {};
      heldHeight = tools.heldFitHeight(layFlat.mesh, {
        turn: answer.turn,
        stretch,
        placedHeight: Number(bounds.max_z) - Number(bounds.min_z),
      });
      if (heldHeight === null) return false;
    }
    // Whatever was waiting to be recorded is its own step.
    window.claylineHistoryControls?.commitField?.();
    commitPendingWeaveEdit();
    setControlValue("#weaveRotateX", answer.rx);
    setControlValue("#weaveRotateY", answer.ry);
    setControlValue("#weaveRotate", answer.rz);
    if (heldHeight !== null) setControlValue("#weaveFitHeight", heldHeight);
    beginMetric();
    // Three dispatches share scheduleMesh's one timer: one round trip, one step.
    $("#weaveRotateX").dispatchEvent(new Event("input", { bubbles: true }));
    $("#weaveRotateY").dispatchEvent(new Event("input", { bubbles: true }));
    $("#weaveRotate").dispatchEvent(new Event("input", { bubbles: true }));
    commitWeaveStep();
    window.claylineHistoryControls?.sync();
    return true;
  }

  function surfaceRegionAtFace(face) {
    if (layFlat.region?.flags[face]) return layFlat.region;
    const region = window.ClaylineLayFlat.pickRegion(layFlat.mesh, face);
    if (region) layFlat.region = region;
    return region;
  }

  function surfacePickEnded() {
    layFlat.picking = false;
    $("#weaveLayFlat")?.setAttribute("aria-pressed", "false");
    const hint = $("#weaveSurfacePickHint");
    if (hint) hint.hidden = true;
    renderBaseLine();
  }

  function cancelLayFlat() {
    if (!layFlat.picking) return;
    window.claylineViewport3d?.endSurfacePick();
    surfacePickEnded();
  }

  function laySurfaceDown(region) {
    surfacePickEnded();
    // A placement typed while picking: the area chosen is not on the fields' form.
    if (S.timers.mesh !== null || meshUploadPromise || !layFlatMesh()) return;
    layDown(window.ClaylineLayFlat.facingOutward(layFlat.mesh, region.normal, region.point));
  }

  async function toggleLayFlat() {
    if (layFlat.picking) {
      cancelLayFlat();
      return;
    }
    if (!(await placedMeshSettled()) || $("#weaveActiveState").hidden) return;
    setPlacementView(false);
    cancelSupportPick();
    const began = window.claylineViewport3d?.beginSurfacePick({
      regionAt: surfaceRegionAtFace,
      onPick: laySurfaceDown,
      onCancel: surfacePickEnded,
    });
    if (!began) return;
    layFlat.picking = true;
    $("#weaveLayFlat").setAttribute("aria-pressed", "true");
    $("#weaveSurfacePickHint").hidden = false;
    renderBaseLine();
  }

  async function flattenBase() {
    if (!(await placedMeshSettled())) return;
    const verdict = baseVerdict();
    if (verdict?.state === "tilted") layDown(verdict.normal);
    else renderBaseLine();
  }

  function syncLayFlatButton() {
    const button = $("#weaveLayFlat");
    if (!button) return;
    button.hidden = !S.file;
    // Slicing or loading, the view it picks from is not on screen.
    button.disabled = $("#weaveActiveState").hidden;
    // A slice on its way is for the placement it was asked for. After a refusal
    // Flatten base stays a way out.
    $("#weaveFlattenBase").disabled = !$("#weaveLoadingState").hidden;
  }

  // Renders either the sliced-toolpath trace (trace.moves) or the pre-slice
  // centerline preview (trace.rings) through viewport3d.setTrace() — the
  // camera is never touched by this call in either direction (setTrace's
  // own contract). Returns the host element on success, null when there is
  // nothing to draw (falls back to clearTrace() so the placed mesh, always
  // still live underneath, is what the artist sees instead of a blank pane —
  // the old "no display trace" placeholder message did not survive this
  // rewrite; see the change log).
  async function renderTrace(trace) {
    const host = weaveToolpathHost();
    if (!window.claylineViewport3d) return null;
    const hasMoves = Array.isArray(trace?.moves) && trace.moves.length;
    const hasRings = Array.isArray(trace?.rings) && trace.rings.length;
    if (!hasMoves && !hasRings) {
      window.claylineViewport3d.clearTrace();
      return null;
    }
    const payload = hasMoves ? buildTracePayload(trace) : buildCenterlinePayload(trace);
    if (!payload) {
      window.claylineViewport3d.clearTrace();
      return null;
    }
    window.claylineViewport3d.setBed(bedBoundsForViewport(), (mm) => window.claylineUnits.fmtBare(mm, 0));
    window.claylineViewport3d.setTrace(payload);
    return host;
  }

  async function renderResult(payload, quality, { sequence = null } = {}) {
    // Read before applyCapabilities, whose syncControls redraws the Interior
    // controls from it.
    if (quality === "settle") {
      S.settledNoRibs = (payload.warnings || []).some((warning) => (
        (typeof warning.code === "string" ? warning.code : warning.code?.value) === "infill_no_ribs"
      ));
    }
    S.scope = payload.pattern || S.scope;
    // A wall tile's Weaves and Images as they print on it (requested 2026-12-09).
    S.wallLaid = payload.wall_laid || null;
    syncTileNotes();
    renderPatternVisuals(S.scope);
    // This final path's answer on vase mode belongs to the step it was built
    // for. While a print range the potter is still typing differs from that
    // step, the answer is about the new range, so it goes with that edit.
    if (printRangeOf(weaveHistory?.current()) === printRangeOf(weaveHistoryEntry())) {
      amendStudioChange(() => applyCapabilities(payload));
    } else {
      applyCapabilities(payload);
    }
    S.crownFinish = payload.crown_finish || null;
    renderZBlendReachReadout(S.crownFinish);
    adoptServerIslandStop(payload.island_emergence);
    if (S.crownFinish?.applied && S.crownFinish?.automatic && payload.print_range) {
      setControlValue("#weaveRangeFrom", payload.print_range.from);
      setControlValue("#weaveRangeTo", payload.print_range.to);
      $("#weaveRangeEnabled").checked = false;
    }
    if (payload.print_range) syncRangeControls(payload.print_range);
    // The island stop and crown the engine just proposed are the slice's
    // bookkeeping, written into the current step rather than a new one.
    amendSliceBookkeeping();
    showWeaveState("active");
    const displayTrace = payload.trace || payload.centerline;
    if (Array.isArray(displayTrace?.moves)) S.lastTrace = displayTrace;
    const plot = await renderTrace(displayTrace);
    if (sequence !== null && sequence !== S.sequence.modulate) return;
    syncFlowControls();
    showRoughPreview(quality === "drag");
    if (quality === "drag") setStatus("Rough preview", "transient");
    else setFinalPathStatus(payload);
    $("#weaveFitButton").disabled = !plot;
    renderWarnings(pathWarnings(payload), quality === "settle", payload.support_analysis, payload.support_error, payload.finalizing === true);
    renderReport(payload.report, payload);
    if (quality === "settle") {
      const exportable = payload.exportable === true && Boolean(payload.result_id);
      setExactExportsEnabled(exportable);
      syncGcodeButton();
      if ((GPANEL.open || GPANEL.reopen) && exportable && GPANEL.resultId !== payload.result_id) {
        GPANEL.reopen = false;
        openGcodePanel();
      }
      $("#weaveExportIdentity").textContent = payload.finalizing === true
        ? "Checking the print file. Download unlocks when it passes."
        : (exportable
          ? exportReadyText(payload.gcode_sha256, payload)
          : "This result isn't exportable yet — check the warnings below.");
      if (payload.finalizing === true) setStatus("Checking the print file\u2026", "exact");
      else if (payload.support_error) setStatus("Supports could not be built", "error");
      if (S.activeMode === "weave") attachWeaveScrubber();
    } else if (S.activeMode === "weave") {
      window.claylineScrubber?.detach();
    }
    renderSupportResult(quality === "settle" ? payload : null);
  }

  function pathWarnings(payload) {
    const warnings = payload.warnings || [];
    if (!payload.support_analysis) return warnings;
    return warnings.filter((warning) => (warning.code?.value || warning.code) !== "overhang");
  }

  function attachWeaveScrubber() {
    moveScrubber("weave");
    const result = S.exactResult;
    if (!result?.trace || !window.claylineViewport3d) {
      window.claylineScrubber?.detach();
      return;
    }
    window.claylineScrubber?.attach(result, {
      surface: window.claylineViewport3d.getScrubSurface(),
      planHost: null,
      activeView: "toolpath",
      supportColors: supportColorsRequested(),
    });
    if (S.placing) window.claylineScrubber?.setSuspended?.(true);
  }

  function renderPatternVisuals(pattern) {
    if (Array.isArray(pattern?.images)) { S.imageFits = pattern.images; renderImageFit(); }
    if (!pattern || typeof pattern !== "object") {
      drawAllEditors();
      return;
    }
    // The curves and readouts follow the weave on screen; the pattern preview
    // and the inspector's wave count stay the whole wall's and Weave 1's.
    const view = chosenWeaveView(pattern) || {};
    const scope = view.scope || {};
    drawAllEditors(scope);
    const readout = view.readout;
    $("#weavePhysicalReadout").textContent = readout?.label
      || "Slice the form to see how many waves fit each ring.";
    S.lastStretchMeetsAtSeam = readout?.stretch_meets_at_seam === true;
    S.lastLayersOpen = readout?.layers_open === true;
    syncStretchControls();
    $("#weaveAmplitudeReadout").textContent = swingReadoutText(view.amplitude_readout);
    // An open ring or a wall tile can fit a fraction of a wave: one decimal
    // place on screen, and a whole count stays whole.
    const widestWaves = Number(pattern.readout?.widest?.waves ?? NaN);
    // A turned design can have zero net cycles around a ring yet still
    // have very visible ridges. Show the actual control in that frame.
    const angle = pattern.settings?.rotate_design && pattern.settings.rotate_deg;
    const bands = S.activeMode !== "tessellations" && !modelIsWallTile() && pattern.settings?.band_spacing_mm;
    $("#weaveStatWaveLabel").textContent = bands ? "Bands" : angle ? "Rotation" : "Waves";
    $("#weaveStatWaves").textContent = bands ? window.claylineUnits.fmt(bands, 2) : angle ? angle + "°"
      : Number.isFinite(widestWaves) ? String(Math.round(widestWaves * 10) / 10) : "—";
    $("#weaveTwistOutput").textContent = `${Number(view.settings?.twist_cycles_per_layer ?? numberValue("#weaveTwist", 0)).toFixed(2)} cycles · ${Number(view.settings?.twist_degrees_per_layer ?? numberValue("#weaveTwist", 0) * 360).toFixed(0)}°`;
    renderCombinedSwing(pattern);
    S.unrolled = pattern.unrolled || null;
    drawUnrolled(S.unrolled);
  }

  // The studio's swing line keeps the words 0.8.3 sent, numbers and all, so
  // one weave's answer stays byte for byte what it was; the page says the
  // same numbers the potter's way.
  function swingReadoutText(readout) {
    const label = readout?.label;
    if (!label) return "The wave swings the same depth everywhere until these change.";
    const match = /^Local in\/out swing (-?\d+(?:\.\d+)?)\u2013(-?\d+(?:\.\d+)?) mm$/.exec(label);
    if (!match) return label;
    const [, low, high] = match;
    return low === high
      ? `The wave swings ${low} mm everywhere`
      : `The wave swings ${low} to ${high} mm across the form`;
  }

  function formatDuration(seconds) {
    const numeric = Number(seconds);
    if (!Number.isFinite(numeric)) return "—";
    if (numeric < 60) return `${numeric.toFixed(0)} s`;
    return `${Math.floor(numeric / 60)}m ${Math.round(numeric % 60)}s`;
  }

  function renderReport(report, payload) {
    const totals = report?.totals || {};
    const stats = S.slice?.stats?.slice || {};
    $("#weaveStatLayers").textContent = String(totals.layer_count ?? stats.layer_count ?? "—");
    $("#weaveStatStrokes").textContent = String(totals.stroke_count ?? "—");
    $("#weaveStatTravels").textContent = String(totals.travel_count ?? "—");
    $("#weaveStatTime").textContent = formatDuration(totals.estimated_print_time_seconds);
    $("#weaveStatVolume").textContent = Number.isFinite(Number(totals.clay_volume_mm3)) ? `${Number(totals.clay_volume_mm3).toFixed(0)} mm³` : "—";
    $("#weaveStatWeight").textContent = Number.isFinite(Number(totals.wet_weight_g)) ? `${Number(totals.wet_weight_g).toFixed(1)} g` : "—";
    $("#weaveStatStack").textContent = window.claylineUnits.fmt(Number(totals.total_stack_height_mm), 1);
    const grid = $("#weaveAuditGrid");
    grid.replaceChildren();
    const facts = [
      ["Status", payload.finalizing === true
        ? "Checking the print file"
        : (payload.quality === "settle" ? "Final path" : "Rough preview")],
      ["Clay laid", window.claylineUnits.fmt(Number(totals.print_path_mm), 1)],
      ["Travel", window.claylineUnits.fmt(Number(totals.travel_path_mm), 1)],
      ["Printer", S.mesh?.profile_name || $("#weaveProfile").value],
    ];
    facts.forEach(([label, value]) => {
      const term = document.createElement("span");
      const definition = document.createElement("strong");
      term.textContent = label;
      definition.textContent = value;
      grid.append(term, definition);
    });
    const dump = $("#weaveParameterDump");
    dump.replaceChildren();
    const pattern = patternObject();
    Object.entries(pattern.settings).forEach(([key, value]) => {
      const text = settingRowText(key, value);
      if (!text) return;
      const row = document.createElement("div");
      row.textContent = text;
      dump.append(row);
    });
  }

  // The settings list under Job details names each setting the way its
  // control is named on screen, with numbers rounded. A setting with no
  // control of its own, or one that holds a list, is left out.
  const SETTING_WORDS = Object.freeze({
    stretch_mode: { linear: "Linear", log: "Logarithmic", cyclic: "Cyclic" },
    swell_mode: { linear: "Linear", log: "Logarithmic", cyclic: "Cyclic" },
    swell_axis: { up: "Up the layers", round: "Round the layer" },
    twirl_mode: { linear: "Linear", log: "Logarithmic", cyclic: "Cyclic" },
  });
  const SETTING_ROWS = Object.freeze({
    amplitude: ["Amplitude", "length"],
    wavelength: ["Wavelength", "length"],
    twist: ["Twist", "number"],
    rotate_deg: ["Rotate", "degrees"],
    band_spacing_mm: ["Band spacing", "length"],
    wave_sharp: ["Sharpness", "number"],
    wave_lean: ["Wave skew", "percent"],
    stretch_mode: ["Stretch", "word"],
    stretch_ratio: ["Stretch amount", "times"],
    stretch_repeats: ["Stretch repeats", "number"],
    swell_mode: ["Swell", "word"],
    swell_axis: ["Swell runs", "word"],
    swell_amount: ["Swell amount", "number"],
    swell_repeats: ["Swell repeats", "number"],
    twirl_mode: ["Twirl", "word"],
    twirl_amount: ["Twirl amount", "number"],
    twirl_repeats: ["Twirl repeats", "number"],
    extrusion_phase_offset: ["Phase", "number"],
    wave_on: ["Use this weave", "switch"],
    hold_wave_count: ["Keep the same number of waves", "switch"],
    follow_lobes: ["On the lobes", "number"],
    follow_coves: ["In the coves", "number"],
    flow_lobes: ["Flow on lobes", "number"],
    flow_coves: ["Flow in coves", "number"],
    fade_in_layers: ["Fade in", "number"],
    fade_out_layers: ["Fade out", "number"],
    layer_skip_enabled: ["Skip layers", "switch"],
    layer_skip_start: ["Start plain", "number"],
    layer_skip_on: ["Pattern on", "number"],
    layer_skip_off: ["Pattern off", "number"],
    layer_skip_end: ["End plain", "number"],
    z_blend: ["Vase mode", "switch"],
    follow_top_edge: ["Z-blend", "switch"],
    top_follow_slope_multiplier: ["Z-blend reach", "times"],
    level_rim: ["Finish with a level rim", "switch"],
    seam: ["Layer seam", "word"],
    pinned_seam_angle: ["Pinned angle", "degrees"],
    interior: ["Inside", "word"],
    solid_pattern: ["Solid pattern", "word"],
    infill_pattern: ["Infill pattern", "word"],
    infill_spacing_beads: ["Rib spacing", "number"],
    infill_angle_deg: ["Rib angle", "degrees"],
    infill_base_layers: ["Base layers", "number"],
    infill_cap_layers: ["Roof layers", "number"],
    infill_ramp_layers: ["Roof ramp layers", "number"],
    bottom_layers: ["Bottom layers", "number"],
    overlap_fraction: ["Fill overlap", "number"],
    bottom_alternate: ["Alternate bottom direction", "switch"],
    stack_pieces: ["Stack pieces", "switch"],
    nozzle_clearance_mm: ["Nozzle sticks out", "length"],
  });

  function settingRowText(key, value) {
    const row = SETTING_ROWS[key];
    if (!row || value == null || typeof value === "object") return "";
    const [name, kind] = row;
    if (kind === "switch") return `${name} · ${value ? "On" : "Off"}`;
    if (kind === "word") {
      // A choice reads as its control names it: "log" is Logarithmic.
      const word = SETTING_WORDS[key]?.[value] ?? String(value);
      return word ? `${name} · ${word.charAt(0).toUpperCase()}${word.slice(1)}` : "";
    }
    const number = Number(value);
    if (!Number.isFinite(number)) return "";
    if (kind === "length") return `${name} · ${window.claylineUnits.fmt(number, 1)}`;
    if (kind === "percent") return `${name} · ${skewPercent(number)}`;
    if (kind === "degrees") return `${name} · ${Number(number.toFixed(1))}°`;
    if (kind === "times") return `${name} · ${number.toFixed(2)}×`;
    return `${name} · ${Number(number.toFixed(2))}`;
  }

  // Each group of warnings is headed in plain words; the engine's code for
  // it never reaches the screen. A code with no title here reads as a
  // general heading, and each spot's own sentence still says what it is.
  const WARNING_TITLES = Object.freeze({
    open_ring: "Wall not closed",
    thin_ring: "Ring too small to print",
    out_of_bed: "Off the bed",
    overhang: "Leans out too far",
    pinch: "Wall pinches in",
    island_change: "Form splits or joins",
    pieces_apart: "Pieces apart",
    lead_in_ring: "Lead-in ring changed",
    wave_undersampled: "Wave finer than the path can draw",
    wave_finer_than_bead: "Wave finer than the coil",
    top_follow_limit: "Top edge too steep to follow",
    top_follow_experimental: "Z-blend reach is experimental",
    top_follow_eased: "Top edge eased",
    curtain_stops_short: "A curtain stops short",
    start_rebased: "Print starts higher up the form",
    infill_drift: "Ribs shift from layer to layer",
    infill_ramp_bridge: "Roof ramp crosses open air",
    infill_unribbed_island: "Part with no ribs",
    infill_no_ribs: "No ribs: every layer is a skin",
    interior_unfilled_island: "Part printed as wall only",
    interior_unwelded_seam: "Fill can't reach the seam",
    bottom_unwelded_wall: "Bottom doesn't join its wall",
    bottom_on_outline: "Bottom laid on its outline",
    bottom_layer_by_layer: "Bottom laid one layer at a time",
    interior_thread_broken: "The line breaks here",
    wall_over_ribs: "Wall over open ribs",
    extra_weave_clay_held: "Clay held back",
    over_void: "Clay over empty air",
    tight_radius: "Tight bend",
    lap: "Line crosses itself",
    under_spaced: "Lines too close together",
    open_end: "Open end",
    dropped_element: "Part left out",
    assumed_units: "Units assumed",
  });

  function warningTitle(code) {
    return WARNING_TITLES[code] || "Worth a look";
  }

  function renderWarnings(warnings, settled, supportAnalysis = null, supportError = "", pending = false) {
    const list = $("#weaveWarningList");
    list.replaceChildren();
    const supportCount = supportAnalysis?.diagnostic_count || supportAnalysis?.diagnostics?.length || 0;
    const supportUnresolved = Boolean(supportError)
      || supportReviewState({ support_analysis: supportAnalysis }) === "unresolved"
      || supportAnalysis?.targets_met === false;
    $("#weaveWarningBadge").textContent = String(warnings.length + (supportCount || Number(supportUnresolved)));
    $("#weaveWarningScope").textContent = settled ? "in the print" : "on your form";
    if (!warnings.length) {
      const empty = document.createElement("p");
      empty.className = "quiet-empty";
      empty.textContent = pending ? "Still checking the print."
        : supportCount
        ? `${supportCount} ${supportCount === 1 ? "place still leans" : "places still lean"} out. See Supports below.`
        : supportUnresolved ? "Supports need a look. See Supports below."
        : settled ? "No warnings for this print." : "No mesh or slice warnings.";
      list.append(empty);
      return;
    }
    const causes = new Map();
    warnings.forEach((warning) => {
      const code = typeof warning.code === "string" ? warning.code : warning.code?.value;
      const key = code || "warning";
      if (!causes.has(key)) causes.set(key, []);
      causes.get(key).push(warning);
    });
    causes.forEach((spots, code) => {
      const group = document.createElement("article");
      group.className = "warning-group weave-warning-group";
      group.dataset.severity = spots.some((spot) => spot.severity === "error") ? "error" : (spots[0].severity || "warning");

      const head = document.createElement("div");
      head.className = "warning-group-head";
      const mark = document.createElement("span");
      mark.className = "warning-mark";
      mark.setAttribute("aria-hidden", "true");
      const body = document.createElement("div");
      body.className = "warning-row-body";
      const heading = document.createElement("strong");
      const title = warningTitle(code);
      heading.textContent = title;
      const count = document.createElement("span");
      count.className = "warning-cause-count";
      count.textContent = `${spots.length} ${spots.length === 1 ? "spot" : "spots"}`;
      body.append(heading, count);
      head.append(mark, body);

      const detail = document.createElement("div");
      detail.className = "warning-detail weave-warning-detail";
      const message = document.createElement("p");
      message.className = "warning-raw";
      const location = document.createElement("span");
      location.className = "warning-coordinate";
      const controls = document.createElement("div");
      controls.className = "warning-spot-stepper";
      const previous = document.createElement("button");
      previous.type = "button";
      previous.textContent = "Previous";
      previous.setAttribute("aria-label", `Previous spot: ${title}`);
      const position = document.createElement("output");
      position.setAttribute("aria-live", "polite");
      const next = document.createElement("button");
      next.type = "button";
      next.textContent = "Next";
      next.setAttribute("aria-label", `Next spot: ${title}`);
      controls.append(previous, position, next);
      const action = spots.find((spot) => spot.action?.kind === "apply_safe_amplitude")?.action;
      const actionButton = document.createElement("button");
      if (action) {
        actionButton.type = "button";
        actionButton.className = "secondary-button compact-button warning-action";
        actionButton.textContent = action.label;
        actionButton.addEventListener("click", () => {
          if (Array.isArray(action.amplitudes_mm)) {
            applySafeSwing(action);
            beginMetric();
            syncControls();
            invalidateExact("Safe swing applied — updating the print.");
            scheduleModulation("settle");
            return;
          }
          setActiveTexture(null);
          setControlValue("#weaveAmplitude", Number(action.amplitude_mm).toFixed(1));
          beginMetric();
          syncControls();
          invalidateExact("Safe amplitude applied — updating the print.");
          scheduleModulation("settle");
        });
      }

      let index = 0;
      const showSpot = () => {
        const warning = spots[index];
        message.textContent = warning.message || "Worth a look at this spot.";
        const point = warning.point;
        const layer = warning.source_layer ?? warning.layer;
        // A warning's internal element id stays off the screen.
        location.textContent = point
          ? `X ${Number(point.x).toFixed(2)} · Y ${Number(point.y).toFixed(2)}`
          : (layer == null ? "On the printed path" : `Layer ${layer}`);
        position.textContent = `${index + 1} / ${spots.length}`;
        previous.disabled = index === 0;
        next.disabled = index === spots.length - 1;
      };
      previous.addEventListener("click", () => { index = Math.max(0, index - 1); showSpot(); });
      next.addEventListener("click", () => { index = Math.min(spots.length - 1, index + 1); showSpot(); });
      showSpot();
      detail.append(message, location, controls);
      if (action) detail.append(actionButton);
      group.append(head, detail);
      list.append(group);
    });
  }

  function sortedPoints(points) {
    return [...points].sort((a, b) => a.u - b.u);
  }

  /* ---------- weaves 1, 2 and 3 --------------------------------------------
   *
   * One set of Pattern controls shows whichever weave is chosen (multi-weave
   * plan §3). Weave 1 is the pattern the studio always had: on screen its
   * controls are its truth exactly as before, and while another weave is
   * chosen they wait in S.weaveOneParked just as they were left. Weaves 2 and
   * 3 are records holding their exact values, shown in the controls only while
   * chosen. Four rules keep one weave's numbers out of another's (§7, risk 1):
   *   1. a write to a weave's control lands in that weave's record, and shows
   *      only when that weave is on screen;
   *   2. a touch on a weave's own control marks only that weave touched;
   *   3. a touch on a whole-wall control clears only Weave 1's exact values;
   *   4. choosing a tab writes its record into the controls and marks nothing.
   */

  // The controls each weave has its own of. Everything else in the section
  // covers the whole wall. Clay along the wall (Flow on lobes, Flow in coves)
  // is each weave's own since 2026-10-18, after Pete's question quoted in
  // docs/plan-multi-weave.md.
  const WEAVE_OWN_CONTROLS = Object.freeze([
    "#weaveAmplitude", "#weaveWavelength", "#weaveTwist", "#weaveWaveRotate", "#weaveWaveSharp",
    "#weaveWaveLean", "#weaveStretchMode", "#weaveStretchAmount", "#weaveStretchRepeats",
    "#weaveSwellMode", "#weaveSwellAxis", "#weaveSwellAmount", "#weaveSwellRepeats",
    "#weaveTwirlMode", "#weaveTwirlAmount", "#weaveTwirlRepeats",
    "#weaveExtrusionPhase",
    "#weaveFollowLobes", "#weaveFollowCoves", "#weaveFlowLobes", "#weaveFlowCoves",
    "#weaveLayerSkipStart", "#weaveLayerSkipOn", "#weaveLayerSkipOff", "#weaveLayerSkipEnd",
    "#weaveFadeIn", "#weaveFadeOut",
  ]);
  const WEAVE_OWN_SWITCHES = Object.freeze([
    "#weaveLayerSkipEnabled", "#weaveUseWeave", "#weaveHoldWaveCount",
  ]);
  const WEAVE_RHYTHM_KEYS = Object.freeze([
    "layer_skip_enabled", "layer_skip_start", "layer_skip_on", "layer_skip_off", "layer_skip_end",
    "fade_in_layers", "fade_out_layers",
  ]);
  const MAX_WEAVES_FALLBACK = 3;
  const TEXTURE_HINT_ONE_WEAVE = "A texture replaces the whole pattern with a wave traced from a real print — shapes the basic presets can't draw. Your flow, speed, and nozzle stay yours.";
  const TEXTURE_HINT_WEAVE_ONE = "On Weave 1 a texture sets the whole wall, vase mode and Weave 1's Clay along the wall included; the other weaves stay. Your flow, speed, and nozzle stay yours.";
  const TEXTURE_HINT_OTHER_WEAVE = "A texture gives this weave its wave; the wall and the other weaves stay. Your flow, speed, and nozzle stay yours.";
  const ADD_WEAVE_TIP = "Add another weave on the same wall, at a clearly different size.";
  const ADD_WEAVE_FULL_TIP = "Three weaves is the most";

  function cloneJson(value) {
    return JSON.parse(JSON.stringify(value));
  }

  function maxWeaves() {
    const value = Number(S.defaults?.max_weaves);
    return Number.isInteger(value) && value >= 1 ? value : MAX_WEAVES_FALLBACK;
  }

  function chosenExtraWeave() {
    return S.selectedWeave > 0 ? (S.extraWeaves[S.selectedWeave - 1] || null) : null;
  }

  function pointValues(points) {
    return (points || []).map((point) => Number(point.value));
  }

  function curveIsFlat(points, about = null) {
    const values = pointValues(points);
    if (!values.length) return false;
    const level = about === null ? values[0] : about;
    return values.every((value) => Math.abs(value - level) < 1e-9);
  }

  // --- Weave 1, wherever its controls are

  function weaveOneSurface() {
    return S.weaveOneParked || S;
  }

  // numberValue() for one of Weave 1's own controls, read as it was left when
  // another weave is on screen.
  function weaveOneNumber(id, fallback = null) {
    const parked = S.weaveOneParked;
    if (!parked || !(id in parked.raw)) return numberValue(id, fallback);
    const value = Number(parked.raw[id]);
    if (!Number.isFinite(value)) return fallback;
    return $(id)?.dataset.unit === "mm" && parked.units[id] === "in" ? value * 25.4 : value;
  }

  // A Weave 1 control's own text, as it was left when another weave is on screen.
  function weaveOneRaw(id) {
    const parked = S.weaveOneParked;
    if (parked && id in parked.raw) return parked.raw[id];
    return $(id)?.value ?? "";
  }

  // Lean and Stretch (requested 2026-12-10) from the controls: each written
  // only when set, Stretch's three numbers together, so a weave without them
  // keeps the text it always had. Amount runs from -3 to 3: past the middle
  // the last wave is 1 + Amount times the first, before it the first is
  // 1 - Amount times the last; Cyclic reads its size either way.
  function stretchAmount(number) {
    return number("#weaveStretchAmount", 1);
  }

  function stretchRatioFor(mode, amount) {
    if (mode === "cyclic") return 1 + Math.abs(amount);
    return amount >= 0 ? 1 + amount : 1 / (1 - amount);
  }

  function applyPhaseShaping(settings, number, raw) {
    PHASE_SHAPING_KEYS.forEach((key) => { delete settings[key]; });
    const lean = number("#weaveWaveLean", 0);
    if (lean !== 0) settings.wave_lean = lean;
    const mode = raw("#weaveStretchMode");
    const amount = stretchAmount(number);
    if (!STRETCH_MODES.includes(mode) || amount === 0) return;
    settings.stretch_mode = mode;
    settings.stretch_ratio = stretchRatioFor(mode, amount);
    settings.stretch_repeats = mode === "cyclic"
      ? Math.max(1, Math.min(12, Math.round(number("#weaveStretchRepeats", 1))))
      : 1;
  }

  // Swell (requested 2026-12-10): its four numbers together, or none. Amount
  // runs -1 to 1, its size the share of the depth the shallowest waves lose;
  // 0 is no swell, so nothing is written.
  function swellAmount(number) {
    return number("#weaveSwellAmount", 0.6);
  }

  function applySwell(settings, number, raw) {
    const mode = raw("#weaveSwellMode");
    const amount = Math.max(-1, Math.min(1, swellAmount(number)));
    if (!SWELL_MODES.includes(mode) || amount === 0) return;
    settings.swell_mode = mode;
    settings.swell_axis = raw("#weaveSwellAxis") === "round" ? "round" : "up";
    settings.swell_amount = amount;
    settings.swell_repeats = mode === "cyclic"
      ? Math.max(1, Math.min(12, Math.round(number("#weaveSwellRepeats", 1))))
      : 1;
  }

  // Twirl (requested 2026-12-10): its three numbers together, or none.
  // Amount is in Twist's cycles a layer, -0.5 to 0.5; 0 writes nothing.
  function twirlAmount(number) {
    return number("#weaveTwirlAmount", 0.1);
  }

  function applyTwirl(settings, number, raw) {
    const mode = raw("#weaveTwirlMode");
    const amount = Math.max(-0.5, Math.min(0.5, twirlAmount(number)));
    if (!TWIRL_MODES.includes(mode) || amount === 0) return;
    settings.twirl_mode = mode;
    settings.twirl_amount = amount;
    settings.twirl_repeats = mode === "cyclic"
      ? Math.max(1, Math.min(12, Math.round(number("#weaveTwirlRepeats", 1))))
      : 1;
  }

  function showTwirl(settings) {
    const mode = TWIRL_MODES.includes(settings?.twirl_mode) ? settings.twirl_mode : "off";
    $("#weaveTwirlMode").value = mode;
    const amount = Number(settings?.twirl_amount);
    setControlValue("#weaveTwirlAmount", mode !== "off" && Number.isFinite(amount) ? amount : 0.1);
    setControlValue("#weaveTwirlRepeats", Number(settings?.twirl_repeats) || 1);
  }

  function showSwell(settings) {
    const mode = SWELL_MODES.includes(settings?.swell_mode) ? settings.swell_mode : "off";
    $("#weaveSwellMode").value = mode;
    $("#weaveSwellAxis").value = mode !== "off" && settings.swell_axis === "round" ? "round" : "up";
    const amount = Number(settings?.swell_amount);
    setControlValue("#weaveSwellAmount", mode !== "off" && Number.isFinite(amount) ? amount : 0.6);
    setControlValue("#weaveSwellRepeats", Number(settings?.swell_repeats) || 1);
  }

  // Swell's Runs and Amount in the words of where the weave is: a wall runs
  // up and across, a pot round and up.
  function swellOnWall() {
    return S.activeMode === "tessellations" || modelIsWallTile();
  }

  function swellAmountLabel(mode, axis, amount) {
    const share = `${Math.round((1 - Math.abs(amount)) * 100)}% of full`;
    if (amount === 0) return "even";
    if (mode === "cyclic") return `shallowest ${share}`;
    const wall = swellOnWall();
    if (axis === "round" && !wall) return `shallowest ${share}`;
    if (axis === "up" && wall) return `shallowest at the ${amount > 0 ? "end" : "start"}, ${share}`;
    return `shallowest at the ${amount > 0 ? "top" : "bottom"}, ${share}`;
  }

  function showPhaseShaping(settings) {
    setControlValue("#weaveWaveLean", Number(settings?.wave_lean) || 0);
    const mode = STRETCH_MODES.includes(settings?.stretch_mode) ? settings.stretch_mode : "off";
    $("#weaveStretchMode").value = mode;
    const ratio = Number(settings?.stretch_ratio);
    let amount = 1;
    if (mode !== "off" && Number.isFinite(ratio) && ratio > 0) {
      amount = ratio >= 1 ? ratio - 1 : 1 - 1 / ratio;
    }
    setControlValue("#weaveStretchAmount", amount);
    setControlValue("#weaveStretchRepeats", Number(settings?.stretch_repeats) || 1);
  }

  function skewPercent(value) {
    return `${Number((value * 100).toFixed(2))}%`;
  }

  function stretchAmountLabel(mode, amount) {
    if (mode === "cyclic") return `widest ${(1 + Math.abs(amount)).toFixed(1)}× the narrowest`;
    if (amount === 0) return "even";
    return amount > 0
      ? `last wave ${(1 + amount).toFixed(1)}× the first`
      : `first wave ${(1 - amount).toFixed(1)}× the last`;
  }

  function weaveOneChecked(id, fallback) {
    const parked = S.weaveOneParked;
    if (parked && id in parked.checked) return parked.checked[id];
    const control = $(id);
    return control ? control.checked : fallback;
  }

  function weaveOneRhythm() {
    return layerRhythmValues(weaveOneNumber, weaveOneChecked("#weaveLayerSkipEnabled", false));
  }

  // Use this weave for Weave 1 is written only when it is off, so every
  // pattern with Weave 1 printing keeps the bytes it always had; Keep the
  // same number of waves only when it is on, so every pattern whose rings
  // round their own counts keeps them too.
  function applyWeaveOneSwitch(settings) {
    delete settings.wave_on;
    if (!weaveOneChecked("#weaveUseWeave", true)) settings.wave_on = false;
    delete settings.hold_wave_count;
    if (weaveOneChecked("#weaveHoldWaveCount", false)) settings.hold_wave_count = true;
  }

  function parkWeaveOne() {
    const unit = window.claylineUnits.current;
    S.weaveOneParked = {
      raw: Object.fromEntries(WEAVE_OWN_CONTROLS.map((id) => [id, $(id).value])),
      units: Object.fromEntries(WEAVE_OWN_CONTROLS.map((id) => [id, unit])),
      checked: Object.fromEntries(WEAVE_OWN_SWITCHES.map((id) => [id, $(id).checked])),
      wave: S.wave,
      extrusion: S.extrusion,
      wavePreset: S.wavePreset,
      extrusionPreset: S.extrusionPreset,
      patternSeed: S.patternSeed,
    };
  }

  // Puts Weave 1's controls back exactly as they were left. A length kept in
  // the other unit is shown the way the unit switch would have shown it.
  function unparkWeaveOne() {
    const parked = S.weaveOneParked;
    if (!parked) return;
    S.weaveOneParked = null;
    WEAVE_OWN_CONTROLS.forEach((id) => {
      const control = $(id);
      const raw = parked.raw[id];
      const value = Number(raw);
      if (
        control.dataset.unit === "mm"
        && parked.units[id] !== window.claylineUnits.current
        && raw !== ""
        && Number.isFinite(value)
      ) {
        setControlValue(id, parked.units[id] === "in" ? value * 25.4 : value);
      } else {
        control.value = raw;
      }
    });
    WEAVE_OWN_SWITCHES.forEach((id) => { $(id).checked = parked.checked[id]; });
    S.wave = parked.wave;
    S.extrusion = parked.extrusion;
    S.wavePreset = parked.wavePreset;
    S.extrusionPreset = parked.extrusionPreset;
    S.patternSeed = parked.patternSeed;
    S.selectedWavePoint = null;
    S.selectedExtrusionPoint = null;
  }

  // Rule 1 for Weave 1: a write to one of its own controls lands where its
  // controls are. While it waits off screen, the number is written through a
  // detached copy of the control, so it is exactly what the control would
  // have held.
  function setWeaveOneControl(id, value) {
    const parked = S.weaveOneParked;
    if (!parked) {
      setControlValue(id, value);
      return;
    }
    const control = $(id);
    const probe = control.cloneNode(false);
    const units = window.claylineUnits;
    probe.value = control.dataset.unit === "mm" && Number.isFinite(Number(value))
      ? String(units.roundDisplay(units.fromMm(Number(value))))
      : String(value);
    parked.raw[id] = probe.value;
    parked.units[id] = units.current;
  }

  // --- Weaves 2 and 3

  // The order a weave's keys are written in when it is read from the
  // controls. A weave that came back from a file, a texture or an Undo is
  // kept in the same order, so a touch that changes nothing writes the same
  // text and records no step.
  const WEAVE_ENTRY_ORDER = Object.freeze(["name", "seed", "wave", "extrusion", "settings"]);
  const WEAVE_ENTRY_SETTINGS_ORDER = Object.freeze([
    "amplitude", "wavelength", "twist", "extrusion_phase_offset", "follow_lobes", "follow_coves",
    "flow_lobes", "flow_coves",
    ...WEAVE_RHYTHM_KEYS, "wavelength_follows_nozzle", "wave_on", "hold_wave_count", "rotate_deg",
    "rotate_design", "band_spacing_mm", "wave_sharp", "wave_lean", "stretch_mode", "stretch_ratio", "stretch_repeats",
    "swell_mode", "swell_axis", "swell_amount", "swell_repeats",
    "twirl_mode", "twirl_amount", "twirl_repeats",
  ]);

  function inKeyOrder(value, order) {
    if (!value || typeof value !== "object" || Array.isArray(value)) return value;
    const ordered = {};
    order.forEach((key) => { if (key in value) ordered[key] = value[key]; });
    Object.keys(value).forEach((key) => { if (!(key in ordered)) ordered[key] = value[key]; });
    return ordered;
  }

  function weaveEntryInPageOrder(entry) {
    const ordered = inKeyOrder(entry, WEAVE_ENTRY_ORDER);
    if (ordered && typeof ordered === "object" && "settings" in ordered) {
      ordered.settings = inKeyOrder(ordered.settings, WEAVE_ENTRY_SETTINGS_ORDER);
    }
    return ordered;
  }

  function extraWeaveRecord(entry, texture = null) {
    const record = { entry: weaveEntryInPageOrder(cloneJson(entry)), texture, live: false };
    record.wavePreset = entry.name === "noise" || WAVE_PRESETS[entry.name] ? entry.name : "custom";
    record.extrusionPreset = entry.name === "ridge-boost" || entry.name === "trough-boost"
      ? entry.name
      : (curveIsFlat(entry.extrusion) ? "flat" : "custom");
    return record;
  }

  // A chosen weave read back from the controls, after one was touched on its
  // tab. Its Auto switch is kept in its record, since no control holds it.
  function weaveEntryFromControls(record) {
    const rhythm = layerRhythmValues();
    const settings = {
      amplitude: numberValue("#weaveAmplitude", 0),
      wavelength: numberValue("#weaveWavelength", 18),
      twist: numberValue("#weaveTwist", 0),
      extrusion_phase_offset: numberValue("#weaveExtrusionPhase", 0),
      follow_lobes: 1 + numberValue("#weaveFollowLobes", 0),
      follow_coves: 1 + numberValue("#weaveFollowCoves", 0),
    };
    applyWeaveClaySettings(
      settings,
      1 + numberValue("#weaveFlowLobes", 0),
      1 + numberValue("#weaveFlowCoves", 0),
    );
    if (rhythm.fadeIn) settings.fade_in_layers = rhythm.fadeIn;
    if (rhythm.fadeOut) settings.fade_out_layers = rhythm.fadeOut;
    if (rhythm.enabled) {
      settings.layer_skip_enabled = true;
      settings.layer_skip_start = rhythm.start;
      settings.layer_skip_on = rhythm.on;
      settings.layer_skip_off = rhythm.off;
      settings.layer_skip_end = rhythm.end;
    }
    if (record.entry.settings.wavelength_follows_nozzle === true) {
      settings.wavelength_follows_nozzle = true;
    }
    if (!$("#weaveUseWeave").checked) settings.wave_on = false;
    if ($("#weaveHoldWaveCount").checked) settings.hold_wave_count = true;
    writeRotation(settings, numberValue("#weaveWaveRotate", 0),
      record.entry.settings.rotate_design, record.entry.settings.band_spacing_mm);
    const sharp = numberValue("#weaveWaveSharp", 0);
    if (sharp !== 0) settings.wave_sharp = sharp;
    applyPhaseShaping(settings, numberValue, (id) => $(id).value);
    applySwell(settings, numberValue, (id) => $(id).value);
    applyTwirl(settings, numberValue, (id) => $(id).value);
    return {
      name: S.wavePreset === "custom" ? "custom" : S.wavePreset,
      seed: S.patternSeed,
      wave: sortedPoints(S.wave).map((point) => ({ u: point.u, value: point.value })),
      extrusion: sortedPoints(S.extrusion).map((point) => ({ u: point.u, value: point.value })),
      settings,
    };
  }

  // Weave 2's or 3's Clay along the wall, written only when it moves the clay,
  // as the engine writes it, so a weave saved before it was its own keeps its
  // text.
  function applyWeaveClaySettings(settings, flowLobes, flowCoves) {
    delete settings.flow_lobes;
    delete settings.flow_coves;
    if (flowLobes !== 1) settings.flow_lobes = flowLobes;
    if (flowCoves !== 1) settings.flow_coves = flowCoves;
  }

  function extraWeaveEntries() {
    return S.extraWeaves.map((record, index) => (
      record.live && S.selectedWeave === index + 1
        ? weaveEntryFromControls(record)
        : cloneJson(record.entry)
    ));
  }

  // Both patternObject branches end here: the extra weaves ride in their own
  // key, written only when there is one, so one weave sends what it always did.
  function withExtraWeaves(pattern, includeImages) {
    delete pattern.extra_weaves;
    if (S.extraWeaves.length) pattern.extra_weaves = extraWeaveEntries();
    delete pattern.images;
    // Image fields are scalars apart from the curve. Avoid encoding and
    // decoding the entire embedded artwork on every movement of the slider.
    if (includeImages && S.images.length) pattern.images = S.images.map((image) => {
      const copy = { ...image };
      if (image.extrusion) copy.extrusion = image.extrusion.map((point) => ({ ...point }));
      return copy;
    });
    return pattern;
  }

  function loadWeaveToControls(record) {
    const { entry } = record;
    const settings = entry.settings;
    S.wave = clonePoints(entry.wave.map((point) => [Number(point.u), Number(point.value)]));
    S.extrusion = clonePoints(entry.extrusion.map((point) => [Number(point.u), Number(point.value)]));
    S.wavePreset = record.wavePreset;
    S.extrusionPreset = record.extrusionPreset;
    S.patternSeed = Number.isInteger(entry.seed) ? entry.seed : null;
    S.selectedWavePoint = null;
    S.selectedExtrusionPoint = null;
    setControlValue("#weaveAmplitude", settings.amplitude);
    setControlValue("#weaveWavelength", settings.wavelength);
    setControlValue("#weaveTwist", settings.twist);
    setControlValue("#weaveWaveRotate", settings.rotate_deg ?? 0);
    setControlValue("#weaveWaveSharp", settings.wave_sharp ?? 0);
    showPhaseShaping(settings);
    showSwell(settings);
    showTwirl(settings);
    setControlValue("#weaveExtrusionPhase", settings.extrusion_phase_offset);
    setControlValue("#weaveFollowLobes", (settings.follow_lobes ?? 1) - 1);
    setControlValue("#weaveFollowCoves", (settings.follow_coves ?? 1) - 1);
    setControlValue("#weaveFlowLobes", (settings.flow_lobes ?? 1) - 1);
    setControlValue("#weaveFlowCoves", (settings.flow_coves ?? 1) - 1);
    $("#weaveLayerSkipEnabled").checked = Boolean(settings.layer_skip_enabled);
    setControlValue("#weaveLayerSkipStart", settings.layer_skip_start ?? 0);
    setControlValue("#weaveLayerSkipOn", settings.layer_skip_on ?? 2);
    setControlValue("#weaveLayerSkipOff", settings.layer_skip_off ?? 2);
    setControlValue("#weaveLayerSkipEnd", settings.layer_skip_end ?? 0);
    setControlValue("#weaveFadeIn", settings.fade_in_layers ?? 0);
    setControlValue("#weaveFadeOut", settings.fade_out_layers ?? 0);
    $("#weaveUseWeave").checked = settings.wave_on !== false;
    $("#weaveHoldWaveCount").checked = settings.hold_wave_count === true;
  }

  // The chosen weave's controls, once touched, become its record again.
  function commitLiveWeave() {
    const record = chosenExtraWeave();
    if (!record?.live) return;
    record.entry = weaveEntryFromControls(record);
    // The chips it was left with are its own too, so they light again on return.
    record.wavePreset = S.wavePreset;
    record.extrusionPreset = S.extrusionPreset;
    record.live = false;
  }

  // Puts weave `index` on screen. Nothing is read back or marked (rule 4).
  function showWeave(index) {
    if (S.selectedWeave === 0 && index !== 0) parkWeaveOne();
    S.selectedWeave = index;
    if (index === 0) unparkWeaveOne();
    else loadWeaveToControls(S.extraWeaves[index - 1]);
  }

  function clampedWeave(index) {
    return Math.max(0, Math.min(S.extraWeaves.length, Math.trunc(Number(index)) || 0));
  }

  function selectWeave(index) {
    const target = clampedWeave(index);
    // Weave 1's lone tab is the page as it always was: a click on it changes
    // nothing, the texture hint included.
    if (!S.extraWeaves.length && target === S.selectedWeave) return;
    if (target !== S.selectedWeave) {
      commitLiveWeave();
      showWeave(target);
    }
    refreshChosenWeave();
  }

  // Everything that follows the chosen weave: the strip, the chips, the
  // texture hint, the curves and the readouts.
  function refreshChosenWeave() {
    syncControls();
    syncTextureChips();
    syncTextureHint();
    if (S.scope) renderPatternVisuals(S.scope);
    else drawAllEditors();
  }

  // Whether each weave prints, Weave 1 first.
  function weaveSwitches() {
    return [
      weaveOneChecked("#weaveUseWeave", true),
      // A weave touched on its tab is read from the controls, its switch too.
      ...S.extraWeaves.map((record, index) => (
        record.live && S.selectedWeave === index + 1
          ? $("#weaveUseWeave").checked
          : record.entry.settings.wave_on !== false
      )),
    ];
  }

  function syncWeaveStrip() {
    const strip = $("#weaveStrip");
    const add = $("#weaveAddWeave");
    if (!strip || !add) return;
    const count = 1 + S.extraWeaves.length;
    let tabs = [...strip.querySelectorAll("[data-weave-tab]")];
    if (tabs.length !== count) {
      tabs.slice(1).forEach((tab) => tab.remove());
      for (let index = 1; index < count; index += 1) {
        const tab = document.createElement("button");
        tab.type = "button";
        tab.dataset.weaveTab = String(index);
        tab.textContent = `Weave ${index + 1}`;
        strip.insertBefore(tab, add);
      }
      tabs = [...strip.querySelectorAll("[data-weave-tab]")];
    }
    const switches = weaveSwitches();
    tabs.forEach((tab) => {
      const index = Number(tab.dataset.weaveTab);
      const chosen = index === S.selectedWeave;
      tab.classList.toggle("is-active", chosen);
      tab.setAttribute("aria-pressed", String(chosen));
      tab.classList.toggle("is-off", switches[index] === false);
    });
    const full = count >= maxWeaves();
    add.setAttribute("aria-disabled", String(full));
    add.title = full ? ADD_WEAVE_FULL_TIP : ADD_WEAVE_TIP;
    $("#weaveRemoveWeave").hidden = S.selectedWeave === 0;
    syncFormFromPrintHint(switches);
    syncTileLay();
  }

  // The texture chip lights on the weave that holds the texture.
  function syncTextureChips() {
    const lit = S.selectedWeave === 0 ? S.texturePreset : (chosenExtraWeave()?.texture || null);
    $$('[data-texture-preset]').forEach((button) => {
      button.classList.toggle("is-active", button.dataset.texturePreset === lit);
    });
  }

  function syncTextureHint() {
    const hint = $("#weaveTextureHint");
    if (!hint) return;
    hint.textContent = !S.extraWeaves.length
      ? TEXTURE_HINT_ONE_WEAVE
      : (S.selectedWeave === 0 ? TEXTURE_HINT_WEAVE_ONE : TEXTURE_HINT_OTHER_WEAVE);
  }

  // Rule 2: a touch on the chosen weave's own control. For Weave 1 that is
  // what it always was; Weave 2 or 3 is read from the controls from now on,
  // and no longer holds a texture.
  function touchWeave() {
    forgetWeaveView(S.selectedWeave);
    const record = chosenExtraWeave();
    if (!record) {
      setActiveTexture(null);
      return;
    }
    record.live = true;
    record.texture = null;
    syncTextureChips();
  }

  // Rules 2 and 3 for a control in the Pattern section: a weave's own control,
  // Clay along the wall among them, touches the chosen weave; the vase rim's
  // reach and the floor and seam controls cover the whole wall, so they clear
  // Weave 1's exact values whichever tab is chosen.
  function touchPatternControl(selector) {
    if (selector === "#weaveWaveRotate" && !numberValue(selector, 0)) setSelectedRotateDesign(false);
    if (WEAVE_OWN_CONTROLS.includes(selector)) touchWeave();
    else setActiveTexture(null);
  }

  // Skip layers, Use this weave and Keep the same number of waves ride on top
  // of a weave's exact values, as Weave 1's always have, so they write into
  // the chosen weave's record.
  function writeChosenWeaveSwitches() {
    const record = chosenExtraWeave();
    if (!record || record.live) return;
    const settings = record.entry.settings;
    const rhythm = layerRhythmValues();
    WEAVE_RHYTHM_KEYS.forEach((key) => delete settings[key]);
    if (rhythm.fadeIn) settings.fade_in_layers = rhythm.fadeIn;
    if (rhythm.fadeOut) settings.fade_out_layers = rhythm.fadeOut;
    if (rhythm.enabled) {
      settings.layer_skip_enabled = true;
      settings.layer_skip_start = rhythm.start;
      settings.layer_skip_on = rhythm.on;
      settings.layer_skip_off = rhythm.off;
      settings.layer_skip_end = rhythm.end;
    }
    delete settings.wave_on;
    if (!$("#weaveUseWeave").checked) settings.wave_on = false;
    delete settings.hold_wave_count;
    if ($("#weaveHoldWaveCount").checked) settings.hold_wave_count = true;
  }

  // The rotation slider holds only degrees. Keep whole-design rotation
  // and the optional band spacing on the weave itself, like Auto spacing.
  function writeRotation(settings, degrees, wholeDesign, bandSpacingMm) {
    if (!degrees) return;
    settings.rotate_deg = degrees;
    if (wholeDesign === true) settings.rotate_design = true;
    writeBandSpacing(settings, bandSpacingMm);
  }

  function writeBandSpacing(settings, mm, degrees = settings.rotate_deg) {
    if (settings.rotate_design === true && degrees && Number.isFinite(mm) && mm >= 0.1) {
      settings.band_spacing_mm = mm;
    } else delete settings.band_spacing_mm;
  }

  function setSelectedRotateDesign(wholeDesign) {
    const record = chosenExtraWeave();
    if (!record) {
      S.rotateDesign = wholeDesign;
      if (!wholeDesign) S.bandSpacingMm = null;
    } else if (wholeDesign) record.entry.settings.rotate_design = true;
    else {
      delete record.entry.settings.rotate_design;
      delete record.entry.settings.band_spacing_mm;
    }
  }

  // --- Auto spacing, weave by weave (§1): each weave keeps its own switch.

  function selectedWavelengthFollows() {
    const record = chosenExtraWeave();
    return record ? record.entry.settings.wavelength_follows_nozzle === true : S.wavelengthFollows;
  }

  function setSelectedWavelengthFollows(follows) {
    const record = chosenExtraWeave();
    if (!record) {
      S.wavelengthFollows = follows;
      return;
    }
    if (follows) record.entry.settings.wavelength_follows_nozzle = true;
    else delete record.entry.settings.wavelength_follows_nozzle;
  }

  // A new coil width rewrites only the weaves that follow it, through their
  // records, and shows the number only for the weave on screen. `onlyWeave`,
  // counted the way S.selectedWeave counts (Weave 2 is 1), limits it to that
  // one weave.
  function followExtraWavelengths(wavelength, onlyWeave = null) {
    let changed = false;
    S.extraWeaves.forEach((record, index) => {
      const settings = record.entry.settings;
      if (onlyWeave !== null && onlyWeave !== index + 1) return;
      if (settings.wavelength_follows_nozzle !== true) return;
      const chosen = S.selectedWeave === index + 1;
      const current = chosen && record.live ? numberValue("#weaveWavelength") : settings.wavelength;
      if (current === wavelength) return;
      settings.wavelength = wavelength;
      record.texture = null;
      if (chosen) setControlValue("#weaveWavelength", wavelength);
      changed = true;
    });
    // A weave that no longer holds its texture no longer lights its chip.
    if (changed) syncTextureChips();
    return changed;
  }

  // --- Add, Remove, and what a new weave starts as

  // A sine 1 mm deep, untwisted, with a flat clay track (served by the
  // studio's defaults), at a clearly different size from Weave 1: at the
  // Auto spacing with Auto on when Weave 1 is long or still flat, otherwise
  // several times longer than Weave 1, typed.
  function newWeaveEntry() {
    const plan = S.defaults?.new_weave || {};
    const one = patternObject();
    const auto = derivedWavelength(numberValue("#weaveBeadWidth", selectedNozzle()));
    const multiple = Number(plan.long_multiple) > 0 ? Number(plan.long_multiple) : 4;
    const oneWavelength = Number(one.settings.wavelength);
    const oneFlat = !(Number(one.settings.amplitude) > 0) || curveIsFlat(one.wave, 0);
    const follows = oneFlat || !(oneWavelength <= multiple * auto);
    const waveName = WAVE_PRESETS[plan.wave] ? plan.wave : "sine";
    const trackName = EXTRUSION_PRESETS[plan.extrusion] ? plan.extrusion : "flat";
    const number = (value, fallback) => (Number.isFinite(Number(value)) ? Number(value) : fallback);
    const settings = {
      amplitude: number(plan.amplitude, 1),
      wavelength: follows ? auto : multiple * oneWavelength,
      twist: number(plan.twist, 0),
      extrusion_phase_offset: number(plan.extrusion_phase, 0),
      follow_lobes: number(plan.follow_lobes, 1),
      follow_coves: number(plan.follow_coves, 1),
    };
    if (follows) settings.wavelength_follows_nozzle = true;
    return {
      name: waveName,
      seed: null,
      wave: WAVE_PRESETS[waveName].map(([u, value]) => ({ u, value })),
      extrusion: EXTRUSION_PRESETS[trackName].map(([u, value]) => ({ u, value })),
      settings,
    };
  }

  function addWeave() {
    if (1 + S.extraWeaves.length >= maxWeaves()) return;
    commitLiveWeave();
    S.extraWeaves.push(extraWeaveRecord(newWeaveEntry()));
    forgetWeaveView(S.extraWeaves.length);
    // Selected straight away, so the new weave is the one being shaped.
    selectWeave(S.extraWeaves.length);
    beginMetric();
    invalidateExact("Weave added — updating the print.");
    scheduleModulation("settle");
  }

  // Removing Weave 2 makes Weave 3 the new Weave 2. Weave 1 has no Remove.
  function removeWeave() {
    const index = S.selectedWeave;
    if (index < 1 || index > S.extraWeaves.length) return;
    const term = termKeys(patternObject()).weaves[index];
    S.extraWeaves.splice(index - 1, 1);
    // A wall's choices and its tiles' own settings follow the Weaves that
    // stay (requested 2026-12-09).
    tileTermRemoved("weaves", index, term);
    // The last answer's views shift with the weaves, so Weave 3's stays Weave 3's.
    if (Array.isArray(S.scope?.weaves)) S.scope.weaves.splice(index, 1);
    const target = Math.min(index, S.extraWeaves.length);
    if (target === 0) {
      S.selectedWeave = 0;
      unparkWeaveOne();
    } else {
      S.selectedWeave = target;
      loadWeaveToControls(S.extraWeaves[target - 1]);
    }
    refreshChosenWeave();
    armFlowColorForCurrentPattern();
    beginMetric();
    invalidateExact("Weave removed — updating the print.");
    scheduleModulation("settle");
  }

  // A whole new pattern with no extra weaves of its own, from another
  // slicer's print file or Reset: Weave 1 on screen, Weaves 2 and 3 gone.
  function dropExtraWeaves() {
    S.images = [];
    S.imageFits = [];
    S.selectedImage = 0;
    syncImages();
    const had = S.extraWeaves.length;
    if (S.selectedWeave !== 0) showWeave(0);
    S.weaveOneParked = null;
    S.extraWeaves = [];
    S.landingWeave = null;
    if (had) syncTextureHint();
  }

  // --- A whole pattern landing (applyCanonicalPattern's two edges)

  // Before: Weave 1's controls back on screen, so the pattern's own values
  // land in Weave 1's controls and nowhere else. Returns the weave to show
  // again after.
  function beginWholePattern() {
    const previous = S.selectedWeave;
    commitLiveWeave();
    if (previous !== 0) showWeave(0);
    return previous;
  }

  // After: Weaves 2 and 3 are the pattern's own (absent means none), Weave 1's
  // exact copy keeps nothing of them, and the weave an Undo or Redo changed,
  // or else the one that was chosen, is put back on screen.
  function finishWholePattern(pattern, previous) {
    S.images = cloneJson(Array.isArray(pattern.images) ? pattern.images : []);
    S.selectedImage = Math.max(0, Math.min(S.selectedImage, S.images.length - 1));
    syncImages();
    refreshImagePreview();
    const entries = Array.isArray(pattern.extra_weaves) ? pattern.extra_weaves : [];
    const before = S.extraWeaves;
    // A weave that comes back unchanged keeps its lit texture chip.
    S.extraWeaves = entries.map((entry, index) => extraWeaveRecord(
      entry,
      before[index]?.texture && sameWeaveEntry(before[index].entry, entry) ? before[index].texture : null,
    ));
    if (S.exactPattern) delete S.exactPattern.extra_weaves;
    const target = clampedWeave(S.landingWeave ?? previous);
    S.landingWeave = null;
    if (target !== 0) showWeave(target);
    // One weave before and after keeps the hint it had, as it always did: a
    // texture's own description stays through Undo, Load and Restore.
    if (before.length || S.extraWeaves.length) syncTextureHint();
  }

  // The chips an Undo or Redo step had lit on Weaves 2 and 3.
  function restoreWeaveTextureChips(slugs) {
    if (!Array.isArray(slugs)) return;
    S.extraWeaves.forEach((record, index) => {
      const slug = slugs[index];
      if (slug && S.textures.has(slug)) record.texture = slug;
    });
    syncTextureChips();
  }

  function sortedJson(value) {
    if (Array.isArray(value)) return `[${value.map(sortedJson).join(",")}]`;
    if (value && typeof value === "object") {
      return `{${Object.keys(value).sort().map((key) => `${JSON.stringify(key)}:${sortedJson(value[key])}`).join(",")}}`;
    }
    return JSON.stringify(value);
  }

  function sameWeaveEntry(left, right) {
    return sortedJson(left) === sortedJson(right);
  }

  // The one sentence a pattern with only its own weave says when it takes the
  // other weaves off. Undo brings them back.
  function weavesTakenOffSentence(name, before) {
    if (!before || S.extraWeaves.length) return "";
    S.weavesTakenOffSaid = before === 1
      ? `${name} has one weave, so Weave 2 came off. Undo brings it back.`
      : `${name} has one weave, so Weaves 2 and 3 came off. Undo brings them back.`;
    return S.weavesTakenOffSaid;
  }

  // An Undo or Redo puts other weaves on the wall than the ones that
  // sentence was about, so it goes with the step it was said on.
  function forgetWeavesTakenOff() {
    const status = $("#weaveRestoreStatus");
    if (S.weavesTakenOffSaid && status && status.textContent === S.weavesTakenOffSaid) {
      status.textContent = "";
    }
    S.weavesTakenOffSaid = "";
  }

  // Which weave an Undo or Redo changed: the first whose own values differ
  // between the step being left and the step landed on, or the weave that
  // was chosen when only the whole wall changed.
  function landingWeaveFor(fromJson, toJson) {
    let from = null;
    let to = null;
    try {
      from = JSON.parse(fromJson);
      to = JSON.parse(toJson);
    } catch (_error) {
      return null;
    }
    const own = (pattern) => {
      const settings = pattern?.settings || {};
      const kept = {};
      [
        "amplitude", "wavelength", "twist", "extrusion_phase_offset", "follow_lobes",
        "follow_coves", "flow_lobes", "flow_coves", "wavelength_follows_nozzle", "wave_on",
        "hold_wave_count", "rotate_deg", "rotate_design", "band_spacing_mm", "wave_sharp",
        ...PHASE_SHAPING_KEYS, ...WEAVE_RHYTHM_KEYS,
      ].forEach((key) => { if (key in settings) kept[key] = settings[key]; });
      return JSON.stringify([pattern?.name, pattern?.seed, pattern?.wave, pattern?.extrusion, kept]);
    };
    const weaves = (pattern) => [
      own(pattern),
      // Read whatever order the keys came in: only the values decide.
      ...(Array.isArray(pattern?.extra_weaves) ? pattern.extra_weaves : []).map(sortedJson),
    ];
    const before = weaves(from);
    const after = weaves(to);
    const count = Math.max(before.length, after.length);
    for (let index = 0; index < count; index += 1) {
      if (before[index] !== after[index]) return Math.min(index, after.length - 1);
    }
    return null;
  }

  // --- What the readouts show for the chosen weave

  // With extra weaves the server describes each weave in pattern.weaves; with
  // one weave the top-level keys are Weave 1's, as they always were.
  function chosenWeaveView(pattern) {
    if (!pattern || typeof pattern !== "object") return null;
    if (!Array.isArray(pattern.weaves)) return S.selectedWeave === 0 ? pattern : null;
    return pattern.weaves[S.selectedWeave] || null;
  }

  // The last answer's curves and twist for one weave, let go once that weave
  // changes, so they read from its own values until the next answer describes
  // it. Its readout lines stay until then, as Weave 1's always have. Only a
  // wall with extra weaves has views to let go.
  function forgetWeaveView(index) {
    const views = S.scope?.weaves;
    if (!Array.isArray(views) || !views[index] || typeof views[index] !== "object") return;
    const { scope: _scope, settings: _settings, ...kept } = views[index];
    views[index] = kept;
  }

  function renderCombinedSwing(pattern) {
    const line = $("#weaveCombinedSwing");
    if (!line) return;
    const label = pattern?.combined_amplitude_readout?.label || "";
    line.textContent = label;
    line.hidden = !label;
  }

  function unrolledStripLabel(rows) {
    const switches = weaveSwitches();
    if (!S.extraWeaves.length && switches[0]) return `${rows} rows from the sliced form`;
    const off = switches
      .map((on, index) => (on ? null : `Weave ${index + 1} off`))
      .filter(Boolean);
    const base = S.extraWeaves.length
      ? [`${rows} rows`, "all weaves together"]
      : [`${rows} rows from the sliced form`];
    return [...base, ...off].join(" · ");
  }

  // Flow colour arms when any weave shapes the clay, not only the one shown:
  // by its clay track or its own Clay along the wall, while it prints.  A
  // weave switched off, Weave 1 included, prints none of its clay.
  function otherWeavesShapeClay() {
    const switches = weaveSwitches();
    const one = S.weaveOneParked;
    if (one && switches[0]) {
      if (!curveIsFlat(one.extrusion)) return true;
      if (
        Math.abs(weaveOneNumber("#weaveFlowLobes", 0)) > 1e-9
        || Math.abs(weaveOneNumber("#weaveFlowCoves", 0)) > 1e-9
      ) return true;
    }
    return S.extraWeaves.some((record, index) => (
      S.selectedWeave !== index + 1
      && switches[index + 1]
      && (
        !curveIsFlat(record.entry.extrusion)
        || (record.entry.settings.flow_lobes ?? 1) !== 1
        || (record.entry.settings.flow_coves ?? 1) !== 1
      )
    ));
  }

  // --- The safe offer with extra weaves: every weave at the same share,
  // each number exactly as it was checked, never through the rounding box.
  function applySafeSwing(action) {
    const amplitudes = action.amplitudes_mm.map(Number);
    commitLiveWeave();
    const one = amplitudes[0];
    if (Number.isFinite(one)) {
      if (S.exactPattern) {
        const exact = cloneJson(S.exactPattern);
        exact.settings.amplitude = one;
        // No longer the texture it came from, and still exact.
        S.texturePreset = null;
        S.texturePattern = null;
        S.exactPattern = exact;
      }
      setWeaveOneControl("#weaveAmplitude", one);
    }
    S.extraWeaves.forEach((record, index) => {
      const value = amplitudes[index + 1];
      if (!Number.isFinite(value)) return;
      record.entry.settings.amplitude = value;
      record.texture = null;
      if (S.selectedWeave === index + 1) setControlValue("#weaveAmplitude", value);
    });
    syncTextureChips();
  }

  // --- Textures and Noise on Weave 2 or 3: the wave part only (§3).

  function applyTextureToChosenWeave(row) {
    const record = chosenExtraWeave();
    if (!record) return;
    const source = JSON.parse(row.pattern.canonical_json);
    const given = source.settings || {};
    commitLiveWeave();
    const kept = record.entry.settings;
    const settings = {
      amplitude: given.amplitude,
      wavelength: given.wavelength,
      twist: given.twist,
      extrusion_phase_offset: given.extrusion_phase_offset,
      follow_lobes: given.follow_lobes ?? 1,
      follow_coves: given.follow_coves ?? 1,
    };
    // Clay along the wall is this weave's own: a texture that carries flow
    // values brings them, and any other leaves the weave's as it was.
    const textureClay = "flow_lobes" in given || "flow_coves" in given;
    applyWeaveClaySettings(
      settings,
      textureClay ? (given.flow_lobes ?? 1) : (kept.flow_lobes ?? 1),
      textureClay ? (given.flow_coves ?? 1) : (kept.flow_coves ?? 1),
    );
    WEAVE_RHYTHM_KEYS.forEach((key) => { if (key in kept) settings[key] = kept[key]; });
    if (given.wavelength_follows_nozzle === true) settings.wavelength_follows_nozzle = true;
    if (kept.wave_on === false) settings.wave_on = false;
    // Keep the same number of waves describes the pot's taper, not the wave,
    // so the texture leaves it as the potter set it.
    if (kept.hold_wave_count === true) settings.hold_wave_count = true;
    // Rotate lays the weave on the wall, so a texture leaves it as set too.
    writeRotation(settings, Number(kept.rotate_deg), kept.rotate_design, kept.band_spacing_mm);
    // Stretch spaces the waves along the wall, so it stays too; Lean is part
    // of the wave's shape, which the texture brings (requested 2026-12-10).
    if (STRETCH_MODES.includes(kept.stretch_mode)) {
      settings.stretch_mode = kept.stretch_mode;
      settings.stretch_ratio = kept.stretch_ratio;
      settings.stretch_repeats = kept.stretch_repeats;
    }
    // Twirl turns the waves up the pot as Twist does, so it stays as well.
    if (TWIRL_MODES.includes(kept.twirl_mode)) {
      ["twirl_mode", "twirl_amount", "twirl_repeats"].forEach((key) => {
        settings[key] = kept[key];
      });
    }
    // Swell sets how deep the waves lay along the wall, so it stays as well.
    if (SWELL_MODES.includes(kept.swell_mode)) {
      ["swell_mode", "swell_axis", "swell_amount", "swell_repeats"].forEach((key) => {
        settings[key] = kept[key];
      });
    }
    const next = extraWeaveRecord({
      name: source.name,
      seed: Number.isInteger(source.seed) ? source.seed : null,
      wave: source.wave,
      extrusion: source.extrusion,
      settings,
    }, row.slug);
    Object.assign(record, next);
    forgetWeaveView(S.selectedWeave);
    loadWeaveToControls(record);
    syncControls();
    syncTextureChips();
    drawAllEditors();
    weaveStateWriter?.schedule();
    armFlowColorForCurrentPattern();
    invalidateExact(`${row.label} pattern loaded — updating the print.`);
    if (S.slice) scheduleModulation("settle");
    else wallHasThePattern(true);
    setStatus(`${row.label} · Weave ${S.selectedWeave + 1} pattern loaded`);
    $("#weaveTextureHint").textContent = `${row.description} ${row.provenance} It gave Weave ${S.selectedWeave + 1} its wave; the wall and the other weaves stay. Your flow, speed, and nozzle stay yours.`;
  }

  function applyNoiseToChosenWeave(noise, seed) {
    const record = chosenExtraWeave();
    if (!record) return;
    commitPendingWeaveEdit();
    commitLiveWeave();
    record.entry.name = "noise";
    record.entry.seed = seed;
    record.entry.wave = noise.wave;
    // Noise is one of the shapes drawn smooth (requested 2026-12-10).
    delete record.entry.settings.wave_sharp;
    record.wavePreset = "noise";
    record.texture = null;
    forgetWeaveView(S.selectedWeave);
    loadWeaveToControls(record);
    syncControls();
    syncTextureChips();
    drawAllEditors();
    beginMetric();
    invalidateExact(`New noise for Weave ${S.selectedWeave + 1} — updating the print.`);
    scheduleModulation("settle");
    commitPendingWeaveEdit();
    setStatus(`New noise for Weave ${S.selectedWeave + 1}`);
  }

  function bindWeaveStrip() {
    $("#weaveStrip").addEventListener("click", (event) => {
      const tab = event.target instanceof Element ? event.target.closest("[data-weave-tab]") : null;
      if (tab) selectWeave(Number(tab.dataset.weaveTab));
    });
    $("#weaveAddWeave").addEventListener("click", () => {
      if ($("#weaveAddWeave").getAttribute("aria-disabled") === "true") return;
      addWeave();
    });
    $("#weaveRemoveWeave").addEventListener("click", removeWeave);
    $("#weaveUseWeave").addEventListener("change", () => {
      writeChosenWeaveSwitches();
      armFlowColorForCurrentPattern();
      beginMetric();
      syncControls();
      if (S.unrolled) drawUnrolled(S.unrolled);
      scheduleModulation("settle");
    });
    // Like Use this weave it rides on top of the weave's own values, so a
    // texture the weave holds stays lit; the slice already knows each part's
    // widest ring, so only the path is rebuilt.
    // Stretch's choice is one of the weave's own values, as its sliders are.
    $("#weaveStretchMode").addEventListener("change", () => {
      touchPatternControl("#weaveStretchMode");
      beginMetric();
      syncControls();
      scheduleModulation("settle");
    });
    // Swell's two choices likewise.
    ["#weaveSwellMode", "#weaveSwellAxis", "#weaveTwirlMode"].forEach((selector) => {
      $(selector).addEventListener("change", () => {
        touchPatternControl(selector);
        beginMetric();
        syncControls();
        scheduleModulation("settle");
      });
    });
    $("#weaveHoldWaveCount").addEventListener("change", () => {
      writeChosenWeaveSwitches();
      beginMetric();
      syncControls();
      scheduleModulation("settle");
    });
  }

  function setWavePreset(name, { quiet = false } = {}) {
    const points = WAVE_PRESETS[name];
    if (!points) return;
    S.wavePreset = name;
    touchWeave();
    S.patternSeed = null;
    S.wave = clonePoints(points);
    S.selectedWavePoint = null;
    // Each shape brings the Sharpness it was drawn for; the potter then moves
    // the slider (requested 2026-12-10).
    setControlValue("#weaveWaveSharp", WAVE_PRESET_SHARPNESS[name] ?? 0);
    $$('[data-wave-preset]').forEach((button) => {
      button.classList.toggle("is-active", button.dataset.wavePreset === name);
    });
    syncControls();
    drawAllEditors();
    if (!quiet) scheduleModulation("settle");
  }

  let waveTransformPending = false;

  async function transformChosenWave(action, track = S.extrusionPreset) {
    if (waveTransformPending || !["invert", "reverse"].includes(action)) return;
    commitPendingWeaveEdit();
    commitLiveWeave();
    const index = S.selectedWeave;
    // Use the exact stored knots, rather than the editor's rendered samples
    // or its rounded controls. This includes fitted textures and seeded Noise.
    const source = patternObject();
    const sourceKey = sortedJson(source);
    const next = cloneJson(source);
    const entry = index === 0 ? next : next.extra_weaves[index - 1];
    const boost = ["ridge-boost", "trough-boost"].includes(track) ? track : null;
    entry.wave = entry.wave.map((point) => ({
      ...point,
      u: action === "reverse" && point.u !== 0 ? 1 - point.u : point.u,
      value: action === "invert" ? -point.value : point.value,
    })).sort((left, right) => left.u - right.u);
    // A named clay boost remains tied to the named wave feature after a
    // transform and after saving/restoring. Its explicit phase stays untouched.
    entry.name = boost || "custom";
    // A reversed wave leans the other way (requested 2026-12-10).
    if (action === "reverse" && Number(entry.settings?.wave_lean)) {
      entry.settings.wave_lean = -Number(entry.settings.wave_lean);
    }
    try {
      if (boost) {
        waveTransformPending = true;
        $$("[data-wave-action]").forEach((button) => { button.disabled = true; });
        const response = await canonicalPatternRequest(next, {
          extrusion_preset: boost,
          ...(index > 0 ? { extrusion_preset_weave: index } : {}),
        });
        const fitted = JSON.parse(response.pattern.canonical_json);
        entry.extrusion = (index === 0 ? fitted : fitted.extra_weaves[index - 1]).extrusion;
      }
      // An answer arriving after another edit or tab change cannot overwrite it.
      if (S.selectedWeave !== index || sortedJson(patternObject()) !== sourceKey) return;
      forgetWeaveView(index);
      if (index === 0) {
        setActiveTexture(null);
        S.exactPattern = cloneJson(next);
        delete S.exactPattern.extra_weaves;
        S.wave = clonePoints(entry.wave.map((point) => [point.u, point.value]));
        S.extrusion = clonePoints(entry.extrusion.map((point) => [point.u, point.value]));
        S.wavePreset = "custom";
        S.extrusionPreset = boost || S.extrusionPreset;
        setControlValue("#weaveWaveLean", Number(entry.settings?.wave_lean) || 0);
      } else {
        const record = chosenExtraWeave();
        record.entry = weaveEntryInPageOrder(entry);
        record.live = false;
        record.texture = null;
        record.wavePreset = "custom";
        record.extrusionPreset = boost || S.extrusionPreset;
        loadWeaveToControls(record);
      }
      S.selectedWavePoint = null;
      S.selectedExtrusionPoint = null;
      syncControls();
      syncPresetChips();
      syncTextureChips();
      drawAllEditors();
      beginMetric();
      weaveStateWriter?.schedule();
      invalidateExact(`${action === "invert" ? "Wave inverted" : "Wave reversed"} — updating the print.`);
      scheduleModulation("settle");
      commitPendingWeaveEdit();
      setStatus(`${action === "invert" ? "Inverted" : "Reversed"} Weave ${index + 1}`);
    } catch (error) {
      showWeaveState(
        "error",
        failureText(`That wave couldn't be ${action === "invert" ? "inverted" : "reversed"}.`, error),
        error.status,
      );
    } finally {
      waveTransformPending = false;
      $$("[data-wave-action]").forEach((button) => { button.disabled = false; });
    }
  }

  function setExtrusionPreset(name, { quiet = false } = {}) {
    if (name === "ridge-boost" || name === "trough-boost") {
      return applyEngineExtrusionPreset(name, { quiet });
    }
    const points = EXTRUSION_PRESETS[name];
    if (!points) return;
    S.extrusionPreset = name;
    touchWeave();
    S.extrusion = clonePoints(points);
    S.selectedExtrusionPoint = null;
    $$('[data-extrusion-preset]').forEach((button) => {
      button.classList.toggle("is-active", button.dataset.extrusionPreset === name);
    });
    syncControls();
    drawAllEditors();
    if (!quiet) {
      if (name !== "flat") armAutomaticFlowColor();
      scheduleModulation("settle");
    }
  }

  async function applyEngineExtrusionPreset(name, { quiet = false } = {}) {
    // Ridge boost and trough boost are wave-dependent: the engine finds
    // the active wave's crest (or trough) and parks the swell on it, so
    // the points MUST come from the engine. A local copy drifts — the
    // stale pre-2026-07-19 curve shipped from here until Pete caught the
    // boost missing his ridges (2026-07-20).
    const label = name === "trough-boost" ? "Trough boost" : "Ridge boost";
    // The boost finds the crests of the weave on screen (Weave 1 is 0).
    const weave = S.selectedWeave;
    try {
      const payload = await canonicalPatternRequest(
        patternObject(),
        weave === 0 ? { extrusion_preset: name } : { extrusion_preset: name, extrusion_preset_weave: weave },
      );
      const canonical = payload.pattern?.canonical_json;
      if (typeof canonical !== "string") {
        throw new Error("The engine sent no pattern back for the boost.");
      }
      const pattern = JSON.parse(canonical);
      // Another weave chosen while the engine answered: this answer was not for it.
      if (S.selectedWeave !== weave) return;
      const boosted = weave === 0 ? pattern : pattern.extra_weaves?.[weave - 1];
      if (!boosted) throw plainError(`${label} couldn't be made for Weave ${weave + 1}. Try again.`);
      S.extrusionPreset = name;
      touchWeave();
      S.extrusion = clonePoints(
        boosted.extrusion.map((point) => [Number(point.u), Number(point.value)]),
      );
      S.selectedExtrusionPoint = null;
      $$('[data-extrusion-preset]').forEach((button) => {
        button.classList.toggle("is-active", button.dataset.extrusionPreset === name);
      });
      syncControls();
      drawAllEditors();
      if (!quiet) {
        armAutomaticFlowColor();
        scheduleModulation("settle");
      }
    } catch (error) {
      showWeaveState("error", failureText(`${label} couldn't be made. Try again.`, error), error.status);
    }
  }

  function syncPresetChips() {
    $$('[data-wave-preset]').forEach((button) => {
      button.classList.toggle("is-active", button.dataset.wavePreset === S.wavePreset);
    });
    $$('[data-extrusion-preset]').forEach((button) => {
      button.classList.toggle("is-active", button.dataset.extrusionPreset === S.extrusionPreset);
    });
  }

  function waveIsFlat() {
    return S.wave.length > 0 && S.wave.every((point) => Math.abs(point.value) < 1e-9);
  }

  function setActiveTexture(slug, canonicalPattern = null) {
    S.texturePreset = slug || null;
    S.texturePattern = S.texturePreset && canonicalPattern
      ? JSON.parse(JSON.stringify(canonicalPattern))
      : null;
    // Weave 1's copies never hold the other weaves; they have their records.
    if (S.texturePattern) delete S.texturePattern.extra_weaves;
    if (S.texturePattern) S.exactPattern = JSON.parse(JSON.stringify(S.texturePattern));
    else if (!S.texturePreset) S.exactPattern = null;
    syncTextureChips();
  }

  async function applyTexturePreset(row) {
    try {
      beginMetric();
      // On Weave 2 or 3 a texture gives that weave its wave and nothing else.
      if (S.selectedWeave > 0) {
        applyTextureToChosenWeave(row);
        return;
      }
      // On Weave 1 it is the whole texture, as it always was, and Weaves 2
      // and 3 are carried across it the way the interior is.
      const keptWeaves = S.extraWeaves;
      // A fitted texture is a WAVE, not an interior. Its canonical pattern
      // carries no interior key at all — hollow serializes as absence — so
      // hydrating it straight through setInteriorControls checked Hollow
      // behind the artist's back: someone who chose Solid got a hollow piece
      // while this very hint reassured them their settings were untouched.
      // Carry the artist's CONTROLS across the swap, not the serialization:
      // taking this through applyInteriorSettings handed back an empty object
      // while hollow, and setInteriorControls then reset a hollow artist's
      // typed rib spacing, angle, base, cap and ramp to the engine defaults —
      // under the same hint promising nothing of theirs had moved.
      const keptInterior = interiorControlSettings();
      // Use this weave is the potter's own switch, never the texture's.
      const keptUse = $("#weaveUseWeave").checked;
      // So is Keep the same number of waves: it describes the pot's taper.
      const keptHold = $("#weaveHoldWaveCount").checked;
      const fitted = JSON.parse(row.pattern.canonical_json);
      // A texture from a print often has no floor. Don't let it open the
      // bottom of a vessel, or replace a floor the artist has adjusted.
      if (S.activeMode === "weave" && window.claylineShapeMaker?.owns(S.file)) {
        fitted.settings.bottom_layers = heldFromControls().bottom_layers;
      }
      applyCanonicalPattern(fitted, row.pattern);
      setInteriorControls(keptInterior);
      $("#weaveUseWeave").checked = keptUse;
      $("#weaveHoldWaveCount").checked = keptHold;
      S.extraWeaves = keptWeaves;
      if (keptWeaves.length) drawUnrolled(S.unrolled);
      setActiveTexture(row.slug, fitted);
      // Some textures are fitted WITH vase mode, which a filled interior cannot
      // climb. The wave still loads, but the print is no longer the fitted
      // preset, so the chip is retired by name — the same adaptation
      // applyCapabilities makes when the mesh takes vase mode away.
      // The snapshot now always names an interior — "hollow" included — so the
      // test is which interior it names, not whether the key is there.
      const vaseDropped = keptInterior.interior !== "hollow" && Boolean(fitted.settings?.z_blend);
      if (vaseDropped) setActiveTexture(null);
      syncControls();
      weaveStateWriter?.schedule();
      armFlowColorForCurrentPattern();
      invalidateExact(`${row.label} pattern loaded — updating the print.`);
      if (S.slice) scheduleModulation("settle");
      else wallHasThePattern(true);
      setStatus(`${row.label} · pattern loaded`);
      $("#weaveTextureHint").textContent = vaseDropped
        ? `${row.label} was adapted: it is fitted with vase mode, which a ${keptInterior.interior} interior cannot climb, so the fitted preset is no longer active. Its wave is loaded, and it prints with layer seams. Your flow, speed, nozzle, and ${keptInterior.interior} interior are untouched.`
        : `${row.description} ${row.provenance} Your flow, speed, nozzle, and ${keptInterior.interior} interior are untouched.`;
    } catch (error) {
      showWeaveState("error", failureText("That texture couldn't be applied.", error), error.status);
    }
  }

  async function loadTextures() {
    const container = $("#weaveTexturePresets");
    try {
      const payload = await jsonResponse(await fetch(API.textures));
      if (payload.schema !== "clayline.ui.weave-textures.v1" || !Array.isArray(payload.presets)) {
        throw plainError("The textures couldn't be loaded.");
      }
      S.textures = new Map(payload.presets.map((row) => [row.slug, row]));
      container.replaceChildren();
      payload.presets.forEach((row) => {
        const button = document.createElement("button");
        button.type = "button";
        button.dataset.texturePreset = row.slug;
        button.textContent = row.label;
        button.title = `${row.description} ${row.provenance} Sets the pattern of the weave you are on — flow, speed, and nozzle stay yours.`;
        button.addEventListener("click", () => applyTexturePreset(row));
        container.append(button);
      });
    } catch (error) {
      container.textContent = "Fitted textures unavailable";
      console.error(error);
      $("#weaveTextureHint").textContent = "The textures couldn't be loaded. Close and reopen Clayline to try again.";
    }
  }

  function extrusionIsFlat() {
    if (S.extrusion.length === 0) return false;
    const baseline = S.extrusion[0].value;
    return S.extrusion.every((point) => Math.abs(point.value - baseline) < 1e-9);
  }

  function topFollowShapesFlow() {
    return (
      $("#weaveZBlend").checked
      && $("#weaveFollowTop").checked
      && !$("#weaveLevelRim").checked
    );
  }

  function currentPatternShapesFlow() {
    // The Clay along the wall on screen prints only while its weave is
    // switched on, Weave 1's as much as Weave 2's or 3's.
    const shownClayPrints = $("#weaveUseWeave").checked;
    return (
      !extrusionIsFlat()
      || (shownClayPrints && (
        Math.abs(numberValue("#weaveFlowLobes", 0)) > 1e-9
        || Math.abs(numberValue("#weaveFlowCoves", 0)) > 1e-9
      ))
      || topFollowShapesFlow()
      || otherWeavesShapeClay()
      || S.images.some((image) => image.enabled !== false && (
        Math.abs((image.flow_lobes ?? 1) - 1) > 1e-9
        || Math.abs((image.flow_coves ?? 1) - 1) > 1e-9
        || !curveIsFlat(image.extrusion || [{ value: 1 }, { value: 1 }])
      ))
    );
  }

  function armFlowColorForCurrentPattern() {
    if (currentPatternShapesFlow()) armAutomaticFlowColor();
  }

  function curvatureOffsetLabel(value, kind) {
    const amount = Math.round(Math.abs(value) * 100);
    if (amount === 0) return "unchanged";
    if (kind === "wave") return value < 0 ? `${amount}% shallower` : `${amount}% deeper`;
    return value < 0 ? `${amount}% less clay` : `${amount}% more clay`;
  }

  function topFollowSlopeAngle(multiplier) {
    const layerHeight = numberValue("#weaveLayerHeight");
    const beadWidth = numberValue("#weaveBeadWidth");
    if (
      !Number.isFinite(layerHeight)
      || layerHeight <= 0
      || !Number.isFinite(beadWidth)
      || beadWidth <= 0
    ) return null;
    return Math.atan(multiplier * layerHeight / beadWidth) * 180 / Math.PI;
  }

  function syncTopFollowSlopeControl() {
    const control = $("#weaveTopFollowSlope");
    const multiplier = numberValue("#weaveTopFollowSlope", 1);
    const enabled = (
      !$("#weaveZBlend").disabled
      && $("#weaveZBlend").checked
      && $("#weaveFollowTop").checked
      && !$("#weaveLevelRim").checked
    );
    const disabledReason = (
      "Available when Vase mode and Z-blend are on and Finish with a level rim is off."
    );
    setDependencyDisabled("#weaveTopFollowSlope", !enabled, disabledReason);
    $("#weaveTopFollowSlopeOutput").textContent = `${multiplier.toFixed(2)}×`;
    const angle = topFollowSlopeAngle(multiplier);
    const angleText = angle === null ? null : `a climb of at most ${angle.toFixed(0)}°`;
    const hint = $("#weaveTopFollowSlopeHint");
    hint.classList.toggle("is-caution", multiplier > 1);
    hint.textContent = multiplier > 1
      ? `${multiplier.toFixed(2)}× allows ${angleText || "a steeper climb than usual"}. Less clay holds it up, so test a short rim before a full print.`
      : angleText
        ? `1.00× keeps the coil to ${angleText}, the usual climb for this coil and layer height.`
        : "1.00× is the usual climb for this coil and layer height.";
    control.setAttribute("aria-valuetext", `${multiplier.toFixed(2)} times reach`);
  }

  function renderZBlendReachReadout(crownFinish) {
    const readout = $("#weaveZBlendReachReadout");
    const requested = Number(crownFinish?.requested_relief_mm);
    const reached = Number(crownFinish?.reached_relief_mm);
    if (!crownFinish?.applied || !Number.isFinite(requested) || !Number.isFinite(reached)) {
      readout.classList.remove("is-caution");
      readout.textContent = (
        "Slice a split-top form to measure how much rim relief the continuous coil can reach."
      );
      return;
    }
    const remaining = Math.max(0, requested - reached);
    const ghosted = crownFinish.ghosted_unsupported === true || remaining > 0.005;
    readout.classList.toggle("is-caution", ghosted);
    readout.textContent = ghosted
      ? `Reaches ${reached.toFixed(1)} of ${requested.toFixed(1)} mm of rim relief · the remaining ${remaining.toFixed(1)} mm stays visible as the faded source-form ghost.`
      : `Reaches ${reached.toFixed(1)} of ${requested.toFixed(1)} mm of rim relief · the whole rim is within what the coil can climb at this reach.`;
  }

  // The Interior section's own truth: which conditional block is showing, the
  // millimetres a rib spacing actually buys, the ramp's honest dependency on
  // Cap layers, and the two directions in which the interior and vase mode
  // lock each other out. Bottom layers itself belongs to
  // syncBottomAvailability, which weighs the interior against the slice and
  // the print range in one place.
  function supportControls(attribute) {
    return $$(`[data-support-${attribute}]`, $("#weaveSupports"));
  }

  function supportDiagnosticSet(analysis = S.supportAnalysis, blocked = Boolean(S.supportError)) {
    const failures = blocked ? (analysis?.actual_generated_diagnostics || []).filter((span) =>
      span.reason === "missing_foundation" || span.reason === "unresolved_contact" || span.unresolved) : [];
    return {
      diagnostics: failures.length ? failures : analysis?.diagnostics || [],
      reference: !failures.length && ["underlying_form_without_weaves", "original_mesh_external"].includes(analysis?.warning_basis),
    };
  }

  function supportDiagnostic() {
    return supportDiagnosticSet().diagnostics[S.supportSpanIndex] || null;
  }

  function supportWallPoint(moveIndex) {
    const row = S.exactResult?.trace?.moves?.[moveIndex];
    if (!row || row[3] !== 1 || (row[9] && row[9] !== "wall")) return null;
    const point = row.slice(0, 3);
    return point.every(Number.isFinite) ? point : null;
  }

  function supportDiagnosticsUseReference() {
    return supportDiagnosticSet().reference;
  }

  function diagnosticWallPoint(diagnostic) {
    if (!diagnostic || diagnostic.role !== "wall") return null;
    if (supportDiagnosticsUseReference()) {
      return [diagnostic.point, diagnostic.end].find(isSupportPoint) || null;
    }
    return supportWallPoint(diagnostic.end_move);
  }

  function isSupportPoint(point) {
    return Array.isArray(point) && point.length === 3 && point.every(Number.isFinite);
  }

  function supportPreview(payload) {
    const curtainMoves = new Map();
    let hasSupportPath = false;
    const moves = payload?.trace?.moves || [];
    moves.forEach((row, index) => {
      if (row[3] !== 1 || !row[9]?.startsWith("support_")) return;
      hasSupportPath = true;
      const id = row[10];
      if (row[9] !== "support_curtain" || !id) return;
      const point = row.slice(0, 3);
      if (!isSupportPoint(point)) return;
      const preceding = moves[index - 1]?.slice(0, 3);
      const start = isSupportPoint(preceding) ? preceding : point;
      const curtain = curtainMoves.get(id);
      if (!curtain) {
        curtainMoves.set(id, { index, point,
          min: point.map((coordinate, axis) => Math.min(coordinate, start[axis])),
          max: point.map((coordinate, axis) => Math.max(coordinate, start[axis])),
        });
        return;
      }
      for (let axis = 0; axis < 3; axis += 1) {
        curtain.min[axis] = Math.min(curtain.min[axis], point[axis], start[axis]);
        curtain.max[axis] = Math.max(curtain.max[axis], point[axis], start[axis]);
      }
      if (point[2] > curtain.point[2]) {
        curtain.index = index;
        curtain.point = point;
      }
    });
    const guides = (payload?.support_guides || []).flatMap(({ id, sections }) => {
      if (!id || !Array.isArray(sections) || (!S.supportError && curtainMoves.has(id))) return [];
      const usable = sections.filter((section) =>
        Array.isArray(section) && section.length === 2 && section.every(isSupportPoint));
      return usable.length ? [{ id, sections: usable }] : [];
    });
    return { guides, curtainMoves, hasSupportPath };
  }

  function updateSupportLegend() {
    const { guides, hasSupportPath } = S.supportPreview;
    const hasNeeds = Boolean(S.supportAnalysis?.diagnostics?.length);
    const showNeeds = $("#weaveShowSupportNeeds").checked;
    const showClay = supportColorsRequested() && hasSupportPath;
    $("#weaveSupportLegendNeeds").hidden = !hasNeeds;
    $("#weaveSupportWarningsToggle").setAttribute("aria-pressed", String(showNeeds));
    $("#weaveSupportWarningsToggle").title = `${showNeeds ? "Hide" : "Show"} overhang warnings (red dots)`;
    $("#weaveSupportWarningsLabel").textContent = `Overhang dots ${showNeeds ? "on" : "off"}`;
    $("#weaveSupportLegendClay").hidden = !showClay;
    $("#weaveSupportLegendClayLabel").textContent = S.supportError
      ? "Supports not built"
      : "Added support clay";
    $("#weaveSupportLegendGuide").hidden = !guides.length;
    $("#weaveSupportLegend").hidden = !(hasNeeds || showClay || guides.length);
    $("#weavePreviewTruth").textContent = S.supportError
      ? "Supports could not be built. Nothing to download yet."
      : guides.length ? "Dashed lines show where curtains will go."
      : "This is the path your printer will follow.";
  }

  function updateSupportMarkers() {
    const diagnostics = S.supportAnalysis?.diagnostics || [];
    const points = $("#weaveShowSupportNeeds").checked
      ? diagnostics.flatMap((span) => [span.start, span.end].filter(isSupportPoint))
      : [];
    window.claylineViewport3d?.setSupportWarnings?.(points);
    updateSupportLegend();
  }

  function restoreSupportDisplay() {
    const state = window.ClaylineStudioState;
    const saved = state?.loadMode(state.settingsStorage(window), "weave_display", (row) =>
      row?.schema === "clayline.weave-display.v1" && typeof row.show_span_warnings === "boolean");
    if (saved) $("#weaveShowSupportNeeds").checked = saved.show_span_warnings;
    updateSupportMarkers();
  }

  function setSupportNeedsVisible(visible) {
    $("#weaveShowSupportNeeds").checked = visible;
    updateSupportMarkers();
    const state = window.ClaylineStudioState;
    state?.saveMode(state.settingsStorage(window), "weave_display", {
      schema: "clayline.weave-display.v1", show_span_warnings: visible,
    });
  }

  function updateSupportGuides() {
    window.claylineViewport3d?.setSupportGuides?.(S.supportPreview.guides, S.supportPlacementId);
  }

  function supportCurtainLocation() {
    const selected = chosenSupportCurtain();
    if (!selected?.enabled) return null;
    const { curtainMoves, guides } = S.supportPreview;
    const printed = curtainMoves.get(selected.id);
    const guide = guides.find(({ id }) => id === selected.id);
    if (guide && (S.supportError || !printed)) {
      const points = guide.sections.flat();
      const min = [0, 1, 2].map((axis) => Math.min(...points.map((point) => point[axis])));
      const max = [0, 1, 2].map((axis) => Math.max(...points.map((point) => point[axis])));
      return { point: points.at(-1), min, max };
    }
    return printed || null;
  }

  function locateSupportCurtain() {
    const location = supportCurtainLocation();
    if (!location) return;
    setPlacementView(false);
    if (Number.isInteger(location.index)) window.claylineScrubber?.locate(location.index);
    const center = location.min.map((coordinate, axis) => (coordinate + location.max[axis]) / 2);
    const span = Math.max(...location.min.map((coordinate, axis) => location.max[axis] - coordinate));
    window.claylineViewport3d?.focusTracePoint?.(center, span);
    window.claylineScrubber?.pulseAt?.(...location.point);
  }

  function updateSupportCurtainReadout() {
    const selected = chosenSupportCurtain();
    const readout = $("#weaveSupportCurtainDimensions");
    // Supports that could not be built have no height to give.
    const curtain = S.supportError ? null : S.supportPreview.curtainMoves.get(selected?.id);
    const bedZ = S.supportAnalysis?.bead_model?.bed_z_mm || 0;
    readout.hidden = !selected?.enabled;
    if (!selected?.enabled) return;
    if (!curtain) {
      const provisional = currentSupportEstimate() === S.supportAnalysis
        && !S.exactResult?.support_analysis;
      readout.textContent = S.supportAnalysis && !provisional && !S.supportError
        ? "No clay was laid for this one."
        : "Its height shows once the path is built.";
      return;
    }
    readout.textContent = `Reaches ${window.claylineUnits.fmt(curtain.max[2] - bedZ, 1)}.`;
  }

  function renderSupportInspection(status, count, unresolved) {
    const section = $("#weaveSupportInspection");
    const blocked = Boolean(S.supportError);
    section.hidden = !S.slice || !(S.supports.enabled || count || unresolved || blocked);
    section.classList.toggle("is-refused", blocked);
    $("#weaveSupportInspectionTitle").textContent = blocked ? "Supports could not be built"
      : unresolved ? "Supports could not be checked" : "Supports";
    $("#weaveSupportInspectionStatus").textContent = status;
  }

  function renderSupportDiagnostic() {
    const span = supportDiagnostic();
    $("#weaveSupportDiagnostic").hidden = !span;
    if (!span) return;
    const total = supportDiagnosticSet().diagnostics.length;
    $("#weaveSupportSpanIndex").textContent = `${S.supportSpanIndex + 1} / ${total}`;
    $("#weaveSupportPrevious").disabled = S.supportSpanIndex <= 0;
    $("#weaveSupportNext").disabled = S.supportSpanIndex >= total - 1;
    $("#weaveSupportLocate").disabled = !Array.isArray(span.end);
    const limit = S.supportAnalysis.threshold_fraction;
    const lean = Number.isFinite(span.max_unsupported_fraction)
      ? `Leans out ${Math.round(span.max_unsupported_fraction * 100)}% here.`
        + (Number.isFinite(limit) ? ` Your limit is ${Math.round(limit * 100)}%.` : "")
      : "Could not measure the lean here.";
    $("#weaveSupportDiagnosticMessage").textContent = String(span.role || "").startsWith("support_")
      ? "Support clay here has too little under it." : lean;
    const point = Array.isArray(span.point) ? supportCoordinates(span.point)
      : Array.isArray(span.end) ? supportCoordinates(span.end) : "";
    const length = Number.isFinite(span.length_mm) ? `${window.claylineUnits.fmt(span.length_mm, 1)} long` : "";
    $("#weaveSupportDiagnosticLocation").textContent = [point, length].filter(Boolean).join(" · ");
  }

  function locateSupportDiagnostic() {
    const span = supportDiagnostic();
    if (!Array.isArray(span?.end)) return;
    setPlacementView(false);
    if (!supportDiagnosticsUseReference() && Number.isInteger(span.end_move)) {
      window.claylineScrubber?.locate(span.end_move);
    }
    const point = span.point || span.end;
    window.claylineViewport3d?.focusTracePoint?.(point);
    window.claylineScrubber?.pulseAt?.(...point);
  }

  function stepSupportDiagnostic(delta) {
    const last = (supportDiagnosticSet().diagnostics.length || 1) - 1;
    S.supportSpanIndex = Math.max(0, Math.min(last, S.supportSpanIndex + delta));
    renderSupportDiagnostic();
    syncSupportPickControls();
    locateSupportDiagnostic();
  }

  function clearSupportResult() {
    cancelSupportPick();
    S.supportAnalysis = null;
    S.supportError = "";
    S.supportSpanIndex = 0;
    renderSupportResult(null);
  }

  function supportEstimateRequest() {
    const baseEnabled = S.supports.enabled && S.supports.foot.enabled;
    const curtainsEnabled = S.supports.enabled && activeSupportCurtains() > 0;
    const baseThreshold = S.supports.base_max_unsupported_fraction;
    const curtainThreshold = S.supports.curtain_max_unsupported_fraction;
    return {
      slice_id: S.slice?.slice_id || S.slice?.id,
      threshold: baseEnabled ? (curtainsEnabled ? Math.min(baseThreshold, curtainThreshold) : baseThreshold) : curtainThreshold,
      base_threshold: baseThreshold,
      curtain_threshold: curtainThreshold,
      base_enabled: baseEnabled,
      curtains_enabled: curtainsEnabled,
      layer_range: S.supports.enabled && S.rangeAutoIslandStop ? null : rangePayload(),
    };
  }

  function currentSupportEstimate() {
    if (!S.slice || S.sliceDirty) return null;
    return S.supportEstimate?.key === JSON.stringify(supportEstimateRequest())
      ? S.supportEstimate.analysis : null;
  }

  function requestSupportEstimate() {
    if (!S.slice || S.sliceDirty) return;
    const request = supportEstimateRequest();
    const key = JSON.stringify(request);
    if (currentSupportEstimate()) {
      // Returning to a cached threshold still replaces the in-flight edit.
      // Stop that obsolete worker before the cached value releases a build.
      if (S.supportEstimateKey && S.supportEstimateKey !== key) {
        abortStage("supportAnalysis");
        S.sequence.supportAnalysis += 1;
        S.supportEstimateKey = null;
        S.supportEstimatePromise = null;
        S.supportEstimateWorkId = null;
      }
      return;
    }
    if (S.supportEstimateKey === key) return S.supportEstimatePromise;
    const { controller, sequence } = newStage("supportAnalysis");
    S.supportEstimateKey = key;
    const workId = `${S.workClientId}-mesh-${sequence}`;
    S.supportEstimateWorkId = workId;
    const pending = (async () => {
      try {
        const payload = await jsonResponse(await fetch(API.supportAnalysis, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...request, work_id: workId }), signal: controller.signal,
        }));
        if (sequence !== S.sequence.supportAnalysis || controller.signal.aborted
          || key !== JSON.stringify(supportEstimateRequest()) || !S.slice || S.sliceDirty) return;
        S.supportEstimate = { key, analysis: payload.analysis };
        // A late estimate must never replace the completed route's inspection.
        // This request neither makes a print path nor enables its Download.
        if (!S.exactResult?.support_analysis) renderSupportResult(S.exactResult);
      } catch (_error) {
        // The full path check owns errors/recovery. A failed quick estimate
        // must not cancel that independent work or erase its completed result.
      } finally {
        if (sequence === S.sequence.supportAnalysis) {
          S.supportEstimateKey = null;
          S.supportEstimatePromise = null;
          S.supportEstimateWorkId = null;
          S.controllers.supportAnalysis = null;
        }
      }
    })();
    S.supportEstimatePromise = pending;
    return pending;
  }

  function renderSupportResult(payload) {
    const estimate = payload?.support_analysis == null ? currentSupportEstimate() : null;
    const analysis = payload?.support_analysis ?? estimate;
    const supportError = typeof payload?.support_error === "string" ? payload.support_error : "";
    if (S.supportAnalysis !== analysis || S.supportError !== supportError) {
      const diagnostics = supportDiagnosticSet(analysis, Boolean(supportError)).diagnostics;
      const routeFailure = supportError
        ? diagnostics.findIndex((span) => span.reason === "missing_foundation" || span.unresolved)
        : -1;
      S.supportSpanIndex = Math.max(0, routeFailure);
    }
    S.supportError = supportError;
    S.supportAnalysis = analysis;
    S.supportPreview = supportPreview(payload);
    const count = analysis?.diagnostics?.length || 0;
    const totalCount = analysis?.diagnostic_count || count;
    const unresolved = supportReviewState({ support_analysis: analysis }) === "unresolved";
    const leansOut = (still) => (totalCount === 1
      ? `1 place ${still}leans out past your limit.`
      : `${totalCount} places ${still}lean out past your limit.`);
    // The rail counts what leans out. The inspector says what is left once
    // the supports are part of the path.
    let status = S.slice ? "Looking for what leans out…" : "Slice the form to see what leans out.";
    let inspection = status;
    if (S.supportError) {
      status = S.supportError;
      inspection = status;
    } else if (unresolved) {
      status = "Could not measure the lean on this form.";
      inspection = status;
    } else if (analysis) {
      status = totalCount ? leansOut("") : "Nothing leans out past your limit.";
      inspection = status;
      if (!estimate && totalCount) {
        inspection = leansOut(S.supports.enabled ? "still " : "")
          + (S.supports.enabled && activeSupportCurtains() > 0 ? " Curtains hold only what they touch." : "");
      }
      if (!estimate && analysis.targets_met === false) {
        const short = "A curtain does not reach everything it was placed for.";
        inspection = totalCount ? `${short} ${inspection}` : short;
      }
    }
    $("#weaveSupportStatus").textContent = status;
    $("#weaveSupportStatus").classList.toggle("is-refused", Boolean(S.supportError));
    const added = $("#weaveSupportAdded");
    const additions = [];
    if (analysis?.added_volume_ml > 0) additions.push(`${analysis.added_volume_ml.toFixed(1)} mL of clay`);
    if (analysis?.added_time_seconds > 0) additions.push(formatDuration(analysis.added_time_seconds));
    added.textContent = additions.length ? `Supports add ${additions.join(" and ")}.` : "";
    added.hidden = !additions.length || !S.supports.enabled || Boolean(S.supportError);
    $("#weaveSupportColorRow").hidden = !S.supportPreview.hasSupportPath;
    renderSupportInspection(inspection, totalCount, unresolved);
    renderSupportDiagnostic();
    updateSupportCurtainReadout();
    updateSupportMarkers();
    updateSupportGuides();
    syncSupportPickControls();
  }

  function supportValueAt(record, path) {
    return path.split(".").reduce((value, key) => value?.[key], record);
  }

  function setSupportValueAt(record, path, value) {
    const [group, key] = path.split(".");
    if (key === undefined) record[group] = value;
    else if (group === "anchor") record.anchor = value === null ? null : { [key]: value };
    else record[group][key] = value;
  }

  function writeSupportControl(control, value) {
    if (control.type === "checkbox") control.checked = value === true;
    else if (value == null) control.value = "";
    else if (control.dataset.unit === "mm") {
      const units = window.claylineUnits;
      control.value = String(units.roundDisplay(units.fromMm(value)));
    } else {
      const factor = Number(control.dataset.supportFactor || 1);
      control.value = factor === 1 ? String(value) : String(Number((value * factor).toFixed(5)));
    }
  }

  function readSupportControl(control, fallback) {
    if (control.type === "checkbox") return control.checked;
    if (control.tagName === "SELECT") return control.value;
    if (control.value === "") return control.placeholder === "Auto" ? null : fallback;
    const number = Number(control.value);
    if (!Number.isFinite(number)) return fallback;
    const clamped = Math.max(control.min === "" ? -Infinity : Number(control.min),
      Math.min(control.max === "" ? Infinity : Number(control.max), number));
    const value = control.step === "1" ? Math.round(clamped) : clamped;
    if (control.dataset.unit === "mm") return window.claylineUnits.toMm(value);
    return value / Number(control.dataset.supportFactor || 1);
  }

  function repeatedCurtainId(index) {
    return `repeated-${index + 1}`;
  }

  function supportCurtains(settings = S.supports) {
    const overrides = new Map(settings.placements.map((row) => [row.id, row]));
    const repeated = settings.repeated_curtains;
    const rows = repeated.enabled
      ? Array.from({ length: repeated.count }, (_, index) => {
        const id = repeatedCurtainId(index);
        return overrides.get(id) || curtainPlacement(id, "repeated");
      })
      : [];
    return rows.concat(settings.placements.filter((row) => row.origin === "local"));
  }

  function activeSupportCurtains(settings = S.supports) {
    return supportCurtains(settings).filter((row) => row.enabled).length;
  }

  function chosenSupportCurtain() {
    return supportCurtains().find((row) => row.id === S.supportPlacementId) || null;
  }

  function setSupportCurtain(settings, row) {
    const index = settings.placements.findIndex((placement) => placement.id === row.id);
    if (index === -1) settings.placements.push(row);
    else settings.placements[index] = row;
  }

  function supportCurtainName(row) {
    const number = row.id.split("-").at(-1);
    return row.origin === "local" ? `Local support ${number}` : `Curtain ${number}`;
  }

  function syncSupportSettings({ force = false } = {}) {
    const settings = S.supports;
    supportControls("setting").forEach((control) => {
      if (!force && control === document.activeElement && control.type === "number") return;
      const path = control.dataset.supportSetting;
      const value = supportValueAt(settings, path);
      writeSupportControl(control, path.endsWith(".enabled") ? settings.enabled && value : value);
    });
    $("#weaveSupportRepeatedOptions").hidden = !(settings.enabled && settings.repeated_curtains.enabled);
    const rows = supportCurtains(settings);
    // With the base on, curtains only show above it when their number is the
    // lower of the two: at the base's number they end where the base ends.
    const buried = settings.enabled && settings.foot.enabled && rows.some((row) => row.enabled)
      && settings.curtain_max_unsupported_fraction >= settings.base_max_unsupported_fraction;
    $("#weaveSupportThresholdHint").textContent = buried
      ? "At the base's number, curtains end where the base ends. Lower carries them higher."
      : "Lower carries the curtains higher up the piece.";
    const select = $("#weaveSupportPlacement");
    const signature = JSON.stringify(rows.map((row) => [row.id, row.enabled]));
    if (select.dataset.supportRows !== signature) {
      select.replaceChildren(...rows.map((row) => {
        const option = document.createElement("option");
        option.value = row.id;
        option.textContent = supportCurtainName(row) + (row.enabled ? "" : " · off");
        return option;
      }));
      select.dataset.supportRows = signature;
    }
    if (!rows.some((row) => row.id === S.supportPlacementId)) {
      S.supportPlacementId = rows[0]?.id || "";
    }
    select.value = S.supportPlacementId;
    const chosen = chosenSupportCurtain();
    // The picker is for local supports: radial curtains alone need no choosing.
    const hasLocal = rows.some((row) => row.origin === "local");
    // With Advanced open, any curtain can be chosen and set by hand.
    const choosing = hasLocal || $("#weaveSupportAdvanced").open;
    $("#weaveSupportPlacementField").hidden = !settings.enabled || !chosen || !choosing;
    $("#weaveSupportPlacementOptions").hidden = !settings.enabled || !chosen || !choosing;
    $("#weaveSupportAdvancedPlacement").hidden = !settings.enabled || !chosen;
    if (chosen) {
      $("#weaveSupportRemove").hidden = chosen.origin !== "local";
      $("#weaveSupportFractionField").hidden = chosen.origin !== "repeated";
      supportControls("placement").forEach((control) => {
        if (!force && control === document.activeElement && control.type === "number") return;
        writeSupportControl(control, supportValueAt(chosen, control.dataset.supportPlacement));
      });
    }
    updateSupportCurtainReadout();
    syncSupportPickControls();
  }

  function supportCoordinates(point) {
    return ["X", "Y", "Z"].map((axis, index) =>
      `${axis} ${window.claylineUnits.fmt(point[index], 1)}`).join(" · ");
  }

  function syncSupportPickControls() {
    const canPick = Array.isArray(S.exactResult?.trace?.moves) && Boolean(window.claylineViewport3d);
    const atActiveLimit = activeSupportCurtains() >= SUPPORT_CURTAIN_LIMIT;
    const atPlacementLimit = S.supports.placements.length >= 2 * SUPPORT_CURTAIN_LIMIT;
    const available = !atActiveLimit && !atPlacementLimit;
    const add = $("#weaveSupportAddLocal");
    $("#weaveSupportLocateCurtain").disabled = !supportCurtainLocation();
    add.disabled = !canPick || !available;
    add.setAttribute("aria-pressed", String(S.supportPick?.kind === "add"));
    add.classList.toggle("is-active", S.supportPick?.kind === "add");
    $("#weaveSupportAddAtSpan").hidden = !available || !diagnosticWallPoint(supportDiagnostic());
    // A sliced form whose path is still building says so in the status line.
    $("#weaveSupportPickHint").textContent = S.supportPickMessage
      || (available ? (!S.slice || S.sliceDirty ? "Slice the form first." : "")
        : SUPPORT_LIMIT_MESSAGE);
    $("#weaveToolpathHost")?.classList.toggle("is-picking-support", Boolean(S.supportPick));
  }

  function cancelSupportPick() {
    if (!S.supportPick) return;
    S.supportPick = null;
    S.supportPickMessage = "";
    syncSupportPickControls();
  }

  function beginSupportPick(kind) {
    if (S.supportPick?.kind === kind) {
      cancelSupportPick();
      return;
    }
    cancelLayFlat();
    setPlacementView(false);
    S.supportPick = { kind, id: S.supportPlacementId };
    S.supportPickMessage = "Click the wall where it needs holding up. Esc cancels.";
    syncSupportPickControls();
  }

  function supportAnchor(point) {
    const bounds = activeWorkBounds();
    const center = S.mesh?.placement_center_mm || (bounds
      ? [(bounds.minX + bounds.maxX) / 2, (bounds.minY + bounds.maxY) / 2]
      : [0, 0]);
    const x = point[0] - center[0] - numberValue("#weaveOffsetX", 0);
    const y = point[1] - center[1] - numberValue("#weaveOffsetY", 0);
    const angle = numberValue("#weaveRotate", 0) * Math.PI / 180;
    const round = (value) => Number(value.toFixed(6));
    const source = S.mesh?.source_sha256;
    return {
      x_mm: round(x * Math.cos(angle) + y * Math.sin(angle)),
      y_mm: round(y * Math.cos(angle) - x * Math.sin(angle)),
      z_mm: round(point[2]),
      ...(source ? { source_sha256: source } : {}),
    };
  }

  function attachSupportCurtain(point, pick) {
    if (pick.kind === "add") {
      const ids = new Set(S.supports.placements.map((row) => row.id));
      let number = 1;
      while (ids.has(`local-${number}`)) number += 1;
      const id = `local-${number}`;
      const row = curtainPlacement(id, "local", { anchor: supportAnchor(point) });
      S.supportPlacementId = id;
      changeSupportSettings((settings) => setSupportCurtain(settings, row), { automatic: true, scope: "curtain" });
    } else {
      const selected = chosenSupportCurtain();
      if (!selected || selected.id !== pick.id) return;
      const row = curtainPlacement(selected.id, selected.origin, selected);
      row.anchor = supportAnchor(point);
      changeSupportSettings((settings) => setSupportCurtain(settings, row), { automatic: true, scope: "curtain" });
    }
    commitWeaveStep();
  }

  function changeSupportSettings(edit, { automatic = false, scope = "all" } = {}) {
    const previous = S.supports;
    const next = supportSettings(S.supports);
    if (automatic && !previous.enabled) {
      next.foot.enabled = false;
      next.repeated_curtains.enabled = false;
      next.placements = [];
    }
    edit(next);
    // Main controls ask the planner to size supports. Appearance and
    // Advanced edits preserve any explicitly chosen manual geometry.
    if (automatic && scope !== "curtain") {
      next.foot.extent_mode = "auto";
    }
    if (automatic && scope !== "base") {
      next.repeated_curtains.extent_mode = "auto";
      next.repeated_curtains.top_height_mm = null;
      next.placements = next.placements.map((row) => ({
        ...row, reach_mm: null, top_height_mm: null, thickness_mm: null,
        automatic_fields: [...new Set([...row.automatic_fields, "reach_mm", "top_height_mm", "thickness_mm"])],
      }));
    }
    next.enabled = (previous.enabled || automatic) && (next.foot.enabled
      || next.repeated_curtains.enabled || next.placements.some((row) => row.enabled));
    if (activeSupportCurtains(next) > SUPPORT_CURTAIN_LIMIT) {
      S.supportPickMessage = SUPPORT_LIMIT_MESSAGE;
      syncSupportSettings({ force: true });
      return;
    }
    cancelSupportPick();
    S.supportPickMessage = "";
    S.supports = next;
    if (next.enabled !== previous.enabled) syncAutomaticIslandRangeForPattern();
    syncSupportSettings({ force: true });
    if (JSON.stringify(next) === JSON.stringify(previous)) return;
    beginMetric();
    scheduleModulation("settle");
    if (S.slice) setStatus("Building supports…", "transient");
  }

  function bindSupportControls() {
    restoreSupportDisplay();
    supportControls("setting").forEach((control) => {
      control.addEventListener("change", () => {
        const path = control.dataset.supportSetting;
        const value = readSupportControl(control, supportValueAt(S.supports, path));
        const automatic = !control.closest("#weaveSupportAdvanced") && !path.startsWith("style.");
        changeSupportSettings((settings) => {
          setSupportValueAt(settings, path, value);
          if (automatic && ["repeated_curtains.enabled", "repeated_curtains.count"].includes(path)) {
            settings.repeated_curtains.distribution = "angular";
            settings.repeated_curtains.offset = 0;
            settings.placements = settings.placements.filter((row) => row.origin === "local");
          }
          if (!automatic && ["foot.extra_width_mm", "foot.height_mm"].includes(path)) settings.foot.extent_mode = "manual";
          if (!automatic && ["repeated_curtains.reach_mm", "repeated_curtains.top_height_mm", "repeated_curtains.thickness_mm"].includes(path)) {
            settings.repeated_curtains.extent_mode = "manual";
          }
        }, { automatic, scope: path.startsWith("foot.") || path === "base_max_unsupported_fraction" ? "base" : "curtain" });
      });
    });
    supportControls("placement").forEach((control) => {
      control.addEventListener("change", () => {
        const selected = chosenSupportCurtain();
        if (!selected) return;
        const path = control.dataset.supportPlacement;
        const row = curtainPlacement(selected.id, selected.origin, selected);
        const value = readSupportControl(control, supportValueAt(row, path));
        setSupportValueAt(row, path, value);
        row.automatic_fields = row.automatic_fields.filter((field) => field !== path);
        changeSupportSettings((settings) => setSupportCurtain(settings, row));
      });
    });
    $("#weaveSupportPlacement").addEventListener("change", (event) => {
      cancelSupportPick();
      S.supportPlacementId = event.target.value;
      syncSupportSettings();
      updateSupportGuides();
    });
    $("#weaveSupportRemove").addEventListener("click", () => {
      changeSupportSettings((settings) => {
        settings.placements = settings.placements.filter((row) => row.id !== S.supportPlacementId);
      }, { automatic: true, scope: "curtain" });
    });
    $("#weaveSupportAddLocal").addEventListener("click", () => beginSupportPick("add"));
    $("#weaveSupportAdvanced").addEventListener("toggle", () => syncSupportSettings());
    $("#weaveSupportLocateCurtain").addEventListener("click", locateSupportCurtain);
    $("#weaveSupportInspectSpan").addEventListener("click", locateSupportDiagnostic);
    $("#weaveSupportInspectCurtain").addEventListener("click", locateSupportCurtain);
    $("#weaveSupportInspectSettings").addEventListener("click", () => {
      $("#weaveSupports").scrollIntoView({ block: "start" });
      $("#weaveSupportThreshold").focus({ preventScroll: true });
    });
    $("#weaveSupportAddAtSpan").addEventListener("click", () => {
      const point = diagnosticWallPoint(supportDiagnostic());
      if (point) attachSupportCurtain(point, { kind: "add" });
    });
    $("#weaveShowSupportNeeds").addEventListener("change", (event) => setSupportNeedsVisible(event.target.checked));
    $("#weaveSupportWarningsToggle").addEventListener("click", () =>
      setSupportNeedsVisible(!$("#weaveShowSupportNeeds").checked));
    $("#weaveSupportColors").addEventListener("change", () => {
      recolorWeaveTrace();
      window.claylineScrubber?.setSupportColors?.(supportColorsRequested());
      updateSupportLegend();
    });
    $("#weaveSupportPrevious").addEventListener("click", () => stepSupportDiagnostic(-1));
    $("#weaveSupportNext").addEventListener("click", () => stepSupportDiagnostic(1));
    $("#weaveSupportLocate").addEventListener("click", locateSupportDiagnostic);
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") cancelSupportPick();
    });
    const host = $("#weaveToolpathHost");
    let start = null;
    host.addEventListener("pointerdown", (event) => {
      start = [event.clientX, event.clientY];
    }, true);
    host.addEventListener("click", (event) => {
      const pick = S.supportPick;
      if (!pick || !start || Math.hypot(event.clientX - start[0], event.clientY - start[1]) > 6) return;
      const viewportIndex = window.claylineViewport3d?.pickTracePoint(event);
      const point = supportWallPoint(viewportIndex == null ? -1 : viewportIndex - 1);
      if (!point) {
        S.supportPickMessage = "Click on the wall itself.";
        syncSupportPickControls();
        return;
      }
      attachSupportCurtain(point, pick);
    });
  }

  function syncInteriorControls() {
    const interior = interiorValues();
    const fills = interior.interior !== "hollow";
    $("#weaveSolidBlock").hidden = interior.interior !== "solid";
    $("#weaveInfillBlock").hidden = interior.interior !== "infill";
    $("#weaveInteriorHint").textContent = interior.interior === "solid"
      ? "Dense on every layer, for small pieces like a lid. Heavy: check the wet weight."
      : interior.interior === "infill"
        ? "Sparse ribs that stack into supports, so a big piece dries evenly."
        : "Just the wall, nothing inside.";
    // A filled interior on a model that is hollow inside fills only the wall
    // around the hollow; the one switch that changes that sits right above.
    const hollowLayers = new Set(
      (S.slice?.centerline?.rings || []).filter((ring) => ring.hole).map((ring) => ring.layer),
    ).size;
    $("#weaveHollowNotice").hidden = !(fills && S.hollows !== "ignore" && hollowLayers > 0);

    // A rib spacing's real size comes from the sliced coil width, never from
    // the coil-width control, which may already hold the artist's next,
    // unsliced edit — the rule the viewport already follows.
    const beadWidth = Number(S.slice?.centerline?.meta?.bead_width);
    const spacingKnown = Number.isFinite(beadWidth)
      && beadWidth > 0
      && Number.isFinite(interior.spacingBeads);
    // units.fmt follows the studio's mm/in toggle, so neither branch may name
    // a unit of its own: the fallback promised millimetres while the toggle
    // could already be showing inches.
    const units = window.claylineUnits;
    // The TYPED number, not the clamped one interiorValues hands the request:
    // `min` stops the spinner and not the keyboard, so a typed 1.05 prints at
    // the floor and the artist is told which number their clay actually gets.
    const typedSpacing = numberValue("#weaveInfillSpacing", 3);
    const belowFloor = Number.isFinite(typedSpacing) && typedSpacing <= RIB_SPACING_FLOOR_BEADS;
    // The engine's own INFILL_NO_RIBS answer, from the last settled result.
    // Base and cap skins follow the form's open air, so no count of layers
    // here can say whether every printed layer is dense: a sphere printed
    // 1-4 under Base 2 and Cap 2 still ribs layer 4. Before a settled answer
    // the studio claims nothing.
    const printed = printedLayerCount();
    const noRibs = interior.interior === "infill"
      && printed !== null
      && S.settledNoRibs;
    $("#weaveInfillSpacingReadout").textContent = noRibs
      ? `The base and cap skins cover all ${printed} printed layers, so this form has no ribs to space — it prints dense throughout.`
      : belowFloor
        ? `Rib spacing must be more than ${RIB_SPACING_FLOOR_BEADS} coil width — ribs a coil apart or closer touch, which is a dense fill under another name.`
        : spacingKnown
          ? `Ribs every ${units.fmt(beadWidth * interior.spacingBeads, 1)} · ${interior.spacingBeads} coils at the sliced coil width of ${units.fmt(beadWidth, 1)}.`
          : "Slice the form to read rib spacing — the sliced coil width sets it.";

    // The ramp is idle without a cap to tighten into, and idle again when the
    // skins have claimed every layer — measured, ramp 3 and ramp 9 emit
    // byte-identical moves on an all-skin form. Say whichever is true.
    setDependencyDisabled(
      "#weaveInfillRampLayers",
      noRibs || interior.capLayers === 0,
      noRibs ? DISABLED_REASONS.infillNoRibs : DISABLED_REASONS.infillRamp,
      "#weaveInfillRampHint",
    );

    // The rib pattern itself shapes nothing once every layer is a dense skin:
    // lines and concentric emit byte-identical moves there. The fieldset has no
    // dependent-hint element of its own, so the radios carry the reason.
    $$('input[name="weaveInfillPattern"]').forEach((radio) => {
      radio.disabled = noRibs;
      radio.title = noRibs ? DISABLED_REASONS.infillNoRibs : "";
    });

    // Nothing sparse is printed, so nothing the two rib controls say reaches
    // the clay: both gray through the same mechanism Ramp uses under Cap 0.
    setDependencyDisabled(
      "#weaveInfillSpacing",
      noRibs,
      DISABLED_REASONS.infillNoRibs,
      "#weaveInfillSpacingHint",
    );

    // Concentric throws the angle away — _infill_fill_for_layer returns a
    // spiral and no angle at all — so the control is grayed the same way Ramp
    // is under Cap 0. A title attribute alone never reaches a keyboard or
    // touch artist, and this control had nothing else. An all-skin form takes
    // the angle away first: there is no rib for it to turn, whatever the
    // pattern says.
    setDependencyDisabled(
      "#weaveInfillAngle",
      noRibs || interior.infillPattern === "concentric",
      noRibs ? DISABLED_REASONS.infillNoRibs : DISABLED_REASONS.infillAngle,
      "#weaveInfillAngleHint",
    );

    // Bottom is the floor of a hollow vessel, and a filled interior already
    // prints material at the base. Bottom layers is grayed by
    // syncBottomAvailability; its switch follows here, last, because
    // syncControls has already answered it for the hollow case.
    if (fills) {
      const noBottomReason = interior.interior === "solid"
        ? DISABLED_REASONS.solidBottom
        : DISABLED_REASONS.infillBottom;
      setDependencyDisabled(
        "#weaveBottomAlternate",
        true,
        noBottomReason,
        "#weaveBottomAlternateHint",
      );
    }

    // Two things can take a filled interior away, and both are live at once:
    // the sliced form and print range (the backend's own gate, the interior
    // half of the rule that grays Bottom), and vase mode — the other half of
    // the lock syncControls holds. A continuous spiral cannot carry a fill
    // pass, so whichever of the two the artist set first blocks the other, and
    // neither is ever flipped behind their back. Say which one it is, in that
    // order, and leave Hollow reachable as the way out of both.
    const vaseLocksInterior = $("#weaveZBlend").checked && !fills;
    const interiorReason = S.interiorHint && !insideOnWall()
      ? S.interiorHint
      : vaseLocksInterior
        ? DISABLED_REASONS.interiorNeedsLayers
        : "";
    ["solid", "infill"].forEach((value) => {
      setDependencyDisabled(
        `input[name="weaveInterior"][value="${value}"]`,
        Boolean(interiorReason),
        interiorReason,
        "#weaveInteriorLockHint",
      );
    });

    // The third exclusion, and the only one with nothing to gray: profile
    // blend has no control in the Weave rail, so applyInteriorSettings strips
    // it from the request and this sentence is the whole of the artist's
    // notice. Shown only while it is true — a filled interior on a pattern
    // that really carries it — so it never announces a loss nobody took.
    const profileBlendHint = $("#weaveInteriorProfileBlendHint");
    if (profileBlendHint) {
      profileBlendHint.textContent = DISABLED_REASONS.interiorProfileBlendCleared;
      profileBlendHint.hidden = !(fills && loadedProfileBlend());
    }
  }

  function syncControls() {
    window.claylineSurfaceEditor?.notify?.();
    // A thicker coil needs a wider base to hold a ring; and the units may have changed.
    scheduleBaseLine();
    if ($("#weaveExportCoils")) $("#weaveExportCoils").disabled = $("#weaveDownloadButton").disabled;
    if ($("#weaveExportSurface")) $("#weaveExportSurface").disabled = !S.mesh;
    const amplitude = numberValue("#weaveAmplitude", 0);
    const followLobes = numberValue("#weaveFollowLobes", 0);
    const followCoves = numberValue("#weaveFollowCoves", 0);
    const flowLobes = numberValue("#weaveFlowLobes", 0);
    const flowCoves = numberValue("#weaveFlowCoves", 0);
    const twist = numberValue("#weaveTwist", 0);
    const flow = numberValue("#weaveFlow", 1);
    $("#weaveAmplitudeOutput").textContent = window.claylineUnits.fmt(amplitude, 1);
    $("#weaveFollowLobesOutput").textContent = curvatureOffsetLabel(followLobes, "wave");
    $("#weaveFollowCovesOutput").textContent = curvatureOffsetLabel(followCoves, "wave");
    $("#weaveFlowLobesOutput").textContent = curvatureOffsetLabel(flowLobes, "flow");
    $("#weaveFlowCovesOutput").textContent = curvatureOffsetLabel(flowCoves, "flow");
    $("#weaveFlowOutput").textContent = `${flow.toFixed(2)}×`;
    $("#weaveTwistOutput").textContent = `${twist.toFixed(2)} cycles · ${(twist * 360).toFixed(0)}°`;
    $("#weaveWaveRotateOutput").textContent = `${Math.round(numberValue("#weaveWaveRotate", 0))}°`;
    $("#weaveWaveSharpOutput").textContent = sharpnessLabel(numberValue("#weaveWaveSharp", 0));
    $("#weaveWaveLeanOutput").textContent = skewPercent(numberValue("#weaveWaveLean", 0));
    syncStretchControls();
    syncTopFollowSlopeControl();
    const rhythm = layerRhythmValues();
    $("#weaveLayerRhythmBlock").classList.toggle("is-enabled", rhythm.enabled);
    $("#weaveLayerSkipEnabled").setAttribute("aria-expanded", String(rhythm.enabled));
    [
      "#weaveLayerSkipStart",
      "#weaveLayerSkipOn",
      "#weaveLayerSkipOff",
      "#weaveLayerSkipEnd",
    ].forEach((selector) => { $(selector).disabled = !rhythm.enabled; });
    const edgeText = [
      rhythm.start ? `${rhythm.start} plain at start` : null,
      rhythm.off ? `${rhythm.on} patterned, then ${rhythm.off} plain` : "Continuous pattern",
      rhythm.end ? `${rhythm.end} plain at end` : rhythm.off ? "repeats to the top" : null,
    ].filter(Boolean);
    $("#weaveLayerRhythmSummary").textContent = rhythm.enabled
      ? edgeText.join(" · ")
      : "Every wall layer carries this weave.";

    const flat = waveIsFlat();
    setDependencyDisabled("#weaveAmplitude", flat, DISABLED_REASONS.amplitude, "#weaveAmplitudeHint");
    setDependencyDisabled("#weaveWavelength", flat, DISABLED_REASONS.wavelength, "#weaveWavelengthHint");
    setDependencyDisabled("#weaveTwist", flat, DISABLED_REASONS.twist, "#weaveTwistHint");
    // Rotate keeps its one line: the plain hint, or why it does nothing yet.
    setDependencyDisabled("#weaveWaveRotate", flat, DISABLED_REASONS.rotate, null);
    $("#weaveWaveRotateHint").hidden = false;
    $("#weaveWaveRotateHint").textContent = flat ? DISABLED_REASONS.rotate : ROTATE_HINT;
    // Sharpness keeps its one line too.
    setDependencyDisabled("#weaveWaveSharp", flat, DISABLED_REASONS.sharp, null);
    $("#weaveWaveSharpHint").hidden = false;
    $("#weaveWaveSharpHint").textContent = flat ? DISABLED_REASONS.sharp : SHARP_HINT;
    setDependencyDisabled("#weaveWaveLean", flat, DISABLED_REASONS.lean, null);
    $("#weaveWaveLeanHint").hidden = false;
    $("#weaveWaveLeanHint").textContent = flat ? DISABLED_REASONS.lean : LEAN_HINT;
    setDependencyDisabled(
      "#weaveFollowLobes",
      flat,
      DISABLED_REASONS.followForm,
      "#weaveFollowLobesHint",
    );
    setDependencyDisabled(
      "#weaveFollowCoves",
      flat,
      DISABLED_REASONS.followForm,
      "#weaveFollowCovesHint",
    );
    $("#weaveTwistHint").hidden = false;
    $("#weaveTwistHint").textContent = flat
      ? DISABLED_REASONS.twist
      : "Turns the wave a little further round the wall on each layer.";
    $$('[data-twist-preset]').forEach((button) => {
      if (button.dataset.enabledTitle === undefined) button.dataset.enabledTitle = button.title;
      button.disabled = flat;
      button.title = flat ? DISABLED_REASONS.twist : button.dataset.enabledTitle;
    });
    // The closed Pattern panel names the wave the way its chip does.
    const waveWord = String(S.wavePreset || "custom");
    const waveChip = $$("[data-wave-preset]").find((button) => button.dataset.wavePreset === waveWord);
    $("#weaveWaveState").textContent = flat
      ? "Flat"
      : (waveChip?.textContent.trim() || `${waveWord.charAt(0).toUpperCase()}${waveWord.slice(1)}`);

    const extrusionFlat = extrusionIsFlat();
    setDependencyDisabled(
      "#weaveExtrusionPhase",
      extrusionFlat,
      DISABLED_REASONS.extrusionPhase,
      "#weaveExtrusionPhaseHint",
    );
    // Greyed, it keeps its setting, as a greyed Wavelength keeps its number;
    // the reason is its tooltip only.
    setDependencyDisabled(
      "#weaveHoldWaveCount",
      flat && extrusionFlat,
      DISABLED_REASONS.holdWaveCount,
    );
    const interior = interiorValues();
    const interiorFills = interior.interior !== "hollow";
    // A filled interior has no bottom at all: syncBottomAvailability clears the
    // spinner later in this same pass, so read the effective value rather than
    // a number that is already on its way to zero.
    const noBottom = interiorFills
      || Math.max(0, Math.trunc(numberValue("#weaveBottomLayers", 0))) === 0;
    // Overlap sets the spacing of DENSE fill and nothing else. Measured in
    // weave_interior: a solid layer spaces at `bead_width * (1 -
    // overlap_fraction)` and so does an infill's base or cap skin, but a
    // sparse rib spaces at `bead_width * infill_spacing_beads` and never reads
    // overlap at all — at the shipped skin counts of 0, overlap 0.2 and 0.6
    // build byte-identical infill. So an all-sparse infill leaves it idle.
    const overlapFills = interior.interior === "solid"
      || (interior.interior === "infill" && (interior.baseLayers > 0 || interior.capLayers > 0));
    setDependencyDisabled(
      "#weaveBottomOverlap",
      noBottom && !overlapFills,
      DISABLED_REASONS.bottomOverlap,
      "#weaveBottomOverlapHint",
    );
    const alternateOn = $("#weaveBottomAlternate").checked;
    // Lent to a wall, the switch closes a tile's edge, not a pot's base
    // (found on review, 2026-12-09).
    const bottomAlternateHint = S.insideOwner === "wall"
      ? noBottom
        ? alternateOn
          ? "On — takes effect when Close the edge it stands on is above 0. Each closing layer "
            + "crosses the one below, which bonds the edge stronger."
          : "Off — takes effect only when Close the edge it stands on is above 0."
        : "Each closing layer crosses the one below, which bonds the edge stronger."
      : noBottom
        ? alternateOn
          ? "On — takes effect when Bottom layers is above 0. Crossing passes bond the base stronger."
          : "Off — takes effect only when Bottom layers is above 0."
        : "Crossing passes bond the base stronger.";
    setDependencyDisabled(
      "#weaveBottomAlternate",
      noBottom,
      bottomAlternateHint,
      "#weaveBottomAlternateHint",
    );
    $("#weaveBottomAlternateHint").hidden = false;

    const zBlend = $("#weaveZBlend");
    // Two independent blockers, one checkbox: the sliced mesh/range, and the
    // artist's own filled interior. Whichever is true, say which one it is.
    zBlend.disabled = S.zBlendUnavailable || interiorFills;
    // On a wall's rail, what the pot's own slice found says nothing about a
    // wall tile (requested 2026-12-08).
    const zBlendUnavailable = S.zBlendUnavailable && !insideOnWall();
    if (!zBlendUnavailable) zBlend.disabled = interiorFills;
    // A filled interior takes vase mode away, so the switch is cleared as well
    // as grayed — the same rule as Bottom layers. A checked-but-dead switch
    // still rode into the request through the exact-bytes branch of a texture
    // or restored pattern, and the engine refused a job whose only escape was
    // a switch the artist could no longer reach.
    if (interiorFills && zBlend.checked) zBlend.checked = false;
    $("#weaveZBlendHint").textContent = zBlendUnavailable
      ? (S.zBlendHint || "Vase mode isn't available for this form.")
      : interiorFills
        ? DISABLED_REASONS.vaseModeNeedsHollow
        : S.islandEmergence && !insideOnWall()
          ? "One continuous wall below; the coil rises and falls to follow the split top."
          : "The wall climbs in one continuous coil — no layer seams.";
    const levelRimDisabled = zBlend.disabled || !zBlend.checked;
    $("#weaveLevelRimNest").hidden = !zBlend.checked;
    syncStackControls();
    const levelRimHint = !$("#weaveLevelRim").checked && S.islandEmergence
        ? "Off — the wall follows the form's top."
        : "The wave fades out over the last turn so the rim ends level.";
    setDependencyDisabled(
      "#weaveLevelRim",
      levelRimDisabled,
      levelRimHint,
      "#weaveLevelRimHint",
    );
    $("#weaveLevelRimHint").hidden = false;
    const seamInputs = $$('input[name="weaveSeam"]');
    seamInputs.forEach((input) => {
      input.disabled = zBlend.checked;
    });
    if (zBlend.checked) {
      const chained = $('input[name="weaveSeam"][value="chained"]');
      if (chained) chained.checked = true;
      $("#weaveSeamHint").textContent = "A continuous spiral has no layer seam.";
    } else {
      $("#weaveSeamHint").textContent = checkedValue("weaveSeam") === "pinned"
        ? "Pinned keeps one seam angle through the wall."
        : checkedValue("weaveSeam") === "scatter"
          ? "Scatter distributes discrete layer starts."
          : "Chained follows the nearest seam between layers.";
    }
    $("#weavePinnedAngleField").hidden = zBlend.checked || checkedValue("weaveSeam") !== "pinned";
    syncRangeControls();
    // Last, so the interior has the final word on the alternate-direction
    // switch that the hollow-case rules above have already answered.
    syncInteriorControls();
    syncSupportSettings();
    syncPresetChips();
    syncWeaveStrip();
    syncFollowChips();
    syncSettleButton();
    syncWeaveProjectControls();
  }

  function syncProfileFacts() {
    const profile = S.profiles.get($("#weaveProfile").value);
    if (!profile) {
      $("#weaveProfileFact").textContent = "The printer sets the speeds, the work area and the start and end of the print.";
      return;
    }
    const bounds = profile.work_bounds || {};
    const trust = profile.verified
      ? "Tested by Clayline"
      : "Not tested on this printer yet. Watch the first print closely.";
    const facts = profile.facts ? ` · ${profile.facts}` : "";
    $("#weaveProfileFact").textContent = `${profile.label || profile.name} · ${trust}${facts}`;
    const hasBounds = [bounds.min_x, bounds.max_x, bounds.min_y, bounds.max_y]
      .every((value) => Number.isFinite(Number(value)));
    const units = window.claylineUnits;
    $("#weaveCoordinateReadout").textContent = hasBounds
      ? `Work area · X ${units.fmtBare(Number(bounds.min_x), 0)}–${units.fmtBare(Number(bounds.max_x), 0)} · Y ${units.fmtBare(Number(bounds.min_y), 0)}–${units.fmtBare(Number(bounds.max_y), 0)} ${units.label()}`
      : "Work area from selected printer profile";
  }

  function selectedNozzle() {
    return numberValue("#weaveNozzle", 5);
  }

  function derivedLayerHeight(nozzle) {
    // Must match clayline.defaults.weave_layer_height_for (round to 0.01 mm)
    // so UI-vs-CLI G-code stays byte-identical.
    return Math.round(nozzle * S.layerRatio * 100) / 100;
  }

  function derivedWavelength(beadWidth) {
    // Must match clayline.defaults.weave_wavelength_for.  3.5 coil
    // thicknesses per crest is a readability default, not a physics law.
    return Math.round(beadWidth * 3.5 * 10) / 10;
  }

  function syncFollowChips() {
    [
      ["#weaveLayerHeightFollow", S.layerHeightFollows,
        "Following the nozzle at 30%. Type a value to take over; click to follow again.",
        "Custom value. Click to follow the nozzle at 30% again."],
      ["#weaveBeadWidthFollow", S.beadWidthFollows,
        "Following the nozzle diameter. Type a value to take over; click to follow again.",
        "Custom value. Click to follow the nozzle diameter again."],
      // The chip shows the Auto switch of the weave on screen.
      ["#weaveWavelengthFollow", selectedWavelengthFollows(),
        "Following the coil thickness at 3.5× — one crest every 3.5 coils. Type a value to take over; click to follow again.",
        "Custom value. Click to follow the coil thickness at 3.5× again."],
    ].forEach(([selector, follows, autoTitle, manualTitle]) => {
      const chip = $(selector);
      if (!chip) return;
      chip.classList.toggle("is-manual", !follows);
      chip.setAttribute("aria-pressed", String(follows));
      chip.textContent = follows ? "auto" : "custom";
      chip.title = follows ? autoTitle : manualTitle;
    });
    const beadHint = $("#weaveBeadWidthHint");
    if (beadHint) {
      const nozzle = selectedNozzle();
      beadHint.textContent = `Set by the ⌀${nozzle} nozzle. Change only if your clay behaves differently. Coil width is flow, not the hole — pushing more clay per millimetre lays a fatter coil than the nozzle; less stretches it thinner.`;
    }
  }

  // `onlyWeave` is set by a weave's own Auto chip (Weave 1 is 0): its click
  // re-derives that weave alone. A nozzle, coil-width or profile change leaves
  // it out and rewrites every weave that follows.
  function applyNozzleFollows(onlyWeave = null) {
    const nozzle = selectedNozzle();
    let sliceChanged = false;
    if (S.beadWidthFollows && numberValue("#weaveBeadWidth") !== nozzle) {
      setControlValue("#weaveBeadWidth", nozzle);
      scheduleBaseLine();
      sliceChanged = true;
    }
    if (S.layerHeightFollows) {
      const layer = derivedLayerHeight(nozzle);
      if (numberValue("#weaveLayerHeight") !== layer) {
        setControlValue("#weaveLayerHeight", layer);
        sliceChanged = true;
      }
      if (S.firstLayerFollows && numberValue("#weaveFirstLayer") !== layer) {
        setControlValue("#weaveFirstLayer", layer);
        sliceChanged = true;
      }
    }
    let patternChanged = false;
    // Each weave that follows gets the new spacing in its own record; only
    // the weave on screen shows it.
    if (S.wavelengthFollows && (onlyWeave === null || onlyWeave === 0)) {
      const wavelength = derivedWavelength(numberValue("#weaveBeadWidth", nozzle));
      if (weaveOneNumber("#weaveWavelength") !== wavelength) {
        setWeaveOneControl("#weaveWavelength", wavelength);
        patternChanged = true;
      }
    }
    if (
      onlyWeave !== 0
      && followExtraWavelengths(derivedWavelength(numberValue("#weaveBeadWidth", nozzle)), onlyWeave)
    ) {
      patternChanged = true;
    }
    // syncControls() calls syncFollowChips() itself; it also refreshes the
    // amplitude/wavelength output labels and the comb caption so a
    // nozzle-driven re-derivation is visible immediately.
    syncControls();
    if (sliceChanged) invalidateSlice();
    else if (patternChanged) scheduleModulation("settle");
  }

  function rebuildNozzleOptions() {
    const select = $("#weaveNozzle");
    const profile = S.profiles?.get($("#weaveProfile").value);
    const sizes = profile?.nozzle_diameters;
    if (!select || !Array.isArray(sizes) || !sizes.length) return;
    const previous = Number(select.value);
    select.replaceChildren();
    sizes.forEach((diameter) => {
      const option = document.createElement("option");
      option.value = String(diameter);
      // Nozzles are hardware — always millimetres, never converted by the
      // display-unit toggle, so the option text says so plainly.
      option.textContent = `⌀ ${diameter} mm`;
      select.append(option);
    });
    select.value = sizes.includes(previous)
      ? String(previous)
      : String(profile.default_nozzle_diameter ?? sizes[0]);
    const charge = $("#weaveStartCharge");
    if (charge) {
      charge.placeholder = Number.isFinite(profile.start_charge_e)
        ? `${profile.start_charge_e} (printer's amount)`
        : "printer's amount";
    }
    applyNozzleFollows();
  }

  // Interface charter (2026-07-20): the rail button is ONLY ever "Slice
  // form" -- the exact pass is automatic now (see scheduleReleaseSettle),
  // so there is no second "Build final path" label for it to carry.
  function syncSettleButton() {
    const button = $("#weaveSettleButton");
    const label = $("#weaveSettleLabel");
    const placement = $("#weavePlacementButton");
    const sliced = Boolean(S.mesh && S.slice && !$("#weaveActiveState").hidden);
    button.hidden = sliced;
    placement.hidden = !sliced;
    placement.disabled = S.timers.mesh !== null;
    $("#weavePlacementLabel").textContent = S.placing ? "Back to print path" : "Rotate & resize";
    $("#weaveTurntableHint").textContent = S.placing
      ? "Press Esc to return to the print path."
      : sliced ? "Choose Rotate & resize below to show the turntable."
      : "Click the form to show the turntable.";
    label.textContent = "Slice form";
    if (!S.mesh) {
      button.disabled = true;
      $("#weaveSettleFootnote").textContent = "Create or open a form to begin.";
    } else if (!S.slice) {
      button.disabled = S.busy || S.timers.mesh !== null;
      $("#weaveSettleFootnote").textContent = S.sliceDirty
        ? "Slice controls changed. Choose Slice form or open Weaves or Images to rebuild the rings."
        : window.claylineShapeMaker?.pointed?.(S.file)
          ? "Slice form shows where the final coil rounds off the cone’s tip."
        : window.claylineShapeMaker?.owns(S.file)
          ? "Slice form to see the open rim and the wall as they’ll print."
          : "The form is on the bed. Check its size, then choose Slice form.";
    } else {
      button.disabled = true;
      $("#weaveSettleFootnote").textContent = S.placing
        ? "Drag the angle, height or form. Slice again after a change."
        : "Sliced \u2014 the final path rebuilds automatically as you edit the pattern.";
    }
  }

  function handleZBlendChange() {
    const enabled = $("#weaveZBlend").checked;
    if (enabled) {
      const seam = checkedValue("weaveSeam");
      if (seam !== "chained") S.previousSeam = seam;
      const chained = $('input[name="weaveSeam"][value="chained"]');
      if (chained) chained.checked = true;
    } else if (["scatter", "pinned"].includes(S.previousSeam)) {
      const previous = $(`input[name="weaveSeam"][value="${S.previousSeam}"]`);
      if (previous) previous.checked = true;
    }
    syncAutomaticIslandRangeForPattern();
    syncControls();
    scheduleModulation("settle");
  }

  // Vase mode switched on after the slice: the slice let a short split
  // through and proposed no stop, or a later one, but the spiral cannot print
  // past any split, so the server stopped at the first itself, or ran the
  // crown over it. The range takes that as the studio's own stop, so the
  // readout says what prints. A range the artist chose or switched off is
  // left alone, as the server left it.
  function adoptServerIslandStop(emergence) {
    if (!emergence?.default_applied || S.islandStopDeclined) return;
    if (!S.rangeAutoIslandStop && rangePayload()) return;
    S.islandEmergence = emergence;
    S.rangeAutoIslandStop = true;
    syncAutomaticIslandRangeForPattern();
  }

  function syncAutomaticIslandRangeForPattern() {
    // On a wall's rail Vase mode and Supports are the wall's: the pot's
    // print range is not worked out from them (requested 2026-12-08).
    if (insideOnWall()) return;
    const emergence = S.islandEmergence;
    if (!S.rangeAutoIslandStop || !emergence || !Number.isInteger(S.rangeTotal)) return;
    const crown = $("#weaveZBlend").checked && $("#weaveFollowTop").checked && !$("#weaveLevelRim").checked;
    const throughSplit = S.supports.enabled;
    setControlValue("#weaveRangeFrom", 1);
    setControlValue(
      "#weaveRangeTo",
      crown || throughSplit ? S.rangeTotal : emergence.default_stop_to_layer,
    );
    $("#weaveRangeEnabled").checked = !crown && !throughSplit;
    if (!crown) S.crownFinish = null;
    syncRangeControls();
  }

  function canvasMetrics(canvas) {
    const rect = canvas.getBoundingClientRect();
    return { width: canvas.width, height: canvas.height, scaleX: canvas.width / Math.max(1, rect.width), scaleY: canvas.height / Math.max(1, rect.height) };
  }

  // Keep the print palette and the source image independent of the editor.
  const graph = () => window.claylineAppearance?.dark ? darkGraph : lightGraph;
  const lightGraph = {
    paper: "#fbfaf6", grid: "#e2ddd3", axis: "#74736d", guide: "#a8a39a", band: "#e9e3d8",
    clay: "#a94f32", ink: "#282724", flow: "#bd8a6f", trace: "#987c6c",
  };
  const darkGraph = {
    paper: "#2c2a25", grid: "#4d4941", axis: "#c3bdaf", guide: "#918879", band: "#403b32",
    clay: "#ffab83", ink: "#f7f3eb", flow: "#cf9c81", trace: "#c49a84",
  };

  function drawGrid(context, width, height, baseline, underlay) {
    context.clearRect(0, 0, width, height);
    context.fillStyle = graph().paper;
    context.fillRect(0, 0, width, height);
    if (underlay) underlay();
    context.strokeStyle = graph().grid;
    context.lineWidth = 1;
    for (let index = 0; index <= 8; index += 1) {
      const x = Math.round(index * width / 8) + 0.5;
      context.beginPath(); context.moveTo(x, 0); context.lineTo(x, height); context.stroke();
    }
    for (let index = 0; index <= 4; index += 1) {
      const y = Math.round(index * height / 4) + 0.5;
      context.beginPath(); context.moveTo(0, y); context.lineTo(width, y); context.stroke();
    }
    context.strokeStyle = graph().axis;
    context.beginPath(); context.moveTo(0, baseline); context.lineTo(width, baseline); context.stroke();
  }

  function scopeValues(scope, key) {
    const u = Array.isArray(scope?.u) ? scope.u : null;
    const values = Array.isArray(scope?.[key]) ? scope[key] : null;
    if (!u || !values || u.length !== values.length || u.length < 2) return null;
    return u.map((phase, index) => [Number(phase), Number(values[index])]);
  }

  function drawPeriodicLine(context, samples, width, mapY, color, ghost = false) {
    [-1, 0, 1].forEach((cycle) => {
      context.beginPath();
      samples.forEach(([u, value], index) => {
        const x = (u + cycle) * width;
        const y = mapY(value);
        if (index === 0) context.moveTo(x, y); else context.lineTo(x, y);
      });
      context.strokeStyle = cycle === 0 ? color : graph().guide;
      context.globalAlpha = cycle === 0 ? 1 : (ghost ? 0.38 : 0);
      context.lineWidth = cycle === 0 ? 2.2 : 1;
      context.stroke();
    });
    context.globalAlpha = 1;
  }

  function editorSamples(points) {
    const rows = sortedPoints(points).map((point) => [point.u, point.value]);
    if (!rows.length) return [];
    return [...rows, [1, rows[0][1]]];
  }

  // Sharpness's curve, the engine's own (clayline.wave._curve): each piece
  // between two points is a cubic set by the height and slope at its ends,
  // its slopes `sharp` of the way from the smooth curve's to its own straight
  // line's. Only the editor draws with it; what prints comes from the engine.
  function pchipSlope(hPrevious, hNext, dPrevious, dNext) {
    if (dPrevious === 0 || dNext === 0 || dPrevious * dNext <= 0) return 0;
    const wPrevious = 2 * hNext + hPrevious;
    const wNext = hNext + 2 * hPrevious;
    return (wPrevious + wNext) / (wPrevious / dPrevious + wNext / dNext);
  }

  function waveCurveValues(points, sharp, phases) {
    const rows = sortedPoints(points).map((point) => [Number(point.u), Number(point.value)]);
    const count = rows.length;
    if (count < 2) return phases.map(() => (count ? rows[0][1] : 0));
    const nodes = rows.map(([u]) => u);
    const widths = rows.map(([u], index) => (
      (index === count - 1 ? nodes[0] + 1 : nodes[index + 1]) - u
    ));
    const slopes = rows.map(([, value], index) => (rows[(index + 1) % count][1] - value) / widths[index]);
    const derivatives = rows.map((_, index) => pchipSlope(
      widths[(index - 1 + count) % count], widths[index],
      slopes[(index - 1 + count) % count], slopes[index],
    ));
    const pieces = rows.map(([x0, y0], index) => {
      const y1 = rows[(index + 1) % count][1];
      const h = widths[index];
      let m0 = derivatives[index];
      let m1 = derivatives[(index + 1) % count];
      if (sharp !== 0) {
        m0 = (1 - sharp) * m0 + sharp * slopes[index];
        m1 = (1 - sharp) * m1 + sharp * slopes[index];
      }
      return {
        x0, h, a: y0, b: h * m0,
        c: -3 * y0 + 3 * y1 - 2 * h * m0 - h * m1,
        d: 2 * y0 - 2 * y1 + h * m0 + h * m1,
      };
    });
    return phases.map((phase) => {
      const wrapped = ((phase % 1) + 1) % 1;
      let index = count - 1;
      for (let at = count - 1; at >= 0; at -= 1) {
        if (nodes[at] <= wrapped) { index = at; break; }
      }
      const piece = pieces[index];
      const sample = index === count - 1 && wrapped < nodes[0] ? wrapped + 1 : wrapped;
      const t = (sample - piece.x0) / piece.h;
      return ((piece.d * t + piece.c) * t + piece.b) * t + piece.a;
    });
  }

  // Stretch's row: Amount reads the way the choice sizes it, Repeats shows
  // only for Cyclic, and the line says where Linear and Logarithmic meet on a
  // closed pot (the last answer says whether this form has one).
  function syncStretchControls() {
    const mode = $("#weaveStretchMode").value;
    const on = STRETCH_MODES.includes(mode);
    // Amount keeps one range for every choice, so a weave parked on another
    // tab never has its value clamped; Cyclic reads its size either way.
    $("#weaveStretchAmount").disabled = !on;
    $("#weaveStretchAmountOutput").textContent = on
      ? stretchAmountLabel(mode, stretchAmount(numberValue))
      : "off";
    $("#weaveStretchRepeatsField").hidden = mode !== "cyclic";
    $("#weaveStretchRepeatsOutput").textContent = String(
      Math.round(numberValue("#weaveStretchRepeats", 1)),
    );
    const meets = on && mode !== "cyclic" && S.lastStretchMeetsAtSeam === true;
    $("#weaveStretchHint").textContent = meets ? STRETCH_SEAM_HINT : STRETCH_HINT;
    syncSwellControls();
  }

  // Swell's row: Runs in the words of a pot or a wall, Amount reading where
  // the shallowest waves are, Repeats for Cyclic alone. Round a closed layer
  // Linear and Logarithmic are greyed, as they would step at the seam.
  function syncSwellControls() {
    const mode = $("#weaveSwellMode").value;
    const on = SWELL_MODES.includes(mode);
    const wall = swellOnWall();
    const axis = $("#weaveSwellAxis");
    axis.disabled = !on;
    axis.options[0].textContent = wall ? "Across the wall" : "Up the layers";
    axis.options[1].textContent = wall ? "Up the wall" : "Round the layer";
    $("#weaveSwellAmount").disabled = !on;
    $("#weaveSwellAmountOutput").textContent = on
      ? swellAmountLabel(mode, axis.value, swellAmount(numberValue))
      : "off";
    $("#weaveSwellRepeatsField").hidden = mode !== "cyclic";
    $("#weaveSwellRepeatsOutput").textContent = String(
      Math.round(numberValue("#weaveSwellRepeats", 1)),
    );
    const closed = !wall && axis.value === "round" && S.lastLayersOpen !== true;
    const select = $("#weaveSwellMode");
    ["linear", "log"].forEach((value) => {
      const option = [...select.options].find((item) => item.value === value);
      if (option) option.disabled = closed;
    });
    $("#weaveSwellHint").textContent = closed ? SWELL_SEAM_HINT : SWELL_HINT;
    syncTwirlControls();
  }

  // Twirl's row: Amount in Twist's words, Repeats for Cyclic alone.
  function syncTwirlControls() {
    const mode = $("#weaveTwirlMode").value;
    const on = TWIRL_MODES.includes(mode);
    const amount = twirlAmount(numberValue);
    $("#weaveTwirlAmount").disabled = !on;
    $("#weaveTwirlAmountOutput").textContent = on
      ? `${amount.toFixed(2)} cycles · ${(amount * 360).toFixed(0)}°`
      : "off";
    $("#weaveTwirlRepeatsField").hidden = mode !== "cyclic";
    $("#weaveTwirlRepeatsOutput").textContent = String(
      Math.round(numberValue("#weaveTwirlRepeats", 1)),
    );
  }

  function sharpnessLabel(sharp) {
    if (sharp <= 0) return "smooth";
    if (sharp >= 1) return "sharp";
    return `${Math.round(sharp * 100)}% sharp`;
  }

  // Lean (requested 2026-12-10) as the editor draws it: a place across the
  // editor runs to the place on the curve it prints, p + lean * 0.9 *
  // sin(2 pi p) / 2 pi (clayline.wave.lean_phase), and back.
  const LEAN_REACH = 0.9;
  function editorLean() {
    return waveIsFlat() ? 0 : numberValue("#weaveWaveLean", 0);
  }

  function curvePlace(across, lean = editorLean()) {
    return across + lean * LEAN_REACH * Math.sin(2 * Math.PI * across) / (2 * Math.PI);
  }

  function editorPlace(u, lean = editorLean()) {
    if (!lean) return u;
    let across = u;
    for (let step = 0; step < 40; step += 1) {
      const miss = curvePlace(across, lean) - u;
      across -= miss / (1 + lean * LEAN_REACH * Math.cos(2 * Math.PI * across));
      if (Math.abs(miss) < 1e-13) break;
    }
    return across;
  }

  // A place the potter points at, as the curve place it sets, kept inside
  // the curve's own range.
  function curvePlaceAt(across, key) {
    const place = key === "wave" ? curvePlace(across) : across;
    return Math.min(0.995, Math.max(0, place));
  }

  // The chosen weave's wave as it prints, for the editor: the last answer's
  // samples while the wave is smooth and upright, as it always was;
  // sharpened, the curve itself, read at every point too so each corner is
  // drawn where it is; leaned, drawn leaning, each point where the lean puts
  // it. ``leaned`` false draws it upright, as the clay track reads its places.
  function waveEditorSamples(scope, { leaned = true, live = false } = {}) {
    const sharp = numberValue("#weaveWaveSharp", 0);
    const lean = leaned ? editorLean() : 0;
    if (!live && !lean && (!(sharp > 0) || waveIsFlat())) {
      return scopeValues(scope, "wave") || editorSamples(S.wave);
    }
    const across = Array.from({ length: 257 }, (_, index) => index / 256);
    sortedPoints(S.wave).forEach((point) => across.push(editorPlace(Number(point.u), lean)));
    across.sort((left, right) => left - right);
    const values = waveCurveValues(S.wave, sharp, across.map((place) => curvePlace(place, lean)));
    return across.map((place, index) => [place, values[index]]);
  }

  function drawWaveEditor(scope = chosenWeaveView(S.scope)?.scope, target = null) {
    const canvas = target || $("#weaveWaveCanvas");
    const context = canvas.getContext("2d");
    const { width, height } = canvasMetrics(canvas);
    const pad = 19;
    const baseline = height / 2;
    const mapY = (value) => baseline - Number(value) * (height / 2 - pad);
    drawGrid(context, width, height, baseline);
    // The studio uses the live spline, even mid-gesture when the engine
    // hasn't yet sent new samples. Inset the repeat so the seam is editable.
    const inset = target ? CURVE_INSET : 0;
    const span = width - inset * 2;
    const samples = target ? waveEditorSamples(null, { live: true }) : waveEditorSamples(scope);
    if (target) {
      context.save();
      context.translate(inset, 0);
      context.fillStyle = graph().band;
      context.fillRect(-inset, 0, inset, height);
      context.fillRect(span, 0, inset, height);
    }
    drawPeriodicLine(context, samples, span, mapY, graph().clay, true);
    sortedPoints(S.wave).forEach((point) => {
      context.beginPath();
      const radius = point.id === S.selectedWavePoint ? 7 : 5;
      context.arc(editorPlace(point.u) * span, mapY(point.value), target ? radius + 2 : radius, 0, Math.PI * 2);
      context.fillStyle = point.id === S.selectedWavePoint ? graph().ink : graph().paper;
      context.fill(); context.strokeStyle = graph().clay; context.lineWidth = target ? 3 : 2; context.stroke();
    });
    if (target) context.restore();
  }

  const CURVE_INSET = 24;

  // PRD §3 ("a curve-comb under it"): the extrusion track sits directly
  // under the wave curve, so a faint ghost of the current wave rides
  // behind the extrusion track's own grid and curve — the two read as one
  // instrument instead of two unrelated scopes.
  function drawWaveGhostUnderlay(context, width, height, scope, studio = false) {
    // Upright, so it lines up with the clay track's own places.
    const samples = waveEditorSamples(scope, { leaned: false, live: studio });
    if (samples.length < 2) return;
    const pad = 19;
    const mapY = (value) => height / 2 - Number(value) * (height / 2 - pad);
    context.save();
    if (studio) {
      // The engine reads the clay track at wave phase + offset. Move its
      // ghost under the editable knots, leaving the knots under the pointer.
      context.translate(numberValue("#weaveExtrusionPhase", 0) * width, 0);
    }
    context.strokeStyle = "rgba(169, 79, 50, 0.18)";
    context.lineWidth = studio ? 4 : 2;
    [-1, 0, 1].forEach((cycle) => {
      context.beginPath();
      samples.forEach(([u, value], index) => {
        const x = (u + cycle) * width;
        const y = mapY(value);
        if (index === 0) context.moveTo(x, y); else context.lineTo(x, y);
      });
      context.stroke();
    });
    context.restore();
  }

  function drawExtrusionEditor(scope = chosenWeaveView(S.scope)?.scope, target = null, image = null, selected = null) {
    const points = image ? image.extrusion : S.extrusion;
    const canvas = target || $("#weaveExtrusionCanvas");
    const context = canvas.getContext("2d");
    const width = canvas.width - (target ? 2 * CURVE_INSET : 0);
    const height = canvas.height;
    const mapY = (value) => {
      const y = 12 + (Number(value) - 0.25) / 2.75 * (height - 24);
      return target ? height - y : y;
    };
    const baseline = mapY(1);
    if (target) {
      context.save();
      context.fillStyle = graph().band;
      context.fillRect(0, 0, canvas.width, height);
      context.translate(CURVE_INSET, 0);
    }
    drawGrid(context, width, height, baseline, image ? null : () => drawWaveGhostUnderlay(context, width, height, scope, !!target));
    let samples = scopeValues(scope, "extrusion") || editorSamples(points);
    if (target) {
      const phases = Array.from({ length: 257 }, (_, i) => i / 256);
      samples = waveCurveValues(points, 0, phases).map((value, i) => [phases[i], value]);
    }
    context.strokeStyle = graph().flow;
    context.globalAlpha = 0.46;
    samples.forEach(([u, value], index) => {
      if (index % Math.max(1, Math.floor(samples.length / 42)) !== 0) return;
      const x = u * width;
      context.beginPath(); context.moveTo(x, baseline); context.lineTo(x, mapY(value)); context.stroke();
    });
    context.globalAlpha = 1;
    drawPeriodicLine(context, samples, width, mapY, graph().clay);
    sortedPoints(points).forEach((point) => {
      context.beginPath();
      const picked = image ? point === selected : point.id === S.selectedExtrusionPoint;
      const radius = picked ? 7 : 5;
      context.arc(point.u * width, mapY(point.value), target ? radius + 2 : radius, 0, Math.PI * 2);
      context.fillStyle = picked ? graph().ink : graph().paper;
      context.fill(); context.strokeStyle = graph().clay; context.lineWidth = target ? 3 : 2; context.stroke();
    });
    if (target) context.restore();
  }

  function drawAllEditors(scope = chosenWeaveView(S.scope)?.scope) {
    drawWaveEditor(scope);
    drawExtrusionEditor(scope);
  }

  function drawUnrolledInto(canvas, unrolled) {
    const context = canvas.getContext("2d");
    const layers = Array.isArray(unrolled?.layers) ? unrolled.layers.slice(0, 5) : [];
    context.clearRect(0, 0, canvas.width, canvas.height);
    if (!layers.length) return;
    const padX = 18;
    const rowHeight = (canvas.height - 20) / layers.length;
    layers.forEach((layer, row) => {
      const xs = layer.x_mm || [];
      const displacement = layer.displacement_mm || [];
      const amplitudeEnvelope = layer.amplitude_mm || [];
      if (!xs.length || xs.length !== displacement.length) return;
      const circumference = Math.max(1e-6, Number(layer.circumference_mm) || Math.max(...xs));
      const baseline = 11 + rowHeight * (row + 0.5);
      const amplitude = Math.max(
        1e-6,
        ...amplitudeEnvelope.map((value) => Math.abs(Number(value))),
        ...displacement.map((value) => Math.abs(Number(value))),
      );
      if (amplitudeEnvelope.length === xs.length) {
        context.beginPath();
        xs.forEach((x, index) => {
          const px = padX + Number(x) / circumference * (canvas.width - padX * 2);
          const py = baseline - Number(amplitudeEnvelope[index]) / amplitude * rowHeight * 0.38;
          if (index === 0) context.moveTo(px, py); else context.lineTo(px, py);
        });
        for (let index = xs.length - 1; index >= 0; index -= 1) {
          const px = padX + Number(xs[index]) / circumference * (canvas.width - padX * 2);
          const py = baseline + Number(amplitudeEnvelope[index]) / amplitude * rowHeight * 0.38;
          context.lineTo(px, py);
        }
        context.closePath();
        context.fillStyle = row === Math.floor(layers.length / 2)
          ? "rgba(169, 79, 50, 0.16)"
          : "rgba(152, 124, 108, 0.10)";
        context.fill();
      }
      const multipliers = layer.extrusion_multiplier || [];
      const baseWidth = row === Math.floor(layers.length / 2) ? 2 : 1.2;
      context.strokeStyle = row === Math.floor(layers.length / 2) ? graph().clay : graph().trace;
      const flowVaries = multipliers.length === xs.length
        && multipliers.some((value) => Math.abs(Number(value) - Number(multipliers[0])) > 0.005);
      if (flowVaries) {
        // W16: the swatch shows flow as line fatness, which is what it is.
        for (let index = 1; index < xs.length; index += 1) {
          const ax = padX + Number(xs[index - 1]) / circumference * (canvas.width - padX * 2);
          const ay = baseline - Number(displacement[index - 1]) / amplitude * rowHeight * 0.34;
          const bx = padX + Number(xs[index]) / circumference * (canvas.width - padX * 2);
          const by = baseline - Number(displacement[index]) / amplitude * rowHeight * 0.34;
          context.beginPath();
          context.moveTo(ax, ay);
          context.lineTo(bx, by);
          context.lineWidth = baseWidth * Math.min(3, Math.max(0.4, Number(multipliers[index])));
          context.stroke();
        }
      } else {
        context.beginPath();
        xs.forEach((x, index) => {
          const px = padX + Number(x) / circumference * (canvas.width - padX * 2);
          const py = baseline - Number(displacement[index]) / amplitude * rowHeight * 0.34;
          if (index === 0) context.moveTo(px, py); else context.lineTo(px, py);
        });
        context.lineWidth = baseWidth;
        context.stroke();
      }
      context.fillStyle = graph().axis;
      context.font = "9px ui-monospace, SFMono-Regular, Menlo, monospace";
      const layerLabel = layer.kind === "level_rim"
        ? "Level rim finish"
        : layer.kind === "top_follow"
          ? layer.label
        : layer.kind === "crown"
          ? layer.label
          : `L${layer.layer}`;
      // With extra weaves the server labels each row with every weave's count.
      context.fillText(`${layerLabel} · ${layer.waves_label ?? layer.waves} waves`, padX, baseline - rowHeight * 0.34);
    });
  }

  function drawUnrolled(unrolled) {
    const layers = Array.isArray(unrolled?.layers) ? unrolled.layers.slice(0, 5) : [];
    $("#weaveUnrolledEmpty").hidden = layers.length > 0;
    $("#weavePatternExpand").disabled = layers.length === 0;
    $("#weavePatternExpand").title = layers.length
      ? "Expand the same unrolled pattern at full detail"
      : "Slice a form before expanding its pattern preview.";
    drawUnrolledInto($("#weaveUnrolledCanvas"), unrolled);
    $("#weaveStripLabel").textContent = unrolledStripLabel(layers.length);
    if (!$("#weavePatternOverlay").hidden) drawExpandedPattern();
  }

  function drawExpandedPattern() {
    const canvas = $("#weaveUnrolledExpandedCanvas");
    const stage = canvas.parentElement;
    const width = Math.max(960, Math.round(stage.clientWidth));
    const height = Math.max(420, Math.round(stage.clientHeight));
    if (canvas.width !== width) canvas.width = width;
    if (canvas.height !== height) canvas.height = height;
    drawUnrolledInto(canvas, S.unrolled);
  }

  function openPatternOverlay() {
    const overlay = $("#weavePatternOverlay");
    overlay.hidden = false;
    document.body.classList.add("modal-open");
    window.requestAnimationFrame(() => {
      drawExpandedPattern();
      $("#weavePatternOverlayClose").focus();
    });
  }

  function closePatternOverlay() {
    $("#weavePatternOverlay").hidden = true;
    document.body.classList.remove("modal-open");
    $("#weavePatternExpand").focus();
  }

  function pointerPosition(event, canvas) {
    const rect = canvas.getBoundingClientRect();
    return {
      x: (event.clientX - rect.left) * canvas.width / Math.max(1, rect.width),
      y: (event.clientY - rect.top) * canvas.height / Math.max(1, rect.height),
    };
  }

  function editorCoordinates(canvas, key, point) {
    if (key === "wave") {
      return {
        x: editorPlace(point.u) * canvas.width,
        y: canvas.height / 2 - point.value * (canvas.height / 2 - 19),
      };
    }
    return {
      x: point.u * canvas.width,
      y: 12 + (point.value - 0.25) / 2.75 * (canvas.height - 24),
    };
  }

  function bindCurveEditor(canvasId, key, picture = false) {
    const studio = typeof canvasId !== "string";
    const canvas = studio ? canvasId : $(canvasId);
    const selectedKey = key === "wave" ? "selectedWavePoint" : "selectedExtrusionPoint";
    // Image points are serialized directly. Keep selection local so UI IDs
    // never end up in the pattern or the planner's input.
    let picked = null;
    const pointsNow = () => picture ? chosenImage()?.extrusion || [] : S[key];
    const selected = () => pointsNow().find((p) => picture ? p === picked : p.id === S[selectedKey]);
    function pick(point) {
      if (picture) picked = point;
      else S[selectedKey] = point?.id ?? null;
    }
    function changed(quality, message) {
      if (picture) {
        chosenImage().extrusion.sort((a, b) => a.u - b.u);
        imageChanged(quality);
      } else {
        if (key === "wave") { S.wavePreset = "custom"; S.patternSeed = null; }
        else { S.extrusionPreset = "custom"; armAutomaticFlowColor(); }
        touchWeave();
        S.scope = null;
        beginMetric();
        if (message) invalidateExact(message);
        syncControls();
        drawAllEditors();
        scheduleModulation(quality);
      }
      if (quality === "settle") commitWeaveStep();
    }
    const span = () => canvas.width - CURVE_INSET * 2;
    const coordinates = (point) => {
      const location = editorCoordinates(canvas, key, point);
      if (studio) location.x = CURVE_INSET + location.x * span() / canvas.width;
      if (studio && key === "extrusion") location.y = canvas.height - location.y;
      return location;
    };
    function valueAt(y) {
      if (key === "wave") return Math.min(1, Math.max(-1, (canvas.height / 2 - y) / (canvas.height / 2 - 19)));
      if (studio) y = canvas.height - y;
      return Math.min(3, Math.max(0.25, 0.25 + (y - 12) * 2.75 / (canvas.height - 24)));
    }
    // A periodic curve cannot represent two heights at one phase. When
    // adding on top of a knot, place the new point just beside it. Moving
    // a point onto a neighbour must also leave the curve well-defined.
    function unoccupied(u, moving = null) {
      if (!studio) return u;
      const places = pointsNow().filter((p) => p !== moving).map((p) => p.u);
      const clear = (v) => places.every((p) => Math.abs(v - p) > 1e-7);
      if (clear(u)) return u;
      if (moving) return moving.u;
      let step = .015;
      while (step > 1e-7) {
        if (u + step < 1 && clear(u + step)) return u + step;
        if (u - step >= 0 && clear(u - step)) return u - step;
        step /= 2;
      }
      return null;
    }
    function at(position, moving) {
      const fraction = studio ? (position.x - CURVE_INSET) / span() : position.x / canvas.width;
      return unoccupied(curvePlaceAt(fraction, key), moving);
    }
    let dragging = false;

    canvas.addEventListener("pointerdown", (event) => {
      if (dragging || (studio && (event.button > 0 || event.ctrlKey))) return;
      if (studio) canvas.focus({ preventScroll: true });
      weaveHistoryGestureActive = true;
      const position = pointerPosition(event, canvas);
      const points = pointsNow();
      let closest = null;
      let distance = Infinity;
      points.forEach((point) => {
        const target = coordinates(point);
        const candidate = Math.hypot(position.x - target.x, position.y - target.y);
        if (candidate < distance) { closest = point; distance = candidate; }
      });
      if (!closest || distance > 18) {
        const value = valueAt(position.y);
        const u = at(position);
        if (u === null) { weaveHistoryGestureActive = false; return; }
        closest = { u, value };
        if (!picture) closest.id = `custom-${Date.now()}-${points.length}`;
        points.push(closest);
        changed("drag", "Curve point added — updating the print.");
      }
      event.preventDefault();
      pick(closest);
      dragging = true;
      canvas.setPointerCapture(event.pointerId);
      drawAllEditors();
    });

    canvas.addEventListener("pointermove", (event) => {
      if (!dragging) return;
      const point = selected();
      if (!point) return;
      const position = pointerPosition(event, canvas);
      point.u = at(position, point);
      point.value = valueAt(position.y);
      changed("drag", "Curve changed — sketch only until you let go.");
    });

    const release = (event) => {
      if (!dragging) return;
      dragging = false;
      weaveHistoryGestureActive = false;
      if (canvas.hasPointerCapture(event.pointerId)) canvas.releasePointerCapture(event.pointerId);
      beginMetric();
      scheduleReleaseSettle();
    };
    canvas.addEventListener("pointerup", release);
    canvas.addEventListener("pointercancel", release);
    canvas.addEventListener("lostpointercapture", release);
    canvas.addEventListener("keydown", (event) => {
      if (studio && ["Backspace", "Delete"].includes(event.key)) {
        event.preventDefault();
        removeSelected();
        return;
      }
      if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return;
      const point = selected();
      if (!point) return;
      event.preventDefault();
      if (event.key === "ArrowLeft") point.u = unoccupied(Math.max(0, point.u - 0.01), point);
      if (event.key === "ArrowRight") point.u = unoccupied(Math.min(0.995, point.u + 0.01), point);
      const step = 0.05;
      if (event.key === "ArrowUp") point.value = Math.min(key === "wave" ? 1 : 3, point.value + step);
      if (event.key === "ArrowDown") point.value = Math.max(key === "wave" ? -1 : 0.25, point.value - step);
      changed("settle");
    });
    canvas.addEventListener("contextmenu", (event) => {
      event.preventDefault();
      const position = pointerPosition(event, canvas);
      const closest = pointsNow().map((point) => {
        const target = coordinates(point);
        return { point, distance: Math.hypot(position.x - target.x, position.y - target.y) };
      }).sort((a, b) => a.distance - b.distance)[0];
      if (!closest || closest.distance > 18) return;
      pick(closest.point);
      removeSelected();
    });
    function removeSelected() {
      const chosen = selected();
      if (!chosen || dragging) return;
      if (pointsNow().length <= 2) {
        setStatus("Two control points are required for a wrapped curve.");
        drawAllEditors();
        return;
      }
      const points = pointsNow();
      points.splice(points.indexOf(chosen), 1);
      pick(null);
      changed("settle", "Curve point deleted — updating the print.");
    }
    if (studio) return {
      draw: () => key === "wave" ? drawWaveEditor(null, canvas) : drawExtrusionEditor(null, canvas, picture ? chosenImage() : null, picked),
      selection: () => ({
        point: selected(), count: pointsNow().length, dragging,
      }),
      remove: removeSelected,
    };
  }

  function applyCanonicalPattern(canonical, payload = null) {
    const pattern = typeof canonical === "string" ? JSON.parse(canonical) : canonical;
    if (!pattern || pattern.schema !== "clayline.weave-pattern" || ![1, 2, 3, 4].includes(pattern.version)) {
      throw plainError("That pattern couldn't be read.");
    }
    // The pattern's own values are Weave 1's, so they land in Weave 1's
    // controls whichever weave was on screen.
    const shownWeave = beginWholePattern();
    setActiveTexture(null);
    S.wave = clonePoints(pattern.wave.map((point) => [Number(point.u), Number(point.value)]));
    S.extrusion = clonePoints(pattern.extrusion.map((point) => [Number(point.u), Number(point.value)]));
    S.wavePreset = pattern.name === "noise" || WAVE_PRESETS[pattern.name] ? pattern.name : "custom";
    S.patternSeed = Number.isInteger(pattern.seed) ? pattern.seed : null;
    S.patternVersion = pattern.version;
    S.extrusionPreset = extrusionIsFlat() ? "flat" : "custom";
    if (pattern.name === "ridge-boost") S.extrusionPreset = "ridge-boost";
    else if (pattern.name === "trough-boost") S.extrusionPreset = "trough-boost";
    const settings = pattern.settings;
    if (typeof settings.wavelength_follows_nozzle === "boolean") {
      S.wavelengthFollows = settings.wavelength_follows_nozzle;
    }
    S.rotateDesign = settings.rotate_design === true;
    S.bandSpacingMm = settings.band_spacing_mm ?? null;
    setControlValue("#weaveAmplitude", settings.amplitude);
    setControlValue("#weaveFollowLobes", (settings.follow_lobes ?? 1) - 1);
    setControlValue("#weaveFollowCoves", (settings.follow_coves ?? 1) - 1);
    setControlValue("#weaveFlowLobes", (settings.flow_lobes ?? 1) - 1);
    setControlValue("#weaveFlowCoves", (settings.flow_coves ?? 1) - 1);
    setControlValue("#weaveWavelength", settings.wavelength);
    setControlValue("#weaveTwist", settings.twist);
    setControlValue("#weaveWaveRotate", settings.rotate_deg ?? 0);
    setControlValue("#weaveWaveSharp", settings.wave_sharp ?? 0);
    showPhaseShaping(settings);
    showSwell(settings);
    showTwirl(settings);
    setControlValue("#weaveExtrusionPhase", settings.extrusion_phase_offset);
    setControlValue("#weaveBottomLayers", settings.bottom_layers);
    $("#weaveBottomAlternate").checked = Boolean(settings.bottom_alternate);
    setInteriorControls(settings);
    setStackControls(settings);
    $("#weaveLayerSkipEnabled").checked = Boolean(settings.layer_skip_enabled);
    setControlValue("#weaveLayerSkipStart", settings.layer_skip_start ?? 0);
    setControlValue("#weaveLayerSkipOn", settings.layer_skip_on ?? 2);
    setControlValue("#weaveLayerSkipOff", settings.layer_skip_off ?? 2);
    setControlValue("#weaveLayerSkipEnd", settings.layer_skip_end ?? 0);
    setControlValue("#weaveFadeIn", settings.fade_in_layers ?? 0);
    setControlValue("#weaveFadeOut", settings.fade_out_layers ?? 0);
    $("#weaveUseWeave").checked = settings.wave_on !== false;
    $("#weaveHoldWaveCount").checked = settings.hold_wave_count === true;
    setControlValue(
      "#weaveTopFollowSlope",
      settings.top_follow_slope_multiplier ?? 1,
    );
    setControlValue("#weavePinnedAngle", settings.pinned_seam_angle);
    setControlValue("#weaveBottomOverlap", settings.overlap_fraction);
    // A disabled checkbox can still truthfully show what the loaded preset
    // requests; the capability hint explains why this mesh/range cannot settle it yet.
    $("#weaveZBlend").checked = Boolean(settings.z_blend);
    $("#weaveFollowTop").checked = settings.follow_top_edge !== false;
    $("#weaveLevelRim").checked = settings.level_rim !== false;
    const seam = $(`input[name="weaveSeam"][value="${settings.seam}"]`);
    if (seam) seam.checked = true;
    S.scope = payload || null;
    $$('[data-wave-preset]').forEach((button) => button.classList.toggle("is-active", button.dataset.wavePreset === S.wavePreset));
    $$('[data-extrusion-preset]').forEach((button) => button.classList.toggle("is-active", button.dataset.extrusionPreset === S.extrusionPreset));
    S.exactPattern = JSON.parse(JSON.stringify(pattern));
    finishWholePattern(pattern, shownWeave);
    syncControls();
    syncTextureChips();
    renderPatternVisuals(payload);
    weaveStateWriter?.schedule();
  }

  async function canonicalPatternRequest(source = patternObject(), extra = {}, { withoutSlice = false } = {}) {
    const sliceId = withoutSlice ? null : (S.slice?.slice_id || null);
    const request = {
      ...(typeof source === "string" ? { pattern_json: source } : { pattern: source }),
      ...extra,
      slice_id: sliceId,
      layer_range: withoutSlice ? null : rangePayload(),
    };
    try {
      return await jsonResponse(await fetch(API.pattern, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(request),
      }));
    } catch (error) {
      if (error.code !== "weave_slice_expired" || sliceId === null || withoutSlice) throw error;
      const recovered = await canonicalPatternRequest(source, extra, { withoutSlice: true });
      recovered.clearedSequence = S.sequence.slice;
      invalidateSlice();
      recovered.sliceCleared = true;
      return recovered;
    }
  }

  function nextNoiseSeed() {
    const values = new Uint32Array(1);
    window.crypto.getRandomValues(values);
    return Number(values[0]);
  }

  async function requestNoisePreset() {
    const seed = nextNoiseSeed();
    // The noise is for the weave on screen when it was asked for (Weave 1 is 0).
    const weave = S.selectedWeave;
    const source = sortedJson(patternObject());
    const unchanged = () => S.selectedWeave === weave && sortedJson(patternObject()) === source;
    setStatus("Making new noise…");
    try {
      const seeded = await jsonResponse(await fetch(API.pattern, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ wave: "noise", seed }),
      }));
      // Another weave chosen while the noise was dealt: it was not for that one.
      if (!unchanged()) return;
      const backendNoise = JSON.parse(seeded.pattern.canonical_json);
      // On Weave 2 or 3 the noise is that weave's wave and nothing else's.
      if (weave > 0) {
        applyNoiseToChosenWeave(backendNoise, seed);
        return;
      }
      const candidate = patternObject();
      candidate.name = "noise";
      candidate.seed = seed;
      candidate.wave = backendNoise.wave;
      // Noise is one of the shapes drawn smooth (requested 2026-12-10).
      delete candidate.settings.wave_sharp;
      const payload = await canonicalPatternRequest(JSON.stringify(candidate));
      if (!unchanged()) return;
      commitPendingWeaveEdit();
      applyCanonicalPattern(payload.pattern.canonical_json, payload.pattern);
      beginMetric();
      invalidateExact("New noise made — updating the print.");
      scheduleModulation("settle");
      commitPendingWeaveEdit();
      setStatus(payload.sliceCleared ? "Slice required" : "New noise for Weave 1");
    } catch (error) {
      showWeaveState("error", failureText("New noise couldn't be made.", error), error.status);
    }
  }

  async function savePattern() {
    try {
      const payload = await canonicalPatternRequest();
      const canonical = payload.pattern?.canonical_json;
      if (typeof canonical !== "string") throw plainError("The pattern couldn't be saved.");
      const blob = new Blob([`${canonical}\n`], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `${(patternObject().name || "weave-pattern").replace(/[^a-z0-9_-]+/gi, "-")}.clayline-weave.json`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 0);
      setStatus(payload.sliceCleared ? "Slice required" : "Pattern saved");
    } catch (error) {
      showWeaveState("error", failureText("The pattern couldn't be saved.", error), error.status);
    }
  }

  async function loadPatternFile(file) {
    if (!file) return;
    try {
      const text = await file.text();
      const payload = await canonicalPatternRequest(text);
      commitPendingWeaveEdit();
      // The file replaces every weave; one with a single weave says so.
      const weavesBefore = S.extraWeaves.length;
      applyCanonicalPattern(payload.pattern.canonical_json, payload.pattern);
      armFlowColorForCurrentPattern();
      beginMetric();
      invalidateExact("Pattern loaded — updating the print.");
      scheduleModulation("settle");
      commitPendingWeaveEdit();
      setStatus(payload.sliceCleared ? "Slice required" : "Pattern loaded");
      const takenOff = weavesTakenOffSentence(file.name, weavesBefore);
      if (takenOff) $("#weaveRestoreStatus").textContent = takenOff;
    } catch (error) {
      showWeaveState("error", failureText("The pattern couldn't be loaded.", error), error.status);
    } finally {
      $("#weavePatternFile").value = "";
      // The drop zone/file browse (H: mesh · saved G-code · saved pattern)
      // also routes .json here — clear it too so re-picking the same file
      // fires another change event.
      $("#weaveFileInput").value = "";
    }
  }

  // A print file Clayline saved gives up one thing here: its pattern. The
  // form on the table, how it is placed, how it was sliced, the print range
  // and the printer are the artist's current job and are left exactly alone —
  // which is what makes this safe to reach for mid-job. (The command line's
  // `clayline weave --from` still rebuilds a whole job from the same file.)
  // A Clayline print file carries every setting of the job it came from,
  // except the model itself (only its name and fingerprint). Turned into the
  // same snapshot a project file holds, so one apply path serves both.
  function settingsSnapshotFromRestore(payload) {
    const current = weaveSettingsSnapshot();
    const saved = payload.settings || {};
    const range = payload.layer_range || {};
    const total = Number.isInteger(range.total) ? range.total : null;
    const from = Number.isInteger(range.from) ? range.from : 1;
    const to = Number.isInteger(range.to) ? range.to : (total ?? 1);
    const number = (value, fallback) => (Number.isFinite(value) ? value : fallback);
    const patternJson = payload.pattern?.canonical_json ?? current.pattern_json;
    const supports = payload.support_settings || null;
    return {
      schema: weaveSettingsSchemaFor(patternJson, supports),
      pattern_json: patternJson,
      ...(supports ? { support_settings: supports } : {}),
      placement: {
        up_axis: saved.up ?? current.placement.up_axis,
        scale: number(saved.scale, 1),
        fit_height: null,
        scale_x: number(saved.scale_x, 1),
        scale_y: number(saved.scale_y, 1),
        scale_z: number(saved.scale_z, 1),
        offset_x: Array.isArray(saved.offset) ? number(saved.offset[0], 0) : 0,
        offset_y: Array.isArray(saved.offset) ? number(saved.offset[1], 0) : 0,
        rotation_deg: number(saved.rotation_deg, 0),
        rotation_x_deg: number(saved.rotation_x_deg, 0),
        rotation_y_deg: number(saved.rotation_y_deg, 0),
      },
      slice: {
        ...current.slice,
        profile: saved.profile ?? current.slice.profile,
        layer_height: number(saved.layer_height, current.slice.layer_height),
        first_layer_height: number(saved.first_layer_height, current.slice.first_layer_height),
        sample_spacing: number(saved.sample_spacing, current.slice.sample_spacing),
        bead_width: number(saved.bead_width, current.slice.bead_width),
        range_enabled: total !== null && !(from === 1 && to === total),
        range_from: from,
        range_to: to,
        range_total: total,
        range_auto_island_stop: false,
        // A recipe that printed the whole form has already turned the stop
        // down; one that says nothing about its layers keeps asking.
        island_stop_declined: total !== null && from === 1 && to === total,
        // A file 0.5.1 saved was sliced with only the layers under the top.
        top_layer: saved.top_layer === "below" ? "below" : "nearest",
        // A file that ignored hollows says so; one that says nothing kept them.
        hollows: saved.hollows === "ignore" ? "ignore" : "keep",
        // The file's numbers are the job's numbers: none of them follow the
        // nozzle any more.
        first_layer_follows: false,
        sample_spacing_auto: false,
        layer_height_follows_nozzle: false,
        bead_width_follows_nozzle: false,
      },
      export: {
        ...exportWithoutFlowing(current.export),
        flow_multiplier: number(saved.flow_multiplier, current.export.flow_multiplier),
        start_charge_e: Number.isFinite(saved.start_charge_e) ? saved.start_charge_e : null,
        // The same record: a file with no lead-in ring started from the pile.
        ...(saved.lead_in ? { lead_in: saved.lead_in } : {}),
        // A print file is a record of what printed: one that does not say
        // (0.7.2 and earlier) stopped the clay on every crossing, so it comes
        // back with the switch off and rebuilds the file it is.
        ...(saved.keep_clay_flowing === true ? {} : { keep_clay_flowing: false }),
      },
    };
  }

  function exportWithoutFlowing(exportSettings) {
    const { keep_clay_flowing: _ignored, lead_in: _ring, ...rest } = exportSettings || {};
    return rest;
  }

  // `everything` is the Model box and File › Open…: every setting of the job
  // comes back and the model is asked for by name. Without it, the Restore
  // pattern button in the Weave pattern section takes only the pattern, as
  // it says.
  async function restoreFromGcode(file, { everything = false } = {}) {
    if (!file) return;
    // A whole job coming back drops a form still being made for the last one;
    // the pattern alone leaves that form to land.
    if (everything) bumpFormGeneration();
    // This file's form is made only if nothing has moved on by the time its
    // settings are back: a second print file dropped meanwhile is the job.
    const generation = S.formGeneration;
    $("#weaveRestoreStatus").textContent = `Reading ${file.name}…`;
    try {
      const meshId = S.mesh?.mesh_id || S.mesh?.id;
      const query = everything && meshId ? `?mesh_id=${encodeURIComponent(meshId)}` : "";
      const response = await fetch(`${API.restore}${query}`, {
        method: "POST",
        headers: { "Content-Type": "text/x-gcode" },
        body: file,
      });
      const payload = await jsonResponse(response);
      if (everything) {
        const snapshot = settingsSnapshotFromRestore(payload);
        // An edit made while the file was being read is its own step; the
        // restore is the next one.
        commitPendingWeaveEdit();
        // A form made from an earlier print file, this session or reopened
        // from a project, counts as no model unless it is the very model this
        // file was sliced from: the new print file's form takes its place.
        // It leaves the table now, so the restore's step is made on no model
        // and Undo brings that form back.
        const source = payload.source_mesh || {};
        const supportedPrint = snapshot.support_settings?.enabled === true
          || payload.form_from_print?.reason === "generated_supports"
          || payload.form_from_print?.code === "generated_supports";
        const supportedRestore = supportedPrint ? {
          id: payload.restore_id || null,
          source: source.sha256 || null,
        } : null;
        const overForm = Boolean(meshId) && formFromPrintOnTable()
          && source.match === false;
        const wrongSupportMesh = supportedPrint && source.match === false;
        const needsMesh = Boolean(payload.needs_mesh) || overForm || wrongSupportMesh;
        if (overForm || wrongSupportMesh) switchWeaveModel(null);
        weaveStateWriter?.suspend(() => applyWeaveSettings(snapshot, { settle: true, supportedRestore }));
        commitPendingWeaveEdit();
        const modelName = source.filename || "the model";
        let sentence;
        // The model to come is the file's own whether none is loaded or the one
        // loaded is not it, so loading it keeps the file's top rule and stop.
        S.restoreAwaitingMesh = needsMesh || source.match === false;
        S.restoreAwaitingModel = needsMesh ? { model: modelName, file: file.name } : null;
        // With no model on the table the form comes from the printed wall
        // itself, while the model the file names can still be chosen instead.
        const making = needsMesh && !S.file && generation === S.formGeneration && !supportedPrint
          ? formFromPrintWaiting(file, payload, snapshot)
          : null;
        // With no model, the empty preview takes over from any error panel an
        // earlier file left up.
        if (S.file) syncWeaveEmptyState();
        else showWeaveState("empty");
        if (making) {
          sentence = "";
        } else if (needsMesh) {
          sentence = supportedPrint
            ? `This print file includes supports. Load ${modelName} to open the piece for editing.`
            : `Every setting came back from ${file.name}. Load ${modelName}, the model it was sliced from, to go on with the job.`;
          if (supportedPrint) S.restoreAwaitingModel.sentence = sentence;
        } else if (source.match === false) {
          sentence = `Every setting came back from ${file.name}, but the loaded model is not ${modelName}, the one it was sliced from.`;
        } else {
          sentence = `Every setting came back from ${file.name}, and the loaded model is the one it was sliced from.`;
        }
        $("#weaveRestoreStatus").textContent = sentence || restoreStatusDefault;
        setWeaveProjectStatus(sentence);
        if (making) requestFormFromPrint(file, making, generation);
        return;
      }
      commitPendingWeaveEdit();
      const weavesBefore = S.extraWeaves.length;
      applyCanonicalPattern(payload.pattern?.canonical_json, payload.pattern);
      armFlowColorForCurrentPattern();
      beginMetric();
      invalidateExact("Pattern restored — updating the print.");
      scheduleModulation("settle");
      commitPendingWeaveEdit();
      $("#weaveRestoreStatus").textContent = weavesTakenOffSentence(file.name, weavesBefore)
        || `Pattern restored from ${file.name}`;
    } catch (error) {
      const said = failureText("The pattern couldn't be restored.", error);
      $("#weaveRestoreStatus").textContent = said;
      showWeaveState("error", said, error.status);
    } finally {
      $("#weaveRestoreFile").value = "";
      $("#weaveFileInput").value = "";
    }
  }

  function ensureRestoreProfileOption(profileName) {
    const select = $("#weaveProfile");
    if (!select || !profileName) return;
    select.querySelectorAll("option[data-restore-profile]").forEach((option) => option.remove());
    if (![...select.options].some((option) => option.value === profileName)) {
      const option = document.createElement("option");
      option.value = profileName;
      option.textContent = `${profileName} · from the print file`;
      option.dataset.restoreProfile = "true";
      select.append(option);
    }
    select.value = profileName;
  }

  // --- A form made from a print file ---------------------------------------
  //
  // A print file Clayline saved, dropped with no model on the table, brings
  // every setting back at once and then its form: the printed wall itself,
  // pattern and all, placed where it printed, with every weave off so the
  // pattern is not laid on twice (docs/plan-form-from-print-file.md, Round 1).
  // The model the file names can still be chosen in its place; it goes where
  // the file printed it, and its weaves come back on.

  // A model named like this was made from a print file and was never a file
  // on disk, so it is never asked for.
  const FORM_FROM_PRINT_NAME = /-(as-printed|rebuilt)\.obj$/i;
  const AS_PRINTED_NAME = /-as-printed\.obj$/i;
  // Why no form came, as the potter reads it. A printer gone or changed is
  // said without "yet": no round is planned for it.
  const FORM_REFUSALS = new Map([
    ["stack_pieces", "Clayline can't yet make a form from a print made with Stack pieces."],
    ["splits_or_joins", "Clayline can't yet make a form from a print whose form splits or joins up the way."],
    ["profile_missing", "Clayline can't make a form from a print made with a printer that is no longer in the list."],
    ["profile_changed", "Clayline can't make a form from a print whose printer's bed has changed since it printed."],
  ]);

  function bumpFormGeneration() {
    S.formGeneration += 1;
    if (!S.restoreRebuilding) return;
    S.restoreRebuilding = null;
    syncWeaveEmptyState();
  }

  function formFromPrintRecord(kind = "form") {
    const record = S.modelToken ? S.fromPrint.get(S.modelToken) : null;
    return record?.kind === kind ? record : null;
  }

  // The print file the form on the table was made from: its record in this
  // session, or its name once a project has brought it back.
  function printedSurfaceOf() {
    const record = formFromPrintRecord();
    if (record) return record.printFile;
    const name = S.file?.name || "";
    return AS_PRINTED_NAME.test(name) ? `${name.replace(AS_PRINTED_NAME, "")}.gcode` : null;
  }

  // Round 1 makes only forms as printed, so a model of the potter's own that
  // happens to end in -rebuilt is never taken for one.
  function formFromPrintOnTable() {
    return Boolean(printedSurfaceOf());
  }

  // The line under the form's name, its button and the name's tooltip all
  // follow the model on the table, so they survive a save and come back with
  // the form on Undo and Redo. Each says only what stays true after Reset or
  // a placement edit; the tooltip adds detail, never the line again.
  function syncFormFromPrint() {
    const record = formFromPrintRecord();
    const chosen = formFromPrintRecord("chosen");
    const printFile = printedSurfaceOf();
    const summary = $("#weaveFileSummary");
    if (summary) {
      summary.title = printFile
        ? "Made at the size and angle it printed; it holds only the layers that printed."
        : "";
    }
    let sentence = "";
    if (printFile) {
      sentence = `Form is ${printFile}'s printed surface, pattern and all.`;
    } else if (chosen) {
      sentence = chosenModelSentence(chosen);
    }
    const line = $("#weaveFromPrint");
    const choose = $("#weaveFromPrintChoose");
    if (line && choose) {
      $("#weaveFromPrintText").textContent = sentence;
      line.hidden = !sentence;
      choose.hidden = !record?.swap;
      choose.textContent = record?.modelName ? `Choose ${record.modelName}…` : "Choose the model…";
    }
    syncFormFromPrintHint();
  }

  function chosenModelSentence(chosen) {
    if (chosen.changed && chosen.name === chosen.modelName) {
      return `${chosen.name} has changed since ${chosen.printFile} was sliced from it, so the result may not match the print file.`;
    }
    if (chosen.changed && chosen.modelName) {
      return `${chosen.name} is loaded, placed as ${chosen.printFile} printed it, but it is not ${chosen.modelName}, the one it was sliced from.`;
    }
    return `${chosen.name} came in where ${chosen.printFile} printed it.`;
  }

  // Right under the weave switches, while every one of them is off over a
  // form that already carries the pattern. A print with every weave off
  // printed plain, so its form carries none and there is nothing to say.
  function syncFormFromPrintHint(switches = weaveSwitches()) {
    const hint = $("#weaveFromPrintHint");
    if (!hint) return;
    const record = formFromPrintRecord();
    hint.hidden = !(
      printedSurfaceOf()
      && switches.every((on) => !on)
      && S.images.every((image) => image.enabled === false)
      && (!record || record.weavesOn.some(Boolean) || record.imagesOn?.some(Boolean))
    );
    const effects = S.images.length ? "Weaves and Images" : "Weaves";
    hint.textContent = record?.swap
      ? `${effects} are off: this form already carries the pattern. Choose ${record.modelName || "the model"} under 01 Form and they come back on.`
      : `${effects} are off: this form already carries the pattern.`;
    hint.title = S.images.length
      ? "Switching a Weave or Image on here lays it over the pattern already in the surface."
      : "Switching a weave on here lays it over the pattern already in the surface.";
  }

  // A model chosen in place of a form from a print file is held against the
  // fingerprint the file recorded, once its own mesh answer is in.
  function noteChosenModel(payload) {
    const chosen = formFromPrintRecord("chosen");
    if (!chosen || chosen.changed !== null || !chosen.modelSha256 || !payload?.source_sha256) return;
    chosen.changed = payload.source_sha256 !== chosen.modelSha256;
    syncFormFromPrint();
  }

  // Whether each weave prints in a pattern, Weave 1 first.
  function weaveSwitchesOf(patternJson) {
    try {
      const pattern = typeof patternJson === "string" ? JSON.parse(patternJson) : patternJson;
      const extra = Array.isArray(pattern?.extra_weaves) ? pattern.extra_weaves : [];
      return [
        pattern?.settings?.wave_on !== false,
        ...extra.map((entry) => entry?.settings?.wave_on !== false),
      ];
    } catch (_error) {
      return [true];
    }
  }

  function imageSwitchesOf(patternJson) {
    try {
      const pattern = typeof patternJson === "string" ? JSON.parse(patternJson) : patternJson;
      return Array.isArray(pattern?.images)
        ? pattern.images.map((image) => image.enabled !== false)
        : [];
    } catch (_error) {
      return [];
    }
  }

  function writeImageSwitches(on) {
    S.images.forEach((image, index) => { image.enabled = on(index); });
    syncImages();
  }

  // Use this weave, set for every weave where its switch is: Weave 1's on
  // screen or as it was left, Weaves 2 and 3 in their records, and the one on
  // screen in the control too.
  function writeWeaveSwitches(on) {
    if (S.weaveOneParked) S.weaveOneParked.checked["#weaveUseWeave"] = on(0);
    else $("#weaveUseWeave").checked = on(0);
    S.extraWeaves.forEach((record, index) => {
      const value = on(index + 1);
      const shown = S.selectedWeave === index + 1;
      if (shown) $("#weaveUseWeave").checked = value;
      if (record.live && shown) return;
      delete record.entry.settings.wave_on;
      if (!value) record.entry.settings.wave_on = false;
      record.entry = weaveEntryInPageOrder(record.entry);
    });
  }

  // Where the form goes, the layers it prints and whether each weave prints,
  // written the way a project lands: there is no slice yet, so the range is
  // parked for the slice that knows the layer count. Run under the settled
  // writer's suspend, so none of it is a step of its own.
  function writeFormSettings({ placement, range, topLayer, islandStopDeclined, weaveOn, imageOn }) {
    setControlValue("#weaveUpAxis", placement.up_axis);
    setControlValue("#weaveScale", placement.scale);
    setControlValue("#weaveFitHeight", placement.fit_height ?? null);
    setControlValue("#weaveScaleX", placement.scale_x ?? 1);
    setControlValue("#weaveScaleY", placement.scale_y ?? 1);
    setControlValue("#weaveScaleZ", placement.scale_z ?? 1);
    setControlValue("#weaveOffsetX", placement.offset_x);
    setControlValue("#weaveOffsetY", placement.offset_y);
    setControlValue("#weaveRotate", placement.rotation_deg);
    setControlValue("#weaveRotateX", placement.rotation_x_deg);
    setControlValue("#weaveRotateY", placement.rotation_y_deg);
    S.slice = null;
    S.rangeTotal = null;
    S.rangeAutoIslandStop = false;
    S.islandStopDeclined = islandStopDeclined === true;
    S.topLayer = topLayer === "below" ? "below" : "nearest";
    setControlValue("#weaveRangeFrom", range.from);
    setControlValue("#weaveRangeTo", range.to);
    S.pendingRange = {
      from: range.from,
      to: range.to,
      total: Number.isInteger(range.total) ? range.total : null,
      enabled: range.enabled === true,
      autoIslandStop: false,
    };
    $("#weaveRangeEnabled").checked = false;
    $("#weaveRangeEnabled").disabled = true;
    writeWeaveSwitches(weaveOn);
    if (imageOn) writeImageSwitches(imageOn);
    syncControls();
  }

  // Any model loaded over a form made from a print file is the model the file
  // was sliced from: it takes the file's placement, range, top rule and island
  // stop, and the weaves come back on as the file had them. A change made to
  // the form gives way to the file's own values. Over a form whose file names
  // no model on disk, the model stays where it is put, but the weaves still
  // come back on as the file had them: it is never left plain without a word.
  function swapFormFromPrint(file) {
    const record = formFromPrintRecord();
    if (!record) return null;
    if (!record.swap) {
      weaveStateWriter?.suspend(() => {
        writeWeaveSwitches((index) => record.weavesOn[index] !== false);
        if (record.imagesOn) writeImageSwitches((index) => record.imagesOn[index] !== false);
        syncControls();
      });
      return null;
    }
    weaveStateWriter?.suspend(() => writeFormSettings({
      placement: record.placement,
      range: record.range,
      topLayer: record.topLayer,
      islandStopDeclined: record.islandStopDeclined,
      weaveOn: (index) => record.weavesOn[index] !== false,
      imageOn: record.imagesOn ? (index) => record.imagesOn[index] !== false : null,
    }));
    // Loaded like the model a print file's settings wait for: it keeps the
    // file's top rule and island stop.
    S.restoreAwaitingMesh = true;
    return {
      kind: "chosen",
      printFile: record.printFile,
      modelName: record.modelName,
      modelSha256: record.modelSha256,
      name: file.name,
      changed: null,
    };
  }

  // What a form made from this print file will need, read as the restore
  // lands: the file's own job for the swap, and the step the restore was
  // recorded as, which the form joins if nothing has moved since.
  function formFromPrintWaiting(file, payload, snapshot) {
    const source = payload.source_mesh || {};
    const named = typeof source.filename === "string" && source.filename ? source.filename : null;
    const swap = !FORM_FROM_PRINT_NAME.test(named || "");
    const model = swap ? named : null;
    const slice = snapshot.slice;
    S.restoreRebuilding = { file: file.name, model, swap };
    // Should no form come, a model that was never on disk is not asked for.
    if (!swap && S.restoreAwaitingModel) {
      S.restoreAwaitingModel = { ...S.restoreAwaitingModel, model: null };
    }
    return {
      file: file.name,
      model,
      record: {
        kind: "form",
        printFile: file.name,
        modelName: model,
        modelSha256: typeof source.sha256 === "string" ? source.sha256 : null,
        swap,
        placement: { ...snapshot.placement },
        range: {
          from: slice.range_from,
          to: slice.range_to,
          total: slice.range_total,
          enabled: slice.range_enabled,
        },
        topLayer: slice.top_layer === "below" ? "below" : "nearest",
        islandStopDeclined: slice.island_stop_declined === true,
        weavesOn: weaveSwitchesOf(snapshot.pattern_json),
        imagesOn: imageSwitchesOf(snapshot.pattern_json),
      },
      restored: weaveHistory
        ? { state: weaveHistory.state(), entry: JSON.stringify(weaveHistory.current()) }
        : null,
    };
  }

  // The print file is sent again, so nothing waits on the engine between the
  // two. Whatever goes wrong here, the settings are already back: the empty
  // preview asks for the model with one sentence, never the error panel.
  async function requestFormFromPrint(file, waiting, generation) {
    let answer = null;
    try {
      const response = await fetch(`${API.restoreForm}?filename=${encodeURIComponent(file.name)}`, {
        method: "POST",
        headers: { "Content-Type": "text/x-gcode" },
        body: file,
      });
      answer = response.ok ? await response.json() : null;
    } catch (_error) {
      answer = null;
    }
    // A model chosen, a project opened, another print file, Reset, Undo or
    // Redo meanwhile: the job has moved on, and the form is dropped quietly.
    if (generation !== S.formGeneration || S.file) return;
    const made = answer?.kind === "as_printed"
      && typeof answer.obj === "string"
      && answer.obj.length > 0
      && answer.placement
      && typeof answer.placement === "object"
      && Number.isInteger(answer.layer_range?.total);
    if (made) {
      try {
        landFormFromPrint(answer, waiting);
        return;
      } catch (_error) {
        // A form the page could not take is no form: the model is asked for.
        if (S.file) return;
      }
    }
    formFromPrintRefused(waiting, made ? null : answer?.reason);
  }

  function landFormFromPrint(answer, waiting) {
    const name = typeof answer.name === "string" && /\.obj$/i.test(answer.name)
      ? answer.name
      : "form-as-printed.obj";
    const file = new File([answer.obj], name, { type: "application/octet-stream" });
    // An edit made while the form was being made is its own step first.
    window.claylineHistoryControls?.commitField?.();
    commitPendingWeaveEdit();
    // The form joins the restore's step only while that is still the step the
    // potter is on, as it was recorded; otherwise it is the next step.
    const restored = waiting.restored;
    const now = weaveHistory?.state();
    const fold = Boolean(restored && now)
      && now.index === restored.state.index
      && now.length === restored.state.length
      && JSON.stringify(weaveHistory.current()) === restored.entry;
    const range = answer.layer_range;
    weaveStateWriter?.suspend(() => writeFormSettings({
      placement: answer.placement,
      range: { from: 1, to: range.total, total: range.total, enabled: false },
      topLayer: S.topLayer,
      // The form holds the printed layers only, so no stop is proposed on it.
      islandStopDeclined: true,
      weaveOn: () => false,
      imageOn: () => false,
    }));
    const record = {
      ...waiting.record,
      modelSha256: typeof answer.model_sha256 === "string" ? answer.model_sha256 : waiting.record.modelSha256,
    };
    setMeshFile(file, { fromPrint: { record, fold } });
  }

  function formFromPrintRefused(waiting, reason) {
    S.restoreRebuilding = null;
    let sentence;
    if (reason === "changed_file") {
      sentence = `${waiting.file} has been changed since Clayline wrote it, so only its settings came back.`;
    } else if (FORM_REFUSALS.has(reason)) {
      sentence = FORM_REFUSALS.get(reason);
    } else if (waiting.model) {
      sentence = `Every setting came back from ${waiting.file}, but Clayline couldn't make a form from it. Load ${waiting.model} to go on with the job.`;
    } else {
      sentence = `Every setting came back from ${waiting.file}, but Clayline couldn't make a form from it. Open the project it was made in, or load a model, to go on with the job.`;
    }
    S.restoreAwaitingModel = { model: waiting.model, file: waiting.file, sentence };
    // Said once, in the middle of the window: the lines under the Form box and
    // Restore pattern keep their own words.
    $("#weaveRestoreStatus").textContent = restoreStatusDefault;
    setWeaveProjectStatus("");
    if (S.file) syncWeaveEmptyState();
    else showWeaveState("empty");
  }

  // --- W17: G-code review panel -------------------------------------------
  const GPANEL = {
    open: false,
    lines: null,
    map: null,
    headerEnd: 0,
    folded: true,
    lineHeight: 16,
    current: -1,
    raf: null,
    resultId: null,
    // Closed because its slice was dropped: it opens again on the next file.
    reopen: false,
  };

  function gcodePanelAvailable() {
    const result = S.exactResult;
    return Boolean(result?.exportable && result.result_id);
  }

  function syncGcodeButton() {
    const button = $("#weaveGcodeButton");
    if (!button) return;
    const available = gcodePanelAvailable();
    button.disabled = !available;
    if (!available && GPANEL.open) closeGcodePanel();
    button.classList.toggle("is-active", GPANEL.open);
    button.setAttribute("aria-pressed", String(GPANEL.open));
  }

  async function openGcodePanel() {
    const result = S.exactResult;
    if (!gcodePanelAvailable()) return;
    if (GPANEL.resultId !== result.result_id || !GPANEL.lines) {
      const response = await fetch(API.gcode(result.result_id));
      if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        showWeaveState("error", errorMessage(payload, response), response.status);
        return;
      }
      const text = await response.text();
      const lines = text.split("\n");
      if (lines[lines.length - 1] === "") lines.pop();
      GPANEL.lines = lines;
      GPANEL.map = Array.isArray(result.gcode_line_map) ? result.gcode_line_map : [];
      const headerEnd = lines.findIndex((line) => line === "; CLAYLINE_HEADER_END");
      GPANEL.headerEnd = headerEnd >= 0 ? headerEnd + 1 : 0;
      GPANEL.folded = GPANEL.headerEnd > 0;
      GPANEL.current = -1;
      GPANEL.resultId = result.result_id;
      $("#weaveGcodeScroll").scrollTop = 0;
    }
    GPANEL.open = true;
    $("#weaveGcodePanel").hidden = false;
    $("#weaveGcodeMeta").textContent = `${GPANEL.lines.length.toLocaleString()} lines`;
    syncGcodeFoldButton();
    renderGcodeWindow();
    startGcodeSync();
    syncGcodeButton();
  }

  function closeGcodePanel() {
    GPANEL.open = false;
    $("#weaveGcodePanel").hidden = true;
    if (GPANEL.raf !== null) {
      window.clearInterval(GPANEL.raf);
      GPANEL.raf = null;
    }
    syncGcodeButton();
  }

  function syncGcodeFoldButton() {
    const fold = $("#weaveGcodeFold");
    fold.hidden = GPANEL.headerEnd === 0;
    fold.textContent = GPANEL.folded
      ? `Show header \u00b7 ${GPANEL.headerEnd.toLocaleString()} lines`
      : "Hide header";
  }

  function renderGcodeWindow() {
    if (!GPANEL.open || !GPANEL.lines) return;
    const scroll = $("#weaveGcodeScroll");
    const base = GPANEL.folded ? GPANEL.headerEnd : 0;
    const count = Math.max(0, GPANEL.lines.length - base);
    $("#weaveGcodeSpacer").style.height = `${count * GPANEL.lineHeight}px`;
    const first = Math.max(0, Math.floor(scroll.scrollTop / GPANEL.lineHeight) - 20);
    const last = Math.min(count, first + Math.ceil(scroll.clientHeight / GPANEL.lineHeight) + 40);
    const host = $("#weaveGcodeLines");
    host.style.transform = `translateY(${first * GPANEL.lineHeight}px)`;
    const rows = [];
    for (let index = first; index < last; index += 1) {
      const lineNumber = base + index + 1;
      const row = document.createElement("div");
      row.className = "gcode-line";
      if (lineNumber === GPANEL.current) row.classList.add("is-current");
      row.dataset.line = String(lineNumber);
      const number = document.createElement("span");
      number.className = "ln";
      number.textContent = String(lineNumber);
      const text = document.createElement("span");
      text.textContent = GPANEL.lines[lineNumber - 1];
      row.append(number, text);
      rows.push(row);
    }
    host.replaceChildren(...rows);
  }

  function scrollGcodeToLine(lineNumber) {
    const base = GPANEL.folded ? GPANEL.headerEnd : 0;
    if (lineNumber <= base && GPANEL.folded) {
      GPANEL.folded = false;
      syncGcodeFoldButton();
    }
    const scroll = $("#weaveGcodeScroll");
    const offset = (lineNumber - 1 - (GPANEL.folded ? GPANEL.headerEnd : 0)) * GPANEL.lineHeight;
    const top = scroll.scrollTop;
    const bottom = top + scroll.clientHeight - GPANEL.lineHeight;
    if (offset < top || offset > bottom) {
      scroll.scrollTop = Math.max(0, offset - scroll.clientHeight * 0.4);
    }
    renderGcodeWindow();
  }

  function startGcodeSync() {
    if (GPANEL.raf !== null) return;
    // A timer, not requestAnimationFrame: rAF suspends in hidden tabs and
    // the panel must keep following the scrubber when focus returns.
    GPANEL.raf = window.setInterval(() => {
      if (!GPANEL.open) return;
      const state = window.claylineScrubber?.getState?.();
      const move = state ? state.hi : null;
      const line = move !== null && GPANEL.map && move < GPANEL.map.length
        ? GPANEL.map[move]
        : null;
      if (line !== null && line !== GPANEL.current) {
        GPANEL.current = line;
        scrollGcodeToLine(line);
      }
    }, 140);
  }

  function gcodeLineToMove(lineNumber) {
    const map = GPANEL.map;
    if (!map || !map.length) return null;
    let lo = 0;
    let hi = map.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (map[mid] < lineNumber) lo = mid + 1;
      else hi = mid;
    }
    if (lo > 0 && Math.abs(map[lo - 1] - lineNumber) <= Math.abs(map[lo] - lineNumber)) {
      return lo - 1;
    }
    return lo;
  }

  // A print file is a print file whatever was typed in the name field. A form
  // exported as "lantern.clayline" is still G-code, and the app must never be
  // handed it as though it were a project (Draw's export does the same).
  function normalizedWeaveGcodeName(value) {
    const raw = String(value || "").replaceAll("\\", "/").split("/").pop().trim();
    const stem = raw.toLowerCase().endsWith(".gcode") ? raw.slice(0, -6) : raw;
    const safe = stem
      .replace(/[^A-Za-z0-9._-]+/g, "-")
      .replace(/^[-._]+|[-._]+$/g, "")
      .slice(0, 80) || "clayline-weave";
    return `${safe}.gcode`;
  }

  async function downloadGcode() {
    const result = S.exactResult;
    if (!result?.exportable || !result.result_id) return;
    const response = await fetch(API.gcode(result.result_id));
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      showWeaveState("error", errorMessage(payload, response), response.status);
      return;
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    // The file is named after the form the studio sliced; the save panel is
    // where a different name gets typed.
    link.download = normalizedWeaveGcodeName(result.filename || "clayline-weave.gcode");
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
  }

  // Export Mesh: the printed coils as an OBJ, named after the form with
  // "-coils" so it never shadows the model it came from.
  function normalizedWeaveMeshName(value) {
    const raw = String(value || "").replaceAll("\\", "/").split("/").pop().trim();
    const stem = raw.replace(/\.(gcode|obj|stl|ply|3mf|clayline)$/i, "");
    const safe = stem
      .replace(/[^A-Za-z0-9._-]+/g, "-")
      .replace(/^[-._]+|[-._]+$/g, "")
      .slice(0, 80) || "clayline-weave";
    return `${safe}-coils.obj`;
  }

  async function downloadMesh() {
    const result = S.exactResult;
    if (!result?.exportable || !result.result_id) {
      meshExportStatus("Slice the form and wait for the final path before exporting Printed coils.", true);
      return false;
    }
    try {
      meshExportStatus("Preparing the printed coils…");
      const response = await fetch(result.obj_url || API.obj(result.result_id));
      if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        const refused = new Error(errorMessage(payload, response));
        refused.plain = refusalIsWorded(payload);
        throw refused;
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = normalizedWeaveMeshName(result.filename || S.file?.name || "clayline-weave");
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 0);
      meshExportStatus("Printed coils exported. Dimensions are in millimetres.");
      return true;
    } catch (error) {
      meshExportStatus(failureText("The printed coils couldn't be exported.", error), true);
      return false;
    }
  }

  let surfaceExportRunning = false;
  function meshExportStatus(message, focus = false) {
    const status = $("#weaveSurfaceStatus");
    if (!status) return;
    const menu = status.closest("details");
    if (menu) menu.open = true;
    status.textContent = message;
    status.scrollIntoView({ block: "nearest" });
    if (focus) {
      status.tabIndex = -1;
      status.focus({ preventScroll: true });
    }
  }
  function designedSurfacePayload() {
    // The entire current form, independent of the last slice and print band.
    const payload = { ...slicePayload(), pattern: patternObject() };
    delete payload.layer_range;
    delete payload.island_stop;
    delete payload.hollows;
    delete payload.z_blend;
    return payload;
  }

  async function downloadDesignedSurface() {
    if (surfaceExportRunning) return false;
    // File-menu exports use this same status. Reveal its menu so a refusal
    // remains visible while the current preview and coil export stay usable.
    meshExportStatus("Preparing the current form…");
    surfaceExportRunning = true;
    try {
      // A placement edit is debounced; exporting immediately must upload
      // that placement instead of using the previous mesh's cached id.
      if (S.timers.mesh !== null) await uploadMesh();
      else if (meshUploadPromise) await meshUploadPromise;
      if (!S.mesh) throw plainError("Load a mesh before exporting its designed surface.");
      const payload = JSON.stringify(designedSurfacePayload());
      const filename = S.file?.name || "clayline-mesh";
      meshExportStatus("Building and checking the designed surface…");
      const response = await fetch("/api/weave/surface", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: payload,
      });
      if (!response.ok) {
        // The surface export's refusals are written for the potter, each with
        // its way out (surface_export.py), so they are shown as sent.
        const payload = await response.json().catch(() => ({}));
        throw plainError(`The designed surface couldn't be exported. ${errorMessage(payload, response)}`);
      }
      if (S.timers.mesh !== null || meshUploadPromise
        || payload !== JSON.stringify(designedSurfacePayload())) {
        throw plainError("The design changed while exporting. Export again for the current design.");
      }
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = normalizedWeaveMeshName(filename).replace(/-coils\.obj$/, "-surface.obj");
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 0);
      meshExportStatus("Designed surface exported. Dimensions are in millimetres.");
      return true;
    } catch (error) {
      meshExportStatus(failureText("The designed surface couldn't be exported.", error), true);
      // Keep the current preview and coil export available after a refusal.
      return false;
    } finally {
      surfaceExportRunning = false;
    }
  }

  const DESKTOP_MAX_MESH_BYTES = 1024 * 1024 * 1024;

  function desktopMeshFilename(value) {
    if (typeof value !== "string") return null;
    const leaf = value.split(/[\\/]/).pop().replace(/[\u0000-\u001f\u007f]/g, "").trim();
    const match = leaf.match(/\.((?:stl|obj|ply|3mf))$/i);
    if (!match) return null;
    const suffix = `.${match[1].toLowerCase()}`;
    const stem = leaf.slice(0, -match[0].length).trim().slice(0, 240 - suffix.length);
    return `${stem || "form"}${suffix}`;
  }

  function decodedBase64Size(value) {
    if (typeof value !== "string" || !value.length || value.length % 4 !== 0) return null;
    if (!/^[A-Za-z0-9+/]*={0,2}$/.test(value)) return null;
    const padding = value.endsWith("==") ? 2 : (value.endsWith("=") ? 1 : 0);
    return (value.length / 4) * 3 - padding;
  }

  function desktopImportMesh(payload) {
    const name = desktopMeshFilename(payload?.name);
    const byteCount = decodedBase64Size(payload?.base64);
    if (!name || byteCount === null || byteCount > DESKTOP_MAX_MESH_BYTES) {
      showWeaveState("error", "That file couldn't be opened. Choose one STL, OBJ, PLY or 3MF model under 1 GB.", 400);
      return false;
    }
    try {
      const binary = window.atob(payload.base64);
      if (binary.length !== byteCount) throw new Error("decoded size mismatch");
      const bytes = new Uint8Array(byteCount);
      for (let index = 0; index < byteCount; index += 1) bytes[index] = binary.charCodeAt(index);
      activateMode("weave");
      setMeshFile(new File([bytes], name, { type: "application/octet-stream" }));
      return true;
    } catch (_error) {
      showWeaveState("error", "That model couldn't be read. Try opening it again.", 400);
      return false;
    }
  }

  const DESKTOP_MAX_PRINT_FILE_BYTES = 128 * 1024 * 1024;

  function desktopPrintFileName(value) {
    if (typeof value !== "string") return null;
    const leaf = value.split(/[\\/]/).pop().replace(/[\u0000-\u001f\u007f]/g, "").trim();
    if (!/\.gcode$/i.test(leaf)) return null;
    const stem = leaf.slice(0, -".gcode".length).trim().slice(0, 240 - ".gcode".length);
    return `${stem || "print"}.gcode`;
  }

  // File > Open Recent, Finder and the Dock hand a print file over as bytes.
  // It goes exactly where a print file chosen in the Model box goes: one
  // Clayline wrote brings back every setting of its job, and another slicer's
  // is rebuilt into a form.
  function desktopImportPrintFile(payload) {
    const name = desktopPrintFileName(payload?.name);
    const byteCount = decodedBase64Size(payload?.base64);
    if (!name || byteCount === null || byteCount > DESKTOP_MAX_PRINT_FILE_BYTES) {
      showWeaveState("error", "That print file couldn't be opened. Choose one G-code file under 128 MB.", 400);
      return false;
    }
    try {
      const binary = window.atob(payload.base64);
      if (binary.length !== byteCount) throw new Error("decoded size mismatch");
      const bytes = new Uint8Array(byteCount);
      for (let index = 0; index < byteCount; index += 1) bytes[index] = binary.charCodeAt(index);
      activateMode("weave");
      setDroppedFile(new File([bytes], name, { type: "application/octet-stream" }));
      return true;
    } catch (_error) {
      showWeaveState("error", "That print file could not be read.", 400);
      return false;
    }
  }

  // `fromPrint` is a form made from a print file landing: its placement,
  // range and switched-off weaves are already written, and it is either
  // folded into the restore's own step or recorded as the next one.
  function setMeshFile(file, {
    fromPrint = null, wallTile = false, patterned = false, oneLine = false, inside = null,
    tileName = "", pressed = 1, lay = null, shapeMaker = null,
  } = {}) {
    if (!file) return;
    if (!/\.(stl|obj|ply|3mf|gcode)$/i.test(file.name)) {
      showWeaveState("error", "Choose one STL, OBJ, PLY, or 3MF mesh, or a print file.", 400);
      return;
    }
    // A wall tile's own Weaves and Images go back to it before any other
    // model lands (requested 2026-12-09).
    giveTileBack();
    // Any other model takes the last wall tile's line down with it.
    if (!wallTile) forgetWallTile();
    bumpFormGeneration();
    if (!fromPrint) {
      // Whatever was waiting to be recorded is its own step, and the new model
      // is the next one: Undo brings the earlier model back, placed as it was.
      window.claylineHistoryControls?.commitField?.();
      commitPendingWeaveEdit();
    }
    // Any model that is not a wall tile has the pot's own Inside, Supports
    // and Vase mode back (requested 2026-12-08).
    if (!wallTile && !insideOnWall()) releaseInside();
    // Any model loaded over a form made from a print file is the model the
    // file was sliced from: it goes where the file printed it. Another
    // slicer's print file is a form of its own, already at the size it
    // printed, never that model.
    // A wall tile is never that model either: it stands as its own file says.
    const swapped = fromPrint || wallTile || shapeMaker || /\.gcode$/i.test(file.name)
      ? null
      : swapFormFromPrint(file);
    if (wallTile) standWallTile(patterned, oneLine, inside);
    if (shapeMaker) {
      S.supportedRestore = null;
      weaveStateWriter?.suspend(() => {
        if (shapeMaker.layers != null) setVesselFloor(shapeMaker.layers);
        if (shapeMaker.create) placeAtSourceSize(weaveSwitchesOf(patternObject()));
      });
      setWeaveProjectStatus("");
    }
    S.file = file;
    adoptWeaveModel(file);
    if (wallTile && S.modelToken) {
      S.tileModels.set(S.modelToken, tileName || file.name);
      if (Number.isFinite(pressed) && pressed >= 0 && pressed < 1) S.tilePress.set(S.modelToken, pressed);
      if (lay && (lay.skips || ["across", "shift", "up"].every((key) => Number.isFinite(lay[key])))) {
        S.tileLay.set(S.modelToken, cloneJson(lay));
      }
    }
    syncWallTileBanner();
    if (fromPrint) S.fromPrint.set(S.modelToken, fromPrint.record);
    if (swapped) S.fromPrint.set(S.modelToken, swapped);
    // A form made from a print is at the size it printed, which no inch can
    // explain.
    S.inchesBannerEvaluated = Boolean(fromPrint || shapeMaker);
    S.restoreAwaitingModel = null;
    syncWeaveEmptyState();
    if (S.restoreAwaitingMesh) {
      S.restoreAwaitingMesh = false;
    } else {
      S.islandStopDeclined = false;
      S.topLayer = "nearest";
    }
    $("#weaveInchesBanner").hidden = true;
    syncWeaveProjectControls();
    syncFormFromPrint();
    if (fromPrint?.fold) {
      // The form, its placement and its range join the restore's own step, so
      // one Undo takes the whole print file back.
      weaveHistoryGestureActive = false;
      weaveStateWriter?.cancel();
      weaveHistory?.amend(() => weaveHistoryEntry());
    } else {
      commitWeaveStep();
    }
    keepRecentWeaveModels();
    beginMetric();
    uploadMesh();
  }

  // Puts a newly loaded model on the undo shelf and makes it the one on the
  // table. The shelf holds files in memory only.
  function adoptWeaveModel(file) {
    S.modelToken = weaveModelShelf ? weaveModelShelf.add(file) : null;
    S.sliceFromCache = false;
  }

  // A wall tile from Tessellations. Its file holds the size it prints at and
  // the way it stands on the bed, and its surface is the design. So whatever
  // the last model left behind that would change either is cleared as part of
  // loading it: a turn, stretch, nudge or typed height, a print range, and any
  // Weave or Image, which would be laid over the relief. Otherwise the tile
  // would come out the wrong size or shape and the wall would not fit together.
  // Written the way a project lands, inside the step that loads the model, so
  // one Undo brings the earlier model back exactly as it was. A print file
  // still waiting for its model gets no say here either: its top rule and its
  // stop are overwritten below, and loading the tile ends the wait. One made
  // with supports is let go of outright: held on to, it would have the tile
  // turned away as a different form.
  //
  // A tile of a wall that has Weaves and Images of its own keeps them: they
  // are the wall's, the tile is drawn deep enough for them, and its file says
  // where on the wall it sits, so they land on its face where the wall has them.
  //
  // A one-line tile is one open line on every layer, and a bottom, an inside
  // fill, supports and Vase mode each need a closed loop of clay. So Bottom
  // layers goes to 0, Interior to Hollow, and Supports and Vase mode off, as
  // they are for its print files (requested 2026-12-07). The same one Undo
  // brings them back.
  //
  // A tile comes with its wall's own Inside, Supports and Vase mode
  // (`inside`, requested 2026-12-08), as its print files have them: the
  // pot's own are held aside while it is on the table, never saved over, and
  // come back with the next model that is not a wall tile.
  function standWallTile(patterned = false, oneLine = false, inside = null) {
    S.supportedRestore = null;
    const weavesNow = patterned ? weaveSwitchesOf(patternObject()) : [];
    weaveStateWriter?.suspend(() => {
      if (inside) {
        holdThePot();
        S.insideOwner = "tile";
        writeInside(inside);
      } else if (oneLine) {
        setControlValue("#weaveBottomLayers", 0);
        const hollow = $('input[name="weaveInterior"][value="hollow"]');
        if (hollow) hollow.checked = true;
        if ($("#weaveZBlend").checked) {
          $("#weaveZBlend").checked = false;
          // As switching it off by hand does: the seam it chained goes back,
          // and a texture fitted with Vase mode is no longer the one built.
          const previous = ["scatter", "pinned"].includes(S.previousSeam)
            ? $(`input[name="weaveSeam"][value="${S.previousSeam}"]`)
            : null;
          if (previous) previous.checked = true;
          if (S.texturePreset) setActiveTexture(null);
        }
        // A pattern held exactly as it was restored is read in place of the
        // boxes, so it is given the same two settings.
        if (S.exactPattern) {
          S.exactPattern = {
            ...S.exactPattern,
            settings: { ...S.exactPattern.settings, bottom_layers: 0, z_blend: false },
          };
        }
        if (S.supports.enabled) {
          cancelSupportPick();
          S.supports = { ...supportSettings(S.supports), enabled: false };
          syncSupportSettings({ force: true });
        }
      }
      placeAtSourceSize(patterned ? weavesNow : null);
    });
  }

  function placeAtSourceSize(weaves) {
    writeFormSettings({
      placement: {
        up_axis: "z", scale: 1, fit_height: null,
        scale_x: 1, scale_y: 1, scale_z: 1, offset_x: 0, offset_y: 0,
        rotation_deg: 0, rotation_x_deg: 0, rotation_y_deg: 0,
      },
      range: { from: 1, to: 1, total: null, enabled: false },
      topLayer: "nearest",
      islandStopDeclined: false,
      weaveOn: weaves ? (index) => weaves[index] !== false : () => false,
      imageOn: weaves ? undefined : () => false,
    });
  }

  // What Mesh Mode would ask the engine for a wall tile opened now and sliced
  // as it stands: its slice and its final path, from the same two builders
  // every job uses, with only what standWallTile clears written over. So the
  // print file Tessellations saves for a tile is the one Mesh Mode would give
  // it. Nothing on the page changes: the model on the table stays as it is.
  // `patterned` is a wall that has Weaves and Images of its own: they stay on.
  function wallTileRequests({ patterned = false } = {}) {
    const slice = slicePayload();
    ["mesh_id", "restore_id", "top_layer", "island_stop"].forEach((key) => delete slice[key]);
    slice.layer_range = null;
    const path = modulationPayload("settle");
    ["slice_id", "restore_id", "verify_supported_restore", "island_stop", "wall_press", "wall_lay"]
      .forEach((key) => delete path[key]);
    path.layer_range = null;
    path.island_range_auto = false;
    if (!patterned) {
      path.pattern.settings.wave_on = false;
      (path.pattern.extra_weaves || []).forEach((entry) => { entry.settings.wave_on = false; });
      (path.pattern.images || []).forEach((image) => { image.enabled = false; });
    }
    return { slice, path };
  }

  // The Weaves and Images as they are set now, for a wall in Tessellations,
  // with the two things Mesh Mode may be set to that a patterned wall cannot
  // print with. Nothing on the page changes.
  function wallPattern() {
    return {
      // While a wall tile's own Weaves and Images are in the panels, the
      // wall's are the wall's (requested 2026-12-09).
      pattern: heldTile() ? wallAgain(patternObject(), JSON.parse(S.tileHeld.wall)) : patternObject(),
      vase: Boolean($("#weaveZBlend")?.checked),
      supports: Boolean(S.supports?.enabled),
    };
  }

  // ------------------------------------------------- the wall's own Inside
  // A Tessellations wall keeps its own Bottom, Interior, Supports and Vase
  // mode, and a pot keeps its own (requested 2026-12-08). Mesh Mode's own
  // controls show them, so nothing is copied: while they sit on the wall's
  // rail they hold the wall's values, and while a wall tile opened from it is
  // on the table they hold the tile's. The pot's own are held aside meanwhile
  // and come back with the next model that is not a wall tile. Only the
  // pot's are ever saved, and only the pot's go into a pot's undo steps.
  const INSIDE_BOXES = Object.freeze([
    "#weaveBottomLayers", "#weaveBottomOverlap", "#weaveInfillSpacing", "#weaveInfillAngle",
    "#weaveInfillBaseLayers", "#weaveInfillCapLayers", "#weaveInfillRampLayers",
  ]);
  const INSIDE_RADIOS = Object.freeze([
    "weaveInterior", "weaveSolidPattern", "weaveInfillPattern", "weaveSeam",
  ]);
  const INSIDE_SWITCHES = Object.freeze(["#weaveBottomAlternate", "#weaveZBlend"]);
  // What a restored or fitted pattern holds in place of the boxes.
  const INSIDE_HELD_KEYS = Object.freeze(["bottom_layers", "z_blend", "seam", "overlap_fraction"]);
  // Set while the controls are read as the pot's own.
  let readingThePot = false;

  const insideOnWall = () => S.insideOwner === "wall";
  const modelIsWallTile = () => Boolean(S.modelToken) && S.tileModels.has(S.modelToken);

  function heldInside(pattern) {
    const settings = pattern?.settings;
    if (!settings || typeof settings !== "object") return null;
    return Object.fromEntries(INSIDE_HELD_KEYS.map((key) => [key, key in settings
      ? cloneJson(settings[key]) : undefined]));
  }

  function writeHeldInside(settings, held) {
    if (!settings || typeof settings !== "object" || !held) return;
    INSIDE_HELD_KEYS.forEach((key) => {
      if (held[key] === undefined) delete settings[key];
      else settings[key] = cloneJson(held[key]);
    });
  }

  // The same four as the boxes hold them, read the way patternObject reads them.
  function heldFromControls() {
    return {
      bottom_layers: Math.max(0, Math.trunc(numberValue("#weaveBottomLayers", 0))),
      z_blend: $("#weaveZBlend").checked,
      seam: checkedValue("weaveSeam"),
      overlap_fraction: numberValue("#weaveBottomOverlap", 0.2),
    };
  }

  // A restored or fitted pattern is read with its own bottom, vase mode, seam
  // and overlap only while the controls are the pot's: read as the pot's
  // while another's show, it takes the pot's held aside; while the wall's or
  // a tile's show, it takes theirs from the controls (requested 2026-12-08).
  function overlayHeldInside(settings, kind) {
    if (readingThePot && S.potInside) {
      writeHeldInside(settings, S.potInside.held?.[kind] || S.potInside.held?.controls);
    } else if (S.insideOwner !== "pot") {
      writeHeldInside(settings, heldFromControls());
    }
  }

  // Everything the Inside panel, the Supports panel and the Vase mode switch
  // hold, exactly as they hold it.
  function insideRecord() {
    return {
      boxes: Object.fromEntries(INSIDE_BOXES.map((selector) => [selector, $(selector).value])),
      radios: Object.fromEntries(INSIDE_RADIOS.map((name) => [name, checkedValue(name, "")])),
      switches: Object.fromEntries(INSIDE_SWITCHES.map((selector) => [selector, $(selector).checked])),
      previousSeam: S.previousSeam,
      supports: supportSettings(S.supports),
      held: {
        exact: heldInside(S.exactPattern),
        texture: heldInside(S.texturePattern),
        controls: heldFromControls(),
      },
    };
  }

  // Puts a record into the controls as they are, sending no events, so
  // nothing here is a change of anyone's: syncing them is the caller's.
  function writeInsideRaw(record) {
    Object.entries(record.boxes || {}).forEach(([selector, value]) => {
      const box = $(selector);
      if (box) box.value = value;
    });
    Object.entries(record.radios || {}).forEach(([name, value]) => {
      const input = value ? $(`input[name="${name}"][value="${value}"]`) : null;
      if (input) input.checked = true;
    });
    Object.entries(record.switches || {}).forEach(([selector, on]) => {
      const control = $(selector);
      if (control) control.checked = Boolean(on);
    });
    S.previousSeam = record.previousSeam || S.previousSeam;
    S.supports = supportSettings(record.supports);
  }

  function writeInside(record) {
    cancelSupportPick();
    writeInsideRaw(record);
    S.supportPlacementId = "";
    syncSupportSettings({ force: true });
    syncControls();
  }

  // What the controls hold, read as the pot's own while another's show.
  function asThePot(read) {
    const pot = S.potInside;
    if (!pot) return read();
    const shown = insideRecord();
    writeInsideRaw(pot);
    readingThePot = true;
    try {
      return read();
    } finally {
      readingThePot = false;
      writeInsideRaw(shown);
    }
  }

  // The studio uses one set of controls for two independent surfaces. Park
  // the full precision recipe, including embedded pictures, when switching.
  // The printer remains shared and the Inside panel has its own owner.
  let formSurface = null;
  let wallSurface = null;

  function captureSurface() {
    return {
      pattern: patternObject(), weave: S.selectedWeave, image: S.selectedImage,
      texture: S.texturePreset || null, textures: S.extraWeaves.map((row) => row.texture || null),
      flowAuto: S.flowColorAutoArmed, flowChoice: S.flowColorUserOverride,
      scope: S.scope, follows: S.wavelengthFollows,
    };
  }

  function showSurface(surface) {
    if (!surface?.pattern) return;
    const swap = () => {
      const inside = insideRecord();
      S.landingWeave = surface.weave ?? 0;
      S.selectedImage = surface.image ?? 0;
      applyCanonicalPattern(surface.pattern, surface.scope);
      if (surface.texture) setActiveTexture(surface.texture, surface.pattern);
      restoreWeaveTextureChips(surface.textures);
      S.flowColorAutoArmed = surface.flowAuto ?? false;
      S.flowColorUserOverride = surface.flowChoice ?? null;
      writeInsideRaw(inside);
      syncControls();
    };
    if (weaveStateWriter) weaveStateWriter.suspend(swap);
    else swap();
  }

  function enterWallSurface() {
    // A tile explicitly handed to Mesh Mode keeps its own hand-off protocol.
    if (!window.claylineWallStudio || !startWeaves || formSurface) return;
    if (modelIsWallTile() && S.tilePatterned.has(S.modelToken)
      && S.tileSources.get(S.modelToken)?.linked() !== false) return;
    commitPendingWeaveEdit();
    formSurface = captureSurface();
    showSurface(wallSurface || { pattern: startWeaves });
  }

  function meshSurfaceName() {
    const p = formSurface?.pattern;
    if (!p || !S.file) return "";
    const decorated = p.images?.length || p.extra_weaves?.length || p.name !== "flat"
      || !curveIsFlat(p.extrusion) || (p.settings.flow_lobes ?? 1) !== 1 || (p.settings.flow_coves ?? 1) !== 1;
    return decorated ? S.file.name : "";
  }

  // A wall edit must never enter the pot's autosave or undo stack.
  function withFormSurface(snapshot) {
    if (!formSurface) return snapshot;
    snapshot.pattern_json = JSON.stringify(formSurface.pattern);
    snapshot.schema = weaveSettingsSchemaFor(snapshot.pattern_json, snapshot.support_settings);
    snapshot.slice.wavelength_follows_nozzle = formSurface.follows;
    return snapshot;
  }

  // What is saved: always the pot's own, and the wall's Weaves and Images
  // while a wall tile's own are in the panels (requested 2026-12-09).
  function storedWeaveSnapshot() {
    return withFormSurface(asTheWall(asThePot(() => weaveSettingsSnapshot())));
  }

  // What an undo step holds: the model's own. On the wall's rail that is the
  // pot's, unless the model on the table is a wall tile, which takes the wall's.
  function historyWeaveSnapshot() {
    return withFormSurface(insideOnWall() && !modelIsWallTile()
      ? asThePot(() => weaveSettingsSnapshot())
      : weaveSettingsSnapshot());
  }

  // The pot's own are held aside the first time another's go in.
  function holdThePot() {
    if (S.insideOwner === "pot") S.potInside = insideRecord();
  }

  // The pot's own come back, if they were held aside.
  function releaseInside() {
    const pot = S.potInside;
    S.potInside = null;
    S.insideOwner = "pot";
    if (!pot) return;
    // A restored or fitted pattern on screen now, even one an Undo brought
    // back from a tile, holds the pot's own again.
    writeHeldInside(S.exactPattern?.settings, pot.held?.exact || pot.held?.controls);
    writeHeldInside(S.texturePattern?.settings, pot.held?.texture || pot.held?.controls);
    writeInside(pot);
  }

  // A whole snapshot has landed: what it holds is a pot's, and nothing is
  // held aside any more. On the wall's rail nothing lands.
  function insideLanded() {
    if (insideOnWall()) return;
    S.potInside = null;
    S.insideOwner = "pot";
  }

  // The five settings a wall's job carries, in its own words, from the
  // controls as they stand: the Bottom layers box closes the edge a hollow
  // tile stands on, and under ribs the base and roof layers close its two
  // edges. Clay all through closes both itself, and only a hollow tile can
  // climb in one line.
  function insideNow() {
    const interior = interiorValues();
    const whole = (selector) => Math.max(0, Math.trunc(numberValue(selector, 0)));
    const job = {
      bottom_layers: interior.interior === "hollow"
        ? whole("#weaveBottomLayers")
        : interior.interior === "infill" ? interior.baseLayers : 0,
      interior: interior.interior,
      roof_layers: interior.interior === "infill" ? interior.capLayers : 0,
      supports: Boolean(S.supports?.enabled),
      vase: interior.interior === "hollow" && $("#weaveZBlend").checked,
    };
    return { job, record: insideRecord() };
  }

  // A record holding a wall's five settings, from the one it had, or from
  // the controls as they stand. Supports turned on with nothing to build
  // start with the base, as turning the base on in Mesh Mode does.
  function insideFor(job, record = null) {
    const next = cloneJson(record || insideRecord());
    const interior = ["hollow", "infill", "solid"].includes(job.interior) ? job.interior : "hollow";
    const whole = (value) => String(Math.max(0, Math.trunc(Number(value) || 0)));
    next.radios.weaveInterior = interior;
    next.boxes["#weaveBottomLayers"] = interior === "hollow" ? whole(job.bottom_layers) : "0";
    if (interior === "infill") {
      next.boxes["#weaveInfillBaseLayers"] = whole(job.bottom_layers);
      next.boxes["#weaveInfillCapLayers"] = whole(job.roof_layers);
    }
    const vase = interior === "hollow" && Boolean(job.vase);
    if (vase && next.radios.weaveSeam !== "chained") {
      if (next.radios.weaveSeam) next.previousSeam = next.radios.weaveSeam;
      next.radios.weaveSeam = "chained";
    } else if (!vase && next.switches["#weaveZBlend"]
      && ["scatter", "pinned"].includes(next.previousSeam)) {
      next.radios.weaveSeam = next.previousSeam;
    }
    next.switches["#weaveZBlend"] = vase;
    const supports = supportSettings(next.supports);
    if (job.supports && !supports.enabled) {
      supports.enabled = true;
      if (!supports.foot.enabled && !supports.repeated_curtains.enabled
        && !supports.placements.some((row) => row.enabled)) supports.foot.enabled = true;
    } else if (!job.supports) {
      supports.enabled = false;
    }
    next.supports = supports;
    return next;
  }

  // The controls go to the wall's rail with the wall's record in them.
  function lendInside(record) {
    // The pot's own are held aside as the controls first go to the wall, and
    // the wall's step reads the pot's: that lets its kept read go. Lent again,
    // the pot's stay as they were held.
    if (S.insideOwner !== "wall") wallMoved();
    holdThePot();
    S.insideOwner = "wall";
    writeInside(record);
  }

  // The controls come home. A wall tile on the table keeps the wall's
  // record, which is the tile's; any other model has the pot's back.
  function returnInside() {
    wallMoved();
    if (!insideOnWall()) return;
    if (modelIsWallTile()) {
      S.insideOwner = "tile";
      syncControls();
      return;
    }
    releaseInside();
  }

  // The line at the top of the rail while a wall tile is on the table, with
  // the way back to its wall.
  function syncWallTileBanner() {
    const banner = $("#weaveWallTileBanner");
    if (!banner) return;
    const name = modelIsWallTile() ? S.tileModels.get(S.modelToken) : null;
    banner.hidden = !name;
    if (name) {
      $("#weaveWallTileBannerText").textContent = `Tile ${name} from your wall, with the wall's settings. `
        + "Changes here are for this tile only.";
    }
  }

  // While Tessellations is showing, the Pattern and Images panels sit on its
  // rail and shape its wall. Every change to them is passed there, and the
  // form on Mesh Mode's own table waits: nothing is asked of the engine for
  // it until Mesh Mode is shown again, when it is checked once.
  function wallHasThePattern(atOnce) {
    if (S.activeMode !== "tessellations") return false;
    S.patternChangedOnWall = true;
    window.clearTimeout(S.timers.modulate);
    cancelPendingSettle();
    weaveStateWriter?.schedule();
    window.claylineTessellations?.patternChanged?.(atOnce);
    return true;
  }

  // While Tessellations is showing, the Printer panel sits on its rail too
  // (requested 2026-12-06), and the wall is drawn for its coil. A new printer
  // places the form on Mesh Mode's own table again, which waits until Mesh
  // Mode is shown: nothing is sent for it in the background.
  function wallHasThePrinter() {
    if (S.activeMode !== "tessellations") return false;
    S.printerChangedOnWall = true;
    weaveStateWriter?.schedule();
    window.claylineTessellations?.printerChanged?.();
    return true;
  }

  // The printer, coil width and layer height a slice is asked for now, for a
  // wall in Tessellations: the boxes as slicePayload sends them, and what the
  // engine would take from the nozzle for a box left empty.
  function printerSettings() {
    return printerOf({
      profile: $("#weaveProfile").value,
      nozzle: selectedNozzle(),
      bead_width: numberValue("#weaveBeadWidth"),
      layer_height: numberValue("#weaveLayerHeight"),
    });
  }

  // The same three from a snapshot's slice, read the same way, so a wall
  // file's job is checked for the printer it brings before anything changes
  // (requested 2026-12-08).
  function printerOf(slice) {
    const nozzle = Number.isFinite(slice?.nozzle) ? slice.nozzle : 5;
    const coil = Number(slice?.bead_width);
    const layer = Number(slice?.layer_height);
    return {
      profile: slice?.profile,
      coil_mm: coil > 0 ? coil : nozzle,
      layer_mm: layer > 0 ? layer : derivedLayerHeight(nozzle),
    };
  }

  // ------------------------------------------------ a wall file's Mesh Mode
  // What opening a wall file puts back in Mesh Mode (requested 2026-12-08):
  // only what its tiles are drawn for, so a cracked tile can be made again.
  // The printer, nozzle, coil width, layer height, first layer height and
  // sample spacing, set as a project sets them, and the Weaves and Images,
  // through the path Load pattern takes. Never applyWeaveSettings, which also
  // moves the pot's placement and range. Flow, start charge, Start, Keep clay
  // flowing and Ignore hollows stay as they are, as do the pot's placement,
  // range, Supports and Inside: the Inside panels hold whatever they held
  // before, the wall's while they are lent to it. One Mesh Mode Undo step.
  function takeWallSettings(snapshot) {
    const slice = snapshot.slice;
    commitPendingWeaveEdit();
    weaveStateWriter?.suspend(() => {
      ensureRestoreProfileOption(slice.profile);
      setControlValue("#weaveProfile", slice.profile);
      S.firstLayerFollows = slice.first_layer_follows !== false;
      S.sampleSpacingAuto = slice.sample_spacing_auto !== false;
      S.layerHeightFollows = slice.layer_height_follows_nozzle !== false;
      S.beadWidthFollows = slice.bead_width_follows_nozzle !== false;
      rebuildNozzleOptions();
      setControlValue("#weaveNozzle", slice.nozzle);
      setControlValue("#weaveLayerHeight", slice.layer_height);
      setControlValue("#weaveFirstLayer", slice.first_layer_height);
      setControlValue("#weaveSampleSpacing", slice.sample_spacing);
      setControlValue("#weaveBeadWidth", slice.bead_width);
      const inside = insideRecord();
      applyCanonicalPattern(snapshot.pattern_json);
      armFlowColorForCurrentPattern();
      // As a project's: the snapshot's word on the wavelength is the last.
      S.wavelengthFollows = slice.wavelength_follows_nozzle !== false;
      // The pattern carries a bottom, an interior and a seam of its own; the
      // panels keep the ones they held.
      writeInsideRaw(inside);
      syncSupportSettings({ force: true });
      syncControls();
      syncProfileFacts();
      // The form on Mesh Mode's own table is placed and checked for them when
      // Mesh Mode is seen again, as after any change made on the wall: a wall
      // file opens on the wall.
      S.printerChangedOnWall = true;
      S.patternChangedOnWall = true;
    });
    weaveStateWriter?.flush();
  }

  // ------------------------------------------- the wall's Undo, Redo and Reset
  // Undo and Redo on the wall step its Weaves and Images and the Printer
  // panel while they sit on its rail (requested 2026-12-09). A step holds the
  // Weaves and Images as a pot is saved with them, read with the pot's own
  // Inside, so the wall's Inside in the lent panels is never a change to them.
  // An uploaded picture is held in a step by a short name, each picture kept
  // once here, so no step copies a picture of up to 17 MB and no click on
  // the wall copies one to read a step. A name never leaves the page: a
  // step's Weaves take their pictures back before Mesh Mode is given them.
  const wallWeaves = () => picturesNamed(() => asThePot(() => JSON.stringify(patternObject())));
  const WALL_PICTURE = "wall-picture:";
  const wallPictures = new Map();
  const wallPictureNames = new Map();
  let wallPictureCount = 0;
  let wallStepReading = false;
  // The wall reads its step from Mesh Mode at most once per change
  // (requested 2026-12-09): the read is kept until something may have
  // changed what it holds, and the wall asks afresh where it cannot be sure.
  let wallStepRead = null;
  const wallMoved = () => {
    wallStepRead = null;
  };

  // Every change to Mesh Mode's settings passes its settled writer: a change
  // schedules a save, a commit point saves at once, and the wall's own writes
  // are made with saving suspended. Each lets the wall's kept read go. A save
  // of a change already scheduled has nothing more in it.
  function wallStepWriter(writer) {
    if (!writer) return writer;
    return Object.freeze({
      ...writer,
      schedule: () => {
        wallMoved();
        writer.schedule();
      },
      flush: () => {
        if (!writer.pending()) wallMoved();
        return writer.flush();
      },
      suspend: (callback) => {
        try {
          return writer.suspend(callback);
        } finally {
          wallMoved();
        }
      },
    });
  }

  // A control of Mesh Mode's touched, on its own rail or lent to the wall's,
  // lets the kept read go too, whatever its handler does.
  function wallStepWatch() {
    $$("[data-weave-section]").forEach((section) => {
      ["input", "change", "click", "pointerup", "keyup"].forEach((kind) => section.addEventListener(kind, wallMoved));
    });
  }

  function wallPictureName(picture) {
    let name = wallPictureNames.get(picture);
    if (!name) {
      wallPictureCount += 1;
      name = `${WALL_PICTURE}${wallPictureCount}`;
      wallPictureNames.set(picture, name);
      wallPictures.set(name, picture);
    }
    return name;
  }

  // `read`, with each Image's picture as its name. A texture or an exact
  // pattern is read without its own Images, which the Images list replaces.
  function picturesNamed(read) {
    const { images, exactPattern, texturePattern } = S;
    const lighter = (pattern) => {
      if (!pattern?.images) return pattern;
      const { images: _images, ...rest } = pattern;
      return rest;
    };
    const named = images.map((image) => (typeof image?.data_base64 === "string" && image.data_base64
      ? { ...image, data_base64: wallPictureName(image.data_base64) }
      : image));
    S.images = named;
    S.exactPattern = lighter(exactPattern);
    S.texturePattern = lighter(texturePattern);
    try {
      return read();
    } finally {
      S.images = images;
      S.exactPattern = exactPattern;
      S.texturePattern = texturePattern;
    }
  }

  // A step's Weaves and Images with their pictures back, or null when one is
  // no longer kept: then they are not put back at all.
  function picturesBack(json) {
    const pattern = JSON.parse(json);
    const images = Array.isArray(pattern?.images) ? pattern.images : [];
    for (const image of images) {
      const name = image?.data_base64;
      if (typeof name !== "string" || !name.startsWith(WALL_PICTURE)) continue;
      if (!wallPictures.has(name)) return null;
      image.data_base64 = wallPictures.get(name);
    }
    return pattern;
  }

  // The wall reads a step through here: Mesh Mode's snapshot is read once,
  // its Weaves and Images as the pot has them and its pictures named, and is
  // the one the wall is given until something changes it, or `fresh` asks.
  function readWallStep(read, fresh = false) {
    if (fresh || !wallStepRead) wallStepRead = picturesNamed(() => asThePot(() => weaveSettingsSnapshot()));
    wallStepReading = true;
    try {
      return read();
    } finally {
      wallStepReading = false;
    }
  }

  // Only the pictures the wall's steps still name stay kept.
  function keepWallPictures(steps) {
    const named = new Set();
    steps.forEach((json) => {
      if (typeof json !== "string") return;
      (json.match(new RegExp(`"${WALL_PICTURE}\\d+"`, "g")) || []).forEach((name) => named.add(name.slice(1, -1)));
    });
    wallPictures.forEach((picture, name) => {
      if (named.has(name)) return;
      wallPictures.delete(name);
      wallPictureNames.delete(picture);
    });
  }

  // A step put back: its Weaves and Images, its printer, coil and layer
  // settings, and the rest of the Printer panel (Clay flow, start charge,
  // Start and Keep clay flowing), each only when given. As a wall file opens,
  // never through applyWeaveSettings, and the Inside panels keep what they
  // hold: the wall's own while they are lent to it, the pot's held aside.
  // One Mesh Mode Undo step.
  function takeWallStep({ pattern_json: json = null, slice = null, export: kept = null } = {}) {
    const pattern = json ? picturesBack(json) : null;
    commitPendingWeaveEdit();
    weaveStateWriter?.suspend(() => {
      if (slice) {
        ensureRestoreProfileOption(slice.profile);
        setControlValue("#weaveProfile", slice.profile);
        S.firstLayerFollows = slice.first_layer_follows !== false;
        S.sampleSpacingAuto = slice.sample_spacing_auto !== false;
        S.layerHeightFollows = slice.layer_height_follows_nozzle !== false;
        S.beadWidthFollows = slice.bead_width_follows_nozzle !== false;
        rebuildNozzleOptions();
        setControlValue("#weaveNozzle", slice.nozzle);
        setControlValue("#weaveLayerHeight", slice.layer_height);
        setControlValue("#weaveFirstLayer", slice.first_layer_height);
        setControlValue("#weaveSampleSpacing", slice.sample_spacing);
        setControlValue("#weaveBeadWidth", slice.bead_width);
      }
      const inside = insideRecord();
      if (pattern) {
        applyCanonicalPattern(pattern);
        armFlowColorForCurrentPattern();
      }
      if (slice) S.wavelengthFollows = slice.wavelength_follows_nozzle !== false;
      if (kept) {
        setControlValue("#weaveFlow", kept.flow_multiplier);
        $("#weaveStartCharge").value = Number.isFinite(kept.start_charge_e) ? String(kept.start_charge_e) : "";
        setLeadIn(kept.lead_in);
        $("#weaveKeepFlowing").checked = kept.keep_clay_flowing !== false;
      }
      writeInsideRaw(inside);
      syncSupportSettings({ force: true });
      syncControls();
      syncProfileFacts();
      // Mesh Mode's own table catches up when it is seen again.
      if (slice || kept) S.printerChangedOnWall = true;
      if (pattern) S.patternChangedOnWall = true;
    });
    weaveStateWriter?.flush();
  }

  // The wall's Reset (requested 2026-12-09): the Weaves and Images back to
  // where Mesh Mode starts them, the studio's defaults' own. They are shared,
  // so Mesh Mode's go back too. Only they: the printer, Clay flow and the
  // pot's placement and range stay, the Inside panels keep what they hold,
  // and a Weave that follows the coil takes the spacing of the coil the
  // printer has. With no defaults read they stay, as Mesh Mode's own Reset
  // leaves them. One Mesh Mode Undo step.
  function takeWallStart() {
    if (!startWeaves) return false;
    commitPendingWeaveEdit();
    weaveStateWriter?.suspend(() => {
      const inside = insideRecord();
      applyCanonicalPattern(startWeaves);
      armFlowColorForCurrentPattern();
      if (S.wavelengthFollows) {
        setWeaveOneControl("#weaveWavelength", derivedWavelength(numberValue("#weaveBeadWidth", selectedNozzle())));
      }
      writeInsideRaw(inside);
      syncSupportSettings({ force: true });
      syncControls();
      S.patternChangedOnWall = true;
    });
    weaveStateWriter?.flush();
    return true;
  }

  // The settings a Tessellations wall's clay and printing time are worked
  // out from (requested 2026-12-07), read straight from their controls.
  // patternObject() is not called: it copies every Image, and this is read on
  // every change in the Printer panel.
  function wallClaySettings() {
    const inside = interiorValues();
    return {
      flow_multiplier: numberValue("#weaveFlow", 1),
      lead_in: leadInValue(),
      interior: inside.interior,
      bottom_layers: Math.max(0, Math.trunc(numberValue("#weaveBottomLayers", 0))),
      overlap_fraction: numberValue("#weaveBottomOverlap", 0.2),
      infill_spacing_beads: inside.spacingBeads,
      // Under Ribs a tile's closed edges count as solid layers, and a tile
      // card says when Supports are on, which the count leaves out
      // (requested 2026-12-08).
      infill_base_layers: inside.baseLayers,
      infill_cap_layers: inside.capLayers,
      supports: Boolean(S.supports?.enabled),
    };
  }

  // A tile is drawn for one coil width and layer height. When Mesh Mode is set
  // to others, the line under the model says so; the potter's printer settings
  // are never changed for them.
  function openWallTile(file, {
    name = "", coilMm = null, layerMm = null, patterned = false, oneLine = false, inside = null,
    pressed = 1, lay = null, own = null, source = null,
  } = {}) {
    if (!file || !MESH_SUFFIXES.test(file.name || "")) return false;
    S.openingTile = true;
    try {
      activateMode("weave");
    } finally {
      S.openingTile = false;
    }
    forgetWallTile();
    setMeshFile(file, {
      wallTile: true, patterned, oneLine, inside, pressed, lay,
      tileName: name || file.name.replace(MESH_SUFFIXES, ""),
    });
    // The line under the model is said once the tile has landed there.
    S.wallTile = {
      name: name || file.name.replace(MESH_SUFFIXES, ""), coilMm, layerMm, patterned, said: "",
    };
    // The tile's own Weaves and Images are in the panels while it is here,
    // and a change to them is for this tile alone (requested 2026-12-09).
    if (patterned && S.modelToken) {
      S.tilePatterned.add(S.modelToken);
      holdTile(S.wallTile.name, own, lay);
      if (source) {
        S.tileSources.set(S.modelToken, source);
        source.key = source.prepare(JSON.parse(S.tileHeld.wall), patternObject(), S.tileHeld.lays)?.key;
      }
    }
    return true;
  }

  // Coil width sets a tile's size; Layer height is what its steep edges were
  // eased for. Each is spoken of only when it differs, in the unit the two
  // boxes hold.
  function wallTileLine(name, coilMm, layerMm, patterned = false) {
    const differs = (wanted, selector) => (
      Number.isFinite(wanted) && Math.abs(wanted - numberValue(selector, wanted)) > 0.005
    );
    // Inches to four places: typed back into the box, they are the same coil.
    const length = (mm) => (window.claylineUnits?.current === "in"
      ? `${Number(window.claylineUnits.fromMm(mm).toFixed(4))} in`
      : `${Number(Number(mm).toFixed(2))} mm`);
    const arrived = patterned
      ? `Wall tile ${name} is here at the size it prints, with the wall's Weaves and Images on its face.`
      : `Wall tile ${name} is here at the size it prints, with Weaves and Images off.`;
    const coil = differs(coilMm, "#weaveBeadWidth");
    const layer = differs(layerMm, "#weaveLayerHeight");
    if (!coil && !layer) return `${arrived} Slice it as it stands.`;
    if (!coil) {
      return `${arrived} Its steep edges are eased for ${length(layerMm)} layers: `
        + "set Layer height to match before you slice, or they may lean out further than the clay holds.";
    }
    if (!layer) {
      return `${arrived} It is drawn for a ${length(coilMm)} coil: `
        + "set Coil width to match before you slice, or it prints at the wrong size.";
    }
    return `${arrived} It is drawn for a ${length(coilMm)} coil and ${length(layerMm)} layers: `
      + "set Coil width and Layer height to match before you slice, or it prints at the wrong size.";
  }

  // The tile is on the table: its line is said now, and not before.
  function wallTileLanded() {
    const tile = S.wallTile;
    if (!tile) return;
    if (tile.said) {
      resayWallTile();
      return;
    }
    tile.said = wallTileLine(tile.name, tile.coilMm, tile.layerMm, tile.patterned);
    setWeaveProjectStatus(tile.said);
  }

  // The line speaks of Coil width, Layer height and the Weaves and Images as
  // they stood when the tile arrived. While it is still the line showing, it
  // is worked out again when one of them changes, and it comes down once a
  // Weave or Image is on: the tile no longer prints as it stands. A tile that
  // arrived with its wall's own Weaves and Images keeps its line through that.
  function resayWallTile() {
    const tile = S.wallTile;
    if (!tile || !tile.said) return;
    const line = $("#weaveProjectStatus");
    if (!line || line.textContent !== tile.said) {
      // Something else has been said there since.
      S.wallTile = null;
      return;
    }
    const pattern = patternObject();
    if (!tile.patterned
      && (weaveSwitchesOf(pattern).some(Boolean) || imageSwitchesOf(pattern).some(Boolean))) {
      forgetWallTile();
      return;
    }
    tile.said = wallTileLine(tile.name, tile.coilMm, tile.layerMm, tile.patterned);
    setWeaveProjectStatus(tile.said);
  }

  // ------------------------------------------- a wall tile's own Weaves and Images
  // While a wall tile with its wall's Weaves and Images is on the table, the
  // wall's are held aside, as the pot's Inside is, and the tile's own are in
  // the panels. When Mesh Mode is left, or another model comes, whatever
  // differs from the wall's goes back to the tile on its wall, and the wall's
  // come back here. Neither swap is an Undo step (requested 2026-12-09).
  const heldTile = () => (S.tileHeld && S.tileHeld.token === S.modelToken ? S.tileHeld : null);
  // A Weave's own settings that a tile may make its own (the engine's
  // clayline.same_pattern.weave_setting_keys).
  const TILE_OWN_KEYS = [
    "amplitude", "wavelength", "twist", "extrusion_phase_offset", "follow_lobes", "follow_coves",
    "layer_skip_enabled", "layer_skip_start", "layer_skip_on", "layer_skip_off", "layer_skip_end",
    "fade_in_layers", "fade_out_layers", "flow_lobes", "flow_coves", "wavelength_follows_nozzle",
    "wave_on", "hold_wave_count", "rotate_deg", "rotate_design", "band_spacing_mm", "wave_sharp", "wave_lean",
    "stretch_mode", "stretch_ratio", "stretch_repeats",
    "swell_mode", "swell_axis", "swell_amount", "swell_repeats",
    "twirl_mode", "twirl_amount", "twirl_repeats",
  ];

  // The swap is written into the step on screen, never a step of its own, so
  // an Undo after a change made to the tile lands on the tile's own again.
  function quietly(change) {
    const swap = () => amendStudioChange(change);
    if (weaveStateWriter) weaveStateWriter.suspend(swap);
    else swap();
  }

  // The wall's pattern with a tile's own changes made, as Tessellations
  // keeps them (clayline.same_pattern.apply_own), or null for none.
  function ownPattern(wall, own) {
    if (!own || typeof own !== "object") return null;
    if (window.claylineWallStudio) return window.claylineTessellations.applyOwn(wall, own);
    const parts = ["wave", "extrusion", "name", "seed"];
    const pattern = cloneJson(wall);
    const extras = Array.isArray(pattern.extra_weaves) ? pattern.extra_weaves : [];
    let changed = false;
    (Array.isArray(own.weaves) ? own.weaves : []).forEach((change, index) => {
      const top = index === 0 ? pattern : extras[index - 1];
      if (!change || !top) return;
      top.settings = top.settings || {};
      Object.entries(change).forEach(([key, value]) => {
        if (parts.includes(key)) top[key] = cloneJson(value);
        else if (TILE_OWN_KEYS.includes(key)) top.settings[key] = cloneJson(value);
        else return;
        changed = true;
      });
    });
    const images = Array.isArray(pattern.images) ? pattern.images : [];
    (Array.isArray(own.images) ? own.images : []).forEach((change, index) => {
      if (!change || !images[index]) return;
      Object.entries(change).forEach(([key, value]) => {
        if (key === "lay") return;
        images[index][key] = cloneJson(value);
        changed = true;
      });
    });
    return changed ? pattern : null;
  }

  // The Weaves and Images in the panels with the wall's own put back in each
  // Weave and Image a tile can make its own. Anything else changed here is
  // the wall's, as it always was: a setting every tile shares, or a Weave or
  // Image added (requested 2026-12-09).
  function wallAgain(now, wall) {
    // The tile's additions and removals are local too. Its stored base
    // stays intact so no new layer can appear on a neighbouring tile.
    if (window.claylineWallStudio) return cloneJson(wall);
    const parts = ["wave", "extrusion", "name", "seed"];
    const own = new Set(TILE_OWN_KEYS);
    const pattern = cloneJson(now);
    const nowExtras = Array.isArray(pattern.extra_weaves) ? pattern.extra_weaves : [];
    const wallExtras = Array.isArray(wall.extra_weaves) ? wall.extra_weaves : [];
    [pattern, ...nowExtras].forEach((top, index) => {
      const was = index === 0 ? wall : wallExtras[index - 1];
      if (!top || !was) return;
      parts.forEach((key) => {
        if (key in was) top[key] = cloneJson(was[key]);
        else delete top[key];
      });
      top.settings = top.settings || {};
      own.forEach((key) => {
        if (was.settings && key in was.settings) top.settings[key] = cloneJson(was.settings[key]);
        else delete top.settings[key];
      });
    });
    const wallImages = Array.isArray(wall.images) ? wall.images : [];
    if (Array.isArray(pattern.images)) {
      pattern.images = pattern.images.map((image, index) => (
        wallImages[index] ? cloneJson(wallImages[index]) : image
      ));
    }
    return pattern;
  }

  // A snapshot with the wall's Weaves and Images in it, while a tile's own
  // are in the panels.
  function asTheWall(snapshot) {
    const held = heldTile();
    if (!held || !snapshot || typeof snapshot.pattern_json !== "string") return snapshot;
    try {
      const pattern = wallAgain(JSON.parse(snapshot.pattern_json), JSON.parse(held.wall));
      return { ...snapshot, pattern_json: JSON.stringify(pattern) };
    } catch {
      return snapshot;
    }
  }

  // A Weave or an Image taken off while a tile's own are in the panels goes
  // from the wall too, and from the tile's choices. The wall's own of it is
  // kept, newest last, so Undo brings it back as the wall had it
  // (requested 2026-12-09). ``term`` tells it apart.
  function tileTermRemoved(kind, index, term = null) {
    const held = heldTile();
    if (window.claylineWallStudio && S.activeMode !== "tessellations") {
      if (held?.lays) held.lays[kind].splice(index, 1);
      return;
    }
    if (held) {
      const wall = JSON.parse(held.wall);
      let mine = null;
      if (kind === "weaves" && index >= 1 && Array.isArray(wall.extra_weaves)) {
        mine = wall.extra_weaves.splice(index - 1, 1)[0] ?? null;
      }
      if (kind === "images" && Array.isArray(wall.images)) mine = wall.images.splice(index, 1)[0] ?? null;
      held.wall = JSON.stringify(wall);
      let lay = null;
      if (held.lays && Array.isArray(held.lays[kind])) lay = held.lays[kind].splice(index, 1)[0] ?? null;
      // How its Skip layers and fades count on the wall goes with it
      // (requested 2026-12-10).
      const handed = S.tileLay.get(S.modelToken);
      let skip = null;
      if (handed && handed.skips && Array.isArray(handed.skips[kind])) {
        skip = handed.skips[kind].splice(index, 1)[0] ?? null;
      }
      S.tileTermsTaken.push({ kind, index, term, wall: mine, lay, skip });
    }
    window.claylineTessellations?.termRemoved?.(kind, index, term);
  }

  // A Weave or an Image brought back by Undo or Redo at ``index``: while a
  // tile's own are in the panels, the wall's own of it comes back to the
  // wall, as kept when it went, or else as the panels have it, and the
  // tile's choice for it too (requested 2026-12-09).
  function tileTermRestored(kind, index, term = null) {
    const held = heldTile();
    if (window.claylineWallStudio && S.activeMode !== "tessellations") {
      if (held?.lays) {
        const original = window.claylineTessellations.tileOwn(held.name)?.lay;
        held.lays[kind].splice(index, 0, original?.[kind]?.[index] || "across");
      }
      return;
    }
    if (held) {
      const taken = S.tileTermsTaken;
      let at = -1;
      for (let look = taken.length - 1; look >= 0 && at < 0; look -= 1) {
        if (taken[look].kind === kind && taken[look].index === index && taken[look].term === term) at = look;
      }
      if (at < 0 && taken.length && taken.at(-1).kind === kind && taken.at(-1).index === index) {
        at = taken.length - 1;
      }
      const back = at >= 0 ? taken.splice(at, 1)[0] : null;
      const now = patternObject();
      const shown = kind === "weaves"
        ? (Array.isArray(now.extra_weaves) ? now.extra_weaves[index - 1] : null)
        : (Array.isArray(now.images) ? now.images[index] : null);
      const mine = back && back.wall ? back.wall : (shown ? cloneJson(shown) : null);
      const wall = JSON.parse(held.wall);
      const list = kind === "weaves" ? "extra_weaves" : "images";
      const place = kind === "weaves" ? index - 1 : index;
      if (mine && place >= 0) {
        wall[list] = Array.isArray(wall[list]) ? wall[list] : [];
        wall[list].splice(Math.min(place, wall[list].length), 0, mine);
        held.wall = JSON.stringify(wall);
      }
      if (held.lays && Array.isArray(held.lays[kind])) {
        const lays = held.lays[kind];
        while (lays.length < index) lays.push("across");
        lays.splice(index, 0, back && back.lay === "same" ? "same" : "across");
      }
      const handed = S.tileLay.get(S.modelToken);
      if (handed && handed.skips && Array.isArray(handed.skips[kind])) {
        const skips = handed.skips[kind];
        while (skips.length < index) skips.push("tile");
        skips.splice(index, 0, back && back.skip === "wall" ? "wall" : "tile");
      }
    }
    window.claylineTessellations?.termRestored?.(kind, index, term);
  }

  // Each Weave's and Image's own JSON, Weave 1 first, whatever order its
  // keys came in: what tells one apart when Undo or Redo takes one off or
  // brings one back. Weave 1 is never taken off.
  function termKeys(pattern) {
    return {
      weaves: [null, ...(Array.isArray(pattern?.extra_weaves) ? pattern.extra_weaves : []).map(sortedJson)],
      images: (Array.isArray(pattern?.images) ? pattern.images : []).map(sortedJson),
    };
  }

  // Where one Weave or Image was taken off or brought back between two
  // lists of them: { kind, index, removed, term } for each kind where
  // exactly that happened and nothing else moved. Anything more is left to
  // the wall, which keeps the choices of those at the front.
  function termShifts(before, after) {
    const found = [];
    ["weaves", "images"].forEach((kind) => {
      const was = before[kind];
      const now = after[kind];
      if (Math.abs(was.length - now.length) !== 1) return;
      const removed = was.length > now.length;
      const longer = removed ? was : now;
      const shorter = removed ? now : was;
      let at = kind === "weaves" ? 1 : 0;
      while (at < shorter.length && shorter[at] === longer[at]) at += 1;
      for (let index = at; index < shorter.length; index += 1) {
        if (shorter[index] !== longer[index + 1]) return;
      }
      found.push({ kind, index: at, removed, term: longer[at] });
    });
    return found;
  }

  function holdTile(name, own, lay) {
    if (!S.modelToken) return;
    const wall = patternObject();
    S.tileHeld = {
      token: S.modelToken,
      name,
      wall: JSON.stringify(wall),
      lays: lay && Array.isArray(lay.weaves)
        ? { weaves: [...lay.weaves], images: Array.isArray(lay.images) ? [...lay.images] : [] }
        : null,
    };
    S.wallLaid = null;
    const tile = ownPattern(wall, own);
    if (tile) quietly(() => applyCanonicalPattern(tile));
    syncTileLay();
  }

  function holdTileAgain() {
    if (S.tileHeld || !modelIsWallTile() || !S.tilePatterned.has(S.modelToken)) return;
    if (S.tileSources.get(S.modelToken)?.linked() === false) return;
    const name = S.tileModels.get(S.modelToken);
    let back = null;
    try {
      back = window.claylineTessellations?.tileOwn?.(name) || null;
    } catch {
      back = null;
    }
    if (back) holdTile(name, back.own, back.lay);
  }

  // An Undo or a Redo that lands on a step of another model. The tile it
  // takes off the table gets nothing back. A wall tile it brings back is
  // held again, as when Mesh Mode is shown again: against the wall's own
  // Weaves and Images as they stood before the step, in the step's shape,
  // and shown with the tile's own settings as the wall keeps them now. A
  // step on a tile may have held that tile's own settings when it was
  // made; they are never the wall's, and a change made here is for this
  // tile alone (requested 2026-12-09).
  function holdLandedTile(wallBefore) {
    if (S.tileHeld && S.tileHeld.token !== S.modelToken) {
      S.tileHeld = null;
      S.wallLaid = null;
    }
    if (!S.tileHeld && wallBefore && S.activeMode === "weave" && modelIsWallTile()
      && S.tilePatterned.has(S.modelToken) && S.tileSources.get(S.modelToken)?.linked() !== false) {
      const name = S.tileModels.get(S.modelToken);
      let back = null;
      try {
        back = window.claylineTessellations?.tileOwn?.(name) || null;
      } catch {
        back = null;
      }
      if (back) {
        const wall = wallAgain(patternObject(), wallBefore);
        const lay = back.lay;
        S.tileHeld = {
          token: S.modelToken,
          name,
          wall: JSON.stringify(wall),
          lays: lay && Array.isArray(lay.weaves)
            ? { weaves: [...lay.weaves], images: Array.isArray(lay.images) ? [...lay.images] : [] }
            : null,
        };
        S.wallLaid = null;
        const shown = ownPattern(wall, back.own) || wall;
        if (JSON.stringify(shown) !== JSON.stringify(patternObject())) applyCanonicalPattern(shown);
      }
    }
    syncTileLay();
  }

  function giveTileBack() {
    const held = S.tileHeld;
    if (!held) return;
    S.tileHeld = null;
    S.wallLaid = null;
    // An Undo took the tile off the table: what the panels show is that
    // step's own, and nothing goes back to the tile.
    if (held.token !== S.modelToken) {
      syncTileLay();
      return;
    }
    const source = S.tileSources.get(held.token);
    if (source) source.snapshot = captureSurface();
    const now = source?.snapshot?.pattern || patternObject();
    try {
      if (source?.linked() !== false)
        window.claylineTessellations?.tileBack?.(held.name, JSON.parse(held.wall), now, held.lays);
    } catch {
      // The wall is not there to take it: nothing is lost here but the change.
    }
    const wall = wallAgain(now, JSON.parse(held.wall));
    if (JSON.stringify(now) !== JSON.stringify(wall)) quietly(() => applyCanonicalPattern(wall));
    syncTileLay();
  }

  // Mesh Mode's Reset on a wall tile held here puts that tile back to its
  // wall's Weaves and Images: its own settings and its own choices go, and
  // the rest of the wall stays exactly as it is, every other tile's own
  // included (requested 2026-12-09: a change made here is for this tile
  // alone, never the rest of the wall). ``wall`` is the wall as it stands
  // now, read before Reset touched the panels: a Weave or Image added here,
  // or a setting every tile shares changed here, is the wall's and stays
  // (wallAgain). It runs inside the Reset's own step, so Mesh Mode's Undo
  // shows the tile's own settings again.
  function tileBackToItsWall(held, wall) {
    applyCanonicalPattern(wall);
    S.wallLaid = null;
    try {
      const tessellations = window.claylineTessellations;
      tessellations?.tileBack?.(held.name, JSON.parse(held.wall), wall, null);
      const lay = tessellations?.tileOwn?.(held.name)?.lay || null;
      held.lays = lay && Array.isArray(lay.weaves)
        ? { weaves: [...lay.weaves], images: Array.isArray(lay.images) ? [...lay.images] : [] }
        : null;
    } catch {
      // The wall is not there to take it: the tile's choices stay as they were.
    }
  }

  // Under the Weave and the Image shown, how it lies on its wall, for this
  // tile alone, in Mesh Mode's own words: on any wall that has steps, laid
  // across it or tile by tile (requested 2026-12-09).
  function syncTileLay() {
    const held = heldTile();
    const showing = S.activeMode === "weave" && Boolean(held && held.lays)
      && S.tileLay.has(S.modelToken);
    [
      ["#weaveTileLay", "weaveTileLay", "weaves", S.selectedWeave],
      ["#weaveTileImageLay", "weaveTileImageLay", "images", S.selectedImage],
    ].forEach(([box, name, kind, index]) => {
      const row = $(box);
      if (!row) return;
      const exists = kind === "weaves" || index < S.images.length;
      row.hidden = !(showing && exists);
      if (row.hidden) return;
      const value = held.lays[kind][index] === "same" ? "same" : "across";
      $$('input[name="' + name + '"]').forEach((radio) => {
        radio.checked = radio.value === value;
      });
    });
    syncTileNotes();
  }

  function bindTileLay() {
    [["weaveTileLay", "weaves"], ["weaveTileImageLay", "images"]].forEach(([name, kind]) => {
      $$('input[name="' + name + '"]').forEach((radio) => radio.addEventListener("change", () => {
        const held = heldTile();
        if (!radio.checked || !held || !held.lays) return;
        const index = kind === "weaves" ? S.selectedWeave : S.selectedImage;
        const lays = held.lays[kind];
        while (lays.length <= index) lays.push("across");
        lays[index] = radio.value;
        S.wallLaid = null;
        syncTileNotes();
        if (S.slice) scheduleModulation("settle");
      }));
    });
  }

  // Beside a box whose number is nudged on this tile, what it prints at and
  // why (requested 2026-12-09): the box keeps the number typed.
  function syncTileNotes() {
    const held = heldTile();
    const laid = held && S.activeMode === "weave" ? S.wallLaid : null;
    const weave = laid && Array.isArray(laid.weaves) ? laid.weaves[S.selectedWeave] : null;
    const moved = (index, tolerance) => Boolean(weave && weave.same && weave.lays && weave.moved)
      && Math.abs(weave.now[index] - weave.was[index]) > tolerance;
    const mm = (value) => (window.claylineUnits ? window.claylineUnits.fmt(value, 1) : `${Number(value).toFixed(1)} mm`);
    const meets = "on this tile, fitted so the waves meet the next tile's.";
    tileNote($("#weaveWavelengthField"), moved(0, 0.005) ? `Prints at ${mm(weave.now[0])} ${meets}` : "");
    tileNote($("#weaveWaveRotateField"), moved(1, 0.05)
      ? `Prints at ${Number(weave.now[1].toFixed(1))}° ${meets}` : "");
    tileNote($("#weaveTwistField"), moved(2, 0.0005)
      ? `Prints at ${Number(weave.now[2].toFixed(3))} cycles ${meets}` : "");
    const image = laid && Array.isArray(laid.images) ? laid.images[S.selectedImage] : null;
    const copies = image && image.same && image.lays && image.kind === "repeat"
      && Array.isArray(image.copies) && Array.isArray(image.size_mm) ? image : null;
    const sizeLabel = $('[data-image-key="pattern_size_mm"]')?.closest("label") || null;
    tileNote(sizeLabel, copies
      ? `Prints ${copies.copies[0]} across and ${copies.copies[1]} up this tile, each copy `
        + `${mm(copies.size_mm[0])} wide, fitted so they meet the next tile's.`
      : "");
  }

  function tileNote(field, words) {
    if (!field) return;
    let note = field.querySelector(".weave-on-this-tile");
    if (!words) {
      if (note) note.remove();
      return;
    }
    if (!note) {
      note = document.createElement("small");
      note.className = "weave-on-this-tile";
      field.append(note);
    }
    if (note.textContent !== words) note.textContent = words;
  }

  // Another model is on the table, or the tile never arrived: its line goes,
  // unless something else has been said there since.
  function forgetWallTile() {
    const tile = S.wallTile;
    S.wallTile = null;
    const line = $("#weaveProjectStatus");
    if (tile && tile.said && line && line.textContent === tile.said) setWeaveProjectStatus("");
  }

  // The last three models stay undoable, or fewer when their files together
  // pass WEAVE_MODEL_BYTES. Loading one more lets the steps made on the oldest
  // fall off the bottom of history, the way the step cap does.
  function keepRecentWeaveModels() {
    if (!weaveHistory || !weaveModelShelf) return;
    const models = weaveHistory.distinct("model").filter(Boolean);
    const heldBytes = () => models.reduce(
      (sum, token) => sum + (Number(weaveModelShelf.peek(token)?.size) || 0), 0,
    );
    while (
      models.length > WEAVE_MODEL_LIMIT
      || (models.length > 1 && models[0] !== S.modelToken && heldBytes() > WEAVE_MODEL_BYTES)
    ) {
      const oldest = models.shift();
      weaveHistory.forgetOldestWhile((entry) => !entry.model || entry.model === oldest);
    }
    const kept = weaveHistory.distinct("model").filter(Boolean);
    weaveModelShelf.keep(kept);
    for (const token of S.tileSources.keys()) if (!kept.includes(token)) S.tileSources.delete(token);
    // Slices and placed meshes of a model that is gone cannot come back.
    const live = new Set(kept.map((token) => JSON.stringify(token)));
    const ofLiveModel = (key) => {
      try {
        const parsed = JSON.parse(key);
        const mesh = typeof parsed.mesh === "string" ? JSON.parse(parsed.mesh) : parsed;
        return live.has(JSON.stringify(mesh.model));
      } catch (_error) {
        return false;
      }
    };
    weaveSliceShelf?.drop((_value, key) => !ofLiveModel(key));
    weaveMeshShelf?.drop((_value, key) => !ofLiveModel(key));
  }

  function setDroppedFile(file) {
    if (!file) return;
    if (file.name.toLowerCase().endsWith(PROJECT_SUFFIX)) {
      // A whole job dropped here opens as a job, in whichever rail saved it.
      $("#weaveFileInput").value = "";
      window.claylineProjectFiles?.open(file, file.name);
      return;
    }
    if (file.name.toLowerCase().endsWith(".gcode")) {
      // A print file Clayline saved brings back every setting of its job and
      // asks for its model by name. Any other slicer's print file is rebuilt
      // into a form from its clay-laying moves and loaded like a mesh.
      file.slice(0, 4096).text().then((head) => {
        if (head.includes("CLAYLINE_HEADER_BEGIN")) restoreFromGcode(file, { everything: true });
        else setMeshFile(file);
      }).catch(() => setMeshFile(file));
      return;
    }
    if (file.name.toLowerCase().endsWith(".json")) {
      loadPatternFile(file);
      return;
    }
    setMeshFile(file);
  }

  function syncShapeMaker() {
    const waiting = Boolean(S.restoreAwaitingModel || S.restoreRebuilding);
    $("#weaveFormIntro").hidden = waiting || Boolean(S.file);
    window.claylineShapeMaker?.sync(S.file, waiting);
  }

  const vesselFloorCounts = new WeakMap();
  function vesselFloor(source) {
    const { interior, baseLayers } = interiorValues();
    if (interior === "solid") return { on: true, reason: "Solid fills the entire form." };
    if (interior === "infill") {
      return { on: baseLayers > 0, reason: "For infill, use Base layers in Inside and floor." };
    }
    if (source && $("#weaveBottomLayers").disabled) {
      return { on: false, reason: $("#weaveBottomLayersHint").textContent };
    }
    const layers = source && heldFromControls().bottom_layers;
    return { on: !source || layers > 0, count: layers || vesselFloorCounts.get(source) || 3 };
  }

  function setVesselFloor(layers) {
    setControlValue("#weaveBottomLayers", layers);
    // Fitted and restored patterns supply the print settings in place of
    // the controls. Keep their other values at full precision.
    for (const pattern of [S.exactPattern, S.texturePattern]) {
      if (pattern?.settings) pattern.settings.bottom_layers = layers;
    }
  }

  async function openShapeMaker() {
    const source = S.file;
    const generation = S.formGeneration;
    const current = () => S.activeMode === "weave" && S.file === source
      && generation === S.formGeneration && !S.restoreRebuilding && !S.restoreAwaitingModel;
    await surfaceStarted;
    if (!current()) return;
    const floor = vesselFloor(source);
    window.claylineShapeMaker.request(source, weaveSettingsSnapshot().placement, (file, on = floor.on) => {
      // A Finder open may have changed the document while the sheet was up.
      if (!current()) return false;
      const layers = floor.reason ? null : on ? floor.count : 0;
      if (floor.count) vesselFloorCounts.set(file, floor.count);
      if (file === source) {
        // Toggling the floor alone can reuse the sliced rings.
        if (layers == null || on === floor.on) return true;
        commitPendingWeaveEdit();
        setVesselFloor(layers);
        beginMetric();
        syncControls();
        scheduleModulation("settle");
        commitWeaveStep();
      } else {
        setMeshFile(file, { shapeMaker: { create: !source, layers } });
      }
      return true;
    }, floor);
  }

  function bindMeshControls() {
    $("#weaveFileInput").addEventListener("change", (event) => setDroppedFile(event.target.files?.[0]));
    $("#weaveRemoveModel").addEventListener("click", removeWeaveModel);
    $("#weaveBackToWall")?.addEventListener("click", () => activateMode("tessellations"));
    $("#weaveLayFlat").addEventListener("click", toggleLayFlat);
    $("#weaveFlattenBase").addEventListener("click", flattenBase);
    $("#weaveOpenProjectButton").addEventListener("click", () => window.claylineProjectFiles?.chooser());
    $("#weaveEmptyOpenProjectButton").addEventListener("click", () => window.claylineProjectFiles?.chooser());
    $("#weaveEmptyChooseModelButton").addEventListener("click", () => $("#weaveFileInput").click());
    $("#weaveEmptyOpenModel").addEventListener("click", () => $("#weaveFileInput").click());
    $("#weaveEmptyShapeMaker").addEventListener("click", openShapeMaker);
    $("#weaveShapeMaker").addEventListener("click", openShapeMaker);
    $("#weaveFromPrintChoose")?.addEventListener("click", () => $("#weaveFileInput").click());
    $("#weaveSaveProjectButton").addEventListener("click", () => saveWeaveProject());
    const drop = $("#weaveDropZone");
    ["dragenter", "dragover"].forEach((name) => drop.addEventListener(name, (event) => {
      event.preventDefault();
      drop.classList.add("is-dragging");
    }));
    ["dragleave", "drop"].forEach((name) => drop.addEventListener(name, (event) => {
      event.preventDefault();
      drop.classList.remove("is-dragging");
    }));
    drop.addEventListener("drop", (event) => setDroppedFile(event.dataTransfer?.files?.[0]));

    $("#weaveInchesBannerApply").addEventListener("click", () => {
      setControlValue("#weaveScale", 25.4);
      $("#weaveFitHeight").value = "";
      $("#weaveInchesBanner").hidden = true;
      beginMetric();
      scheduleMesh();
    });
    $("#weaveInchesBannerDismiss").addEventListener("click", () => {
      $("#weaveInchesBanner").hidden = true;
    });
    $("#weaveScale").addEventListener("input", () => {
      if ($("#weaveScale").value !== "") $("#weaveFitHeight").value = "";
      beginMetric(); scheduleMesh();
    });
    $("#weaveFitHeight").addEventListener("input", () => {
      if ($("#weaveFitHeight").value !== "") $("#weaveScale").value = "";
      beginMetric(); scheduleMesh();
    });
    $("#weaveUpAxis").addEventListener("change", () => { beginMetric(); scheduleMesh(); });
    ["#weaveOffsetX", "#weaveOffsetY", "#weaveRotate", "#weaveRotateX", "#weaveRotateY", "#weaveScaleX", "#weaveScaleY", "#weaveScaleZ"].forEach((selector) => {
      $(selector).addEventListener("input", () => { beginMetric(); scheduleMesh(); });
    });
    $("#weaveResetPlacement")?.addEventListener("click", () => {
      // Five dispatches share scheduleMesh's own debounce timer slot (each
      // clears the previous), so this is one re-prep round trip.
      ["#weaveOffsetX", "#weaveOffsetY", "#weaveRotate", "#weaveRotateX", "#weaveRotateY"].forEach((selector) => {
        setControlValue(selector, 0);
      });
      ["#weaveScaleX", "#weaveScaleY", "#weaveScaleZ"].forEach((selector) => {
        setControlValue(selector, 1);
      });
      beginMetric();
      ["#weaveOffsetX", "#weaveOffsetY", "#weaveRotate", "#weaveRotateX", "#weaveRotateY", "#weaveScaleX", "#weaveScaleY", "#weaveScaleZ"].forEach((selector) => {
        $(selector).dispatchEvent(new Event("input", { bubbles: true }));
      });
    });
    $("#weaveProfile").addEventListener("change", () => {
      syncProfileFacts();
      rebuildNozzleOptions();
      beginMetric();
      if (!wallHasThePrinter()) scheduleMesh();
    });
  }

  function bindSliceControls() {
    $("#weaveNozzle").addEventListener("change", () => {
      releaseOldTopRule();
      beginMetric();
      applyNozzleFollows();
      weaveStateWriter?.schedule();
    });
    $("#weaveLayerHeight").addEventListener("input", () => {
      releaseOldTopRule();
      S.layerHeightFollows = false;
      syncFollowChips();
      if (S.firstLayerFollows) setControlValue("#weaveFirstLayer", numberValue("#weaveLayerHeight"));
      invalidateSlice();
    });
    $("#weaveLayerHeightFollow").addEventListener("click", (event) => {
      event.preventDefault();
      releaseOldTopRule();
      S.layerHeightFollows = true;
      beginMetric();
      applyNozzleFollows();
    });
    $("#weaveFirstLayer").addEventListener("input", () => {
      releaseOldTopRule();
      S.firstLayerFollows = false;
      invalidateSlice();
    });
    $("#weaveSampleSpacing").addEventListener("input", () => {
      releaseOldTopRule();
      S.sampleSpacingAuto = false;
      invalidateSlice();
    });
    // How the walls are read is part of the slice: the rings change, so the
    // slice is thrown away and rebuilt, exactly as for a new layer height.
    $("#weaveIgnoreHollows").addEventListener("change", () => {
      releaseOldTopRule();
      setHollows($("#weaveIgnoreHollows").checked ? "ignore" : "keep");
      invalidateSlice();
      // It lives with Interior, where nothing else waits for Slice form, so
      // a form that was already loaded slices again by itself.
      if (S.mesh) runSlice();
    });
    $("#weaveBeadWidth").addEventListener("input", () => {
      releaseOldTopRule();
      S.beadWidthFollows = false;
      if (S.wavelengthFollows) {
        setWeaveOneControl(
          "#weaveWavelength",
          derivedWavelength(numberValue("#weaveBeadWidth", selectedNozzle())),
        );
      }
      followExtraWavelengths(derivedWavelength(numberValue("#weaveBeadWidth", selectedNozzle())));
      syncFollowChips();
      invalidateSlice();
      scheduleBaseLine();
    });
    $("#weaveBeadWidthFollow").addEventListener("click", (event) => {
      event.preventDefault();
      releaseOldTopRule();
      S.beadWidthFollows = true;
      beginMetric();
      applyNozzleFollows();
    });
    $("#weaveWavelengthFollow").addEventListener("click", (event) => {
      event.preventDefault();
      setSelectedWavelengthFollows(true);
      beginMetric();
      // Auto on one weave re-derives that weave only (multi-weave plan §1).
      applyNozzleFollows(S.selectedWeave);
      weaveStateWriter?.schedule();
    });
    $("#weaveRangeEnabled").addEventListener("change", () => {
      S.rangeAutoIslandStop = false;
      // Off means the whole form, and it stays that way through every
      // re-slice; on is the artist's own range, which always wins.
      S.islandStopDeclined = !$("#weaveRangeEnabled").checked;
      const selected = rangePayload();
      if (selected && selected[0] > 1 && numberValue("#weaveBottomLayers", 0) > 0) {
        setControlValue("#weaveBottomLayers", 0);
      }
      beginMetric();
      syncRangeControls();
      scheduleModulation("settle");
    });
    ["#weaveRangeFrom", "#weaveRangeTo"].forEach((selector) => {
      $(selector).addEventListener("input", () => {
        S.rangeAutoIslandStop = false;
        const selected = rangePayload();
        if (selected && selected[0] > 1 && numberValue("#weaveBottomLayers", 0) > 0) {
          setControlValue("#weaveBottomLayers", 0);
          $("#weaveRestoreStatus").textContent = "Bottom layers were set to 0 because this range starts after source layer 1.";
        }
        beginMetric();
        syncControls();
        scheduleModulation("settle");
      });
    });
  }

  function bindPatternControls() {
    $$('[data-wave-action]').forEach((button) => button.addEventListener("click", () => {
      transformChosenWave(button.dataset.waveAction);
    }));
    $$('[data-wave-preset]').forEach((button) => button.addEventListener("click", () => {
      // Noise chooses the noise wave; on a weave that is already noise it
      // does nothing, so a stray click keeps the noise the potter liked. New
      // noise deals another (requested 2026-12-10).
      if (button.dataset.wavePreset === "noise") {
        if (S.wavePreset !== "noise") requestNoisePreset();
      } else { beginMetric(); setWavePreset(button.dataset.wavePreset); }
    }));
    $("#weaveNoiseRegenerate").addEventListener("click", requestNoisePreset);
    $$('[data-extrusion-preset]').forEach((button) => button.addEventListener("click", () => {
      beginMetric(); setExtrusionPreset(button.dataset.extrusionPreset);
    }));
    $$('[data-twist-preset]').forEach((button) => button.addEventListener("click", () => {
      touchWeave();
      setControlValue("#weaveTwist", button.dataset.twistPreset);
      beginMetric();
      syncControls();
      scheduleModulation("settle");
    }));

    [
      "#weaveAmplitude", "#weaveFollowLobes", "#weaveFollowCoves",
      "#weaveFlowLobes", "#weaveFlowCoves",
      "#weaveWaveRotate", "#weaveWaveSharp", "#weaveWaveLean", "#weaveStretchAmount",
      "#weaveStretchRepeats", "#weaveSwellAmount", "#weaveSwellRepeats",
      "#weaveTwirlAmount", "#weaveTwirlRepeats",
      "#weaveTwist", "#weaveTopFollowSlope",
    ].forEach((selector) => {
      $(selector).addEventListener("pointerdown", () => { weaveHistoryGestureActive = true; });
      $(selector).addEventListener("pointerup", () => {
        weaveHistoryGestureActive = false;
        scheduleReleaseSettle();
      });
      $(selector).addEventListener("pointercancel", () => {
        weaveHistoryGestureActive = false;
        scheduleReleaseSettle();
      });
      $(selector).addEventListener("input", () => {
        if (selector === "#weaveFlowLobes" || selector === "#weaveFlowCoves") {
          armAutomaticFlowColor();
        } else if (selector === "#weaveTopFollowSlope" && topFollowShapesFlow()) {
          armAutomaticFlowColor();
        }
        // The rim's reach covers the whole wall; the rest, Clay along the
        // wall included, belong to the weave on screen.
        touchPatternControl(selector); beginMetric(); syncControls(); scheduleModulation("drag");
        // The editor leans and sharpens with its sliders, before any answer.
        if (selector === "#weaveWaveLean" || selector === "#weaveWaveSharp") drawWaveEditor();
      });
      $(selector).addEventListener("change", () => {
        weaveHistoryGestureActive = false;
        if (selector === "#weaveFlowLobes" || selector === "#weaveFlowCoves") {
          armAutomaticFlowColor();
        } else if (selector === "#weaveTopFollowSlope" && topFollowShapesFlow()) {
          armAutomaticFlowColor();
        }
        beginMetric(); syncControls(); scheduleReleaseSettle();
      });
    });
    $("#weaveFlow").addEventListener("pointerdown", () => { weaveHistoryGestureActive = true; });
    $("#weaveFlow").addEventListener("pointerup", () => {
      weaveHistoryGestureActive = false;
      scheduleReleaseSettle();
    });
    $("#weaveFlow").addEventListener("pointercancel", () => {
      weaveHistoryGestureActive = false;
      scheduleReleaseSettle();
    });
    $("#weaveFlow").addEventListener("input", () => {
      beginMetric(); syncControls(); scheduleModulation("drag");
    });
    $("#weaveFlow").addEventListener("change", () => {
      weaveHistoryGestureActive = false;
      beginMetric(); syncControls(); scheduleReleaseSettle();
    });
    [
      "#weaveWavelength", "#weaveExtrusionPhase", "#weaveBottomLayers",
      "#weaveBottomOverlap", "#weavePinnedAngle",
    ].forEach((selector) => $(selector).addEventListener("input", () => {
      if (selector === "#weaveWavelength") setSelectedWavelengthFollows(false);
      if (selector === "#weaveExtrusionPhase" && !extrusionIsFlat()) {
        armAutomaticFlowColor();
      }
      // On a wall's rail the bottom is the wall's own: the pot's fitted
      // pattern stays as it is (requested 2026-12-08).
      if (!(insideOnWall() && INSIDE_BOXES.includes(selector))) touchPatternControl(selector);
      beginMetric(); syncControls(); scheduleModulation("settle");
    }));
    $("#weaveFollowTop").addEventListener("change", () => {
      // Z-blend (ride the wavy top) and a flat level rim are opposite top
      // finishes — turning one on turns the other off so the engine never has
      // to refuse the pair.
      if ($("#weaveFollowTop").checked) $("#weaveLevelRim").checked = false;
      armFlowColorForCurrentPattern();
      setActiveTexture(null); beginMetric(); syncAutomaticIslandRangeForPattern();
      syncControls(); scheduleModulation("settle");
    });
    $("#weaveLevelRim").addEventListener("change", () => {
      if ($("#weaveLevelRim").checked) $("#weaveFollowTop").checked = false;
      armFlowColorForCurrentPattern();
      setActiveTexture(null); beginMetric(); syncAutomaticIslandRangeForPattern();
      syncControls(); scheduleModulation("settle");
    });
    $("#weaveBottomAlternate").addEventListener("change", () => {
      if (!insideOnWall()) setActiveTexture(null);
      beginMetric(); syncControls(); scheduleModulation("settle");
    });
    // Printer side, like the start charge: the rings stay as they are and only
    // the final path is rebuilt.
    $("#weaveKeepFlowing").addEventListener("change", () => {
      beginMetric(); syncControls(); scheduleModulation("settle");
    });
    // The same again for how the print begins: the ring is laid round the
    // path as it stands, so only the final path is rebuilt.
    ["#weaveStartStyle", "#weaveLeadInLaps", "#weaveLeadInDistance"].forEach((selector) => {
      $(selector).addEventListener("change", () => {
        syncLeadInFields(); beginMetric(); syncControls(); scheduleModulation("settle");
      });
    });
    $("#weaveLayerSkipEnabled").addEventListener("change", () => {
      writeChosenWeaveSwitches();
      beginMetric(); syncControls(); scheduleModulation("settle");
    });
    // Stack pieces changes only the order the rings print in, so the slice
    // stays and only the final path is rebuilt.
    $("#weaveStackPieces").addEventListener("change", () => {
      beginMetric(); syncControls(); scheduleModulation("settle");
    });
    $("#weaveNozzleClearance").addEventListener("input", () => {
      beginMetric(); syncControls(); scheduleModulation("settle");
    });
    // A typed length outside the range is sent clamped (stackValues); once
    // the potter is done typing, the field shows the length the job uses.
    $("#weaveNozzleClearance").addEventListener("change", () => {
      const { sticksOut } = stackValues();
      if (numberValue("#weaveNozzleClearance") !== sticksOut) {
        setControlValue("#weaveNozzleClearance", sticksOut);
      }
    });
    [
      "#weaveLayerSkipStart",
      "#weaveLayerSkipOn",
      "#weaveLayerSkipOff",
      "#weaveLayerSkipEnd",
      "#weaveFadeIn",
      "#weaveFadeOut",
      "#weaveInfillSpacing",
      "#weaveInfillAngle",
      "#weaveInfillBaseLayers",
      "#weaveInfillCapLayers",
      "#weaveInfillRampLayers",
    ].forEach((selector) => {
      $(selector).addEventListener("input", () => {
        if (WEAVE_OWN_CONTROLS.includes(selector)) writeChosenWeaveSwitches();
        beginMetric(); syncControls(); scheduleModulation("settle");
      });
    });
    $("#weaveZBlend").addEventListener("change", () => {
      if (!insideOnWall()) {
        armFlowColorForCurrentPattern();
        setActiveTexture(null);
      }
      beginMetric(); handleZBlendChange();
    });
    // The interior rides on top of any wave, exactly as the layer rhythm does
    // — applyInteriorSettings writes it into both patternObject branches — so
    // choosing one never drops a fitted texture.
    [
      'input[name="weaveInterior"]',
      'input[name="weaveSolidPattern"]',
      'input[name="weaveInfillPattern"]',
    ].forEach((selector) => $$(selector).forEach((input) => {
      input.addEventListener("change", () => {
        // The one thing a filled interior cannot ride on top of is a texture
        // fitted WITH vase mode: syncControls is about to clear that switch,
        // so the lit chip would describe a job that is no longer being built.
        // Retire it by name, exactly as applyCapabilities does.
        if (
          S.texturePreset
          && $("#weaveZBlend").checked
          && interiorValues().interior !== "hollow"
          && !insideOnWall()
        ) {
          const label = S.textures.get(S.texturePreset)?.label || S.texturePreset;
          setActiveTexture(null);
          $("#weaveTextureHint").textContent = `${label} was adapted: it is fitted with vase mode, which a filled interior cannot climb, so the fitted preset is no longer active. Its wave is loaded, and it prints with layer seams.`;
        }
        beginMetric(); syncControls(); scheduleModulation("settle");
      });
    }));
    $$('input[name="weaveSeam"]').forEach((input) => input.addEventListener("change", () => {
      if (input.checked && input.value !== "chained") S.previousSeam = input.value;
      setActiveTexture(null);
      beginMetric(); syncControls(); scheduleModulation("settle");
    }));
    bindCurveEditor("#weaveWaveCanvas", "wave");
    bindCurveEditor("#weaveExtrusionCanvas", "extrusion");
    bindWeaveStrip();
    bindTileLay();
  }

  function bindActions() {
    $$('[data-clayline-mode]').forEach((button) => button.addEventListener("click", () => activateMode(button.dataset.claylineMode)));
    $("#weavePlacementButton").addEventListener("click", () => setPlacementView(!S.placing));
    $("#weaveSettleButton").addEventListener("click", () => {
      // The button is disabled once S.slice exists (syncSettleButton) —
      // the exact pass runs on its own from there. Slicing is the only
      // click this button ever carries.
      if (!S.slice) { beginMetric(); runSlice(); }
    });
    $("#weaveCheckButton").addEventListener("click", () => {
      if (S.checkProgress) stopCheck();
      else { beginMetric(); scheduleReleaseSettle({ commit: false }); }
    });
    $("#weaveRetryButton").addEventListener("click", () => {
      beginMetric();
      if (!S.mesh && S.file) uploadMesh();
      else if (!S.slice) runSlice();
      else runModulation("settle");
    });
    $("#weaveFlowColorButton").addEventListener("click", () => {
      if ($("#weaveFlowColorButton").disabled) return;
      S.flowColorUserOverride = !flowColorRequested();
      syncFlowControls();
      recolorWeaveTrace();
    });
    $("#weaveFitButton").addEventListener("click", () => {
      window.claylineViewport3d?.resetView();
    });
    $("#weaveDownloadButton").addEventListener("click", downloadGcode);
    $("#weaveGcodeButton").addEventListener("click", () => {
      if (GPANEL.open) closeGcodePanel();
      else openGcodePanel();
    });
    $("#weaveGcodeClose").addEventListener("click", closeGcodePanel);
    $("#weaveGcodeFold").addEventListener("click", () => {
      GPANEL.folded = !GPANEL.folded;
      syncGcodeFoldButton();
      renderGcodeWindow();
    });
    $("#weaveGcodeScroll").addEventListener("scroll", () => renderGcodeWindow());
    $("#weaveGcodeLines").addEventListener("click", (event) => {
      const row = event.target.closest?.(".gcode-line");
      if (!row) return;
      const move = gcodeLineToMove(Number(row.dataset.line));
      if (move !== null) window.claylineScrubber?.locate?.(move);
    });
    $("#weavePatternSave").addEventListener("click", savePattern);
    // The packaged app's native picker filters by this one-shot marker — the
    // Swift delegate reads and clears it before presenting the panel, so
    // pattern files and print files are selectable there; the input's accept
    // list does the same job in an ordinary browser. Without it Load pattern
    // opened the Model box's panel, where a saved pattern was greyed out
    // (Pete, 2026-10-19: "yeah fix it").
    $("#weavePatternLoad").addEventListener("click", () => {
      document.body.dataset.claylineFileRequest = "pattern";
      $("#weavePatternFile").click();
    });
    $("#weavePatternFile").addEventListener("change", (event) => loadPatternFile(event.target.files?.[0]));
    $("#weaveRestoreButton").addEventListener("click", () => {
      document.body.dataset.claylineFileRequest = "gcode";
      $("#weaveRestoreFile").click();
    });
    $("#weaveRestoreFile").addEventListener("change", (event) => restoreFromGcode(event.target.files?.[0]));
    $("#weavePatternExpand").addEventListener("click", openPatternOverlay);
    $("#weavePatternOverlayClose").addEventListener("click", closePatternOverlay);
    $("#weavePatternOverlay").addEventListener("click", (event) => {
      if (event.target === event.currentTarget) closePatternOverlay();
    });
    window.addEventListener("resize", () => {
      if (!$("#weavePatternOverlay").hidden) drawExpandedPattern();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !$("#weavePatternOverlay").hidden) closePatternOverlay();
    });
    $("#weaveResetButton").addEventListener("click", () => {
      // Reset is one step like any other: Undo brings every setting back. An
      // edit still waiting to be recorded is its own step first.
      bumpFormGeneration();
      commitPendingWeaveEdit();
      // A wall tile held here goes back to its wall's Weaves and Images, and
      // the rest of the wall stays as it is (tileBackToItsWall).
      const held = heldTile();
      const wallNow = held ? wallAgain(patternObject(), JSON.parse(held.wall)) : null;
      weaveStateWriter?.suspend(() => {
        S.pendingRange = null;
        S.rangeTotal = null;
        S.islandEmergence = null;
        S.rangeAutoIslandStop = false;
        S.islandStopDeclined = false;
        S.topLayer = "nearest";
        setHollows("keep");
        S.restoreAwaitingMesh = false;
        S.restoreAwaitingModel = null;
        S.settledNoRibs = false;
        S.crownFinish = null;
        S.flowColorAutoArmed = false;
        S.flowColorUserOverride = null;
        S.supports = supportSettings();
        S.supportedRestore = null;
        S.supportPlacementId = "";
        S.supportPickMessage = "";
        // Reset is every setting back to its start, the pot's own included:
        // nothing held aside comes back over it (requested 2026-12-08).
        S.potInside = null;
        if (!insideOnWall()) S.insideOwner = modelIsWallTile() ? "tile" : "pot";
        syncSupportSettings({ force: true });
        $("#weaveRangeEnabled").checked = false;
        $("#weaveRangeEnabled").disabled = true;
        if (S.defaults) applyWeaveDefaults(S.defaults);
        if (held) tileBackToItsWall(held, wallNow);
      });
      weaveStateWriter?.clear();
      commitWeaveStep();
      if (held) syncTileLay();
      syncWeaveEmptyState();
      window.claylineHistoryControls?.sync();
      if (S.file) { beginMetric(); uploadMesh(); }
      else { invalidateExact("Weave settings reset."); drawAllEditors(); }
    });
  }

  /* ---------- project files ----------------------------------------------
   *
   * One file holds a whole form: the mesh exactly as it was loaded and every
   * Weave setting, so an artist can pick the work up again later.  Saving
   * writes it; opening brings all of it back as ONE undo step, and a form that
   * was sliced when it was saved slices itself again, so the preview needs no
   * second click.
   *
   * The codec (project-file.js) owns the container and the three refusals, and
   * app.js owns the one funnel every project file comes through, whichever
   * rail saved it.  This file owns only the Weave side: which snapshot goes
   * in, where the mesh comes from and goes back to, and what the artist reads.
   */

  const PROJECT_SUFFIX = ".clayline";
  const MESH_SUFFIXES = /\.(stl|obj|ply|3mf)$/i;
  const WEAVE_PROJECT_SAVE_TIP =
    "Save the mesh and every setting as one project file you can open later.";
  const WEAVE_PROJECT_SAVE_DISABLED_TIP = "Load a mesh first";

  function projectCodec() {
    return window.ClaylineProjectFile || null;
  }

  // True inside the packaged Mac app, where a save goes through the native
  // panel and the shell says what the artist chose.  A plain browser just
  // downloads, and the page must never claim a save it cannot see.
  function nativeShell() {
    return Boolean(window.webkit && window.webkit.messageHandlers);
  }

  function setWeaveProjectStatus(message) {
    const line = $("#weaveProjectStatus");
    if (!line) return;
    line.textContent = message || "";
    line.hidden = !message;
  }

  function syncWeaveProjectControls() {
    syncShapeMaker();
    const remove = $("#weaveRemoveModel");
    if (remove) remove.hidden = !S.file;
    syncLayFlatButton();
    const save = $("#weaveSaveProjectButton");
    if (!save) return;
    // A disabled button gets no tooltip in a browser, so the reason replaces
    // the sentence it shipped with rather than hiding behind it.
    const ready = Boolean(S.file) && Boolean(projectCodec());
    save.disabled = !ready;
    save.title = ready ? WEAVE_PROJECT_SAVE_TIP : WEAVE_PROJECT_SAVE_DISABLED_TIP;
  }

  function weaveProjectStem(value) {
    const leaf = String(value || "").replaceAll("\\", "/").split("/").pop().trim();
    return leaf
      .replace(/\.(clayline|stl|obj|ply|3mf|gcode)$/i, "")
      .replace(/[^A-Za-z0-9._-]+/g, "-")
      .replace(/^[-._]+|[-._]+$/g, "")
      .slice(0, 80);
  }

  // The name the artist actually chose, as they wrote it: the status line and
  // the next save's suggestion have to name the file that is on disk. The
  // stem above stays for the one place a browser needs plain ASCII.
  function weaveProjectDisplayName(value) {
    const leaf = String(value || "").replaceAll("\\", "/").split("/").pop().trim();
    return leaf
      .replace(/\.clayline$/i, "")
      .replace(/[\u0000-\u001f\u007f]+/g, " ")
      .trim()
      .slice(0, 80);
  }

  function suggestedWeaveProjectName() {
    return S.projectName || weaveProjectStem(S.file?.name) || "form";
  }

  function projectRevision() {
    if (!S.file) return null;
    // Read the form's surface and Inside even while the wall owns the panels.
    const snapshot = asTheWall(historyWeaveSnapshot());
    const slice = withParkedRange(snapshot.slice);
    // A freshly calculated layer count or suggested stop is not an edit.
    // A range chosen by the artist and a declined stop both are.
    const selection = slice.range_enabled && !slice.range_auto_island_stop
      ? [slice.range_from, slice.range_to] : null;
    for (const key of SLICE_BOOKKEEPING_KEYS) delete slice[key];
    return { model: S.modelToken, ...snapshot, slice, selection };
  }

  // While a job is waiting for its slice the disabled range checkbox does
  // not describe the selection that will be printed.
  function weaveJobSettings() {
    const settings = weaveSettingsSnapshot();
    settings.slice = withParkedRange(settings.slice);
    return settings;
  }

  // Capture the source and its settings in the same turn, whether making a
  // separate copy or saving the open job through the studio's save panel.
  function writeWeaveProject(codec) {
    return codec.write({
      mode: "weave",
      // A wall tile's own Weaves and Images stay the tile's: the project
      // holds the wall's (requested 2026-12-09).
      settings: asTheWall(weaveJobSettings()),
      state: { sliced: Boolean(S.slice) },
      sources: [{ name: S.file.name, bytes: S.file }],
      savedWith: window.claylineProjectFiles?.appVersion(),
    });
  }

  async function saveWeaveProject() {
    const codec = projectCodec();
    if (!codec || !S.file) return false;
    if (window.claylineProjectFiles?.beginSave?.("weave") === false) return false;
    let blob = null;
    try {
      blob = await writeWeaveProject(codec);
    } catch (_error) {
      window.claylineProjectFiles?.finishSave?.(false);
      setWeaveProjectStatus("Clayline couldn't make a project file from this form.");
      return false;
    }
    const filename = `${suggestedWeaveProjectName()}${PROJECT_SUFFIX}`;
    // The panel and the status line say the artist's own name; only the
    // download attribute needs the plain-ASCII one.
    const downloadName = `${weaveProjectStem(filename) || "form"}${PROJECT_SUFFIX}`;
    // In the app the shell answers through projectSaveResult; in a browser the
    // download IS the answer, and there is nothing further to wait for.
    if (nativeShell()) {
      setWeaveProjectStatus("Saving project…");
    } else {
      S.projectName = weaveProjectDisplayName(downloadName);
      setWeaveProjectStatus("Project file downloaded");
    }
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = downloadName;
    link.click();
    if (!nativeShell()) window.claylineProjectFiles?.finishSave?.(true);
    window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
    return true;
  }

  // The shell's answer to a save.  A cancelled panel is not a failure and says
  // nothing; only a real refusal is reported.
  function weaveProjectSaveResult(payload) {
    if (!payload || typeof payload !== "object") return;
    if (payload.ok) {
      // The shell reports the file it wrote, so this is the name on disk.
      const name = weaveProjectDisplayName(payload.name);
      if (name) S.projectName = name;
      setWeaveProjectStatus(`Project saved · ${name || suggestedWeaveProjectName()}${PROJECT_SUFFIX}`);
      return;
    }
    setWeaveProjectStatus(payload.reason ? `That project could not be saved: ${payload.reason}.` : "");
  }

  // app.js has already read the file and knows it was saved in Weave; this is
  // the Weave half of one open.  Returning false means nothing here was
  // touched and the caller still owes the artist the refusal.
  async function openWeaveProject(project, name) {
    const source = project?.sources?.[0];
    if (
      !source
      || !MESH_SUFFIXES.test(source.name)
      || !validWeaveSettings(project.settings)
    ) return false;

    activateMode("weave");
    setWeaveProjectStatus("");
    // A form still being made from a print file gives way to the project, and
    // a form made from one no longer offers its model: the project is the job.
    bumpFormGeneration();
    S.fromPrint.clear();
    // An edit still waiting to be recorded is its own step before the open.
    commitPendingWeaveEdit();
    // A wall tile's own Weaves and Images go back to it before the project's
    // model lands, as before any other model (requested 2026-12-09).
    giveTileBack();
    S.file = new File([source.bytes], source.name, { type: "application/octet-stream" });
    adoptWeaveModel(S.file);
    // A project opened over a wall tile is not a wall tile: the line about
    // the tile goes (requested 2026-12-08).
    syncWallTileBanner();
    // The project brings its own model and its own job, so a print file still
    // waiting for its model is not waiting any more.
    S.restoreAwaitingMesh = false;
    S.restoreAwaitingModel = null;
    // A form made from a print is at the size it printed, which no inch can
    // explain; it is known again by its name.
    S.inchesBannerEvaluated = formFromPrintOnTable();
    $("#weaveInchesBanner").hidden = true;
    syncWeaveEmptyState();
    syncFormFromPrint();
    // One undo step: the writer is held while the whole project lands, and
    // flushed once at the very end (below), after the re-slice has put the
    // print range back — so the single history entry is the whole open. Until
    // then the step on top of history is the one before the open, and the
    // slice must not write its range into it.
    S.holdBookkeeping = true;
    weaveStateWriter?.suspend(() => {
      // A saved project carries no sliced layer count, so the settings land
      // against a clean form and the saved print range goes to S.pendingRange,
      // to wait for the slice that knows how many layers there are.
      S.slice = null;
      S.rangeTotal = null;
      applyWeaveSettings(project.settings, { settle: false });
    });
    S.projectName = weaveProjectDisplayName(name) || null;
    // The artist can already edit these controls while the mesh is loading.
    window.claylineProjectFiles?.markOpened?.("weave");
    setWeaveProjectStatus(`Project opened · ${name}`);
    syncWeaveProjectControls();
    beginMetric();
    try {
      await uploadMesh();
      // A form saved mid-job comes back sliced; the range restores itself when
      // the slice reports its layer count.
      if (project.state.sliced && S.mesh) await runSlice();
    } finally {
      S.holdBookkeeping = false;
    }
    // The one entry, made once the slice has put the print range back.
    weaveStateWriter?.flush();
    keepRecentWeaveModels();
    return true;
  }

  function bindHistoryFieldCommits() {
    $$("#weaveWorkspace input[type='number'], #weaveWorkspace input[type='text']")
      .forEach((control) => {
        control.addEventListener("focus", () => { weaveHistoryGestureActive = true; });
        // Typing again after Enter is a new edit of the same field: it waits
        // for its own commit instead of being recorded keystroke by keystroke.
        control.addEventListener("input", (event) => {
          if (event.isTrusted && document.activeElement === control) weaveHistoryGestureActive = true;
        });
        const commit = () => {
          if (!weaveHistoryGestureActive) return;
          weaveHistoryGestureActive = false;
          weaveStateWriter?.flush();
        };
        control.addEventListener("change", commit);
        control.addEventListener("blur", commit);
      });
  }

  // Every potter change is one step from the moment it is made. A control's
  // change and a button press are commit points: once their own handlers have
  // run, whatever they changed is recorded, so two quick changes are never
  // folded into one. A held gesture (a slider, a curve point, a field being
  // typed in) keeps its own commit and is left alone here.
  function bindHistoryCommitPoints() {
    const workspace = $("#weaveWorkspace");
    if (!workspace) return;
    const commitSoon = () => queueMicrotask(commitPendingWeaveEdit);
    workspace.addEventListener("change", commitSoon);
    workspace.addEventListener("click", (event) => {
      if (event.target instanceof Element && event.target.closest("button")) commitSoon();
    });
    // A press on the 3D view leaves any field: a typed number is committed
    // as its own step before the model moves, and a field that kept focus no
    // longer holds every later move out of history.
    $("#weaveToolpathHost")?.addEventListener("pointerdown", () => {
      window.claylineHistoryControls?.commitField?.();
      commitWeaveStep();
    }, true);
  }

  // Images keep their own settings alongside the weave controls. The same
  // pattern object feeds previews, final paths, Undo, projects and pattern files.
  let imagePreviewSequence = 0;
  let imagePreviewBitmap = null;
  let imageCurvePoint = null;
  // Images stretched over a Tessellations wall by Fit to wall. They follow the
  // wall when its size changes until the potter sizes, turns, leans or moves
  // them by hand (requested 2026-12-06). Kept here, never on the Image itself:
  // the engine turns away any setting it does not know.
  const fittedImages = new WeakSet();
  // Each uploaded picture's size in pixels, by a short name for its bytes
  // (imagePictureKey), so it survives Undo, Redo and a project opened again
  // without holding the picture itself; null where this page could not read
  // it. A catalogue picture's size comes with the catalogue. Never put on the
  // Image: the engine turns away any setting it does not know.
  const imagePictureSizes = new Map();
  const IMAGE_PICTURE_SIZES_KEPT = 24;
  // Where a Scale drag started: the Image and its width and height then.
  let imageScaleFrom = null;
  // Keys that size, turn, lean or move an Image: editing one by hand ends Fit to wall.
  const IMAGE_FIT_KEYS = new Set([
    "width_mm", "height_mm", "keep_proportions", "placement", "rotation_deg", "skew_deg",
    "offset_around_deg", "offset_height_mm",
  ]);
  // image_relief.py's MAX_SKEW_DEG.
  const IMAGE_MAX_SKEW_DEG = 60;

  function chosenImage() {
    return S.images[S.selectedImage] || null;
  }

  // Keep image proportions is the Image's own keep_proportions, left out
  // while off, as the engine writes it (requested 2026-12-06).
  function imageKeepsProportions(image) {
    return image?.keep_proportions === true;
  }

  // A short name for an uploaded picture's bytes: their length and a hash of
  // the start, where a picture file says its size, and of characters spread
  // through the rest. A few thousand steps, however big.
  function imagePictureKey(data) {
    const step = Math.max(1, Math.floor(data.length / 8192));
    let hash = 2166136261;
    const mix = (index) => { hash = Math.imul(hash ^ data.charCodeAt(index), 16777619); };
    const head = Math.min(data.length, 512);
    for (let index = 0; index < head; index += 1) mix(index);
    for (let index = head; index < data.length; index += step) mix(index);
    return `${data.length}:${hash >>> 0}`;
  }

  // The picture's size in pixels, {width, height}, or null while unknown. An
  // uploaded picture not met yet is read here once, for its size only.
  function imagePictureSize(image) {
    if (!image) return null;
    if (image.data_base64) {
      const key = imagePictureKey(image.data_base64);
      if (!imagePictureSizes.has(key)) probeImagePicture(image.data_base64, key);
      return imagePictureSizes.get(key) || null;
    }
    const entry = S.imageCatalogue.find((item) => item.id === image.source_id);
    const width = Number(entry?.width);
    const height = Number(entry?.height);
    return width > 0 && height > 0 ? { width, height } : null;
  }

  // Newest last; the oldest go once there are more than a few.
  function keepImagePictureSize(key, size) {
    imagePictureSizes.delete(key);
    imagePictureSizes.set(key, size);
    while (imagePictureSizes.size > IMAGE_PICTURE_SIZES_KEPT) {
      imagePictureSizes.delete(imagePictureSizes.keys().next().value);
    }
  }

  // An upload's answer says how many pixels its picture has.
  function rememberImagePicture(data, info) {
    const width = Number(info?.width);
    const height = Number(info?.height);
    if (data && width > 0 && height > 0) keepImagePictureSize(imagePictureKey(data), { width, height });
  }

  // Asks the browser for an uploaded picture's size. A picture it cannot
  // show (a Photoshop file, say) stays unknown, and its Height box blank.
  function probeImagePicture(data, key) {
    keepImagePictureSize(key, null);
    const done = (width, height) => {
      if (width > 0 && height > 0 && imagePictureSizes.get(key) === null) {
        keepImagePictureSize(key, { width, height });
      }
      const image = chosenImage();
      if (image?.data_base64 && imagePictureKey(image.data_base64) === key) renderImageLabels();
    };
    try {
      const picture = new Image();
      picture.onload = () => done(Number(picture.naturalWidth), Number(picture.naturalHeight));
      picture.onerror = () => done(0, 0);
      picture.src = data.startsWith("data:") ? data : `data:image/png;base64,${data}`;
    } catch (_error) {
      // Unknown it stays.
    }
  }

  // How tall a single Image keeping its picture's proportions is laid, in
  // mm, as the engine lays it: its Width times the picture's height over its
  // width. Null when it is not such an Image or the picture's size is unknown.
  function imageLaidHeight(image) {
    if (image?.placement !== "once" || !imageKeepsProportions(image)) return null;
    const size = imagePictureSize(image);
    const width = Number(image.width_mm);
    return size && width > 0 ? width * size.height / size.width : null;
  }

  // Writes that height into the Image's Height, so the number saved is the
  // one laid and unticking the box changes nothing on the pot. Only called
  // where the potter changed something; false when there is nothing to write.
  function followPictureHeight(image) {
    const height = imageLaidHeight(image);
    if (!height) return false;
    image.height_mm = Math.max(0.1, height);
    return true;
  }

  // On a wall, choosing a picture also puts the wall's Weaves and Images on
  // (requested 2026-12-06). Called after the Image is changed and before
  // imageChanged(), so the wall that hears of the change already has them on.
  function tellWallImageChosen() {
    if (S.activeMode === "tessellations") window.claylineTessellations?.imageChosen?.();
  }

  // Stretches an Image over a wall of this many printed millimetres, centred
  // and upright. True when anything changed.
  function applyWallFit(image, widthMm, heightMm) {
    const wanted = {
      placement: "once", width_mm: widthMm, height_mm: heightMm,
      offset_around_deg: 0, offset_height_mm: 0, rotation_deg: 0,
    };
    // It is stretched on purpose, so it no longer keeps the picture's
    // proportions: off is left out, as the engine writes it.
    let changed = "skew_deg" in image || "keep_proportions" in image;
    delete image.skew_deg;
    delete image.keep_proportions;
    Object.entries(wanted).forEach(([key, value]) => {
      if (image[key] !== value) {
        image[key] = value;
        changed = true;
      }
    });
    return changed;
  }

  // Fit to wall: one Image placed once over the whole wall, its proportions
  // let go, one step to undo.
  function fitImageToWall(index, widthMm, heightMm) {
    const image = S.images[index];
    const width = Number(widthMm);
    const height = Number(heightMm);
    if (!image || !(width > 0 && height > 0)) return false;
    applyWallFit(image, width, height);
    fittedImages.add(image);
    syncImages();
    imageChanged();
    commitWeaveStep();
    return true;
  }

  // The wall changed size: every Image still fitted to it is fitted again.
  // This follows the wall's own change, so it is written into the step the
  // potter is on and never makes one of its own.
  function refitWallImages(widthMm, heightMm) {
    const width = Number(widthMm);
    const height = Number(heightMm);
    if (!(width > 0 && height > 0)) return false;
    const fitted = S.images.filter((image) => fittedImages.has(image));
    if (!fitted.length) return false;
    let changed = false;
    amendStudioChange(() => {
      fitted.forEach((image) => {
        if (applyWallFit(image, width, height)) changed = true;
      });
      // Inside the amend, so whatever imageChanged() sets by itself goes
      // into the same step and the writer it schedules finds nothing new.
      if (!changed) return;
      syncImages();
      imageChanged();
    });
    return changed;
  }

  function newImage(source = S.imageCatalogue[0]) {
    return {
      source_id: source?.id || null,
      data_base64: null,
      name: source?.name || "Image",
      enabled: true,
      placement: "repeat",
      repeat_size_mode: "proportional",
      pattern_size_mm: 40,
      repeats: 8,
      width_mm: 40,
      height_mm: 40,
      // Placed once, a new Image keeps its picture's proportions
      // (requested 2026-12-06).
      keep_proportions: true,
      rotation_deg: 0,
      offset_around_deg: 0,
      offset_height_mm: 0,
      flip_x: false,
      flip_y: false,
      invert: false,
      blend_edges: false,
      amplitude: Number(S.defaults?.new_weave?.amplitude ?? 1),
      feather_mm: 0,
      follow_lobes: 1,
      follow_coves: 1,
      flow_lobes: 1,
      flow_coves: 1,
      extrusion: [{ u: 0, value: 1 }, { u: 0.5, value: 1 }],
      extrusion_phase_offset: 0,
      layer_skip_enabled: false,
      layer_skip_start: 0,
      layer_skip_on: 2,
      layer_skip_off: 2,
      layer_skip_end: 0,
      fade_in_layers: 0,
      fade_out_layers: 0,
    };
  }

  let imageCatalogueRequest = null;
  let imageGalleryCatalogueKey = null;
  let imageGalleryObserver = null;
  let imageGalleryReturnFocus = null;
  let imageGalleryAdding = false;
  let imageGalleryWantsSelectionFocus = false;
  let imageGalleryFilter = "all";
  const imageSourceVersions = new WeakMap();

  function nextImageSourceVersion(image) {
    const version = (imageSourceVersions.get(image) || 0) + 1;
    imageSourceVersions.set(image, version);
    return version;
  }

  async function loadImageCatalogue({ retry = false } = {}) {
    if (imageCatalogueRequest) return imageCatalogueRequest;
    if (S.imageCatalogueStatus === "ready" && !retry) return true;
    S.imageCatalogueStatus = "loading";
    renderImageGallery();
    imageCatalogueRequest = (async () => {
      try {
        const result = await jsonResponse(await fetch(API.imageCatalogue));
        S.imageCatalogue = Array.isArray(result.images) ? result.images : [];
        S.imageCatalogueStatus = "ready";
        return true;
      } catch (_error) {
        S.imageCatalogueStatus = "error";
        return false;
      } finally {
        syncImageSourceSummary();
        // A catalogue picture's size arrives with it, for a Height that follows it.
        renderImageLabels();
        renderImageGallery();
        imageCatalogueRequest = null;
      }
    })();
    return imageCatalogueRequest;
  }

  function syncImageSourceSummary() {
    const image = chosenImage();
    const source = S.imageCatalogue.find((entry) => entry.id === image?.source_id);
    $("#weaveImageSourceName").textContent = image?.data_base64
      ? (image.name || "Uploaded image")
      : (source?.name || (image?.source_id ? image.name : "Choose an image"));
    $("#weaveImageSourceKind").textContent = image?.data_base64
      ? "Uploaded artwork"
      : (image?.source_id ? "Catalogue depth map" : "Catalogue or uploaded artwork");
    $("#weaveImageBrowse").disabled = !image;
    drawImageSourceThumbnail();
    syncImageGallerySelection();
  }

  function drawImageSourceThumbnail() {
    const canvas = $("#weaveImageCurrentThumbnail");
    if (!canvas) return;
    const context = canvas.getContext("2d");
    context.fillStyle = "#808080";
    context.fillRect(0, 0, canvas.width, canvas.height);
    if (imagePreviewBitmap && chosenImage()) context.drawImage(imagePreviewBitmap, 0, 0, canvas.width, canvas.height);
  }

  function imageGalleryIsOpen() {
    return !$("#weaveImageGalleryOverlay").hidden;
  }

  function galleryVisibleCards() {
    return $$("[data-image-source-id]", $("#weaveImageGalleryGrid")).filter((button) => !button.hidden);
  }

  function syncImageGallerySelection() {
    const sourceId = imageGalleryAdding ? null : chosenImage()?.source_id;
    $$("[data-image-source-id]", $("#weaveImageGalleryGrid")).forEach((button) => {
      const selected = button.dataset.imageSourceId === sourceId;
      button.classList.toggle("is-selected", selected);
      button.setAttribute("aria-pressed", String(selected));
    });
  }

  function observeImageGalleryThumbnails() {
    imageGalleryObserver?.disconnect();
    imageGalleryObserver = null;
    if (!imageGalleryIsOpen()) return;
    const pending = $$("img[data-preview-src]", $("#weaveImageGalleryGrid"))
      .filter((thumbnail) => !thumbnail.getAttribute("src") && !thumbnail.closest("[hidden]"));
    const load = (thumbnail) => { thumbnail.src = thumbnail.dataset.previewSrc; };
    if (typeof window.IntersectionObserver !== "function") {
      // Browser-native lazy loading still bounds old engines that lack the observer.
      pending.forEach(load);
      return;
    }
    imageGalleryObserver = new window.IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting || !imageGalleryIsOpen()) return;
        load(entry.target);
        imageGalleryObserver?.unobserve(entry.target);
      });
    }, { root: $("#weaveImageGalleryScroll"), rootMargin: "180px" });
    pending.forEach((thumbnail) => imageGalleryObserver.observe(thumbnail));
  }

  function makeImageGalleryCard(entry) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "image-gallery-card";
    button.dataset.imageSourceId = entry.id;
    button.setAttribute("aria-label", entry.name);
    button.title = entry.name;
    const frame = document.createElement("span");
    frame.className = "image-gallery-thumb is-loading";
    const thumbnail = document.createElement("img");
    thumbnail.alt = "";
    thumbnail.width = 256;
    thumbnail.height = 256;
    thumbnail.loading = "lazy";
    thumbnail.decoding = "async";
    thumbnail.dataset.previewSrc = entry.preview_url;
    const missing = document.createElement("span");
    missing.className = "image-gallery-missing";
    missing.textContent = "Preview unavailable";
    missing.hidden = true;
    thumbnail.addEventListener("load", () => frame.classList.remove("is-loading"));
    thumbnail.addEventListener("error", () => {
      frame.classList.remove("is-loading");
      missing.hidden = false;
    });
    frame.append(thumbnail, missing);
    const caption = document.createElement("span");
    caption.className = "image-gallery-title";
    const parts = /^(\d+)\s+(.+)$/.exec(entry.name);
    if (parts) {
      const number = document.createElement("span");
      number.className = "image-gallery-number";
      number.textContent = parts[1];
      const name = document.createElement("span");
      name.textContent = parts[2];
      caption.append(number, name);
    } else caption.textContent = entry.name;
    button.append(frame, caption);
    button.addEventListener("click", () => chooseCatalogueImage(entry.id));
    return button;
  }

  function renderImageGallery() {
    if (!imageGalleryIsOpen()) return;
    const grid = $("#weaveImageGalleryGrid");
    const empty = $("#weaveImageGalleryEmpty");
    const emptyText = $("#weaveImageGalleryEmptyText");
    const status = $("#weaveImageGalleryStatus");
    const clear = $("#weaveImageGalleryClear");
    const retry = $("#weaveImageGalleryRetry");
    const state = S.imageCatalogueStatus;
    empty.hidden = true;
    clear.hidden = true;
    retry.hidden = true;
    grid.hidden = false;
    $("#weaveImageGalleryScroll").setAttribute("aria-busy", String(state === "loading"));
    if (state === "loading" || state === "idle") {
      status.textContent = "Loading images…";
      if (!grid.children.length) {
        for (let index = 0; index < 12; index += 1) {
          const skeleton = document.createElement("div");
          skeleton.className = "image-gallery-skeleton";
          skeleton.setAttribute("aria-hidden", "true");
          skeleton.append(document.createElement("span"));
          grid.append(skeleton);
        }
      }
      return;
    }
    if (state === "error") {
      grid.hidden = true;
      empty.hidden = false;
      emptyText.textContent = "The image catalogue could not be loaded. Try again, or close this window and upload an image.";
      retry.hidden = false;
      status.textContent = "Catalogue unavailable";
      return;
    }
    const key = JSON.stringify(S.imageCatalogue.map((entry) => [entry.id, entry.name, entry.preview_url]));
    if (imageGalleryCatalogueKey !== key) {
      imageGalleryObserver?.disconnect();
      grid.replaceChildren(...S.imageCatalogue.map(makeImageGalleryCard));
      imageGalleryCatalogueKey = key;
    }
    const query = $("#weaveImageGallerySearch").value.trim().toLowerCase();
    $$("[data-image-gallery-filter]").forEach((button) => {
      const active = button.dataset.imageGalleryFilter === imageGalleryFilter;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", String(active));
    });
    $$("[data-image-source-id]", grid).forEach((button) => {
      const entry = S.imageCatalogue.find((image) => image.id === button.dataset.imageSourceId);
      const number = Number.parseInt(entry.id, 10);
      const familyMatches = imageGalleryFilter === "all" || (number >= 61 && number <= 80);
      button.hidden = !familyMatches || !`${entry.name} ${entry.id}`.toLowerCase().includes(query);
    });
    const visible = galleryVisibleCards();
    syncImageGallerySelection();
    if (!visible.length) {
      empty.hidden = false;
      emptyText.textContent = S.imageCatalogue.length
        ? "No images match. Try another name or number, or show the full catalogue."
        : "There are no catalogue images available. Close this window to upload your own artwork.";
      clear.hidden = !S.imageCatalogue.length;
    }
    status.textContent = `${visible.length} of ${S.imageCatalogue.length} images${imageGalleryFilter === "paisley" ? " · Paisleys" : ""}`;
    if (imageGalleryWantsSelectionFocus) {
      const selected = !imageGalleryAdding && visible.find((button) => button.dataset.imageSourceId === chosenImage()?.source_id);
      const target = selected || visible[0] || $("#weaveImageGallerySearch");
      target.focus({ preventScroll: true });
      if (target !== $("#weaveImageGallerySearch")) target.scrollIntoView?.({ block: "nearest" });
      imageGalleryWantsSelectionFocus = false;
    }
    observeImageGalleryThumbnails();
  }

  function openImageGallery({ search = false, query = "", add = false, opener = null } = {}) {
    if (imageGalleryIsOpen() || (add ? S.images.length >= 3 : !chosenImage())) return;
    commitPendingWeaveEdit();
    imageGalleryAdding = add;
    imageGalleryReturnFocus = opener || $("#weaveImageBrowse");
    $("#weaveImageGalleryTitle").textContent = add ? "Add an image" : "Choose an image";
    imageGalleryFilter = "all";
    $("#weaveImageGallerySearch").value = query;
    imageGalleryWantsSelectionFocus = !search;
    const overlay = $("#weaveImageGalleryOverlay");
    overlay.hidden = false;
    if (typeof overlay.showModal === "function") overlay.showModal();
    else overlay.setAttribute("open", "");
    renderImageGallery();
    if (search) $("#weaveImageGallerySearch").focus();
    else if (S.imageCatalogueStatus !== "ready") $("#weaveImageGalleryDialog").focus();
    if (S.imageCatalogueStatus === "error" || S.imageCatalogueStatus === "idle") loadImageCatalogue({ retry: true });
  }

  function closeImageGallery() {
    if (!imageGalleryIsOpen()) return;
    const overlay = $("#weaveImageGalleryOverlay");
    imageGalleryObserver?.disconnect();
    imageGalleryObserver = null;
    if (typeof overlay.close === "function" && overlay.open) overlay.close();
    else overlay.removeAttribute("open");
    overlay.hidden = true;
    imageGalleryWantsSelectionFocus = false;
    imageGalleryAdding = false;
    imageGalleryReturnFocus?.focus();
    imageGalleryReturnFocus = null;
  }

  function chooseCatalogueImage(sourceId, add = imageGalleryAdding) {
    const image = chosenImage();
    const source = S.imageCatalogue.find((entry) => entry.id === sourceId);
    if (!source) return;
    if (add) {
      if (S.images.length >= 3) return;
      addCatalogueImage(source);
      closeImageGallery();
      return;
    }
    if (!image) return;
    nextImageSourceVersion(image);
    // Choosing a picture puts its Image on (requested 2026-12-06), so picking
    // the same picture again on an Image that is off is still a change.
    const unchanged = image.source_id === source.id && !image.data_base64
      && image.name === source.name && image.blend_edges === false
      && image.enabled !== false;
    if (!unchanged) {
      image.source_id = source.id;
      image.data_base64 = null;
      image.name = source.name;
      image.blend_edges = false;
      image.enabled = true;
      // Placed once and keeping proportions, it takes the new picture's shape.
      followPictureHeight(image);
      tellWallImageChosen();
      syncImages();
      refreshImagePreview();
      imageChanged();
    } else {
      tellWallImageChosen();
      renderImageLabels();
    }
    closeImageGallery();
    if (!unchanged) commitWeaveStep();
  }

  function bindImageGallery() {
    $("#weaveImageBrowse").addEventListener("click", () => openImageGallery());
    $("#weaveImageBrowse").addEventListener("keydown", (event) => {
      if (event.key === "/") {
        event.preventDefault();
        openImageGallery({ search: true });
      }
    });
    $("#weaveImageGalleryClose").addEventListener("click", closeImageGallery);
    const overlay = $("#weaveImageGalleryOverlay");
    overlay.addEventListener("cancel", (event) => { event.preventDefault(); closeImageGallery(); });
    overlay.addEventListener("click", (event) => {
      if (event.target === overlay) closeImageGallery();
    });
    overlay.addEventListener("keydown", (event) => {
      // Keep the studio's global shortcuts out of the modal and its search field.
      event.stopPropagation();
      if (event.key === "Escape") { event.preventDefault(); closeImageGallery(); return; }
      if ((event.key === "/" && event.target !== $("#weaveImageGallerySearch"))
        || ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "f")) {
        event.preventDefault();
        imageGalleryWantsSelectionFocus = false;
        $("#weaveImageGallerySearch").focus();
        return;
      }
      if (event.key !== "Tab") return;
      const focusable = $$("button, input, [href], [tabindex]", overlay)
        .filter((element) => !element.disabled && !element.closest("[hidden]") && element.getAttribute("tabindex") !== "-1");
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (!first) { event.preventDefault(); $("#weaveImageGalleryDialog").focus(); return; }
      if (event.shiftKey && (document.activeElement === first || !focusable.includes(document.activeElement))) {
        event.preventDefault(); last.focus();
      } else if (!event.shiftKey && (document.activeElement === last || !focusable.includes(document.activeElement))) {
        event.preventDefault(); first.focus();
      }
    });
    $("#weaveImageGallerySearch").addEventListener("input", () => {
      imageGalleryWantsSelectionFocus = false;
      renderImageGallery();
    });
    $$("[data-image-gallery-filter]").forEach((button) => button.addEventListener("click", () => {
      imageGalleryWantsSelectionFocus = false;
      imageGalleryFilter = button.dataset.imageGalleryFilter;
      renderImageGallery();
    }));
    $("#weaveImageGalleryClear").addEventListener("click", () => {
      imageGalleryFilter = "all";
      $("#weaveImageGallerySearch").value = "";
      renderImageGallery();
      $("#weaveImageGallerySearch").focus();
    });
    $("#weaveImageGalleryRetry").addEventListener("click", () => loadImageCatalogue({ retry: true }));
  }

  function imageChanged(quality = "settle") {
    S.imageFits = [];
    beginMetric();
    renderImageLabels();
    drawImageExtrusion();
    armFlowColorForCurrentPattern();
    weaveStateWriter?.schedule();
    scheduleModulation(quality);
  }

  function selectImage(index) {
    if (!S.images[index]) return;
    S.selectedImage = index;
    syncImages();
    refreshImagePreview();
  }

  function syncImages() {
    const strip = $("#weaveImageStrip");
    if (!strip) return;
    strip.querySelectorAll("[data-image-tab]").forEach((button) => button.remove());
    const add = $("#weaveAddImage");
    S.images.forEach((image, index) => {
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.imageTab = index;
      button.textContent = `Image ${index + 1}`;
      button.title = image.name || button.textContent;
      button.classList.toggle("is-active", index === S.selectedImage);
      button.classList.toggle("is-off", image.enabled === false);
      button.setAttribute("aria-pressed", String(index === S.selectedImage));
      button.addEventListener("click", () => selectImage(index));
      strip.insertBefore(button, add);
    });
    add.disabled = S.images.length >= 3;
    add.textContent = S.images.length >= 3 ? "Three Images added" : "Add image";
    const image = chosenImage();
    $("#weaveImageControls").hidden = !image;
    $("#weaveImagesEmpty").hidden = Boolean(image);
    syncImageSourceSummary();
    syncTileLay();
    if (!image) return;
    // Keys an Image leaves out when they hold their starting value, as the
    // engine writes them: older sizing reads as manual, no skew is upright,
    // and an Image saved before Keep proportions keeps its Width and Height.
    const absent = { repeat_size_mode: "manual", skew_deg: 0, keep_proportions: false };
    $$("[data-image-key]").forEach((control) => {
      const key = control.dataset.imageKey;
      const value = image[key] ?? (key in absent ? absent[key] : newImage()[key]);
      if (key === "amplitude" && value > Number(control.max)) control.max = String(value);
      if (control.type === "checkbox") control.checked = Boolean(value);
      else if (control.dataset.unit === "mm") setControlValue(`[data-image-key="${key}"]`, value);
      else control.value = Number.isFinite(Number(value)) && control.type !== "select-one"
        ? Number(value) - Number(control.dataset.imageOffset || 0)
        : value;
    });
    if (!imageScaleFrom) resetImageScale();
    renderImageLabels();
    drawImageExtrusion();
  }

  // Scale starts every drag at 100% and goes back there after it.
  function resetImageScale() {
    const scale = $("#weaveImageScale");
    if (scale) scale.value = "100";
    const output = $("#weaveImageScaleOutput");
    if (output) output.textContent = "100%";
  }

  // How much bigger the Scale slider says, against the size the drag started
  // from: its value is a percentage, 25% to 400%.
  function imageScaleFactor() {
    const value = Number($("#weaveImageScale")?.value);
    return Number.isFinite(value) && value > 0 ? value / 100 : 1;
  }

  function renderImageLabels() {
    window.claylineSurfaceEditor?.notify?.();
    const image = chosenImage();
    if (!image) return;
    const repeat = image.placement !== "once";
    const tab = $(`[data-image-tab="${S.selectedImage}"]`);
    if (tab) tab.classList.toggle("is-off", image.enabled === false);
    $$("[data-image-placement]").forEach((field) => {
      field.hidden = (field.dataset.imagePlacement === "repeat") !== repeat;
    });
    const proportional = (image.repeat_size_mode || "manual") === "proportional";
    $$("[data-image-sizing]").forEach((field) => {
      field.hidden = !repeat || (field.dataset.imageSizing === "proportional") !== proportional;
    });
    $("#weaveImageHeightField").hidden = repeat && proportional;
    $("#weaveImageHeightLabel").textContent = `${repeat ? "Repeat height along wall" : "Height"} (${window.claylineUnits.current})`;
    $("#weaveImageHeightHint").hidden = !repeat;
    renderImageHeightFollowsPicture(image);
    $("#weaveImageRotationOutput").textContent = `${Number(image.rotation_deg || 0).toFixed(1)}°`;
    $("#weaveImageSkewOutput").textContent = `${Number(image.skew_deg || 0).toFixed(1)}°`;
    $("#weaveImageAmplitudeOutput").textContent = window.claylineUnits.fmt(Number(image.amplitude || 0), 1);
    $$("[data-image-output]").forEach((output) => {
      const key = output.dataset.imageOutput;
      output.textContent = curvatureOffsetLabel((image[key] ?? 1) - 1, key.startsWith("flow") ? "flow" : "wave");
    });
    $$(".image-rhythm-controls input").forEach((control) => { control.disabled = !image.layer_skip_enabled; });
    const hint = $("#weaveImageSourceHint");
    hint.textContent = !image.source_id && !image.data_base64
      ? "Browse the catalogue or upload artwork to shape this Image."
      : image.data_base64
      ? (repeat && !image.blend_edges
        ? "Your original artwork is preserved. If its edges differ, Blend edges previews a seamless repeat."
        : "Uploaded artwork travels with saved patterns and projects. Transparency leaves the wall unchanged.")
      : "16-bit depth map · repeats on both axes. Light pushes out; dark pulls in.";
    $$('[data-image-extrusion]').forEach((button) => {
      button.classList.toggle("is-active", button.dataset.imageExtrusion === "flat" && curveIsFlat(image.extrusion));
    });
    renderImageFit();
  }

  // While a single Image keeps its picture's proportions, its Height box shows
  // the height the picture gives at its Width and cannot be typed in; blank
  // while the picture's size is unknown. Shows only: nothing is written here.
  function renderImageHeightFollowsPicture(image) {
    const selector = '[data-image-key="height_mm"]';
    const box = $(selector);
    if (!box) return;
    const follows = image.placement === "once" && imageKeepsProportions(image);
    if (follows) {
      setControlValue(selector, imageLaidHeight(image));
      box.dataset.followsPicture = "";
    } else if ("followsPicture" in box.dataset) {
      // Back to the Image's own Height, for Repeat or once the box is unticked.
      delete box.dataset.followsPicture;
      setControlValue(selector, image.height_mm);
    }
    setDependencyDisabled(selector, follows, "Follows the picture's shape. Untick Keep image proportions to set it yourself.");
  }

  function renderImageFit() {
    const image = chosenImage();
    const output = $("#weaveImageFit");
    if (!image || !output) return;
    if (image.placement === "once") {
      output.textContent = "Size is measured along the original wall. The Image can cross the wrap in one piece.";
      return;
    }
    const fit = S.imageFits[S.selectedImage];
    const angle = Number(fit?.applied_angle_deg);
    const width = Number(fit?.applied_width_mm);
    const height = Number(fit?.applied_height_mm ?? fit?.height_mm);
    if (fit && Number.isFinite(angle)) {
      const copies = Number(fit.applied_copies);
      const count = Number.isFinite(copies) && Number(fit.n || 0) === 0
        ? (copies === 1 ? "1 copy · " : `${copies} copies · `) : "";
      const size = Number.isFinite(width) && Number.isFinite(height)
        ? `${window.claylineUnits.fmtBare(width, 2)} × ${window.claylineUnits.fmt(height, 2)}`
        : "spacing closes around the form";
      output.textContent = `${count}fitted ${size} · ${angle.toFixed(1)}° at the widest ring. Narrower parts compress the wrap.`;
    } else if (S.slice) {
      output.textContent = "Fitting whole copies around the widest ring…";
    } else {
      output.textContent = image.repeat_size_mode === "proportional"
        ? "Pattern size sets a target width. Slice the form to see how many whole copies fit."
        : "Copies around sets the width. Slice the form to see the fitted size.";
    }
  }

  function seedImageRepeatSizing(image, mode) {
    const fit = S.imageFits[S.selectedImage];
    const circumference = Number(fit?.reference_circumference_mm);
    const width = Number(fit?.applied_width_mm);
    const height = Number(fit?.applied_height_mm);
    if (!(circumference > 0 && width > 0 && height > 0)) {
      // There is no fitted reference ring yet; preserve the requested values.
      return;
    }
    if (mode === "manual") {
      // A rotated wide source can have a nominal width spanning more than
      // one lap. Preserve that exact lattice until Copies around is edited.
      image.repeats = Math.min(4096, Math.max(1, Math.round(circumference / width)));
      image.repeat_reference_width_ratio = width / circumference;
      image.height_mm = height;
      image.rotation_deg = Number(fit.applied_angle_deg);
      setControlValue('[data-image-key="height_mm"]', image.height_mm);
      $('[data-image-key="repeats"]').value = image.repeats;
      $('[data-image-key="rotation_deg"]').value = image.rotation_deg;
    } else {
      delete image.repeat_reference_width_ratio;
      image.pattern_size_mm = width;
      setControlValue('[data-image-key="pattern_size_mm"]', width);
    }
  }

  function drawImagePreview() {
    window.claylineSurfaceEditor?.notify?.();
    drawImageSourceThumbnail();
    const canvas = $("#weaveImagePreview");
    const context = canvas.getContext("2d");
    context.fillStyle = "#808080";
    context.fillRect(0, 0, canvas.width, canvas.height);
    if (!imagePreviewBitmap) return;
    const size = canvas.height / 2;
    const shift = $("#weaveImageShowJoin").checked ? 0 : size / 2;
    for (let y = -size; y < canvas.height + size; y += size) {
      for (let x = -size; x < canvas.width + size; x += size) {
        context.drawImage(imagePreviewBitmap, x + shift, y + shift, size, size);
      }
    }
  }

  async function refreshImagePreview() {
    const image = chosenImage();
    const sequence = ++imagePreviewSequence;
    imagePreviewBitmap = null;
    drawImagePreview();
    if (!image) return;
    try {
      const response = await fetch(API.imagePreview, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ image }),
      });
      if (!response.ok) throw new Error("Preview unavailable");
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const bitmap = new Image();
      try {
        await new Promise((resolve, reject) => { bitmap.onload = resolve; bitmap.onerror = reject; bitmap.src = url; });
      } finally { URL.revokeObjectURL(url); }
      if (sequence !== imagePreviewSequence) return;
      imagePreviewBitmap = bitmap;
      drawImagePreview();
    } catch (_error) {
      if (sequence !== imagePreviewSequence) return;
      const catalogue = S.imageCatalogue.find((entry) => entry.id === image.source_id);
      const url = catalogue?.preview_url || (image.data_base64 ? `data:image/png;base64,${image.data_base64}` : null);
      if (!url) return;
      const bitmap = new Image();
      bitmap.onload = () => { if (sequence === imagePreviewSequence) { imagePreviewBitmap = bitmap; drawImagePreview(); } };
      bitmap.src = url;
    }
  }

  function drawImageExtrusion() {
    const image = chosenImage();
    const canvas = $("#weaveImageExtrusion");
    if (!canvas || !image) return;
    const context = canvas.getContext("2d");
    const mapY = (value) => 12 + (Number(value) - 0.25) / 2.75 * (canvas.height - 24);
    drawGrid(context, canvas.width, canvas.height, mapY(1));
    const points = [...(image.extrusion || newImage().extrusion)].sort((a, b) => a.u - b.u);
    drawPeriodicLine(context, editorSamples(points), canvas.width, mapY, graph().clay);
    points.forEach((point) => {
      context.beginPath(); context.arc(point.u * canvas.width, mapY(point.value), 5, 0, Math.PI * 2);
      context.fillStyle = graph().paper; context.fill(); context.strokeStyle = graph().clay; context.lineWidth = 2; context.stroke();
    });
  }

  // image_relief.py's MAX_SOURCE_BYTES and its words for it.
  const IMAGE_UPLOAD_MAX_BYTES = 17 * 1024 * 1024;
  const IMAGE_TOO_LARGE = "Image artwork must be no larger than 17 MB";
  const IMAGE_LIMIT_REACHED = "Three Images is the most. Remove one to add another.";

  // Sends a picked file to be read as Image artwork, with the limits and the
  // sentences of Upload image…. `stillWanted` is asked once the file is read:
  // when it says no, nothing is sent and the answer is null. A refusal throws
  // an Error whose message a potter can act on.
  async function uploadImagePicture(file, { stillWanted = () => true } = {}) {
    // Said before the file is read into memory: a model-sized file picked
    // by mistake must not cost the laptop its memory to be turned down.
    if (Number(file?.size) > IMAGE_UPLOAD_MAX_BYTES) throw new Error(IMAGE_TOO_LARGE);
    try {
      const dataUrl = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result);
        reader.onerror = () => reject(new Error("The file could not be read."));
        reader.readAsDataURL(file);
      });
      if (!stillWanted()) return null;
      return await jsonResponse(await fetch(API.imageUpload, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: file.name, data_base64: String(dataUrl).split(",")[1] }),
      }));
    } catch (error) {
      // The engine's refusals are sentences a potter can act on already.
      const sentence = error.status === 413 ? IMAGE_TOO_LARGE
        : error.status === 422 ? error.message
        : `This image could not be opened. ${error.message}`;
      throw Object.assign(new Error(sentence), { status: error.status });
    }
  }

  // A new Image from a picture file, placed once and switched on, for a
  // picture brought to a Tessellations wall (requested 2026-12-06). One step
  // to undo. Answers with where it went and the picture's size in pixels.
  // `beforeAdding` is called once the picture is in, just before its Image
  // goes on: the wall reads where the picture's step starts from there.
  async function addPictureImage(file, {
    beforeAdding = null, stillWanted = () => true, center = false, freshWall = false,
  } = {}) {
    if (!freshWall && S.images.length >= 3) throw new Error(IMAGE_LIMIT_REACHED);
    if (!file) throw new Error("Choose a picture to add.");
    const result = await uploadImagePicture(file, { stillWanted });
    if (!result || !stillWanted()) return null;
    if (!freshWall && S.images.length >= 3) throw new Error(IMAGE_LIMIT_REACHED);
    const uploaded = result?.image || {};
    const image = Object.assign(newImage(null), {
      source_id: uploaded.source_id || null,
      data_base64: uploaded.data_base64 || null,
      name: uploaded.name || file.name || "Image",
      enabled: true,
      placement: "once",
      blend_edges: false,
      offset_around_deg: 0,
      offset_height_mm: 0,
      rotation_deg: 0,
    });
    const width = Number(result?.info?.width);
    const height = Number(result?.info?.height);
    // It keeps the picture's proportions, as every new Image does.
    rememberImagePicture(image.data_base64, result?.info);
    followPictureHeight(image);
    if (center && S.activeMode !== "tessellations")
      image.offset_height_mm = (Number(S.lastDims?.height) || image.height_mm) / 2;
    beforeAdding?.();
    S.images.push(image);
    const index = S.images.length - 1;
    S.selectedImage = index;
    tellWallImageChosen();
    syncImages(); refreshImagePreview(); imageChanged();
    commitWeaveStep();
    return { index, width: width > 0 ? width : null, height: height > 0 ? height : null };
  }

  function addCatalogueImage(source) {
    S.images.push(newImage(source));
    S.selectedImage = S.images.length - 1;
    tellWallImageChosen();
    syncImages(); refreshImagePreview(); imageChanged();
    commitWeaveStep();
  }

  function removeImage() {
    if (!chosenImage()) return;
    const removed = S.selectedImage;
    const had = S.images.length;
    const term = termKeys(patternObject()).images[removed];
    S.images.splice(removed, 1);
    // A wall's choices and its tiles' own settings follow the Images that
    // stay (requested 2026-12-09).
    if (removed < had) tileTermRemoved("images", removed, term);
    S.selectedImage = Math.max(0, Math.min(S.selectedImage, S.images.length - 1));
    syncImages(); refreshImagePreview(); imageChanged();
    commitWeaveStep();
  }

  async function replaceImagePicture(file, target, stillWanted = () => true) {
    const version = nextImageSourceVersion(target);
    const sourceIsCurrent = () => stillWanted() && S.images.includes(target)
      && imageSourceVersions.get(target) === version;
    const result = await uploadImagePicture(file, { stillWanted: sourceIsCurrent });
    if (!result || !sourceIsCurrent()) return;
    const uploaded = result.image;
    // The picture changes; Repeat or Place once stays as the potter set it
    // (Pete, 2026-12-03: his own edited tiles kept dropping out of Repeat).
    // Choosing a picture puts its Image on (requested 2026-12-06).
    Object.assign(target, {
      source_id: uploaded.source_id || null, data_base64: uploaded.data_base64,
      name: uploaded.name || file.name, blend_edges: false, enabled: true,
    });
    // Placed once and keeping proportions, it takes the new picture's shape.
    rememberImagePicture(uploaded.data_base64, result.info);
    followPictureHeight(target);
    tellWallImageChosen();
    syncImages(); refreshImagePreview(); imageChanged();
    commitWeaveStep();
  }

  async function setImageFlowPreset(name) {
    const image = chosenImage();
    if (!image) return;
    const before = JSON.stringify(image.extrusion);
    const result = await jsonResponse(await fetch(API.imageExtrusionPreset, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    }));
    if (!S.images.includes(image) || before !== JSON.stringify(image.extrusion)) return;
    image.extrusion = result.extrusion;
    imageChanged();
    commitWeaveStep();
  }

  // Both interfaces use the same placement, fitted-size and aspect-ratio rules.
  function writeImageValue(image, key, value) {
    const before = Number(image[key]);
    if (key === "keep_proportions") {
      // Ticked, the Height becomes the picture's at this Width. Unticked,
      // the Height it was laid at stays its own, so the pot does not
      // change until Width or Height is set; off is left out, as the
      // engine writes it.
      if (value) image.keep_proportions = true;
      followPictureHeight(image);
      if (!value) delete image.keep_proportions;
      fittedImages.delete(image);
      return;
    }
    // Placed once, an Image keeps its picture's proportions until the box
    // is unticked (requested 2026-12-06).
    if (key === "placement" && value === "once" && image.placement !== "once") {
      image.keep_proportions = true;
      $("#weaveImageAspectLock").checked = true;
    }
    // On a pot a stamp placed once starts halfway up the form. On a wall
    // 0 is already the middle of its height, so it stays there.
    if (key === "placement" && value === "once" && image.placement !== "once" && Number(image.offset_height_mm) === 0
      && S.activeMode !== "tessellations") {
      image.offset_height_mm = Number(S.lastDims?.height) / 2 || image.height_mm / 2;
      setControlValue('[data-image-key="offset_height_mm"]', image.offset_height_mm);
    }
    if (key === "repeat_size_mode" && value !== (image.repeat_size_mode || "manual")) {
      seedImageRepeatSizing(image, value);
    }
    image[key] = value;
    if (key === "repeats") delete image.repeat_reference_width_ratio;
    // An upright Image leaves Skew out, as the engine writes it.
    if (key === "skew_deg" && !value) delete image.skew_deg;
    if (IMAGE_FIT_KEYS.has(key)) fittedImages.delete(image);
    // Keeping proportions, the Height follows the Width: the picture's at
    // this Width, or in step with it while the picture's size is unknown.
    if (key === "width_mm" && image.placement === "once" && imageKeepsProportions(image)
      && !followPictureHeight(image) && before > 0) {
      image.height_mm = Math.max(0.1, Number(image.height_mm) * value / before);
    }
    if (["flip_x", "flip_y", "invert", "blend_edges"].includes(key)
      || (key === "placement" && image.blend_edges)) refreshImagePreview();
  }

  function bindImageControls() {
    let addingImage = false;
    const imagesEmptyWords = $("#weaveImagesEmpty").textContent;
    $("#weaveAddImage").addEventListener("click", async () => {
      if (S.images.length >= 3 || addingImage) return;
      // A new Image always comes with a picture (requested 2026-12-06): the
      // catalogue is waited for when it has not arrived yet.
      if (!S.imageCatalogue.length) {
        addingImage = true;
        try {
          await loadImageCatalogue({ retry: true });
        } finally {
          addingImage = false;
        }
        if (!S.imageCatalogue.length) {
          const where = chosenImage() ? $("#weaveImageSourceHint") : $("#weaveImagesEmpty");
          where.textContent = "The pictures could not be loaded. Click Add image to try again.";
          return;
        }
        if (S.images.length >= 3) return;
      }
      $("#weaveImagesEmpty").textContent = imagesEmptyWords;
      addCatalogueImage(S.imageCatalogue[0]);
    });
    $("#weaveRemoveImage").addEventListener("click", removeImage);
    bindImageGallery();
    // The packaged app's native picker filters by this one-shot marker, not by
    // the input's accept list, which only a browser reads. Without it the panel
    // was the Model box's, with every image greyed out (Pete, 2026-11-04).
    $("#weaveImageUpload").addEventListener("click", () => {
      document.body.dataset.claylineFileRequest = "image";
      $("#weaveImageFile").click();
    });
    $("#weaveImageFile").addEventListener("change", async (event) => {
      const file = event.target.files?.[0];
      const target = chosenImage();
      event.target.value = "";
      if (!file || !target) return;
      const hint = $("#weaveImageSourceHint");
      hint.textContent = "Opening image…";
      try {
        await replaceImagePicture(file, target);
      } catch (error) {
        if (chosenImage() === target) hint.textContent = error.message;
      }
    });
    $("#weaveImageFitWall").addEventListener("click", () => {
      const hint = $("#weaveImageFitWallHint");
      if (S.activeMode !== "tessellations" || !chosenImage()) return;
      const size = window.claylineTessellations?.wallPrintedSize?.();
      if (!size || !fitImageToWall(S.selectedImage, size.width_mm, size.height_mm)) {
        hint.textContent = "The wall has no size yet.";
        return;
      }
      hint.textContent = "";
    });
    // Scale grows or shrinks the Image about its middle, keeping its
    // proportions (requested 2026-12-06). Each drag starts from the size the
    // Image has when it begins, and is one step to undo.
    const scale = $("#weaveImageScale");
    const finishScale = () => {
      const moved = Boolean(imageScaleFrom);
      imageScaleFrom = null;
      resetImageScale();
      return moved;
    };
    scale.addEventListener("pointerdown", () => { weaveHistoryGestureActive = true; });
    scale.addEventListener("input", () => {
      const image = chosenImage();
      if (!image) return;
      let from = imageScaleFrom;
      // A drag starts here, on its first move: from the Image's size now, or
      // afresh when the Image was changed some other way since.
      if (!from || from.image !== image || image.width_mm !== from.wroteWidth || image.height_mm !== from.wroteHeight) {
        from = imageScaleFrom = {
          image,
          width: Number(image.width_mm) || 40,
          height: Number(image.height_mm) || 40,
          wroteWidth: image.width_mm,
          wroteHeight: image.height_mm,
        };
      }
      const factor = imageScaleFactor();
      image.width_mm = Math.max(0.1, from.width * factor);
      image.height_mm = Math.max(0.1, from.height * factor);
      // Keeping proportions, the Height is the picture's at the new Width.
      followPictureHeight(image);
      from.wroteWidth = image.width_mm;
      from.wroteHeight = image.height_mm;
      fittedImages.delete(image);
      setControlValue('[data-image-key="width_mm"]', image.width_mm);
      setControlValue('[data-image-key="height_mm"]', image.height_mm);
      $("#weaveImageScaleOutput").textContent = `${Math.round(factor * 100)}%`;
      imageChanged("drag");
    });
    scale.addEventListener("change", () => {
      weaveHistoryGestureActive = false;
      if (!finishScale()) return;
      imageChanged("settle");
      commitWeaveStep();
    });
    scale.addEventListener("pointercancel", () => {
      weaveHistoryGestureActive = false;
      finishScale();
      scheduleReleaseSettle();
    });
    $("#weaveImageShowJoin").addEventListener("change", drawImagePreview);
    $$("[data-image-key]").forEach((control) => {
      const read = () => {
        if (control.type === "checkbox") return control.checked;
        if (control.tagName === "SELECT") return control.value;
        const key = control.dataset.imageKey;
        let value = control.dataset.unit === "mm"
          ? numberValue(`[data-image-key="${key}"]`, 0)
          : Number(control.value) + Number(control.dataset.imageOffset || 0);
        if (!Number.isFinite(value)) value = newImage()[key];
        if (key === "repeats") value = Math.min(4096, Math.max(1, Math.trunc(value)));
        else if (key === "layer_skip_on") value = Math.max(1, Math.trunc(value));
        else if (key.startsWith("layer_skip_") || key.endsWith("_layers")) value = Math.max(0, Math.trunc(value));
        else if (["height_mm", "width_mm", "pattern_size_mm"].includes(key)) value = Math.max(0.1, value);
        else if (key === "feather_mm") value = Math.max(0, value);
        else if (key === "skew_deg") {
          value = Number.isFinite(value)
            ? Math.min(IMAGE_MAX_SKEW_DEG, Math.max(-IMAGE_MAX_SKEW_DEG, value))
            : 0;
        }
        return value;
      };
      const update = (quality) => {
        const image = chosenImage();
        if (!image) return;
        const key = control.dataset.imageKey;
        writeImageValue(image, key, read());
        imageChanged(quality);
        if (key === "keep_proportions") commitWeaveStep();
      };
      if (control.type === "range") {
        control.addEventListener("pointerdown", () => { weaveHistoryGestureActive = true; });
        control.addEventListener("input", () => update("drag"));
        control.addEventListener("change", () => { weaveHistoryGestureActive = false; update("settle"); });
        control.addEventListener("pointercancel", () => { weaveHistoryGestureActive = false; scheduleReleaseSettle(); });
      } else control.addEventListener(control.type === "number" ? "input" : "change", () => update("settle"));
    });
    $$('[data-image-extrusion]').forEach((button) => button.addEventListener("click", async () => {
      try {
        await setImageFlowPreset(button.dataset.imageExtrusion);
      } catch (_error) {
        $("#weaveImageSourceHint").textContent = "That clay boost couldn't be loaded. Your current curve is kept.";
      }
    }));
    const canvas = $("#weaveImageExtrusion");
    const locate = (event) => {
      const point = pointerPosition(event, canvas);
      return { u: Math.min(0.995, Math.max(0, point.x / canvas.width)), value: Math.min(3, Math.max(0.25, 0.25 + (point.y - 12) * 2.75 / (canvas.height - 24))) };
    };
    const nearest = (event) => {
      const position = pointerPosition(event, canvas);
      return (chosenImage()?.extrusion || []).map((point) => ({ point, distance: Math.hypot(point.u * canvas.width - position.x, 12 + (point.value - 0.25) / 2.75 * (canvas.height - 24) - position.y) }))
        .sort((a, b) => a.distance - b.distance)[0];
    };
    canvas.addEventListener("pointerdown", (event) => {
      if (event.button !== 0 || !chosenImage()) return;
      const closest = nearest(event);
      imageCurvePoint = closest && closest.distance < 18 ? closest.point : locate(event);
      if (!(closest && closest.distance < 18)) {
        const phaseMatch = chosenImage().extrusion.find((point) => Math.abs(point.u - imageCurvePoint.u) < 0.002);
        if (phaseMatch) imageCurvePoint = phaseMatch;
        else chosenImage().extrusion.push(imageCurvePoint);
      }
      weaveHistoryGestureActive = true;
      canvas.setPointerCapture(event.pointerId); event.preventDefault(); drawImageExtrusion();
    });
    canvas.addEventListener("pointermove", (event) => {
      if (!imageCurvePoint) return;
      const next = locate(event);
      // Control phases are unique, as required by the periodic curve engine.
      const occupied = chosenImage().extrusion.some((point) => point !== imageCurvePoint && Math.abs(point.u - next.u) < 0.002);
      if (!occupied) imageCurvePoint.u = next.u;
      imageCurvePoint.value = next.value;
      chosenImage().extrusion.sort((a, b) => a.u - b.u);
      imageChanged("drag");
    });
    const release = (event) => {
      if (!imageCurvePoint) return;
      imageCurvePoint = null; weaveHistoryGestureActive = false;
      if (canvas.hasPointerCapture(event.pointerId)) canvas.releasePointerCapture(event.pointerId);
      imageChanged();
    };
    canvas.addEventListener("pointerup", release); canvas.addEventListener("pointercancel", release);
    canvas.addEventListener("contextmenu", (event) => {
      event.preventDefault();
      const image = chosenImage(); const closest = nearest(event);
      if (!image || image.extrusion.length <= 2 || !closest || closest.distance >= 18) return;
      image.extrusion.splice(image.extrusion.indexOf(closest.point), 1); imageChanged();
    });
    syncImages();
  }

  function initialise() {
    $("#weaveExportCoils")?.addEventListener("click", downloadMesh);
    $("#weaveExportSurface")?.addEventListener("click", downloadDesignedSurface);
    // Interface charter: these fields display the artist's chosen unit;
    // payloads stay mm through numberValue/setControlValue.
    [
      "#weaveLayerHeight", "#weaveFirstLayer", "#weaveBeadWidth",
      "#weaveOffsetX", "#weaveOffsetY", "#weaveWavelength",
    ].forEach((selector) => {
      const control = $(selector);
      if (control) control.dataset.unit = "mm";
    });
    // Layer heights read to three places in inches, as the wall's boxes do
    // (requested 2026-12-08).
    ["#weaveLayerHeight", "#weaveFirstLayer"].forEach((selector) => {
      const control = $(selector);
      if (control) control.dataset.inchPlaces = "3";
    });
    $("#weaveHeightEdit").addEventListener("change", () => {
      const mm = numberValue("#weaveHeightEdit");
      if (mm === null || mm <= 0) return;
      setControlValue("#weaveFitHeight", mm);
      $("#weaveFitHeight").dispatchEvent(new Event("input", { bubbles: true }));
    });
    window.claylineUnits.onChange(() => {
      if (S.lastDims) {
        renderModelSize(S.lastDims.width, S.lastDims.depth, S.lastDims.height);
      }
      resayWallTile();
      renderMeshPreviewTitle();
      syncControls();
      renderImageLabels();
      syncProfileFacts();
      if (S.result) renderReport(S.result.report, S.result);
      if (S.lastTrace) {
        renderTrace(S.lastTrace);
        renderSupportResult(S.exactResult);
      }
      else if (S.lastMeshPreview) renderMeshPreview(S.lastMeshPreview);
    });
    restoreStatusDefault = $("#weaveRestoreStatus")?.textContent || "";
    setWavePreset("flat", { quiet: true });
    setExtrusionPreset("flat", { quiet: true });
    weaveHistory = window.ClaylineStudioState?.createHistory({
      limit: 100,
      onChange: () => window.claylineHistoryControls?.sync(),
    });
    // One more than the three kept, so a model being loaded never pushes out
    // one that history still names before the oldest steps are let go.
    weaveModelShelf = window.ClaylineStudioState?.createRecentShelf({
      limit: WEAVE_MODEL_LIMIT + 1, prefix: "model",
    });
    weaveSliceShelf = window.ClaylineStudioState?.createRecentShelf({ limit: 4, prefix: "slice" });
    weaveMeshShelf = window.ClaylineStudioState?.createRecentShelf({ limit: 4, prefix: "mesh" });
    weaveStateWriter = window.ClaylineStudioState?.createSettledWriter({
      storage: window.ClaylineStudioState.settingsStorage(window),
      mode: "weave",
      // Only a pot's own Inside, Supports and Vase mode are saved, and only
      // they go into its undo steps (requested 2026-12-08).
      capture: storedWeaveSnapshot,
      // The snapshot saved is the pot's, with the wall's Weaves and Images;
      // the step is the model's own, with a wall tile's own on screen.
      onSettled: (snapshot) => {
        if (!weaveHistoryGestureActive) {
          weaveHistory?.push(weaveHistoryEntry(
            S.potInside || heldTile() ? historyWeaveSnapshot() : snapshot,
          ));
          // A change settled in a panel lent to the wall is a step of the
          // wall's own too, a wall-Inside one included (requested 2026-12-09).
          if (S.activeMode === "tessellations") window.claylineTessellations?.meshSettled?.();
        }
      },
    });
    // The wall's step is read again only after a change (requested 2026-12-09).
    weaveStateWriter = wallStepWriter(weaveStateWriter);
    wallStepWatch();
    bindMeshControls();
    bindSliceControls();
    bindPatternControls();
    bindImageControls();
    bindSupportControls();
    bindActions();
    bindHistoryFieldCommits();
    bindHistoryCommitPoints();
    bindViewportInteraction();
    activateMode("tiles");
    syncControls();
    syncProfileFacts();
    syncSettleButton();
    drawAllEditors();
    window.addEventListener("claylineappearance", () => {
      drawAllEditors();
      drawImageExtrusion();
      drawUnrolledInto($("#weaveUnrolledCanvas"), S.unrolled);
    });
    Promise.all([loadDefaults(), loadProfiles(), loadTextures(), loadImageCatalogue()]).then(() => {
      if (!S.settingsRestored) restoreWeaveSettings();
      syncControls();
      syncProfileFacts();
      drawAllEditors();
      weaveHistory?.seed(weaveHistoryEntry(weaveSettingsSnapshot()));
      if (S.activeMode === "tessellations") enterWallSurface();
      window.claylineHistoryControls?.sync();
      // The wall's Undo starts from Mesh Mode as it has now come up
      // (requested 2026-12-09), never from the controls before it did.
      window.claylineTessellations?.meshReady?.();
      surfaceReady();
    });
  }

  // Edit Weaves shares the studio's document, history and export path.
  // The inline controls remain the backing store even when the window owns
  // editing. In particular, rhythm is an overlay on a fitted pattern.
  let surfaceReady;
  const surfaceStarted = new Promise((resolve) => { surfaceReady = resolve; });
  const SURFACE_FIELDS = {
    amplitude: "#weaveAmplitude", wavelength: "#weaveWavelength",
    twist: "#weaveTwist", rotate_deg: "#weaveWaveRotate",
    wave_sharp: "#weaveWaveSharp", wave_lean: "#weaveWaveLean",
    stretch_mode: "#weaveStretchMode", stretch_repeats: "#weaveStretchRepeats",
    swell_mode: "#weaveSwellMode", swell_axis: "#weaveSwellAxis",
    swell_amount: "#weaveSwellAmount", swell_repeats: "#weaveSwellRepeats",
    twirl_mode: "#weaveTwirlMode", twirl_amount: "#weaveTwirlAmount",
    twirl_repeats: "#weaveTwirlRepeats",
    extrusion_phase_offset: "#weaveExtrusionPhase",
    follow_lobes: "#weaveFollowLobes", follow_coves: "#weaveFollowCoves",
    flow_lobes: "#weaveFlowLobes", flow_coves: "#weaveFlowCoves",
  };
  const SURFACE_LAYERS = {
    layer_skip_start: "#weaveLayerSkipStart", layer_skip_on: "#weaveLayerSkipOn",
    layer_skip_off: "#weaveLayerSkipOff", layer_skip_end: "#weaveLayerSkipEnd",
    fade_in_layers: "#weaveFadeIn", fade_out_layers: "#weaveFadeOut",
  };

  // Saved patterns carry the points, not the preset button that produced
  // them. Recognize a matching boost for display only. The actual values
  // still come from the engine, and no read changes the artist's track.
  function surfaceTrack(points, wave, sharp = 0) {
    if (curveIsFlat(points, 1)) return "flat";
    if (points.length !== 4) return "custom";
    const sorted = sortedPoints(points);
    const peak = sorted.findIndex((p) => p.value === 1.4);
    if (peak < 0) return "custom";
    const at = sorted[peak].u;
    for (let i = 1; i < 4; i++) {
      const p = sorted[(peak + i) % 4];
      if (p.value !== (i === 2 ? 1 : 1.1) || Math.abs(p.u - (at + i / 4) % 1) > 1e-6)
        return "custom";
    }
    // Image relief reads the raised tone at 0 and the recessed one at 0.5.
    if (!wave) return at === 0 ? "ridge-boost" : at === 0.5 ? "trough-boost" : "custom";
    if (curveIsFlat(wave)) return at === 0.25 ? "ridge-boost" : at === 0.75 ? "trough-boost" : "custom";
    // Match wave.py's crest sampling, including asymmetric and sharp waves.
    const key = JSON.stringify([wave, sharp]);
    if (lastCrests?.key !== key) {
      const phases = Array.from({ length: 2048 }, (_, i) => i / 2048);
      const samples = waveCurveValues(wave, sharp, phases);
      const position = (value) => samples.indexOf(value) / phases.length;
      lastCrests = { key, ridge: position(Math.max(...samples)), trough: position(Math.min(...samples)) };
    }
    // Boost phases are saved to four decimal places.
    const matches = (phase) => Math.abs(phase - at) <= 0.00005 + Number.EPSILON;
    if (matches(lastCrests.ridge)) return "ridge-boost";
    if (matches(lastCrests.trough)) return "trough-boost";
    return "custom";
  }
  let lastCrests = null;

  function surfacePattern() {
    // Large embedded pictures belong in saved patterns, never in a repaint.
    const pattern = readPattern(false);
    // The on-screen controls retain the artist's chosen directions and
    // amounts even when a zero or Off omits them from the saved recipe.
    const selected = {};
    for (const [key, id] of Object.entries(SURFACE_FIELDS)) {
      if (key.endsWith("_mode") || key === "swell_axis") selected[key] = $(id).value;
      if (key.endsWith("_amount") || key.endsWith("_repeats")) selected[key] = numberValue(id);
    }
    selected.stretch_ratio = stretchRatioFor(selected.stretch_mode, stretchAmount(numberValue));
    for (const [key, id] of Object.entries(SURFACE_LAYERS)) selected[key] = numberValue(id);
    selected.wavelength_follows_nozzle = selectedWavelengthFollows();
    const entries = [pattern, ...(pattern.extra_weaves || [])];
    const current = entries[S.selectedWeave] || pattern;
    return {
      entries: entries.map(({ name, settings, wave, extrusion }) => (
        { name, settings, wave, extrusion }
      )),
      index: S.selectedWeave, limit: maxWeaves(), selected,
      track: surfaceTrack(current.extrusion, current.wave, current.settings.wave_sharp),
      trackFlat: extrusionIsFlat(),
      texture: S.selectedWeave === 0 ? S.texturePreset : chosenExtraWeave()?.texture,
      images: S.images.length,
    };
  }

  function surfaceChange(fields, index) {
    if (index !== S.selectedWeave) selectWeave(index);
    const { shape, stretch_ratio: ratio, wave_on: on, hold_wave_count: hold } = fields;
    if (shape && WAVE_PRESETS[shape]) setWavePreset(shape, { quiet: true });
    if (ratio !== undefined || "rotate_design" in fields
      || Object.keys(SURFACE_FIELDS).some((key) => key in fields)) {
      touchWeave();
      if ("wavelength" in fields) setSelectedWavelengthFollows(false);
      for (const [key, id] of Object.entries(SURFACE_FIELDS)) {
        if (!(key in fields)) continue;
        // The pattern stores multipliers, the form fields hold changes from 1.
        const relative = key.endsWith("_lobes") || key.endsWith("_coves");
        setControlValue(id, relative ? fields[key] - 1 : fields[key]);
      }
      if ("rotate_design" in fields || fields.rotate_deg === 0) {
        setSelectedRotateDesign(fields.rotate_design === true && !!numberValue("#weaveWaveRotate", 0));
      }
      if ("flow_lobes" in fields || "flow_coves" in fields || "extrusion_phase_offset" in fields)
        armAutomaticFlowColor();
      if (ratio !== undefined) {
        const amount = ratio >= 1 ? ratio - 1 : 1 - 1 / ratio;
        setControlValue("#weaveStretchAmount", amount);
      }
    }
    // Band spacing is independent of the rotation, twist and wavelength.
    // Overlay it directly so toggling preserves a loaded pattern's precision.
    if ("band_spacing_mm" in fields) {
      forgetWeaveView(S.selectedWeave);
      const record = chosenExtraWeave();
      if (!record) S.bandSpacingMm = S.rotateDesign ? fields.band_spacing_mm : null;
      else writeBandSpacing(record.entry.settings, fields.band_spacing_mm,
        record.live ? numberValue("#weaveWaveRotate", 0) : undefined);
    }
    if (on !== undefined) $("#weaveUseWeave").checked = Boolean(on);
    if (hold !== undefined) $("#weaveHoldWaveCount").checked = Boolean(hold);
    if ("layer_skip_enabled" in fields) $("#weaveLayerSkipEnabled").checked = Boolean(fields.layer_skip_enabled);
    for (const [key, id] of Object.entries(SURFACE_LAYERS)) {
      if (key in fields) setControlValue(id, fields[key]);
    }
    if (hold !== undefined || on !== undefined || WEAVE_RHYTHM_KEYS.some((key) => key in fields))
      writeChosenWeaveSwitches();
  }

  function editSurface(changes, dragging = false) {
    const selected = S.selectedWeave;
    if (!weaveHistoryGestureActive) commitPendingWeaveEdit();
    weaveHistoryGestureActive = true;
    try {
      for (const { fields, index = selected } of changes) surfaceChange(fields, index);
      if (selected !== S.selectedWeave) selectWeave(selected);
      beginMetric();
      // The surface editor draws its own controls while dragging. Refresh
      // the underlying panel once, with the committed values.
      if (dragging && window.claylineSurfaceEditor?.isOpen?.()) window.claylineSurfaceEditor.notify();
      else {
        syncControls();
        drawAllEditors();
      }
      scheduleModulation(dragging ? "drag" : "settle");
    } finally {
      if (!dragging) commitWeaveStep();
    }
  }

  // The Images window borrows this document too. Artwork bytes stay here,
  // separate from the lightweight values used to refresh the inspector.
  function surfaceImages() {
    return {
      index: S.selectedImage,
      entries: S.images.map((image) => {
        const { data_base64, ...settings } = {
          ...newImage(null), repeat_size_mode: "manual", skew_deg: 0, keep_proportions: false, ...image,
        };
        return {
          ...settings, track: surfaceTrack(settings.extrusion), trackFlat: curveIsFlat(settings.extrusion),
          uploaded: Boolean(data_base64), laidHeight: imageLaidHeight(image),
          size: imagePictureSize(image),
        };
      }),
    };
  }

  function editImage(fields, dragging = false, index = S.selectedImage) {
    const image = S.images[index];
    if (!image) return;
    commitPendingWeaveEdit();
    weaveHistoryGestureActive = true;
    try {
      for (const [key, value] of Object.entries(fields)) {
        writeImageValue(image, key, value);
      }
      if (!dragging) syncImages();
      imageChanged(dragging ? "drag" : "settle");
    } finally {
      if (!dragging) commitWeaveStep();
    }
  }

  const imageEditor = Object.freeze({
    read: surfaceImages,
    edit: editImage,
    select: selectImage,
    remove: removeImage,
    catalogue: () => S.imageCatalogue,
    choose: chooseCatalogueImage,
    browse: openImageGallery,
    closeGallery: closeImageGallery,
    preview: () => imagePreviewBitmap,
    upload(file, add, stillWanted) {
      return add
        ? addPictureImage(file, { stillWanted, center: true })
        : replaceImagePicture(file, chosenImage(), stillWanted);
    },
    fitWall() {
      const size = window.claylineTessellations?.wallPrintedSize?.();
      return size && fitImageToWall(S.selectedImage, size.width_mm, size.height_mm);
    },
    bindFlow: (canvas) => bindCurveEditor(canvas, "extrusion", true),
    flowPreset: setImageFlowPreset,
  });

  const surfaceEditor = Object.freeze({
    ready: surfaceStarted,
    patterns: surfacePattern,
    images: imageEditor,
    shapes: () => Object.entries(WAVE_PRESETS).map(([name, points]) => ({
      name, sharp: WAVE_PRESET_SHARPNESS[name] || 0, wave: clonePoints(points),
    })),
    curve: waveCurveValues,
    bindWave: (canvas) => bindCurveEditor(canvas, "wave"),
    bindFlow: (canvas) => bindCurveEditor(canvas, "extrusion"),
    async flowPreset(name) {
      commitPendingWeaveEdit();
      beginMetric();
      await setExtrusionPreset(name);
      commitWeaveStep();
    },
    textures: () => Array.from(S.textures.values(), ({ slug, label, description }) => (
      { slug, label, description }
    )),
    // Follow the form borrows only the measured depth response. Applying
    // the full fitted pattern would also replace the wave and print mode.
    edgeBoost() {
      const settings = S.textures.get("edge-boost")?.pattern.settings;
      if (!settings) return null;
      const { follow_lobes, follow_coves } = settings;
      return { follow_lobes, follow_coves };
    },
    async texture(slug) {
      const row = S.textures.get(slug);
      if (!row) return;
      commitPendingWeaveEdit();
      await applyTexturePreset(row);
      commitWeaveStep();
    },
    autoSpacing() {
      // Like a typed spacing, Auto is a deliberate edit. Otherwise a pattern
      // restored by Undo can override the new value in the backing control.
      touchWeave();
      $("#weaveWavelengthFollow").click();
      commitWeaveStep();
    },
    traceFlowRange,
    transform: (action) => transformChosenWave(action, surfacePattern().track),
    noise: requestNoisePreset,
    edit: editSurface,
    drop: setDroppedFile,
    select: selectWeave,
    add() { addWeave(); commitWeaveStep(); },
    remove() { removeWeave(); commitWeaveStep(); },
    slice: runSlice,
    ensureSlice: ensureEditorSlice,
    model: () => ({
      name: S.file?.name, mesh: S.mesh?.preview, slice: S.slice?.centerline,
      height: S.lastDims?.height,
      span: S.lastDims && Math.max(S.lastDims.width, S.lastDims.depth),
      imageWrap: S.imageFits[S.selectedImage]?.reference_circumference_mm,
      trace: S.exactResult?.trace,
      draft: S.editorDraft || S.lastTrace,
      surfaceOnly: !!S.editorDraft,
      layers: printedLayerCount(),
      layer: numberValue("#weaveLayerHeight", 1.5), bead: numberValue("#weaveBeadWidth", 5),
      open: S.lastLayersOpen === true || modelIsWallTile(), tile: modelIsWallTile(),
      tileWallCounts: tileWallCounts(),
      busy: S.busy, waiting: Boolean(S.restoreAwaitingModel),
    }),
  });

  // The live agent reads the same exact trace as the scrubber. S.result may
  // still be showing a rough pass or the path from before the last edit.
  function automationExportable(result) {
    return Boolean(result?.exportable && result.result_id && !result.finalizing
      && !$("#weaveDownloadButton").disabled && S.timers.mesh === null);
  }

  function inspectWeave() {
    const result = S.exactResult;
    const placing = Boolean(meshUploadPromise || S.timers.mesh !== null || S.restoreRebuilding);
    const working = Boolean(placing || S.controllers.slice || S.busy || (S.slice && S.timers.settle !== null));
    const status = $("#weaveResponseState");
    const error = working ? null
      : !$("#weaveErrorState").hidden ? $("#weaveErrorMessage").textContent
      : status.classList.contains("is-error") ? status.textContent : null;
    const finalized = result?.finalizing === false;
    const exportable = automationExportable(result);
    const phase = placing ? "placing" : error ? "error"
      : S.controllers.slice ? "slicing"
      : working && result?.finalizing ? "finalizing"
      : working ? "checking" : exportable ? "ready"
      : S.slice ? "sliced" : S.mesh ? "placed" : "empty";
    const warnings = result ? pathWarnings(result) : (S.slice?.warnings || S.mesh?.warnings || []);
    const totals = result?.report?.totals || {};
    const metrics = {};
    for (const key of ["layer_count", "stroke_count", "travel_count", "estimated_print_time_seconds",
      "clay_volume_mm3", "wet_weight_g", "total_stack_height_mm", "print_path_mm", "travel_path_mm"]) {
      if (Number.isFinite(totals[key])) metrics[key] = totals[key];
    }
    return {
      name: S.file?.name || null,
      dimensions_mm: S.mesh && !placing ? S.lastDims : null,
      sliced: Boolean(S.slice),
      layer_count: S.slice?.stats?.slice?.layer_count ?? 0,
      busy: working, phase, error,
      quality: result?.quality || (S.quality === "drag" && S.slice && working ? "drag" : null),
      timing_ms: {
        mesh: S.mesh?.timing_ms || null,
        slice: S.slice?.timing_ms || null,
        geometry: result?.geometry_timing_ms || result?.timing_ms || null,
        finalize: finalized ? result.timing_ms : null,
      },
      warning_count: warnings.length,
      warnings: warnings.slice(0, 50).map((item) => ({
        code: item.code?.value ?? item.code ?? null,
        message: typeof item === "string" ? item : item.message,
      })),
      finalized, exportable,
      move_count: result?.trace?.moves?.length || 0,
      metrics,
    };
  }

  function weaveMovePage({ start = 1, count = 200, layer = null, floor_only = false }) {
    const result = S.exactResult;
    if (!result?.geometry_exact || !result.trace) throw new Error("No current exact print path.");
    if (!Number.isSafeInteger(start) || start < 1 || !Number.isInteger(count) || count < 1 || count > 2000
      || (layer !== null && (!Number.isSafeInteger(layer) || layer < 1)) || typeof floor_only !== "boolean") {
      throw new Error("Use positive motion and layer numbers, count 1–2000 and a boolean floor_only.");
    }
    const { moves, meta } = result.trace;
    const labels = meta.layer_labels || [];
    const roles = moves[0]?.length > 9;
    const rows = [];
    const floors = new Map();
    let next = null;
    // A filtered page keeps the original motion numbers, G-code line numbers
    // and lengths. Even a filtered-out move is the start of the following one.
    for (let i = start - 1; i < moves.length; ++i) {
      const move = moves[i];
      const pass = move[4] + 1;
      if (layer !== null && layer !== pass) continue;
      const label = labels[move[4]] || null;
      const role = roles ? move[9] : (label?.startsWith("bottom ") ? "floor" : "wall");
      if (floor_only && role !== "floor") continue;
      if (rows.length === count) { next = i + 1; break; }
      const from = i ? moves[i - 1] : meta.start;
      const length = from ? Math.hypot(move[0] - from[0], move[1] - from[1], move[2] - from[2]) : null;
      rows.push([i + 1, move[0], move[1], move[2], ["travel", "deposit", "tail"][move[3]],
        pass, label, role, move[8], length, result.gcode_line_map?.[i] ?? null]);
      if (role === "floor" && move[3] === 1) {
        const floor = floors.get(pass) || { layer: pass, label, deposits: 0, longest_mm: 0 };
        floor.deposits++;
        if (length > floor.longest_mm) {
          floor.longest_mm = length;
          floor.motion = i + 1;
          floor.from = from.slice(0, 3);
          floor.to = move.slice(0, 3);
        }
        floors.set(pass, floor);
      }
    }
    return {
      columns: ["motion", "x_mm", "y_mm", "z_mm", "kind", "layer", "label", "role",
        "flow_multiplier", "length_mm", "gcode_line"],
      moves: rows, start, next_start: next, total_moves: moves.length, finalized: !result.finalizing,
      role_source: roles ? "deposition_role" : "layer_label",
      floors: [...floors.values()], floor_summary_scope: "page",
    };
  }

  const isSettingsObject = (value) => value !== null && typeof value === "object" && !Array.isArray(value);

  // Merge records, replace arrays as a whole. Use the snapshot for the shape
  // of studio settings. The pattern has its own versioned validator in the
  // engine, including fields absent from a plain weave (images, extra weaves).
  function mergeSettingsPatch(base, patch, path = "") {
    if (!isSettingsObject(patch)) throw new Error(`Expected an object for ${path || "patch"}.`);
    const next = { ...base };
    for (const [key, value] of Object.entries(patch)) {
      const name = path ? `${path}.${key}` : key;
      const pattern = path === "pattern" || path.startsWith("pattern.");
      if (["__proto__", "prototype", "constructor"].includes(key)
          || (!pattern && !Object.hasOwn(next, key))) throw new Error(`Unknown setting ${name}.`);
      if (name === "export.lead_in" && value === null) {
        delete next.lead_in;
        continue;
      }
      const old = next[key];
      if (isSettingsObject(old) || (pattern && isSettingsObject(value))) {
        next[key] = mergeSettingsPatch(old, value, name);
      } else {
        const nullable = ["placement.scale", "placement.fit_height", "export.start_charge_e",
          "support_settings.repeated_curtains.top_height_mm"].includes(name);
        if (!pattern && !(nullable && value === null) && (nullable ? !Number.isFinite(value)
          : (typeof value !== typeof old || Array.isArray(value) !== Array.isArray(old)
            || (typeof old === "number" && !Number.isFinite(value))))) {
          throw new Error(`Invalid value for ${name}.`);
        }
        next[key] = value;
      }
    }
    return next;
  }

  async function weaveSettingsPatch(current, patch) {
    if (!isSettingsObject(patch)) throw new Error("Expected a settings patch.");
    const { pattern, pattern_json, ...fields } = patch;
    if (pattern !== undefined && pattern_json !== undefined) throw new Error("Choose pattern or pattern_json.");
    if (pattern_json !== undefined && typeof pattern_json !== "string") throw new Error("Expected a JSON string.");
    const base = {
      ...current,
      slice: { top_layer: "nearest", hollows: "keep", ...withParkedRange(current.slice) },
      export: { keep_clay_flowing: true, ...current.export },
    };
    if (fields.export?.lead_in !== undefined && !base.export.lead_in) base.export.lead_in = { laps: 2, clearance_mm: 15 };
    if (fields.support_settings && !base.support_settings) base.support_settings = supportSettings();
    const next = mergeSettingsPatch(base, fields);
    const { placement: p, slice: s, export: e, support_settings: supports } = next;
    if (next.schema !== current.schema || s.range_total !== base.slice.range_total
        || e.reproducible !== true || e.filename !== "") throw new Error("Cannot change generated fields.");
    if (fields.placement?.fit_height != null && fields.placement.scale === undefined) p.scale = null;
    if (fields.placement?.scale != null && fields.placement.fit_height === undefined) p.fit_height = null;
    if (!["z", "y"].includes(p.up_axis) || [p.scale_x, p.scale_y, p.scale_z].some(n => n < 0.0001)
        || [p.scale, p.fit_height].some(n => n !== null && n < 0.0001)
        || (p.scale !== null && p.fit_height !== null)) throw new Error("Invalid mesh placement.");
    const profile = S.profiles.get(s.profile);
    if (!profile?.nozzle_diameters?.includes(s.nozzle)) throw new Error("Unknown printer or nozzle size.");
    if (s.layer_height < 0.1 || s.first_layer_height < 0.1 || s.bead_width < 0.1 || s.sample_spacing < 0.05
        || !["nearest", "below"].includes(s.top_layer) || !["keep", "ignore"].includes(s.hollows)
        || ![s.range_from, s.range_to].every(n => Number.isInteger(n) && n > 0)
        || (s.range_enabled && (s.range_from > s.range_to || (s.range_total && s.range_to > s.range_total)))) {
      throw new Error("Invalid slice dimensions or layer range.");
    }
    const lead = e.lead_in;
    if (e.flow_multiplier < 0.5 || e.flow_multiplier > 1.5 || e.start_charge_e < 0
        || (lead && (!Number.isInteger(lead.laps) || lead.laps < 1 || lead.laps > 10
          || lead.clearance_mm <= 0 || lead.clearance_mm > 100))) throw new Error("Invalid extrusion or lead-in.");
    if (supports && (supports.metric !== "unsupported_bead_width_v1" || supports.placements.length > SUPPORT_CURTAIN_LIMIT
        || supports.placements.some(row => !isSettingsObject(row) || !row.id || !row.origin)
        || [supports.max_unsupported_fraction, supports.base_max_unsupported_fraction,
          supports.curtain_max_unsupported_fraction].some(n => n < 0 || n > 1))) {
      throw new Error("Invalid support settings.");
    }
    if (fields.slice?.range_from !== undefined || fields.slice?.range_to !== undefined) s.range_auto_island_stop = false;
    for (const [field, follow] of [["layer_height", "layer_height_follows_nozzle"],
      ["first_layer_height", "first_layer_follows"], ["bead_width", "bead_width_follows_nozzle"],
      ["sample_spacing", "sample_spacing_auto"]]) {
      if (fields.slice?.[field] !== undefined && fields.slice[follow] === undefined) s[follow] = false;
    }
    if (s.nozzle !== current.slice.nozzle) {
      if (s.layer_height_follows_nozzle) s.layer_height = derivedLayerHeight(s.nozzle);
      if (s.bead_width_follows_nozzle) s.bead_width = s.nozzle;
    }
    if (s.first_layer_follows && s.layer_height !== current.slice.layer_height) s.first_layer_height = s.layer_height;
    const changes = pattern_json === undefined ? pattern : JSON.parse(pattern_json);
    if (changes !== undefined || s.bead_width !== current.slice.bead_width) {
      const draft = mergeSettingsPatch(JSON.parse(current.pattern_json), changes === undefined ? {} : changes, "pattern");
      if (changes?.settings?.wavelength_follows_nozzle !== undefined) {
        s.wavelength_follows_nozzle = changes.settings.wavelength_follows_nozzle;
      } else if (changes?.settings?.wavelength !== undefined && fields.slice?.wavelength_follows_nozzle === undefined) {
        s.wavelength_follows_nozzle = false;
      }
      draft.settings.wavelength_follows_nozzle = s.wavelength_follows_nozzle;
      if (s.wavelength_follows_nozzle && s.bead_width !== current.slice.bead_width) {
        draft.settings.wavelength = derivedWavelength(s.bead_width);
      }
      const checked = await canonicalPatternRequest(draft, { defer_path: true }, { withoutSlice: true });
      next.pattern_json = checked.pattern.canonical_json;
    }
    next.schema = weaveSettingsSchemaFor(next.pattern_json, supports);
    if (!validWeaveSettings(next)) throw new Error("Invalid Mesh Mode settings.");
    return next;
  }

  async function configureWeave(patch) {
    if (weaveHistoryGestureActive || !weaveStateWriter || S.restoreRebuilding || meshUploadPromise
        || S.timers.mesh !== null || S.controllers.slice) {
      throw new Error("Finish the current model edit or slice before changing settings.");
    }
    const file = S.file;
    const current = weaveSettingsSnapshot();
    const slice = S.slice;
    const next = await weaveSettingsPatch(current, patch);
    if (S.file !== file || S.slice !== slice || S.activeMode !== "weave" || weaveHistoryGestureActive
        || S.controllers.slice || S.timers.mesh !== null || meshUploadPromise
        || JSON.stringify(weaveSettingsSnapshot()) !== JSON.stringify(current)) {
      throw new Error("The job changed while validating settings. Read its settings again.");
    }

    // Keep one undo step. A placed model stays unsliced, but editing an
    // existing sliced job always checks a fresh path at the new settings.
    commitPendingWeaveEdit();
    window.clearTimeout(S.timers.modulate);
    cancelPendingSettle();
    invalidateExact();
    if (S.mesh && !$("#weaveErrorState").hidden) showWeaveState("active");
    function land(action) {
      beginMetric();
      if (action === "mesh") {
        const pending = uploadMesh({ fromHistory: true });
        const sequence = S.sequence.mesh;
        if (slice) pending.then(() => {
          if (sequence === S.sequence.mesh && S.mesh && !S.slice && S.timers.mesh === null) runSlice();
        });
      } else if (action === "slice" || (slice && !S.slice)) {
        invalidateSlice();
        if (slice && S.mesh) runSlice();
      } else if (slice) {
        scheduleModulation("settle");
      }
    }
    weaveStateWriter.suspend(() => applyWeaveSettings(next, { settle: true, land }));
    commitWeaveStep();
    return inspectWeave();
  }

  async function weaveAutomation(request) {
    if (S.activeMode !== "weave") throw new Error("Switch to Mesh Mode first.");
    switch (request.action) {
      case "inspect": return inspectWeave();
      case "settings": return { settings: weaveJobSettings(), sliced: Boolean(S.slice) };
      case "configure": return configureWeave(request.patch);
      case "slice":
        if (!S.mesh || S.timers.mesh !== null || meshUploadPromise) throw new Error("Place a model before slicing.");
        if (S.controllers.slice) throw new Error("The form is already being sliced.");
        window.clearTimeout(S.timers.modulate);
        cancelPendingSettle();
        beginMetric();
        runSlice();
        return inspectWeave();
      case "stop":
        if (S.controllers.slice) invalidateSlice();
        else if (S.slice && (S.busy || S.timers.settle !== null)) stopCheck();
        return inspectWeave();
      case "moves": return weaveMovePage(request);
      case "gcode": {
        const result = S.exactResult;
        if (!automationExportable(result)) throw new Error("No current finalized G-code.");
        const response = await fetch(API.gcode(result.result_id));
        if (!response.ok) throw new Error(errorMessage(await response.json().catch(() => ({})), response));
        const text = await response.text();
        if (S.exactResult !== result || !automationExportable(result)) throw new Error("The print path changed.");
        return { name: normalizedWeaveGcodeName(result.filename || "clayline-weave.gcode"), text };
      }
      case "mesh": {
        const file = S.file;
        if (!file) throw new Error("No model is loaded.");
        const bytes = new Uint8Array(await file.arrayBuffer());
        if (S.file !== file) throw new Error("The model changed.");
        // Encode whole triples in bounded chunks to avoid a large argument list.
        const chunks = [];
        for (let i = 0; i < bytes.length; i += 24576) {
          chunks.push(btoa(String.fromCharCode(...bytes.subarray(i, i + 24576))));
        }
        return { name: file.name, base64: chunks.join("") };
      }
      case "copy": {
        const codec = projectCodec();
        if (!codec || !S.file) throw new Error("No project is available to copy.");
        const name = `${suggestedWeaveProjectName()}${PROJECT_SUFFIX}`;
        return { name, blob: await writeWeaveProject(codec) };
      }
      default: throw new Error("Unknown Mesh Mode action.");
    }
  }

  window.claylineWeaveMode = Object.freeze({
    automation: weaveAutomation,
    surface: surfaceEditor,
    activate: () => activateMode("weave"),
    activateTiles: () => activateMode("tiles"),
    open: () => $("#weaveFileInput").click(),
    exportGcode: downloadGcode,
    exportMesh: downloadMesh,
    exportDesignedSurface: downloadDesignedSurface,
    importMesh: desktopImportMesh,
    openWallTile,
    wallTileRequests,
    wallPattern,
    meshSurfaceName,
    copyMeshSurface() {
      if (!meshSurfaceName() || S.activeMode !== "tessellations") return false;
      // Band spacing measures height up a pot. The wall uses the saved
      // angle and wavelength, leaving the original mesh recipe intact.
      const pattern = cloneJson(formSurface.pattern);
      for (const weave of [pattern, ...(pattern.extra_weaves || [])]) delete weave.settings.band_spacing_mm;
      showSurface({ ...formSurface, pattern, scope: null });
      return true;
    },
    clearWallSurface() {
      if (!window.claylineWallStudio || !startWeaves || S.activeMode !== "tessellations") return;
      showSurface({ pattern: startWeaves });
    },
    // Which Weave and which Image their panels show now, for the wall's
    // Amplitude sliders (requested 2026-12-07).
    wallSelection: () => ({ weaves: S.selectedWeave, images: S.selectedImage }),
    // The wall tile whose own Weaves and Images are in the panels, and each
    // one's choice for it (requested 2026-12-09), or null.
    tileHeld: () => (heldTile()
      ? { name: S.tileHeld.name, lays: S.tileHeld.lays ? cloneJson(S.tileHeld.lays) : null }
      : null),
    // The printer a Tessellations wall is drawn for (requested 2026-12-06).
    printerSettings,
    // What its clay and printing time are worked out from (requested 2026-12-07).
    wallClaySettings,
    // The wall's own Inside, Supports and Vase mode in Mesh Mode's controls
    // (requested 2026-12-08).
    insideNow,
    insideFor,
    lendInside,
    returnInside,
    // A wall file (requested 2026-12-08): Mesh Mode's whole snapshot as the
    // wall is saved with it, checked as a project's is, the printer a
    // snapshot asks for, and what opening the file puts back. Opening shows
    // the wall first.
    wallSnapshot: () => (wallStepReading ? wallStepRead : weaveSettingsSnapshot()),
    validSettings: (snapshot) => validWeaveSettings(snapshot),
    printerOf,
    takeWallSettings,
    // The wall's Undo, Redo and Reset (requested 2026-12-09).
    wallWeaves,
    readWallStep,
    keepWallPictures,
    takeWallStep,
    takeWallStart,
    activateWall: () => activateMode("tessellations"),
    // A wall tile's own Weaves and Images go back to its own wall before a
    // wall file puts another wall in its place (requested 2026-12-09).
    giveTileBack: () => giveTileBack(),
    // How far the weave on screen's wave reaches in and out, as shares of its
    // Amplitude, for the wall's line beside Amplitude (requested 2026-12-08).
    // The wave never passes its own points between them.
    waveReach: () => {
      const values = S.wave.map((point) => Number(point.value)).filter(Number.isFinite);
      return values.length
        ? { low: Math.min(0, ...values), high: Math.max(0, ...values) }
        : { low: 0, high: 0 };
    },
    importPrintFile: desktopImportPrintFile,
    saveProject: saveWeaveProject,
    projectRevision,
    openProject: openWeaveProject,
    projectSaveResult: weaveProjectSaveResult,
    projectStatus: setWeaveProjectStatus,
    state: () => ({ mesh: Boolean(S.mesh), slice: Boolean(S.slice), exact: Boolean(S.exactResult) }),
    historyState: () => weaveHistory?.state(),
    undo: undoWeaveSettings,
    redo: redoWeaveSettings,
    commitPending: commitPendingWeaveEdit,
    // Images for a Tessellations wall (requested 2026-12-06).
    addPictureImage,
    fitImageToWall,
    refitWallImages,
  });

  window.addEventListener("pagehide", () => {
    Object.keys(S.controllers).forEach(abortStage);
    Object.values(S.timers).forEach(window.clearTimeout);
  });

  initialise();
})();
