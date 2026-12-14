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
  const outlineName = (spec) => spec.footprint === "polygon"
    ? (spec.count === 4 ? "Square" : "Polygon")
    : spec.footprint[0].toUpperCase() + spec.footprint.slice(1);

  // The project's own source OBJ is the portable copy. Never parse an
  // entire imported mesh just to decide whether it offers an Edit action.
  const recipes = new WeakMap();
  async function readRecipe(file) {
    if (!/\.obj$/i.test(file.name)) return null;
    try {
      const prefix = "# Clayline vessel v1 ";
      const header = await file.slice(0, 4096).text();
      if (!header.startsWith(prefix) || !header.includes("\n")) return null;
      const saved = JSON.parse(header.slice(prefix.length, header.indexOf("\n")));
      if (!geometry.validate(saved)) return null;
      const shape = Object.fromEntries(Object.keys(cylinder).map((key) => [key, saved[key]]));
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
  const silhouette = (points, x, base, r, h) => {
    const side = Array.from({ length: 101 }, (_, i) => [r * geometry.sample(points, i / 100), base - h * i / 100]);
    const path = (sign) => side.map(([dx, y]) => `${(x + sign * dx).toFixed(2)},${y.toFixed(2)}`);
    return "M" + path(-1).concat(path(1).reverse()).join("L") + "Z";
  };

  function choices(items, kind) {
    return Object.keys(items).map((name) => {
      let path;
      if (kind === "outline") {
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
      return `<button data-${kind}="${name}" aria-pressed="false">
        <svg viewBox="0 0 44 44" aria-hidden="true"><path d="${path}"/></svg>${name}</button>`;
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
  };
  function slider(key) {
    const [name, min, max, unit] = controls[key];
    return `<div class="sm-control" data-control="${key}">
      ${number(key, name, unit)}
      <input type="range" min="${min}" max="${max}" data-range="${key}" aria-label="${name}">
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
      <aside class="sm-left" aria-label="Footprint and size">
        <h2>Footprint</h2>
        <div class="sm-choices" role="group" aria-label="Footprint">${choices(outlines, "outline")}</div>
        <div class="sm-controls">${["count", "depth", "roundness", "twist"].map(slider).join("")}</div>
        <div class="sm-section"><h2>Size</h2>
          <div class="sm-controls">${slider("height")}${slider("diameter")}</div>
          <p>Diameter measures the circle around the widest part.</p>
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
        <h2>Wall shape</h2>
        <div class="sm-choices" role="group" aria-label="Wall shape">${choices(presets, "profile")}</div>
        <div class="sm-tabs sm-cone" role="group" aria-label="Cone top" hidden>
          <button data-top="open" aria-pressed="true">${icon("M3 21 9 4m6 0 6 17H3M9 4a3 1.3 0 1 0 6 0 3 1.3 0 1 0-6 0")}Open top</button>
          <button data-top="closed" aria-pressed="false">${icon("M3 21 12 3l9 18Z")}Closed top</button>
        </div>
        <div class="sm-section sm-wall">
          <div class="sm-heading"><h2>Shape the wall</h2><button data-action="add">+ Point</button></div>
          <p class="sm-help"></p>
          <div class="sm-plot" role="group" aria-label="Side profile">
            <svg aria-hidden="true"><path class="sm-fill"/><path class="sm-axis"/><path class="sm-guide"/></svg>
            <button class="sm-lift" aria-label="Drag to change height" title="Drag up or down to change height">${icon("M7 8l5-5 5 5m-5-5v18m-5-5 5 5 5-5")}</button>
          </div>
          <div class="sm-heading"><h3></h3><button data-action="remove">Remove point</button></div>
          <div class="sm-coordinates">${number("width", "Diameter here")}${number("rise", "From base")}</div>
        </div>
      </aside>
    </div>`;
  }

  let dialog, preview, history, observer, session, spec, bottom, selected, drag;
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
    history.seed({ spec, bottom });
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
      observer?.disconnect();
      preview?.dispose();
      dialog.close();
      dialog.remove();
    }
    dialog = preview = history = observer = session = spec = drag = null;
    bridge?.postMessage("close");
  }

  function finish() {
    if ($('[aria-invalid="true"]')) {
      $('[aria-invalid="true"]').focus();
      return;
    }
    const reshaped = !same(session.original, spec);
    if (!reshaped && bottom === session.floor.on) return close();
    const name = `${outlineName(spec)}-${pointed(spec) ? "Closed-Cone" : profileName(spec) || "Vessel"}.obj`;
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
    if (drag) return true;
    clearInvalid();
    const next = history[direction]();
    if (next) {
      ({ spec, bottom } = next);
      selected = Math.min(selected, spec.points.length - 1);
    }
    render();
    return true;
  }

  function commit() {
    history.push({ spec, bottom });
    render();
  }
  function setButtons(group, key) {
    all(`[data-${group}]`).forEach((button) => button.setAttribute("aria-pressed", button.dataset[group] === key));
  }
  function render() {
    const { footprint, diameter, height } = spec;
    const polygon = footprint === "polygon", star = footprint === "star", flower = footprint === "flower";
    setButtons("outline", outlineName(spec));
    setButtons("profile", profileName(spec));
    const { count, reason } = session.floor;
    $("#smBottom").checked = bottom;
    $("#smBottom").disabled = Boolean(reason);
    $(".sm-floor").title = reason || "Change the layer count under Inside and floor in Mesh Mode.";
    $("#smBottomHint").textContent = reason || (bottom
      ? `${count} ${count === 1 ? "layer" : "layers"}` : "Open base");
    const cone = spec.coneRim !== undefined;
    $(".sm-cone").hidden = !cone;
    setButtons("top", pointed(spec) ? "closed" : "open");
    $(".sm-help").textContent = "Drag the arrow to change height. " + (cone
      ? pointed(spec) ? "Pull the tip outward to reopen the cone." : "Pull the rim to the center to close the cone."
      : "Pull the dots to shape the sides.");
    const visible = { count: polygon || star || flower, depth: flower || star,
      roundness: polygon || star, twist: footprint !== "circle" };
    for (const [key, show] of Object.entries(visible)) $(`[data-control="${key}"]`).hidden = !show;
    const label = polygon ? "Sides" : star ? "Points" : "Petals";
    const row = $('[data-control="count"]');
    row.querySelector(".sm-number > span").textContent = label;
    row.querySelectorAll("input").forEach((item) => item.setAttribute("aria-label", label));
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
  function normalize(values) {
    spec.diameter = Math.max(...values);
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
    if (key === "width") return spec.diameter * spec.points[selected][1];
    if (key === "rise") return spec.height * spec.points[selected][0];
    if (key === "depth" || key === "roundness") return spec[key] * 100;
    return spec[key];
  }
  const dimensional = (key) => ["width", "rise", "diameter", "height"].includes(key);
  function clearInvalid() {
    all('[aria-invalid="true"]').forEach((input) => input.removeAttribute("aria-invalid"));
  }
  function showValues() {
    if (!$('[aria-invalid="true"]')) alert();
    all("[data-number]").forEach((input) => {
      const key = input.dataset.number;
      if (input.hasAttribute("aria-invalid")) return;
      input.value = dimensional(key) ? mm(getValue(key)) : Number(getValue(key).toFixed(3));
      input.disabled = key === "rise" && endpoint();
    });
    all("[data-range]").forEach((input) => {
      const key = input.dataset.range;
      input.value = getValue(key);
      input.setAttribute("aria-valuetext", dimensional(key) ? units.fmt(getValue(key)) : `${getValue(key)}${controls[key][3]}`);
      input.style.setProperty("--fill", `${100 * (input.value - input.min) / (input.max - input.min)}%`);
    });
  }
  function change(key, value) {
    if (key === "width") {
      if (atConeTop()) return setConeTop(value);
      const values = widths();
      values[selected] = value;
      normalize(values);
    } else if (key === "rise") {
      if (!endpoint()) spec.points[selected][0] = value / spec.height;
    } else if (key === "depth" || key === "roundness") {
      spec[key] = value / 100;
    } else {
      spec[key] = value;
    }
  }

  function typed(input) {
    const key = input.dataset.number;
    const [lo, hi] = limits(key);
    const dimension = dimensional(key);
    const x = input.valueAsNumber;
    const n = dimension ? units.toMm(x) : x;
    const tip = key === "width" && atConeTop();
    if (!Number.isFinite(n) || (n < lo - 1e-8 && !(tip && n === 0)) || n > hi + 1e-8 || (key === "count" && !Number.isInteger(n))) {
      input.setAttribute("aria-invalid", "true");
      const range = dimension ? `${mm(lo)} to ${mm(hi)} ${units.label()}` : `${lo} to ${hi}${controls[key][3]}`;
      const prefix = tip ? "0 for a closed top or " : key === "count" ? "a whole number from " : "";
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
  function pointName(i) {
    if (i === spec.points.length - 1) return pointed(spec) ? "Tip" : "Rim";
    return i === 0 ? "Base" : `Point ${i}`;
  }
  function frame() {
    const { clientWidth: w, clientHeight: h } = $(".sm-plot");
    const scale = Math.min((w - 48) / spec.diameter, (h - 52) * .84 / spec.height);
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
    $(".sm-fill").setAttribute("d", silhouette(spec.points, x, base, r, h));
    $(".sm-axis").setAttribute("d", `M${x} 0V${base}M0 ${base}H${x*2}`);
    $(".sm-guide").setAttribute("d", `M0 ${y}H${x*2}`);
    $(".sm-lift").style.top = `${base - h - 26}px`;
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
      handle.title = `${pointName(i)} · Drag or use arrow keys`;
    });
    $(".sm-heading h3").textContent = pointName(selected);
    action("remove").disabled = endpoint();
    action("add").disabled = spec.points.length >= 12;
  }

  function insertPoint(at) {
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
    spec.points.splice(chosen, 0, [t, Math.max(.08, geometry.sample(spec.points, t))]);
    selected = chosen;
    commit();
    $(`[data-point="${selected}"]`).focus({ preventScroll: true });
  }

  function removePoint() {
    if (endpoint()) return;
    spec.points.splice(selected, 1);
    // If the last wide point disappears on a tiny piece, the remaining
    // widths must still fit the minimum diameter.
    const remaining = widths();
    normalize(remaining);
    spec.diameter = Math.max(10, spec.diameter);
    selected = Math.min(selected, spec.points.length - 1);
    commit();
    $(`[data-point="${selected}"]`).focus({ preventScroll: true });
  }

  function beginDrag(event) {
    if (drag || event.button !== 0) return;
    clearInvalid();
    const plot = $(".sm-plot");
    const handle = event.target.closest("button");
    const f = frame();
    if (!handle) {
      const t = (plot.getBoundingClientRect().top + f.base - event.clientY) / (spec.height * f.scale);
      insertPoint(t);
      return;
    }
    const lift = handle.classList.contains("sm-lift");
    if (!lift) selected = Number(handle.dataset.point);
    plot.setPointerCapture(event.pointerId);
    drag = {
      id: event.pointerId, x: event.clientX, y: event.clientY, frame: f, lift,
      start: copy(spec), rise: getValue("rise"), width: getValue("width"),
    };
    drawProfile();
    showValues();
  }
  function moveDrag(event) {
    if (event.pointerId !== drag?.id) return;
    const { frame: f, lift, start } = drag;
    const delta = (drag.y - event.clientY) / f.scale;
    spec = copy(start);
    if (lift) {
      spec.height = clamp(start.height + delta, 10, 600);
    } else {
      const [lo, hi] = limits("width");
      const width = drag.width + (event.clientX - drag.x) * 2 / f.scale;
      change("width", atConeTop() && width < lo / 2 ? 0 : clamp(width, lo, hi));
      if (!endpoint()) change("rise", clamp(drag.rise + delta, ...limits("rise")));
    }
    render();
  }
  function endDrag(event) {
    if (drag?.id !== event.pointerId) return;
    if (event.type === "pointercancel") spec = drag.start;
    drag = null;
    commit();
  }
  function nudge(event) {
    const handle = event.target.closest("[data-point],.sm-lift");
    if (!handle || drag) return;
    const lift = handle.classList.contains("sm-lift");
    if (!lift) selected = Number(handle.dataset.point);
    if (!lift && ["Backspace", "Delete"].includes(event.key)) {
      event.preventDefault();
      removePoint();
      return;
    }
    if (!event.key.startsWith("Arrow")) return;
    event.preventDefault();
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
      const { action: task, view, outline, profile, point, top } = button.dataset;
      if (task === "done") return finish();
      if (task === "cancel") return close();
      if (task === "undo" || task === "redo") return step(task);
      if (!view && $('[aria-invalid="true"]')) {
        clearInvalid();
        showValues();
      }
      if (task === "add") return insertPoint();
      if (task === "remove") return removePoint();
      if (view) return preview.view(view);
      if (top) {
        setConeTop(top === "closed" ? 0 : spec.coneRim * spec.diameter);
        commit();
        return;
      }
      if (point !== undefined) {
        selected = Number(point);
        drawProfile();
        showValues();
      } else if (outline && outline !== outlineName(spec)) {
        Object.assign(spec, outlines[outline]);
        if (outline === "Circle") spec.twist = 0;
        commit();
      } else if (profile) {
        const [aspect, points] = presets[profile];
        spec.points = copy(points);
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
    owns: (file) => Boolean(recipe && file === observed),
    pointed: (file) => Boolean(recipe && file === observed && pointed(recipe)),
  });
})();
