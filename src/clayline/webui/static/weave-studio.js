"use strict";
(() => {
  const wallMode = window.claylineTessellations,
    app = window.claylineDesktop;
  const api = window.claylineWeaveMode.surface,
    pictures = api.images,
    tiles = wallMode.surface,
    drawing = window.claylineSurfaceDrawing;
  const el = (id) => document.getElementById(id);
  const host = document.createElement("div");
  document.documentElement.style.setProperty("--flow-gradient", window.claylineFinish.flowGradient);
  host.id = "weaveEditor";
  host.hidden = true;
  const root = host.attachShadow({ mode: "open" });
  const $ = (id) => root.getElementById(id);
  function stylesheet(target, href) {
    return new Promise((resolve, reject) => {
      const style = document.createElement("link");
      style.rel = "stylesheet";
      style.href = href;
      style.onload = resolve;
      style.onerror = reject;
      target.prepend(style);
    });
  }
  // Only static markup is installed here. Filenames, project messages and
  // planner responses are user data and must be escaped or set as text.
  host.setAttribute("role", "dialog");
  host.setAttribute("aria-label", "Edit Weaves");
  host.setAttribute("aria-modal", "true");
  root.innerHTML = `<header class="editor-head">
<div class="title"><span id="editorMark"></span><strong id="editorKind">Weaves</strong><span id="editorTarget"></span></div>
<div class="actions"><button id="editorundo" data-a="undo" aria-label="Undo" title="Undo (⌘Z)"></button>
<button id="editorredo" data-a="redo" aria-label="Redo" title="Redo (⇧⌘Z)"></button>
<button id="finishEditor" data-a="done">Done</button></div>
</header>
<main>
<aside id="left" aria-label="Starting points and weaves">
<div class="head"><h2>Starting points</h2></div>
<div id="weaveStarts"><div id="looks" class="looks"></div>
<p class="hint explain">Choose a look for the selected weave. Your other weaves stay as they are.</p>
</div>
<div id="artStarts" hidden>
  <div id="artLooks" class="looks"></div>
  <p class="hint explain" id="artHelp"></p>
  <button id="artBrowse" data-a="browse">Browse images…</button>
  <input type="file" id="artPicker" hidden>
</div>
<div class="divider"></div>
<div class="head"><h2 id="stackTitle">Weaves</h2><button class="text" id="add" data-a="add">+ Add weave</button></div>
<div id="stack"></div>
<div id="project">
 <div id="fileName"></div>
 <p class="hint" id="fileInfo"></p>
 <button id="fileAction" data-a="load" class="text">Open model…</button>
</div>
</aside>
<section id="stage" aria-label="Interactive surface preview">
<div class="views between"><div class="tabs" id="views"></div><button class="compare" id="compare" data-a="compare"></button></div>
<div id="progress" role="status" hidden></div>
<div id="toast" role="status" hidden></div>
<div class="viewport" id="port"><div id="shadow"></div><canvas aria-label="Drag or use arrow keys to turn. Shift-drag to pan, scroll to zoom, double-click to reset." id="model" tabindex="0"></canvas><canvas id="sheet" class="sheet" hidden></canvas>
<div id="empty" hidden></div></div>
<div id="caption" class="caption"></div>
<button id="inspect" class="inspect" data-a="inspect"></button>
<div class="viewActions" id="cam"></div>
</section>
<aside id="right" aria-label="Weave settings"></aside>
</main>`;
  document.querySelector(".app-header").after(host);
  const styled = stylesheet(root, "/static/weave-studio.css");
  const shellStyled = stylesheet(document.head, "/static/weave-navigation.css");
  const reenter = document.createElement("button");
  reenter.id = "weaveEditorButton";
  reenter.type = "button";
  const imageButton = document.createElement("button");
  imageButton.id = "imageEditorButton";
  imageButton.type = "button";
  const esc = (t) =>
    String(t ?? "").replace(
      /[&<>"']/g,
      (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch],
    );
  const { sin, cos, abs, max, min, PI, round, floor } = Math,
    TAU = 2 * PI;
  const clamp = (x, l, h) => min(h, max(l, x)),
    frac = (x) => x - floor(x);
  const wave = drawing.wave;
  const names = {
    sine: "Sine",
    triangle: "Triangle",
    sawtooth: "Sawtooth",
    "rounded-square": "Rounded",
    pulse: "Pulse",
    square: "Square",
    scallop: "Scallop",
    steps: "Steps",
    double: "Double",
    flat: "Flat",
  };
  const profiles = Object.fromEntries(api.shapes().map((a) => [names[a.name], a]));
  const modes = ["off", "linear", "log", "cyclic"];
  const mode = (value) => max(0, modes.indexOf(value));
  const show = (n) => Number(n.toFixed(3));
  const units = window.claylineUnits;
  const lengthText = (mm) => show(units.fromMm(mm)) + " " + units.label();

  const symbols = {
    images: "M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2ZM3 16l5-5 5 5 3-3 5 5M17 9a1.5 1.5 0 1 1-3 0a1.5 1.5 0 1 1 3 0",
    invert: "M2 12H22 M6 9L12 2L18 9 M6 15L12 22L18 15Z M6 9H18",
    reverse: "M12 2V22 M9 6L2 12L9 18Z M15 6L22 12L15 18Z",
    pot: "M6 4C8 6 7 8 5 11S3 17 7 21H17C21 17 21 14 19 11S16 6 18 4M6 4C6 2 18 2 18 4S6 6 6 4Z",
    wall: "M2 4H22V20H2Z M2 12H22 M12 4V12 M8 12V20 M17 12V20",
    reset: "M4 11a8 8 0 1 1 2 7M4 4v7h7",
    check: "M4 13L9 18L20 6",
    next: "M9 5L16 12L9 19",
    back: "M15 5L8 12L15 19",
    plus: "M5 12H19 M12 5V19",
    minus: "M5 12H19",
    eye: "M2 12Q12 -3 22 12Q12 27 2 12Z M15 12A3 3 0 1 1 9 12A3 3 0 1 1 15 12Z",
    off: "M2 12Q12 -3 22 12Q12 27 2 12Z M4 3L20 21",
    fit: "M4 9V4H9 M15 4H20V9 M20 15V20H15 M9 20H4V15",
    compare: "M4 5H20V19H4Z M12 2V22 M7 8V16 M9 8V16",
    settings: "M4 6h5m4 0h7M4 12h9m4 0h3M4 18h3m4 0h9M13 6a2 2 0 1 1-4 0a2 2 0 1 1 4 0M17 12a2 2 0 1 1-4 0a2 2 0 1 1 4 0M11 18a2 2 0 1 1-4 0a2 2 0 1 1 4 0",
    rotate: "M7 7C-1 8 1 16 12 16C23 16 25 8 17 7 M10 12L14 16L10 20",
  };
  const ic = (name) =>
    '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + symbols[name] + '"/></svg>';
  symbols.down = "M6 9l6 6 6-6";
  const button = (a, label, on = null, classes = "", title = "") =>
    '<button class="' +
    classes +
    '" data-a="' +
    a +
    '"' +
    (on === null ? "" : ' aria-pressed="' + on + '"') +
    (title ? ' aria-label="' + title + '" title="' + title + '"' : "") +
    ">" +
    label +
    "</button>";
  function make(shape, depth, space, shift = 0, other = {}) {
    const def = profiles[shape] || profiles.Flat;
    const w = {
      shape,
      depth,
      space,
      shift,
      sharp: def.sharp,
      lean: 0,
      turn: 0,
      stretch: 0,
      ratio: 2,
      wideN: 3,
      swell: 0,
      fade: 0.65,
      axis: 0,
      flip: 0,
      softN: 2,
      twirl: 0,
      curl: 0.08,
      bendN: 1,
      on: true,
      hold: true,
      repeat: false,
      points: def.wave,
      ...other,
    };
    w.samples = drawing.table(w);
    return w;
  }
  const looks = [
    ["Flutes", make("Scallop", 2.2, 18)],
    ["Spiral", make("Sine", 2.4, 18, 0.1)],
    ["Basket", make("Rounded", 1.85, 23, 0.5)],
    ["Sway", make("Scallop", 2.65, 19, 0, { twirl: 3, curl: 0.07, bendN: 1 })],
    [
      "Fold",
      make("Triangle", 2.55, 24, 0.03, { sharp: 0.65, lean: 0.57, stretch: 3, wideN: 4, ratio: 2.7 }),
    ],
    ["Ripple", make("Double", 2.35, 24, -0.03, { swell: 3, fade: 0.85, softN: 3 })],
  ];

  let state = { wall: false, idx: 0, ws: [], images: 0 },
    model = null,
    wall = null,
    dims = null,
    viewer = null;
  let panel = "",
    plain = false,
    flowColors = true,
    flat = false,
    editing = null,
    raf = 0,
    renderFrame = 0,
    finish,
    toastTimer;
  const orbit = window.claylineNavigation.createOrbit($("model"), schedule);
  let signature = "",
    lastSlice = null,
    stagedKey = null,
    lastPaint = null;
  let lastSurface = "",
    activeFile = "";
  let images = false, adding = false, joins = false, uploading = false, session = 0;
  const art = window.claylineImageStudio({ api: pictures, $, button, ic, esc, range, infoRow, lengthText });
  const kind = () => images ? "images" : "weaves";
  const singular = () => images ? "Image" : "Weave";
  const layers = () => images ? state.artwork : state.ws;
  const active = () => layers()[state.idx],
    newImage = () => images && (!!adding || !active()),
    n = () => state.idx + 1;
  const focused = () => !host.hidden,
    wallVisible = () => focused() && app.currentMode() === "tessellations";
  const oneWay = (w) => w.axis && (w.swell === 1 || w.swell === 2);
  const noLoop = () => !model.open;
  function toast(t) {
    $("toast").textContent = t;
    $("toast").hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => ($("toast").hidden = true), 2450);
  }
  function svg(d, width = 112, height = 42, cls = "wave") {
    return (
      '<svg class="' +
      cls +
      '" viewBox="0 0 ' +
      width +
      " " +
      height +
      '" aria-hidden="true"><path d="' +
      d +
      '"/></svg>'
    );
  }
  function line(fn, W = 112, H = 42, cls = "wave") {
    let path = "";
    for (let i = 0; i <= 150; i++) {
      let t = i / 150;
      path +=
        (i ? "L" : "M") + (2 + (W - 4) * t).toFixed(2) + " " + (H / 2 - (H / 2 - 3) * fn(t)).toFixed(2);
    }
    return svg(path, W, H, cls);
  }
  function profile(w, width = 112, height = 42, css = "wave") {
    return line((t) => wave(w, t * 1.75), width, height, css);
  }
  const inputMap = {
    depth: "amplitude",
    space: "wavelength",
    bandSpacing: "band_spacing_mm",
    shift: "twist",
    turn: "rotate_deg",
    sharp: "wave_sharp",
    lean: "wave_lean",
    ratio: "stretch_ratio",
    wideN: "stretch_repeats",
    fade: "swell_amount",
    softN: "swell_repeats",
    curl: "twirl_amount",
    bendN: "twirl_repeats",
    lobes: "follow_lobes",
    coves: "follow_coves",
    flowLobes: "flow_lobes",
    flowCoves: "flow_coves",
    phase: "extrusion_phase_offset",
  };
  function recipe(w) {
    return {
      shape: profiles[w.shape].name,
      amplitude: w.depth,
      wavelength: w.space,
      twist: w.shift,
      wave_sharp: w.sharp,
      wave_lean: w.lean,
      rotate_deg: w.turn,
      rotate_design: !!(w.rotateDesign && w.turn),
      stretch_mode: modes[w.stretch],
      stretch_ratio: w.ratio,
      stretch_repeats: w.wideN,
      swell_mode: modes[w.swell],
      swell_axis: w.axis ? "round" : "up",
      swell_amount: w.flip ? -w.fade : w.fade,
      swell_repeats: w.softN,
      twirl_mode: modes[w.twirl],
      twirl_amount: w.curl,
      twirl_repeats: w.bendN,
      wave_on: true,
      hold_wave_count: w.hold,
    };
  }
  function readWeave(entry, index, documentState) {
    const raw = entry.settings;
    const s = index === documentState.index ? { ...documentState.selected, ...raw } : raw;
    const shape = names[entry.name] || (entry.name === "noise" ? "Noise" : "Custom");
    return make(shape, s.amplitude, s.wavelength, s.twist, {
      points: entry.wave,
      sharp: s.wave_sharp ?? 0,
      lean: s.wave_lean ?? 0,
      turn: s.rotate_deg ?? 0,
      rotateDesign: s.rotate_design === true,
      bandSpacing: !wall && !model.tile ? s.band_spacing_mm : null,
      stretch: mode(s.stretch_mode),
      ratio: s.stretch_ratio ?? 2,
      wideN: s.stretch_repeats || 3,
      swell: mode(s.swell_mode),
      fade: abs(s.swell_amount ?? 0.65),
      axis: +(s.swell_axis === "round"),
      flip: +(s.swell_amount < 0),
      softN: s.swell_repeats || 2,
      twirl: mode(s.twirl_mode),
      curl: s.twirl_amount ?? 0.08,
      bendN: s.twirl_repeats || 1,
      on: s.wave_on !== false,
      hold: s.hold_wave_count === true,
      auto: s.wavelength_follows_nozzle === true,
      ...effects(s, documentState.track, documentState.trackFlat),
      repeat: wall?.requested[index] === "same",
      decision: wall?.decisions?.[index] || null,
    });
  }
  function effects(s, track, trackFlat) {
    return {
      lobes: (s.follow_lobes ?? 1) - 1,
      coves: (s.follow_coves ?? 1) - 1,
      flowLobes: (s.flow_lobes ?? 1) - 1,
      flowCoves: (s.flow_coves ?? 1) - 1,
      track, trackFlat,
      phase: s.extrusion_phase_offset ?? 0,
      rhythm: {
        enabled: s.layer_skip_enabled === true,
        start: s.layer_skip_start ?? 0,
        on: s.layer_skip_on ?? 2,
        off: s.layer_skip_off ?? 2,
        end: s.layer_skip_end ?? 0,
        fadeIn: s.fade_in_layers ?? 0,
        fadeOut: s.fade_out_layers ?? 0,
      },
    };
  }
  function readImage(s, index) {
    return {
      ...s, ...effects(s, s.track, s.trackFlat),
      on: s.enabled !== false, depth: s.amplitude, scale: 100,
      repeat: wall?.requested[index] === "same", decision: wall?.decisions?.[index] || null,
    };
  }
  function readState() {
    const p = api.patterns();
    const artwork = images ? pictures.read() : null;
    const previous = model;
    model = api.model();
    // Keep the flow scale and the displayed path together while a new
    // calculation is in flight. Only model.trace is the checked result.
    model.previewTrace = model.trace || (model.slice && model.draft?.moves ? model.draft : null);
    if (model.previewTrace) model.flowRange = model.previewTrace === previous?.previewTrace
      ? previous.flowRange : api.traceFlowRange(model.previewTrace);
    const isWall = app.currentMode() === "tessellations";
    wall = isWall ? tiles.read(kind()) : null;
    if (model.slice !== lastSlice || !dims || model.layer !== dims.layer) {
      dims = drawing.dimensions(model.slice, model.layer);
      lastSlice = model.slice;
      stagedKey = {};
    }
    state = {
      wall: isWall,
      idx: artwork?.index ?? p.index,
      artwork: artwork?.entries.map(readImage),
      ws: p.entries.map((q, i) => readWeave(q, i, p)),
      limit: images ? 3 : p.limit,
      images: p.images,
    };
    const file = isWall ? wall.name : model.name;
    if (adding && adding !== state.images) adding = false;
    if (newImage()) panel = "";
    if (lastSurface !== app.currentMode() || activeFile !== file) {
      panel = "";
      plain = false;
      flowColors = true;
      flat = false;
      lastSurface = app.currentMode();
      activeFile = file;
      orbit.reset(isWall);
    }
    return JSON.stringify([
      p,
      artwork,
      isWall,
      model.name,
      model.open,
      model.tile,
      model.tileWallCounts,
      model.layers,
      surfaceSize(),
      units.label(),
      wall && [
        wall.shape,
        wall.depthGuide,
        wall.columns,
        wall.rows,
        wall.supports,
        wall.smooth,
        wall.requested,
        wall.skip,
        wall.skipReason,
        wall.decisions,
        wall.patternOn,
        wall.name,
      ],
    ]);
  }
  function fields(values, dragging = false, index = state.idx) {
    if (images) pictures.edit(values, dragging, index);
    else api.edit([{ index, fields: values }], dragging);
    if (wall && !dragging) tiles.commit();
  }
  function matches(w, look) {
    if (!w.on || w.shape !== look.shape) return false;
    const keys = ["depth", "space", "shift", "sharp", "lean", "turn", "stretch", "swell", "twirl"];
    if (w.stretch) keys.push("ratio", "wideN");
    if (w.swell) keys.push("fade", "axis", "softN");
    if (w.twirl) keys.push("curl", "bendN");
    return keys.every((k) => abs(w[k] - look[k]) < 0.00001);
  }

  const ranges = window.claylineSurfaceRanges;
  // An editing preference, not a change to a saved weave. A repeat fitted
  // to individual tiles still uses its own pitch and seam adjustments.
  let keepAngle = true;
  function wallPitch(w) {
    if (!wall || !w.shift || (w.repeat && !wall.smooth && !issue(w))) return null;
    return ranges.wallPitch(w, model.layer);
  }
  function spacingShown(w) {
    return (keepAngle && wallPitch(w)) || w.space;
  }
  const shiftText = (shift) => Number(shift.toFixed(6)) + " cycles";

  function range(...args) {
    return ranges.range(active(), ...args);
  }
  function infoRow(key, txt, detail, on) {
    return button(
      "panel:" + key,
      "<span>" + txt + "</span><span>" + detail + ic("next") + "</span>",
      null,
      "navrow" + (on ? " active" : ""),
    );
  }
  function updateLooks() {
    if (images) return art.selection(active(), newImage());
    root
      .querySelectorAll("#looks .look")
      .forEach((b, i) => b.setAttribute("aria-pressed", String(matches(active(), looks[i][1]))));
  }
  function displayLooks() {
    $("looks").innerHTML = looks
      .map(([name, w], i) =>
        button(
          "look:" + i,
          '<canvas id="l' +
            i +
            '" aria-hidden="true"></canvas><span>' +
            name +
            "</span><i>" +
            ic("check") +
            "</i>",
          false,
          "look",
        ),
      )
      .join("");
    redrawLooks();
  }
  function redrawLooks() {
    if (images) return;
    looks.forEach(([, w], i) => drawing.swatch($("l" + i), [w]));
  }
  // The same three studio modes stay in charge of the current document.
  let navigationReady = false;
  const saveIds = {
    tiles: "saveProjectButton",
    weave: "weaveSaveProjectButton",
    tessellations: "tessSaveProjectButton",
  };

  function installNavigation() {
    const header = document.querySelector(".app-header");
    const meta = header.querySelector(".header-meta");
    const brand = header.querySelector(".brand");
    brand.removeAttribute("href");
    brand.removeAttribute("aria-label");
    if (window.claylineWeavePreview) brand.querySelector("small").textContent = window.claylinePreviewName || "Mesh Preview";
    else brand.querySelector("small").remove();
    symbols.pencil = "M15 4l5 5M3 21l5-1 13-13a2 2 0 0 0 0-3l-1-1a2 2 0 0 0-3 0L4 16zM4 16l4 4";
    symbols.weaves = "M3 7c6-10 12 10 18 0M3 12c6-10 12 10 18 0M3 17c6-10 12 10 18 0";
    for (const [id, icon] of [
      ["tilesModeButton", "pencil"],
      ["weaveModeButton", "pot"],
      ["tessellationsModeButton", "wall"],
    ])
      el(id).insertAdjacentHTML("afterbegin", ic(icon));

    meta.insertAdjacentHTML(
      "afterbegin",
      '<div id="studioFiles"><button type="button" id="studioOpen" aria-expanded="false" aria-controls="studioMenu">Open' +
        ic("down") +
        '</button><div id="studioMenu" hidden>' +
        button("load", "") +
        button("openProject", "Open project…") +
        button("shapeMaker", "Shape Maker…") +
        button("gallery", "Drawing gallery…") +
        '</div><button type="button" id="studioSave" title="Save project…" aria-label="Save project…">Save</button></div>',
    );
    meta.append(reenter, imageButton);
    const files = el("studioFiles");
    const open = el("studioOpen");
    const menu = el("studioMenu");
    const isOpen = () => !menu.hidden;
    function toggleMenu(expanded) {
      const maker = el("weaveShapeMaker");
      const item = menu.querySelector('[data-a="shapeMaker"]');
      item.hidden = app.currentMode() !== "weave" || maker.hidden;
      item.textContent = maker.textContent;
      menu.hidden = !expanded;
      open.setAttribute("aria-expanded", String(expanded));
    }
    open.addEventListener("click", () => toggleMenu(!isOpen()));
    open.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowDown") return;
      e.preventDefault();
      toggleMenu(true);
      menu.querySelector("button:not([hidden])").focus();
    });
    header.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && isOpen()) {
        toggleMenu(false);
        open.focus();
        e.preventDefault();
      }
    });
    document.addEventListener("pointerdown", (e) => {
      if (!files.contains(e.target)) toggleMenu(false);
    });
    document.addEventListener("focusin", (e) => {
      if (!files.contains(e.target)) toggleMenu(false);
    });
    files.addEventListener("click", (e) => {
      const target = e.target.closest("button");
      if (!target || target === open) return;
      commit();
      toggleMenu(false);
      if (target === el("studioSave")) return app.saveProject();
      open.focus({ preventScroll: true });
      switch (target.dataset.a) {
        case "load":
          return app.open();
        case "openProject":
          return app.openProject();
        case "shapeMaker":
          return el("weaveShapeMaker").click();
        case "gallery":
          return app.openGallery();
      }
    });
    const observeSave = new MutationObserver(updateSave);
    for (const id of Object.values(saveIds)) {
      observeSave.observe(el(id), { attributes: true, attributeFilter: ["disabled", "title"] });
    }
    function launcher(button, name, id) {
      const label = "Edit " + name + "…";
      button.innerHTML = ic(name.toLowerCase()) + "<span><span class='editVerb'>Edit </span>" + name + "…</span>";
      button.setAttribute("aria-label", label);
      const quick = document.createElement("button");
      quick.type = "button";
      quick.id = id;
      quick.className = "secondary-button compact-button";
      quick.textContent = label;
      for (const target of [button, quick]) {
        target.setAttribute("aria-haspopup", "dialog");
        target.setAttribute("aria-controls", "weaveEditor");
        target.dataset.editor = name.toLowerCase();
        target.addEventListener("click", requestEditor);
      }
      return quick;
    }
    const quick = launcher(reenter, "Weaves", "weaveRailEditor");
    const imageQuick = launcher(imageButton, "Images", "imageRailEditor");
    const summary = document.createElement("div");
    summary.id = "imageSummary";
    el("weaveImagesPanel").before(imageQuick, summary);
    $("artPicker").accept = el("weaveImageFile").accept;
    const observeImages = new MutationObserver(updateImageSummary);
    observeImages.observe(el("weaveImageStrip"), { childList: true, attributes: true, subtree: true });
    window.claylineUnits.onChange(updateImageSummary);
    updateImageSummary();
    const inline = el("weaveStrip").closest(".weave-inline-controls");
    inline.before(quick, el("weaveFromPrintHint"));
    // Keep the shared document bindings alive, but take the old editors out
    // of the layout and the accessibility tree, even when a section reopens.
    for (const block of document.querySelectorAll(".weave-inline-controls, #weaveImagesPanel")) {
      block.hidden = true;
      block.inert = true;
    }
    // Match each original reset button's availability. Both share the
    // document camera, including when Clayline is inspecting a job.
    symbols.focusClay = "M4 10a6 6 0 1 0 12 0a6 6 0 1 0-12 0M15 15l6 6M7 10h6m-3-3v6";
    for (const id of ["fitButton", "weaveFitButton"]) {
      const reset = el(id);
      const frame = document.createElement("button");
      frame.type = "button";
      frame.className = "icon-button frame-piece";
      frame.innerHTML = ic("focusClay");
      frame.title = "Frame piece";
      frame.setAttribute("aria-label", frame.title);
      frame.addEventListener("click", () => window.claylineViewport3d?.framePiece());
      reset.before(frame);
      const syncFrame = () => {
        frame.hidden = reset.hidden;
        frame.disabled = reset.disabled;
      };
      syncFrame();
      new MutationObserver(syncFrame).observe(reset, {
        attributes: true,
        attributeFilter: ["hidden", "disabled"],
      });
    }

    $("editorMark").innerHTML = ic("weaves");
    $("editorundo").innerHTML = el("undoButton").innerHTML;
    $("editorredo").innerHTML = el("redoButton").innerHTML;
    const historyObserver = new MutationObserver(showHistory);
    for (const id of ["undoButton", "redoButton"]) {
      historyObserver.observe(el(id), { attributes: true, attributeFilter: ["disabled"] });
    }
    document.body.classList.add("preview-studio");
    navigationReady = true;
    updateNavigation();
  }
  let lastSummary = "";
  function updateImageSummary() {
    if (focused()) return;
    const html = art.rail(pictures.read().entries);
    if (html === lastSummary) return;
    el("imageSummary").innerHTML = lastSummary = html;
  }
  function updateSave() {
    const source = el(saveIds[app.currentMode()]);
    el("studioSave").disabled = source.disabled;
    el("studioSave").title = source.disabled ? source.title : "Save project…";
  }
  function updateNavigation() {
    if (!navigationReady) return;
    const mode = app.currentMode();
    const menu = el("studioMenu");
    menu.hidden = true;
    el("studioOpen").setAttribute("aria-expanded", "false");
    menu.querySelector('[data-a="load"]').textContent =
      mode === "weave" ? "Open model…" : mode === "tiles" ? "Add SVGs…" : "Open relief…";
    menu.querySelector('[data-a="gallery"]').hidden = mode !== "tiles";
    reenter.hidden = mode === "tiles";
    imageButton.hidden = mode === "tiles";
    imageButton.title = mode === "tessellations" ? "Edit the images on this wall" : "Edit the images on this model";
    reenter.title =
      mode === "tessellations" ? "Edit the weaves on this wall" : "Edit the weaves on this model";
    updateSave();
  }

  function modeChanged(mode) {
    if (!navigationReady) return;
    if (focused() && sourceMode !== mode) finishEditor();
    updateNavigation();
  }

  function cameraButtons() {
    $("cam").innerHTML =
      button("out", ic("minus"), null, "", "Zoom out") +
      button("home", ic("fit"), null, "", "Reset view (double-click or 0)") +
      button("in", ic("plus"), null, "", "Zoom in") +
      (panelBridge ? button("navigation", ic("settings"), null, "", "Navigation settings (⌘,)") : "");
  }
  function issue(w) {
    if (!wall || !w.repeat || !wall.patternOn || !w.on) return "";
    if (wall.smooth) return "smooth";
    if (!w.decision?.refused) return "";
    if (w.rotateDesign && w.turn) return "turned";
    if (w.twirl && w.curl && /twirl/i.test(w.decision.refused)) return "brick";
    if (w.stretch && w.turn && /stretch/i.test(w.decision.refused)) return "joint";
    if (w.swell && w.swell !== 3 && /swell/i.test(w.decision.refused)) return "fade";
    if (w.swell && /swell/i.test(w.decision.refused)) return "offset";
    return "other";
  }
  function sidebar() {
    updateLooks();
    $("add").disabled = layers().length >= state.limit;
    $("add").hidden = newImage();
    $("stack").innerHTML = layers()
      .map((w, i) => {
        const picked = i === state.idx && !newImage();
        const sub = !w.on
          ? "Hidden"
          : wall && w.repeat
            ? issue(w)
              ? "Repeat paused"
              : w.decision
                ? "Per tile"
                : "Checking…"
            : w.shape === "Flat" ? "No relief" : lengthText(w.depth);
        return (
          '<div class="layer ' +
          (picked ? "selected " : "") +
          (w.on ? "" : "off") +
          '">' +
          button(
            "edit:" + i,
            images ? art.layer(w, i) : profile(w, 62, 30) +
              '<span class="name"><strong>Weave ' +
              (i + 1) +
              "</strong><small>" +
              w.shape +
              " · " +
              sub +
              "</small></span>",
            picked,
          ) +
          button(
            "eye:" + i,
            ic(w.on ? "eye" : "off"),
            w.on,
            "visibility",
            (w.on ? "Hide " : "Show ") + singular().toLowerCase() + " " + (i + 1),
          ) +
          "</div>"
        );
      })
      .join("") || '<p class="hint">No images yet. Add up to three.</p>';
  }
  const variations = ["Off", "Gradual", "Quick start", "Repeating"];
  function alignment(w) {
    return [
      ["Aligned", 0],
      ["Spiral", 0.1],
      ["Stagger", 0.5],
    ]
      .map(([txt, v]) => {
        let path = "";
        for (let i = 0; i < 5; i++) {
          for (let j = 0; j < 4; j++) {
            let x = 4 + j * 12 + frac(i * v) * 12;
            path += " M" + x + " " + (4 + 5 * i) + "h6";
          }
        }
        return button("shift:" + v, svg(path, 56, 28) + txt, w.shift === v, "choice");
      })
      .join("");
  }
  function placement(w) {
    const paused = issue(w),
      applied = w.repeat && !paused;
    const note = wall.smooth
      ? "Graduated tile sizes need one pattern across the wall."
      : !applied
        ? "One continuous pattern spans all the tiles."
        : w.decision?.line || "Checking the joints…";
    return (
      '<div class="section"><div class="label">Apply to</div><div class="tabs" style="margin:9px 0">' +
      button("across", "Across wall", !applied) +
      button("repeat", "Repeat per tile", applied).replace(
        "<button ",
        wall.smooth ? "<button disabled " : "<button ",
      ) +
      '</div><p class="hint">' +
      esc(note) +
      "</p></div>"
    );
  }
  function notice(title, reason, buttons = "") {
    return (
      '<div class="notice" role="status"><strong>' +
      esc(title) +
      '</strong><p class="hint">' +
      esc(reason) +
      "</p>" +
      buttons +
      "</div>"
    );
  }
  function warning() {
    const w = active();
    if (wall && !wall.patternOn)
      return notice(
        "Weaves and images are off",
        "Turn them on to see this pattern on the wall.",
        button("pattern", "Show pattern"),
      );
    if (wall?.supports)
      return notice(
        "Choose a printable wall",
        "Supports fit the plain tiles. Turn them off to keep the patterned faces, or switch off the wall pattern to keep supports.",
        button("supports", "Turn off supports") + button("pattern", "Use plain tiles"),
      );
    if (!w) return "";
    if (!w.on)
      return notice(
        images ? "This image is hidden." : "This weave is hidden.",
        "It won’t appear on the surface.",
        button("eye:" + state.idx, images ? "Show image" : "Show weave"),
      );
    if ((w.shape === "Flat" || !w.depth) && panel !== "flow" && panel !== "rhythm")
      return notice(
        images ? "This image has no relief." : "This weave has no relief.",
        images ? "Increase the depth to see the artwork." : "Choose a shape and a depth to see the ridges.",
        button(
          w.shape === "Flat" ? "shape:Sine" : "raise",
          w.shape === "Flat" ? "Start with Sine" : "Set depth to " + lengthText(2),
        ),
      );
    if (!wall && noLoop() && oneWay(w))
      return notice(
        "Match the depth at the seam",
        "A one-way fade can’t meet itself around a closed pot.",
        button("axis:0", "Keep vertical") + button("axisloop", "Repeat around pot"),
      );
    const why = issue(w);
    if (!why || why === "smooth") return "";
    const fixes = {
      turned: button("fix:turn", "Set rotation to 0°"),
      brick: button("fix:twirl", "Turn off Twirl"),
      joint: button("fix:stretch", "Turn off Stretch") + button("fix:turn", "Set rotation to 0°"),
      fade: button("loop", "Repeat the depth change"),
      offset: button("fix:swell", "Turn off Swell"),
      other: "",
    };
    const reason =
      why === "brick"
        ? "Curved ridges (Twirl) can’t repeat where rows are offset. The pattern runs across the wall."
        : w.decision.refused;
    return notice("Tile repeat paused", reason, fixes[why] + button("across", "Keep across wall"));
  }

  // Use the same printed dimensions as Fit to wall. Before slicing a mesh
  // we can only estimate a lap from the size of the placed form.
  function surfaceSize() {
    const bead = model.bead > 0 ? model.bead : 5;
    if (wall) {
      const printed = wallMode.wallPrintedSize();
      return { bead, wide: printed?.width_mm || wall.size?.[0] || 0, tall: printed?.height_mm || wall.size?.[1] || 300 };
    }
    const wrap = model.slice ? (images && model.imageWrap) : PI * model.span;
    return { bead, wide: wrap || dims.wide, tall: model.height || dims.tall };
  }

  function inspector(w) {
    if (newImage()) return (state.images ? "" : warning()) + art.empty(state.images);
    const rhythm = w.rhythm;
    const tabs = [
      ["", images ? "Image" : "Wave", false],
      ["flow", "Clay flow", w.track !== "flat" || w.flowLobes || w.flowCoves],
      ["rhythm", "Skip & fade", rhythm.enabled || rhythm.fadeIn || rhythm.fadeOut],
    ];
    return (
      '<div class="sectionTitle"><div><div class="kicker">' +
      (state.wall ? "Tessellations" : model.tile ? "Wall tile" : "Mesh Mode") +
      ' &nbsp; / &nbsp; Surface</div><h1 class="serif">' + singular() + " " +
      n() +
      "</h1></div>" +
      (images || n() > 1 ? button("remove", "Remove") : "") +
      '</div><div class="tabs weaveTabs" role="group" aria-label="' + singular() + ' settings">' +
      tabs.map(([key, title, used]) =>
        button("panel:" + key, title, panel === key, used ? "inUse" : ""),
      ).join("") +
      "</div>" +
      warning() +
      (panel === "flow" ? flowPanel(w) : panel === "rhythm" ? rhythmPanel(w) :
        images ? (wall ? placement(w) : tilePlacement()) +
          art.panel(w, wall, surfaceSize()) : wavePanel(w))
    );
  }

  function depthVariationLabel(w) {
    if (w.swell !== 3) return variations[w.swell];
    const bands = w.softN === 1 ? "1 band" : w.softN + " bands";
    return bands + " · " + show(w.fade * 100) + "% shallower";
  }
  function wavePanel(w) {
    const tw = w.twirl;
    const place = state.wall ? placement(w) : tilePlacement();
    if (w.shape === "Flat")
      return (
        place +
        button("panel:shape", profile(w) + "<span>Choose shape</span>" + ic("next"), null, "profile") +
        '<p class="footer">Choose a wave to shape the relief. You can still vary clay flow on a flat surface.</p>' +
        (w.trackFlat ? "" : spacingPanel(w) + (w.bandSpacing ? "" : countControl(w)))
      );
    return (
      place +
      '<div class="between" style="margin-bottom:8px"><strong class="label">Wave shape</strong>' +
      button("panel:shape", "Edit shape & points " + ic("next"), null, "text") +
      "</div>" +
      button("panel:shape", profile(w) + "<span>" + w.shape + "</span>" + ic("next"), null, "profile") +
      '<div class="section" style="margin-top:16px">' +
      range("Depth", "depth", 0, wall?.depthGuide ?? 15, 0.05, "mm") +
      infoRow("swell", "Vary depth", depthVariationLabel(w), w.swell) +
      infoRow("follow", "Follow the form", w.lobes || w.coves ? "On" : "Off", w.lobes || w.coves) +
      "</div>" +
      spacingPanel(w) + (w.bandSpacing ? "" :
      '<div class="section"><div class="between"><strong class="label">Base layer shift</strong>' +
      button("panel:shift", '<span id="layerShift">' + shiftText(w.shift) + "</span> " + ic("next"), null, "text") +
      '</div><div class="choices">' +
      alignment(w) +
      "</div>" +
      infoRow("twirl", "Curve the ridges", variations[tw], tw) +
      infoRow("shift", "Rotate pattern", w.turn + "°", w.turn) +
      "</div>" +
      countControl(w))
    );
  }
  function bandHint(w) {
    const r = w.ratio;
    if (!w.stretch || r === 1) return "Even spacing from bottom to top.";
    // Local pitch is the average divided by the rate of stretch.
    if (w.stretch === 3) {
      const widest = w.bandSpacing * (1 + r) / 2;
      return "Gaps vary between " + units.fmt(widest / r) + " and " + units.fmt(widest) + ".";
    }
    const first = w.bandSpacing * (w.stretch === 2 ? Math.log(r) / (r - 1) : 2 / (1 + r));
    return "Bottom " + units.fmt(first) + " · Top " + units.fmt(first * r);
  }
  function spacingPanel(w) {
    const bands = !wall && !model.tile && w.rotateDesign && w.turn
      ? '<label class="toggle"><input id="horizontalBands" type="checkbox"' +
        (w.bandSpacing ? " checked" : "") + '>Horizontal bands</label>'
      : "";
    const vary = infoRow("stretch", "Vary spacing", w.stretch === 2 ? "Accelerating" : variations[w.stretch], w.stretch);
    if (w.bandSpacing) {
      return '<div class="section">' +
        range("Band spacing", "bandSpacing", 0.1, max(30, dims.tall), 0.5, "mm") +
        '<p id="bandHint" class="hint"></p>' + vary + bands +
        '<p class="hint">Turn off to restore the original spacing, shift, curves and ' +
        w.turn + "° rotation.</p></div>";
    }
    const auto = button("auto", "Auto", w.auto, "autoSpacing", "Set the base wavelength to 3.5× coil thickness");
    const span = ranges.spacing(surfaceSize(), wall || model.tile);
    const pitch = wallPitch(w);
    const hint = pitch != null
      ? '<label class="toggle"><input id="keepAngle" type="checkbox"' + (keepAngle ? " checked" : "") +
        '>Keep ridge angle</label><p class="hint">' + (keepAngle
          ? "Spacing adjusts the layer shift to keep the same angle."
          : "Only the base wavelength changes. The layer shift stays fixed.") + "</p>"
      : wall && w.shift && !w.repeat
        ? '<p class="hint">Rotation cancels the layer shift. Change either to bring the ridges back.</p>'
        : "";
    return (
      '<div class="section">' +
      ranges.range({ space: spacingShown(w) }, pitch != null && !keepAngle ? "Base wavelength" : "Spacing",
        "space", 0.1, span, 0.5, "mm", 1, auto) + hint +
      (wall ? '<p id="fineSpacing" class="hint" hidden></p>' : "") +
      vary + bands +
      "</div>"
    );
  }
  function countControl(w) {
    return (
      '<div class="footer">' +
      (state.wall
        ? "A wall edit updates that setting on every tile. Other tile edits stay in place."
        : model.tile
          ? "Changes here apply to this tile only."
          : '<label class="toggle"><input id="hold" type="checkbox" ' +
            (w.hold ? "checked" : "") +
            ">Keep wave count through tapers</label>" +
            (w.hold
              ? "Ridges stay aligned as the pot narrows."
              : "Spacing stays close to the value you set. Narrow layers fit fewer waves.")) +
      "</div>"
    );
  }
  const tileLay = () => images ? "weaveTileImageLay" : "weaveTileLay";
  function tilePlacement() {
    if (!model.tile || el(tileLay()).hidden) return "";
    const same = document.querySelector('input[name="' + tileLay() + '"][value="same"]').checked;
    return (
      '<div class="section"><strong class="label">Placement on this tile</strong><div class="tabs">' +
      button("tile:across", "Across wall", !same) +
      button("tile:same", "Repeat per tile", same) +
      '</div><p class="hint">This change applies only to this tile.</p></div>'
    );
  }
  function followPanel() {
    return (
      '<div class="kicker">' + (images ? "Image" : "Wave") + ' depth</div><h2 class="serif">Follow the form</h2>' +
      '<p>Deepen or soften the relief where the form bulges out or curves inward. Zero keeps the depth you set.</p>' +
      (!images && api.edgeBoost()
        ? button(
            "edgeBoost",
            "<span>Edge Boost<small>Make this wave about 60% deeper on lobes and 33% shallower in coves.</small></span>",
            null, "option",
          )
        : "") +
      range("On the lobes", "lobes", -100, 200, 5, "%", 100) +
      range("In the coves", "coves", -100, 200, 5, "%", 100) +
      '<p class="hint" id="depthReadout"></p>' +
      button("evenDepth", "Reset to even depth", null, "link")
    );
  }

  // Keep the artist's choice while the combined path has even flow. Only
  // a real range should replace the clay material and the normal caption.
  const flowSelected = () => panel === "flow" && flowColors && !wall && !plain && !flat;
  const showingFlow = () => flowSelected() && !!model.flowRange;
  let boosting = false;
  function flowPanel(w) {
    const choices = [["flat", "Flat"], ["ridge-boost", "Ridge boost"], ["trough-boost", "Trough boost"]];
    return (
      '<div class="effectPane"><div class="between"><strong class="label">' +
      (w.track === "custom" ? "Custom clay track" : "Clay track") + "</strong>" +
      (wall ? "" : '<button class="text" data-a="flowColors" id="flowColors">Shade by flow</button>') +
      "</div>" +
      (images
        ? '<p class="hint">Ridge boost adds clay to raised tones. Trough boost adds clay to recessed tones.</p>'
        : '<p class="hint">Change how much clay this weave lays down over one repeat. The faint line shows the wave.</p>') +
      '<div class="flowPresets">' +
      choices.map(([key, label]) => button("track:" + key, label, w.track === key)).join("") +
      '</div><div id="curveMount"></div><div class="curveMeta"><span id="curveReadout"></span>' +
      '<button id="curveDelete" data-a="deletePoint" class="text" disabled>Delete point</button></div>' +
      '<p id="curveHelp">Drag up for more clay or down for less. Click to add a point. Use the arrow keys to fine-tune.</p>' +
      (w.trackFlat
        ? '<p class="hint phaseHint">Phase becomes available when the track varies.</p>'
        : range("Phase", "phase", 0, 0.99, 0.01, "cycles") +
          (images
            ? '<p class="hint">Shift the clay track by a fraction of the image width. The relief stays in place.</p>'
            : '<p class="hint">Shift the clay track against the wave. Half a cycle moves a boost to the opposite side.</p>')) +
      '<div class="section"><div class="between"><strong class="label">Along the form</strong>' +
      button("evenFlow", "Reset", null, "text") +
      '</div><p class="hint">Add or reduce clay where the form bulges out or curves inward. Zero leaves the track unchanged.</p>' +
      range("Flow on lobes", "flowLobes", -75, 200, 5, "%", 100) +
      range("Flow in coves", "flowCoves", -75, 200, 5, "%", 100) +
      "</div></div>"
    );
  }

  const countFields = {
    start: ["Start plain", "layer_skip_start", 0],
    end: ["End plain", "layer_skip_end", 0],
    on: ["Pattern on", "layer_skip_on", 1],
    off: ["Pattern off", "layer_skip_off", 0],
    fadeIn: ["Fade in", "fade_in_layers", 0],
    fadeOut: ["Fade out", "fade_out_layers", 0],
  };
  function countField(r, key) {
    const [name, , low] = countFields[key];
    return `<label>${name}<span><input type="number" min="${low}" step="1" inputmode="numeric"
      id="layers-${key}" data-count="${key}" value="${r[key]}" aria-label="${name}"><span class="countUnit">${r[key] === 1 ? "layer" : "layers"}</span></span></label>`;
  }
  function rhythmPanel(w) {
    const r = w.rhythm;
    const along = wall ? wall.skip === "wall" : model.tileWallCounts?.[kind()];
    const countHint = wall && (wall.skipReason || el(images ? "tessImageSkipHint" : "tessWeaveSkipHint").textContent
      || (along ? "Skips and fades continue across the joints, even on angled tiles."
        : "Skips and fades start again at the edge each tile stands on."));
    return (
      '<div class="effectPane"><label class="toggle label"><input type="checkbox" id="skip" role="switch" ' +
      (r.enabled ? "checked" : "") + '>Skip layers</label>' +
      (images
        ? '<p class="hint">Plain layers still print. Only this image pauses, and its placement keeps advancing.</p>'
        : '<p class="hint">Plain layers still print. Only this weave pauses, and its shift keeps advancing.</p>') +
      '<div id="rhythmPreview"></div>' +
      (r.enabled
        ? '<div class="rhythms" role="group" aria-label="Repeating patterns">' +
          [[1, 1], [2, 2], [4, 1]].map(([on, off]) =>
            button("cycle:" + on + "-" + off, on + " on · " + off + " off", on === r.on && off === r.off),
          ).join("") +
          '</div><div class="counts">' + ["on", "off", "start", "end"].map((k) => countField(r, k)).join("") +
          '</div><p class="hint" id="skipHint">Set Pattern off to 0 for a continuous pattern.</p>'
        : "") +
      '<div class="section"><div class="between"><strong class="label">Fade edges</strong>' +
      button("clearFade", "Reset", null, "text") +
      '</div><p class="hint">Ease the relief and flow ' +
      (r.enabled ? "at both ends of each patterned band."
        : along ? "at the edges of the wall." : wall ? "at the edges of each tile." : "at the bottom and top of the piece.") +
      ' Zero keeps a sharp edge.</p><div class="counts">' + countField(r, "fadeIn") + countField(r, "fadeOut") +
      "</div></div>" +
      (wall
        ? '<div class="section" id="countLayers"><strong class="label">Count layers</strong><div class="tabs">' +
          button("count:tile", "On each tile", wall.skip === "tile") +
          button("count:wall", "Along the wall", wall.skip === "wall") +
          '</div><p class="hint">' + esc(countHint) + "</p></div>"
        : along ? '<p class="hint">Skips and fades count from the wall’s edge, even on this tile.</p>' : "") +
      "</div>"
    );
  }
  function rhythmPreview(r) {
    const hasBands = !!(r.enabled || r.fadeIn || r.fadeOut);
    if ($("countLayers")) $("countLayers").hidden = !hasBands;
    root.querySelector('[data-a="panel:rhythm"]').classList.toggle("inUse", hasBands);
    const onWall = wall || model.tileWallCounts?.[kind()];
    const total = !onWall && model.slice && model.layers;
    const count = total || 36;
    const middle = max(0, count - r.start - r.end), cycle = r.on + r.off;
    const used = !r.enabled ? count : !r.off ? middle : floor(middle / cycle) * r.on + min(middle % cycle, r.on);
    if ($("skipHint")) $("skipHint").textContent = r.off ? "Set Pattern off to 0 for a continuous pattern."
      : r.start || r.end ? "Continuous between the plain layers." : "Continuous on every layer.";
    const label = total ? used + " of " + count + " layers on" : "Example · " + count + " layers";
    const amount = min(count, 512), width = 560 / amount;
    let bars = "";
    for (let i = 0; i < amount; i++) {
      const layer = floor((i + 0.5) * count / amount);
      const strength = drawing.layerStrength(r, layer, count);
      bars += `<rect x="${i * width}" width="${max(0.9, width - 1)}" height="44" opacity="${strength}"/>`;
    }
    $("rhythmPreview").innerHTML =
      '<div class="between"><span>' + (onWall ? "Start" : "Bottom") + '</span><strong>' + label +
      '</strong><span>' + (onWall ? "End" : "Top") + '</span></div>' +
      '<svg viewBox="0 0 560 44" preserveAspectRatio="none" role="img" aria-label="' + label + '">' + bars + "</svg>" +
      (total && !used ? '<p class="hint">The plain layers cover this whole range. Reduce Start plain or End plain.</p>' : "");
    root.querySelectorAll("[data-a^='cycle:']").forEach((b) => {
      b.setAttribute("aria-pressed", String(b.dataset.a === "cycle:" + r.on + "-" + r.off));
    });
  }

  function editableCurve(id, label, bind) {
    const canvas = document.createElement("canvas");
    canvas.id = id;
    canvas.width = 640;
    canvas.height = 250;
    canvas.tabIndex = 0;
    canvas.setAttribute("aria-label", label);
    canvas.setAttribute("aria-describedby", "curveHelp");
    const controller = bind(canvas);
    for (const name of ["pointerdown", "pointermove", "pointerup", "pointercancel", "lostpointercapture", "contextmenu", "keydown"]) {
      canvas.addEventListener(name, (event) => {
        if ((name === "pointermove" || name === "pointerdown") && !controller.selection().dragging) return;
        if (name === "keydown" && !event.defaultPrevented) return;
        curveGesture();
      });
    }
    return { canvas, ...controller };
  }
  const waveCurve = editableCurve("waveCurve", "One repeat of the wave", api.bindWave);
  const flowCurve = editableCurve("flowCurve", "Clay flow over one repeat", api.bindFlow);
  const imageFlowCurve = editableCurve("flowCurve", "Clay flow from raised to recessed tones and back", pictures.bindFlow);
  const currentCurve = () => panel === "shape" ? waveCurve : panel === "flow" ? (images ? imageFlowCurve : flowCurve) : null;
  function drawCurve() {
    const curve = currentCurve();
    if (!curve?.canvas.isConnected) return;
    curve.draw();
    const { point, count } = curve.selection();
    $("curveDelete").disabled = !point || count <= 2;
    if (panel === "flow") {
      $("curveReadout").textContent = point
        ? round(point.u * 100) + "% along · " + point.value.toFixed(2) + "× flow"
        : "1× line = normal flow";
      return;
    }
    $("curveReadout").textContent = point
      ? "Position " +
        round(point.u * 100) +
        "% · " +
        (point.value > 0 ? "+" : "") +
        round(point.value * 100) +
        "% depth"
      : count + " points · 1 repeat";
  }
  function curveGesture() {
    plain = false;
    const drag = currentCurve()?.selection().dragging;
    if (drag) {
      drawCurve();
      notify();
    } else {
      if (wall) tiles.commit();
      sync(true);
    }
  }
  let makingNoise = false;
  function shapePanel(w) {
    const rows = Object.keys(profiles)
      .map((s) => button("shape:" + s, profile(make(s, 1, 1), 65, 31) + s, w.shape === s))
      .join("");
    const noise =
      svg("M2 21L7 7L12 19L20 4L25 25L32 11L40 17L43 6L52 23L58 10L63 21", 65, 31) +
      (makingNoise ? "Making…" : w.shape === "Noise" ? "New noise" : "Noise");
    return (
      '<div class="kicker">Wave shape</div><h2 class="serif" id="waveName">' +
      w.shape +
      '</h2><div id="curveMount"></div><div class="curveMeta"><span id="curveReadout"></span><button id="curveDelete" data-a="deletePoint" class="text" disabled>Delete point</button></div>' +
      '<div id="curveHelp">Drag a point or click to add one. Use the arrow keys to fine-tune. Right-click a point to remove it.</div>' +
      '<div class="curveActions">' +
      button("invert", ic("invert") + "Invert") +
      button("reverse", ic("reverse") + "Reverse") +
      "</div>" +
      (w.shape === "Flat"
        ? "<p>Start with two points on a flat line or pick a shape below.</p>"
        : (w.depth === 0
            ? '<div class="tip">Depth is ' + lengthText(0) + '. ' +
              button("raise", "Set to " + lengthText(2), null, "link") +
              "</div>"
            : "") +
          range("Sharpness", "sharp", 0, 100, 1, "%", 100) +
          range("Wave skew", "lean", -100, 100, 1, "%", 100) +
          '<div id="skewGuide"><span>Narrow middle</span><span>0% as drawn</span><span>Narrow ends</span></div>') +
      '<div class="divider"></div><strong class="label">Start from a shape</strong><div class="shapes">' +
      rows +
      button("noise", noise, w.shape === "Noise") +
      "</div>"
    );
  }
  function directionPanel(w) {
    return (
      '<div class="kicker">Layer alignment</div><h2 class="serif">Shift & rotation</h2><p>Shift slides each new layer along the wave. Set the shift and curves first, then turn the design with Rotate.</p><div class="choices">' +
      alignment(w) +
      "</div>" +
      range("Shift per layer", "shift", -1, 1, 0.001, "cycles") +
      '<p class="hint">Half a cycle staggers the ridges. Zero lines them up.</p><div class="divider"></div>' +
      range("Rotate pattern", "turn", -180, 180, 1, "°") +
      (state.wall || model.tile
        ? "<p>Rotate turns the ridges, curves and depth bands together around the centre of the wall or repeat tile.</p>"
        : "<p>Rotate turns the design on the unwrapped surface, including the bends. On a closed form, Clayline fits whole repeats so the edges meet.</p>") +
      (w.turn && !w.rotateDesign
        ? '<p class="hint" id="legacyTurn">This weave uses the original ridge angle. Change Rotate to turn the whole design.</p>'
        : "") +
      infoRow("twirl", "Curve the ridges", variations[w.twirl], w.twirl)
    );
  }
  function variationPanel(w, k) {
    const wall = state.wall,
      turned = !wall && !model.tile && w.rotateDesign && w.turn,
      fade = k === "swell",
      bend = k === "twirl",
      cyclic = w[k] === 3;
    const [title, native, intro] = {
      swell: [
        "Vary depth",
        "Swell",
        "Let the ridges get shallower. The depth you set stays the maximum.",
      ],
      stretch: [
        "Vary spacing",
        "Stretch",
        (w.bandSpacing
          ? "Vary the gaps from the first active layer to the last."
          : turned ? "Spacing follows the rotation. For level rings, turn on Horizontal bands."
          : "Widen or narrow the waves " + (wall ? "up the wall." : "around the pot.")) +
          " The average spacing stays the same.",
      ],
      twirl: [
        "Curve the ridges",
        "Twirl",
        "Change how far each layer shifts as you go " +
          (wall ? "across the wall" : "up the pot") +
          ". This adds to the regular layer shift.",
      ],
    }[k];
    const captions = fade
      ? ["Keep one depth", "Fade evenly", "Fade quickly, then ease out", "Create shallow bands"]
      : bend
        ? [
            "No extra curve",
            "Bend more with every layer",
            "Bend early, then settle",
            "Sway from side to side",
          ]
        : [
            "Keep one spacing",
            "Change at a steady rate",
            "Change faster near the end",
            "Widen and narrow",
          ];
    const cyclicOnly = fade && w.axis && !wall && noLoop();
    let axis = fade
      ? '<div class="tabs">' +
        button("axis:0", wall ? "Across wall" : "Up the pot", !w.axis) +
        button("axis:1", wall ? "Up the wall" : "Around the pot", !!w.axis) +
        "</div>"
      : "";
    let options = variations
      .map((name, j) => {
        if (cyclicOnly && (j === 1 || j === 2)) return "";
        let fn = (t) =>
          !j
            ? 0
            : j === 1
              ? t * 1.6 - 0.8
              : j === 2
                ? Math.log10(1 + 9 * t) * 1.6 - 0.8
                : bend
                  ? sin(TAU * t)
                  : cos(TAU * t);
        return button(
          "variation:" + j,
          line((t) => fn(t) * (fade && j !== 3 ? -1 : 1), 58, 27) +
            "<span>" +
            (k === "stretch" && j === 2 ? "Accelerating" : name) +
            "<small>" +
            captions[j] +
            "</small></span>",
          w[k] === j,
          "option",
        );
      })
      .join("");
    let controls = "";
    if (w[k]) {
      if (fade)
        controls =
          range("Depth reduction", "fade", 0, 100, 1, "%", 100) +
          '<p id="depthInfo" class="hint"></p>' +
          (!cyclic
            ? '<div class="tabs">' +
              button(
                "flip:0",
                wall
                  ? w.axis
                    ? "Fade toward top"
                    : "Fade to right"
                  : w.axis
                    ? "Fade toward end"
                    : "Fade toward rim",
                !w.flip,
              ) +
              button(
                "flip:1",
                wall
                  ? w.axis
                    ? "Fade toward base"
                    : "Fade to left"
                  : w.axis
                    ? "Fade toward start"
                    : "Fade toward foot",
                !!w.flip,
              ) +
              "</div>"
            : "");
      else if (bend)
        controls =
          range("Extra shift", "curl", -0.5, 0.5, 0.001, "cycles") +
          '<p class="hint">Negative values bend the other way.</p>';
      else
        controls =
          range(
            cyclic ? "Widest / narrowest" : w.bandSpacing ? "Top / bottom spacing" : "Last / first wave",
            "ratio",
            cyclic ? 1 : 0.25,
            4,
            0.01,
            "×",
          ) +
          (w.bandSpacing ? '<p id="bandHint" class="hint"></p>' : "") +
          '<p class="hint">' +
          (cyclic
            ? "At 2×, the widest wave spans two narrow ones."
            : "Above 1× the waves get farther apart. Below 1× they get closer together." +
              (!turned && !wall && !model.tile && noLoop() ? " The first and last waves meet at the seam." : "")) +
          "</p>";
      if (cyclic) controls += range(fade ? "Shallow bands" : "Repeats", fade ? "softN" : bend ? "bendN" : "wideN", 1, 12, 1);
    }
    return (
      '<div class="kicker">' +
      native +
      '</div><h2 class="serif">' +
      title +
      "</h2><p>" +
      intro +
      "</p>" +
      axis +
      (cyclicOnly
        ? '<div class="tip">Only a repeating fade meets itself at the seam of a closed pot.</div>'
        : "") +
      options +
      controls +
      '<div class="footer">Gradual uses Linear. ' +
      (k === "stretch" ? "Accelerating" : "Quick start") +
      " uses Logarithmic. Repeating uses Cyclic.</div>"
    );
  }
  function detail(w) {
    const panels = { shape: shapePanel, shift: directionPanel, follow: followPanel };
    const content = (panels[panel] || variationPanel)(w, panel);
    return (
      '<div class="detail"><div class="subnav">' +
      button("panel:", ic("back") + "Back to " + singular() + " " + n(), null, "back") +
      "</div>" +
      warning() +
      content +
      "</div>"
    );
  }
  function documentInfo() {
    const wallInfo = wall?.size?.map((x) => show(units.fromMm(x))).join(" × ");
    const name = wall ? wall.name : model.name;
    $("fileName").textContent = name || (wall ? "No wall" : "No model loaded");
    $("fileName").title = name || "";
    $("fileInfo").textContent = wall
      ? wallInfo
        ? wallInfo + " " + units.label()
        : ""
      : model.slice
        ? dims.layers + " layers · " + lengthText(model.layer) + " layer height"
        : model.mesh && el("weaveErrorState").hidden
          ? "Slicing the form…"
          : "";
    $("fileAction").hidden = !!name || (!wall && !flat);
    $("fileAction").textContent = wall ? "Open relief…" : "Open model…";
    $("editorTarget").textContent =
      (wall ? "Tessellations" : "Mesh Mode") + (name ? "  ·  " + name : "");
    $("editorTarget").title = $("editorTarget").textContent;
    const inspect = $("inspect");
    const needsAttention = !wall && !model.slice && !el("weaveErrorState").hidden;
    inspect.textContent = wall ? "Wall details" : needsAttention ? "Check settings" : "Inspect path";
    inspect.hidden = !wall && !model.slice && !needsAttention;
    const artwork = images && flat && !wall;
    $("compare").hidden = artwork ? active()?.placement !== "repeat" : !!(wall && !wall.blank) || (!wall && !model.slice);
    const layerCount = el("weaveStatLayers").textContent;
    const waves = el("weaveStatWaves").textContent;
    const weaveNote = active()?.bandSpacing
      ? "Horizontal bands · " + lengthText(active().bandSpacing) + " · "
      : active()?.rotateDesign && active().turn
      ? "Rotation " + active().turn + "° · "
      : model.trace && waves && waves !== "—" && !waves.endsWith("°") ? esc(waves) + " waves · " : "";
    const count = layers().filter((w) => issue(w)).length;
    const tilesOnWall = wall?.grid?.tiles?.length ?? wall?.facts?.tiles;
    const railCount = wall?.smooth && wall.grid && ["cleat", "ledge"].includes(wall.design)
      ? wall.grid.rail?.pieces?.length ?? 0 : null;
    let top = wall
      ? count
        ? "Repeat paused on " + count + " " + singular().toLowerCase() + (count > 1 ? "s" : "")
        : tilesOnWall
          ? railCount != null && railCount < tilesOnWall
            ? (wall.design === "cleat" ? "Cleat" : "Ledge") + " fits " + railCount + " of " + tilesOnWall + " tiles"
            : tilesOnWall + " tiles · " + wall.rows + " rows"
          : "Wall preview"
      : flat
        ? "Pattern swatch"
        : ic("rotate") + "Drag to turn";
    let sub = wall
      ? esc(wallInfo ? wallInfo + " " + units.label() : "")
      : flat
        ? "Unwrapped at the widest layer"
        : model.slice
          ? (images ? state.images + (state.images === 1 ? " image · " : " images · ")
              : weaveNote) +
            esc(layerCount && layerCount !== "—" ? layerCount : dims.layers) +
            " layers"
          : esc(model.name);
    if (plain) {
      top = wall ? "Tile layout" : "Original surface";
      sub = "Select " + (images ? "Images" : "Weave") + " to return";
    }
    if (artwork) {
      top = esc(active()?.name);
      sub = joins && active()?.placement === "repeat" ? "3 × 3 repeats · check the joins" : "Source tones · before placement";
    }
    if (images && active()) art.update(active(), wall);
    const colors = $("flowColors");
    if (colors) {
      colors.disabled = !model.previewTrace;
      colors.setAttribute("aria-pressed", String(flowSelected()));
      colors.title = !model.slice ? "Flow is available after slicing."
        : !model.previewTrace ? "Waiting for the path to update."
        : !model.flowRange ? "The pattern has even flow. Shading appears when the flow varies."
        : "Darker clay shows less flow. Lighter clay shows more. Includes all active weaves and images.";
    }
    if (showingFlow()) {
      top = model.trace ? "Combined flow" : "Combined flow · Last preview";
      sub = "Less " + model.flowRange.min.toFixed(2) + '× <i class="flowScale"></i> ' +
        model.flowRange.max.toFixed(2) + "× More";
    }
    $("caption").innerHTML = "<span>" + top + "</span><small>" + sub + "</small>";
    if ($("layerShift")) $("layerShift").textContent = shiftText(active().shift);
    if ($("bandHint")) $("bandHint").textContent = bandHint(active());
    if ($("fineSpacing")) {
      const fine = (wallPitch(active()) ?? active().space) < model.bead;
      $("fineSpacing").hidden = !fine;
      $("fineSpacing").textContent = fine
        ? "Spacing is finer than the " + lengthText(model.bead) + " coil. The preview and print may lose detail." : "";
    }
    $("caption").hidden = !wall && !flat && !model.mesh && !model.slice;
    if ($("depthInfo"))
      $("depthInfo").textContent =
        "Depth varies from " +
        lengthText(active().depth * (1 - active().fade)) +
        " to " +
        lengthText(active().depth) + ".";
    if ($("depthReadout"))
      $("depthReadout").textContent = wall ? "" : images
        ? "Lobes " + lengthText(active().depth * (1 + active().lobes)) +
          " · Coves " + lengthText(active().depth * (1 + active().coves))
        : el("weaveAmplitudeReadout").textContent;
    const response = el("weaveResponseState");
    const stopped = response.classList.contains("is-error") || response.textContent === "Check stopped";
    const error = wall
      ? wall.error || wall.problem
      : !el("weaveErrorState").hidden
        ? el("weaveErrorMessage").textContent
        : stopped
          ? response.textContent + " · See Inspect path"
          : "";
    let progress = "";
    if (wall) {
      if (wall.busy) progress = "Updating wall…";
    } else if (model.slice) {
      if (!model.trace) progress = model.surfaceOnly ? "Surface preview · Updating path…"
        : showingFlow() ? "Updating flow…"
        : images ? "Updating the image on the form…" : "Draft · Updating path…";
      else if (model.busy) progress = "Checking the print file…";
      else if (response.classList.contains("is-warning")) progress = response.textContent;
    } else if (model.busy) progress = el("weaveLoadingLabel").textContent;
    const warnings = Number(el("weaveWarningBadge").textContent) || 0;
    if (!wall && model.trace && !model.busy && warnings)
      inspect.textContent = "Inspect path (" + warnings + ")";
    inspect.title = wall
      ? "Inspect the wall and set sizes in Tessellations"
      : needsAttention
        ? "Review the slicing problem in Mesh Mode"
        : "Review all moves, including lead-in and travel, in Mesh Mode";
    const status = $("progress");
    status.textContent = error || progress;
    status.classList.toggle("alert", !!error);
    status.hidden = !status.textContent;
  }

  function schedule(fast = false) {
    cancelAnimationFrame(renderFrame);
    clearTimeout(finish);
    renderFrame = requestAnimationFrame(() => paint(fast));
    if (fast) finish = setTimeout(() => schedule(), 140);
  }
  function paint(fast) {
    if (!focused()) return;
    const ws = state.ws.filter((w) => w.on && w.depth > 0 && w.shape !== "Flat");
    if (flat) {
      const sheet = $("sheet");
      if (images && !wall) {
        art.paint(sheet, active(), joins && active()?.placement === "repeat", $("port"));
        return;
      }
      if (wall && !wall.grid) return;
      const ratio = wall ? wall.grid.width_mm / wall.grid.height_mm : dims.wide / dims.tall;
      const port = $("port");
      const width = min(port.clientWidth * 0.88, port.clientHeight * 0.8 * ratio);
      const size = [round(width), round(width / ratio)];
      sheet.style.width = size[0] + "px";
      sheet.style.height = size[1] + "px";
      if (wall) {
        if (lastPaint?.grid === wall.grid && lastPaint.plain === plain && lastPaint.width === size[0])
          return;
        drawing.wall(sheet, wall.grid, plain, model.layer);
        lastPaint = { grid: wall.grid, plain, width: size[0] };
      } else {
        drawing.swatch(sheet, plain ? [] : ws, dims, fast);
        lastPaint = null;
      }
      return;
    }
    if (wall ? !wall.grid : !model.mesh && !model.slice) {
      viewer?.clear();
      return;
    }
    try {
      if (!viewer) viewer = drawing.createViewer($("model"), $("shadow"));
      // Images and flow both need the engine's samples, even during a drag.
      const sampled = images || panel === "flow";
      const trace = plain ? null : sampled ? model.previewTrace : model.trace;
      const key = wall ? wall.grid : !model.slice ? model.mesh : trace || (plain ? model.slice : stagedKey);
      viewer.paint({ model, dims, weaves: ws, trace, plain, key, grid: wall?.grid,
        showFlow: showingFlow() }, orbit.pose, fast);
    } catch (error) {
      // A rendering failure must not strand the artist outside the editor.
      console.warn("Could not draw the 3D preview", error);
      flat = true;
      viewer?.clear();
      preview();
      toast(wall ? "Couldn’t start 3D. Showing the front of the wall." :
        images ? "Couldn’t start 3D. Showing the artwork." :
        "Couldn’t start 3D. Showing the unwrapped pattern.");
    }
  }

  function preview(fast = false) {
    const sheet = flat;
    const artwork = images && flat && !wall;
    $("views").hidden = images && !active() && !wall;
    $("views").innerHTML = wall
      ? button("form", "3D", !flat) + button("flat", "Front", flat)
      : button("form", "Form", !flat) + (images && !active() ? "" : button("flat", images ? "Artwork" : "Unwrapped", flat));
    $("compare").innerHTML = ic("compare") + (artwork ? "Show joins" : plain ? (images ? "Images" : "Weave") : "Show plain");
    $("compare").setAttribute("aria-pressed", String(artwork ? joins : plain));
    $("sheet").hidden = !sheet || !!(wall && !wall.grid);
    $("sheet").className = "sheet " + (wall ? "wall" : images ? "flat artwork" : "flat");
    $("sheet").setAttribute(
      "aria-label",
      wall ? "Planned tile relief" : images ? "Image depth map" : "Pattern unwrapped at the widest layer",
    );
    const hasModel = wall ? !!wall.grid : !!(model.mesh || model.slice);
    $("model").hidden = !!sheet || !hasModel;
    $("shadow").hidden = $("model").hidden || !!wall;
    $("cam").hidden = $("model").hidden;
    const empty = $("empty");
    empty.hidden = wall ? !!wall.grid : hasModel || flat;
    if (!empty.hidden) {
      empty.innerHTML = wall
        ? wall.busy
          ? ""
          : wall.name
            ? button("done", "Check wall settings", null, "inspect")
            : button("blank", "New blank wall")
        : model.busy
          ? ""
          : '<h2 class="serif">Start with a form</h2><p>Open a model to preview your ' +
            (images ? "images" : "weaves") + " on it.</p>" + button("load", "Open model…");
    }
    documentInfo();
    schedule(fast);
  }

  function refresh(jump = false) {
    const r = $("right"),
      y = r.scrollTop,
      focus = root.activeElement,
      action = focus?.dataset.a,
      id = focus?.id;
    sidebar();
    if (images && !active() && !wall) flat = false;
    r.innerHTML = ["", "flow", "rhythm"].includes(panel) ? inspector(active()) : detail(active());
    const curve = currentCurve();
    if (curve) {
      $("curveMount").append(curve.canvas);
      drawCurve();
    }
    if (panel === "shape") {
      root.querySelector('[data-a="noise"]').disabled = makingNoise;
      $("sl-lean")?.setAttribute("aria-describedby", "skewGuide");
      $("num-lean")?.setAttribute("aria-describedby", "skewGuide");
    }
    if (panel === "flow") root.querySelectorAll("[data-a^='track:']").forEach((b) => b.disabled = boosting);
    if (panel === "rhythm") {
      rhythmPreview(active().rhythm);
      root.querySelectorAll("[data-a^='count:']").forEach((b) => b.disabled = !!wall?.skipReason);
    }
    r.scrollTop = jump ? 0 : y;
    if (!jump) {
      const target = id ? $(id) : action ? root.querySelector('[data-a="' + action + '"]') : null;
      target?.focus({ preventScroll: true });
    }
    preview();
  }

  function sync(force = false, jump = false) {
    if (!focused()) return;
    if (app.currentMode() === "tiles") {
      finishEditor();
      return;
    }
    const key = readState();
    if (!wall && model.mesh && !model.slice && !model.busy) api.ensureSlice();
    const changed = signature !== key;
    if (changed || !stagedKey) stagedKey = {};
    // Replacing this canvas would release pointer capture in mid-drag.
    if (currentCurve()?.selection().dragging) {
      if ($("waveName")) $("waveName").textContent = active().shape;
      drawCurve();
      if (changed) sidebar();
      preview(true);
      return;
    }
    if (force || (changed && !editing && !$("pending") && root.activeElement?.type !== "number")) {
      signature = key;
      refresh(jump);
    } else {
      documentInfo();
      const show = wall ? !!wall.grid : !!(model.mesh || model.slice);
      if ((!show && (!!wall || !flat)) !== !$("empty").hidden || (wall && show === (flat ? $("sheet") : $("model")).hidden))
        preview();
      else schedule(!!editing);
    }
  }
  function notify() {
    if (!focused()) return;
    // WebKit suspends animation frames while a native sheet is hidden.
    // Keep its fields and history current. The 3D paint still waits for a frame.
    if (document.hidden && raf > 0) {
      cancelAnimationFrame(raf);
      raf = 0;
    }
    if (raf) return;
    const flush = () => {
      raf = 0;
      sync();
    };
    if (document.hidden) {
      raf = -1;
      queueMicrotask(flush);
    } else raf = requestAnimationFrame(flush);
  }
  document.addEventListener("visibilitychange", notify);

  // The native panel borrows this web view, so it never has a second copy
  // of the document, the undo stack, or the printer settings.
  const panelBridge = window.webkit?.messageHandlers?.claylineWeaves;
  let sourceMode = "";
  let opener = null;
  function requestEditor(event) {
    if (app.currentMode() === "tiles" || focused()) return;
    opener = event.currentTarget;
    const mode = opener.dataset.editor === "images" ? "images" : app.currentMode();
    if (panelBridge) panelBridge.postMessage(mode);
    else present(mode);
  }
  function showHistory() {
    for (const action of ["undo", "redo"]) {
      $("editor" + action).disabled = el(action + "Button").disabled;
    }
  }
  function present(mode) {
    if (focused() || !navigationReady || app.currentMode() === "tiles") return false;
    if (mode !== "images" && mode !== app.currentMode()) return false;
    images = mode === "images";
    mode = app.currentMode();
    session++;
    adding = joins = uploading = false;
    const title = images ? "Images" : "Weaves";
    host.setAttribute("aria-label", "Edit " + title);
    $("left").setAttribute("aria-label", "Starting points and " + kind());
    $("right").setAttribute("aria-label", singular() + " settings");
    $("editorKind").textContent = $("stackTitle").textContent = title;
    $("editorMark").innerHTML = ic(kind());
    $("weaveStarts").hidden = images;
    $("artStarts").hidden = !images;
    $("add").textContent = images ? "+ Add image" : "+ Add weave";
    sourceMode = mode;
    document.querySelectorAll(".app-header,[data-mode-panel]").forEach((area) => {
      area.inert = true;
    });
    document.body.classList.add("preview-surface");
    host.hidden = false;
    host.scrollTop = 0;
    $("left").scrollTop = 0;
    panel = "";
    flat = false;
    plain = false;
    flowColors = true;
    if (images) art.starters();
    else displayLooks();
    if (wallVisible()) tiles.refresh();
    showHistory();
    sync(true, true);
    $("finishEditor").focus({ preventScroll: true });
    return true;
  }
  function finishEditor() {
    if (!focused()) return;
    commit();
    if (images) pictures.closeGallery();
    session++;
    const wasWall = sourceMode === "tessellations";
    sourceMode = "";
    host.hidden = true;
    if (wasWall) tiles.closed();
    document.body.classList.remove("preview-surface");
    document.querySelectorAll(".app-header,[data-mode-panel]").forEach((area) => {
      area.inert = false;
    });
    orbit.release();
    viewer?.dispose();
    viewer = null;
    lastPaint = null;
    stagedKey = null;
    clearTimeout(toastTimer);
    $("toast").hidden = true;
    updateImageSummary();
    updateNavigation();
    panelBridge?.postMessage("close");
    if (opener && opener.isConnected) opener.focus({ preventScroll: true });
    opener = null;
    window.dispatchEvent(new Event("resize"));
  }

  function promptAxis() {
    const r = $("right");
    $("pending")?.remove();
    r.insertAdjacentHTML(
      "afterbegin",
      '<div id="pending" class="notice" role="alert" style="margin-top:14px"><strong>Match the depth at the seam</strong><p class="hint">A one-way fade can’t meet itself around a closed form. Keep the fade vertical or let it repeat around the form.</p>' +
        button("cancel", "Keep vertical") +
        button("axisloop", "Repeat around form") +
        "</div>",
    );
    r.scrollTop = 0;
    $("pending").querySelector("button").focus({ preventScroll: true });
  }
  async function uploadArtwork(file) {
    if (!file || uploading || !images || !focused()) return;
    const start = session;
    const add = newImage();
    uploading = true;
    const wanted = () => session === start;
    toast("Opening image…");
    try {
      await pictures.upload(file, add, wanted);
      if (!wanted()) return;
      if (wall) tiles.commit();
      adding = plain = false;
      $("toast").hidden = true;
      sync(true, add);
    } catch (error) {
      if (wanted()) toast(error.message || "Couldn’t open that image.");
    } finally {
      if (wanted()) uploading = false;
    }
  }
  $("artPicker").addEventListener("change", (event) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    uploadArtwork(file);
  });
  root.addEventListener("click", async (e) => {
    const b = e.target.closest("button[data-a]");
    if (!b || b.disabled) return;
    const [k, v] = b.dataset.a.split(":"),
      i = Number(v),
      w = active();
    if (k === "done") return finishEditor();
    if (k === "undo" || k === "redo") {
      if ((k === "undo" ? app.undo() : app.redo()) === "none") return;
      plain = false;
      sync(true);
      toast(k === "undo" ? "Undone" : "Redone");
      return;
    }
    if (k === "load") {
      finishEditor();
      app.open();
      return;
    }
    if (k === "inspect") {
      finishEditor();
      return;
    }
    if (k === "cancel") {
      $("pending")?.remove();
      return;
    }
    if (k === "navigation") return panelBridge?.postMessage("navigation");
    if (["in", "out", "home"].includes(k)) return orbit.action(k);
    if (k === "compare") {
      if (images && flat && !wall) joins = !joins;
      else plain = !plain;
      preview();
      return;
    }
    if (k === "flowColors") {
      flowColors = !flowSelected();
      plain = false;
      flat = false;
      preview();
      return;
    }
    if (k === "form" || k === "flat") {
      orbit.release();
      flat = k === "flat";
      if (images) plain = false;
      preview();
      return;
    }
    if (k === "panel") {
      panel = v;
      // Only the sliced form knows the combined flow of all surface effects.
      if (panel === "flow" && !wall && model.slice && flowColors) {
        plain = false;
        flat = false;
      }
      refresh(true);
      const target = root.querySelector('.weaveTabs [aria-pressed="true"], .subnav .back');
      target?.focus({ preventScroll: true });
      return;
    }
    if (k === "axis" && i && !wall && noLoop() && [1, 2].includes(w.swell)) return promptAxis();
    plain = false;
    let jump = false;
    switch (k) {
      case "blank":
        el("tessEmptyBlankButton").click();
        jump = true;
        break;
      case "pattern":
        el("tessPattern").click();
        tiles.commit();
        break;
      case "supports":
        el("tessSupports").click();
        tiles.commit();
        break;
      case "edit":
        adding = false;
        (images ? pictures : api).select(i);
        if (!["flow", "rhythm"].includes(panel)) panel = "";
        jump = true;
        break;
      case "look":
        fields(recipe(looks[i][1]));
        panel = "";
        jump = true;
        break;
      case "deletePoint":
        currentCurve()?.remove();
        if (wall) tiles.commit();
        break;
      case "track":
        if (boosting) return;
        boosting = true;
        root.querySelectorAll("[data-a^='track:']").forEach((item) => item.disabled = true);
        try {
          await (images ? pictures : api).flowPreset(v);
          if (wall) tiles.commit();
        } catch (error) {
          toast("Couldn’t load that clay track. Your current curve is unchanged.");
        } finally {
          boosting = false;
        }
        break;
      case "auto":
        if (!w.auto) api.autoSpacing();
        if (wall) tiles.commit();
        break;
      case "edgeBoost": {
        const depth = !images && api.edgeBoost();
        if (depth) fields(depth);
        break;
      }
      case "evenDepth":
        fields({ follow_lobes: 1, follow_coves: 1 });
        break;
      case "evenFlow":
        fields({ flow_lobes: 1, flow_coves: 1 });
        break;
      case "clearFade":
        fields({ fade_in_layers: 0, fade_out_layers: 0 });
        break;
      case "cycle": {
        const [on, off] = v.split("-").map(Number);
        fields({ layer_skip_enabled: true, layer_skip_on: on, layer_skip_off: off });
        break;
      }
      case "count":
        tiles.countLayers(v, kind());
        break;
      case "tile":
        document.querySelector('input[name="' + tileLay() + '"][value="' + v + '"]').click();
        break;
      case "noise":
        if (makingNoise) return;
        makingNoise = true;
        b.disabled = true;
        try {
          await api.noise();
        } finally {
          makingNoise = false;
        }
        if (wall) tiles.commit();
        break;
      case "reverse":
      case "invert":
        await api.transform(k);
        if (wall) tiles.commit();
        break;
      case "shape":
        fields({ shape: profiles[v].name, ...(v !== "Flat" && !w.depth ? { amplitude: 2 } : {}) });
        break;
      case "add":
        if (images) {
          adding = state.images;
          $("left").scrollTop = 0;
        } else {
          api.add();
          if (wall) tiles.commit();
        }
        panel = "";
        jump = true;
        break;
      case "cancelAdd":
        adding = false;
        jump = true;
        break;
      case "art":
        pictures.choose(v, newImage());
        if (wall) tiles.commit();
        adding = false;
        break;
      case "browse":
        pictures.browse({ add: newImage(), opener: b });
        return;
      case "upload":
        if (uploading) return;
        document.body.dataset.claylineFileRequest = "image";
        $("artPicker").click();
        return;
      case "place":
        fields({ placement: v });
        break;
      case "sizing":
        fields({ repeat_size_mode: v });
        break;
      case "fitWall":
        if (!pictures.fitWall()) toast("Set the wall size first.");
        else tiles.commit();
        break;
      case "center":
        fields({ offset_around_deg: 0, offset_height_mm: wall ? 0 : (model.height || dims.tall) / 2 });
        break;
      case "mirror":
        fields({ [v]: !w[v] });
        break;
      case "remove":
        (images ? pictures : api).remove();
        if (wall) tiles.commit();
        panel = "";
        jump = true;
        break;
      case "eye":
        fields({ [images ? "enabled" : "wave_on"]: !layers()[i].on }, false, i);
        break;
      case "raise":
        fields({ amplitude: 2 });
        break;
      case "shift":
        fields({ twist: i });
        if (w.twirl || w.turn) toast("Layer shift set. Curves and rotation stay on.");
        break;
      case "repeat":
      case "across":
        tiles.place(k === "repeat" ? "same" : "across", kind());
        break;
      case "fix":
        fields(v === "turn" ? { rotate_deg: 0, rotate_design: false } : { [v + "_mode"]: "off" });
        break;
      case "axisloop":
        fields({ swell_mode: "cyclic", swell_axis: "round" });
        break;
      case "loop":
        fields({ swell_mode: "cyclic" });
        break;
      case "axis":
        fields({ swell_axis: i ? "round" : "up" });
        break;
      case "flip":
        fields({ swell_amount: i ? -w.fade : w.fade });
        break;
      case "variation": {
        const patch = { [panel + "_mode"]: modes[i] };
        if (i && panel === "stretch" && w.ratio === 1) patch.stretch_ratio = 2;
        if (i === 3 && panel === "stretch" && w.ratio < 1) patch.stretch_ratio = 1 / w.ratio;
        if (i && panel === "swell" && !w.fade) patch.swell_amount = 0.65;
        if (i && panel === "twirl" && !w.curl) patch.twirl_amount = 0.08;
        fields(patch);
        break;
      }
      default:
        return;
    }
    sync(true, jump);
  });

  let scaleFrom, spacingFrom;
  function applyField(event, end, nudge) {
    const target = event.target,
      key = target.dataset.key;
    if (target.dataset.art) {
      if (end) {
        plain = false;
        fields({ [target.dataset.art]: target.checked });
        sync(true);
      }
      return;
    }
    if (target.id === "horizontalBands") {
      if (end) {
        plain = false;
        fields({ band_spacing_mm: target.checked ? max(0.1, active().space) : null });
        sync(true);
      }
      return;
    }
    if (target.id === "keepAngle") {
      if (end) {
        keepAngle = target.checked;
        sync(true);
      }
      return;
    }
    if (target.id === "hold" || target.id === "skip") {
      if (end) {
        plain = false;
        fields({ [target.id === "skip" ? "layer_skip_enabled" : "hold_wave_count"]: target.checked });
        sync(true);
      }
      return;
    }
    const count = target.dataset.count;
    if (count) {
      const [, field, low] = countFields[count];
      const r = active().rhythm;
      const valid = Number.isSafeInteger(target.valueAsNumber) && target.valueAsNumber >= low;
      const value = valid ? target.valueAsNumber : r[count];
      if (end) {
        if (!valid) toast("Enter a whole number of at least " + low + " layers.");
        if (value !== r[count]) {
          plain = false;
          fields({ [field]: value });
          signature = readState();
          stagedKey = {};
          preview();
        }
        target.defaultValue = target.value = String(value);
      }
      target.nextElementSibling.textContent = value === 1 ? "layer" : "layers";
      rhythmPreview({ ...r, [count]: value });
      return;
    }
    if (!key || (target.type === "number" && !end)) return;
    const w = active(),
      mult = Number(target.dataset.mult),
      slider = $("sl-" + key),
      num = $("num-" + key);
    if (!slider) return;
    const typed = target.type === "number";
    if (typed && (!target.validity.valid || target.value === "")) {
      if (target.validationMessage) toast(target.validationMessage);
      target.value = target.defaultValue;
      return;
    }
    const raw = nudge ?? (typed ? target.valueAsNumber : ranges.read(slider));
    const now = Number((raw / mult).toFixed(6));
    if (!Number.isFinite(now)) {
      target.value = target.defaultValue;
      return;
    }
    if (!editing && now === (key === "space" ? spacingShown(w) : w[key])) {
      num.value = num.defaultValue;
      ranges.sync(slider, +num.value);
      return;
    }
    if (key === "scale" && !editing) scaleFrom = { width: w.width_mm, height: w.height_mm };
    if (key === "space" && !editing) {
      const pitch = keepAngle && wallPitch(w);
      spacingFrom = pitch ? { space: w.space, shift: w.shift, pitch } : null;
    }
    editing = key;
    plain = false;
    const relative = ["lobes", "coves", "flowLobes", "flowCoves"].includes(key);
    if (key === "space" && spacingFrom) {
      const patch = ranges.resizePitch(spacingFrom, spacingFrom.pitch, now);
      fields(patch, !end);
      w.space = patch.wavelength;
      w.shift = patch.twist;
    } else if (key === "scale") {
      fields({ width_mm: max(0.1, scaleFrom.width * now / 100), height_mm: max(0.1, scaleFrom.height * now / 100) }, !end);
    } else if (key === "turn") {
      w.rotateDesign = now !== 0;
      fields({ rotate_deg: now, rotate_design: w.rotateDesign }, !end);
      const hint = $("legacyTurn");
      if (hint) hint.hidden = true;
    } else {
      fields({ [inputMap[key] || key]: relative ? 1 + now : key === "fade" && w.flip ? -now : now }, !end);
    }
    if (key === "shift" || (key === "space" && spacingFrom)) {
      const shift = key === "shift" ? now : w.shift;
      root.querySelectorAll("[data-a^='shift:']").forEach((btn) =>
        btn.setAttribute("aria-pressed", String(shift === Number(btn.dataset.a.split(":")[1]))));
    }
    if (end) {
      editing = null;
      if (typed && key !== "scale") {
        signature = readState();
        stagedKey = {};
        num.value = ranges.display(key === "space" ? spacingShown(active()) : active()[key], mult);
        num.defaultValue = num.value;
        if (key === "space") root.querySelector(".autoSpacing").setAttribute("aria-pressed", "false");
        if (panel === "flow") {
          const { track, flowLobes, flowCoves } = active();
          root.querySelector('[data-a="panel:flow"]').classList.toggle("inUse", !!(track !== "flat" || flowLobes || flowCoves));
        }
        ranges.sync(slider, +num.value);
        // Typing keeps the panel mounted so the next click still lands.
        // Resize the dependent slider in place instead of waiting for a drag.
        if (images && ["width_mm", "height_mm", "rotation_deg"].includes(key)) {
          const other = key === "rotation_deg" ? "pattern_size_mm" : "feather_mm";
          const control = $("sl-" + other);
          if (control) {
            control.max = ranges.display(art.fit(active(), surfaceSize().wide)[other], +control.dataset.mult);
            ranges.sync(control, +$("num-" + other).value);
          }
        }
        sidebar();
        preview();
        drawCurve();
      } else {
        sync(true);
        $("sl-" + key)?.focus({ preventScroll: true });
      }
      return;
    }
    // Keep the live input mounted through the whole gesture. Only the outcome
    // enters Undo, including when the final value is the one we started with.
    num.value = raw;
    ranges.sync(slider, raw);
    if (key !== "space" || !spacingFrom) w[key] = now;
    if (key === "sharp") w.samples = drawing.table(w);
    stagedKey = {};
    if (!images) $("stack").querySelectorAll(".layer small")[state.idx].textContent =
      w.shape + (w.on ? " · " + lengthText(w.depth) : " · Hidden");
    updateLooks();
    drawCurve();
    notify();
  }
  root.addEventListener("input", (e) => applyField(e, false));
  root.addEventListener("change", (e) => applyField(e, true));
  root.addEventListener("keydown", (e) => {
    const key = e.target.dataset.key;
    const sliderKey = e.target.type === "range" && /^Arrow(Left|Right|Up|Down)$/.test(e.key);
    const numberKey = e.target.type === "number" && /^Arrow(Up|Down)$/.test(e.key);
    if (key && (sliderKey || numberKey)) {
      e.preventDefault();
      const slider = $("sl-" + key), num = $("num-" + key);
      const direction = ["ArrowRight", "ArrowUp"].includes(e.key) ? 1 : -1;
      const next = Number((+num.value + direction * slider.dataset.nudge).toFixed(6));
      // Use the box's real bounds, including when nudging a typed value
      // that is already past the suggested end of the track.
      const value = clamp(next, num.min === "" ? -Infinity : +num.min, num.max === "" ? Infinity : +num.max);
      if (numberKey) num.value = value;
      applyField(e, true, value);
      return;
    }
    if (e.target.type === "number") {
      if (e.key === "Enter") {
        e.preventDefault();
        e.target.blur();
      }
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        e.target.value = e.target.defaultValue;
        if (e.target.dataset.count) applyField(e, false);
        e.target.blur();
      }
      return;
    }
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      if ($("pending")) {
        $("pending").remove();
        refresh();
      } else if (adding) {
        adding = false;
        refresh(true);
      } else if (panel) {
        panel = "";
        refresh(true);
      } else finishEditor();
      return;
    }
  });
  window.addEventListener("claylineappearance", () => {
    if (!focused()) return;
    drawCurve();
    schedule();
  });
  let resize;
  window.addEventListener("resize", () => {
    if (!focused()) return;
    clearTimeout(resize);
    resize = setTimeout(() => {
      redrawLooks();
      schedule();
    }, 70);
  });
  // A stray Finder drop must never replace the job being edited.
  for (const event of ["dragenter", "dragover", "dragleave", "drop"]) {
    host.addEventListener(event, (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (images) {
        $("artStarts").classList.toggle("dragging", event === "dragenter" || event === "dragover");
        if (event === "drop") {
          const files = e.dataTransfer?.files;
          if (files?.length === 1) uploadArtwork(files[0]);
          else toast("Drop one picture at a time.");
        }
      } else if (event === "drop") toast("Use Done, then open the file in the studio.");
    });
  }
  const projectObserver = new MutationObserver((records) => {
    if (!focused()) return;
    for (const record of records) {
      const line = record.target;
      if (!line.hidden && line.textContent) toast(line.textContent);
    }
  });
  for (const id of ["weaveProjectStatus", "tessProjectStatus", "projectStatus"]) {
    if (el(id)) projectObserver.observe(el(id), { childList: true });
  }
  // Native menu actions target the document, outside the shadow tree.
  function commit() {
    if (!focused()) return;
    const input = root.activeElement;
    if (input?.type === "number") input.blur();
    if (editing) {
      const slider = $("sl-" + editing);
      if (slider) applyField({ target: slider }, true);
    }
  }
  root.addEventListener("pointercancel", commit);
  window.addEventListener("blur", commit);
  window.claylineSurfaceEditor = Object.freeze({
    notify,
    wallVisible,
    isOpen: focused,
    needsSamples: () => focused() && !wall && !flat && !plain && (images || panel === "flow"),
    isAdjusting: () => !!editing,
    spaceMouseMotion: (...args) => focused() && !flat && orbit.spaceMouseMotion(...args),
    commit,
    modeChanged,
    present,
    close: finishEditor,
  });
  Promise.all([styled, shellStyled, api.ready])
    .then(async () => {
      installNavigation();
      cameraButtons();
    })
    .catch((error) => {
      finishEditor();
      console.error("Weave editor could not start", error);
    });
})();
