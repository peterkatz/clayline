"use strict";

// Shape Maker is a draft over one Mesh Mode document. Only Done creates
// a File, so a session of sculpting occupies one place on the model shelf.
(() => {
  const geometry = window.ClaylineVesselGeometry;
  const units = window.claylineUnits;
  const bridge = window.webkit?.messageHandlers?.claylineWeaves;
  const clamp = (x, lo, hi) => Math.min(hi, Math.max(lo, x));
  const copy = (value) => JSON.parse(JSON.stringify(value));
  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  const mm = (value) => Number(units.fromMm(value).toFixed(units.label() === "mm" ? 2 : 4));
  const presets = {
    Cylinder: [1.3, [[0, 1], [.25, 1], [.5, 1], [.75, 1], [1, 1]]],
    Cone: [1.2, [[0, 1], [.5, .65], [1, .3]]],
    Sphere: [.9, [[0, .44], [.1, .695], [.25, .893], [.5, 1], [.75, .893], [.9, .695], [1, .44]]],
    Vase: [1.48, [[0, .61], [.34, 1], [.54, .9], [.86, .45], [1, .54]]],
    Bottle: [1.72, [[0, .84], [.21, 1], [.54, .98], [.78, .38], [.95, .33], [1, .36]]],
    Bowl: [.52, [[0, .48], [.14, .69], [.42, .89], [.74, .98], [1, 1]]],
  };
  const outlines = {
    Circle: { footprint: "circle" },
    Oval: { footprint: "oval" },
    Triangle: { footprint: "polygon", count: 3 },
    Square: { footprint: "polygon", count: 4 },
    Polygon: { footprint: "polygon", count: 6 },
    Star: { footprint: "star", count: 5 },
    Flower: { footprint: "flower", count: 6 },
  };
  const cylinder = {
    footprint: "circle", count: 5, depth: .33, roundness: .24,
    height: 130, diameter: 100, twist: 0, points: presets.Cylinder[1],
  };
  const pointed = (spec) => spec.points.at(-1)[1] === 0;
  const profileName = (spec) => spec.coneRim !== undefined ? "Cone"
    : Object.keys(presets).find((name) => same(presets[name][1], spec.points));
  const presetName = (spec) => spec.footprint === "polygon"
    ? (spec.count === 3 ? "Triangle" : spec.count === 4 ? "Square" : "Polygon")
    : spec.footprint[0].toUpperCase() + spec.footprint.slice(1);
  const outlineName = end => end.custom ? "Custom" : presetName(end);
  const outlineOf = ({ footprint, count, depth, roundness, custom }) =>
    ({ footprint, count, depth, roundness, ...(custom && { custom }) });
  function chooseOutline(end, name) {
    delete end.custom;
    Object.assign(end, outlines[name]);
  }
  const round = end => end.footprint === "circle" && !end.custom;

  // The project's own source OBJ is the portable copy. Never parse an
  // entire imported mesh just to decide whether it offers an Edit action.
  const recipes = new WeakMap();
  async function readRecipe(file) {
    if (!/\.obj$/i.test(file.name)) return null;
    try {
      const header = await file.slice(0, 32768).text();
      const prefix = /^# Clayline vessel v[123] /.exec(header);
      if (!prefix || !header.includes("\n")) return null;
      const saved = JSON.parse(header.slice(prefix[0].length, header.indexOf("\n")));
      if (!geometry.validate(saved)) return null;
      const shape = Object.fromEntries(Object.keys(cylinder).map((key) => [key, saved[key]]));
      if (saved.custom) shape.custom = saved.custom;
      if (saved.rim) {
        shape.rim = outlineOf(saved.rim);
        shape.transition = saved.transition;
      }
      if (saved.handles) shape.handles = saved.handles;
      // The last dot defines the actual geometry. Remember the opening so
      // even a saved, hand-shaped cone can switch back to its previous rim.
      if (saved.coneRim !== undefined || pointed(saved) || profileName(saved) === "Cone") {
        shape.coneRim = saved.coneRim ?? presets.Cone[1].at(-1)[1];
      }
      return shape;
    } catch {
      return null;
    }
  }

  let observed, waiting, recipe;
  function sync(file, blocked) {
    if (observed === file && waiting === blocked) return;
    observed = file;
    waiting = blocked;
    recipe = null;
    const button = document.getElementById("weaveShapeMaker");
    button.hidden = blocked || Boolean(file);
    button.textContent = "Shape Maker…";
    if (!file || blocked) return;
    if (!recipes.has(file)) recipes.set(file, readRecipe(file));
    recipes.get(file).then((saved) => {
      if (observed !== file || waiting || !saved) return;
      recipe = saved;
      button.textContent = "Edit in Shape Maker…";
      button.hidden = false;
    });
  }

  const icon = (d) => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`;
  const silhouette = (points, x, base, r, h, handles) => {
    const steps = Math.ceil(Math.max(100, h));
    const side = Array.from({ length: steps + 1 }, (_, i) =>
      [r * geometry.sample(points, i / steps, handles), base - h * i / steps]);
    const path = (sign) => side.map(([dx, y]) => `${(x + sign * dx).toFixed(2)},${y.toFixed(2)}`);
    return "M" + path(-1).concat(path(1).reverse()).join("L") + "Z";
  };

  function choices(items, kind) {
    return Object.keys(items).map((name) => {
      let path;
      if (kind !== "profile") {
        const ring = geometry.outline({ ...cylinder, ...outlines[name] });
        const angle = name === "Square" ? Math.PI / 4 : -Math.PI / 2;
        const c = 18 * Math.cos(angle), s = 18 * Math.sin(angle);
        path = "M" + ring.map(([x,y]) =>
          `${(22 + c*x - s*y).toFixed(2)},${(22 + s*x + c*y).toFixed(2)}`).join("L") + "Z";
      } else {
        const [aspect, points] = presets[name];
        const w = Math.min(38, 36 / aspect);
        path = silhouette(points, 22, 22 + aspect*w/2, w/2, aspect*w);
      }
      return `<button data-${kind}="${name}" aria-pressed="false" aria-label="${name}" title="${name}">
        <svg viewBox="0 0 44 44" aria-hidden="true"><path d="${path}"/></svg>${kind === "profile" ? `<span>${name}</span>` : ""}</button>`;
    }).join("");
  }

  function number(key, name, suffix = units.label()) {
    return `<label class="sm-number"><span>${name}</span>
      <span class="sm-box"><input type="number" step="any" data-number="${key}" aria-label="${name}"><small>${suffix}</small></span></label>`;
  }
  const controls = {
    height: ["Height", 10, 600], diameter: ["Diameter", 10, 600],
    count: ["Points", 3, 12, ""], depth: ["Depth", 5, 60, "%"],
    roundness: ["Round corners", 0, 100, "%"], twist: ["Twist", -180, 180, "°"],
    start: ["Start", 0, 90, "%"], end: ["End", 10, 100, "%"],
  };
  const outlineControls = ["count", "depth", "roundness"];
  const rimKey = key => "rim" + key[0].toUpperCase() + key.slice(1);
  const localKey = key => key.startsWith("rim") ? key[3].toLowerCase() + key.slice(4) : key;
  for (const key of outlineControls) controls[rimKey(key)] = controls[key];
  function slider(key) {
    const [name, min, max, unit] = controls[key];
    return `<div class="sm-control" data-control="${key}">
      ${number(key, name, unit)}
      <input type="range" min="${min}" max="${max}" data-range="${key}" aria-label="${name}">
    </div>`;
  }

  function reachSlider(key, label) {
    return `<div class="sm-control sm-reach" data-reach="${key}">
      ${number(key, label)}
      <input type="range" step="any" data-range="${key}" aria-label="${label}">
    </div>`;
  }

  function markup() {
    return `<header>
      <h1>${icon("M5 3h14M7 3c3 6-4 8-3 13 .3 2 2 4 3 5h10c1-1 2.7-3 3-5 1-5-6-7-3-13M7 21h10M6 11h12M4 16h16")}Shape Maker</h1>
      <div class="sm-actions">
        <button data-action="undo" title="Undo" aria-label="Undo">${icon("M9 7 4 12l5 5M5 12h8a6 6 0 0 1 6 6")}</button>
        <button data-action="redo" title="Redo" aria-label="Redo">${icon("m15 7 5 5-5 5M19 12h-8a6 6 0 0 0-6 6")}</button>
        <button data-action="cancel">Cancel</button><button data-action="done">Done</button>
      </div>
    </header>
    <div class="sm-body">
      <aside class="sm-left" aria-label="Foot, rim and size">
        <div class="sm-heading sm-end-heading">
          <h2>Foot <span class="sm-foot-name"></span></h2>
          <button data-customize="foot" aria-label="Customize foot" aria-haspopup="dialog">Customize…</button>
        </div>
        <div class="sm-choices sm-outlines" role="group" aria-label="Foot">${choices(outlines, "outline")}</div>
        <div class="sm-controls sm-foot-controls">${outlineControls.map(slider).join("")}</div>
        <div class="sm-section">
          <div class="sm-heading sm-end-heading"><h2>Rim <span class="sm-rim-name"></span></h2>
            <button data-action="match" aria-pressed="true" title="Use the same shape and settings at both ends">
              ${icon("M9 15l6-6m-5 0 4-4a4 4 0 0 1 6 6l-4 4m-2 0-4 4a4 4 0 0 1-6-6l4-4")}Match foot</button>
            <button data-customize="rim" aria-label="Customize rim" aria-haspopup="dialog">Customize…</button>
          </div>
          <div class="sm-choices sm-outlines" role="group" aria-label="Rim">${choices(outlines, "rim")}</div>
          <div class="sm-controls sm-rim-controls">${outlineControls.map(key => slider(rimKey(key))).join("")}</div>
        </div>
        <div class="sm-section sm-transition" hidden>
          <h2>Transition</h2>
          <svg role="img" aria-label="Cross sections from foot to rim" viewBox="0 0 250 42"></svg>
          <div class="sm-controls">${slider("start")}${slider("end")}</div>
        </div>
        <div class="sm-controls">${slider("twist")}</div>
        <div class="sm-section"><h2>Size</h2>
          <div class="sm-controls">${slider("height")}${slider("diameter")}</div>
          <p>Diameter includes the outermost tips.</p>
        </div>
        <label class="switch-row sm-floor">
          <span><strong>Add a bottom</strong><small id="smBottomHint"></small></span>
          <input type="checkbox" role="switch" id="smBottom" aria-label="Add a bottom" aria-describedby="smBottomHint">
        </label>
      </aside>
      <section class="sm-stage" aria-label="Vessel preview">
        <div class="sm-tabs" role="group" aria-label="View">
          <button data-view="perspective" aria-pressed="true">3D</button>
          <button data-view="front" aria-pressed="false">Front</button>
          <button data-view="top" aria-pressed="false">Top</button>
          <button data-view="bottom" aria-pressed="false">Bottom</button>
        </div>
        <div class="sm-model"><canvas tabindex="0" aria-label="Drag or use the arrow keys to turn the vessel. Double-click to reset."></canvas></div>
        <div class="sm-caption"><strong></strong><p class="sm-note">Drag to turn · Double-click to reset the view</p></div>
        <div role="alert" hidden></div>
      </section>
      <aside class="sm-right" aria-label="Wall profile">
        <h2>Wall shape <span class="sm-profile-name"></span></h2>
        <div class="sm-choices" role="group" aria-label="Wall shape">${choices(presets, "profile")}</div>
        <div class="sm-tabs sm-cone" role="group" aria-label="Cone top" hidden>
          <button data-top="open" aria-pressed="true">${icon("M3 21 9 4m6 0 6 17H3M9 4a3 1.3 0 1 0 6 0 3 1.3 0 1 0-6 0")}Open top</button>
          <button data-top="closed" aria-pressed="false">${icon("M3 21 12 3l9 18Z")}Closed top</button>
        </div>
        <div class="sm-section sm-wall">
          <div class="sm-heading"><h2>Shape the wall</h2><button data-action="add">+ Point</button></div>
          <p class="sm-help"></p>
          <div class="sm-plot" role="group" aria-label="Side profile">
            <svg aria-hidden="true"><path class="sm-fill"/><path class="sm-axis"/><path class="sm-guide"/><path class="sm-arms"/></svg>
            <button class="sm-lift" aria-label="Drag to change height" title="Drag up or down to change height">${icon("M7 8l5-5 5 5m-5-5v18m-5-5 5 5 5-5")}</button>
            <button class="sm-grip" data-grip="above" aria-label="Curve above" hidden></button>
            <button class="sm-grip" data-grip="below" aria-label="Curve below" hidden></button>
          </div>
          <div class="sm-heading"><h3></h3><button data-action="remove" title="Remove the selected point (Delete)">Remove point</button></div>
          <div class="sm-coordinates">${number("width", "Diameter here")}${number("rise", "From base")}</div>
          <div class="sm-heading sm-curve-heading"><h3>Handles</h3>
            <button data-action="link" aria-pressed="true" aria-label="Link handles">
              ${icon("M9 15l6-6m-5 0 4-4a4 4 0 0 1 6 6l-4 4m-2 0-4 4a4 4 0 0 1-6-6l4-4")}<span>Linked</span>
            </button>
            <button data-action="auto" title="Restore the automatic curve at this point">Auto curve</button>
          </div>
          ${reachSlider("above", "Above")}${reachSlider("below", "Below")}
        </div>
      </aside>
    </div>`;
  }

  let dialog, preview, history, observer, session, spec, bottom, selected, drag, editor;
  const $ = (selector) => dialog.querySelector(selector);
  const all = (selector) => dialog.querySelectorAll(selector);
  const isOpen = () => Boolean(dialog?.open);
  const action = (name) => $(`[data-action="${name}"]`);
  const alert = (message = "") => {
    $("[role=alert]").textContent = message;
    $("[role=alert]").hidden = !message;
  };
  function request(file, placement, apply, floor) {
    if (isOpen() || waiting || file !== observed || (file && !recipe)) return;
    session = { source: file, placement, apply, original: recipe, floor };
    if (bridge) bridge.postMessage("shapemaker");
    else present();
  }

  function present() {
    if (!session || session.source !== observed || waiting || isOpen()) return false;
    spec = copy(session.original || cylinder);
    bottom = session.floor.on;
    selected = Math.floor(spec.points.length / 2);
    dialog = document.createElement("dialog");
    dialog.id = "shapeMaker";
    dialog.setAttribute("aria-label", "Shape Maker");
    dialog.classList.toggle("sm-sheet", Boolean(bridge));
    dialog.innerHTML = markup();
    document.body.append(dialog);
    dialog.showModal();
    history = window.ClaylineStudioState.createHistory({
      onChange: ({ canUndo, canRedo }) => {
        action("undo").disabled = !canUndo;
        action("redo").disabled = !canRedo;
      },
    });
    history.seed({ spec, bottom, selected });
    const p = session.placement;
    if (session.source) {
      $(".sm-note").textContent = p.fit_height
        ? `Mesh Mode will still scale this form to ${units.fmt(p.fit_height)} tall.`
        : "Placement, Weaves and Images stay in Mesh Mode.";
    }
    preview = window.ClaylineVesselPreview($("canvas"));
    observer = new ResizeObserver(drawProfile);
    observer.observe($(".sm-plot"));
    bind();
    render();
    action("done").focus({ preventScroll: true });
    return true;
  }

  function close() {
    if (dialog) {
      editor?.cancel();
      observer?.disconnect();
      preview?.dispose();
      dialog.close();
      dialog.remove();
    }
    dialog = preview = history = observer = session = spec = drag = lastSections = null;
    bridge?.postMessage("close");
  }

  function finish() {
    if ($('[aria-invalid="true"]')) {
      $('[aria-invalid="true"]').focus();
      return;
    }
    const reshaped = !same(session.original, spec);
    if (!reshaped && bottom === session.floor.on) return close();
    const ends = outlineName(spec) + (spec.rim ? "-to-" + outlineName(spec.rim) : "");
    const name = `${ends}-${pointed(spec) ? "Closed-Cone" : profileName(spec) || "Vessel"}.obj`;
    try {
      // The floor is a slicing setting. The OBJ remains a closed volume.
      const file = reshaped ? new File([geometry.obj(spec)], name, { type: "model/obj" }) : session.source;
      if (reshaped) recipes.set(file, Promise.resolve(copy(spec)));
      if (!session.apply(file, bottom)) {
        alert("The model changed while Shape Maker was open. Cancel to return to Mesh Mode.");
        return;
      }
      close();
    } catch (error) {
      alert("Couldn’t make this form. Check the dimensions and try again.");
      console.error(error);
    }
  }

  function step(direction) {
    if (editor) return editor.step(direction);
    if (drag) return true;
    clearInvalid();
    const next = history[direction]();
    if (next) ({ spec, bottom, selected } = next);
    render();
    return true;
  }

  function commit() {
    fitCurve();
    history.push({ spec, bottom, selected });
    render();
  }
  // Selection belongs to the edit it describes. Moving between dots should
  // never consume Undo, and undoing a pull should restore the previous grips.
  function selectPoint(index) {
    if (selected === index) return;
    selected = index;
    history.amend(entry => ({ ...entry, selected }));
  }
  function setButtons(group, key) {
    all(`[data-${group}]`).forEach((button) => button.setAttribute("aria-pressed", button.dataset[group] === key));
  }
  function drawEnd(end, rim) {
    const name = outlineName(end);
    $(rim ? ".sm-rim-name" : ".sm-foot-name").textContent = name;
    setButtons(rim ? "rim" : "outline", name);
    const { footprint } = end;
    const polygon = footprint === "polygon", star = footprint === "star", flower = footprint === "flower";
    const visible = { count: polygon || star || flower, depth: flower || star, roundness: polygon || star };
    for (const key of outlineControls) {
      const row = $(`[data-control="${rim ? rimKey(key) : key}"]`);
      row.hidden = !!end.custom || !visible[key] || (rim && !spec.rim);
      const label = key === "count" ? (polygon ? "Sides" : star ? "Points" : "Petals") : controls[key][0];
      row.querySelector(".sm-number > span").textContent = label;
      row.querySelectorAll("input").forEach(input => input.setAttribute(
        "aria-label", (rim ? "Rim " : "Foot ") + label.toLowerCase()));
    }
  }
  function customize(rim) {
    const end = outlineOf(rim ? spec.rim || spec : spec);
    // Only Apply may detach a matched rim, and the whole edit is one undo.
    function draft(custom) {
      const next = { ...spec };
      if (rim) {
        next.rim = { ...end };
        next.transition ??= [.2, .8];
      }
      const target = rim ? next.rim : next;
      if (custom) target.custom = custom;
      else delete target.custom;
      if (round(next) && round(next.rim || next)) next.twist = 0;
      return next;
    }
    editor = window.ClaylineOutlineEditor({
      parent: dialog, end, rim, name: presetName(end), matched: !spec.rim, twist: spec.twist,
      update: custom => preview.update(same(custom, end.custom) ? spec : draft(custom), bottom),
      finish(custom) {
        editor = null;
        if (same(custom, end.custom)) return preview.update(spec, bottom);
        spec = draft(custom);
        commit();
      },
    });
  }
  let lastSections;
  function drawTransition() {
    const area = $(".sm-transition");
    area.hidden = !spec.rim;
    if (!spec.rim) return;
    const key = JSON.stringify([outlineOf(spec), spec.rim, spec.transition]);
    if (key === lastSections) return;
    lastSections = key;
    const { foot, rim } = geometry.sections(spec);
    area.querySelector("svg").innerHTML = Array.from({ length: 5 }, (_, i) => {
      const weight = geometry.blend(spec.transition, i / 4);
      const path = foot.map(([x, y], j) => {
        const [u, v] = rim ? rim[j] : foot[j];
        return (25 + 50 * i + 18 * (y + weight * (v - y))).toFixed(2)
          + "," + (21 - 18 * (x + weight * (u - x))).toFixed(2);
      });
      return `<path d="M${path.join("L")}Z"/>`;
    }).join("");
  }
  function render() {
    const { diameter, height } = spec;
    drawEnd(spec, false);
    drawEnd(spec.rim || spec, true);
    action("match").setAttribute("aria-pressed", !spec.rim);
    drawTransition();
    setButtons("profile", profileName(spec));
    $(".sm-profile-name").textContent = profileName(spec) || "Custom";
    const { count, reason } = session.floor;
    $("#smBottom").checked = bottom;
    $("#smBottom").disabled = Boolean(reason);
    $(".sm-floor").title = reason || "Change the layer count under Inside and floor in Mesh Mode.";
    $("#smBottomHint").textContent = reason || (bottom
      ? `${count} ${count === 1 ? "layer" : "layers"}` : "Open base");
    const cone = spec.coneRim !== undefined;
    $(".sm-cone").hidden = !cone;
    setButtons("top", pointed(spec) ? "closed" : "open");
    $(".sm-help").textContent = cone
      ? pointed(spec) ? "Pull the tip outward to reopen the cone." : "Pull the rim to the center to close the cone."
      : `Drag squares to bend. ${bridge ? "Option" : "Alt"}-drag just one side.`;
    $('[data-control="twist"]').hidden = round(spec) && round(spec.rim || spec);
    $(".sm-caption strong").textContent = `${mm(height)} ${units.label()} tall · Ø ${mm(diameter)} ${units.label()}`;
    drawProfile();
    showValues();
    preview.update(spec, bottom);
  }

  // Keep the other handles at their physical widths, even when the widest
  // point changes. Only the global Diameter control rescales the whole form.
  function widths() {
    return spec.points.map(([, r]) => r * spec.diameter);
  }
  function scaleSlopes(factor) {
    for (const arm of spec.handles || []) {
      for (let i = 2; i < arm.length; i++) arm[i] *= factor;
    }
  }
  // Turning a handle can make a bulge between dots. Keep the diameter
  // field accurate without moving any of the artist's dots in mm.
  function fitCurve() {
    const peak = geometry.peak(spec.points, spec.handles);
    if (Math.abs(peak - 1) < 1e-12) return;
    spec.diameter = clamp(peak * spec.diameter, 10, 600);
    for (const p of spec.points) p[1] /= peak;
    scaleSlopes(1 / peak);
    if (spec.coneRim !== undefined && !pointed(spec)) spec.coneRim = spec.points.at(-1)[1];
  }
  function normalize(values) {
    const previous = spec.diameter;
    spec.diameter = Math.max(...values);
    scaleSlopes(previous / spec.diameter);
    spec.points.forEach((p, i) => {
      p[1] = values[i] === 0 ? 0 : Math.max(.08, values[i] / spec.diameter);
    });
  }
  const atConeTop = () => spec.coneRim !== undefined && selected === spec.points.length - 1;
  function setConeTop(diameter) {
    const values = widths(), rim = values.at(-1);
    if (diameter === rim) return;
    if (rim > 0) spec.coneRim = rim / spec.diameter;
    // On a straight taper the middle dot follows the line. Leave a wall
    // that was pulled into a custom curve at its existing widths.
    const straight = spec.points.every(([t], i) =>
      Math.abs(values[i] - (values[0] * (1 - t) + rim * t)) < 1e-8);
    if (straight) {
      spec.points.forEach(([t], i) => { values[i] = values[0] * (1 - t) + diameter * t; });
    }
    values[values.length - 1] = diameter;
    normalize(values);
    spec.diameter = Math.max(10, spec.diameter);
    if (diameter > 0) spec.coneRim = spec.points.at(-1)[1];
  }
  function limits(key) {
    if (isReach(key)) {
      const grip = gripFor(key);
      if (!grip) return [0, 0];
      const span = grip.span * spec.height;
      return [grip.minimum * span, grip.limit * span];
    }
    if (key === "start") return [0, (spec.transition?.[1] ?? .8) * 100 - 10];
    if (key === "end") return [(spec.transition?.[0] ?? .2) * 100 + 10, 100];
    if (key === "width") {
      const others = widths().filter((width, i) => i !== selected && width > 0);
      const max = Math.max(...others);
      return [max < 10 ? 10 : max * .08, Math.min(600, Math.min(...others) / .08)];
    }
    if (key === "rise") {
      const before = spec.points[selected - 1], after = spec.points[selected + 1];
      return [(before ? before[0] + .03 : 0) * spec.height, (after ? after[0] - .03 : 1) * spec.height];
    }
    return controls[key].slice(1, 3);
  }
  function getValue(key) {
    if (isReach(key)) {
      const grip = gripFor(key);
      return grip ? grip.reach * grip.span * spec.height : null;
    }
    if (key === "width") return spec.diameter * spec.points[selected][1];
    if (key === "rise") return spec.height * spec.points[selected][0];
    if (key === "start") return (spec.transition?.[0] ?? .2) * 100;
    if (key === "end") return (spec.transition?.[1] ?? .8) * 100;
    const target = key.startsWith("rim") ? spec.rim || spec : spec;
    const field = localKey(key);
    if (field === "depth" || field === "roundness") return target[field] * 100;
    return target[field];
  }
  const isReach = key => key === "above" || key === "below";
  const gripFor = key => geometry.grip(spec.points, spec.handles, selected, key === "above" ? 1 : -1);
  const automatic = () => [geometry.autoReach, geometry.autoReach];
  const isAuto = pair => !geometry.turned(pair) && pair.every(x => x === geometry.autoReach);
  function cleanHandles() {
    if (spec.handles?.every(isAuto)) delete spec.handles;
  }
  function setReach(key, mm) {
    const grip = gripFor(key);
    if (!grip) return;
    spec.handles ??= spec.points.map(automatic);
    spec.handles[selected][key === "above" ? 1 : 0] = clamp(mm / spec.height / grip.span, grip.minimum, grip.limit);
    cleanHandles();
  }
  const linked = () => !geometry.split(spec.handles?.[selected]);
  function manualArm() {
    spec.handles ??= spec.points.map(automatic);
    const arm = spec.handles[selected];
    if (!geometry.turned(arm)) {
      const below = gripFor("below"), above = gripFor("above");
      // Start at the visible lengths, including a clipped automatic grip.
      arm[0] = below?.reach ?? geometry.autoReach;
      arm[1] = above?.reach ?? geometry.autoReach;
      arm.push((below || above).gradient);
    }
    return arm;
  }
  function toggleLink() {
    const arm = manualArm();
    if (linked()) arm.push(arm[2]);
    else {
      // Rejoin along the line through the two grips.
      const a = gripFor("below").point, b = gripFor("above").point;
      arm.splice(2, 2, (b[1] - a[1]) / (b[0] - a[0]));
    }
  }
  function moveGrip(key, dx, dy, separate) {
    if (!dx && !dy) return;
    const direction = key === "above" ? 1 : -1;
    const index = direction === 1 ? 1 : 0;
    const own = gripFor(key), other = gripFor(direction === 1 ? "below" : "above");
    const [z, r] = spec.points[selected];
    const radius = spec.diameter / 2;
    const reach = clamp(own.reach + direction * dy / spec.height / own.span,
      geometry.turnedMin, geometry.maxReach);
    const dz = direction * own.span * reach;
    const widest = geometry.widestDot(spec.points);
    const x = clamp(own.point[1] + dx / radius, Math.min(r, .04 * widest), 2 * widest);
    const gradient = (x - r) / dz;
    if (separate && other && linked()) toggleLink();
    const arm = manualArm();
    arm[index] = reach;
    if (!linked()) {
      arm[2 + index] = gradient;
    } else {
      arm[2] = gradient;
      // The far handle rotates without stretching as the near one moves.
      if (other) {
        const length = Math.hypot((other.point[0] - z) * spec.height, (other.point[1] - r) * radius);
        const newSpan = length / Math.hypot(spec.height, gradient * radius);
        arm[1 - index] = clamp(newSpan / other.span, geometry.turnedMin, geometry.maxReach);
      }
    }
  }
  const dimensional = (key) => isReach(key) || ["width", "rise", "diameter", "height"].includes(key);
  function clearInvalid() {
    all('[aria-invalid="true"]').forEach((input) => input.removeAttribute("aria-invalid"));
  }
  function showValues() {
    if (!$('[aria-invalid="true"]')) alert();
    all("[data-number]").forEach((input) => {
      const key = input.dataset.number;
      if (input.hasAttribute("aria-invalid")) return;
      const value = getValue(key);
      input.disabled = value === null || (key === "rise" && endpoint());
      input.value = value === null ? "" : dimensional(key) ? mm(value) : Number(value.toFixed(3));
    });
    all("[data-range]").forEach((input) => {
      const key = input.dataset.range;
      if (isReach(key)) {
        const length = getValue(key);
        input.disabled = length === null;
        if (input.disabled) {
          input.value = input.min;
          input.style.setProperty("--fill", "0%");
          input.removeAttribute("aria-valuetext");
          return;
        }
        [input.min, input.max] = limits(key);
        input.value = length;
        input.setAttribute("aria-valuetext", units.fmt(length));
      } else {
        input.value = getValue(key);
        input.setAttribute("aria-valuetext", dimensional(key) ? units.fmt(getValue(key)) : `${Number(getValue(key).toFixed(3))}${controls[key][3]}`);
      }
      const interval = input.max - input.min;
      input.style.setProperty("--fill", `${interval ? 100 * (input.value - input.min) / interval : 0}%`);
    });
    action("auto").disabled = !spec.handles || isAuto(spec.handles[selected]);
    const link = action("link");
    link.hidden = endpoint();
    link.setAttribute("aria-pressed", linked());
    link.querySelector("span").textContent = linked() ? "Linked" : "Split";
    link.title = linked() ? "Split the handles to bend each side separately" : "Link the handles for a smooth curve";
  }
  function change(key, value) {
    if (key === "width") {
      if (atConeTop()) return setConeTop(value);
      const values = widths();
      values[selected] = value;
      normalize(values);
    } else if (key === "rise") {
      if (!endpoint()) spec.points[selected][0] = value / spec.height;
    } else if (isReach(key)) {
      setReach(key, value);
    } else if (key === "start" || key === "end") {
      spec.transition[key === "start" ? 0 : 1] = clamp(value, ...limits(key)) / 100;
    } else {
      const target = key.startsWith("rim") ? spec.rim : spec;
      const field = localKey(key);
      target[field] = field === "depth" || field === "roundness" ? value / 100 : value;
    }
  }

  function typed(input) {
    const key = input.dataset.number;
    const [lo, hi] = limits(key);
    const dimension = dimensional(key);
    const x = input.valueAsNumber;
    // A limit such as one third of a span may round outwards in the field.
    // Accept the limit as displayed, keeping the true bound in the recipe.
    const n = !dimension ? x : x === mm(lo) ? lo : x === mm(hi) ? hi : units.toMm(x);
    const tip = key === "width" && atConeTop();
    const count = localKey(key) === "count";
    if (!Number.isFinite(n) || (n < lo - 1e-8 && !(tip && n === 0)) || n > hi + 1e-8 || (count && !Number.isInteger(n))) {
      input.setAttribute("aria-invalid", "true");
      const range = dimension ? `${mm(lo)} to ${mm(hi)} ${units.label()}` : `${Number(lo.toFixed(3))} to ${Number(hi.toFixed(3))}${controls[key][3]}`;
      const prefix = tip ? "0 for a closed top or " : count ? "a whole number from " : "";
      alert(`${input.getAttribute("aria-label")} must be ${prefix}${range}.`);
      return;
    }
    input.removeAttribute("aria-invalid");
    change(key, tip && n === 0 ? 0 : clamp(n, lo, hi));
    commit();
  }

  function endpoint() {
    return selected === 0 || selected === spec.points.length - 1;
  }
  function canRemove(i) {
    return i > 0 && spec.points.length > 2;
  }
  function pointName(i) {
    if (i === spec.points.length - 1) return pointed(spec) ? "Tip" : "Rim";
    return i === 0 ? "Base" : `Point ${i}`;
  }
  function frame() {
    const { clientWidth: w, clientHeight: h } = $(".sm-plot");
    // Fit all turned handles so selecting another dot never zooms the wall.
    let extent = 1;
    spec.handles?.forEach((arm, i) => {
      if (!geometry.turned(arm)) return;
      for (const side of [-1, 1]) {
        const grip = geometry.grip(spec.points, spec.handles, i, side);
        if (grip) extent = Math.max(extent, grip.point[1]);
      }
    });
    const scale = Math.min((w - 48) / (spec.diameter * extent), (h - 62) / spec.height);
    return { x: w / 2, base: h - 19, scale: Math.max(.05, scale) };
  }
  function drawProfile() {
    if (!isOpen()) return;
    const plot = $(".sm-plot");
    const { x, base, scale: startScale } = drag?.frame || frame();
    // Track the pointer one-to-one until the wall reaches the plot edge.
    // Then zoom the drawing out so a long pull can keep stretching it.
    const scale = Math.min(startScale, (2 * x - 24) / spec.diameter, (base - 42) / spec.height);
    const h = spec.height * scale, r = spec.diameter * scale / 2;
    const y = base - spec.points[selected][0] * h;
    $(".sm-fill").setAttribute("d", silhouette(spec.points, x, base, r, h, spec.handles));
    $(".sm-axis").setAttribute("d", `M${x} 0V${base}M0 ${base}H${x*2}`);
    $(".sm-guide").setAttribute("d", `M0 ${y}H${x*2}`);
    $(".sm-lift").style.top = `${base - h - 26}px`;
    const p = spec.points[selected];
    const arms = [];
    for (const button of all("[data-grip]")) {
      const key = button.dataset.grip, grip = gripFor(key);
      // Closely spaced dots always remain movable. The corresponding
      // length slider still works when there's no room for the square.
      button.hidden = !grip || (drag?.grip !== key && spec.points.some(([t, size]) =>
        Math.hypot((t - grip.point[0]) * h, (size - grip.point[1]) * r) < 12));
      if (button.hidden) continue;
      const left = x + r * grip.point[1], top = base - h * grip.point[0];
      button.style.left = `${left}px`;
      button.style.top = `${top}px`;
      button.title = `Curve ${key} · ${units.fmt(grip.reach * grip.span * spec.height)} · Drag to turn or stretch`;
      button.setAttribute("aria-label", button.title);
      arms.push(`M${x + r * p[1]} ${y}L${left} ${top}`);
    }
    $(".sm-arms").setAttribute("d", arms.join(""));
    const handles = all("[data-point]");
    if (handles.length !== spec.points.length) {
      handles.forEach((b) => b.remove());
      spec.points.forEach((_, i) => {
        const handle = document.createElement("button");
        handle.dataset.point = i;
        handle.className = "sm-point";
        plot.append(handle);
      });
    }
    all("[data-point]").forEach((handle, i) => {
      const [t, size] = spec.points[i];
      handle.style.left = `${x + r * size}px`;
      handle.style.top = `${base - h * t}px`;
      handle.setAttribute("aria-pressed", selected === i);
      handle.setAttribute("aria-label", `${pointName(i)}, ${units.fmt(size * spec.diameter)} across at ${units.fmt(spec.height * t)}`);
      handle.title = `${pointName(i)} · Drag or use arrow keys${canRemove(i) ? " · Delete to remove" : ""}`;
    });
    $(".sm-heading h3").textContent = pointName(selected);
    const remove = action("remove");
    remove.disabled = !canRemove(selected);
    remove.title = remove.disabled ? "Keep a base and one point above it"
      : endpoint() ? "Shorten to the next point down (Delete)" : "Remove this point (Delete)";
    action("add").disabled = spec.points.length >= 12;
  }

  function insertPoint(at, pulling = false) {
    if (spec.points.length >= 12) return;
    let gap = -1, chosen;
    // With no pointer, split the largest free section of wall.
    for (let i = 1; i < spec.points.length; i++) {
      const a = spec.points[i-1][0], b = spec.points[i][0];
      if (b - a < .06 - 1e-9) continue;
      if (at !== undefined && (at < a + .03 || at > b - .03)) continue;
      if (b - a <= gap) continue;
      gap = b - a;
      chosen = i;
    }
    if (chosen === undefined) return;
    const t = at ?? spec.points[chosen-1][0] + gap / 2;
    const radius = geometry.sample(spec.points, t, spec.handles), widest = geometry.widestDot(spec.points);
    spec.points.splice(chosen, 0, [t, Math.max(.08 * widest, radius)]);
    spec.handles?.splice(chosen, 0, automatic());
    // A dot on an outward bend can become the new widest anchor.
    if (radius > widest) normalize(widths());
    selected = chosen;
    if (pulling) return true;
    commit();
    $(`[data-point="${selected}"]`).focus({ preventScroll: true });
  }

  function trimTop() {
    // The dot below the rim becomes the rim at its existing height. Preserve
    // its incoming tangent before removing the neighbour that determines it.
    const i = spec.points.length - 2;
    const below = geometry.grip(spec.points, spec.handles, i, -1);
    const fraction = spec.points[i][0];
    spec.points.pop();
    spec.handles?.pop();
    spec.height = Math.max(controls.height[1], spec.height * fraction);
    for (const point of spec.points) point[0] /= fraction;
    scaleSlopes(fraction);
    const gradient = below.gradient * fraction;
    const automaticSlope = geometry.grip(spec.points, null, i, -1).gradient;
    if (geometry.turned(spec.handles?.[i]) || Math.abs(gradient - automaticSlope) > 1e-10) {
      spec.handles ??= spec.points.map(automatic);
      spec.handles[i] = [below.reach, geometry.autoReach, gradient];
    } else if (spec.handles) {
      spec.handles[i][1] = geometry.autoReach;
    }
    cleanHandles();
    selected = i;
    if (spec.coneRim !== undefined) spec.coneRim = spec.points[i][1];
  }
  function removePoint() {
    if (!canRemove(selected)) return;
    if (endpoint()) {
      trimTop();
    } else {
      spec.points.splice(selected, 1);
      spec.handles?.splice(selected, 1);
      cleanHandles();
      // If the last wide point disappears on a tiny piece, the remaining
      // widths must still fit the minimum diameter.
      normalize(widths());
      spec.diameter = Math.max(controls.diameter[1], spec.diameter);
    }
    commit();
    $(`[data-point="${selected}"]`).focus({ preventScroll: true });
  }

  function beginDrag(event) {
    if (drag || event.button !== 0) return;
    clearInvalid();
    const plot = $(".sm-plot");
    const handle = event.target.closest("button");
    const f = frame();
    const lift = handle?.classList.contains("sm-lift");
    const grip = handle?.dataset.grip;
    let previous, sign = 1;
    if (!handle) {
      const box = plot.getBoundingClientRect();
      const t = (box.top + plot.clientTop + f.base - event.clientY) / (spec.height * f.scale);
      const offset = event.clientX - box.left - plot.clientLeft - f.x;
      const wall = geometry.sample(spec.points, t, spec.handles) * spec.diameter * f.scale / 2;
      if (Math.abs(Math.abs(offset) - wall) > 10) return insertPoint(t);
      // Pull either side of the profile in one gesture. A new dot at the
      // grabbed height makes the bend easy to find and edit again.
      if (t < -.03 || t > 1.03) return;
      const nearest = spec.points.reduce((best, p, i) =>
        Math.abs(p[0] - t) < Math.abs(spec.points[best][0] - t) ? i : best, 0);
      if (spec.points.length === 12 || Math.abs(spec.points[nearest][0] - t) < .03) {
        // The mirrored side has no buttons. Pulling level with an existing
        // dot moves that dot instead of making an almost coincident one.
        selectPoint(nearest);
      } else {
        previous = { spec: copy(spec), selected };
        if (!insertPoint(t, true)) return;
      }
      sign = Math.sign(offset) || 1;
    } else if (!lift && !grip) {
      selectPoint(Number(handle.dataset.point));
    }
    // WebKit doesn't focus buttons clicked with a mouse. Keep the selected
    // point keyboard-active even after pointer capture retargets the click.
    event.preventDefault();
    (handle || $(`[data-point="${selected}"]`)).focus({ preventScroll: true });
    plot.setPointerCapture(event.pointerId);
    drag = {
      id: event.pointerId, x: event.clientX, y: event.clientY, frame: f, lift,
      previous, sign, grip, pulling: !handle, separate: event.altKey,
      start: copy(spec), rise: getValue("rise"), width: getValue("width"),
    };
    render();
  }
  function moveDrag(event) {
    if (event.pointerId !== drag?.id) return;
    const { frame: f, lift, start } = drag;
    const delta = (drag.y - event.clientY) / f.scale;
    spec = copy(start);
    if (lift) {
      spec.height = clamp(start.height + delta, 10, 600);
    } else if (drag.grip) {
      moveGrip(drag.grip, (event.clientX - drag.x) / f.scale, delta, drag.separate || event.altKey);
    } else {
      const [lo, hi] = limits("width");
      const width = drag.width + drag.sign * (event.clientX - drag.x) * 2 / f.scale;
      change("width", atConeTop() && width < lo / 2 ? 0 : clamp(width, lo, hi));
      if (!drag.pulling && !endpoint()) change("rise", clamp(drag.rise + delta, ...limits("rise")));
    }
    fitCurve();
    render();
  }
  function endDrag(event) {
    if (drag?.id !== event.pointerId) return;
    if (event.type === "pointercancel") {
      spec = drag.previous?.spec ?? drag.start;
      if (drag.previous) selected = drag.previous.selected;
    }
    const focus = drag.lift ? ".sm-lift" : drag.grip ? `[data-grip="${drag.grip}"]` : `[data-point="${selected}"]`;
    drag = null;
    commit();
    $(focus)?.focus({ preventScroll: true });
  }
  function nudge(event) {
    const handle = event.target.closest("[data-point],[data-grip],.sm-lift");
    if (!handle || drag || event.metaKey || event.ctrlKey) return;
    const grip = handle.dataset.grip;
    const lift = handle.classList.contains("sm-lift");
    if (!lift && ["Backspace", "Delete"].includes(event.key)) {
      event.preventDefault();
      event.stopPropagation();
      if (event.repeat) return;
      if (!grip) selectPoint(Number(handle.dataset.point));
      removePoint();
      return;
    }
    if (!event.key.startsWith("Arrow")) return;
    event.preventDefault();
    if (grip) {
      const step = event.shiftKey ? 5 : 1;
      const dx = ((event.key === "ArrowRight") - (event.key === "ArrowLeft")) * step;
      const dy = ((event.key === "ArrowUp") - (event.key === "ArrowDown")) * step;
      moveGrip(grip, dx, dy, event.altKey);
      commit();
      return;
    }
    if (!lift) selectPoint(Number(handle.dataset.point));
    const horizontal = event.key === "ArrowRight" || event.key === "ArrowLeft";
    const key = lift ? "height" : horizontal ? "width" : "rise";
    const sign = ["ArrowRight", "ArrowUp"].includes(event.key) ? 1 : -1;
    const [lo, hi] = limits(key);
    const next = getValue(key) + sign * (event.shiftKey ? 5 : 1);
    change(key, key === "width" && atConeTop() && next < lo && sign < 0 ? 0 : clamp(next, lo, hi));
    commit();
  }

  function bind() {
    dialog.addEventListener("cancel", (e) => { e.preventDefault(); close(); });
    for (const name of ["dragenter", "dragover", "dragleave", "drop"]) {
      dialog.addEventListener(name, (e) => { e.preventDefault(); e.stopPropagation(); });
    }
    $("canvas").addEventListener("vesselview", (e) => setButtons("view", e.detail));
    const plot = $(".sm-plot");
    plot.addEventListener("pointerdown", beginDrag);
    plot.addEventListener("pointermove", moveDrag);
    for (const name of ["pointerup", "pointercancel", "lostpointercapture"]) plot.addEventListener(name, endDrag);
    plot.addEventListener("keydown", nudge);
    dialog.addEventListener("click", (e) => {
      const button = e.target.closest("button");
      if (!button || drag) return;
      const { action: task, view, outline, rim, profile, point, top } = button.dataset;
      if (view) return preview.view(view);
      if (editor) return;
      if (task === "done") return finish();
      if (task === "cancel") return close();
      if (task === "undo" || task === "redo") return step(task);
      if ($('[aria-invalid="true"]')) {
        clearInvalid();
        showValues();
      }
      if (button.dataset.customize) return customize(button.dataset.customize === "rim");
      if (task === "add") return insertPoint();
      if (task === "remove") return removePoint();
      if (task === "link" && !endpoint()) {
        toggleLink();
        return commit();
      }
      if (task === "auto" && spec.handles) {
        spec.handles[selected] = automatic();
        cleanHandles();
        return commit();
      }
      if (task === "match" || rim) {
        if (task === "match" && spec.rim) {
          delete spec.rim;
          delete spec.transition;
        } else {
          spec.rim ??= outlineOf(spec);
          spec.transition ??= [.2, .8];
          if (rim && rim !== outlineName(spec.rim)) chooseOutline(spec.rim, rim);
        }
        if (round(spec) && round(spec.rim || spec)) spec.twist = 0;
        return commit();
      }
      if (top) {
        setConeTop(top === "closed" ? 0 : spec.coneRim * spec.diameter);
        commit();
        return;
      }
      if (point !== undefined) {
        selectPoint(Number(point));
        button.focus({ preventScroll: true });
        drawProfile();
        showValues();
      } else if (outline && outline !== outlineName(spec)) {
        chooseOutline(spec, outline);
        if (round(spec) && round(spec.rim || spec)) spec.twist = 0;
        commit();
      } else if (profile) {
        const [aspect, points] = presets[profile];
        spec.points = copy(points);
        delete spec.handles;
        if (profile === "Cone") spec.coneRim = points.at(-1)[1];
        else delete spec.coneRim;
        spec.height = clamp(spec.diameter * aspect, 10, 600);
        selected = Math.floor(spec.points.length / 2);
        commit();
      }
    });
    dialog.addEventListener("input", (e) => {
      const input = e.target;
      if (input.dataset.range) {
        clearInvalid();
        change(input.dataset.range, input.valueAsNumber);
        fitCurve();
        render();
      }
    });
    dialog.addEventListener("change", (e) => {
      const input = e.target;
      if (input.id === "smBottom") {
        bottom = input.checked;
        commit();
      }
      if (input.dataset.range) commit();
      if (input.dataset.number) typed(input);
    });
    dialog.addEventListener("focusin", (e) => {
      if (e.target.dataset.number) e.target.select();
    });
    dialog.addEventListener("keydown", (e) => {
      const input = e.target;
      if (input.dataset.number && (e.key === "Enter" || e.key === "Escape")) {
        e.preventDefault();
        if (e.key === "Escape") {
          input.removeAttribute("aria-invalid");
          showValues();
        }
        input.blur();
      }
    });
  }

  window.claylineShapeMaker = Object.freeze({
    sync, request, present, isOpen, step, close,
    hasChanges: () => isOpen() && (!!editor?.changed() || !same(session.original || cylinder, spec)
      || bottom !== session.floor.on || Boolean($('[aria-invalid="true"]'))),
    owns: (file) => Boolean(recipe && file === observed),
    pointed: (file) => Boolean(recipe && file === observed && pointed(recipe)),
  });
})();
