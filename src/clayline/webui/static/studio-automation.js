"use strict";

// The local Mac socket calls this single entry point. Only data and named
// actions cross it. Files come from the CLI as bytes, never as paths the
// studio could read or overwrite. The browser has no socket listener.
(() => {
  const mesh = () => window.claylineWeaveMode;
  const wall = () => window.claylineTessellations;
  const mode = () => {
    const active = window.claylineDesktop.currentMode();
    return active === "tiles" ? "draw" : active;
  };
  const ephemeral = new WeakMap();
  let sequence = 0;
  function key(element) {
    if (element.id) return element.id;
    if (!ephemeral.has(element)) ephemeral.set(element, "control-" + (++sequence));
    return ephemeral.get(element);
  }

  // Re-resolve a handle on every call. A rebuilt row never silently targets
  // the next pass, image or weave to occupy the same place on the page.
  function controls() {
    const scope = document.querySelector("dialog[open]") || document;
    return Array.from(scope.querySelectorAll("input, select, textarea, button, summary")).filter(el =>
      !["file", "password", "hidden"].includes(el.type)
      && !el.closest("[inert], [data-text-undo], [data-mode-panel][hidden]")
      && !el.closest("dialog:not([open])")
      && !el.closest("[hidden]") && !el.closest("[aria-hidden=true]"));
  }

  const toggle = el => el.type === "checkbox" || el.type === "radio";
  const press = el => el.localName === "button" || el.localName === "summary";
  function describe(el) {
    const text = el.getAttribute("aria-label") || el.labels?.[0]?.textContent
      || el.title || (press(el) && el.textContent) || el.placeholder || "";
    const item = {
      id: key(el), label: text.replace(/\s+/g, " ").trim().slice(0, 180),
      type: el.type || el.localName, disabled: Boolean(el.disabled || el.readOnly
        || el.matches(":disabled") || el.getAttribute("aria-disabled") === "true"),
    };
    if (press(el)) {
      item.type = "button";
      item.pressed = el.getAttribute("aria-pressed") ?? el.getAttribute("aria-expanded");
    } else {
      item.value = toggle(el) ? el.checked : el.value;
      if (el.localName === "select") item.options = Array.from(el.options, opt => ({
        label: opt.textContent, value: opt.value, disabled: opt.disabled,
      }));
      for (const attr of ["min", "max", "step"]) if (el[attr]) item[attr] = el[attr];
    }
    return item;
  }

  function operate({ action, id, value }) {
    const el = controls().find(item => key(item) === id);
    if (!el) throw new Error("No active control with that ID. List controls again.");
    if (describe(el).disabled) throw new Error("This control is disabled.");
    if (action === "click") {
      if (!press(el) && !toggle(el)) throw new Error("Use set for this control.");
      el.click();
    } else if (press(el)) {
      throw new Error("Use click for a button.");
    } else if (toggle(el)) {
      if (typeof value !== "boolean") throw new Error("Use true or false for a switch.");
      if (el.type === "radio" && !value) throw new Error("Select the other radio button.");
      if (value !== el.checked) el.click();
    } else {
      if (!["string", "number"].includes(typeof value)) throw new Error("Expected text or a number.");
      const input = String(value);
      if (el.localName === "select" && !Array.from(el.options).some(opt => !opt.disabled && opt.value === input)) {
        throw new Error("Choose an available option value from controls.");
      }
      if (el.type === "number" || el.type === "range") {
        const number = Number(input);
        if (!input.trim() || !Number.isFinite(number) || (el.min && number < Number(el.min))
          || (el.max && number > Number(el.max))) throw new Error("Number outside the control limits.");
      }
      el.focus({ preventScroll: true });
      el.value = input;
      el.dispatchEvent(new Event("input", { bubbles: true }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
      el.blur();
    }
    return { id, mode: mode() };
  }

  async function inspect() {
    const current = mode();
    const job = current === "weave" ? await mesh().automation({ action: "inspect" })
      : current === "tessellations" ? wall().automationStatus()
      : {
          files: state.files.map(file => file.name), busy: Boolean(state.isSlicing),
          exportable: Boolean(!state.isSlicing && state.result?.gcode),
          error: $("#errorState").hidden ? null : $("#errorMessage").textContent,
          warnings: state.result?.warnings ?? [],
          moves: state.result?.trace?.moves?.length ?? 0,
        };
    return {
      ...job, mode: current, version: state.appVersion,
      unsaved: unsavedProjects().map(project => project.mode),
      editor: document.querySelector("dialog[open]")?.id || null,
    };
  }

  async function copyProject() {
    // A CLI copy must not resolve a pending native save or mark the studio
    // clean before the external caller has actually written the bytes.
    let copy;
    if (mode() === "weave") copy = await mesh().automation({ action: "copy" });
    else if (mode() === "tessellations") copy = await wall().automationCopy();
    else {
      if (!state.files.length) throw new Error("There is no drawing to save.");
      const settings = drawSettingsSnapshot();
      const name = suggestedProjectName() + PROJECT_SUFFIX;
      const blob = await projectCodec().write({
        mode: "draw", settings, state: { sliced: Boolean(state.result) },
        references: await drawProjectReferences(settings), savedWith: state.appVersion,
      });
      copy = { name, blob };
    }
    return { name: copy.name, base64: encode(new Uint8Array(await copy.blob.arrayBuffer())) };
  }

  function encode(bytes) {
    let binary = "";
    for (let at = 0; at < bytes.length; at += 32768) {
      binary += String.fromCharCode(...bytes.subarray(at, at + 32768));
    }
    return window.btoa(binary);
  }

  function protect(mode, replace) {
    if (replace !== true && unsavedProjects().some(item => item.mode === mode)) {
      throw new Error("This would replace unsaved work. Save a copy first or use --replace.");
    }
  }

  async function open(request) {
    const { name, base64, replace } = request;
    const bytes = projectBytesFromBase64(base64);
    if (!bytes || typeof name !== "string" || !name || /[\\/\0]/.test(name)) {
      throw new Error("Expected a file name and base64 contents.");
    }
    const desktop = window.claylineDesktop;
    let accepted;
    if (/\.clayline$/i.test(name)) {
      accepted = await openProjectFile(bytes, name, { protectChanges: replace !== true });
    } else if (/\.svg$/i.test(name)) {
      const svg = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
      accepted = desktop.importFiles([{ name, svg }]);
    } else if (mode() === "tessellations" && /\.(obj|stl|ply|3mf|png|jpe?g|webp)$/i.test(name)) {
      protect("tessellations", replace);
      wall().automationOpen(new File([bytes], name));
      accepted = true;
    } else if (/\.(obj|stl|ply|3mf|gcode)$/i.test(name)) {
      protect("weave", replace);
      accepted = /\.gcode$/i.test(name) ? await desktop.importPrintFile({ name, base64 })
        : await desktop.importMesh({ name, base64 });
    } else throw new Error("Unsupported studio file.");
    if (!accepted) throw new Error("Clayline could not open that file.");
    return { name, mode: mode() };
  }

  function switchMode(next) {
    if (next === "draw") mesh().activateTiles();
    else if (next === "weave") mesh().activate();
    else if (next === "tessellations") mesh().activateWall();
    else throw new Error("Unknown studio mode.");
    return { mode: mode() };
  }

  async function dispatch(request) {
    const action = request.action;
    if (action === "inspect") return inspect();
    if (action === "controls") {
      const text = String(request.filter || "").toLowerCase();
      return { mode: mode(), controls: controls().map(describe).filter(item =>
        !text || (item.id + " " + item.label).toLowerCase().includes(text)) };
    }
    if (action === "click" || action === "set") return operate(request);
    if (action === "undo" || action === "redo") return { changed: Boolean(historyButton(action)) };
    if (document.querySelector("dialog[open]")) {
      throw new Error("Finish the open editor first. Its controls are available through controls.");
    }
    if (action === "mode") return switchMode(request.mode);
    if (action === "open") return open(request);
    if (action === "save") return copyProject();
    if (action === "shape") {
      protect("weave", request.replace);
      const geometry = window.ClaylineVesselGeometry;
      if (!geometry?.validate(request.spec)) throw new Error("Invalid Shape Maker specification.");
      const body = new TextEncoder().encode(geometry.obj(request.spec));
      const name = "Vessel.obj";
      if (!await window.claylineDesktop.importMesh({ name, base64: encode(body) })) {
        throw new Error("Clayline could not open the vessel.");
      }
      return { name, mode: mode() };
    }
    if (mode() === "weave" && ["settings", "configure", "slice", "stop", "moves", "mesh", "gcode"].includes(action)) {
      return mesh().automation(request);
    }
    if (action === "settings") {
      return { settings: mode() === "draw" ? drawSettingsSnapshot() : wall().automationSettings() };
    }
    if (mode() === "draw" && action === "slice") {
      if ($("#sliceButton").disabled || !allPassMeasurementsReady()) throw new Error("Drawing is not ready to slice.");
      void slice();
      return { started: true };
    }
    if (mode() === "draw" && action === "gcode") {
      if (!state.result?.gcode || state.isSlicing) throw new Error("Slice the drawing before export.");
      return { name: suggestedFilename(), text: state.result.gcode };
    }
    throw new Error("Unknown action or not available in this mode. Use controls for available actions.");
  }

  window.claylineStudioAutomation = async (request) => {
    try {
      return { ok: true, ...await dispatch(request) };
    } catch (error) {
      return { ok: false, error: error?.message || "The studio could not complete this action." };
    }
  };
})();
