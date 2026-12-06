/* Tessellations: a relief sculpture in, a wall of tiles out.
 *
 * This file owns everything inside the Tessellations workspace. The page's
 * shared controls reach it through window.claylineTessellations and through
 * nothing else; it reaches Mesh Mode through claylineWeaveMode: openWallTile,
 * wallTileRequests and wallPattern.
 *
 * A wall can carry Mesh Mode's Weaves and Images. They are one pattern, kept
 * by Mesh Mode: while this workspace is showing, its Pattern and Images
 * panels sit on this rail, and every change to them comes here through
 * patternChanged.
 */
(() => {
  "use strict";

  const $ = (selector) => document.querySelector(selector);
  const $$ = (selector) => Array.from(document.querySelectorAll(selector));

  const API = "/api/tessellations";
  const SVG_SPACE = "http://www.w3.org/2000/svg";
  const RELIEF_GONE = "tessellations_relief_expired";
  // Typing asks for a new wall once the keys have been still this long.
  const TYPING_PAUSE_MS = 350;
  // A save is asked how far it has got about twice a second.
  const SAVE_ASK_MS = 500;
  // Past this many tiles a name on each would be too small to read.
  const MOST_NAMED_TILES = 600;

  const FLAT_HINT = "A flat back, ready for a magnet or a hanger. Each tile hangs on its own.";
  const NO_FLAT_BACK = "This model has no flat back, so Clayline reads the side it faces. "
    + "Use Face the other way if the wall shows the wrong side.";
  const PICTURE_FACTS = "A picture: its lightest parts stand highest. Set Relief depth under Wall.";
  const PICTURE_DEPTH = "A picture has no depth of its own, so the relief starts three coil widths deep. "
    + "Type a Relief depth under Wall to choose your own.";
  const BLANK_SUMMARY = "New blank relief";
  const BLANK_TITLE = "Blank relief";
  const BLANK_FACTS = "A flat face with no sculpture on it. Set its size under Wall, then lay Weaves and Images on it.";
  const PATTERN_ON = "On.";
  const PATTERN_EMPTY = "On. No Weave or Image is set yet: set one below.";
  const PATTERN_CLAY_ONLY = "On. It changes the clay laid on the face, not its shape.";
  const PATTERN_NOT_SAVED = "Weaves and Images are laid as the coil is laid, so they are only in the print files. "
    + "With Print files off, each tile's file is the plain tile.";
  const VASE_MODE_ON = "Mesh Mode has Vase mode on. A wall with Weaves or Images prints in layers: "
    + "turn Vase mode off there before you save.";
  const SUPPORTS_ON = "Mesh Mode has Supports on. A wall with Weaves or Images prints without them: "
    + "turn Supports off there before you save.";
  const FIX_SETTINGS = "Change the settings on the left and the wall comes back.";
  const FIX_FIRST = "Fix what the preview lists first.";
  const DRAWING_WALL = "Drawing the wall…";
  const DRAWING_TILE = "Drawing the tile…";
  const ABOUT_PRINT_FILES = "Save all tiles writes a print file beside every tile while Print files is on. "
    + "For one tile on its own, pick it, choose Open in Mesh Mode, then slice it and save its print file there.";
  const NO_PRINT_SETTINGS = "Clayline couldn't read how Mesh Mode is set, so it can't make the print files. "
    + "Try again, or turn Print files off.";
  // Past this many, the tiles with no print file are counted, not named: the sheet names them all.
  const MOST_NAMED_UNPRINTED = 4;
  const ABOUT_PROJECTS = "Tessellations has no project file yet. Save all tiles writes the wall's files; "
    + "the relief and these settings are not kept when you quit.";
  // The page's own sentences, for a failure that comes with none in a potter's words.
  const NOT_READ = "Clayline couldn't read that file as a relief. Choose a 3D model or a picture.";
  const NO_WALL = "Clayline couldn't work out this wall. Change a setting to try again.";
  const NO_TILE = "Clayline couldn't draw this tile. Try again.";
  const NOT_OPENED = "Mesh Mode couldn't open this tile. Try again.";
  const NOT_SAVED = "Clayline couldn't save the tiles. Try again.";
  const SAVE_LOST = "Clayline lost track of this save. The tiles it wrote are in their folder.";

  // The words the markup starts with, so each line can go back to them.
  const MARKUP = {
    noRelief: $("#tessFileSummary").textContent,
    noFacts: $("#tessReliefFacts").textContent,
    cleatHint: $("#tessDesignHint").textContent,
    caution: $("#tessShrinkageCaution").textContent,
    footnote: $("#tessSaveFootnote").textContent,
    reading: $("#tessLoadingLabel").textContent,
    title: $("#tessPreviewTitle").textContent,
    chip: $("#tessResponseState").textContent,
    saveAll: $("#tessSaveAllLabel").textContent,
    pickTile: $("#tessTileName").textContent,
    patternOff: $("#tessPatternHint").textContent,
  };

  // Mesh Mode's two panels that this rail borrows while the wall is showing.
  const LENT_PANELS = ['section[data-weave-section="pattern"]', 'section[data-weave-section="images"]'];
  // What those panels say about a pot, and what is true of a wall instead.
  // Each is put back as it was when the panels go home.
  const labelOf = (key) => {
    const input = $(`[data-image-key="${key}"]`);
    return input ? input.closest("label") : null;
  };
  const WALL_WORDS = [
    [() => $('[data-twist-preset="0"]'), "title",
      "Line the wave's peaks up from layer to layer: ridges that run level along the wall."],
    [() => $('[data-twist-preset="0.1"]'), "title",
      "Step the wave a little further on each layer: ridges that climb across the wall."],
    [() => $("#weaveWavelengthField"), "title",
      "Crest-to-crest spacing up the wall, in millimetres. A wall keeps it exactly, with no rounding to a whole count."],
    [() => $("#weaveImagesIntro"), "text",
      "Repeat a depth map across the wall, or lay a single image on it. Images and Weaves add together."],
    [() => $('[data-image-key="placement"] option[value="repeat"]'), "text", "Repeat across"],
    [() => labelOf("repeats")?.querySelector("span"), "text", "Copies across"],
    [() => labelOf("pattern_size_mm")?.querySelector("small"), "text",
      "Target width of one copy. Whole copies fit across the wall."],
    [() => labelOf("offset_around_deg")?.querySelector("span"), "text", "Position across (°)"],
    [() => labelOf("offset_around_deg"), "title",
      "Where the Image sits across the wall. 0 is the middle, and 360° is the wall's whole width."],
    [() => labelOf("offset_height_mm"), "title",
      "Where the Image sits up the wall, measured from the middle of the wall's height."],
  ];

  // Each plain number box, and the number of the job it holds.
  const BOXES = [
    ["#tessWallWidth", "wall_width_mm"],
    ["#tessShrinkage", "shrinkage_percent"],
    ["#tessColumns", "columns"],
    ["#tessRows", "rows"],
    ["#tessJoint", "joint_mm"],
    ["#tessRailThickness", "rail_thickness_mm"],
    ["#tessRailHeight", "rail_height_mm"],
    ["#tessRailClearance", "rail_clearance_mm"],
    ["#tessCoil", "coil_mm"],
    ["#tessLayer", "layer_mm"],
    ["#tessLean", "lean_coils"],
  ];

  // The two depths that follow the sculpture or the tile design until a
  // number is typed. While one follows, its box shows what the last plan gave.
  const FOLLOWING = [
    {
      box: "#tessReliefDepth",
      chip: "#tessReliefDepthFollow",
      key: "relief_depth_mm",
      fact: (facts) => facts.relief_depth_fired,
      own: "Your own depth. Click to go back to Clayline's starting depth.",
    },
    {
      box: "#tessBodyDepth",
      chip: "#tessBodyDepthFollow",
      key: "body_depth_mm",
      fact: (facts) => (facts.tile_depth_fired || [])[0],
      own: "Your own depth. Click to go back to the depth this tile design is drawn for.",
    },
  ].map((depth) => ({ ...depth, follows: $(depth.chip).title }));

  // These boxes are worked out from the relief's shape, so they wait for one.
  const NEEDS_RELIEF = ["#tessWallHeight", "#tessTileWidth", "#tessTileHeight", "#tessReliefDepth"];

  const S = {
    // What a plan is asked for: every length in fired millimetres, and a
    // depth null while it follows. The boxes only show it.
    job: null,
    // Where Reset goes back to: the markup's numbers until the server sends its own.
    start: null,
    // Set by the potter's first change, so a late answer never undoes it.
    touched: false,
    fileType: "obj",
    // Whether Save all tiles writes each tile's print file beside it.
    printFiles: true,
    // The file is kept: facing it the other way or turning it sends it again.
    file: null,
    // The facing asked for last. It is the relief's own unless that facing
    // could not be read.
    flip: false,
    turns: 0,
    relief: null,
    // How tall a blank relief's wall is, fired. A loaded relief's height
    // follows its width; a blank one has no shape to follow.
    blankHeight: null,
    // Whether the wall carries Mesh Mode's Weaves and Images, the pattern as
    // Mesh Mode held it last, and what Mesh Mode is set to that a patterned
    // wall cannot print with.
    patternOn: false,
    pattern: null,
    patternLimits: { vase: false, supports: false },
    reading: false,
    // Why the last file could not be read.
    refusal: "",
    // The newest plan, with the relief and job it answers.
    plan: null,
    // A newer plan is on its way, so the wall on screen is out of date.
    working: false,
    followed: { relief_depth_mm: null, body_depth_mm: null },
    selected: null,
    hover: null,
    tileBusy: false,
    tileNote: "",
    saving: null,
    // How the last save ended, or an explanation asked for from the menu.
    // It stands under the Save button until something changes.
    note: null,
  };

  // A late answer finds a newer turn and is dropped.
  let readTurn = 0;
  let readAbort = null;
  let planTurn = 0;
  let planTimer = 0;
  let planAbort = null;
  let planAsked = "";
  let saveTimer = 0;
  let gridPlan = null;
  let hoverMark = null;
  let chosenMark = null;
  const drawn = {};
  // The pattern as text, to tell when it has changed, and a number for each
  // pattern held, so a request is known by it without its pictures.
  let patternJson = "";
  let patternCount = 0;
  const patternMarks = new WeakMap();
  // Where each lent panel came from, and the words it had there.
  const lentFrom = new Map();
  const wordsBefore = [];
  // Whether Mesh Mode spoke up about the last thing done in a lent panel.
  let heardFromMeshMode = false;
  // The box the potter is typing in, from the first key until they leave it.
  // An answer that arrives between two keys leaves that box as it was typed:
  // a tidied number put back under the cursor would change the next key.
  let typingIn = "";
  const beingTyped = (selector) => selector === typingIn && document.activeElement === $(selector);

  const units = () => window.claylineUnits;
  const inInches = () => units().label() === "in";

  // The shell turns the length boxes to the potter's unit once the page has
  // loaded. Until then they hold millimetres, whichever unit is chosen.
  let boxesInUnit = document.readyState === "complete";

  // One length in a line of words: whole millimetres, or inches to two places.
  function amount(mm, places = 0) {
    const inches = inInches();
    return units().fromMm(mm).toLocaleString("en-US", {
      minimumFractionDigits: inches ? 2 : 0,
      maximumFractionDigits: inches ? 2 : places,
    });
  }

  const length = (mm, places = 0) => `${amount(mm, places)} ${units().label()}`;
  const size = (pair) => `${amount(pair[0])} × ${amount(pair[1])} ${units().label()}`;
  const count = (number, word) => `${number.toLocaleString("en-US")} ${word}${number === 1 ? "" : "s"}`;
  const short = (number) => String(Number(number.toFixed(1)));
  const clamp = (number, low, high) => Math.min(high, Math.max(low, number));

  function say(selector, words) {
    const place = $(selector);
    if (place && place.textContent !== words) place.textContent = words;
  }

  function hide(selector, hidden) {
    const place = $(selector);
    if (place && place.hidden !== hidden) place.hidden = hidden;
  }

  function able(selector, enabled) {
    const control = $(selector);
    if (control && control.disabled === enabled) control.disabled = !enabled;
  }

  function line(tag, words) {
    const item = document.createElement(tag);
    item.textContent = words;
    return item;
  }

  // A list is built again only when what it says has changed.
  function list(selector, lines, build) {
    const said = JSON.stringify(lines);
    if (drawn[selector] === said) return;
    drawn[selector] = said;
    $(selector).replaceChildren(...lines.map(build));
  }

  function checked(name) {
    const radio = $(`input[name="${name}"]:checked`);
    return radio ? radio.value : "";
  }

  // The number in a box, in millimetres when the box holds a length. A box
  // with no number in it gives null.
  function typed(selector) {
    const box = $(selector);
    const words = box ? String(box.value).trim() : "";
    if (words === "") return null;
    const number = Number(words);
    if (!Number.isFinite(number)) return null;
    return box.dataset.unit === "mm" && boxesInUnit ? units().toMm(number) : number;
  }

  // A box shows a number short enough to read; the job keeps the exact one.
  // A size Clayline worked out is shown one place shorter than one typed.
  function show(selector, number, workedOut = false) {
    const box = $(selector);
    if (!box) return;
    let words = "";
    if (typeof number === "number" && Number.isFinite(number)) {
      if (box.dataset.unit === "mm") {
        const places = (boxesInUnit && inInches() ? 3 : 2) - (workedOut ? 1 : 0);
        words = String(Number((boxesInUnit ? units().fromMm(number) : number).toFixed(places)));
      } else {
        words = String(Number(number.toFixed(3)));
      }
    }
    if (box.value !== words) box.value = words;
  }

  function markupJob() {
    const held = (selector, otherwise) => {
      const number = typed(selector);
      return number === null ? otherwise : number;
    };
    return {
      wall_width_mm: held("#tessWallWidth", 600),
      columns: held("#tessColumns", 6),
      rows: held("#tessRows", 3),
      design: checked("tessDesign") || "cleat",
      joint_mm: held("#tessJoint", 3),
      shrinkage_percent: held("#tessShrinkage", 0),
      relief_depth_mm: null,
      body_depth_mm: null,
      coil_mm: held("#tessCoil", 5),
      layer_mm: held("#tessLayer", 1.5),
      lean_coils: held("#tessLean", 0.4),
      rail_thickness_mm: held("#tessRailThickness", 19),
      rail_height_mm: held("#tessRailHeight", 38),
      rail_clearance_mm: held("#tessRailClearance", 2),
      profile: $("#tessProfile").value || "potterbot-xl",
    };
  }

  // The job the server starts a wall from, laid over the one already here so
  // a key it leaves out, or sends as something else, keeps its number.
  function jobFrom(sent, base) {
    const job = { ...base };
    if (!sent || typeof sent !== "object") return job;
    Object.keys(job).forEach((key) => {
      const value = sent[key];
      if (key === "design") {
        if (value === "cleat" || value === "flat") job.design = value;
      } else if (key === "profile") {
        if (typeof value === "string" && value) job.profile = value;
      } else if (typeof value === "number" && Number.isFinite(value)) {
        job[key] = value;
      } else if (value === null && FOLLOWING.some((depth) => depth.key === key)) {
        job[key] = null;
      }
    });
    return job;
  }

  const isBlank = () => Boolean(S.relief) && S.relief.blank === true;

  // How tall a relief is for its width. A blank one is as tall as it was typed.
  function aspectOf(relief) {
    if (!relief) return NaN;
    return relief.blank ? S.blankHeight / S.job.wall_width_mm : relief.aspect;
  }

  function wallHeight() {
    let height = NaN;
    if (isBlank()) height = S.blankHeight;
    else if (S.relief) height = S.job.wall_width_mm * S.relief.aspect;
    return Number.isFinite(height) ? height : null;
  }

  // One tile's width or height. The wall's size is the clay's, outer edge to
  // outer edge: its tiles and the gaps between them, with none around them.
  function tileSpan(whole, tiles) {
    if (whole === null || !(tiles > 0)) return null;
    const span = (whole + S.job.joint_mm) / tiles - S.job.joint_mm;
    return Number.isFinite(span) ? span : null;
  }

  // The whole number of rows that leaves the tiles nearest to square.
  function squareRows() {
    const { wall_width_mm: width, columns, joint_mm: gap } = S.job;
    const height = wallHeight();
    if (height === null || !(width > 0 && height > 0 && columns >= 1)) return null;
    const guess = ((height + gap) * columns) / (width + gap);
    if (!Number.isFinite(guess)) return null;
    const fewer = Math.max(1, Math.floor(guess));
    const wide = (width + gap) / columns - gap;
    if (!(wide > 0)) return Math.max(1, Math.round(guess));
    const off = (rows) => {
      const tall = (height + gap) / rows - gap;
      return tall > 0 ? Math.abs(Math.log(tall / wide)) : Infinity;
    };
    return off(fewer + 1) < off(fewer) ? fewer + 1 : fewer;
  }

  function showSizes(skip = "") {
    const sizes = [
      ["#tessWallHeight", wallHeight()],
      ["#tessTileWidth", tileSpan(S.job.wall_width_mm, S.job.columns)],
      ["#tessTileHeight", tileSpan(wallHeight(), S.job.rows)],
    ];
    sizes.forEach(([selector, number]) => {
      if (selector !== skip && !beingTyped(selector)) show(selector, S.relief ? number : null, true);
    });
  }

  function showFollowing(skip = "") {
    FOLLOWING.forEach((depth) => {
      const follows = S.job[depth.key] === null;
      if (depth.box !== skip && !beingTyped(depth.box)) {
        show(depth.box, follows ? S.followed[depth.key] : S.job[depth.key], follows);
      }
      const chip = $(depth.chip);
      const words = follows ? "auto" : "custom";
      if (chip.textContent === words) return;
      chip.textContent = words;
      chip.classList.toggle("is-manual", !follows);
      chip.setAttribute("aria-pressed", String(follows));
      chip.title = follows ? depth.follows : depth.own;
    });
  }

  // Only the cleat tile has a rail, and only its groove fires too small when
  // the clay's shrinkage is left at 0.
  function showDesign() {
    const cleat = S.job.design === "cleat";
    hide("#tessRailFields", !cleat);
    hide("#tessRailAdvanced", !cleat);
    say("#tessDesignHint", cleat ? MARKUP.cleatHint : FLAT_HINT);
    hide("#tessShrinkageCaution", !(cleat && S.job.shrinkage_percent === 0));
  }

  function showAll() {
    BOXES.forEach(([selector, key]) => {
      if (!beingTyped(selector)) show(selector, S.job[key]);
    });
    showSizes();
    showFollowing();
    $$('input[name="tessDesign"]').forEach((radio) => {
      radio.checked = radio.value === S.job.design;
    });
    if ($$("#tessProfile option").some((option) => option.value === S.job.profile)) {
      $("#tessProfile").value = S.job.profile;
    }
    showDesign();
  }

  // Every change to a setting comes through here. What stood under the Save
  // button, and a file that could not be read, are about the wall before it.
  function changed(atOnce) {
    S.touched = true;
    S.note = null;
    S.refusal = "";
    // The wall that comes back is the relief as it was last read.
    if (S.relief) {
      S.flip = Boolean(S.relief.flip);
      S.turns = Number(S.relief.turns) || 0;
    }
    askSoon(atOnce);
  }

  function settingTyped(selector, key, leaving) {
    const number = typed(selector);
    if (number === null) {
      // A box with no number in it changes nothing; what it held comes back.
      if (leaving) show(selector, S.job[key]);
      return;
    }
    // A number outside its range goes as typed: the plan says what is wrong with it.
    S.job[key] = number;
    showSizes();
    showDesign();
    changed(leaving);
  }

  // Width and Height keep a loaded relief's proportions: only the width is
  // kept, and a typed height sets it. A blank relief takes any height.
  function heightTyped(leaving) {
    const height = typed("#tessWallHeight");
    if (isBlank()) {
      if (height === null) {
        if (leaving) showSizes();
        return;
      }
      S.blankHeight = height;
      showSizes("#tessWallHeight");
      changed(leaving);
      return;
    }
    const aspect = S.relief ? S.relief.aspect : 0;
    if (height === null || !(aspect > 0)) {
      if (leaving) showSizes();
      return;
    }
    S.job.wall_width_mm = height / aspect;
    show("#tessWallWidth", S.job.wall_width_mm);
    showSizes("#tessWallHeight");
    changed(leaving);
  }

  // A typed tile size picks the whole number of tiles that comes nearest. On
  // leaving the box it shows the size those tiles really have.
  function tileTyped(selector, leaving) {
    const across = selector === "#tessTileWidth";
    const whole = across ? S.job.wall_width_mm : wallHeight();
    const wanted = typed(selector);
    const gap = S.job.joint_mm;
    const pitch = wanted === null ? NaN : wanted + gap;
    const tiles = whole !== null && pitch > 0 ? Math.max(1, Math.round((whole + gap) / pitch)) : NaN;
    if (Number.isFinite(tiles)) {
      S.job[across ? "columns" : "rows"] = tiles;
      show(across ? "#tessColumns" : "#tessRows", tiles);
    }
    showSizes(leaving ? "" : selector);
    if (wanted !== null) changed(leaving);
  }

  function depthTyped(depth, leaving) {
    const number = typed(depth.box);
    if (number === null) {
      if (leaving) showFollowing();
      return;
    }
    S.job[depth.key] = number;
    showFollowing(depth.box);
    changed(leaving);
  }

  function followAgain(depth) {
    // The chip takes the box back, whatever was being typed in it.
    if (typingIn === depth.box) typingIn = "";
    if (S.job[depth.key] === null) {
      showFollowing();
      return;
    }
    S.job[depth.key] = null;
    showFollowing();
    changed(true);
  }

  // What the server says is in a potter's words when it comes with a code.
  // Anything else gets one of the page's own sentences.
  async function refusalOf(response) {
    const payload = await response.json().catch((error) => {
      if (error.name === "AbortError") throw error;
      return {};
    });
    const inner = payload && payload.detail && typeof payload.detail === "object" ? payload.detail : payload;
    const refusal = new Error(inner && typeof inner.message === "string" ? inner.message : "");
    refusal.status = response.status;
    refusal.code = inner && typeof inner.code === "string" ? inner.code : null;
    return refusal;
  }

  async function answerOf(response) {
    if (!response.ok) throw await refusalOf(response);
    return response.json();
  }

  const sentenceOf = (failure, otherwise) => (
    failure && failure.code && failure.message ? failure.message : otherwise
  );

  function send(path, body, signal) {
    const request = { method: "POST", signal };
    if (body !== undefined) {
      request.headers = { "Content-Type": "application/json" };
      request.body = JSON.stringify(body);
    }
    return fetch(`${API}${path}`, request);
  }

  async function postRelief(file, flip, turns, signal) {
    const query = `filename=${encodeURIComponent(file.name)}&flip=${flip ? 1 : 0}&turns=${turns}`;
    const response = await fetch(`${API}/relief?${query}`, {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream" },
      body: file,
      signal,
    });
    return answerOf(response);
  }

  // Clayline keeps only the last two reliefs it read. When this one has gone
  // the same file is sent again, and what was waiting on it is asked once more.
  async function withRelief(ask) {
    try {
      return await ask();
    } catch (failure) {
      if (failure.code !== RELIEF_GONE || !S.file) throw failure;
    }
    const gone = S.relief;
    const relief = await postRelief(S.file, Boolean(gone.flip), Number(gone.turns) || 0);
    if (S.relief === gone) {
      S.relief = relief;
      const plan = S.plan;
      if (plan && plan.request.relief_id === gone.relief_id) {
        plan.request.relief_id = relief.relief_id;
        if (plan.asked) plan.asked = keyOf(plan.request);
      }
    }
    return ask();
  }

  // One file becomes the relief. A flip or a quarter turn comes through here
  // too, with the file that is already loaded.
  async function readRelief(file, flip, turns) {
    dropPlan();
    readTurn += 1;
    const turn = readTurn;
    if (readAbort) readAbort.abort();
    const controller = new AbortController();
    readAbort = controller;
    S.reading = true;
    S.refusal = "";
    S.note = null;
    S.touched = true;
    render();
    let relief = null;
    let failure = null;
    try {
      relief = await postRelief(file, flip, turns, controller.signal);
    } catch (error) {
      failure = error;
    }
    if (turn !== readTurn) return;
    readAbort = null;
    S.reading = false;
    if (!failure && !(relief && typeof relief.relief_id === "string" && relief.aspect > 0)) {
      failure = new Error("");
    }
    if (failure) {
      // Nothing is taken from a file that could not be read: a relief that
      // was already loaded stays as it was. A facing of it that could not be
      // read stays asked for, so the same button goes back to the one that can.
      S.refusal = sentenceOf(failure, NOT_READ);
      if (file === S.file) {
        S.flip = flip;
        S.turns = turns;
      }
      render();
      return;
    }
    const before = S.relief;
    if (file !== S.file) {
      S.selected = null;
      // A sculpture arrives as itself: its wall carries Weaves and Images
      // once they are switched on for it.
      S.patternOn = false;
      readPattern();
    }
    S.file = file;
    S.flip = Boolean(relief.flip);
    S.turns = Number(relief.turns) || 0;
    S.relief = relief;
    S.plan = null;
    S.hover = null;
    S.followed.relief_depth_mm = null;
    // A new shape, or a quarter turn, gets the rows that leave its tiles
    // nearest to square. The same shape keeps the rows it had.
    if (!before || !(Math.abs(relief.aspect / aspectOf(before) - 1) <= 0.01)) {
      const rows = squareRows();
      if (rows !== null) S.job.rows = rows;
    }
    showAll();
    askSoon(true);
  }

  // A flat face of any size, with no file behind it. It starts as wide as the
  // wall is set and half as tall, with the rows that leave its tiles nearest
  // to square, and with Weaves and Images on: they are what it is for.
  function newBlank() {
    dropPlan();
    // A file still being read is let go of.
    readTurn += 1;
    if (readAbort) readAbort.abort();
    readAbort = null;
    S.reading = false;
    S.refusal = "";
    S.note = null;
    S.touched = true;
    S.file = null;
    S.flip = false;
    S.turns = 0;
    S.relief = {
      blank: true, kind: "blank", name: BLANK_TITLE, filename: "", relief_id: "", flip: false, turns: 0,
    };
    S.blankHeight = S.job.wall_width_mm / 2;
    S.job.relief_depth_mm = null;
    S.followed.relief_depth_mm = null;
    S.plan = null;
    S.selected = null;
    S.hover = null;
    const rows = squareRows();
    if (rows !== null) S.job.rows = rows;
    S.patternOn = true;
    readPattern();
    openPatternPanels();
    showAll();
    askSoon(true);
  }

  // Mesh Mode's Weaves and Images as they stand, taken while the wall's
  // switch is on. The same pattern keeps the object it had, so the wall that
  // answers it still does. Says whether the pattern has changed.
  function readPattern() {
    const mesh = window.claylineWeaveMode;
    let held = null;
    if (S.patternOn && mesh && typeof mesh.wallPattern === "function") {
      try {
        held = mesh.wallPattern();
      } catch {
        held = null;
      }
    }
    if (!held || !held.pattern || typeof held.pattern !== "object") {
      const had = S.pattern !== null;
      S.pattern = null;
      patternJson = "";
      S.patternLimits = { vase: false, supports: false };
      return had;
    }
    S.patternLimits = { vase: Boolean(held.vase), supports: Boolean(held.supports) };
    const json = JSON.stringify(held.pattern);
    if (S.pattern && json === patternJson) return false;
    patternJson = json;
    S.pattern = held.pattern;
    patternCount += 1;
    patternMarks.set(S.pattern, patternCount);
    return true;
  }

  // The Weaves and Images are looked at again. A drag asks for the wall after
  // a pause; a finished change asks at once.
  function lookAtPattern(atOnce) {
    if (!S.patternOn) return;
    if (readPattern()) changed(atOnce);
    else render();
  }

  // Mesh Mode says its Weaves and Images have changed while the wall is showing.
  function patternChanged(atOnce) {
    heardFromMeshMode = true;
    lookAtPattern(atOnce !== false);
  }

  // What is saved, or opened in Mesh Mode, is the wall on screen. Weaves and
  // Images changed since it was drawn are drawn first.
  function patternMoved() {
    if (!S.patternOn || !readPattern()) return false;
    changed(true);
    return true;
  }

  // The first of the two borrowed panels is opened when the switch goes on,
  // so its settings are there to see.
  function openPatternPanels() {
    const strip = $("#weaveStrip");
    if (strip) window.claylinePalette?.reveal(strip);
    const row = $("#tessPatternRow");
    if (row) window.claylinePalette?.reveal(row);
  }

  // One tooltip, said for a wall. Mesh Mode keeps its own copy of a tooltip
  // it swaps for a reason while the control is greyed, so that copy is changed
  // too. Gives back what puts it right again.
  function swapTitle(part, words) {
    const kept = part.dataset.enabledTitle;
    const before = part.getAttribute("title");
    if (kept !== undefined) part.dataset.enabledTitle = words;
    if (kept === undefined || before === kept) part.setAttribute("title", words);
    return () => {
      if (kept !== undefined) part.dataset.enabledTitle = kept;
      if (part.getAttribute("title") !== words) return;
      if (kept !== undefined) part.setAttribute("title", kept);
      else if (before === null) part.removeAttribute("title");
      else part.setAttribute("title", before);
    };
  }

  function swapWords(part, words) {
    const before = part.textContent;
    part.textContent = words;
    return () => {
      part.textContent = before;
    };
  }

  // Mesh Mode's Pattern and Images panels sit on this rail while the wall is
  // showing, and go home before Mesh Mode is seen again. An empty piece of
  // text keeps each one's place there: it changes nothing about how the rail
  // is laid out.
  function lend(lending) {
    const host = $("#tessPatternHost");
    if (!host) return;
    if (!lending) {
      lentFrom.forEach((place, panel) => {
        const home = place.parentNode;
        if (!home) return;
        home.insertBefore(panel, place);
        home.removeChild(place);
      });
      lentFrom.clear();
      wordsBefore.splice(0).forEach((putBack) => putBack());
      return;
    }
    LENT_PANELS.forEach((selector) => {
      const panel = $(selector);
      const home = panel ? panel.parentNode : null;
      if (!home || lentFrom.has(panel)) return;
      const place = document.createTextNode("");
      home.insertBefore(place, panel);
      host.append(panel);
      lentFrom.set(panel, place);
    });
    if (wordsBefore.length) return;
    WALL_WORDS.forEach(([find, kind, words]) => {
      const part = find();
      if (part) wordsBefore.push(kind === "title" ? swapTitle(part, words) : swapWords(part, words));
    });
  }

  // The mode buttons say when the wall is shown and when it is put away.
  function shown(showing) {
    lend(Boolean(showing));
    if (!showing) return;
    if (readPattern()) changed(true);
    else render();
  }

  // The loaded model, faced or turned another way. Going back to the facing
  // that is already read needs no reading: its wall is still here.
  function face(flip, turns) {
    const relief = S.relief;
    if (flip === Boolean(relief.flip) && turns === (Number(relief.turns) || 0)) changed(true);
    else readRelief(S.file, flip, turns);
  }

  // What a plan, a tile and a save are asked for: the relief, or the height of
  // a blank one, the job, and the Weaves and Images when the wall has them.
  function planRequest() {
    const request = isBlank()
      ? { blank: { height_mm: S.blankHeight }, job: { ...S.job } }
      : { relief_id: S.relief.relief_id, job: { ...S.job } };
    if (S.pattern) request.pattern = S.pattern;
    return request;
  }

  // A request as one line, to tell two apart. Its Weaves and Images go in as
  // the number they were given when Mesh Mode handed them over: an Image can
  // carry a whole picture.
  function keyOf(request) {
    const { pattern, ...rest } = request;
    return JSON.stringify({ ...rest, pattern: pattern ? patternMarks.get(pattern) || -1 : 0 });
  }

  function dropPlan() {
    window.clearTimeout(planTimer);
    planTimer = 0;
    planTurn += 1;
    if (planAbort) planAbort.abort();
    planAbort = null;
    planAsked = "";
    S.working = false;
  }

  // Typing waits for a pause before it asks; a finished change asks at once.
  // A newer ask abandons the one before it.
  function askSoon(atOnce) {
    if (!S.relief || S.reading) {
      render();
      return;
    }
    const wanted = keyOf(planRequest());
    if (S.plan && S.plan.asked === wanted) {
      // The wall on screen already answers these settings.
      dropPlan();
      render();
      return;
    }
    if (planAsked === wanted && !planTimer) {
      render();
      return;
    }
    dropPlan();
    S.working = true;
    planAsked = wanted;
    if (atOnce) askPlan();
    else planTimer = window.setTimeout(askPlan, TYPING_PAUSE_MS);
    render();
  }

  async function askPlan(again = true) {
    planTimer = 0;
    const turn = planTurn;
    const controller = new AbortController();
    planAbort = controller;
    planAsked = keyOf(planRequest());
    let answer = null;
    let failure = null;
    try {
      answer = await withRelief(async () => (
        answerOf(await send("/plan", { ...planRequest(), picture: true }, controller.signal))
      ));
    } catch (error) {
      failure = error;
    }
    if (turn !== planTurn) return;
    // Only the plan asked for last is drawn its picture. One that lost its
    // turn to another is asked for again, once.
    if (answer && answer.ok && !answer.picture && again) {
      askPlan(false);
      return;
    }
    planAbort = null;
    planAsked = "";
    S.working = false;
    const request = planRequest();
    S.plan = failure
      ? { ...planFrom(null, request), problems: [sentenceOf(failure, NO_WALL)], asked: "" }
      : planFrom(answer, request);
    planAnswered();
    render();
  }

  // A plan as the page keeps it. One that could not be asked for is kept the
  // same way, as a wall with one problem, and is asked for again at the next change.
  function planFrom(answer, request) {
    const sent = answer && typeof answer === "object" ? answer : {};
    const facts = sent.facts && typeof sent.facts === "object" ? sent.facts : null;
    const problems = Array.isArray(sent.problems)
      ? sent.problems.filter((problem) => typeof problem === "string" && problem)
      : [];
    const ok = sent.ok === true && Boolean(facts) && !problems.length;
    if (!ok && !problems.length) problems.push(NO_WALL);
    const eased = sent.eased && typeof sent.eased === "object" ? sent.eased : null;
    const swing = sent.pattern && typeof sent.pattern === "object" ? sent.pattern : null;
    return {
      ok,
      problems,
      facts,
      names: Array.isArray(sent.names) ? sent.names : [],
      stem: typeof sent.stem === "string" ? sent.stem : "",
      eased: eased && Number.isFinite(eased.most_mm) && Number.isFinite(eased.share) ? eased : null,
      picture: typeof sent.picture === "string" ? sent.picture : "",
      // How far the wall's Weaves and Images move its face, when they lay anything.
      pattern: swing && Number.isFinite(swing.inward_fired) && Number.isFinite(swing.outward_fired)
        ? swing
        : null,
      request,
      asked: keyOf(request),
    };
  }

  function planAnswered() {
    const plan = S.plan;
    if (plan.facts) {
      FOLLOWING.forEach((depth) => {
        const given = depth.fact(plan.facts);
        if (plan.request.job[depth.key] === null && Number.isFinite(given)) S.followed[depth.key] = given;
      });
    }
    // The choice is kept when that tile is still on the wall.
    const tile = S.selected;
    const name = tile && plan.names[tile.row] ? plan.names[tile.row][tile.column] : "";
    S.selected = name ? { row: tile.row, column: tile.column, name } : null;
    S.hover = null;
    if (!S.tileBusy) S.tileNote = "";
    showFollowing();
  }

  // What the stage shows. Only one of these is true at a time.
  function view() {
    if (S.reading) return "reading";
    if (S.refusal) return "refused";
    if (!S.relief) return "empty";
    if (!S.plan) return "drawing";
    return S.plan.ok ? "wall" : "problems";
  }

  function chipNow(now) {
    if (S.saving) return ["Saving…", "transient"];
    if (S.reading) return ["Reading…", "transient"];
    if (S.working) return ["Working…", "transient"];
    if (now === "empty") return [MARKUP.chip, ""];
    if (now === "refused") return ["Not read", "error"];
    if (now === "problems") return ["Not ready", "warning"];
    if (now === "wall" && S.note && S.note.chip) return [S.note.chip, S.note.kind];
    return ["Ready", "exact"];
  }

  function footnoteNow(now) {
    const saving = S.saving;
    // An explanation asked for from the menu is read even while a save runs.
    if (S.note && (!saving || S.note.explains)) return S.note.words;
    if (saving) {
      const tile = `tile ${Math.min(saving.done + 1, saving.total)} of ${saving.total}`;
      return saving.printFiles ? `Saving ${tile} and its print file…` : `Saving ${tile}…`;
    }
    if (now === "wall") {
      const tiles = S.plan.facts.tiles;
      const files = S.printFiles
        ? `${count(tiles, "tile")} and ${tiles === 1 ? "its print file" : "their print files"}`
        : count(tiles, "file");
      return `${files} into a new folder, with a picture of the wall and a sheet to print.`;
    }
    // A relief is still loaded behind a file, or a facing, that could not be read.
    if (now === "problems" || (now === "refused" && S.relief)) return FIX_FIRST;
    if (now === "reading") return MARKUP.reading;
    if (now === "drawing") return DRAWING_WALL;
    return MARKUP.footnote;
  }

  function reliefWords() {
    const relief = S.relief;
    if (!relief) return MARKUP.noFacts;
    if (relief.blank) return BLANK_FACTS;
    if (relief.kind !== "mesh") return PICTURE_FACTS;
    const parts = [];
    const longer = Math.max(relief.aspect, 1 / relief.aspect);
    if (longer < 1.05) parts.push("As wide as it is tall");
    else if (relief.aspect < 1) parts.push(`${short(longer)} times as wide as it is tall`);
    else parts.push(`${short(longer)} times as tall as it is wide`);
    if (Number.isFinite(relief.depth_per_width)) {
      parts.push(`relief ${short(relief.depth_per_width * 100)}% of its width`);
    }
    const shape = parts.join(" · ");
    return relief.flat_back === false ? `${shape}. ${NO_FLAT_BACK}` : shape;
  }

  // The line under the wall's switch: what its Weaves and Images do to a tile.
  // How far the face moves comes from the wall on screen, once it has answered.
  function patternWords() {
    if (!S.patternOn) return MARKUP.patternOff;
    const plan = S.plan;
    if (!plan || !plan.facts || !plan.request.pattern || plan.request.pattern !== S.pattern) return PATTERN_ON;
    if (!plan.pattern) return PATTERN_EMPTY;
    const inward = plan.pattern.inward_fired;
    const outward = plan.pattern.outward_fired;
    const deeper = inward >= 0.05 ? `, so each tile is drawn ${length(inward, 1)} deeper` : "";
    if (inward >= 0.05 && outward >= 0.05) {
      return `On. The face moves up to ${length(inward, 1)} in and ${length(outward, 1)} out${deeper}.`;
    }
    if (inward >= 0.05) return `On. The face moves up to ${length(inward, 1)} in${deeper}.`;
    if (outward >= 0.05) return `On. The face moves up to ${length(outward, 1)} out.`;
    return PATTERN_CLAY_ONLY;
  }

  // What the potter should know before printing a wall that can be made.
  function warnings() {
    const plan = S.plan;
    const relief = S.relief;
    const job = plan.request.job;
    const found = [];
    if (plan.eased && plan.eased.most_mm > 0.5) {
      const share = plan.eased.share * 100;
      found.push(["Steep edges eased",
        `${share < 1 ? "Less than 1%" : `About ${Math.round(share)}%`} of the wall climbs faster than a layer `
        + `can lean, so those edges print as slopes, up to ${length(plan.eased.most_mm, 1)} from the `
        + "sculpture. A shallower relief keeps more of its edges."]);
    }
    if (job.design === "cleat" && job.shrinkage_percent === 0) {
      found.push(["Shrinkage is 0", MARKUP.caution]);
    }
    if (relief.kind === "image" && job.relief_depth_mm === null) {
      found.push(["Relief depth is a starting guess", PICTURE_DEPTH]);
    }
    if (relief.kind === "mesh" && relief.flat_back === false) {
      found.push(["No flat back", NO_FLAT_BACK]);
    }
    return found;
  }

  function warningItem([title, words]) {
    const item = document.createElement("article");
    item.className = "warning-item tess-warning";
    item.dataset.severity = "warning";
    const mark = document.createElement("span");
    mark.className = "warning-mark";
    mark.setAttribute("aria-hidden", "true");
    const body = document.createElement("div");
    body.className = "warning-row-body";
    body.append(line("strong", title), line("p", words));
    item.append(mark, body);
    return item;
  }

  // Everything on screen is worked out here from what the page holds, in one
  // place, so no line is left saying what was true a moment ago.
  function render() {
    const now = view();
    const relief = S.relief;
    const plan = S.plan;
    const facts = plan ? plan.facts : null;
    const wall = now === "wall";
    const label = units().label();

    hide("#tessEmptyState", now !== "empty");
    hide("#tessLoadingState", now !== "reading" && now !== "drawing");
    say("#tessLoadingLabel", now === "drawing" ? DRAWING_WALL : MARKUP.reading);
    hide("#tessErrorState", now !== "refused" && now !== "problems");
    hide("#tessWallState", !wall);
    hide("#tessWorking", !S.working);
    if (now === "refused") {
      say("#tessErrorMessage", S.refusal);
      list("#tessProblemList", [], (words) => line("li", words));
    } else if (now === "problems") {
      say("#tessErrorMessage", FIX_SETTINGS);
      list("#tessProblemList", plan.problems, (words) => line("li", words));
    }

    const [chipWords, chipKind] = chipNow(now);
    say("#tessResponseState", chipWords);
    ["transient", "exact", "warning", "error"].forEach((kind) => {
      $("#tessResponseState").classList.toggle(`is-${kind}`, chipKind === kind);
    });

    // The three lines a closed panel repeats: the file, the wall, the tiles.
    const blank = isBlank();
    let named = MARKUP.noRelief;
    if (blank) named = BLANK_SUMMARY;
    else if (relief) named = relief.filename || relief.name;
    say("#tessFileSummary", named);
    let onWall = "";
    if (facts) {
      onWall = `${size(facts.wall_fired)} on the wall`;
      // A blank relief has no sculpture to give a depth for.
      if (!blank) onWall += ` · relief ${length(facts.relief_depth_fired)} deep`;
    }
    say("#tessWallReadout", onWall);
    hide("#tessReliefDepthField", blank);
    let tiles = "";
    if (facts) {
      tiles = facts.tiles === 1
        ? `1 tile · ${size(facts.tile_fired)} fired`
        : `${count(facts.tiles, "tile")} · each ${size(facts.tile_fired)} fired`;
      if (facts.shrinkage_percent > 0) tiles += ` · printed ${size(facts.tile_printed)}`;
    }
    say("#tessGridReadout", tiles);

    const model = Boolean(relief) && relief.kind === "mesh";
    hide("#tessTurnRow", !model);
    const flip = $("#tessFlipButton");
    if (flip.getAttribute("aria-pressed") !== String(S.flip)) flip.setAttribute("aria-pressed", String(S.flip));
    able("#tessFlipButton", !S.reading);
    able("#tessTurnButton", !S.reading);
    say("#tessReliefFacts", reliefWords());
    NEEDS_RELIEF.forEach((selector) => able(selector, Boolean(relief)));

    let title = MARKUP.title;
    if (relief) title = facts ? `${relief.name} · ${facts.columns} × ${facts.rows} tiles` : relief.name;
    // A new blank relief is a button, here and on the empty stage.
    able("#tessBlankButton", !S.reading && !S.saving);
    able("#tessEmptyBlankButton", !S.reading && !S.saving);
    say("#tessPreviewTitle", title);

    const saving = S.saving;
    able("#tessSaveAllButton", wall && !S.working && !saving);
    say("#tessSaveAllLabel", saving ? "Saving…" : MARKUP.saveAll);
    hide("#tessStopButton", !saving);
    able("#tessStopButton", Boolean(saving) && Boolean(saving.id) && !saving.stopping);
    say("#tessSaveFootnote", footnoteNow(now));
    restFolder();

    // The wall's own switch, the two panels under it, and what its Weaves and
    // Images do to a tile.
    const toggle = $("#tessPattern");
    if (toggle.checked !== S.patternOn) toggle.checked = S.patternOn;
    hide("#tessPatternHost", !S.patternOn);
    say("#tessPatternHint", patternWords());
    // Only the wall on screen says whether anything is laid on it.
    let caution = "";
    if (wall && plan.pattern) {
      if (!S.printFiles) caution = PATTERN_NOT_SAVED;
      else if (S.patternLimits.vase) caution = VASE_MODE_ON;
      else if (S.patternLimits.supports) caution = SUPPORTS_ON;
    }
    say("#tessPrintFilesCaution", caution);
    hide("#tessPrintFilesCaution", !caution);

    hide("#tessInspectorQuiet", Boolean(facts));
    hide("#tessReportSummary", !facts);
    if (facts) {
      say("#tessStatTiles", facts.tiles.toLocaleString("en-US"));
      say("#tessStatLayers", facts.layers.toLocaleString("en-US"));
      say("#tessStatWallFired", size(facts.wall_fired));
      say("#tessStatWallPrinted", size(facts.wall_printed));
      say("#tessStatTileFired", size(facts.tile_fired));
      say("#tessStatTilePrinted", size(facts.tile_printed));
      say("#tessStatRelief", length(facts.relief_depth_fired));
      say("#tessStatDepth",
        `${amount(facts.tile_depth_fired[0])} to ${amount(facts.tile_depth_fired[1])} ${label}`);
    }

    // The card is there with every wall, asking for a tile until one is picked.
    const tile = wall ? S.selected : null;
    hide("#tessTileCard", !wall);
    say("#tessTileName", tile ? `Tile ${tile.name}` : MARKUP.pickTile);
    say("#tessTilePlace", tile
      ? `row ${tile.row + 1} of ${facts.rows} · column ${tile.column + 1} of ${facts.columns}`
      : "");
    able("#tessOpenTileButton", Boolean(tile) && !S.working && !S.tileBusy);
    able("#tessSaveTileButton", Boolean(tile) && !S.working && !S.tileBusy);
    say("#tessTileStatus", tile ? S.tileNote : "");

    const found = wall ? warnings() : [];
    hide("#tessWarningSection", !found.length);
    say("#tessWarningBadge", String(found.length));
    list("#tessWarningList", found, warningItem);

    // One rail carries a row, so the list has one line a row, bottom row first.
    const rails = wall && facts.rail && Array.isArray(facts.rail.top_edges_fired)
      ? facts.rail.top_edges_fired
      : [];
    hide("#tessRailSection", !rails.length);
    list("#tessRailList", rails.map((edge, row) => `Row ${row + 1}: ${length(edge)}`),
      (words) => line("li", words));

    // The wall is drawn last, so nothing above waits on it.
    if (wall) drawWall(plan);
  }

  function shape(tag, marks = {}) {
    const drawing = document.createElementNS(SVG_SPACE, tag);
    Object.entries(marks).forEach(([name, value]) => drawing.setAttribute(name, String(value)));
    return drawing;
  }

  const at = (number) => Number(number.toFixed(3));

  // The picture, and over it one drawing in the wall's own millimetres: a
  // line down each gap, the tile under the pointer, the chosen tile, and
  // each tile's name while there are few enough to read.
  function drawWall(plan) {
    const [wide, tall] = plan.facts.wall_fired;
    if (!(wide > 0 && tall > 0)) return;
    const picture = $("#tessWallPicture");
    if (plan.picture) {
      if (picture.getAttribute("src") !== plan.picture) picture.setAttribute("src", plan.picture);
    } else if (picture.getAttribute("src") !== null) {
      picture.removeAttribute("src");
    }
    hide("#tessWallPicture", !plan.picture);
    // The wall keeps its proportions; the style sheet fits it to the stage.
    const proportions = `--tess-wall-ratio: ${at(wide / tall)}`;
    const frame = $("#tessWall");
    if (frame.getAttribute("style") !== proportions) frame.setAttribute("style", proportions);
    if (gridPlan !== plan) {
      drawGrid(plan, wide, tall);
      gridPlan = plan;
    }
    markTiles();
  }

  // Where the tiles stand on the wall, in its fired millimetres: `across` and
  // `up` run from one tile's edge to the same edge of the next, a tile and a
  // gap. There is a gap between tiles and none around them.
  function layout(plan) {
    const { columns, rows } = plan.facts;
    const [wide, tall] = plan.facts.wall_fired;
    const gap = Math.max(0, Number(plan.facts.joint_fired) || 0);
    const across = (wide + gap) / columns;
    const up = (tall + gap) / rows;
    return { columns, rows, wide, tall, gap, across, up, tileWide: across - gap, tileTall: up - gap };
  }

  function drawGrid(plan, wide, tall) {
    const { columns, rows, gap, across, up, tileWide, tileTall } = layout(plan);
    // One line down the middle of each gap.
    let gaps = "";
    for (let column = 1; column < columns; column += 1) {
      gaps += `M${at(column * across - gap / 2)} 0V${at(tall)}`;
    }
    for (let row = 1; row < rows; row += 1) gaps += `M0 ${at(tall - (row * up - gap / 2))}H${at(wide)}`;
    const drawing = shape("svg", {
      viewBox: `0 0 ${at(wide)} ${at(tall)}`,
      preserveAspectRatio: "none",
      "aria-hidden": "true",
    });
    hoverMark = shape("rect", { class: "tess-tile-hover", visibility: "hidden" });
    chosenMark = shape("rect", { class: "tess-tile-chosen", visibility: "hidden" });
    drawing.append(shape("path", { class: "tess-gap-lines", d: gaps }), hoverMark, chosenMark);
    if (columns * rows <= MOST_NAMED_TILES) {
      const letters = plan.names.reduce(
        (most, names) => names.reduce((longest, name) => Math.max(longest, String(name).length), most),
        1,
      );
      // Sized in the wall's millimetres so a name fits its tile, and never
      // grows past a label's size on a wall of a few large tiles.
      const height = Math.min(tileTall * 0.26, (tileWide * 0.82) / (letters * 0.62), wide / 45, tall / 24);
      plan.names.forEach((names, row) => names.forEach((name, column) => {
        const words = shape("text", {
          class: "tess-tile-name",
          x: at(column * across + tileWide / 2),
          y: at(tall - (row * up + tileTall / 2)),
          "font-size": at(height),
          "stroke-width": at(height * 0.22),
        });
        words.textContent = name;
        drawing.append(words);
      }));
    }
    $("#tessWallGrid").replaceChildren(drawing);
  }

  // Row 0 is the bottom row, so a tile's rectangle is measured up from the
  // bottom of the drawing.
  function markTiles() {
    const plan = S.plan;
    if (!plan || !plan.ok || gridPlan !== plan) return;
    const { tall, across, up, tileWide, tileTall } = layout(plan);
    // Each mark frames the tile's own clay, not the gap beside it.
    [[hoverMark, S.hover], [chosenMark, S.selected]].forEach(([mark, tile]) => {
      if (!mark) return;
      if (!tile) {
        mark.setAttribute("visibility", "hidden");
        return;
      }
      mark.setAttribute("x", String(at(tile.column * across)));
      mark.setAttribute("y", String(at(tall - (tile.row * up + tileTall))));
      mark.setAttribute("width", String(at(tileWide)));
      mark.setAttribute("height", String(at(tileTall)));
      mark.setAttribute("visibility", "visible");
    });
  }

  // The tile under the pointer. In a gap it is the nearer of the two beside it.
  function tileUnder(event) {
    if (view() !== "wall") return null;
    const { columns, rows, wide, tall, gap, across, up } = layout(S.plan);
    const box = $("#tessWallGrid").getBoundingClientRect();
    if (!(box.width > 0 && box.height > 0)) return null;
    const right = ((event.clientX - box.left) / box.width) * wide;
    const above = (1 - (event.clientY - box.top) / box.height) * tall;
    const column = Math.floor((right + gap / 2) / across);
    const row = Math.floor((above + gap / 2) / up);
    if (!Number.isInteger(column) || !Number.isInteger(row)) return null;
    return { row: clamp(row, 0, rows - 1), column: clamp(column, 0, columns - 1) };
  }

  function pick(row, column) {
    const names = S.plan.names[row];
    const name = names ? names[column] : "";
    if (!name) return;
    S.selected = { row, column, name };
    if (!S.tileBusy) S.tileNote = "";
    render();
  }

  function hoverOver(tile) {
    const was = S.hover;
    if ((was && tile && was.row === tile.row && was.column === tile.column) || (!was && !tile)) return;
    S.hover = tile;
    markTiles();
  }

  // With the wall focused the arrow keys move the choice. Up is up the wall,
  // and the first press picks the bottom left tile.
  function stepChoice(event) {
    const steps = { ArrowLeft: [0, -1], ArrowRight: [0, 1], ArrowUp: [1, 0], ArrowDown: [-1, 0] };
    const step = steps[event.key];
    if (!step || view() !== "wall") return;
    event.preventDefault();
    const { columns, rows } = S.plan.facts;
    const from = S.selected;
    if (!from) {
      pick(0, 0);
      return;
    }
    pick(clamp(from.row + step[0], 0, rows - 1), clamp(from.column + step[1], 0, columns - 1));
  }

  // The server names each tile's file. A name with letters a header cannot
  // carry comes in a second form, read first.
  function namedBy(response) {
    const header = response.headers.get("content-disposition") || "";
    let name = "";
    const wide = /filename\*\s*=\s*UTF-8''([^;]+)/i.exec(header);
    if (wide) {
      try {
        name = decodeURIComponent(wide[1].trim());
      } catch {
        name = "";
      }
    }
    if (!name) {
      const plain = /filename\s*=\s*"([^"]*)"/i.exec(header) || /filename\s*=\s*([^;]+)/i.exec(header);
      name = plain ? plain[1].trim() : "";
    }
    return name.split(/[\\/]/).pop();
  }

  async function tileFile(plan, tile, fileType) {
    const response = await send("/tile", {
      ...plan.request,
      row: tile.row,
      column: tile.column,
      file_type: fileType,
    });
    if (!response.ok) throw await refusalOf(response);
    const blob = await response.blob();
    return { blob, name: namedBy(response) || `${plan.stem}-${tile.name}.${fileType}` };
  }

  const tileReady = () => view() === "wall" && Boolean(S.selected) && !S.working && !S.tileBusy;

  // Both tile buttons ask for the chosen tile's file, then do their own thing with it.
  async function withTile(fileType, use) {
    if (!tileReady() || patternMoved()) return;
    const plan = S.plan;
    const tile = S.selected;
    S.tileBusy = true;
    S.tileNote = DRAWING_TILE;
    render();
    let got = null;
    let note = "";
    try {
      got = await withRelief(() => tileFile(plan, tile, fileType));
    } catch (failure) {
      note = sentenceOf(failure, NO_TILE);
    }
    S.tileBusy = false;
    S.tileNote = note;
    render();
    if (!got) return;
    const said = use(got, plan, tile);
    if (said) {
      S.tileNote = said;
      render();
    }
  }

  // Mesh Mode takes the tile as a file, and is told the coil it was drawn for.
  function openTile() {
    withTile("obj", ({ blob, name }, plan, tile) => {
      const file = new File([blob], name, { type: "application/octet-stream" });
      const mesh = window.claylineWeaveMode;
      const opened = Boolean(mesh) && mesh.openWallTile(file, {
        name: tile.name,
        coilMm: plan.request.job.coil_mm,
        layerMm: plan.request.job.layer_mm,
        // A wall with Weaves and Images keeps them on when its tile is opened.
        patterned: Boolean(plan.pattern),
      });
      return opened ? "" : NOT_OPENED;
    });
  }

  function saveTile() {
    withTile(S.fileType, ({ blob, name }) => {
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = name;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 0);
      return "";
    });
  }

  const saveReady = () => view() === "wall" && !S.working && !S.saving;

  function saveAll() {
    if (!saveReady() || patternMoved()) return false;
    startSave();
    return true;
  }

  // The tiles are written by the server while the page asks how far it has got.
  async function startSave() {
    const plan = S.plan;
    const asked = {
      ...plan.request,
      file_type: S.fileType,
      folder: String($("#tessFolder").value || ""),
    };
    if (S.printFiles) {
      // Each print file is the one Mesh Mode would give that tile as it is set
      // now, with the wall's Weaves and Images when it has them and none otherwise.
      try {
        asked.print_files = window.claylineWeaveMode.wallTileRequests({ patterned: Boolean(plan.pattern) });
      } catch {
        S.note = { words: NO_PRINT_SETTINGS, chip: "Not saved", kind: "error" };
        render();
        return;
      }
    }
    const saving = {
      id: "", folder: "", total: plan.facts.tiles, done: 0, stopping: false, printFiles: S.printFiles,
    };
    S.saving = saving;
    S.note = null;
    render();
    let answer = null;
    let failure = null;
    try {
      // Asked with the relief as the plan names it now: a relief Clayline had
      // let go of is read again under a new name before the second ask. A
      // blank relief has no name to send.
      answer = await withRelief(async () => (
        answerOf(await send("/export", plan.request.blank
          ? asked
          : { ...asked, relief_id: plan.request.relief_id }))
      ));
    } catch (error) {
      failure = error;
    }
    if (S.saving !== saving) return;
    if (failure) {
      S.saving = null;
      S.note = { words: sentenceOf(failure, NOT_SAVED), chip: "Not saved", kind: "error" };
      render();
      return;
    }
    saving.id = String(answer.export_id);
    saving.folder = typeof answer.folder === "string" ? answer.folder : "";
    if (Number.isFinite(answer.total)) saving.total = answer.total;
    render();
    watchSave(saving);
  }

  function watchSave(saving) {
    window.clearTimeout(saveTimer);
    saveTimer = window.setTimeout(() => askSave(saving), SAVE_ASK_MS);
  }

  async function askSave(saving) {
    if (S.saving !== saving) return;
    let status = null;
    let failure = null;
    try {
      status = await answerOf(await fetch(`${API}/export/${encodeURIComponent(saving.id)}`));
    } catch (error) {
      failure = error;
    }
    if (S.saving !== saving) return;
    if (failure) {
      S.saving = null;
      S.note = { words: sentenceOf(failure, SAVE_LOST), chip: "Not saved", kind: "error" };
      render();
      return;
    }
    saveAnswered(saving, status);
  }

  function saveAnswered(saving, status) {
    if (Number.isFinite(status.done)) saving.done = status.done;
    if (Number.isFinite(status.total)) saving.total = status.total;
    if (typeof status.folder === "string" && status.folder) saving.folder = status.folder;
    if (status.state === "running") {
      render();
      watchSave(saving);
      return;
    }
    window.clearTimeout(saveTimer);
    S.saving = null;
    S.note = saveOutcome(saving, status);
    render();
  }

  // A few tiles are named; past that they are counted, and the sheet names them
  // all. A save cut short wrote no sheet, so there every one is named.
  function tilesNamed(names, every = false) {
    if (!every && names.length > MOST_NAMED_UNPRINTED) return "";
    if (names.length < 3) return names.join(" and ");
    return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
  }

  // What became of the print files: the words that go with the tiles, any that
  // follow, and whether a list was too long to name here. A tile's own file is
  // always written; only its print file can be missing. After a save cut short
  // the words follow a sentence about something else, so they say which tiles
  // they mean themselves.
  function printFilesSaved(saving, report, cutShort = false) {
    if (!report || typeof report !== "object") return { beside: "", after: "", counted: false };
    const strings = (names) => (Array.isArray(names) ? names.map(String) : []);
    const without = strings(report.without);
    const warned = strings(report.warned);
    const one = saving.done === 1;
    const listed = (names) => {
      const named = tilesNamed(names, cutShort);
      return named ? ` (${named})` : "";
    };
    let beside = "";
    let after = "";
    if (!without.length) {
      beside = one ? " and its print file" : " and their print files";
    } else if (without.length === 1 && (cutShort || saving.done > 1)) {
      after += ` ${without[0]} has no print file: open it in Mesh Mode to see why.`;
    } else if (without.length >= saving.done) {
      if (cutShort) {
        after += ` None of the ${saving.done} tiles saved has a print file: `
          + "open one in Mesh Mode to see why.";
      } else {
        after += one
          ? " Its print file could not be made: open it in Mesh Mode to see why."
          : " None of their print files could be made: open one in Mesh Mode to see why.";
      }
    } else {
      const those = cutShort ? `the ${saving.done} tiles saved` : "them";
      after += ` ${without.length} of ${those} have no print file${listed(without)}: `
        + "open one in Mesh Mode to see why.";
    }
    if (warned.length === 1) {
      after += ` Mesh Mode has a warning about the print file of ${warned[0]}: `
        + "open that tile there and read it before you print.";
    } else if (warned.length) {
      after += ` Mesh Mode has warnings about ${warned.length} of the print files${listed(warned)}: `
        + "open each of those tiles there and read them before you print.";
    }
    const counted = [without, warned].some((names) => (
      names.length > MOST_NAMED_UNPRINTED && names.length < saving.done
    ));
    return { beside, after, counted };
  }

  function saveOutcome(saving, status) {
    const tiles = count(saving.done, "tile");
    if (status.state === "finished") {
      // Only the sheet's own name: it is in the folder just named.
      const sheet = typeof status.sheet === "string" ? status.sheet.split(/[\\/]/).pop() : "";
      const files = printFilesSaved(saving, status.print_files);
      let map = "";
      if (sheet) {
        map = files.counted
          ? ` Open ${sheet} there for the map of the wall and the names of those tiles.`
          : ` Open ${sheet} there for the map of the wall.`;
      }
      return {
        words: `Saved ${tiles}${files.beside} into ${saving.folder}.${files.after}${map}`,
        chip: "Saved",
        kind: files.after ? "warning" : "exact",
      };
    }
    // A save that stopped or failed wrote no sheet, so this line is the only
    // place that names a tile left without a print file, or one with a warning.
    const left = saving.done > 0 ? printFilesSaved(saving, status.print_files, true).after : "";
    if (status.state === "stopped") {
      const stand = saving.done === 1 ? "is" : "are";
      return {
        words: `Stopped. ${tiles} ${stand} in ${saving.folder}.${left}`,
        chip: "Stopped",
        kind: "warning",
      };
    }
    const words = typeof status.message === "string" && status.message ? status.message : NOT_SAVED;
    return { words: `${words}${left}`, chip: "Not saved", kind: "error" };
  }

  // The tile being written is finished first, so the answer may still say
  // the save is running. The watch goes on until it says otherwise.
  async function stopSave() {
    const saving = S.saving;
    if (!saving || !saving.id || saving.stopping) return;
    saving.stopping = true;
    render();
    let status = null;
    try {
      status = await answerOf(await send(`/export/${encodeURIComponent(saving.id)}/stop`));
    } catch {
      status = null;
    }
    if (S.saving !== saving) return;
    if (status) {
      saveAnswered(saving, status);
      return;
    }
    saving.stopping = false;
    render();
  }

  // The Mac app's own folder panel, when the page is running inside it.
  const folderPanel = () => window.webkit?.messageHandlers?.claylineChooseFolder || null;

  // The box is narrow and the end of a path says the most, so while nobody is
  // typing in it the folder is shown from its end.
  function restFolder() {
    const box = $("#tessFolder");
    if (document.activeElement !== box) box.scrollLeft = box.scrollWidth;
  }

  function showFolder(path) {
    $("#tessFolder").value = path;
    restFolder();
  }

  function folderChosen(answer) {
    // The panel's answer goes in as it is: a folder's name may end in a space.
    const path = answer && typeof answer.path === "string" ? answer.path : "";
    if (!path.trim()) return false;
    showFolder(path);
    S.note = null;
    render();
    return true;
  }

  // A sentence asked for from the menu, or one about a project file, said
  // under the Save button.
  function explain(words) {
    if (typeof words !== "string" || !words) return false;
    S.note = { words, explains: true };
    render();
    return true;
  }

  // The packaged app picks its panel from the marker the input's own click
  // sets, never from the input's accept list.
  function open() {
    const input = $("#tessFileInput");
    if (!input) return false;
    input.click();
    return true;
  }

  // A plain copy of what the page holds, for tests.
  function state() {
    const plan = S.plan;
    return {
      relief: S.relief ? { ...S.relief } : null,
      flip: S.flip,
      turns: S.turns,
      job: { ...S.job },
      blankHeight: isBlank() ? S.blankHeight : null,
      patternOn: S.patternOn,
      patterned: Boolean(S.pattern),
      plan: plan
        ? {
          ok: plan.ok,
          problems: [...plan.problems],
          facts: plan.facts ? JSON.parse(JSON.stringify(plan.facts)) : null,
          pattern: plan.pattern ? { ...plan.pattern } : null,
        }
        : null,
      selected: S.selected ? { ...S.selected } : null,
      exporting: Boolean(S.saving),
      status: $("#tessResponseState").textContent,
    };
  }

  // The printers, the folder and the starting job come from the server once.
  // Until they do, and if they never do, the markup's own values stand.
  async function start() {
    let answer = null;
    try {
      answer = await answerOf(await fetch(`${API}/defaults`));
    } catch {
      return;
    }
    if (!answer || typeof answer !== "object") return;
    const printers = Array.isArray(answer.profiles)
      ? answer.profiles.filter((printer) => printer && typeof printer.id === "string" && printer.id)
      : [];
    if (printers.length) {
      $("#tessProfile").replaceChildren(...printers.map((printer) => {
        const option = line("option", typeof printer.label === "string" ? printer.label : printer.id);
        option.value = printer.id;
        return option;
      }));
    }
    S.start = jobFrom(answer.job, S.start);
    if (!S.touched) S.job = { ...S.start };
    if (typeof answer.folder === "string" && $("#tessFolder").value === "") showFolder(answer.folder);
    showAll();
    render();
  }

  function wire() {
    const input = $("#tessFileInput");
    // The packaged app picks its panel from this one-shot marker, never from
    // the input's accept list. Set here, every way of clicking the input
    // carries it: the drop zone's label, the empty stage's button, the menu.
    input.addEventListener("click", () => {
      document.body.dataset.claylineFileRequest = "relief";
    });
    input.addEventListener("change", () => {
      const file = input.files && input.files[0];
      // Emptied, so choosing the same file again still counts as a change.
      input.value = "";
      if (file) readRelief(file, false, 0);
    });
    $("#tessEmptyChooseButton").addEventListener("click", () => open());
    ["#tessBlankButton", "#tessEmptyBlankButton"].forEach((selector) => {
      $(selector).addEventListener("click", () => {
        if (!S.reading && !S.saving) newBlank();
      });
    });

    // The wall's own switch for Mesh Mode's Weaves and Images.
    $("#tessPattern").addEventListener("change", () => {
      S.patternOn = $("#tessPattern").checked;
      readPattern();
      if (S.patternOn) openPatternPanels();
      changed(true);
    });
    // Mesh Mode says when its Weaves and Images change. Anything done in the
    // two panels here that it did not speak up about is looked at as well, a
    // moment after it is done.
    let looking = 0;
    const host = $("#tessPatternHost");
    ["input", "change", "click", "pointerup", "keyup"].forEach((name) => {
      // Asked on the way down to the control, before its own handlers answer.
      host.addEventListener(name, () => {
        heardFromMeshMode = false;
      }, true);
      host.addEventListener(name, () => {
        window.clearTimeout(looking);
        looking = window.setTimeout(() => {
          if (!heardFromMeshMode) lookAtPattern(false);
        }, 0);
      });
    });

    const drop = $("#tessDropZone");
    ["dragenter", "dragover"].forEach((name) => drop.addEventListener(name, (event) => {
      event.preventDefault();
      drop.classList.add("is-dragging");
    }));
    ["dragleave", "drop"].forEach((name) => drop.addEventListener(name, (event) => {
      event.preventDefault();
      drop.classList.remove("is-dragging");
    }));
    drop.addEventListener("drop", (event) => {
      const file = event.dataTransfer?.files?.[0];
      if (file) readRelief(file, false, 0);
    });

    // Only a model has another side to face and can be turned on the wall.
    const model = () => Boolean(S.file) && Boolean(S.relief) && S.relief.kind === "mesh" && !S.reading;
    $("#tessFlipButton").addEventListener("click", () => {
      if (model()) face(!S.flip, S.turns);
    });
    $("#tessTurnButton").addEventListener("click", () => {
      if (model()) face(S.flip, (S.turns + 1) % 4);
    });

    // Wired before the boxes' own handlers, so those find the box already
    // marked as typed in, or already let go of.
    [
      ...BOXES.map(([selector]) => selector),
      "#tessWallHeight", "#tessTileWidth", "#tessTileHeight",
      ...FOLLOWING.map((depth) => depth.box),
    ].forEach((selector) => {
      const box = $(selector);
      box.addEventListener("input", () => {
        typingIn = selector;
      });
      box.addEventListener("change", () => {
        if (typingIn === selector) typingIn = "";
      });
      box.addEventListener("blur", () => {
        if (typingIn === selector) typingIn = "";
        // What an answer left alone while the box was typed in is shown now.
        showAll();
      });
    });
    BOXES.forEach(([selector, key]) => {
      $(selector).addEventListener("input", () => settingTyped(selector, key, false));
      $(selector).addEventListener("change", () => settingTyped(selector, key, true));
    });
    $("#tessWallHeight").addEventListener("input", () => heightTyped(false));
    $("#tessWallHeight").addEventListener("change", () => heightTyped(true));
    ["#tessTileWidth", "#tessTileHeight"].forEach((selector) => {
      $(selector).addEventListener("input", () => tileTyped(selector, false));
      $(selector).addEventListener("change", () => tileTyped(selector, true));
    });
    FOLLOWING.forEach((depth) => {
      $(depth.box).addEventListener("input", () => depthTyped(depth, false));
      $(depth.box).addEventListener("change", () => depthTyped(depth, true));
      $(depth.chip).addEventListener("click", (event) => {
        // The chip sits inside the box's label; the click is the chip's alone.
        event.preventDefault();
        followAgain(depth);
      });
    });
    $$('input[name="tessDesign"]').forEach((radio) => radio.addEventListener("change", () => {
      if (!radio.checked) return;
      S.job.design = radio.value;
      showDesign();
      changed(true);
    }));
    $("#tessProfile").addEventListener("change", () => {
      S.job.profile = $("#tessProfile").value;
      changed(true);
    });
    // The relief stays loaded; every setting goes back to where it started.
    $("#tessResetButton").addEventListener("click", () => {
      S.job = { ...S.start };
      showAll();
      changed(true);
    });

    // The file type and the folder say what is saved and where, not what the wall is.
    $$('input[name="tessFileType"]').forEach((radio) => radio.addEventListener("change", () => {
      if (!radio.checked) return;
      S.fileType = radio.value;
      S.note = null;
      render();
    }));
    $("#tessPrintFiles").addEventListener("change", () => {
      S.printFiles = $("#tessPrintFiles").checked;
      S.note = null;
      render();
    });
    $("#tessFolder").addEventListener("input", () => {
      if (!S.note) return;
      S.note = null;
      render();
    });
    $("#tessFolder").addEventListener("blur", restFolder);
    // A window made wider or narrower lays the box out again from its start.
    window.addEventListener("resize", restFolder);
    hide("#tessChooseFolder", !folderPanel());
    $("#tessChooseFolder").addEventListener("click", () => {
      const panel = folderPanel();
      if (panel) panel.postMessage({ current: $("#tessFolder").value });
    });

    const grid = $("#tessWallGrid");
    grid.addEventListener("click", (event) => {
      const tile = tileUnder(event);
      if (tile) pick(tile.row, tile.column);
    });
    grid.addEventListener("pointermove", (event) => hoverOver(tileUnder(event)));
    grid.addEventListener("pointerleave", () => hoverOver(null));
    grid.addEventListener("keydown", stepChoice);

    $("#tessOpenTileButton").addEventListener("click", openTile);
    $("#tessSaveTileButton").addEventListener("click", saveTile);
    $("#tessSaveAllButton").addEventListener("click", () => saveAll());
    $("#tessStopButton").addEventListener("click", stopSave);

    // The length boxes change unit with the page, and so does every line of words.
    units().onChange(() => {
      // Every length box changes unit, the one being typed in too.
      typingIn = "";
      showAll();
      render();
    });
    document.addEventListener("DOMContentLoaded", () => {
      boxesInUnit = true;
      showAll();
    });
  }

  window.claylineTessellations = Object.freeze({
    open,
    saveAll,
    explain,
    explainGcode: () => explain(ABOUT_PRINT_FILES),
    explainProject: () => explain(ABOUT_PROJECTS),
    folderChosen,
    newBlank,
    shown,
    patternChanged,
    state,
  });

  S.job = markupJob();
  S.start = { ...S.job };
  S.fileType = checked("tessFileType") || "obj";
  S.printFiles = $("#tessPrintFiles").checked;
  S.patternOn = $("#tessPattern").checked;
  wire();
  showAll();
  render();
  // The mode buttons call shown; this is for a page that opens on the wall.
  if (document.body.dataset.claylineMode === "tessellations") shown(true);
  start();
})();
