"use strict";

// Settings stay in their existing controls. These editors send the same single
// gesture as a slider, so preview, automatic defaults and Undo share one path.
(() => {
  const editors = new Map();
  const dimensionIds = new Set(["flattenTol", "drawSmooth", "weaveAmplitude"]);
  const precise = (value) => String(Number(Number(value).toPrecision(12)));
  const units = () => window.claylineUnits;
  // A slider's limit as a potter reads it: a size to the tenth of a
  // millimetre or the hundredth of an inch, never twelve digits.
  const limit = (range, value) => {
    // Cyclic reads Stretch's Amount as a size alone, from even up.
    if (timesIds.has(range.id) && cyclic(range) && value === Number(range.min)) return "1";
    if (endless(range) && value === Number(range.min)) return "0";
    const shown = displayed(range, value);
    return dimension(range) ? String(Number(shown.toFixed(units().label() === "in" ? 2 : 1))) : precise(shown);
  };

  function dimension(range) {
    return range.dataset.unit === "mm" || dimensionIds.has(range.id)
      || range.dataset.imageKey === "amplitude";
  }

  // Sliders a potter reads in per cent of their full reach (requested
  // 2026-12-10): kept from 0 to 1, or from -1 to 1, and shown as 0 to 100.
  const percentIds = new Set(["weaveWaveSharp", "weaveWaveLean", "weaveSwellAmount"]);
  // Stretch's Amount is kept either side of 0 and read as so many times: 2 is
  // a last wave twice the first, -2 a first wave twice the last, 1 even.
  // Cyclic has no first or last wave, so it reads the size alone.
  const timesIds = new Set(["weaveStretchAmount"]);
  const cyclic = (range) => document.getElementById(range.id.replace(/Amount$/, "Mode"))?.value === "cyclic";

  // Swell's Amount names an end only when its own line does ("shallowest at
  // the top"); round a layer or in a cycle it reads the size alone.
  const endless = (range) => range.id === "weaveSwellAmount"
    && !/shallowest at the/.test(range.closest("label")?.querySelector("output")?.textContent || "");

  function displayed(range, value) {
    if (endless(range)) return Math.abs(value) * 100;
    if (percentIds.has(range.id)) return value * 100;
    if (timesIds.has(range.id)) {
      if (cyclic(range)) return 1 + Math.abs(value);
      return value < 0 ? value - 1 : value + 1;
    }
    return dimension(range) && range.dataset.unit !== "mm" ? units().fromMm(value) : value;
  }

  function stored(range, value) {
    if (endless(range)) return (Number(range.value) < 0 ? -1 : 1) * Math.abs(value) / 100;
    if (percentIds.has(range.id)) return value / 100;
    if (timesIds.has(range.id)) {
      // Between -1 and 1 there is no such stretch: 1 either way is even.
      if (Math.abs(value) < 1) return NaN;
      if (cyclic(range)) return (Number(range.value) < 0 ? -1 : 1) * (Math.abs(value) - 1);
      return value < 0 ? value + 1 : value - 1;
    }
    return dimension(range) && range.dataset.unit !== "mm" ? units().toMm(value) : value;
  }

  function suffix(range) {
    if (dimension(range)) return units().label();
    if (range.id === "weaveTwist" || range.id === "weaveTwirlAmount") {
      return `cycles · ${precise(Number(range.value) * 360)}°`;
    }
    if (range.dataset.imageKey === "rotation_deg" || range.id === "weaveWaveRotate") return "°";
    if (range.id === "drawArrangeFade") return "%";
    if (/follow|coves|lobes/i.test(range.id + (range.dataset.imageKey || ""))) return "(0 = unchanged)";
    // The new wave sliders say what their number means (requested 2026-12-10).
    if (range.id === "weaveWaveSharp") return "% sharp";
    if (range.id === "weaveWaveLean") return "%";
    if (range.id === "weaveStretchAmount") {
      if (cyclic(range)) return "× widest to narrowest";
      const amount = Number(range.value);
      return amount < 0 ? "× first wave longest" : amount > 0 ? "× last wave longest" : "× even";
    }
    if (range.id === "weaveSwellAmount") {
      // The end the waves get shallower toward is the one its own line names.
      if (Number(range.value) === 0) return "% · even";
      const words = range.closest("label")?.querySelector("output")?.textContent || "";
      const place = /shallowest at the (\w+)/.exec(words)?.[1];
      return place ? `% shallower at the ${place}` : "% shallower at its shallowest";
    }
    if (/^weave(Stretch|Swell|Twirl)Repeats$/.test(range.id)) return Number(range.value) === 1 ? "time" : "times";
    return "×";
  }

  // A range of values is so many "times", whatever the one chosen reads.
  const many = (words) => (words === "time" ? "times" : words);

  function syncEditor(range) {
    const entry = editors.get(range);
    if (!entry) return;
    entry.input.disabled = range.disabled;
    entry.unit.textContent = suffix(range);
    if (document.activeElement !== entry.input || !entry.editing) {
      entry.input.value = precise(displayed(range, Number(range.value)));
    }
    entry.input.title = `Type a value from ${limit(range, Number(range.min || 0))} to ${limit(range, Number(range.max || 100))} ${many(suffix(range))}`;
  }

  function attachEditor(range) {
    if (editors.has(range)) return;
    const label = range.closest("label");
    if (!label) return;
    const name = (label.querySelector("span")?.childNodes[0]?.textContent || "Value").trim();
    const readout = label.querySelector("output");
    const row = document.createElement("span");
    row.className = "slider-value-editor";
    const input = document.createElement("input");
    input.type = "text";
    input.inputMode = "decimal";
    input.className = "slider-number";
    input.id = `${range.id || `image-${range.dataset.imageKey}`}-value`;
    input.setAttribute("aria-label", `${name} value`);
    input.dataset.sliderFor = range.id || range.dataset.imageKey;
    const unit = document.createElement("small");
    const error = document.createElement("small");
    error.id = `${input.id}-error`;
    error.className = "slider-value-error";
    error.hidden = true;
    error.setAttribute("role", "status");
    input.setAttribute("aria-describedby", error.id);
    row.append(input, unit);
    if (readout) {
      readout.classList.add("slider-original-output");
      readout.before(row);
    } else {
      (label.querySelector("span") || label).append(row);
    }
    label.append(error);
    // The thumb remains continuous; its old increment is retained for keyboard
    // nudging. A browser range with step=.1 otherwise destroys typed 2.35.
    const dragStep = range.step;
    const integer = range.id === "drawArrangeFade"
      || /^weave(Stretch|Swell|Twirl)Repeats$/.test(range.id);
    if (!integer) range.step = "any";
    const entry = { input, unit, editing: false };
    editors.set(range, entry);
    const clearError = () => {
      error.hidden = true;
      input.removeAttribute("aria-invalid");
    };
    const commit = () => {
      if (entry.committing) return;
      const raw = input.value.trim();
      const validNumber = /^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(raw);
      const value = stored(range, Number(raw));
      const min = Number(range.min || 0);
      // A slider whose far end is only a guide takes a number past it, and
      // grows to it (a wall's Amplitude, requested 2026-12-07).
      if (validNumber && range.dataset.typeBeyond && Number.isFinite(value) && value > Number(range.max || 100)) {
        range.max = String(value);
      }
      const max = Number(range.max || 100);
      if (!validNumber || !Number.isFinite(value) || value < min || value > max
          || (integer && !Number.isInteger(value))) {
        input.setAttribute("aria-invalid", "true");
        error.textContent = `Use ${integer ? "a whole number" : "a number"} from ${limit(range, min)} to ${limit(range, max)} ${many(suffix(range))}.`;
        error.hidden = false;
        return;
      }
      clearError();
      entry.editing = false;
      if (range.disabled || value === Number(range.value)) return;
      // The studio leaves focused fields on pointerdown. Its blur lands back
      // here, so guard the gesture against applying an action slider twice.
      entry.committing = true;
      try {
        range.dispatchEvent(new Event("pointerdown", { bubbles: true }));
        range.value = String(value);
        range.dispatchEvent(new Event("input", { bubbles: true }));
        range.dispatchEvent(new Event("change", { bubbles: true }));
        range.dispatchEvent(new Event("pointerup", { bubbles: true }));
        // Action sliders such as Smooth return to zero after committing.
        input.value = precise(displayed(range, Number(range.value)));
      } finally {
        entry.committing = false;
      }
    };
    input.addEventListener("focus", () => { clearError(); entry.editing = false; input.select(); });
    input.addEventListener("input", () => { entry.editing = true; });
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter") { event.preventDefault(); commit(); }
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        clearError();
        entry.editing = false;
        input.value = precise(displayed(range, Number(range.value)));
        input.blur();
      }
    });
    input.addEventListener("blur", commit);
    range.addEventListener("keydown", (event) => {
      if (integer || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return;
      event.preventDefault();
      const direction = ["ArrowRight", "ArrowUp"].includes(event.key) ? 1 : -1;
      const step = Number(dragStep) || 0.1;
      range.value = String(Math.max(Number(range.min), Math.min(Number(range.max), Number(range.value) + direction * step)));
      range.dispatchEvent(new Event("input", { bubbles: true }));
      range.dispatchEvent(new Event("change", { bubbles: true }));
    });
    ["input", "change"].forEach((event) => range.addEventListener(event, () => syncEditor(range)));
    const observer = new MutationObserver(() => syncEditor(range));
    observer.observe(range, { attributes: true, attributeFilter: ["disabled", "min", "max", "value"] });
    if (readout) observer.observe(readout, { childList: true, characterData: true, subtree: true });
    syncEditor(range);
  }

  const panels = [];
  const text = (selector) => document.querySelector(selector)?.textContent.trim() || "";
  const value = (selector) => document.querySelector(selector)?.value || "";
  // A size in a closed panel's line as a potter reads it: a layer height
  // converted to inches was shown to sixteen places (requested 2026-12-07).
  const size = (selector) => {
    const raw = value(selector);
    const number = Number(raw);
    if (raw === "" || !Number.isFinite(number)) return raw;
    return number.toLocaleString("en-US", { maximumFractionDigits: units().label() === "in" ? 3 : 2 });
  };
  function summary(key, mode) {
    if (mode === "tiles") {
      return ({ design: text("#fileSummary"), passes: text("#stackCaption"),
        layers: `${size("#layerHeight")} ${units().label()} layers`, path: "Curves and joins",
        character: "Coil shaping", printer: value("#profile") })[key] || "";
    }
    if (mode === "tessellations") {
      // Each closed panel repeats the line tessellations.js keeps under it.
      // Tile design names the design and what sizes it, such as the rail a
      // hanger hangs on (requested 2026-12-06) or a one-line tile's brackets
      // (requested 2026-12-07), from a line tessellations.js keeps hidden.
      const fileType = (document.querySelector('input[name="tessFileType"]:checked')?.value || "")
        .toUpperCase();
      return ({ relief: text("#tessFileSummary"), size: text("#tessWallReadout"),
        grid: text("#tessGridReadout"), sizes: text("#tessSizesSummary"),
        hanging: text("#tessDesignSummary"), inside: text("#tessInsideSummary"),
        weaves: document.querySelector("#tessPattern")?.checked ? "On" : "Off",
        files: fileType ? `${fileType} files${document.querySelector("#tessPrintFiles")?.checked
          ? " · print files" : ""}` : "" })[key] || "";
    }
    if (key === "form") return text("#weaveModelName") || text("#weavePreviewTitle");
    if (key === "printer") return `${size("#weaveNozzle")} mm nozzle · ${size("#weaveLayerHeight")} ${units().label()} layers`;
    if (key === "wall") return document.querySelector("#weaveZBlend")?.checked ? "Vase mode" : "Layer by layer";
    if (key === "pattern") {
      const tabs = [...document.querySelectorAll("[data-weave-tab]")];
      const active = tabs.filter((tab) => !tab.classList.contains("is-off")).length;
      if (tabs.length > 1) return `${active} active · ${tabs.length} weaves`;
      const shape = text("#weaveWaveState");
      return (active ? "" : "Hidden · ") + (shape === "Flat" ? "Flat weave" : shape || "No weaves");
    }
    if (key === "images") {
      if (document.querySelector("#weaveImageControls")?.hidden) return "No images";
      if (document.querySelector("#imageRailEditor")) {
        const images = [...document.querySelectorAll("[data-image-tab]")];
        const active = images.filter((tab) => !tab.classList.contains("is-off")).length;
        return images.length === 1
          ? (active ? "" : "Hidden · ") + text("#weaveImageSourceName")
          : `${active} active · ${images.length} images`;
      }
      // On a wall in Tessellations the fit round a form says nothing.
      return document.querySelector("#tessPatternHost #weaveImagesPanel")
        ? text("#weaveImageSourceName")
        : `${text("#weaveImageSourceName")} · ${text("#weaveImageFit")}`;
    }
    // On a wall's rail these two hold the wall's own settings, and say them
    // as the wall does (requested 2026-12-08).
    const onWall = (name) => document.querySelector(`#tessInsideHost section[data-weave-section="${name}"], #tessSupportsHost section[data-weave-section="${name}"]`);
    if (key === "inside" && onWall("inside")) return text("#tessInsideSummary");
    if (key === "supports" && onWall("supports")) return text("#tessSupportsWord");
    if (key === "inside") return `${document.querySelector('input[name="weaveInterior"]:checked')?.value || "Hollow"} · ${value("#weaveBottomLayers")} bottom layers`;
    if (key === "supports") return text("#weaveSupportStatus");
    if (key === "print") return text("#weaveRangeReadout");
    return "";
  }

  function initAccordions() {
    document.querySelectorAll(".rail-section").forEach((section, index) => {
      const body = section.querySelector(":scope > .section-body");
      const heading = body?.querySelector("h2");
      if (!body || !heading) return;
      const mode = section.closest("[data-mode-panel]").dataset.modePanel;
      const key = section.dataset.weaveSection || section.dataset.section;
      const storageKey = `clayline.palette.${mode}.${key}`;
      const content = document.createElement("div");
      content.id = `palette-content-${index}`;
      content.className = "palette-content";
      // Images has a title row with an Add button: the button belongs inside
      // its panel, outside the accordion heading's own button.
      heading.remove();
      while (body.firstChild) content.append(body.firstChild);
      const button = document.createElement("button");
      button.type = "button";
      button.className = "palette-toggle";
      button.setAttribute("aria-controls", content.id);
      const title = document.createElement("strong");
      title.textContent = key === "pattern" ? "Weaves" : heading.textContent;
      button.setAttribute("aria-label", title.textContent);
      const description = document.createElement("small");
      description.className = "palette-summary";
      button.append(title, description);
      heading.replaceChildren(button);
      body.append(heading, content);
      // A mode opens on the panel that takes its file; Tessellations also shows
      // the wall and its grid, the two a first wall always needs, the Tile
      // sizes that stood under the grid until they had a panel of their own
      // (requested 2026-12-08), and the switch that lays Weaves and Images on it.
      let open = key === "form" || key === "design"
        || (mode === "tessellations" && ["relief", "size", "grid", "sizes", "weaves"].includes(key));
      try {
        const saved = localStorage.getItem(storageKey);
        if (saved !== null) open = saved === "open";
      } catch { /* Local layout preferences are optional. */ }
      const apply = (next) => {
        open = next;
        content.hidden = !open;
        section.classList.toggle("palette-closed", !open);
        button.setAttribute("aria-expanded", String(open));
        if (open) requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
      };
      button.addEventListener("click", () => {
        apply(!open);
        try { localStorage.setItem(storageKey, open ? "open" : "closed"); } catch { /* Optional. */ }
      });
      panels.push({ section, description, key, mode, reveal: () => apply(true) });
      apply(open);
    });
    // Warning links often call focus() or scrollIntoView() directly. Reveal
    // their containing panels before the browser tries to focus a hidden field.
    const reveal = (target) => {
      window.claylineWallStudio?.reveal(target);
      panels.forEach((panel) => { if (panel.section.contains(target)) panel.reveal(); });
      let parent = target.parentElement;
      while (parent) {
        if (parent.tagName === "DETAILS") parent.open = true;
        parent = parent.parentElement;
      }
    };
    window.claylinePalette = Object.freeze({ reveal });
    ["focus", "scrollIntoView"].forEach((method) => {
      const prototype = method === "focus" ? HTMLElement.prototype : Element.prototype;
      const original = prototype[method];
      prototype[method] = function (...args) { reveal(this); return original.apply(this, args); };
    });
    const refresh = () => panels.forEach((panel) => {
      const next = summary(panel.key, panel.mode);
      if (panel.description.textContent !== next) panel.description.textContent = next;
      panel.description.title = next;
    });
    document.addEventListener("input", refresh);
    document.addEventListener("change", refresh);
    // Server responses and restored projects also change summaries.
    const observer = new MutationObserver(refresh);
    document.querySelectorAll(".parameter-rail, #weavePreviewTitle").forEach((rail) => {
      observer.observe(rail, { childList: true, characterData: true, subtree: true });
    });
    refresh();
  }

  document.addEventListener("DOMContentLoaded", () => {
    initAccordions();
    document.querySelectorAll('input[type="range"]').forEach(attachEditor);
    units().onChange(() => editors.forEach((_, range) => syncEditor(range)));
  });
})();
