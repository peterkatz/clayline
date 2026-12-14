"use strict";

// Rearrange the existing wall workspace, keeping each form control, menu
// route and scene. No cloned inputs or second source of print settings.
(() => {
  const wall = window.claylineTessellations.surface;
  const mesh = window.claylineWeaveMode.surface;
  const el = (id) => document.getElementById(id);
  const root = el("tessellationsWorkspace");
  const find = (s) => root.querySelector(s);
  const all = (s) => Array.from(root.querySelectorAll(s));
  const rail = find(".tess-rail"),
    scroll = rail.querySelector(".rail-scroll");
  const section = (name) => find('section[data-section="' + name + '"]');
  const content = (name) => section(name).querySelector(".palette-content");
  const icon = (path, size = 24) =>
    '<svg aria-hidden="true" width="' +
    size +
    '" height="' +
    size +
    '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round"><path d="' +
    path +
    '"/></svg>';
  const art = {
    wall: "M3 4h18v16H3z M6 16V8h12v8z",
    tiles: "M2 5h20v14H2z M2 12h20 M9 5v7 M15 12v7",
    surface: "M2 7C8 -2 16 16 22 7 M2 12C8 3 16 21 22 12 M2 17C8 8 16 26 22 17",
    print: "M4 19h16 M4 22h16 M5 3h14v4l-4 5h-2v3h-2v-3H9L5 7zM5 7h14",
    next: "M9 5l7 7-7 7",
    tile: "M4 5h9v9H4z M16 5h4v14h-4 M4 17v2h9",
    relief: "M4 7l8-4 8 4v10l-8 4-8-4zM4 7l8 4 8-4 M12 11v10",
    outline: "M5 6h3v3H5zM16 15h3v3h-3zM6.5 9c0 7 5 7.5 9.5 7.5M8 7.5c8 0 9.5 2 9.5 7.5",
    edit: "M3 20l1-5 12-12 5 5-12 12z M14 5l5 5",
    arrow: "M4 12h16m-6-6 6 6-6 6",
    watch: "M5 12h14M12 5v14",
    alert: "M12 3l10 18H2z M12 9v5m0 3v.2",
  };
  const groups = [
    ["wall", "Wall", ["size", "relief"]],
    ["tiles", "Tiles", ["grid", "sizes", "hanging"]],
    ["surface", "Surface", ["weaves"]],
    ["print", "Print", ["files", "inside", "printer"]],
  ];
  const labels = {
    size: "Finished size",
    relief: "Source",
    grid: "Tile layout",
    sizes: "Size variation",
    hanging: "Backing & hanging",
    weaves: "Wall surface",
    files: "Output files",
    inside: "Inside & supports",
  };
  const shapes = {
    rectangle: "Rectangles",
    brick: "Bricks",
    triangle: "Triangles",
    hexagon: "Hexagons",
    diamond: "Diamonds",
    fish_scale: "Fish scales",
    tall: "Tall diamonds",
    wide: "Wide diamonds",
    leaning: "Leaning bricks",
    level: "Level bricks",
  };
  const sizing = { same: "Uniform", steps: "In steps", smooth: "Smooth" };
  const shapeArt = {
    rectangle: "M1 1H83V45H1Z M1 16h82M1 30h82 M21 1v44 M42 1v44 M63 1v44",
    brick:
      "M1 1H83V45H1Z M1 16h82M1 30h82 M28 1v15M55 1v15M14 16v14M41 16v14M68 16v14 M28 30v15M55 30v15",
    triangle:
      "M1 1H83V45H1Z M1 23h82 M1 1l14 22 14-22 14 22 14-22 14 22 14-22 M1 23l14 22 14-22 14 22 14-22 14 22 14-22",
    hexagon:
      "M1 1H83V45H1Z M-10 1l13 7 13-7 13 7 13-7 13 7 13-7 13 7 13-7 M3 8v15m26-15v15m26-15v15m26-15v15 M-10 30l13-7 13 7 13-7 13 7 13-7 13 7 13-7 13 7 M16 30v15m26-15v15m26-15v15",
    diamond:
      "M1 1H83V45H1Z M-13 23L1 1l14 22 14-22 14 22 14-22 14 22 14-22 M-13 23l14 22 14-22 14 22 14-22 14 22 14-22 14 22 14-22",
    fish_scale:
      "M1 1H83V45H1Z M-10 0V5q13 24 26 0V0M16 5q13 24 26 0V0M42 5q13 24 26 0V0M68 5q13 24 26 0V0 M3 17v5q13 24 26 0v-5m0 5q13 24 26 0v-5m0 5q13 24 26 0v-5 M3 22q-13 24-26 0M81 22q13 24 26 0 M16 34v5q13 24 26 0v-5m0 5q13 24 26 0v-5 M16 39q-13 24-26 0M68 39q13 24 26 0",
  };
  const outlineArt = {
    rectangle: "M3 5h18v14H3z",
    oval: "M2 12a10 7 0 1 1 20 0a10 7 0 1 1 -20 0",
    relief: "M3 10q0-5 6-5c4 0 4-4 8-1s0 6 3 9c5 6-2 9-7 7s-9 3-10-10Z",
    drawn: art.edit,
  };
  const backArt = {
    cleat: "M4 21V3h16v18h-4V8l-7 6v7z",
    ledge: "M4 21V3h16v18h-4V8H9v13z",
    flat: "M4 20V4h16v16z",
    line: "M3 19V6C8 1 16 12 21 6V19",
  };
  const add = (parent, tag, id, markup = "", cls = "") => {
    const node = document.createElement(tag);
    if (id) node.id = id;
    if (cls) node.className = cls;
    if (tag === "button") node.type = "button";
    if (markup) node.innerHTML = markup;
    parent.append(node);
    return node;
  };
  const set = (id, text) => {
    const node = el(id);
    if (node && node.textContent !== text) node.textContent = text;
  };
  const button = (name, label, cls = "wall-action") =>
    '<button type="button" class="' + cls + '" data-wall="' + name + '">' + label + "</button>";
  const hide = (id, off) => {
    const node = el(id);
    if (node && node.hidden !== !!off) node.hidden = !!off;
  };
  let active = "wall",
    frame = 0,
    initialized = false,
    previousSelection,
    lastSource,
    firstLook = true;
  const offsets = new Map();
  const panes = new Map(),
    tabs = new Map();
  function showGroup(name, { top = false, focus = false } = {}) {
    if (!panes.has(name)) return;
    const change = active !== name;
    if (change) offsets.set(active, scroll.scrollTop);
    active = name;
    root.dataset.task = name;
    for (const [key, node] of tabs) {
      node.setAttribute("aria-selected", String(name === key));
      node.tabIndex = name === key ? 0 : -1;
      panes.get(key).hidden = name !== key;
    }
    if (change || top) scroll.scrollTop = top ? 0 : offsets.get(name) || 0;
    if (focus) tabs.get(name).focus({ preventScroll: true });
    if (change) {
      clearProposal();
      window.dispatchEvent(new Event("resize"));
    }
    notify();
  }
  function reveal(target) {
    if (!initialized || !root.contains(target)) return;
    if (target.matches("#tessColumns,#tessRows")) sizeBy(false);
    if (target.matches("#tessTileWidth,#tessTileHeight")) sizeBy(true);
    const pane = target.closest("[data-wall-pane]");
    if (pane && pane.dataset.wallPane !== active) showGroup(pane.dataset.wallPane);
    if (target.closest(".tess-save-into") || target.id === "tessSaveAllButton") showGroup("print");
  }
  function go(name, target) {
    root.classList.remove("wall-drawer-closed");
    el("wallToolCollapse").setAttribute("aria-expanded", "true");
    showGroup(name, { top: !target });
    if (!target) return;
    const node = typeof target === "string" ? el(target) : target;
    if (!node) return;
    window.claylinePalette?.reveal(node);
    node.scrollIntoView({ block: "nearest" });
    if (node.matches("button,input,select,summary")) node.focus({ preventScroll: true });
  }
  let tileUnits = false;
  let showTileIDs = null;
  function sizeBy(dimensions) {
    tileUnits = !!dimensions;
    for (const field of ["tessColumns", "tessRows", "tessTileWidth", "tessTileHeight"]) {
      el(field).closest("label").hidden = field.startsWith("tessTile") !== tileUnits;
    }
    for (const input of all("#wallSizeBy button")) {
      input.setAttribute("aria-pressed", String((input.dataset.wall === "bySize") === tileUnits));
    }
    notify();
  }
  function buildTabs() {
    const heading = rail.querySelector(".rail-heading");
    const title = heading.firstElementChild;
    title.remove();
    const nav = add(heading, "div", "wallTasks");
    nav.setAttribute("role", "tablist");
    nav.setAttribute("aria-label", "Wall tools");
    for (const [key, label, items] of groups) {
      const tab = add(
        nav,
        "button",
        "wallTask-" + key,
        icon(art[key], 20) + "<span>" + label + "</span>",
      );
      const pane = add(scroll, "div", "wallPane-" + key);
      pane.setAttribute("role", "tabpanel");
      pane.setAttribute("aria-labelledby", tab.id);
      pane.dataset.wallPane = key;
      tab.setAttribute("role", "tab");
      tab.setAttribute("aria-controls", pane.id);
      tabs.set(key, tab);
      panes.set(key, pane);
      tab.addEventListener("click", () => showGroup(key, { top: active === key }));
      tab.addEventListener("keydown", (e) => {
        const keys = [...tabs.keys()];
        const next = {
          ArrowLeft: (keys.indexOf(key) + keys.length - 1) % keys.length,
          ArrowRight: (keys.indexOf(key) + 1) % keys.length,
          Home: 0,
          End: keys.length - 1,
        }[e.key];
        if (next === undefined) return;
        e.preventDefault();
        showGroup(keys[next], { focus: true });
      });
      for (const item of items) {
        const node = item === "printer" ? el("tessPrinterHost") : section(item);
        pane.append(node);
        if (item === "printer") continue;
        const toggle = node.querySelector(".palette-toggle");
        toggle.querySelector("strong").textContent = labels[item];
        toggle.setAttribute("aria-label", labels[item]);
        if (item === items[0] || item === "sizes") {
          window.claylinePalette.reveal(content(item));
          node.classList.add("wall-open");
          const h = document.createElement("h2");
          h.textContent = labels[item];
          h.className = "wall-section-title";
          node.querySelector("h2").before(h);
          toggle.closest("h2").hidden = true;
        }
      }
    }
    const reset = el("tessResetButton");
    const bottom = add(panes.get("wall"), "div", "wallReset");
    reset.append(document.createTextNode("Reset wall settings"));
    reset.setAttribute("aria-label", "Reset wall settings");
    bottom.append(reset);
    const measure = add(
      content("size"),
      "details",
      "wallMeasure",
      "<summary>Measure with a test bar</summary>",
    );
    el("tessTestBar").before(measure);
    measure.append(el("tessTestBar"));
    set("tessShrinkageHint", "Clayline enlarges the print to allow for shrinkage.");
    set("tessOutlineLabel", "Wall outline");
    const outlineTools = add(
      content("size"),
      "div",
      "wallOutlineLink",
      button(
        "outline",
        icon(art.outline, 17) + "Edit outline & openings" + icon(art.next, 15),
        "wall-link",
      ),
    );
    el("tessOutlineHint").after(outlineTools);
    const cols = el("tessColumns").closest(".control-grid");
    const tool = add(
      content("grid"),
      "div",
      "wallSizeBy",
      button("byCount", "Tile count") + button("bySize", "Tile dimensions"),
      "wall-pair",
    );
    tool.setAttribute("role", "group");
    tool.setAttribute("aria-label", "Size tiles by");
    cols.before(tool);
    el("tessJoint").closest("label").classList.add("wall-gap");
    sizeBy(false);
    const opt = add(content("grid"), "div", "wallLayoutImpact");
    el("tessShapeControl").after(opt);
    opt.setAttribute("role", "status");
    opt.hidden = true;
    const held = add(content("grid"), "div", "wallRestored");
    opt.after(held);
    held.hidden = true;
    const why = add(content("sizes"), "p", "wallSizesWhy", "", "field-hint");
    el("tessTileSizesControl").after(why);
    const link = add(
      content("sizes"),
      "div",
      "wallSizeLink",
      button("pickGrowth", "Place sizes on Wall " + icon(art.arrow, 15), "wall-link"),
    );
    el("tessTileSizesControl").after(link);
    const back = add(content("hanging"), "p", "wallEdgeWhy", "", "field-hint");
    el("tessStandOnControl").after(back);
    set("tessEmptyChooseButton", "Open relief…");
    set("tessEmptyBlankButton", "New blank wall");
    set("tessBlankButton", "New blank wall");
    for (const label of all(
      "#tessShapeControl label,#tessOutlineControl label,#tessDesignControl label",
    )) {
      const radio = label.querySelector("input");
      const span = label.querySelector("span");
      const key = radio.value;
      let content = "";
      if (radio.name === "tessShape") {
        content =
          '<svg class="layout-art" viewBox="0 0 84 46" aria-hidden="true"><path fill="none" d="' +
          shapeArt[key] +
          '"/></svg>';
      } else if (radio.name === "tessOutline") content = icon(outlineArt[key], 17);
      else content = icon(backArt[key], 20);
      span.insertAdjacentHTML("afterbegin", content);
    }
    for (const input of all("input[name=tessTileSizes]"))
      input.nextElementSibling.textContent = sizing[input.value];
  }
  let proposal = null;
  const labelsFor = { shape: "tessShape", brick_kind: "tessBrickKind", diamond_kind: "tessDiamondKind" };
  function clearProposal(restoreFocus = false) {
    const previous = proposal;
    proposal = null;
    el("wallLayoutImpact").hidden = true;
    if (previous && restoreFocus)
      find('input[name="' + labelsFor[previous.key] + '"]:checked')?.focus({ preventScroll: true });
  }
  function requestLayout(value, key) {
    const s = wall.studio();
    if (s.saving || (s.busy && !s.source)) return;
    const changes = wall.describeLayout(value, key);
    clearProposal();
    // Ordinary pattern browsing is immediate. Explain a paused setting before
    // applying the layout, including the exact row count that the engine uses.
    if (!changes.some((change) => !change.restores && change.title !== "Rows")) {
      wall.layout(value, key);
      notify();
      return;
    }
    proposal = { value, key, changes, source: s.source, shape: s.shape };
    const box = el("wallLayoutImpact");
    box.replaceChildren();
    const heading = add(box, "strong", "wallProposalTitle");
    heading.textContent = "Switch to " + shapes[value].toLowerCase() + "?";
    const list = add(box, "dl");
    for (const c of changes) {
      add(list, "dt").textContent = c.title;
      add(list, "dd").textContent =
        c.from + " → " + (value === "triangle" && c.title === "Print edge" ? "Long edge" : c.to);
    }
    const placeCount = changes.find((c) => !c.restores && c.places)?.places;
    add(box, "p").textContent = placeCount
      ? "Your " +
        (placeCount === 1 ? "size point or shape stays" : "size points and shapes stay") +
        " with this wall until you choose a compatible layout."
      : "Switch back to restore these settings. Any changes you make in the meantime take priority.";
    add(
      box,
      "div",
      null,
      button("accept", "Use " + shapes[value].toLowerCase(), "wall-accent") + button("cancel", "Cancel"),
      "wall-actions",
    );
    box.hidden = false;
    box.querySelector("button").focus({ preventScroll: true });
    box.scrollIntoView({ block: "nearest" });
  }
  function useLayout() {
    if (!proposal) return;
    const { key, value, source, shape, changes } = proposal;
    const s = wall.studio();
    clearProposal();
    if (
      s.source !== source ||
      s.shape !== shape ||
      JSON.stringify(changes) !== JSON.stringify(wall.describeLayout(value, key))
    ) {
      requestLayout(value, key);
      return;
    }
    wall.layout(value, key);
    find('input[name="' + labelsFor[key] + '"]:checked')?.focus({ preventScroll: true });
    notify();
  }
  function buildSurface() {
    const on = add(content("weaves"), "div", "wallPatterns");
    el("tessPatternRow").after(on);
    const copy = add(content("weaves"), "div", "wallCopySurface",
      button("copySurface", "Copy surface from Mesh Mode", "wall-action") +
      '<p class="field-hint" id="wallCopyHint"></p>');
    el("tessPatternRow").before(copy);
    el("tessPatternRow").title = "Show or hide this wall’s weaves and images.";
    el("tessResetButton").title = "Reset this wall and its surface. Keep the source and printer settings.";
    add(
      on,
      "div",
      "wallWeaveTitle",
      "<strong>Weaves</strong>" + button("edit", icon(art.edit, 15) + "Edit Weaves…", "wall-link"),
      "wall-line",
    );
    add(on, "div", "wallWeaveList");
    add(
      on,
      "div",
      "wallPlacement",
      '<strong>Placement</strong><div class="wall-pair">' +
        button("across", "Across wall") +
        button("same", "Repeat per tile") +
        '</div><p id="wallPlaceInfo"></p>' +
        button("keepAcross", "Keep across wall", "wall-link"),
    );
    add(
      on,
      "p",
      "wallShared",
      "Wall edits apply to every tile. Pick a tile to change just that one.",
      "field-hint",
    );
    add(
      on,
      "div",
      "wallImageLine",
      "<strong>Images</strong>" + button("images", icon(art.edit, 15) + "Edit Images…", "wall-link"),
      "wall-line",
    );
    const browse = add(
      on,
      "button",
      "wallShow3D",
      icon(art.relief, 17) + "View surface in 3D",
      "wall-action",
    );
    browse.dataset.wall = "3d";
    const foot = add(content("weaves"), "div", "wallIndividual");
    panes.get("surface").append(el("tessPatternHost"));
    foot.innerHTML = button(
      "chooseTile",
      icon(art.tile, 17) + "Change just one tile " + icon(art.next, 15),
      "wall-link",
    );
    const off = add(
      content("weaves"),
      "p",
      "wallPlain",
      "The original relief remains visible. Your patterns are still saved.",
      "field-hint",
    );
    on.after(off);
  }
  function buildPrint() {
    const dock = find(".tess-slice-dock");
    const review = add(
      dock,
      "div",
      "wallReview",
      '<div class="wall-line"><strong id="wallPieceCount"></strong><span id="wallFiles"></span></div>' +
        button("review", "Review & save " + icon(art.arrow, 16), "wall-accent"),
    );
    dock.prepend(review);
    const warning = add(
      dock,
      "div",
      "wallConflict",
      '<strong>Supports need plain faces</strong><p>Choose which to keep before saving print files. You can still save the project.</p><div class="wall-actions">' +
        button("supportsOff", "Turn off supports") +
        button("plain", "Use plain tiles") +
        "</div>",
    );
    warning.setAttribute("role", "alert");
    dock.prepend(warning);
    const explanation = add(content("files"), "div", "wallPrintInfo");
    content("files").prepend(explanation);
    add(explanation, "strong", "wallOutputCount");
    add(explanation, "p", "wallOutputHint");
    const supports = add(
      content("inside"),
      "div",
      "wallSupportsNote",
      "<p>Supports fit the plain relief. To use them, turn off weaves and images for this wall.</p>" +
        button("plain", "Use plain tiles", "wall-link"),
    );
    el("tessSupportsRow").after(supports);
    const heading = find(".tess-inspection .inspector-heading");
    heading.querySelector("h2").textContent = "Wall details";
    heading.querySelector(".eyebrow").textContent = "Tessellations";
    heading.querySelector("[data-inspector-toggle]").setAttribute("aria-label", "Toggle wall details");
    const badge = el("tessWarningBadge");
    badge.setAttribute("role", "button");
    badge.tabIndex = 0;
    badge.dataset.wall = "warnings";
    badge.title = "Go to warnings";
    badge.addEventListener("keydown", (e) => {
      if (["Enter", " "].includes(e.key)) {
        e.preventDefault();
        badge.click();
      }
    });
    const empty = el("tessInspectorQuiet");
    empty.innerHTML =
      "<strong>Begin with a wall</strong><p>Use a flat surface for a weave, a picture for an image, or a model for a sculpted relief.</p><p>Clayline works out the fired dimensions, material and print time as you go.</p>";
    const metricNames = [
      "Tiles",
      "Layers per tile",
      "Wall after firing",
      "Wall at print size",
      "Tile after firing",
      "Tile at print size",
      "Source relief",
      "Total depth",
    ];
    all("#tessReportSummary .metric > span").forEach((node, i) => {
      node.textContent = metricNames[i];
    });
    el("tessStatRelief").parentElement.title =
      "Depth of the original relief after firing. Total depth also includes the backing, weaves and images.";
    const status = add(find(".tess-inspection"), "div", "wallCheck");
    el("tessWarningSection").before(status);
    status.setAttribute("role", "status");
    const summary = add(find(".tess-inspection"), "div", "wallSummary");
    el("tessReportSummary").after(summary);
    summary.innerHTML =
      '<div id="wallLayoutRow">' +
      button(
        "layout",
        '<span>Layout</span><strong id="wallLayoutStatus"></strong>' + icon(art.next, 14),
        "wall-summary-row",
      ) +
      "</div>" +
      button(
        "back",
        '<span>Backing</span><strong id="wallBackStatus"></strong>' + icon(art.next, 14),
        "wall-summary-row",
      ) +
      button(
        "surface",
        '<span>Surface</span><strong id="wallSurfaceStatus"></strong>' + icon(art.next, 14),
        "wall-summary-row",
      );
    const picker = add(
      el("tessTileCard"),
      "div",
      "wallPicker",
      button("chooseTile", "Pick a tile on Wall " + icon(art.next, 16), "wall-link"),
    );
    el("tessTileHint").after(picker);
    const local = add(el("tessTileCard"), "div", "wallOwnership");
    el("tessTileName").parentElement.after(local);
    const clear = add(
      el("tessTileName").parentElement,
      "button",
      "wallClearTile",
      icon("M6 6l12 12M6 18 18 6", 16),
      "wall-action",
    );
    clear.title = "Clear tile selection";
    clear.setAttribute("aria-label", clear.title);
    clear.dataset.wall = "deselect";
    const link = add(find(".tess-inspection"), "div", "wallQuickFix");
    el("tessWarningSection").after(link);
    link.innerHTML =
      button("back", "Review backing " + icon(art.next, 15), "wall-link") +
      button("layout", "Adjust tile size " + icon(art.next, 15), "wall-link");
    const details = add(
      find(".tess-inspection"),
      "details",
      "wallRails",
      "<summary>Rail positions</summary>",
    );
    details.append(el("tessRailSection"));
  }
  function shapeTools() {
    // Both toolbars are supplied by the existing shape editor. Leave the
    // keyboard bindings, drag handles, menus and tool hints in that editor.
    const drawings = {
      points: "M5 19 9 5l10 12M3 17h4v4H3zM7 3h4v4H7zM17 15h4v4h-4z",
      tiles: "M5 3l15 10-7 1 4 6-3 1-4-6-4 5Z",
      dot: "M12 3a9 9 0 1 0 .01 0ZM12 9a3 3 0 1 0 .01 0Z",
      ring: "M2 12a10 7 0 1 0 20 0a10 7 0 1 0-20 0Z",
      polygon: "M12 2 21 7v10l-9 5-9-5V7Z",
      box: "M3 4h18v16H3Z",
      shape: "M5 3l16 4-4 14-6-8-8 4Z",
    };
    const names = { tiles: "Select", shape: "Draw", ring: "Oval" };
    function decorate() {
      for (const item of all("[data-tess-shape-tool]")) {
        if (item.firstElementChild) continue;
        const key = item.dataset.tessShapeTool;
        const label = names[key] || item.textContent;
        item.textContent = "";
        item.insertAdjacentHTML("afterbegin", icon(drawings[key] || art.edit, 17));
        add(item, "span").textContent = label;
        item.setAttribute("aria-label", label);
      }
    }
    for (const host of all(".tess-shape-strip"))
      new MutationObserver(decorate).observe(host, { childList: true });
    decorate();
    const options = el("tessOutlineCut");
    options.querySelector('[value="adds"]+span').innerHTML = icon("M4 12h16M12 4v16", 15) + "Add area";
    options.querySelector('[value="cuts"]+span').innerHTML = icon("M4 12h16", 15) + "Cut opening";
    const help = add(el("tessOutlineTools"), "div", "wallOpenings");
    el("tessOutlineTools").after(help);
    help.append(options, el("tessOutlineStart").parentElement, el("tessOutlineSmooth").parentElement);
    help.setAttribute("role", "group");
    help.setAttribute("aria-label", "Outline actions");
  }
  function buildPreview() {
    // Keep Clayline's exact planner image (including close-up layers) as
    // the pick surface. Only remap its grayscale illumination to stoneware.
    const defs = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    defs.setAttribute("width", "0");
    defs.setAttribute("height", "0");
    defs.style.position = "absolute";
    defs.setAttribute("aria-hidden", "true");
    defs.innerHTML =
      '<defs><filter id="wallStoneware" color-interpolation-filters="sRGB" x="0" y="0" width="100%" height="100%"><feComponentTransfer><feFuncR type="table" tableValues=".23 .48 .68 .84 .99"/><feFuncG type="table" tableValues=".12 .28 .46 .63 .84"/><feFuncB type="table" tableValues=".08 .18 .32 .48 .69"/></feComponentTransfer></filter></defs>';
    root.append(defs);
    const empty = el("tessEmptyState");
    empty.querySelector("h2").textContent = "Start a wall";
    empty.querySelector("p").textContent =
      "Choose a blank wall or bring in a relief, image or saved project.";
    const actions = empty.querySelector(".empty-actions");
    actions.prepend(el("tessEmptyBlankButton"));
    const example = add(
      empty,
      "button",
      "wallTryHex",
      "Try a hexagon wall " + icon(art.arrow, 16),
      "wall-link",
    );
    example.title = "Start with 13 plain tiles";
    example.dataset.wall = "hexExample";
    const artCanvas = add(empty, "canvas", "wallStudy");
    artCanvas.setAttribute("aria-hidden", "true");
    empty.prepend(artCanvas);
    for (const [key, id] of [
      ["tiles", "tessWallTab"],
      ["relief", "tess3dTab"],
      ["outline", "tessOutlineTab"],
    ]) {
      el(id).insertAdjacentHTML("afterbegin", icon(art[key], 16));
    }
    const info = add(find(".tess-preview-shell"), "div", "wallSourceInfo");
    const footer = find(".tess-preview-shell .preview-footer");
    footer.prepend(info);
    add(info, "span", "wallFileNotice");
    add(info, "span", "wallControlsHint");
    const labels = add(
      info.parentElement,
      "button",
      "wallMapLabels",
      icon("M3 7h18v10H3zM7 12h3m4 0h3", 16) + "Tile IDs",
      "wall-action",
    );
    labels.dataset.wall = "labels";
    labels.setAttribute("aria-pressed", "true");
    labels.title = "Show or hide tile names on the wall map";
    const jump = add(
      el("tessErrorState"),
      "div",
      "wallIssueActions",
      button("dimensions", "Wall size") + button("layout", "Tile layout") + button("back", "Backing"),
    );
    jump.className = "wall-actions";
    const act = add(
      find(".tess-preview-toolbar"),
      "button",
      "wallToolCollapse",
      icon("M3 4h18v16H3zM10 4v16", 17),
      "wall-action",
    );
    act.dataset.wall = "drawer";
    act.setAttribute("aria-label", "Toggle wall controls");
    act.setAttribute("aria-expanded", "true");
    find(".tess-preview-toolbar").prepend(act);
  }
  // A decorative illustration for the empty state. Once there's a job the
  // preview is always the wall produced by the planner.
  function sample() {
    const canvas = el("wallStudy");
    if (!canvas.clientWidth || canvas.dataset.ready) return;
    const columns = 384,
      rows = 192,
      heights = [],
      joint = [];
    for (let j = 0; j < rows; j++)
      for (let i = 0; i < columns; i++) {
        const u = i / columns,
          v = j / rows;
        const turn = 0.18 * Math.sin(Math.PI * 2 * (u - 0.08));
        const level = (v * 7 + turn + 1.6 * u) * Math.PI * 2;
        heights.push(3.4 * Math.cos(level) + 1.3 * Math.sin(0.5 * level + u * Math.PI * 4));
        joint.push(i % 96 < 2 || j % 96 < 2 || i === columns - 1 || j === rows - 1);
      }
    window.claylineSurfaceDrawing.wall(
      canvas,
      { columns, rows, heights, joint, width_mm: 400, height_mm: 200 },
      false,
      2,
    );
    canvas.dataset.ready = "1";
  }

  let lastPatterns = "",
    lastNotice = "",
    previousMode = "";
  const shapeTitle = (name) =>
    ({
      sine: "Sine",
      triangle: "Triangle",
      scallop: "Scallop",
      sawtooth: "Sawtooth",
      pulse: "Pulse",
      double: "Double",
      steps: "Steps",
      square: "Square",
      "rounded-square": "Rounded",
      flat: "Flat",
      noise: "Noise",
    })[name] || "Custom";
  function waveGraphic(row) {
    const sharpness = row.settings.wave_sharp || 0;
    const lean = row.settings.wave_lean || 0;
    const places = Array.from({ length: 81 }, (_, i) => {
      const x = (i / 80) * 1.8;
      return (x + (lean * 0.9 * Math.sin(2 * Math.PI * x)) / (2 * Math.PI)) % 1;
    });
    const values = mesh.curve(row.wave, sharpness, places);
    const d = values
      .map((value, i) => (i ? "L" : "M") + (2 + i * 0.7).toFixed(1) + " " + (16 - value * 12).toFixed(1))
      .join("");
    return (
      '<svg viewBox="0 0 60 32" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.5" d="' +
      d +
      '"/></svg>'
    );
  }
  function paintPatterns(s, patterns) {
    const { entries, index, images } = patterns;
    const playing = s.placements?.weaves || [];
    const key = JSON.stringify([entries, index, s.requested, playing, s.sizing, s.busy, images]);
    if (lastPatterns === key) return;
    lastPatterns = key;
    const list = el("wallWeaveList");
    const focused = document.activeElement?.dataset.wall;
    list.replaceChildren();
    entries.forEach((entry, i) => {
      const on = entry.settings.wave_on !== false;
      const repeat = s.requested[i] === "same";
      const why = playing[i]?.refused || s.sizing === "smooth";
      const detail = !on
        ? "Hidden"
        : !repeat
          ? "Across wall"
          : why
            ? "Repeat paused"
            : !playing[i]
              ? "Checking…"
              : "Per tile";
      const label =
        "<span><strong>Weave " +
        (i + 1) +
        "</strong><small>" +
        shapeTitle(entry.name) +
        " · " +
        detail +
        "</small></span>";
      const item = add(
        list,
        "div",
        null,
        button("select:" + i, waveGraphic(entry) + label, "wall-layer") +
          button("open:" + i, icon(art.edit, 16), "wall-pen"),
        "wall-weave",
      );
      item.classList.toggle("is-chosen", index === i);
      const row = item.firstElementChild;
      row.setAttribute("aria-pressed", String(index === i));
      const pen = item.lastElementChild;
      pen.title = "Edit Weave " + (i + 1);
      pen.setAttribute("aria-label", pen.title);
      if (row.dataset.wall === focused) row.focus({ preventScroll: true });
      if (pen.dataset.wall === focused) pen.focus({ preventScroll: true });
    });
    const repeat = s.requested[index] === "same",
      result = playing[index];
    const smooth = s.sizing === "smooth";
    const refused = repeat && (smooth || !!result?.refused);
    const same = repeat && !refused;
    el("wallPlacement").querySelector("strong").textContent = "Weave " + (index + 1) + " placement";
    const across = find('#wallPlacement [data-wall="across"]');
    const per = find('#wallPlacement [data-wall="same"]');
    across.setAttribute("aria-pressed", String(!same));
    per.setAttribute("aria-pressed", String(same));
    per.disabled = smooth;
    across.disabled = smooth;
    set(
      "wallPlaceInfo",
      smooth
        ? "Gradually sized tiles need one continuous pattern."
        : refused
          ? "Repeat paused. " + result.refused
          : same
            ? result?.line || "Checking whether the edges meet…"
            : "The pattern continues over the joints.",
    );
    hide("wallKeepAcross", !refused || smooth);
    el("wallPlacement").classList.toggle("paused", refused);
    el("wallImageLine").querySelector("strong").textContent = "Images" + (images ? " · " + images : "");
  }
  function paint() {
    frame = 0;
    const s = wall.studio();
    if (!s.showing || !initialized) return;
    const patterns = mesh.patterns();
    const sourceName = window.claylineWeaveMode.meshSurfaceName();
    hide("wallCopySurface", !s.source || !sourceName);
    if (sourceName) {
      set("wallCopyHint", "Replace the wall’s weaves and images with a copy from " + sourceName + ".");
      find('[data-wall="copySurface"]').disabled = s.saving || s.busy;
    }
    const source = !!s.source,
      flat = s.look === "wall";
    const selected = s.ready && !!s.selected;
    const printing = active === "print";
    const inspect = printing || s.saving;
    if (source && firstLook) {
      firstLook = false;
      if (s.look === "wall" && s.sizing === "same" && !s.selected && active !== "tiles") wall.look("3d");
    }
    if (!source && !s.busy) sample();
    if (lastSource !== s.source) {
      lastSource = s.source;
      clearProposal();
    }
    if (proposal && (s.shape !== proposal.shape || (!source && proposal.source))) clearProposal();
    if (previousMode !== s.look || previousSelection !== s.selected) {
      if (s.selected && previousSelection !== s.selected) {
        const area = find(".tess-inspection");
        if (root.classList.contains("inspector-collapsed"))
          area.querySelector(".inspector-toggle").click();
        area.scrollTop = 0;
      }
      previousMode = s.look;
      previousSelection = s.selected;
    }
    const style = (key, v) => root.classList.toggle(key, !!v);
    style("has-wall", source);
    style("tile-picked", selected);
    style("show-output", inspect);
    style("has-warning", !!s.conflict);
    style("is-ready", s.ready);
    style("solid-view", s.look === "3d");
    style("placing", s.sizing !== "same" && flat && source);
    if (!source && tileUnits) sizeBy(false);
    find('[data-wall="bySize"]').disabled = !source;
    set(
      "tessGridHint",
      tileUnits
        ? "Resizes the wall to keep " +
            s.columns +
            " across and " +
            s.rows +
            " up." +
            (s.blank ? "" : " The relief keeps its proportions.")
        : "Fits the tiles to your wall." +
            (s.sizing !== "same" ? " The count sets the largest tiles." : ""),
    );
    hide("wallMeasure", !source);
    hide("wallOutlineLink", !source);
    hide("wallSizeLink", s.sizing === "same" || flat || !source);
    hide("wallShow3D", !source || s.look === "3d");
    hide("wallIndividual", !source || !s.patternOn || s.pickSolid || flat);
    hide("wallPlain", s.patternOn);
    hide("wallPatterns", !s.patternOn);
    const ids = showTileIDs ?? (s.sizing === "same" && !(s.tiles > 48));
    root.classList.toggle("hide-names", !ids);
    el("wallMapLabels").setAttribute("aria-pressed", String(ids));
    hide("wallMapLabels", !flat || !s.ready || !find("#tessWallGrid .tess-tile-name"));
    hide("wallPicker", flat || s.pickSolid || !source || selected);
    hide("wallClearTile", !selected);
    hide("wallReview", inspect || !source);
    hide("wallConflict", !s.conflict || !source);
    hide("wallSupportsNote", !el("tessSupports").disabled || s.design === "line" || !s.patternOn);
    hide("wallRails", el("tessRailSection").hidden);
    hide("wallSummary", !s.ready);
    hide("wallQuickFix", el("tessDesignMadeFlat").hidden || !s.ready);
    hide("wallOwnership", !selected);
    set(
      "wallOwnership",
      s.own
        ? "This tile has its own settings"
        : s.selected && s.patternOn
          ? "Follows the wall surface"
          : "",
    );
    hide("tessWarningBadge", el("tessWarningBadge").textContent === "0");
    const pieces = s.tiles === 1 ? "1 tile" : s.tiles + " tiles";
    const files =
      s.fileCount === 1
        ? s.printFiles
          ? "1 print file"
          : "1 model"
        : s.fileCount + (s.printFiles ? " print files" : " models");
    set("wallPieceCount", s.ready ? pieces : s.busy ? "Updating wall…" : "Review wall settings");
    set("wallFiles", s.ready ? files : "");
    set("wallOutputCount", s.ready ? pieces + " · " + files : "");
    set(
      "wallOutputHint",
      s.ready && s.fileCount < s.tiles
        ? "Identical tiles share a file. Match each letter to the wall map."
        : s.printFiles
          ? "Save tile models and print files together."
          : "Models only. Weaves and images are stored in the project.",
    );
    set("wallLayoutStatus", shapes[s.shape] + (s.sizing === "same" ? "" : " · " + sizing[s.sizing]));
    const madeFlat = s.backing === "flat" && s.design !== "flat" && s.design !== "line";
    set(
      "wallBackStatus",
      madeFlat
        ? "Flat for now"
        : { flat: "Flat", cleat: "Cleat", ledge: "Ledge", line: "One line" }[s.design] || "",
    );
    const count = patterns.entries.filter(
      (p) => p.settings.wave_on !== false && p.name !== "flat" && p.settings.amplitude > 0,
    ).length;
    const paused =
      s.patternOn &&
      s.placements &&
      [...(s.placements.weaves || []), ...(s.placements.images || [])].filter(
        (item) => item?.choice === "same" && item?.refused,
      ).length;
    const summary = [
      count ? count + (count === 1 ? " weave" : " weaves") : "",
      patterns.images ? patterns.images + (patterns.images === 1 ? " image" : " images") : "",
      s.customized ? s.customized + (s.customized === 1 ? " custom tile" : " custom tiles") : "",
    ]
      .filter(Boolean)
      .join(" · ");
    set("wallSurfaceStatus", !s.patternOn ? "Off" : paused ? "Repeat paused" : summary || "Plain");
    hide("wallCheck", !paused && !s.conflict);
    const caution = s.conflict
      ? "Review support settings"
      : paused
        ? "Repeat paused on " + paused + (paused === 1 ? " pattern" : " patterns")
        : "";
    if (caution !== lastNotice) {
      lastNotice = caution;
      el("wallCheck").innerHTML = caution
        ? button(
            s.conflict ? "review" : "surface",
            icon(art.alert, 15) + caution + icon(art.next, 14),
            "wall-link",
          )
        : "";
    }
    const measure = s.held.includes("sizing"),
      back = s.held.includes("design");
    const resting = [
      measure ? "Tile sizes" : "",
      back ? "Backing" : "",
      s.held.includes("stand_on") ? "Print edge" : "",
    ].filter(Boolean);
    set(
      "wallRestored",
      resting.join(" · ") +
        (resting.length === 1
          ? " will return with a compatible layout."
          : " will return when compatible."),
    );
    hide("wallRestored", !resting.length || !!proposal);
    const why = all("#tessTileSizesControl input:disabled")
      .map((r) => r.closest("label").title)
      .filter(Boolean);
    set(
      "wallSizesWhy",
      why.length === 2
        ? "This layout uses one tile size. Try rectangles, bricks, triangles or hexagons for more options."
        : why[0] || "",
    );
    hide("wallSizesWhy", !why.length);
    const edgeHint =
      s.shape === "triangle"
        ? "Each triangle stands on its long edge."
        : s.design === "line"
          ? ""
          : all("#tessStandOnControl input:disabled")[0]?.closest("label")?.title || "";
    set("wallEdgeWhy", edgeHint);
    hide("wallEdgeWhy", !edgeHint);
    set(
      "wallControlsHint",
      !source
        ? "Open a model, image or project to begin."
        : s.look === "3d"
          ? (s.pickSolid ? "Click a tile to inspect · " : "") + "Drag to turn · Scroll to zoom"
          : s.look === "outline"
            ? "Shape the edge or cut an opening"
            : s.sizing !== "same"
              ? "Use the tools above to place larger tiles."
              : "Click a tile to inspect it · Scroll to zoom",
    );
    const message = el("tessProjectStatus");
    set(
      "wallFileNotice",
      !message.hidden && !message.textContent.startsWith("Opened ") ? message.textContent : "",
    );
    el("wallFileNotice").title = message.textContent;
    el("tessPreviewTitle").title = message.textContent || el("tessPreviewTitle").textContent;
    if (s.patternOn && active === "surface") paintPatterns(s, patterns);
  }
  function notify() {
    if (initialized && !frame) frame = requestAnimationFrame(paint);
  }
  function clickAction(event) {
    const tapped = event.target.closest("button[data-wall],[role=button][data-wall]");
    if (!tapped || tapped.disabled) return;
    const [key, value] = tapped.dataset.wall.split(":");
    switch (key) {
      case "drawer": {
        const collapsed = root.classList.toggle("wall-drawer-closed");
        tapped.setAttribute("aria-expanded", String(!collapsed));
        window.dispatchEvent(new Event("resize"));
        break;
      }
      case "hexExample":
        if (!wall.studio().source) {
          wall.example("hexagon");
          wall.look("3d");
          go("tiles");
        }
        break;
      case "outline":
        wall.look("outline");
        break;
      case "deselect":
        wall.clearSelection();
        break;
      case "pickGrowth":
      case "chooseTile":
        wall.look("wall");
        el("tessWallGrid").focus({ preventScroll: true });
        break;
      case "3d":
        wall.look("3d");
        break;
      case "bySize":
      case "byCount":
        sizeBy(key === "bySize");
        break;
      case "labels": {
        showTileIDs = tapped.getAttribute("aria-pressed") !== "true";
        notify();
        break;
      }
      case "edit":
        el("weaveEditorButton").click();
        break;
      case "copySurface":
        wall.copyMeshSurface();
        wall.look("3d");
        notify();
        break;
      case "select":
      case "open":
        mesh.select(+value);
        if (key === "open") el("weaveEditorButton").click();
        notify();
        break;
      case "images":
        el("imageEditorButton").click();
        break;
      case "same":
      case "across":
      case "keepAcross":
        wall.place(key === "same" ? "same" : "across");
        notify();
        break;
      case "cancel":
        clearProposal(true);
        break;
      case "accept":
        useLayout();
        break;
      case "review":
        go("print");
        break;
      case "dimensions":
        go("wall");
        break;
      case "layout":
        go("tiles");
        break;
      case "back":
        go("tiles", el("tessDesignControl"));
        break;
      case "surface":
        go("surface");
        break;
      case "supportsOff":
        if (el("tessSupports").checked) el("tessSupports").click();
        break;
      case "plain":
        if (el("tessPattern").checked) el("tessPattern").click();
        break;
      case "warnings":
        el("tessWarningSection").scrollIntoView({ block: "nearest" });
        break;
    }
  }
  function start() {
    if (!window.claylinePalette || initialized) return;
    buildTabs();
    buildSurface();
    buildPrint();
    buildPreview();
    shapeTools();
    find('[data-wall="keepAcross"]').id = "wallKeepAcross";
    root.addEventListener("click", clickAction);
    root.addEventListener("keydown", (event) => {
      if (proposal && event.key === "Escape") {
        event.preventDefault();
        clearProposal(true);
      } else if (
        event.key === "Escape" &&
        !event.defaultPrevented &&
        !event.target.matches("input,select,textarea,[contenteditable]") &&
        wall.studio().look !== "outline"
      ) {
        wall.clearSelection();
      }
    });
    root.addEventListener("change", (e) => {
      if (e.target.name === "tessTileSizes" && e.target.value !== "same") {
        wall.look("wall");
        requestAnimationFrame(() => section("sizes").scrollIntoView({ block: "nearest" }));
      }
      if (e.target.name === "tessOutline" && e.target.value === "drawn") wall.look("outline");
      if (
        e.target.name === "tessOutline" &&
        e.target.value !== "drawn" &&
        wall.studio().look === "outline"
      )
        wall.look("wall");
      notify();
    });
    el("tessViewTabs").addEventListener("click", () => {
      firstLook = false;
    });
    new MutationObserver(notify).observe(el("tessProjectStatus"), {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["hidden"],
    });
    new MutationObserver(notify).observe(el("weaveStrip"), {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["aria-selected", "aria-pressed", "class"],
    });
    root.classList.add("wall-studio");
    initialized = true;
    window.claylineWallStudio = Object.freeze({
      notify,
      reveal,
      requestLayout,
      show: go,
      layoutName: (shape) => shapes[shape],
    });
    showGroup("wall");
  }
  const style = document.createElement("link");
  style.href = "/static/tess-studio.css";
  style.rel = "stylesheet";
  document.head.append(style);
  document.addEventListener("DOMContentLoaded", start);
})();
