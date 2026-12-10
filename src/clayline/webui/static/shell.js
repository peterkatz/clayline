"use strict";

// Shared studio shell: the global mm/in display toggle and the collapsible
// inspection panels (interface charter, 2026-07-19). The engine, payloads,
// and G-code are millimeters forever; units are a display-layer contract.
(() => {
  const IN = 25.4;
  const UNIT_KEY = "clayline-units";
  const PANEL_KEY = "clayline-inspector";
  const listeners = new Set();
  let current = "mm";
  try {
    current = window.localStorage.getItem(UNIT_KEY) === "in" ? "in" : "mm";
  } catch {
    current = "mm";
  }

  function roundDisplay(value) {
    if (!Number.isFinite(value)) return value;
    // Editable dimensions carry their precision through Undo, restored Images
    // and mm/in switches. Read-only labels choose their own display rounding.
    return Number(value.toPrecision(15));
  }

  const units = {
    get current() {
      return current;
    },
    toMm(value) {
      return current === "in" ? value * IN : value;
    },
    fromMm(value) {
      return current === "in" ? value / IN : value;
    },
    roundDisplay,
    // A box marked data-inch-places shows inches to that many places and
    // keeps the exact length it was given, so a switch to inches and back,
    // or a box read without being typed in, never shortens a length
    // (requested 2026-12-08).
    shortInches(input, mm) {
      const places = Number(input?.dataset?.inchPlaces);
      if (current !== "in" || !places || !Number.isFinite(mm)) return null;
      input.dataset.exactMm = String(mm);
      return String(Number((mm / IN).toFixed(places)));
    },
    exactMm(input, shown, unit = current) {
      const places = Number(input?.dataset?.inchPlaces);
      if (unit !== "in" || !places || input?.dataset?.exactMm === undefined) return null;
      const exact = Number(input.dataset.exactMm);
      if (!Number.isFinite(exact) || Number((exact / IN).toFixed(places)) !== shown) return null;
      return exact;
    },
    // One formatter for every client-built dimension readout.
    fmt(mm, digits = 1) {
      if (!Number.isFinite(mm)) return "—";
      return current === "in"
        ? `${(mm / IN).toFixed(Math.max(digits, 2))} in`
        : `${mm.toFixed(digits)} mm`;
    },
    fmtBare(mm, digits = 1) {
      if (!Number.isFinite(mm)) return "—";
      return current === "in"
        ? (mm / IN).toFixed(Math.max(digits, 2))
        : mm.toFixed(digits);
    },
    label() {
      return current;
    },
    onChange(fn) {
      listeners.add(fn);
    },
  };

  function swapLabelTokens() {
    // Field labels carry their unit inline: "(mm)" <-> "(in)".
    const from = current === "in" ? "(mm)" : "(in)";
    const to = current === "in" ? "(in)" : "(mm)";
    const spans = "label.field > span, .compact-field > span, label.field .field-word";
    document.querySelectorAll(spans).forEach((span) => {
      span.childNodes.forEach((node) => {
        if (node.nodeType === Node.TEXT_NODE && node.textContent.includes(from)) {
          node.textContent = node.textContent.replaceAll(from, to);
        }
      });
    });
  }

  function convertInputs(previous) {
    document.querySelectorAll('input[data-unit="mm"]').forEach((input) => {
      const raw = Number(input.value);
      if (input.value !== "" && Number.isFinite(raw)) {
        const exact = units.exactMm(input, raw, previous);
        const mm = exact ?? (previous === "in" ? raw * IN : raw);
        const short = units.shortInches(input, mm);
        if (short === null) delete input.dataset.exactMm;
        input.value = short ?? String(Number((current === "in" ? mm / IN : mm).toPrecision(15)));
      }
      if (input.dataset.mmStep === undefined && input.step) input.dataset.mmStep = input.step;
      if (input.dataset.mmMin === undefined && input.min) input.dataset.mmMin = input.min;
      if (input.dataset.mmMax === undefined && input.max) input.dataset.mmMax = input.max;
      if (current === "in") {
        input.step = "any";
        if (input.dataset.mmMin) input.min = String(Number(input.dataset.mmMin) / IN);
        if (input.dataset.mmMax) input.max = String(Number(input.dataset.mmMax) / IN);
      } else {
        if (input.dataset.mmStep) input.step = input.dataset.mmStep;
        if (input.dataset.mmMin) input.min = input.dataset.mmMin;
        if (input.dataset.mmMax) input.max = input.dataset.mmMax;
      }
    });
  }

  function setUnit(next) {
    const normalized = next === "in" ? "in" : "mm";
    if (normalized === current) return;
    const previous = current;
    current = normalized;
    try {
      window.localStorage.setItem(UNIT_KEY, current);
    } catch {
      // Private-mode storage failures never break the studio.
    }
    convertInputs(previous);
    swapLabelTokens();
    syncToggle();
    listeners.forEach((fn) => fn(current));
  }

  function syncToggle() {
    document.querySelectorAll("[data-unit-choice]").forEach((button) => {
      const active = button.dataset.unitChoice === current;
      button.classList.toggle("is-active", active);
      button.setAttribute("aria-pressed", String(active));
    });
  }

  function initToggle() {
    document.querySelectorAll("[data-unit-choice]").forEach((button) => {
      button.addEventListener("click", () => setUnit(button.dataset.unitChoice));
    });
    syncToggle();
    if (current === "in") {
      convertInputs("mm");
      swapLabelTokens();
    }
  }

  // --- collapsible inspection panels -------------------------------------
  function initInspectors() {
    let collapsed = false;
    try {
      collapsed = window.localStorage.getItem(PANEL_KEY) === "collapsed";
    } catch {
      collapsed = false;
    }
    const apply = () => {
      document.querySelectorAll(".workspace").forEach((workspace) => {
        workspace.classList.toggle("inspector-collapsed", collapsed);
      });
      document.querySelectorAll("[data-inspector-toggle]").forEach((button) => {
        button.setAttribute("aria-expanded", String(!collapsed));
        button.title = collapsed
          ? "Show the Before-you-print panel"
          : "Tuck the panel away — the warning count stays visible";
      });
    };
    document.addEventListener("click", (event) => {
      const toggle = event.target.closest?.("[data-inspector-toggle]");
      if (!toggle) return;
      collapsed = !collapsed;
      try {
        window.localStorage.setItem(PANEL_KEY, collapsed ? "collapsed" : "open");
      } catch {
        // ignore
      }
      apply();
    });
    apply();
  }

  window.claylineUnits = Object.freeze(units);
  document.addEventListener("DOMContentLoaded", () => {
    initToggle();
    initInspectors();
  });
})();
