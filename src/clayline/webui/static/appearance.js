"use strict";

// Resolve before the first paint. The Mac app owns its own preference,
// since its private WebKit store and localhost port are new on each launch.
(() => {
  const system = window.matchMedia("(prefers-color-scheme: dark)");
  const key = "clayline-appearance";
  const native = window.claylineNativeAppearance !== undefined;
  let choice = window.claylineNativeAppearance;
  if (!native) {
    try { choice = window.localStorage.getItem(key); } catch { /* session only */ }
  }

  function set(value) {
    choice = value === "light" || value === "dark" ? value : "system";
    const theme = choice === "system" ? (system.matches ? "dark" : "light") : choice;
    const menu = document.querySelector("#appearanceMenu select");
    if (menu) {
      menu.value = choice;
      menu.title = "Appearance · " + menu.selectedOptions[0].textContent;
    }
    const root = document.documentElement;
    if (root.dataset.theme === theme) return;
    root.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]').content = theme === "dark" ? "#25231f" : "#eee9df";
    window.dispatchEvent(new CustomEvent("claylineappearance", { detail: theme }));
  }
  window.claylineAppearance = Object.freeze({
    set,
    get dark() { return document.documentElement.dataset.theme === "dark"; },
  });
  set(choice);
  system.addEventListener("change", () => set(choice));
  if (native) return;
  window.addEventListener("storage", e => { if (e.key === key) set(e.newValue); });
  document.addEventListener("DOMContentLoaded", () => {
    const menu = document.getElementById("appearanceMenu");
    menu.hidden = false;
    set(choice);
    menu.addEventListener("change", e => {
      set(e.target.value);
      try { window.localStorage.setItem(key, choice); } catch { /* session only */ }
    });
  });
})();
