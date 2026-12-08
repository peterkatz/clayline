/* Tessellations: a relief sculpture in, a wall of tiles out.
 *
 * This file owns everything inside the Tessellations workspace. The page's
 * shared controls reach it through window.claylineTessellations and through
 * nothing else; it reaches Mesh Mode through claylineWeaveMode: openWallTile,
 * wallTileRequests, wallPattern, printerSettings, and the Image hooks
 * addPictureImage, fitImageToWall and refitWallImages.
 *
 * A wall can carry Mesh Mode's Weaves and Images. They are one pattern, kept
 * by Mesh Mode: while this workspace is showing, its Pattern and Images
 * panels sit on this rail, and every change to them comes here through
 * patternChanged.
 *
 * The printer is Mesh Mode's too (requested 2026-12-06): its Printer panel
 * sits at the top of this rail while the wall is showing, and the wall is
 * drawn for the coil width and layer height Mesh Mode slices with.
 *
 * The wall shows two ways (requested 2026-12-06): Wall, the flat picture, and
 * 3D, the whole wall in the round. This file asks for the 3D view's heights
 * and decodes them; tess-view3d.js (window.claylineTessView3d) only draws
 * them, and is not needed for anything else here.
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
  // The most tiles a wall may have: the tile maker's own limit.
  const MOST_TILES = 10000;

  // The tile designs, and what each says it is under its buttons. The
  // one-line tile is one coil laid back and forth (requested 2026-12-07).
  const DESIGNS = ["cleat", "ledge", "flat", "line"];
  const HANGERS = ["cleat", "ledge"];
  const LEDGE_HINT = "A square notch along the back hooks over a plain wooden strip with square edges. "
    + "One strip carries a whole row.";
  const FLAT_HINT = "A flat back with nothing on it, ready for a magnet or a hanger. Each tile hangs on its own.";
  // A hanger's hint ends by saying what one rail or strip carries. In steps
  // each tile hangs on one of its own, and changing size smoothly only the
  // tiles standing on an upright edge do (requested 2026-12-07).
  const WHOLE_ROW = / One (rail|strip) carries a whole row\.$/;
  const OWN_RAIL = { cleat: "rail", ledge: "strip" };
  const LINE_HINT = "One coil thick, laid back and forth in one unbroken line. "
    + "It may not stand on its own while it prints.";
  // What the rail's boxes size, named over them (requested 2026-12-06).
  const HANGER_SIZE = { cleat: "Cleat size", ledge: "Ledge size" };
  // What the folded Tile design heading calls each design.
  const DESIGN_NAMES = { cleat: "Cleat", ledge: "Ledge", flat: "Flat", line: "One-line" };
  // The edge a tile prints standing on (requested 2026-12-07). A cleat or a
  // ledge stands on its left or right edge only: on its bottom or top edge
  // the groove along its back would be printed over nothing.
  const EDGES = ["left", "bottom", "right", "top"];
  const HANGER_EDGES = ["left", "right"];
  const HANGER_EDGE_TITLE = "A cleat or ledge tile prints standing on its left or right edge: "
    + "on its bottom or top edge, the groove along its back would be printed over nothing.";
  // The tiles' shapes and kinds of brick (requested 2026-12-07). Leaning
  // bricks print on a long side with a flat back: Left and Right edge and
  // the hangers are greyed for them, each saying why. The one-line tile
  // takes every shape (requested 2026-12-07).
  const SHAPES = ["rectangle", "brick", "triangle", "hexagon", "diamond", "fish_scale"];
  const BRICK_KINDS = ["level", "leaning"];
  const LEANING_EDGES = ["bottom", "top"];
  const LEANING_EDGE_TITLE = "Leaning bricks print standing on a long side: their bottom or top edge.";
  const LEANING_DESIGN_TITLE = "Leaning bricks have flat backs: their slanted ends leave no room for a "
    + "hanger.";
  const leaning = (job) => job.shape === "brick" && job.brick_kind === "leaning";
  // Fish scales (requested 2026-12-07) print standing on a straight side with
  // a flat back for now: Bottom and Top edge and the hangers are greyed for
  // them, each saying why.
  const SCALE_EDGES = ["left", "right"];
  const SCALE_EDGE_TITLE = "Fish scales print standing on a straight side: their left or right edge.";
  const scales = (job) => job.shape === "fish_scale";
  // Triangles (requested 2026-12-07): each prints on its own long side with a
  // flat back, so every edge and the hangers are greyed.
  const triangles = (job) => job.shape === "triangle";
  const TRIANGLE_EDGE_TITLE = "Each triangle prints standing on its long side: one pointing up on "
    + "its bottom edge, one pointing down on its top edge.";
  const TRIANGLE_DESIGN_TITLE = "Triangles have flat backs: their slanted sides leave no room for a "
    + "hanger.";
  // A triangle's sides start at 30° from upright, as the rows are picked.
  const TRIANGLE_SIDE = Math.tan(Math.PI / 6);
  // Hexagons print standing on an upright side and diamonds on a flat
  // (requested 2026-12-07). Hexagons, fish scales and wide diamonds take a
  // cleat or a ledge; tall diamonds keep flat backs.
  const SHAPE_EDGES = {
    hexagon: ["left", "right"],
    diamond: ["bottom", "top"],
    fish_scale: SCALE_EDGES,
  };
  const SHAPE_EDGE_TITLE = {
    hexagon: "Hexagons print standing on an upright side: their left or right edge.",
    diamond: "Diamonds print standing on a flat: their bottom or top edge.",
    fish_scale: SCALE_EDGE_TITLE,
  };
  // Tall diamonds' layers run across the wall, so the hangers are greyed for
  // them with the clay's reason, and where to find one (requested 2026-12-07).
  const SHAPE_DESIGN_TITLE = {
    diamond: "Tall diamonds print in layers that run across the wall, so a groove along the back "
      + "would have no clay under it. Wide diamonds can hang on a rail.",
  };
  // Wide diamonds (requested 2026-12-07) are the tall ones turned a quarter:
  // each stands on the flat at a side, left or right.
  const DIAMOND_KINDS = ["tall", "wide"];
  const WIDE_DIAMOND_EDGES = ["left", "right"];
  const WIDE_DIAMOND_EDGE_TITLE = "Wide diamonds print standing on a flat: their left or right edge.";
  const wideDiamonds = (job) => job.shape === "diamond" && job.diamond_kind === "wide";
  const shapeEdges = (job) => (leaning(job) ? LEANING_EDGES
    : wideDiamonds(job) ? WIDE_DIAMOND_EDGES : SHAPE_EDGES[job.shape] || null);
  const flatOnly = (job) => leaning(job) || Boolean(SHAPE_EDGES[job.shape]);
  // Hexagons, fish scales and wide diamonds take a cleat or a ledge in their
  // upright sides (requested 2026-12-07): for them nothing is greyed.
  const SHAPE_HANGERS = ["hexagon", "fish_scale"];
  const takesHanger = (job) => SHAPE_HANGERS.includes(job.shape) || wideDiamonds(job);
  // Every shape takes the one-line tile (requested 2026-12-07); a hanger only
  // where the tile's layers can hold its groove.
  const designGreyed = (job, design) => HANGERS.includes(design) && (flatOnly(job) || triangles(job))
    && !takesHanger(job);
  // Tile sizes (requested 2026-12-07): all the same; in steps, whole near a
  // point on the wall and split smaller further out; or smoothly, biggest at
  // the point and smaller little by little further out, each tile standing
  // on one of its own edges at its own angle.
  const TILE_SIZES = ["same", "steps", "smooth"];
  // Rectangles and level bricks come in steps; leaning bricks stay one size.
  const GRADED_SHAPES = ["rectangle", "brick"];
  const SMOOTH_SHAPES = ["rectangle"];
  // Bricks an outline cuts stay one size: a cut piece loses the half brick's
  // place in the bond.
  const grades = (job) => GRADED_SHAPES.includes(job.shape)
    && (job.shape !== "brick" || (job.brick_kind === "level" && (job.outline || "rectangle") === "rectangle"));
  // Only a whole rectangle wall is worked out changing size smoothly: tiles
  // an outline cuts stay one size or come in steps.
  const smooths = (job) => SMOOTH_SHAPES.includes(job.shape) && (job.outline || "rectangle") === "rectangle";
  // The Rails list on a wall of tiles in steps, whose tiles each hang on a
  // short rail of their own (requested 2026-12-07).
  const RAIL_PIECES_HINT = "Each tile hangs on a short rail of its own, as long as the tile is wide. "
    + "The sheet says where each one goes.";
  const RAIL_OWN_HINT = "Each tile that hangs has a short rail of its own, as long as the tile is wide, "
    + "measured from the wall's bottom and left edges.";
  // Why In steps or Smoothly is greyed for a shape, and what brings it back.
  const STEPS_BACK = " Choose rectangles or level bricks to use In steps.";
  const SMOOTH_BACK = " Choose rectangles to use Smoothly.";
  const STEPS_CUT = "Bricks cut by an outline stay one size: only rectangles are worked out in steps "
    + "inside an outline. Choose Rectangle under Outline to use In steps with bricks.";
  const SMOOTH_CUT = "Tiles cut by an outline stay one size or come in steps: only a rectangle wall "
    + "is worked out changing size smoothly. Choose Rectangle under Outline to use Smoothly.";
  const SIZES_GREYED = {
    steps: {
      brick: "Leaning bricks stay one size: in steps, only rectangles and level bricks are cut smaller.",
      triangle: "Triangles stay one size: the flats cut at their tips can't be halved, and four smaller "
        + "triangles would leave a sharp one in the middle.",
      hexagon: "Hexagons stay one size: a hexagon can't be split into smaller hexagons.",
      diamond: "Diamonds stay one size: with their points cut flat, a diamond can't be split into smaller "
        + "diamonds of the same shape.",
      fish_scale: "Fish scales stay one size: a small scale's curve never lies along a big scale's.",
    },
    smooth: {
      brick: "Bricks stay one size here: only rectangles are worked out changing size smoothly.",
      triangle: "Triangles' sides already lean most of what the clay holds, so there is little room "
        + "left for them to change size.",
      hexagon: "Hexagons' sides already lean most of what the clay holds, so there is little room "
        + "left for them to change size.",
      diamond: "Diamonds' sides already lean most of what the clay holds, so there is little room "
        + "left for them to change size.",
      fish_scale: "Fish scales' curved sides already lean as far as the clay holds, so they can't "
        + "change size.",
    },
  };
  function sizesGreyedWhy(job, value) {
    if (value === "steps" && job.shape === "brick" && job.brick_kind === "level" && !grades(job)) return STEPS_CUT;
    if (value === "steps" && !grades(job)) return (SIZES_GREYED.steps[job.shape] || "") + STEPS_BACK;
    if (value === "smooth" && !SMOOTH_SHAPES.includes(job.shape)) {
      return (SIZES_GREYED.smooth[job.shape] || "") + SMOOTH_BACK;
    }
    if (value === "smooth" && !smooths(job)) return SMOOTH_CUT;
    return null;
  }
  const STEPS_PLACE = "Click the wall where the biggest tiles go. Tiles further out split into smaller ones.";
  const STEPS_MOVE = "Drag the dot to move the biggest tiles, and the ring to set where the smallest start.";
  const SMOOTH_PLACE = "Click the wall where the biggest tiles go. Tiles get smaller little by little further out.";
  const SMOOTH_MOVE = "Drag the dot to move the biggest tiles, and the ring to set where tiles are small again.";
  // A new point's ring reaches a third of the way across the wall.
  const RING_START = 1 / 3;
  // How far, in screen pixels, a press moves before it is a drag, and how
  // near the dot or the ring it has to start to take hold of them.
  const DRAG_PX = 4;
  const DOT_PX = 10;
  const RING_PX = 8;
  // How far the arrow keys move a chosen dot, fired: Shift moves it further.
  const NUDGE_MM = 5;
  const NUDGE_FAR_MM = 25;
  const inSteps = (job) => job.tile_sizes === "steps" && grades(job);
  const inSmooth = (job) => job.tile_sizes === "smooth" && smooths(job);
  // Whether the wall takes a point and a ring: in steps or smoothly.
  const pointed = (job) => inSteps(job) || inSmooth(job);
  // Whether a plan's wall came in steps, or smoothly: the facts say so only then.
  const plannedInSteps = (facts) => Boolean(facts) && facts.tile_sizes === "steps";
  const plannedSmooth = (facts) => Boolean(facts) && facts.tile_sizes === "smooth";
  const plannedPointed = (facts) => plannedInSteps(facts) || plannedSmooth(facts);
  // The title of a warning that a hanger was left off these tiles.
  const MADE_FLAT = "Made flat";
  const ABOUT_WALL = "About this wall";
  // The titles of what a one-line tile's pattern does to its line (requested 2026-12-07).
  const LINE_LEAN = "Line steps past the lean";
  const LINE_BREAKS = "Line breaks between layers";
  // The title of the line counting the tiles that may sag as they print,
  // shown in red on the wall (requested 2026-12-07).
  const MAY_SAG = "Clay may sag";
  const NO_FLAT_BACK = "This model has no flat back, so Clayline reads the side it faces. "
    + "Use Face the other way if the wall shows the wrong side.";
  // A picture goes on a blank wall as an Image; a 3D model is the relief.
  const PICTURE = /\.(png|jpe?g|tiff?|webp|bmp|heic|heif)$/i;
  const OPENING_PICTURE = "Opening the picture…";
  // The printer, coil width and layer height the tile maker starts from,
  // until Mesh Mode can say what it is set to.
  const PRINTER_START = { profile: "potterbot-xl", coil_mm: 5, layer_mm: 1.5 };
  // The least and most a wall may be, wide or tall: the Width and Height boxes' own.
  const WALL_LEAST = 20;
  const WALL_MOST = 100000;
  const BLANK_SUMMARY = "New blank relief";
  const BLANK_TITLE = "Blank relief";
  const BLANK_FACTS = "A flat face with no sculpture on it. Set its size under Wall, then lay Weaves and Images on it.";
  const PATTERN_ON = "On.";
  const PATTERN_EMPTY = "On. No Weave or Image is set yet: set one below.";
  const PATTERN_CLAY_ONLY = "On. It changes the clay laid on the face, not its shape.";
  const PATTERN_NOT_SAVED = "Weaves and Images are laid as the coil is laid, so they are only in the print files. "
    + "With Print files off, each tile's file is the plain tile.";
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
  const NOT_PLACED = "Clayline couldn't lay that picture on a wall. Try again.";
  const NO_WALL = "Clayline couldn't work out this wall. Change a setting to try again.";
  const NO_TILE = "Clayline couldn't draw this tile. Try again.";
  const NOT_OPENED = "Mesh Mode couldn't open this tile. Try again.";
  const NOT_SAVED = "Clayline couldn't save the tiles. Try again.";
  const SAVE_LOST = "Clayline lost track of this save. The tiles it wrote are in their folder.";
  const NO_SURFACE = "Clayline couldn't draw the wall in 3D. Change a setting to try again.";
  // The heading over the 3D view's own failure: the wall itself may be fine.
  const NO_SURFACE_TITLE = "The 3D view couldn't be drawn";
  // The tile card's hint while 3D shows: tiles are picked on the flat picture.
  const TILE_HINT_3D = "On Wall, click a tile to print it or save its file.";
  // The views of the wall (requested 2026-12-06): the flat picture, the whole
  // wall in the round, and its outline to shape by hand (requested
  // 2026-12-07). The flat picture is where a wall starts.
  const LOOKS = ["wall", "3d", "outline"];
  const LOOK_TABS = { wall: "#tessWallTab", "3d": "#tess3dTab", outline: "#tessOutlineTab" };
  // The wall's outline (requested 2026-12-07, docs/plan-wall-outlines.md):
  // the rectangle, an oval that fills it, the sculpture's own outline, or a
  // line of points shaped in the Outline view. The tiles are laid over the
  // wall as always and cut by it.
  const OUTLINES = ["rectangle", "oval", "relief", "drawn"];
  const OUTLINE_HINTS = {
    oval: "The tiles the oval cuts print as part tiles, each standing on a straight side.",
    relief: "The tiles the sculpture's outline cuts print as part tiles, each standing on a straight side.",
    drawn: "Shape the line in the Outline view, beside Wall and 3D.",
  };
  // What the title over the wall calls a wall cut by each outline.
  const OUTLINE_TITLES = { oval: "an oval", relief: "the sculpture's outline", drawn: "a drawn outline" };
  // Why Follow the relief cannot be chosen, said on it.
  const RELIEF_OUTLINE_NONE = "Follow the relief takes the outline of a 3D model whose back is not a "
    + "rectangle. Load one to choose it.";
  const RELIEF_OUTLINE_BLANK = "A blank wall has no sculpture whose outline it could follow. Load a "
    + "3D model whose back is not a rectangle to choose it.";
  const RELIEF_OUTLINE_BOX = "This model's back fills its whole rectangle, so its outline is the "
    + "Rectangle's. A model whose back is another shape can follow it.";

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
    tileHint: $("#tessTileHint").textContent,
    errorTitle: $("#tessErrorTitle").textContent,
    patternOff: $("#tessPatternHint").textContent,
    madeFlat: $("#tessDesignMadeFlat").textContent,
    railHint: $("#tessRailHint").textContent,
  };

  // Mesh Mode's panels that this rail borrows while the wall is showing, and
  // where each sits on it: the Printer first of all, the Pattern and Images
  // under the wall's own switch.
  const LENT_PANELS = [
    ['section[data-weave-section="printer"]', "#tessPrinterHost"],
    ['section[data-weave-section="pattern"]', "#tessPatternHost"],
    ['section[data-weave-section="images"]', "#tessPatternHost"],
  ];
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
    [() => $("#weaveWaveRotateField"), "title",
      "Turns the whole weave on the wall about its middle, by this many degrees: at 0 its ridges run level, at 90 they run straight up the wall. The waves keep their spacing across the ridges and run on from tile to tile. Twist is different: it steps each layer's wave a little further, which tilts the ridges but packs them closer together."],
    [() => $("#weaveWavelengthField"), "title",
      "Crest-to-crest spacing across the ridges, in millimetres: straight up the wall while Rotate is 0. A wall keeps it exactly, with no rounding to a whole count."],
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
    ["#tessLean", "lean_coils"],
    ["#tessBracketLength", "bracket_mm"],
    ["#tessBrickLean", "brick_angle_deg"],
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
    {
      box: "#tessPointFlat",
      chip: "#tessPointFlatFollow",
      key: "point_flat_mm",
      fact: (facts) => facts.point_flat_fired,
      own: "Your own width. Click to go back to the narrowest flat that prints, or that holds the groove.",
    },
    {
      box: "#tessSizes",
      chip: "#tessSizesFollow",
      key: "sizes",
      fact: (facts) => facts.sizes_most,
      own: "Your own number of sizes. Click to go back to the most that print.",
    },
    {
      box: "#tessSmallest",
      chip: "#tessSmallestFollow",
      key: "smallest_mm",
      fact: (facts) => facts.smallest_fired,
      own: "Your own width. Click to go back to half as wide as the biggest tiles.",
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
    // Whether the point's dot is chosen, so the arrow keys move it.
    dotChosen: false,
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
    patternLimits: { supports: false },
    reading: false,
    // Why the last file could not be read.
    refusal: "",
    // The newest plan, with the relief and job it answers.
    plan: null,
    // A newer plan is on its way, so the wall on screen is out of date.
    working: false,
    followed: { relief_depth_mm: null, body_depth_mm: null, point_flat_mm: null, sizes: null },
    selected: null,
    hover: null,
    tileBusy: false,
    tileNote: "",
    saving: null,
    // How the last save ended, or an explanation asked for from the menu.
    // It stands under the Save button until something changes.
    note: null,
    // Whether this workspace is on screen, and which view of the wall is chosen.
    showing: false,
    look: "wall",
    // What the 3D view was told last: its grid, the wall's problems, or a
    // sentence when it could not be asked. The grid it drew last stays on
    // screen while a newer one is on its way.
    surface: null,
    grid: null,
    // A newer 3D view is on its way.
    surfaceWorking: false,
    // The clay and printing time a save's print files added up, with the plan
    // they answer, so the line above Save into says the exact figures while
    // that wall stays on screen (requested 2026-12-07).
    exact: null,
    // The wall's size, fired, that a drawn outline's points were placed on,
    // the point picked in the Outline view, and what the last thing done
    // there has to say, such as an SVG with no closed shape in it
    // (requested 2026-12-07).
    outlineFor: null,
    outlinePicked: null,
    outlineNote: "",
  };

  // A late answer finds a newer turn and is dropped.
  let readTurn = 0;
  let readAbort = null;
  let planTurn = 0;
  let planTimer = 0;
  let planAbort = null;
  let planAsked = "";
  let saveTimer = 0;
  // The 3D view is asked on its own turn, so the wall's plan and it never
  // stand in for each other.
  let surfaceTurn = 0;
  let surfaceTimer = 0;
  let surfaceAbort = null;
  let surfaceAsked = "";
  // A number for each grid the 3D view has been handed, to tell them apart.
  let gridCount = 0;
  // The 3D view while it is open (tess-view3d.js), the grid it shows, and
  // whether this page could not open one since 3D was chosen.
  let viewer = null;
  let viewerShows = null;
  // The tiles the 3D view was told to tint red, as a key.
  let viewerTinted = "";
  let viewerRefused = false;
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
  // How far a Weave or an Image may move a wall's face, printed. Mesh Mode's
  // own Amplitude sliders stop at 15 mm, made for a pot's wall. On the wall
  // each slider's far end fills the tile: the deepest parts reach the back's
  // walls and hanger at the Tile depth typed, or with Tile depth following,
  // the tile is as deep as the printer's bed allows (requested 2026-12-07).
  // The plan works the far ends out; until one has, the bed, or a metre.
  let bedDeep = 1000;
  let amplitudeMost = null;
  function showDepthMost() {
    if (!lentFrom.size) return;
    const chosen = window.claylineWeaveMode?.wallSelection?.() || { weaves: 0, images: 0 };
    const held = window.claylineWeaveMode?.wallPattern?.()?.pattern;
    DEPTH_SLIDERS.forEach(([selector, depths, kind]) => {
      const slider = $(selector);
      if (!slider) return;
      const most = amplitudeMost && amplitudeMost[kind] ? amplitudeMost[kind][chosen[kind]] : null;
      // Never short of a setting already made, or the browser would cut it.
      const stored = held ? depths(held).filter(Number.isFinite) : [];
      const far = Math.max(Number.isFinite(most) ? most : bedDeep, Number(slider.value) || 0, ...stored);
      if (slider.max !== String(far)) slider.max = String(far);
    });
  }
  // Each Amplitude slider, the settings it shows in the shared pattern, and
  // which list of far ends the plan gives it.
  const DEPTH_SLIDERS = [
    ["#weaveAmplitude", (pattern) => [pattern.settings, ...(pattern.extra_weaves || []).map((w) => w && w.settings)]
      .map((settings) => Number(settings && settings.amplitude)), "weaves"],
    ['[data-image-key="amplitude"]', (pattern) => (pattern.images || []).map((image) => Number(image && image.amplitude)), "images"],
  ];
  // Whether Mesh Mode spoke up about the last thing done in a lent panel.
  let heardFromMeshMode = false;
  // The printer as the wall last looked at it, to tell when it has changed.
  let printerSeen = "";
  // A picture is on its way into Mesh Mode's Images for a new wall.
  let placingPicture = false;
  // The wall is moving the Images fitted to it: what Mesh Mode says about
  // them meanwhile is taken in by whatever moved them.
  let sizingImages = false;
  // The printed size the fitted Images were last told of.
  let fittedSize = "";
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

  // The wall's own settings. The printer, coil width and layer height are not
  // among them: they are Mesh Mode's, read from it each time (see printer()),
  // so neither Reset nor the server's starting job can change them.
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
      lean_coils: held("#tessLean", 0.4),
      rail_thickness_mm: held("#tessRailThickness", 19),
      rail_height_mm: held("#tessRailHeight", 38),
      rail_clearance_mm: held("#tessRailClearance", 2),
      // Which edge the tile prints standing on, and a one-line tile's
      // brackets, fired like every length typed (requested 2026-12-07).
      stand_on: checked("tessStandOn") || "left",
      brackets: $("#tessBrackets").checked,
      bracket_mm: held("#tessBracketLength", 30),
      // The tiles' shape, the kind of brick and a leaning brick's lean in
      // degrees, left to start at 30 (requested 2026-12-07).
      shape: checked("tessShape") || "rectangle",
      brick_kind: checked("tessBrickKind") || "level",
      brick_angle_deg: held("#tessBrickLean", 30),
      // The flat a triangle's tips or a diamond's points are cut to, left
      // to start at the least that prints.
      point_flat_mm: null,
      diamond_kind: checked("tessDiamondKind") || "tall",
      // Tile sizes, the point and ring placed on the wall (across, up, and
      // the ring's reach, each a share of the wall), and how many sizes,
      // left to the most that print (requested 2026-12-07).
      tile_sizes: checked("tessTileSizes") || "same",
      grow_point: null,
      sizes: null,
      // The wall's outline, and a drawn one's points, fired millimetres
      // across and up from the wall's bottom left, with whether the line
      // through them is smoothly curved (requested 2026-12-07).
      outline: checked("tessOutline") || "rectangle",
      outline_points: null,
      outline_smooth: false,
      // The smallest tile when they change size smoothly, fired, left to
      // follow half the biggest.
      smallest_mm: null,
    };
  }

  // Mesh Mode's printer, coil width and layer height, as its next slice
  // would ask for them. What it cannot say stays at the tile maker's own.
  function printer() {
    let held = null;
    try {
      held = window.claylineWeaveMode?.printerSettings?.() || null;
    } catch {
      held = null;
    }
    const settings = { ...PRINTER_START };
    if (!held || typeof held !== "object") return settings;
    if (typeof held.profile === "string" && held.profile) settings.profile = held.profile;
    // Mesh Mode's boxes hold inches when inches are chosen; read back they can
    // be 4.99999999999999 for a 5 mm coil, which is still the same printer.
    ["coil_mm", "layer_mm"].forEach((key) => {
      const value = Number(held[key]);
      if (Number.isFinite(value) && value > 0) settings[key] = Number(value.toPrecision(12));
    });
    return settings;
  }

  // The wall's settings as a plan is asked for them. A wall of the
  // rectangle's outline is asked for exactly as it was before outlines came,
  // with no outline in it at all, and only a drawn outline sends its points
  // (requested 2026-12-07).
  function sentJob() {
    const job = { ...S.job };
    if (job.outline === "rectangle") {
      delete job.outline;
      delete job.outline_points;
      delete job.outline_smooth;
    } else if (job.outline !== "drawn") {
      delete job.outline_points;
      delete job.outline_smooth;
    } else {
      job.outline_points = (job.outline_points || []).map(([x, y]) => [x, y]);
      job.outline_smooth = Boolean(job.outline_smooth);
    }
    return job;
  }

  // The whole job a plan is asked for: the wall's settings and Mesh Mode's printer.
  const fullJob = () => ({ ...sentJob(), ...printer() });

  // The job the server starts a wall from, laid over the one already here so
  // a key it leaves out, or sends as something else, keeps its number.
  function jobFrom(sent, base) {
    const job = { ...base };
    if (!sent || typeof sent !== "object") return job;
    Object.keys(job).forEach((key) => {
      const value = sent[key];
      if (key === "design") {
        if (DESIGNS.includes(value)) job.design = value;
      } else if (key === "stand_on") {
        if (EDGES.includes(value)) job.stand_on = value;
      } else if (key === "brackets") {
        if (typeof value === "boolean") job.brackets = value;
      } else if (key === "shape") {
        if (SHAPES.includes(value)) job.shape = value;
      } else if (key === "brick_kind") {
        if (BRICK_KINDS.includes(value)) job.brick_kind = value;
      } else if (key === "diamond_kind") {
        if (DIAMOND_KINDS.includes(value)) job.diamond_kind = value;
      } else if (key === "tile_sizes") {
        if (TILE_SIZES.includes(value)) job.tile_sizes = value;
      } else if (key === "grow_point") {
        if (value === null) job.grow_point = null;
        else if (Array.isArray(value) && value.length === 3 && value.every(Number.isFinite)) job.grow_point = [...value];

      } else if (key === "outline") {
        if (OUTLINES.includes(value)) job.outline = value;
      } else if (key === "outline_points") {
        if (value === null) job.outline_points = null;
        else if (Array.isArray(value) && value.every(isPoint)) job.outline_points = value.map(([x, y]) => [x, y]);
      } else if (key === "outline_smooth") {
        if (typeof value === "boolean") job.outline_smooth = value;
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

  // The whole number of rows that leaves the tiles nearest to square, or for
  // hexagons and diamonds nearest to the shape they start as.
  function squareRows() {
    if (scales(S.job)) return scaleRows();
    if (wideDiamonds(S.job)) return wideDiamondRows();
    if (SHAPE_EDGES[S.job.shape]) return shapeRows();
    const { wall_width_mm: width, columns, joint_mm: gap } = S.job;
    const height = wallHeight();
    if (height === null || !(width > 0 && height > 0 && columns >= 1)) return null;
    if (triangles(S.job)) return triangleRows(width, height, columns, gap);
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

  // The whole number of rows that leaves a triangle's sides nearest 30° from
  // upright, from the tile maker's spacing: Across tiles one way and one fewer
  // the other, each joint as wide straight across as the gap.
  function triangleRows(width, height, columns, gap) {
    if (!(columns >= 2)) return null;
    const flat = triangleFlat();
    const t = TRIANGLE_SIDE;
    const cellFlat = flat - gap * t + gap * Math.hypot(1, t);
    const tall = (width + gap - (2 * columns - 1) * cellFlat) / (2 * columns * t) - gap;
    if (!(tall > 0)) return 1;
    const guess = (height + gap) / (tall + gap);
    const fewer = Math.max(1, Math.floor(guess));
    const off = (rows) => {
      const each = (height + gap) / rows - gap;
      return each > 0 ? Math.abs(Math.log(each / tall)) : Infinity;
    };
    return off(fewer + 1) < off(fewer) ? fewer + 1 : fewer;
  }

  // A triangle's flat at its points, fired, as the tile maker starts it: four coils.
  function triangleFlat() {
    const shrink = 1 - (Number(S.job.shrinkage_percent) || 0) / 100;
    return S.job.point_flat_mm ?? (4 * printer().coil_mm * shrink);
  }

  // A whole triangle's long side on a wall this wide, with tiles this tall,
  // from the tile maker's spacing; null when the flats leave no room.
  function triangleWidth(width, tall, columns, gap) {
    const flat = triangleFlat();
    if (!(columns >= 2 && tall > 0 && width > 0)) return null;
    const over = (t) => (2 * columns - 1) * (flat - gap * t + gap * Math.hypot(1, t))
      + 2 * columns * (tall + gap) * t - (width + gap);
    if (over(0) > 0) return null;
    let low = 0;
    let high = 1;
    while (over(high) < 0 && high < 1e6) high *= 2;
    for (let step = 0; step < 100; step += 1) {
      const middle = (low + high) / 2;
      if (over(middle) < 0) low = middle;
      else high = middle;
    }
    return flat + tall * (low + high);
  }

  // The wall's width that gives triangles this long side; a loaded relief's
  // height, and so its tiles' height, follows the width.
  function triangleWall(long, aspect) {
    const { columns, joint_mm: gap } = S.job;
    const flat = triangleFlat();
    let width = columns * long + (columns - 1) * flat;
    for (let step = 0; step < 30; step += 1) {
      const tall = tileSpan(isBlank() ? S.blankHeight : width * aspect, S.job.rows);
      const t = (long - flat) / (2 * tall);
      const across = gap * Math.hypot(1, t);
      width = columns * (long + gap * t + across) + (columns - 1) * (flat - gap * t + across) - gap;
    }
    return width;
  }

  // Hexagons start regular, 1.15 times as tall as wide; diamonds start 1.4
  // times as tall as wide (docs/plan-shaped-tiles.md). Near enough to choose
  // the rows by: the tile maker works the true sizes out.
  function shapeRows() {
    const { wall_width_mm: width, columns, joint_mm: gap } = S.job;
    const height = wallHeight();
    if (height === null || !(width > 0 && height > 0 && columns >= 1)) return null;
    const hexagon = S.job.shape === "hexagon";
    const flat = triangleFlat();
    const wide = hexagon
      ? (width + gap) / columns - gap
      : (width - (columns - 1) * (flat + 1.5 * gap)) / columns;
    if (!(wide > 0)) return null;
    const goal = hexagon ? 1.155 : 1.4;
    const tall = (rows) => (hexagon
      ? (height - (rows - 1) * 0.87 * gap) / (0.5 + 0.75 * (rows - 1))
      : (2 * height) / (rows - 1) - gap);
    let best = null;
    let off = Infinity;
    for (let rows = hexagon ? 1 : 2; rows <= 200; rows += 1) {
      const span = tall(rows);
      if (!(span > 0)) break;
      const here = Math.abs(Math.log(span / wide / goal));
      if (here < off) {
        off = here;
        best = rows;
      }
    }
    return best;
  }

  // Wide diamonds start 1.4 times as wide as tall (requested 2026-12-07). Their
  // rows nest as hexagons' do: the wall is one tile and a climb per row more
  // tall, each climb half the tile and its flat and about 0.87 of the gap.
  function wideDiamondRows() {
    const { wall_width_mm: width, columns, joint_mm: gap } = S.job;
    const height = wallHeight();
    if (height === null || !(width > 0 && height > 0 && columns >= 1)) return null;
    const flat = triangleFlat();
    const wide = (width + gap) / columns - gap;
    if (!(wide > 0)) return null;
    let best = null;
    let off = Infinity;
    for (let rows = 1; rows <= 200; rows += 1) {
      const span = (height - (rows - 1) * (flat / 2 + 0.87 * gap)) / (1 + (rows - 1) / 2);
      if (!(span > flat)) break;
      const here = Math.abs(Math.log(wide / span / 1.4));
      if (here < off) {
        off = here;
        best = rows;
      }
    }
    return best;
  }

  // The rows that leave fish scales nearest to three quarters as tall as they
  // are wide, the shape they start at (requested 2026-12-07). Their round's
  // ends slant as far as a layer may step with no warning, and each row
  // nests into the one below by the round's depth.
  function scaleRows() {
    const { wall_width_mm: width, columns, joint_mm: gap, lean_coils: lean } = S.job;
    const height = wallHeight();
    if (height === null || !(width > 0 && height > 0 && columns >= 1 && lean > 0)) return null;
    const { coil_mm: coil, layer_mm: layer } = printer();
    const round = Math.atan((0.75 * 0.8 * lean * coil) / layer);
    const half = (width + gap) / (2 * columns);
    const dip = half * Math.tan(round / 2);
    const wide = 2 * half - gap;
    let best = null;
    let off = Infinity;
    for (let rows = 1; rows <= 200; rows += 1) {
      const side = (height + gap - (rows - 1) * dip) / rows;
      if (!(side > 0)) break;
      const miss = Math.abs(Math.log((side + 2 * dip - gap) / wide / 0.75));
      if (miss < off) {
        off = miss;
        best = rows;
      }
    }
    return best;
  }

  // Hexagons, diamonds and fish scales have no simple rule from the wall to
  // one tile: their Tile width and height show the whole tile the newest plan
  // made, and a size typed there scales that plan's wall.
  const sizedByPlan = (job) => Boolean(SHAPE_EDGES[job.shape]);
  function planWall() {
    const facts = S.plan && S.plan.ok && S.plan.facts;
    if (!facts || facts.shape !== S.job.shape) return null;
    // A plan of the other kind of diamond sizes nothing here.
    if (S.job.shape === "diamond" && (facts.diamond_kind || "tall") !== S.job.diamond_kind) return null;
    if (!Array.isArray(facts.tile_fired) || !Array.isArray(facts.wall_fired)) return null;
    return { tile: facts.tile_fired, wall: facts.wall_fired };
  }

  function showSizes(skip = "") {
    const made = sizedByPlan(S.job) ? planWall() : null;
    const sizes = [
      ["#tessWallHeight", wallHeight()],
      ["#tessTileWidth", sizedByPlan(S.job) ? (made ? made.tile[0] : null)
        : triangles(S.job)
          ? triangleWidth(S.job.wall_width_mm, tileSpan(wallHeight(), S.job.rows), S.job.columns, S.job.joint_mm)
          : tileSpan(S.job.wall_width_mm, S.job.columns)],
      ["#tessTileHeight", sizedByPlan(S.job) ? (made ? made.tile[1] : null)
        : tileSpan(wallHeight(), S.job.rows)],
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

  // Whether the newest plan leaves off the hanger chosen, because it does not
  // fit these tiles: they are made flat, and the button keeps the choice.
  // Said only of a wall that is ready: its warning is then in the list the
  // note points to. A wall with problems lists those instead.
  function madeFlat() {
    const facts = S.plan && S.plan.ok && S.plan.facts;
    return Boolean(facts) && HANGERS.includes(S.job.design) && facts.design_asked === S.job.design
      && facts.design !== S.job.design;
  }

  // A least size as the line under the rail names it: rounded up to the half
  // millimetre, or the hundredth of an inch, so the size named is enough.
  function atLeast(mm) {
    const inches = inInches();
    const steps = inches ? 100 : 2;
    const number = Math.ceil(units().fromMm(mm) * steps - 1e-6) / steps;
    const words = number.toLocaleString("en-US", {
      minimumFractionDigits: inches ? 2 : 0,
      maximumFractionDigits: inches ? 2 : 1,
    });
    return `${words} ${units().label()}`;
  }

  // What the cleat or ledge chosen needs from the tiles, from the newest plan's
  // own numbers. Said only once a plan for that design has answered, and also
  // when its tiles were made flat, so the line says what would keep the hanger.
  // A cleat on a rail thinner than its sloped hook can sit on keeps its hook,
  // with a flat top resting on the rail's top edge (requested 2026-12-07: no
  // rail is too thin for a cleat), and the line says so first.
  function hangerNeeds() {
    const design = S.job.design;
    const facts = S.plan && S.plan.facts;
    const needs = facts && facts.hanger_needs;
    if (!HANGERS.includes(design) || !needs || facts.design_asked !== design) return "";
    const thinnest = Number(needs.rail_thickness);
    const rail = Number(S.plan.request.job.rail_thickness_mm);
    const flat = thinnest > 0 && Number.isFinite(rail) && rail < thinnest - 1e-9
      ? "On a rail this thin the hook rests flat on the rail's top edge. "
      : "";
    return flat + hangerSizes(design, needs);
  }

  function hangerSizes(design, needs) {
    const tall = Number(needs.tile_height_fired);
    const deep = Number(needs.tile_depth_fired);
    if (!(tall > 0 && deep > 0)) return "";
    // A wide diamond's groove runs along the flat at its side, so the line
    // names how long that flat must be (requested 2026-12-07).
    const flatNeed = Number(needs.point_flat_fired);
    if (flatNeed > 0) {
      return `This ${design} needs a flat at the points at least ${atLeast(flatNeed)} long `
        + `and tiles at least ${atLeast(deep)} deep.`;
    }
    return `This ${design} needs tiles at least ${atLeast(tall)} tall and ${atLeast(deep)} deep.`;
  }

  // A size in the folded Tile design heading, with as many places as the
  // needs line gives: one at most in millimetres, two in inches. Not rounded
  // up: it is the size typed, not a least size.
  function headingSize(mm) {
    const inches = inInches();
    return units().fromMm(mm).toLocaleString("en-US", {
      minimumFractionDigits: inches ? 2 : 0,
      maximumFractionDigits: inches ? 2 : 1,
    });
  }

  // What the folded Tile design heading repeats: the design, what sizes it,
  // whether its tiles were made flat, and the edge it prints standing on when
  // that is not the usual left one. Kept in a line studio-controls.js reads.
  function designSummary() {
    const job = S.job;
    const parts = [DESIGN_NAMES[job.design] || ""];
    const label = units().label();
    if (HANGERS.includes(job.design)) {
      const rail = [job.rail_thickness_mm, job.rail_height_mm];
      if (rail.every(Number.isFinite)) parts.push(`rail ${rail.map(headingSize).join(" × ")} ${label}`);
      if (madeFlat()) parts.push("made flat");
    } else if (job.design === "line") {
      if (!job.brackets) parts.push("no brackets");
      else if (Number.isFinite(job.bracket_mm)) parts.push(`brackets ${headingSize(job.bracket_mm)} ${label}`);
    }
    // Each triangle prints on its own long side; the edge chosen is not theirs.
    if (triangles(job)) parts.push("each on its long side");
    else if (EDGES.includes(job.stand_on) && job.stand_on !== "left") parts.push(`${job.stand_on} edge`);
    return parts.filter(Boolean).join(" · ");
  }

  // The cleat and ledge tiles hang on a rail, and only their hooks fire too
  // small when the clay's shrinkage is left at 0. The flat tile has neither.
  // The rail's boxes stand under a heading that names what they size, with a
  // line under them that says what that hanger needs from the tiles.
  //
  // A one-line tile has no hanger and no body to be deep, so neither the
  // rail's boxes nor Tile depth are shown for it: its brackets are, with
  // their length while they are on (requested 2026-12-07).
  function showDesign() {
    const design = S.job.design;
    const hanger = HANGERS.includes(design);
    const line = design === "line";
    const flat = madeFlat();
    hide("#tessHangerSize", !hanger);
    // The drawing shows a cleat's 45° rail or a ledge's square strip.
    const sizeBox = $("#tessHangerSize");
    if (sizeBox && hanger && sizeBox.dataset.hanger !== design) sizeBox.dataset.hanger = design;
    if (hanger) say("#tessHangerHeading", HANGER_SIZE[design]);
    const needs = hangerNeeds();
    say("#tessHangerNeeds", needs);
    hide("#tessHangerNeeds", !needs);
    hide("#tessRailFields", !hanger);
    hide("#tessRailClearanceField", !hanger);
    hide("#tessBracketsGroup", !line);
    hide("#tessBracketLengthField", !(line && S.job.brackets));
    hide("#tessBodyDepthField", line);
    let hint = FLAT_HINT;
    if (design === "cleat") hint = MARKUP.cleatHint;
    else if (design === "ledge") hint = LEDGE_HINT;
    else if (line) hint = LINE_HINT;
    if (hanger && S.job.grow_point && pointed(S.job) && WHOLE_ROW.test(hint)) {
      const wood = OWN_RAIL[design];
      hint = hint.replace(WHOLE_ROW, inSmooth(S.job)
        ? ` Only tiles standing on an upright edge hang, each on a short ${wood} of its own.`
        : ` Each tile hangs on a short ${wood} of its own.`);
    }
    say("#tessDesignHint", hint);
    // Why the hanger is off, said right under the choice (requested 2026-12-07),
    // and on a wall of tiles in steps why its smaller tiles are flat.
    const said = (S.plan && Array.isArray(S.plan.warnings) ? S.plan.warnings : [])
      .find((warning) => hanger && warning.includes(design) && warning.includes(" flat for now")) || "";
    if (flat) say("#tessDesignMadeFlat", said || MARKUP.madeFlat);
    else if (said) say("#tessDesignMadeFlat", said);
    hide("#tessDesignMadeFlat", !(flat || said));
    hide("#tessShrinkageCaution", !(hanger && !flat && S.job.shrinkage_percent === 0));
    showEdges(hanger);
    showShape();
    say("#tessDesignSummary", designSummary());
  }

  // The tiles' shape: the kinds of brick under Bricks, the lean under Leaning,
  // and for leaning bricks the hangers greyed.
  function showShape() {
    const job = S.job;
    $$('input[name="tessShape"]').forEach((radio) => {
      const chosen = radio.value === job.shape;
      if (radio.checked !== chosen) radio.checked = chosen;
    });
    $$('input[name="tessBrickKind"]').forEach((radio) => {
      const chosen = radio.value === job.brick_kind;
      if (radio.checked !== chosen) radio.checked = chosen;
    });
    $$('input[name="tessDiamondKind"]').forEach((radio) => {
      const chosen = radio.value === job.diamond_kind;
      if (radio.checked !== chosen) radio.checked = chosen;
    });
    hide("#tessDiamondsGroup", job.shape !== "diamond");
    hide("#tessBricksGroup", job.shape !== "brick");
    hide("#tessBrickLeanField", !leaning(job));
    hide("#tessPointFlatGroup", !(triangles(job) || job.shape === "diamond"));
    showTileSizes();
    $$('input[name="tessDesign"]').forEach((radio) => {
      const greyed = designGreyed(job, radio.value);
      if (radio.disabled !== greyed) radio.disabled = greyed;
      const label = radio.closest("label");
      if (!label) return;
      // Each choice keeps its own tooltip, or none, while it can be chosen:
      // read once, before any greyed one is put over it, so a reason a choice
      // was greyed never stays once it is not (Tall then Wide diamonds).
      if (label.dataset.title === undefined) label.dataset.title = label.getAttribute("title") || "";
      const why = triangles(job) ? TRIANGLE_DESIGN_TITLE
        : leaning(job) ? LEANING_DESIGN_TITLE : SHAPE_DESIGN_TITLE[job.shape];
      const title = greyed ? why : (label.dataset.title || null);
      if (title === null) {
        if (label.getAttribute("title") !== null) label.removeAttribute("title");
      } else if (label.getAttribute("title") !== title) {
        label.setAttribute("title", title);
      }
    });
  }

  // Tile sizes: In steps and Smoothly only for a shape that takes them, the
  // point's and ring's boxes, the Sizes or Smallest tile box, and the line
  // that says what to do on the wall while one of them is chosen.
  function showTileSizes() {
    const job = S.job;
    const asked = pointed(job) ? job.tile_sizes : "same";
    $$('input[name="tessTileSizes"]').forEach((radio) => {
      const chosen = radio.value === asked;
      if (radio.checked !== chosen) radio.checked = chosen;
      const why = sizesGreyedWhy(job, radio.value);
      const greyed = why !== null;
      if (radio.disabled !== greyed) radio.disabled = greyed;
      const label = radio.closest("label");
      if (!label) return;
      if (greyed && label.getAttribute("title") !== why) label.setAttribute("title", why);
      else if (!greyed && label.getAttribute("title") !== null) label.removeAttribute("title");
    });
    const steps = inSteps(job);
    const smooth = inSmooth(job);
    hide("#tessStepsGroup", !(steps || smooth));
    hide("#tessSizesField", !steps);
    hide("#tessSmallestField", !smooth);
    if (smooth) say("#tessStepsHint", job.grow_point ? SMOOTH_MOVE : SMOOTH_PLACE);
    else say("#tessStepsHint", job.grow_point ? STEPS_MOVE : STEPS_PLACE);
    showPointBoxes();
  }

  // The four edges, with the bottom and top greyed for a cleat or a ledge.
  // Each greyed one says why in its own tooltip, over the control's.
  function showEdges(hanger) {
    const leans = leaning(S.job);
    const allowed = shapeEdges(S.job);
    $$('input[name="tessStandOn"]').forEach((radio) => {
      const greyed = triangles(S.job)
        || (allowed ? !allowed.includes(radio.value) : hanger && !HANGER_EDGES.includes(radio.value));
      if (radio.disabled !== greyed) radio.disabled = greyed;
      const chosen = radio.value === S.job.stand_on;
      if (radio.checked !== chosen) radio.checked = chosen;
      const label = radio.closest("label");
      if (!label) return;
      const why = triangles(S.job) ? TRIANGLE_EDGE_TITLE
        : leans ? LEANING_EDGE_TITLE : wideDiamonds(S.job) ? WIDE_DIAMOND_EDGE_TITLE
          : SHAPE_EDGE_TITLE[S.job.shape] || HANGER_EDGE_TITLE;
      if (greyed && label.getAttribute("title") !== why) label.setAttribute("title", why);
      else if (!greyed && label.getAttribute("title") !== null) label.removeAttribute("title");
    });
  }

  // The model's own outline, as shares of the wall across and up, when it
  // has one that is not its rectangle (requested 2026-12-07).
  const footprintOf = () => {
    const relief = S.relief;
    if (!relief || relief.blank || relief.kind !== "mesh") return null;
    const shares = relief.footprint;
    return Array.isArray(shares) && shares.length >= 3 && shares.every(isPoint) ? shares : null;
  };

  // The outline choice under Wall, Follow the relief greyed with the reason
  // while there is no outline of the sculpture's own to follow, and the one
  // line that says what the chosen outline does.
  function showOutline() {
    const job = S.job;
    const follows = Boolean(footprintOf());
    let why = RELIEF_OUTLINE_NONE;
    if (isBlank()) why = RELIEF_OUTLINE_BLANK;
    else if (S.relief && S.relief.kind === "mesh") why = RELIEF_OUTLINE_BOX;
    $$('input[name="tessOutline"]').forEach((radio) => {
      const chosen = radio.value === job.outline;
      if (radio.checked !== chosen) radio.checked = chosen;
      const greyed = radio.value === "relief" && !follows;
      if (radio.disabled !== greyed) radio.disabled = greyed;
      const label = radio.closest("label");
      if (!label) return;
      if (greyed && label.getAttribute("title") !== why) label.setAttribute("title", why);
      else if (!greyed && label.getAttribute("title") !== null) label.removeAttribute("title");
    });
    const hint = OUTLINE_HINTS[job.outline] || "";
    say("#tessOutlineHint", hint);
    hide("#tessOutlineHint", !hint);
  }

  function showAll() {
    BOXES.forEach(([selector, key]) => {
      if (!beingTyped(selector)) show(selector, S.job[key]);
    });
    showSizes();
    showFollowing();
    showOutline();
    showPointBoxes();
    $$('input[name="tessDesign"]').forEach((radio) => {
      radio.checked = radio.value === S.job.design;
    });
    const brackets = $("#tessBrackets");
    if (brackets.checked !== Boolean(S.job.brackets)) brackets.checked = Boolean(S.job.brackets);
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
    const wall = wallSize();
    S.job[key] = number;
    if (key === "wall_width_mm") keepRingReachable(wall);
    showSizes();
    showDesign();
    changed(leaving);
  }

  // Width and Height keep a loaded relief's proportions: only the width is
  // kept, and a typed height sets it. A blank relief takes any height.
  function heightTyped(leaving) {
    const height = typed("#tessWallHeight");
    const wall = wallSize();
    if (isBlank()) {
      if (height === null) {
        if (leaving) showSizes();
        return;
      }
      S.blankHeight = height;
      keepRingReachable(wall);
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
    keepRingReachable(wall);
    show("#tessWallWidth", S.job.wall_width_mm);
    showSizes("#tessWallHeight");
    changed(leaving);
  }

  // A typed tile size keeps Across and Up and sizes the wall to fit them: so
  // many tiles and the gaps between them (requested 2026-12-06). A blank wall
  // takes the height; a loaded relief keeps its proportions, so a tile height
  // sets the width, and the tile width follows. The wall stays inside the
  // sizes its own boxes take. On leaving the box it shows the size the tiles
  // really have.
  function tileTyped(selector, leaving) {
    const across = selector === "#tessTileWidth";
    const wanted = typed(selector);
    const tiles = across ? S.job.columns : S.job.rows;
    const gap = S.job.joint_mm;
    let whole = wanted === null ? NaN : tiles * wanted + (tiles - 1) * gap;
    const aspect = S.relief && !isBlank() ? S.relief.aspect : NaN;
    // A triangle's width is its long side; the flats and slanted joints share the rest.
    if (across && triangles(S.job) && whole > 0) whole = triangleWall(wanted, aspect);
    if (sizedByPlan(S.job)) {
      // The wall the newest plan made, grown or shrunk by as much as the tile.
      const made = planWall();
      const ratio = made && wanted > 0 ? wanted / made.tile[across ? 0 : 1] : NaN;
      whole = made ? made.wall[across ? 0 : 1] * ratio : NaN;
    }
    if (!S.relief || !(Number.isInteger(tiles) && tiles >= 1) || !(whole > 0)
      || (!across && !isBlank() && !(aspect > 0))) {
      // Nothing to size: what the box held comes back once it is left.
      if (leaving) showSizes();
      return;
    }
    const wall = wallSize();
    if (across) S.job.wall_width_mm = clamp(whole, WALL_LEAST, WALL_MOST);
    else if (isBlank()) S.blankHeight = clamp(whole, WALL_LEAST, WALL_MOST);
    else S.job.wall_width_mm = clamp(whole / aspect, WALL_LEAST, WALL_MOST);
    keepRingReachable(wall);
    if (!beingTyped("#tessWallWidth")) show("#tessWallWidth", S.job.wall_width_mm);
    showSizes(leaving ? "" : selector);
    changed(leaving);
  }

  // The point's and the ring's boxes, holding what the drag holds, in the
  // wall's fired mm: across and up from its bottom left, and the ring's reach
  // (docs/plan-shaped-tiles.md, section 9.1).
  const POINT_BOXES = [["#tessPointAcross", 0], ["#tessPointUp", 1], ["#tessRing", 2]];

  // The wall as the boxes give it, fired: wide, then tall; or null.
  function wallSize() {
    const wide = S.job.wall_width_mm;
    const tall = wallHeight();
    return wide > 0 && tall > 0 ? [wide, tall] : null;
  }

  function showPointBoxes(skip = "") {
    const point = S.job.grow_point;
    const wall = wallSize();
    POINT_BOXES.forEach(([selector, index]) => {
      if (selector === skip || beingTyped(selector)) return;
      const number = point && wall ? point[index] * wall[index === 1 ? 1 : 0] : null;
      show(selector, number, true);
    });
  }

  // A typed place or ring sets the point, or places one. A place past the
  // wall's edge lands on the edge; a ring may reach past the wall.
  function pointTyped(selector, index, leaving) {
    const number = typed(selector);
    const wall = wallSize();
    if (number === null || !wall || !pointed(S.job) || (index === 2 && !(number > 0))) {
      if (leaving) showPointBoxes();
      return;
    }
    const point = S.job.grow_point ? [...S.job.grow_point] : [0.5, 0.5, RING_START];
    if (index === 2) point[2] = number / wall[0];
    else point[index] = clamp(number / wall[index], 0, 1);
    S.job.grow_point = point;
    showTileSizes();
    showPointBoxes(leaving ? "" : selector);
    drawGrowPoint();
    changed(leaving);
  }

  // The farthest corner of the wall from the point, fired mm.
  function farCorner(point, wall) {
    const [wide, tall] = wall;
    const x = point[0] * wide;
    const y = point[1] * tall;
    return Math.max(
      Math.hypot(x, y), Math.hypot(wide - x, y), Math.hypot(x, tall - y), Math.hypot(wide - x, tall - y),
    );
  }

  // When the wall changes size or shape, a ring that crossed it is kept
  // crossing it, where the pointer can still take hold of it; a ring typed
  // past the wall stays as it was typed (requested 2026-12-07). `before` is
  // the wall as it was, fired: wide, then tall.
  function keepRingReachable(before) {
    const point = S.job.grow_point;
    const after = wallSize();
    if (!point || !before || !after) return;
    if (point[2] * before[0] > farCorner(point, before) + 1e-6) return;
    const scale = pixelsPerMm();
    const most = farCorner(point, after) - (scale > 0 ? RING_PX / scale : 0);
    if (most > 0 && point[2] * after[0] > most) {
      S.job.grow_point = [point[0], point[1], most / after[0]];
    }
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
      // The wall on screen, flat and in 3D, is still this relief's.
      [S.plan, S.surface].forEach((answered) => {
        if (answered && answered.request.relief_id === gone.relief_id) {
          answered.request.relief_id = relief.relief_id;
          if (answered.asked) answered.asked = keyOf(answered.request);
        }
      });
    }
    return ask();
  }

  // One file becomes the relief. A flip or a quarter turn comes through here
  // too, with the file that is already loaded.
  async function readRelief(file, flip, turns) {
    dropPlan();
    dropSurface();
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
    const wall = wallSize();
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
    outlineFollowsRelief();
    S.plan = null;
    forgetSurface();
    S.hover = null;
    S.followed.relief_depth_mm = null;
    // A new shape, or a quarter turn, gets the rows that leave its tiles
    // nearest to square. The same shape keeps the rows it had.
    if (!before || !(Math.abs(relief.aspect / aspectOf(before) - 1) <= 0.01)) {
      const rows = squareRows();
      if (rows !== null) S.job.rows = rows;
    }
    keepRingReachable(wall);
    showAll();
    askSoon(true);
  }

  // A flat face of any size, with no file behind it. It starts as wide as the
  // wall is set and as tall as it is asked for, or half as wide, with the rows
  // that leave its tiles nearest to square, and with Weaves and Images on:
  // they are what it is for. The wall is asked for by whoever started it.
  function startBlank(height) {
    const wall = wallSize();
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
    outlineFollowsRelief();
    S.blankHeight = Number.isFinite(height) && height > 0
      ? clamp(height, WALL_LEAST, WALL_MOST)
      : S.job.wall_width_mm / 2;
    S.job.relief_depth_mm = null;
    S.followed.relief_depth_mm = null;
    S.plan = null;
    forgetSurface();
    S.selected = null;
    S.hover = null;
    const rows = squareRows();
    if (rows !== null) S.job.rows = rows;
    keepRingReachable(wall);
    S.patternOn = true;
    readPattern();
    openPatternPanels();
  }

  function newBlank() {
    startBlank(null);
    showAll();
    askSoon(true);
  }

  // A picture goes on a blank wall of its own proportions as one of Mesh
  // Mode's Images, fitted to the whole wall, with Weaves and Images on
  // (requested 2026-12-06). Its Scale, Skew and Fit to wall are then the
  // Image's own. A wall already loaded stays as it was if the picture cannot
  // be laid on one.
  async function readPicture(file) {
    dropPlan();
    dropSurface();
    readTurn += 1;
    const turn = readTurn;
    if (readAbort) readAbort.abort();
    readAbort = null;
    S.reading = "picture";
    S.refusal = "";
    S.note = null;
    S.touched = true;
    render();
    const mesh = window.claylineWeaveMode;
    let added = null;
    let failure = null;
    // The Image that arrives turns the wall's switch on below, with the
    // wall it belongs on, not here.
    placingPicture = true;
    try {
      if (!mesh || typeof mesh.addPictureImage !== "function") throw new Error("");
      added = await mesh.addPictureImage(file);
    } catch (error) {
      failure = error;
    } finally {
      placingPicture = false;
    }
    if (turn !== readTurn) return;
    S.reading = false;
    if (!failure && !(added && Number.isInteger(added.index))) failure = new Error("");
    if (failure) {
      S.refusal = failure && typeof failure.message === "string" && failure.message
        ? failure.message
        : NOT_PLACED;
      render();
      return;
    }
    const wide = Number(added.width);
    const tall = Number(added.height);
    startBlank(wide > 0 && tall > 0 ? (S.job.wall_width_mm * tall) / wide : null);
    // Images fitted to the wall before this one follow the new size when
    // the wall is asked for below (followWallSize), as for any new size.
    const size = wallPrintedSize();
    if (size && typeof mesh.fitImageToWall === "function") {
      sizingImages = true;
      try {
        mesh.fitImageToWall(added.index, size.width_mm, size.height_mm);
      } catch {
        // The Image stays at the picture's own proportions; Fit to wall is there to press.
      } finally {
        sizingImages = false;
      }
      readPattern();
    }
    const images = $('section[data-weave-section="images"]');
    if (images) window.claylinePalette?.reveal(images);
    showAll();
    askSoon(true);
  }

  // A picture goes on a blank wall; anything else is read as a relief.
  function take(file) {
    if (!file) return;
    if (PICTURE.test(String(file.name || ""))) readPicture(file);
    else readRelief(file, false, 0);
  }

  // The size the wall is printed at, in millimetres: its fired size grown for
  // the clay's shrinkage, as the tile maker grows it. None until there is a wall.
  function wallPrintedSize() {
    const height = S.relief ? wallHeight() : null;
    const shrinkage = S.job.shrinkage_percent;
    if (height === null || !(shrinkage >= 0 && shrinkage < 50)) return null;
    const grow = 1 / (1 - shrinkage / 100);
    const width = S.job.wall_width_mm * grow;
    const tall = height * grow;
    if (!(Number.isFinite(width) && width > 0 && Number.isFinite(tall) && tall > 0)) return null;
    return { width_mm: width, height_mm: tall };
  }

  const sizeKey = (size) => `${size.width_mm} × ${size.height_mm}`;

  // Images fitted to the wall follow it when its printed size changes, while
  // the wall carries them; switched on again, it catches up. What Mesh Mode
  // says about the Images it moved is taken in here, so the wall is asked
  // for at the pace of whatever changed its size.
  function followWallSize() {
    if (!S.patternOn) return;
    const size = wallPrintedSize();
    const mesh = window.claylineWeaveMode;
    if (!size || !mesh || typeof mesh.refitWallImages !== "function") return;
    const key = sizeKey(size);
    if (key === fittedSize) return;
    fittedSize = key;
    sizingImages = true;
    try {
      mesh.refitWallImages(size.width_mm, size.height_mm);
    } catch {
      // The Images stay where they were.
    } finally {
      sizingImages = false;
    }
    readPattern();
  }

  // Choosing a picture in the Images panel puts the wall's Weaves and Images
  // on, just as its switch does (requested 2026-12-06).
  function imageChosen() {
    if (placingPicture || S.patternOn) return;
    S.patternOn = true;
    $("#tessPattern").checked = true;
    readPattern();
    openPatternPanels();
    changed(true);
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
      S.patternLimits = { supports: false };
      return had;
    }
    S.patternLimits = { supports: Boolean(held.supports) };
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
    if (sizingImages) return;
    lookAtPattern(atOnce !== false);
  }

  // Says whether Mesh Mode's printer has changed since the wall last looked.
  function printerMoved() {
    // The settings the wall's clay is worked out from count too.
    const now = JSON.stringify({ ...printer(), print: claySettings() });
    if (now === printerSeen) return false;
    printerSeen = now;
    return true;
  }

  // A change in the Printer panel is the wall's when it changes the printer,
  // the coil width or the layer height. A Weave's spacing may follow the coil
  // width, so the pattern is looked at again too.
  function lookAtPrinter(atOnce) {
    if (!printerMoved() || !S.relief) return;
    if (S.patternOn) readPattern();
    changed(atOnce);
  }

  // Mesh Mode says its printer has changed while the wall is showing.
  function printerChanged() {
    lookAtPrinter(true);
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

  // Mesh Mode's Printer, Pattern and Images panels sit on this rail while the
  // wall is showing, and go home before Mesh Mode is seen again. An empty
  // piece of text keeps each one's place there: it changes nothing about how
  // the rail is laid out.
  function lend(lending) {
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
    LENT_PANELS.forEach(([selector, hostSelector]) => {
      const panel = $(selector);
      const host = $(hostSelector);
      const home = panel ? panel.parentNode : null;
      if (!home || !host || lentFrom.has(panel)) return;
      const place = document.createTextNode("");
      home.insertBefore(place, panel);
      host.append(panel);
      // Another Weave or Image picked in the panel: its own far end.
      if (!panel.dataset.depthWatch) {
        panel.dataset.depthWatch = "1";
        panel.addEventListener("click", () => window.setTimeout(showDepthMost, 0));
      }
      lentFrom.set(panel, place);
    });
    if (wordsBefore.length) return;
    WALL_WORDS.forEach(([find, kind, words]) => {
      const part = find();
      if (part) wordsBefore.push(kind === "title" ? swapTitle(part, words) : swapWords(part, words));
    });
    DEPTH_SLIDERS.forEach(([selector, depths]) => {
      const slider = $(selector);
      if (!slider) return;
      const most = slider.max;
      // A number typed past the far end is taken, and the slider grows to it:
      // the far end is a guide, and the plan says what a deeper one does.
      slider.dataset.typeBeyond = "1";
      // Back in Mesh Mode the slider stops where it did, or at the deepest
      // setting made on the wall, so no setting is cut short unseen.
      wordsBefore.push(() => {
        const held = window.claylineWeaveMode?.wallPattern?.()?.pattern;
        const deepest = held ? Math.max(0, ...depths(held).filter(Number.isFinite)) : 0;
        slider.max = String(Math.max(Number(most), deepest));
        delete slider.dataset.typeBeyond;
      });
    });
    showDepthMost();
  }

  // The mode buttons say when the wall is shown and when it is put away. The
  // printer, or the Weaves and Images, may have changed in Mesh Mode meanwhile.
  function shown(showing) {
    S.showing = Boolean(showing);
    lend(S.showing);
    if (!S.showing) {
      // Any of Mesh Mode's settings can change while the wall is away, so
      // the print files' figures no longer stand.
      S.exact = null;
      // Away from the wall, its 3D view lets go of everything it holds and
      // is not asked for. It opens again when the wall is back.
      dropSurface();
      closeViewer();
      return;
    }
    viewerRefused = false;
    const printerNew = printerMoved() && Boolean(S.relief);
    if (readPattern() || printerNew) {
      changed(true);
    } else {
      askSurfaceSoon(true);
      render();
    }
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
      ? { blank: { height_mm: S.blankHeight }, job: fullJob() }
      : { relief_id: S.relief.relief_id, job: fullJob() };
    if (S.pattern) request.pattern = S.pattern;
    // What the wall's clay and printing time are worked out from. Being part
    // of the request, a change in them plans the wall again.
    request.print = claySettings();
    return request;
  }

  // Mesh Mode's settings the clay count takes, or none it cannot say.
  function claySettings() {
    try {
      const sent = window.claylineWeaveMode?.wallClaySettings?.();
      return sent && typeof sent === "object" ? sent : {};
    } catch {
      return {};
    }
  }

  // A request without the clay settings: the 3D view, a tile and a save read
  // none, so a change in Clay flow never asks for the surface again.
  function wallOnly(request) {
    const { print, ...rest } = request;
    return rest;
  }
  function surfaceRequest() {
    return wallOnly(planRequest());
  }

  // What the wall's plan and its 3D view are both sent, so the two show the
  // same wall: the same relief, job and pattern. Only the picture flag can
  // differ, and the 3D route reads none, so it is always sent as true. The
  // plan asks for the flat picture only while it can be seen: while 3D shows,
  // the plan is asked for its numbers alone (requested 2026-12-07), and the
  // picture is asked for on the way back to Wall.
  const wallAsk = (picture = true) => ({ ...planRequest(), picture });
  const pictureWanted = () => !threeShowing();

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

  // A 3D view on its way, or waiting for typing to pause, is let go of.
  function dropSurface() {
    window.clearTimeout(surfaceTimer);
    surfaceTimer = 0;
    surfaceTurn += 1;
    if (surfaceAbort) surfaceAbort.abort();
    surfaceAbort = null;
    surfaceAsked = "";
    S.surfaceWorking = false;
  }

  // A new relief, or a new blank one, has nothing in 3D to show yet.
  function forgetSurface() {
    dropSurface();
    S.surface = null;
    S.grid = null;
  }

  // The 3D view is asked for only while it is on screen.
  const threeShowing = () => S.showing && S.look === "3d";

  // The 3D view is asked for at the same moments as the wall's plan, with
  // the same pause after typing, and only while it is showing.
  function askSurfaceSoon(atOnce) {
    if (!threeShowing() || !S.relief || S.reading) return;
    const wanted = keyOf(surfaceRequest());
    if (S.surface && S.surface.asked === wanted) {
      // The 3D view on screen already answers these settings.
      dropSurface();
      return;
    }
    if (surfaceAsked === wanted && !surfaceTimer) return;
    dropSurface();
    S.surfaceWorking = true;
    surfaceAsked = wanted;
    if (atOnce) askSurface();
    else surfaceTimer = window.setTimeout(askSurface, TYPING_PAUSE_MS);
  }

  // Asked with exactly what the wall's plan is asked with, so the two show
  // the same wall and are stopped by the same problems.
  async function askSurface(again = true) {
    surfaceTimer = 0;
    const turn = surfaceTurn;
    const controller = new AbortController();
    surfaceAbort = controller;
    surfaceAsked = keyOf(surfaceRequest());
    let answer = null;
    let failure = null;
    try {
      answer = await withRelief(async () => (
        answerOf(await send("/surface", { ...surfaceRequest(), picture: true }, controller.signal))
      ));
    } catch (error) {
      failure = error;
    }
    if (turn !== surfaceTurn) return;
    // An answer overtaken by a newer ask from elsewhere changes nothing on
    // screen. It is asked for again, once.
    if (!failure && answer && answer.overtaken === true) {
      if (again) {
        askSurface(false);
        return;
      }
      surfaceAbort = null;
      surfaceAsked = "";
      S.surfaceWorking = false;
      render();
      return;
    }
    surfaceAbort = null;
    surfaceAsked = "";
    S.surfaceWorking = false;
    const request = surfaceRequest();
    // Any failure of the 3D view is said in the one plain sentence about it:
    // the wall itself is the flat picture's to judge.
    S.surface = failure
      ? { kind: "failed", problems: [], words: NO_SURFACE, request, asked: "" }
      : surfaceFrom(answer, request);
    if (S.surface.kind === "grid") S.grid = S.surface.grid;
    render();
  }

  // A 3D answer as the page keeps it: a grid to draw, the wall's problems,
  // or one sentence when what came back cannot be drawn.
  function surfaceFrom(answer, request) {
    const sent = answer && typeof answer === "object" ? answer : {};
    const asked = keyOf(request);
    const problems = Array.isArray(sent.problems)
      ? sent.problems.filter((problem) => typeof problem === "string" && problem)
      : [];
    if (sent.ok !== true || problems.length) {
      return { kind: "problems", problems: problems.length ? problems : [NO_WALL], words: "", request, asked };
    }
    const grid = gridFrom(sent);
    if (!grid) return { kind: "failed", problems: [], words: NO_SURFACE, request, asked: "" };
    return { kind: "grid", problems: [], words: "", grid, request, asked };
  }

  function bytesOf(text) {
    const raw = atob(text);
    const bytes = new Uint8Array(raw.length);
    for (let at = 0; at < raw.length; at += 1) bytes[at] = raw.charCodeAt(at);
    return bytes;
  }

  // The heights and the gaps, decoded and checked: rows by columns, row 0 at
  // the bottom and column 0 at the left, every height a little-endian float.
  function gridFrom(sent) {
    const { columns, rows } = sent;
    const width = Number(sent.width_mm);
    const height = Number(sent.height_mm);
    if (!(Number.isInteger(columns) && columns >= 1 && Number.isInteger(rows) && rows >= 1)) return null;
    if (!(width > 0 && height > 0)) return null;
    if (typeof sent.heights !== "string" || typeof sent.joint !== "string") return null;
    let raw = null;
    let gaps = null;
    try {
      raw = bytesOf(sent.heights);
      gaps = bytesOf(sent.joint);
    } catch {
      return null;
    }
    const samples = columns * rows;
    if (raw.length !== samples * 4 || gaps.length !== samples) return null;
    const read = new DataView(raw.buffer);
    const heights = new Float32Array(samples);
    for (let at = 0; at < samples; at += 1) {
      const out = read.getFloat32(at * 4, true);
      heights[at] = Number.isFinite(out) ? out : 0;
    }
    gridCount += 1;
    return {
      number: gridCount,
      columns,
      rows,
      width_mm: width,
      height_mm: height,
      depth_mm: Number.isFinite(Number(sent.depth_mm)) ? Number(sent.depth_mm) : 0,
      heights,
      joint: gaps,
      // What draws each tile whole (requested 2026-12-07). Anything that
      // does not read cleanly is left out, and the view draws less.
      ...wholeTilesFrom(sent),
    };
  }

  const isPoint = (point) => Array.isArray(point) && point.length === 2
    && point.every((value) => typeof value === "number" && Number.isFinite(value));

  // Where the tiles are, the back they share, how thick a one-line tile is,
  // and the rails: each checked, so a missing or broken one is left out.
  function wholeTilesFrom(sent) {
    const tiles = Array.isArray(sent.tiles)
      ? sent.tiles.filter((tile) => tile && ["x_mm", "y_mm", "w_mm", "h_mm"].every(
        (key) => typeof tile[key] === "number" && Number.isFinite(tile[key]),
      ) && tile.w_mm > 0 && tile.h_mm > 0).map((tile) => {
        const kept = { x_mm: tile.x_mm, y_mm: tile.y_mm, w_mm: tile.w_mm, h_mm: tile.h_mm };
        // A brick's own corners, so a leaning brick is drawn slanted, not as
        // its box (requested 2026-12-07).
        if (Array.isArray(tile.outline_mm) && tile.outline_mm.length >= 3
          && tile.outline_mm.every(isPoint)) {
          kept.outline_mm = tile.outline_mm.map(([x, y]) => [x, y]);
        }
        // A hexagon's or fish scale's own back, so its groove is drawn where
        // its print file lays it (requested 2026-12-07).
        if (Array.isArray(tile.back_mm) && tile.back_mm.length >= 2 && tile.back_mm.every(isPoint)) {
          kept.back_mm = tile.back_mm.map(([up, out]) => [up, out]);
        }
        // A tile in steps says how many times it was split, for its own
        // size's back (requested 2026-12-07).
        if (Number.isInteger(tile.size) && tile.size >= 0) kept.size = tile.size;
        // Its place on the wall, so the 3D view can show it red when it may
        // sag (requested 2026-12-07).
        if (Number.isInteger(tile.row) && Number.isInteger(tile.column)) {
          kept.row = tile.row;
          kept.column = tile.column;
        }
        return kept;
      })
      : [];
    const back = Array.isArray(sent.back) && sent.back.length >= 2 && sent.back.every(isPoint)
      ? sent.back.map(([up, out]) => [up, out])
      : null;
    const coil = Number(sent.coil_mm);
    const rail = sent.rail && typeof sent.rail === "object" ? sent.rail : null;
    const railReads = rail
      && Array.isArray(rail.section) && rail.section.length >= 3 && rail.section.every(isPoint)
      && Array.isArray(rail.tops_mm) && rail.tops_mm.every((top) => Number.isFinite(top))
      && Number.isFinite(Number(rail.thickness_mm));
    const design = typeof sent.design === "string" ? sent.design : null;
    // A tile with a back of its own needs it, and a one-line tile its coil.
    const drawable = tiles.length && (back || (design === "line" && coil > 0));
    const grid = {
      tiles: drawable ? tiles : [],
      design,
      back,
      coil_mm: coil > 0 ? coil : 0,
      rail: railReads
        ? {
          thickness_mm: Number(rail.thickness_mm),
          section: rail.section.map(([up, out]) => [up, out]),
          tops_mm: rail.tops_mm.map(Number),
        }
        : null,
    };
    // Tiles in steps: each size's own back, and a short rail behind each
    // tile that hangs (requested 2026-12-07). Said only when sent, so every
    // other wall's grid is as it was.
    if (back && Array.isArray(sent.backs) && sent.backs.length
      && sent.backs.every((own) => Array.isArray(own) && own.length >= 2 && own.every(isPoint))) {
      grid.backs = sent.backs.map((own) => own.map(([up, out]) => [up, out]));
    }
    const pieces = railReads && Array.isArray(rail.pieces) ? rail.pieces : null;
    if (pieces && pieces.every((piece) => piece && ["left_mm", "width_mm", "top_mm"].every(
      (key) => typeof piece[key] === "number" && Number.isFinite(piece[key]),
    ))) {
      grid.rail.pieces = pieces.map(({ left_mm, width_mm, top_mm }) => ({ left_mm, width_mm, top_mm }));
    }
    return grid;
  }

  // The 3D view lets go of everything it holds, its drawing context too.
  function closeViewer() {
    const open = viewer;
    viewer = null;
    viewerShows = null;
    viewerTinted = "";
    if (!open) return;
    try {
      open.close();
    } catch {
      // Nothing more to let go of.
    }
  }

  // The newest grid in the round, in a view opened the first time it is
  // needed. A page that cannot draw in 3D says so in a sentence instead.
  function drawSolid() {
    const grid = S.grid;
    if (!S.showing || !grid) return;
    if (!viewer && !viewerRefused) {
      const maker = window.claylineTessView3d;
      let made = null;
      try {
        made = maker && typeof maker.open === "function" ? maker.open($("#tess3dView")) : null;
      } catch {
        made = null;
      }
      viewer = made && typeof made.show === "function" ? made : null;
      viewerRefused = !viewer;
    }
    if (viewer && viewerShows !== grid) {
      try {
        viewer.show(grid);
        viewerShows = grid;
      } catch {
        closeViewer();
        viewerRefused = true;
      }
    }
    // The tiles that may sag are red in 3D too (requested 2026-12-07).
    const sagging = S.plan && S.plan.ok ? S.plan.sag : [];
    const key = sagging.map((tile) => `${tile.row},${tile.column}`).join(" ");
    if (viewer && typeof viewer.tint === "function" && key !== viewerTinted) {
      try {
        viewer.tint(sagging.map((tile) => ({ row: tile.row, column: tile.column })));
        viewerTinted = key;
      } catch {
        // The wall stays drawn in its own clay.
      }
    }
    hide("#tess3dView", !viewer);
    hide("#tess3dViews", !viewer);
    hide("#tess3dNote", Boolean(viewer));
  }

  // Front, Side and Back turn the view to look at the wall that way.
  function turnView(event) {
    const button = event.target.closest?.("[data-tess-view]");
    if (!button || !viewer || typeof viewer.view !== "function") return;
    try {
      viewer.view(button.dataset.tessView);
    } catch {
      // The view stays as it was.
    }
  }

  // The Wall, 3D and Outline tabs. Leaving 3D lets go of its view and stops
  // asking for it; choosing it again opens a new view and asks if the wall
  // changed. The Outline view shows the flat picture behind the line.
  function pickLook(look) {
    if (!LOOKS.includes(look) || S.look === look) return;
    const was = S.look;
    S.look = look;
    if (was === "3d") {
      dropSurface();
      closeViewer();
    }
    if (look === "3d") {
      viewerRefused = false;
      askSurfaceSoon(true);
    } else if (S.plan && S.plan.ok && !S.plan.picture && !S.working) {
      // A plan answered while 3D showed has no flat picture. A request's key
      // leaves the picture out, so the plan is marked as answering nothing,
      // and asked for again. One still on its way asks again as it lands.
      S.plan.asked = "";
      askSoon(true);
    }
    // Undo reaches the outline only while its view shows.
    syncHistory();
    render();
  }

  // Typing waits for a pause before it asks; a finished change asks at once.
  // A newer ask abandons the one before it.
  function askSoon(atOnce) {
    // The plan reads the printer as it is now, so the wall has looked at it.
    printerMoved();
    if (!S.relief || S.reading) {
      render();
      return;
    }
    fitOutlineToWall();
    followWallSize();
    // The 3D view, while it shows, is asked at the same moments.
    askSurfaceSoon(atOnce);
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
        answerOf(await send("/plan", wallAsk(pictureWanted()), controller.signal))
      ));
    } catch (error) {
      failure = error;
    }
    if (turn !== planTurn) return;
    // Only the plan asked for last is drawn its picture. One that lost its
    // turn to another is asked for again, once, if the picture can be seen
    // now: one asked while 3D showed has none, and needs none while it shows.
    if (answer && answer.ok && !answer.picture && again && pictureWanted()) {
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
    // What the potter should know about a wall that can still be made, such
    // as a hanger left off tiles it does not fit.
    // Each comes with what it is about, so it can carry its own title: the wall,
    // or a one-line tile's lean or breaks (requested 2026-12-07).
    const kinds = Array.isArray(sent.warning_kinds) ? sent.warning_kinds : [];
    const toldWith = Array.isArray(sent.warnings)
      ? sent.warnings
        .map((warning, index) => [warning, kinds[index]])
        .filter(([warning]) => typeof warning === "string" && warning)
      : [];
    const told = toldWith.map(([warning]) => warning);
    const toldKinds = toldWith.map(([, kind]) => (typeof kind === "string" ? kind : "wall"));
    const eased = sent.eased && typeof sent.eased === "object" ? sent.eased : null;
    const swing = sent.pattern && typeof sent.pattern === "object" ? sent.pattern : null;
    const clay = clayFrom(sent.clay);
    return {
      ok,
      problems,
      warnings: told,
      warningKinds: toldKinds,
      facts,
      names: Array.isArray(sent.names) ? sent.names : [],
      // Each tile's outline on the wall, fired, when the tiles are not a grid:
      // a wall cut by an outline is a list of tiles too (requested 2026-12-07).
      tiles: Array.isArray(sent.tiles) && facts && (facts.shape || plannedPointed(facts) || facts.outline)
        ? sent.tiles
        : [],
      // The outline the tiles were cut by, fired, or null for the rectangle.
      outline: outlineFrom(sent.outline),
      stem: typeof sent.stem === "string" ? sent.stem : "",
      eased: eased && Number.isFinite(eased.most_mm) && Number.isFinite(eased.share) ? eased : null,
      picture: typeof sent.picture === "string" ? sent.picture : "",
      // How far the wall's Weaves and Images move its face, when they lay anything.
      pattern: swing && Number.isFinite(swing.inward_fired) && Number.isFinite(swing.outward_fired)
        ? swing
        : null,
      // About how much clay the wall takes and how long it prints, or null.
      clay,
      // The printer's bed, printed: long, then deep; or null.
      bed: Array.isArray(sent.bed_mm) && sent.bed_mm.length === 2 && sent.bed_mm.every(Number.isFinite)
        ? sent.bed_mm
        : null,
      // Where each Amplitude slider ends on this wall (requested 2026-12-07).
      most_amplitude: sent.most_amplitude && typeof sent.most_amplitude === "object" ? sent.most_amplitude : null,
      // The tiles whose face steps further from one layer to the next than a
      // coil holds on the coil below, each with what the wall says of it
      // (requested 2026-12-07). Empty when every tile holds.
      sag: Array.isArray(sent.sag)
        ? sent.sag.filter((tile) => tile && Number.isInteger(tile.row) && Number.isInteger(tile.column)
          && typeof tile.says === "string" && tile.says)
        : [],
      request,
      asked: keyOf(request),
    };
  }

  // The outline a plan's tiles were cut by, checked, or null.
  function outlineFrom(sent) {
    if (!sent || typeof sent !== "object" || !Array.isArray(sent.points_mm)) return null;
    const points = sent.points_mm;
    if (points.length < LEAST_OUTLINE_POINTS || !points.every(isPoint)) return null;
    return {
      kind: OUTLINES.includes(sent.kind) ? sent.kind : "drawn",
      smooth: sent.smooth === true,
      points: points.map(([x, y]) => [x, y]),
    };
  }

  // Clay and printing time as the server sends them, or null.
  function clayFrom(sent) {
    if (!sent || typeof sent !== "object") return null;
    const counted = ["wet_weight_g", "volume_mm3", "print_seconds"];
    return counted.every((key) => Number.isFinite(sent[key])) ? sent : null;
  }

  // Weights, volumes and times as the line above Save into says them:
  // kilograms and litres in millimetres, pounds and quarts in inches.
  function oneDecimal(number) {
    return number.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  }
  function wholeNumber(number) {
    return Math.round(number).toLocaleString("en-US");
  }
  function clayWeight(grams) {
    if (inInches()) {
      const pounds = grams / 453.59237;
      return pounds >= 1 ? `${oneDecimal(pounds)} lb` : `${oneDecimal(grams / 28.349523)} oz`;
    }
    return grams >= 1000 ? `${oneDecimal(grams / 1000)} kg` : `${wholeNumber(grams)} g`;
  }
  function clayVolume(mm3) {
    const ml = mm3 / 1000;
    if (inInches()) {
      const quarts = ml / 946.352946;
      return quarts >= 1 ? `${oneDecimal(quarts)} qt` : `${oneDecimal(ml / 29.57353)} fl oz`;
    }
    return ml >= 1000 ? `${oneDecimal(ml / 1000)} L` : `${wholeNumber(ml)} ml`;
  }
  // Rounded before it is split, so "38m 60s" and "38h 60m" never show.
  function printTime(seconds) {
    const secs = Math.round(seconds);
    if (secs < 60) return `${secs} s`;
    if (secs < 3600) return `${Math.floor(secs / 60)}m ${secs % 60}s`;
    const minutes = Math.round(seconds / 60);
    return `${Math.floor(minutes / 60).toLocaleString("en-US")}h ${minutes % 60}m`;
  }

  // The line above Save into, and what its tooltip says: about how much wet
  // clay the wall takes and how long its tiles print, or the exact figures
  // from the print files of the save just made of this same wall.
  function clayLine(plan) {
    const exact = S.exact && S.exact.asked === plan.asked ? S.exact : null;
    const clay = exact ? exact.clay : plan.clay;
    const figures = `${clayWeight(clay.wet_weight_g)} of wet clay (${clayVolume(clay.volume_mm3)}) · ${printTime(clay.print_seconds)} to print`;
    const words = exact
      ? `${figures}, from the print files`
      : `${plan.clay.solid_inside ? "At least" : "About"} ${figures}`;
    const tiles = Number.isFinite(clay.tiles) ? clay.tiles : 0;
    const told = [
      `All ${tiles.toLocaleString("en-US")} tiles, printed one after another. Wet clay at 1.8 g per cm³.`,
      "The time between tiles, to clear the bed and fill the printer, is not counted, nor the clay pushed out before each tile starts.",
      exact
        ? `Added up from the ${tiles.toLocaleString("en-US")} print files in ${exact.folder}.`
        : "Worked out from the wall as it stands; Save all tiles with Print files on adds up the print files exactly.",
    ];
    const tileSays = (name, tile) => `${name}, takes about ${clayWeight(tile.wet_weight_g)} and ${printTime(tile.print_seconds)}.`;
    const heaviest = clay.heaviest;
    if (heaviest && typeof heaviest.name === "string") told.push(`The heaviest tile, ${tileSays(heaviest.name, heaviest)}`);
    const picked = S.selected;
    const perTile = Array.isArray(plan.clay.per_tile) ? plan.clay.per_tile : [];
    const pickedTile = picked && perTile[picked.row] ? perTile[picked.row][picked.column] : null;
    if (pickedTile && Number.isFinite(pickedTile.wet_weight_g)) told.push(`The tile you picked, ${tileSays(picked.name, pickedTile)}`);
    const job = plan.request.job || {};
    if (plan.facts && plan.facts.design === "line" && job.brackets) told.push("The brackets count: they are printed, then wired off.");
    if (!exact && plan.clay.solid_inside) told.push("With a solid inside, the print files can hold up to about 30% more clay and time than this.");
    if (inInches()) told.push(`That is about ${oneDecimal(clay.wet_weight_g / 453.59237 / 25)} bags of 25 lb.`);
    return { words, title: told.join(" ") };
  }

  function planAnswered() {
    const plan = S.plan;
    if (plan.facts) {
      FOLLOWING.forEach((depth) => {
        const given = depth.fact(plan.facts);
        if (plan.request.job[depth.key] === null && Number.isFinite(given)) S.followed[depth.key] = given;
      });
    }
    // The choice is kept when that tile is still on the wall. On a wall in
    // steps or of tiles changing size smoothly the same place along a row can
    // be another tile, so it is found by its name.
    const tile = S.selected;
    if (tile && plannedPointed(plan.facts)) {
      const row = plan.names.findIndex((names) => names.includes(tile.name));
      S.selected = row >= 0 ? { row, column: plan.names[row].indexOf(tile.name), name: tile.name } : null;
    } else {
      const name = tile && plan.names[tile.row] ? plan.names[tile.row][tile.column] : "";
      S.selected = name ? { row: tile.row, column: tile.column, name } : null;
    }
    S.hover = null;
    if (!S.tileBusy) S.tileNote = "";
    showFollowing();
    if (sizedByPlan(S.job)) showSizes();
    if (plan.bed) bedDeep = plan.bed[1];
    amplitudeMost = plan.most_amplitude || null;
    showDepthMost();
  }

  // What the stage shows. Only one of these is true at a time.
  function view() {
    if (S.reading) return "reading";
    if (S.refusal) return "refused";
    if (!S.relief) return "empty";
    if (!S.plan) return "drawing";
    return S.plan.ok ? "wall" : "problems";
  }

  // What the stage shows. With 3D chosen and a relief loaded it is what the
  // 3D view was told last: its grid, the wall's problems, or one sentence.
  // The grid stays on screen while a newer one is on its way.
  function stage() {
    const now = view();
    if (now === "reading" || now === "refused" || now === "empty") return now;
    // The Outline view stands whatever the wall's plan says, so an outline
    // that crosses itself can be put right where it is drawn.
    if (S.look === "outline") return "outline";
    if (S.look !== "3d") return now;
    const told = S.surface;
    if (!told) return "drawing";
    if (told.kind === "grid") return S.grid ? "solid" : "drawing";
    return told.kind;
  }

  // What the stage says while a file is on its way in.
  const readingWords = () => (S.reading === "picture" ? OPENING_PICTURE : MARKUP.reading);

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
    if (now === "reading") return readingWords();
    if (now === "drawing") return DRAWING_WALL;
    return MARKUP.footnote;
  }

  function reliefWords() {
    const relief = S.relief;
    if (!relief) return MARKUP.noFacts;
    if (relief.blank) return BLANK_FACTS;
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

  // The edge a picked tile prints standing on, as the plan built it, when it
  // is not the usual left edge, and its brackets when it has them (requested
  // 2026-12-07). Nothing when the plan does not say.
  function tileEdgeWords(facts, own = "", angle = null) {
    const edge = own || (facts ? facts.stand_on : "");
    if (!EDGES.includes(edge)) return "";
    const brackets = facts.brackets;
    const said = [];
    // A tile that changes size smoothly stands on one of its own edges, which
    // may lie a few degrees off level or upright on the wall.
    const off = Number.isFinite(angle) ? Math.abs(angle - 90 * Math.round(angle / 90)) : 0;
    if (off >= 0.5) {
      const way = edge === "left" || edge === "right" ? "upright" : "level";
      said.push(`It prints standing on its ${edge} edge, which lies ${Math.round(off)}° off ${way} on the wall.`);
    } else if (edge !== "left") said.push(`It prints standing on its ${edge} edge.`);
    if (brackets && typeof brackets === "object" && brackets.on === true) {
      said.push("Wire its brackets off once it is firm.");
    }
    return said.join(" ");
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
    // A one-line tile has no body to make deeper: its one coil moves in and out.
    const body = !(plan.facts && plan.facts.design === "line");
    const deeper = body && inward >= 0.05 ? `, so each tile is drawn ${length(inward, 1)} deeper` : "";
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
    const facts = plan.facts || {};
    const built = typeof facts.design === "string" ? facts.design : job.design;
    const found = [];
    // The tile maker's own, first: a hanger it left off is the one to read.
    const flat = typeof facts.design_asked === "string" && facts.design_asked !== built;
    plan.warnings.forEach((words, index) => {
      const kind = (plan.warningKinds || [])[index];
      const titles = { lean: LINE_LEAN, breaks: LINE_BREAKS, sag: MAY_SAG };
      const title = titles[kind] || (flat ? MADE_FLAT : ABOUT_WALL);
      found.push([title, words]);
    });
    if (plan.eased && plan.eased.most_mm > 0.5) {
      const share = plan.eased.share * 100;
      found.push(["Steep edges eased",
        `${share < 1 ? "Less than 1%" : `About ${Math.round(share)}%`} of the wall climbs faster than a layer `
        + `can lean, so those edges print as slopes, up to ${length(plan.eased.most_mm, 1)} from the `
        + "sculpture. A shallower relief keeps more of its edges."]);
    }
    // Only a tile built with a hook on its back has one to fire too small.
    if (HANGERS.includes(built) && job.shrinkage_percent === 0) {
      found.push(["Shrinkage is 0", MARKUP.caution]);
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
    const shows = stage();
    const label = units().label();

    // The tabs over the stage: Wall, the whole wall in 3D, or its Outline.
    LOOKS.forEach((look) => {
      const tab = $(LOOK_TABS[look]);
      const chosen = S.look === look;
      tab.classList.toggle("is-active", chosen);
      if (tab.getAttribute("aria-selected") !== String(chosen)) tab.setAttribute("aria-selected", String(chosen));
      const order = chosen ? "0" : "-1";
      if (tab.getAttribute("tabindex") !== order) tab.setAttribute("tabindex", order);
    });

    hide("#tessEmptyState", shows !== "empty");
    hide("#tessLoadingState", shows !== "reading" && shows !== "drawing");
    say("#tessLoadingLabel", shows === "drawing" ? DRAWING_WALL : readingWords());
    hide("#tessErrorState", shows !== "refused" && shows !== "problems" && shows !== "failed");
    hide("#tessWallState", shows !== "wall");
    hide("#tess3dState", shows !== "solid");
    hide("#tessOutlineState", shows !== "outline");
    hide("#tessWorking", !S.working);
    hide("#tess3dWorking", !S.surfaceWorking);
    if (shows === "refused") {
      say("#tessErrorMessage", S.refusal);
      list("#tessProblemList", [], (words) => line("li", words));
    } else if (shows === "problems") {
      say("#tessErrorMessage", FIX_SETTINGS);
      list("#tessProblemList", S.look === "3d" ? S.surface.problems : plan.problems,
        (words) => line("li", words));
    } else if (shows === "failed") {
      say("#tessErrorMessage", S.surface.words);
      list("#tessProblemList", [], (words) => line("li", words));
    }
    // Only the 3D view's own failure has a heading of its own: the wall may
    // still be ready, as the chip beside it says.
    say("#tessErrorTitle", shows === "failed" ? NO_SURFACE_TITLE : MARKUP.errorTitle);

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
    const steps = plannedInSteps(facts) && Array.isArray(facts.sizes) && facts.sizes.length ? facts.sizes : null;
    const smooth = plannedSmooth(facts) && facts.biggest_on_wall && facts.smallest_on_wall ? facts : null;
    const live = pointDrag && pointDrag.live ? pointDrag.live : null;
    if (live) {
      // Worked out on the page while the point or the ring moves.
      tiles = live.words;
    } else if (smooth) {
      // Tiles that change size smoothly: the biggest and the smallest on the
      // wall, each about so wide, and how many there are.
      tiles = smoothWords(
        meanSide(smooth.biggest_on_wall.size_fired), meanSide(smooth.smallest_on_wall.size_fired), facts.tiles,
      );
    } else if (steps) {
      // Tiles in steps: how many, in how many sizes, biggest to smallest.
      const smallest = steps[steps.length - 1];
      tiles = steps.length === 1
        ? `${count(facts.tiles, "tile")} · each ${size(facts.tile_fired)} fired`
        : `${count(facts.tiles, "tile")} in ${steps.length} sizes · ${size(facts.tile_fired)} down to ${size(smallest.tile_fired)} fired`;
    } else if (facts && facts.outline && facts.parts > 0) {
      // A wall cut by an outline (requested 2026-12-07): how many of its
      // tiles are part tiles, and the size of a whole one.
      tiles = `${count(facts.tiles, "tile")}, ${facts.parts} of them part tiles · whole ones ${size(facts.tile_fired)} fired`;
    } else if (facts) {
      tiles = facts.tiles === 1
        ? `1 tile · ${size(facts.tile_fired)} fired`
        : `${count(facts.tiles, "tile")} · each ${size(facts.tile_fired)} fired`;
      if (facts.shrinkage_percent > 0) tiles += ` · printed ${size(facts.tile_printed)}`;
    }
    say("#tessGridReadout", tiles);
    $("#tessGridReadout").classList.toggle("is-over", Boolean(live && live.over));
    // The wall's clay and printing time, just above Save into.
    const clayShown = Boolean(wall && plan && plan.clay);
    if (clayShown) {
      const told = clayLine(plan);
      say("#tessClayReadout", told.words);
      const readout = $("#tessClayReadout");
      if (readout.title !== told.title) readout.title = told.title;
    }
    hide("#tessClayReadout", !clayShown);
    // Whether the newest plan made the chosen hanger's tiles flat.
    showDesign();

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
    if (relief && steps) title = `${relief.name} · ${count(facts.tiles, "tile")} in steps`;
    else if (relief && facts && OUTLINE_TITLES[facts.outline]) {
      title = `${relief.name} · ${count(facts.tiles, "tile")} in ${OUTLINE_TITLES[facts.outline]}`;
    }
    if (relief && smooth) title = `${relief.name} · ${count(facts.tiles, "tile")} changing size smoothly`;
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
    // Only the wall on screen says whether anything is laid on it. A one-line
    // tile's print files are made with Supports off whatever Mesh Mode has
    // (requested 2026-12-07), so they need no word about them, and Vase mode
    // lays the Weaves and Images on the face as it climbs.
    let caution = "";
    if (wall && plan.pattern) {
      const oneLine = facts.design === "line";
      if (!S.printFiles) caution = PATTERN_NOT_SAVED;
      else if (S.patternLimits.supports && !oneLine) caution = SUPPORTS_ON;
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
    const across = tile && S.plan.names[tile.row] ? S.plan.names[tile.row].length : facts && facts.columns;
    const own = tile ? shapedTile(S.plan, tile) : null;
    let place = "";
    if (tile && plannedInSteps(facts)) {
      // A tile in steps is a quarter of the tile named before its last suffix;
      // a brick is cut from it, and a -5 brick runs on across the next one.
      // A piece an outline cut in two ends in one more -2, past the quarters
      // its size counts.
      const full = String(tile.name).split("-");
      const quarters = own && Number.isInteger(own.size) ? own.size : full.length - 1;
      const second = Boolean(facts.outline) && full.length - 1 > quarters;
      const parts = second ? full.slice(0, -1) : full;
      const parent = parts.slice(0, -1).join("-");
      let kind = parts.length > 1 ? `a quarter of ${parent}` : "a whole tile";
      if (second) kind = `the second piece of ${parts.join("-")}, which the outline cut in two`;
      else if (facts.shape === "brick") {
        if (parts.length === 1) kind = own && own.part ? "a half brick" : "a whole brick";
        else if (own && own.part) kind = `a half brick cut from ${parent}`;
        else if (parts[parts.length - 1] === "5") kind = `a brick across ${parent} and the brick to its right`;
        else kind = `a brick cut from ${parent}`;
      }
      place = `row ${tile.row + 1} of ${facts.rows} · ${kind}`
        + (own && own.w_mm > 0 ? ` · ${size([own.w_mm, own.h_mm])} fired` : "");
    } else if (tile && plannedSmooth(facts)) {
      // A tile that changes size smoothly: its row, and its own size as it
      // stands to print. Rows bend around the big tiles.
      place = `row ${tile.row + 1} of ${S.plan.names.length} · ${own && own.part ? "part tile" : "whole tile"}`
        + (own && Array.isArray(own.size_fired) ? ` · ${size(own.size_fired)} fired` : "");
    } else if (tile) {
      place = `row ${tile.row + 1} of ${facts.rows} · column ${tile.column + 1} of ${across}`
        + (own && own.part
          ? ({ brick: " · part brick", triangle: " · part triangle", fish_scale: " · part scale" }[S.plan.facts.shape] || " · part tile")
          : "");
    }
    say("#tessTilePlace", place);
    // Tiles are picked on the flat picture, so 3D says where to go for one.
    say("#tessTileHint", S.look === "wall" ? MARKUP.tileHint : TILE_HINT_3D);
    say("#tessTileEdge", tile ? tileEdgeWords(facts, own ? own.edge : "", own ? own.angle : null) : "");
    // A tile that may sag says so when it is picked (requested 2026-12-07).
    const sagging = sagOf(S.plan, tile);
    say("#tessTileSag", sagging ? sagging.says : "");
    hide("#tessTileSag", !sagging);
    able("#tessOpenTileButton", Boolean(tile) && !S.working && !S.tileBusy);
    able("#tessSaveTileButton", Boolean(tile) && !S.working && !S.tileBusy);
    say("#tessTileStatus", tile ? S.tileNote : "");

    const found = wall ? warnings() : [];
    hide("#tessWarningSection", !found.length);
    say("#tessWarningBadge", String(found.length));
    list("#tessWarningList", found, warningItem);

    // One rail carries a row, so the list has one line a row, bottom row first.
    // Tiles in steps each hang on a short rail of their own (requested
    // 2026-12-07): the list has one line a size, and the sheet every rail.
    // Otherwise one rail carries a row; a row made flat all along hangs on
    // no rail, and its line says so (requested 2026-12-07).
    let rails = [];
    const pieces = wall && facts.rail && Array.isArray(facts.rail.pieces) && Array.isArray(facts.sizes);
    // Tiles that change size smoothly: only those standing on an upright edge
    // hang, each on a rail of its own, and the list names each of them
    // (requested 2026-12-07).
    const ownRails = wall && facts.rail && Array.isArray(facts.rail.pieces)
      && Number.isInteger(facts.rail.flat_tiles);
    if (ownRails) {
      rails = facts.rail.pieces.map((piece) => `${piece.tile}: a rail ${length(piece.width_fired)} long, `
        + `its top edge ${length(piece.top_edge_fired)} up the wall, ${length(piece.left_fired)} from its left edge`);
      if (facts.rail.flat_tiles > 0) {
        const count = facts.rail.flat_tiles;
        rails.push(`${count} other ${count === 1 ? "tile: a flat back" : "tiles: flat backs"}`);
      }
    } else if (pieces) {
      // A brick wall's half bricks are said at their own length (requested
      // 2026-12-07).
      const railLine = (size, number, [wide, tall], one, many) => {
        const tiles = `${number} ${number === 1 ? one : many} ${amount(wide)} × ${length(tall)}`;
        const each = number === 1 ? "" : " each";
        return size.hung
          ? `${tiles}: a rail ${length(wide)} long${each}, its top edge ${length(size.rail_up_fired)} up the tile`
          : `${tiles}: flat backs`;
      };
      rails = facts.sizes.flatMap((size) => {
        // A brick wall's sizes say how many of them are half bricks.
        if (!Number.isInteger(size.halves)) return [railLine(size, size.count, size.tile_fired, "tile", "tiles")];
        const halves = size.halves;
        const whole = size.count - halves;
        const lines = whole ? [railLine(size, whole, size.tile_fired, "brick", "bricks")] : [];
        return halves ? [...lines, railLine(size, halves, size.half_fired, "half brick", "half bricks")] : lines;
      });
    } else if (wall && facts.rail && Array.isArray(facts.rail.top_edges_fired)) {
      rails = facts.rail.top_edges_fired.map(
        (edge, row) => `Row ${row + 1}: ${Number.isFinite(edge) ? length(edge) : "needs no rail"}`,
      );
    }
    say("#tessRailHint", ownRails ? RAIL_OWN_HINT : pieces ? RAIL_PIECES_HINT : MARKUP.railHint);
    hide("#tessRailSection", !rails.length);
    list("#tessRailList", rails, (words) => line("li", words));

    // The wall is drawn last, so nothing above waits on it.
    if (wall) drawWall(plan);
    if (shows === "solid") drawSolid();
    if (shows === "outline") drawOutline();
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
    drawGrowPoint();
    drawTurns();
  }

  // Each weave on the wall that Rotate turns (requested 2026-12-07), as it
  // shows: its name and turn, while it lays ridges. A weave switched off,
  // with no Amplitude, or with a flat wave lays none, so it has no line.
  function turnedWeaves(pattern) {
    if (!pattern || !pattern.settings) return [];
    const flat = (wave) => !Array.isArray(wave) || !wave.length
      || wave.every((point) => Number(point && point.value) === Number(wave[0] && wave[0].value));
    const weaves = [
      { settings: pattern.settings, wave: pattern.wave },
      ...(pattern.extra_weaves || []).map((entry) => ({ settings: entry && entry.settings, wave: entry && entry.wave })),
    ];
    return weaves
      .map(({ settings, wave }, index) => ({ settings, wave, name: `Weave ${index + 1}` }))
      .filter(({ settings, wave }) => settings
        && settings.wave_on !== false
        && Number(settings.amplitude) > 0
        && !flat(wave)
        && Number.isFinite(Number(settings.rotate_deg))
        && Number(settings.rotate_deg) !== 0)
      .map(({ settings, name }) => ({ name, turn: Number(settings.rotate_deg) }));
  }

  // Rotate shown on the wall (requested 2026-12-07): a dashed line through
  // the wall's middle, the point a weave turns about, along the way its
  // ridges lie, ending at the wall's edges. It lies under the tiles' names,
  // so a name on the line still reads, and its words sit above the wall,
  // where no tile's name is. The picture under it already shows the ridges.
  function drawTurns() {
    const plan = S.plan;
    const drawing = $("#tessWallGrid svg");
    const caption = $("#tessTurnCaption");
    // The weaves the wall on screen was planned with, so the line always
    // matches the picture under it; none while the wall lays no pattern.
    const turns = drawing && plan && plan.ok && gridPlan === plan && plan.pattern && plan.request
      ? turnedWeaves(plan.request.pattern)
      : [];
    if (caption) {
      caption.textContent = turnCaption(turns);
      hide("#tessTurnCaption", !turns.length);
    }
    if (!drawing) return;
    let group = drawing.querySelector(".tess-turn");
    if (!turns.length) {
      if (group) group.replaceChildren();
      return;
    }
    if (!group) {
      group = shape("g", { class: "tess-turn" });
      drawing.insertBefore(group, drawing.querySelector(".tess-tile-name"));
    }
    const [wide, tall] = plan.facts.wall_fired;
    const middle = [wide / 2, tall / 2];
    const scale = pixelsPerMm();
    const marks = turns.map(({ turn }) => {
      // Up the wall is up the drawing's page, so a turn counter-clockwise as
      // the wall hangs rises to the right.
      const along = [Math.cos((turn * Math.PI) / 180), -Math.sin((turn * Math.PI) / 180)];
      // As far as the wall's nearer edges, each way from the middle.
      const reach = Math.min(
        Math.abs(along[0]) > 1e-9 ? wide / 2 / Math.abs(along[0]) : Infinity,
        Math.abs(along[1]) > 1e-9 ? tall / 2 / Math.abs(along[1]) : Infinity,
      );
      return shape("line", {
        class: "tess-turn-line",
        x1: at(middle[0] - along[0] * reach),
        y1: at(middle[1] - along[1] * reach),
        x2: at(middle[0] + along[0] * reach),
        y2: at(middle[1] + along[1] * reach),
      });
    });
    marks.push(shape("circle", {
      class: "tess-turn-dot",
      cx: at(middle[0]),
      cy: at(middle[1]),
      r: at(scale > 0 ? 4 / scale : wide / 150),
    }));
    group.replaceChildren(...marks);
  }

  // The words over the wall for its turned weaves: which way each one's
  // ridges lie, as its dashed line shows them.
  function turnCaption(turns) {
    const degrees = (turn) => `${Math.round(turn * 10) / 10}°`;
    if (!turns.length) return "";
    if (turns.length === 1) {
      return `${turns[0].name}'s ridges run along the dashed line, turned ${degrees(turns[0].turn)}.`;
    }
    const each = turns.map(({ name, turn }) => `${name} turned ${degrees(turn)}`).join(", ");
    return `The ridges run along the dashed lines: ${each}.`;
  }

  // The point the biggest tiles grow around, with the ring where the
  // smallest start (in steps, with a dashed ring where each size gives way to
  // the next) or where tiles are small again (smoothly). While the point or
  // the ring moves, the tiles worked out on the page are drawn under them.
  // Drawn on the wall only, over the tiles; the 3D view shows the tiles alone.
  function drawGrowPoint() {
    const plan = S.plan;
    const drawing = $("#tessWallGrid svg");
    if (!drawing) return;
    let group = drawing.querySelector(".tess-grow");
    const point = S.job.grow_point;
    const wanted = plan && plan.ok && gridPlan === plan && pointed(S.job) && point;
    if (!wanted) {
      if (group) group.replaceChildren();
      return;
    }
    if (!group) {
      group = shape("g", { class: "tess-grow" });
      drawing.append(group);
    }
    const [wide, tall] = plan.facts.wall_fired;
    const scale = pixelsPerMm();
    const x = point[0] * wide;
    const y = tall - point[1] * tall;
    const reach = point[2] * wide;
    const marks = [];
    const live = pointDrag && pointDrag.live ? pointDrag.live : null;
    if (live && live.tiles.length) {
      const d = live.tiles.map((outline) => outline
        .map(([u, v], index) => `${index ? "L" : "M"}${at(u)} ${at(tall - v)}`).join("") + "Z").join("");
      marks.push(shape("path", { class: "tess-grow-live", d }));
    }
    if (inSteps(S.job)) {
      const sizes = stepsCount(plan);
      for (let step = 1; step < sizes - 1; step += 1) {
        marks.push(shape("circle", {
          class: "tess-grow-step", cx: at(x), cy: at(y), r: at((reach * step) / (sizes - 1)),
        }));
      }
    }
    marks.push(shape("circle", { class: "tess-grow-ring", cx: at(x), cy: at(y), r: at(reach) }));
    marks.push(shape("circle", {
      class: S.dotChosen ? "tess-grow-dot is-chosen" : "tess-grow-dot",
      cx: at(x),
      cy: at(y),
      r: at(scale > 0 ? 6 / scale : wide / 100),
    }));
    group.replaceChildren(...marks);
  }

  // How many sizes a wall in steps is worked out with: as typed, or the most
  // that print, which a plan in steps gives.
  function stepsCount(plan) {
    if (Number.isInteger(S.job.sizes)) return S.job.sizes;
    const most = plan && plannedInSteps(plan.facts) ? Number(plan.facts.sizes_most) : NaN;
    if (Number.isInteger(most) && most >= 1) return most;
    return plan && plan.facts ? mostSizes(fullJob(), plan.facts.wall_fired) : 1;
  }

  // The most sizes, at most four, whose smallest tile still prints on the
  // chosen edge: four coils along its layers and four layers up, printed.
  // The page's copy of clayline.graded_tiles.most_sizes.
  function mostSizes(job, wall) {
    const [wide, tall] = wall;
    const grow = 1 / (1 - (Number(job.shrinkage_percent) || 0) / 100);
    const gap = Math.max(0, Number(job.joint_mm) || 0);
    const pitchU = (wide + gap) / job.columns;
    const pitchV = (tall + gap) / job.rows;
    const upright = job.stand_on === "bottom" || job.stand_on === "top";
    let sizes = 1;
    for (let depth = 1; depth < 4; depth += 1) {
      const width = (pitchU / 2 ** depth - gap) * grow;
      const height = (pitchV / 2 ** depth - gap) * grow;
      const prints = (long, tall) => {
        const [along, rise] = upright ? [long, tall] : [tall, long];
        return along >= 4 * job.coil_mm - 1e-9 && rise >= 4 * job.layer_mm - 1e-9;
      };
      if (!prints(width, height)) break;
      // Level bricks split into courses with half bricks in them.
      if (job.shape === "brick" && !prints((pitchU / 2 ** (depth + 1) - gap) * grow, height)) break;
      sizes = depth + 1;
    }
    return sizes;
  }

  // A tile's size as one number: about how wide it is, its two sides averaged.
  const meanSide = (pair) => (Array.isArray(pair) && pair.length === 2 ? (pair[0] + pair[1]) / 2 : NaN);
  function smoothWords(biggest, smallest, tiles) {
    return `Biggest ${length(biggest)} · smallest on this wall ${length(smallest)} · ${count(tiles, "tile")}`;
  }

  // Tiles in steps, worked out on the page while the point or the ring moves:
  // the page's copy of clayline.graded_tiles.split_depths and its balance
  // (docs/plan-shaped-tiles.md, section 9.2), pinned to it by a test. Every
  // length is the wall's, fired: the split is the same at any scale. Gives
  // each tile as [level, gx, gy], counted in tiles of its own size from the
  // wall's bottom left, or null when there is nothing to work out.
  function stepsLeaves(job, wall, sizes) {
    const point = job.grow_point;
    const [wide, tall] = wall;
    if (!point || !(sizes >= 1) || !(point[2] > 0) || !(job.columns >= 1 && job.rows >= 1)) return null;
    const gap = Math.max(0, Number(job.joint_mm) || 0);
    const pitchU = (wide + gap) / job.columns;
    const pitchV = (tall + gap) / job.rows;
    const deepest = sizes - 1;
    const fine = 2 ** deepest;
    const px = point[0] * wide;
    const py = point[1] * tall;
    const reach = point[2] * wide;
    // The big tile the point is on: in a gap the nearest, the lower one on a
    // tie, then the left.
    let best = null;
    for (let row = 0; row < job.rows; row += 1) {
      const bottom = row * pitchV;
      const dv = Math.max(bottom - py, 0, py - (bottom + pitchV - gap));
      for (let column = 0; column < job.columns; column += 1) {
        const left = column * pitchU;
        const du = Math.max(left - px, 0, px - (left + pitchU - gap));
        const far = Math.hypot(du, dv);
        if (best === null || far < best[0] - 1e-9) best = [far, row, column];
      }
    }
    const rows = job.rows * fine;
    const columns = job.columns * fine;
    if (rows * columns > 4000000) return null;
    const depth = new Int16Array(rows * columns);
    const cap = new Int16Array(rows * columns).fill(deepest);
    const fill = (array, top, left, size, value, least = false) => {
      for (let y = top; y < top + size; y += 1) {
        for (let x = left; x < left + size; x += 1) {
          const at = y * columns + x;
          array[at] = least ? Math.min(array[at], value) : value;
        }
      }
    };
    fill(cap, best[1] * fine, best[2] * fine, fine, 0);
    for (let level = 0; level < deepest; level += 1) {
      const block = 2 ** (deepest - level);
      const across = pitchU / 2 ** level;
      const up = pitchV / 2 ** level;
      for (let gy = 0; gy < rows / block; gy += 1) {
        for (let gx = 0; gx < columns / block; gx += 1) {
          const at = gy * block * columns + gx * block;
          if (depth[at] !== level || cap[at] <= level) continue;
          const far = Math.hypot(gx * across + (across - gap) / 2 - px, gy * up + (up - gap) / 2 - py);
          const asked = Math.min(deepest, Math.floor((far * deepest) / reach + 1e-9));
          if (asked > level) fill(depth, gy * block, gx * block, block, level + 1);
        }
      }
    }
    // No tile shares a side with one two sizes smaller: the coarser is split
    // while it may be, or else the finer is joined back into its quarter.
    let settled = deepest === 0;
    for (let turn = 0; turn < 100000 && !settled; turn += 1) {
      const pairs = [];
      for (let y = 0; y < rows; y += 1) {
        for (let x = 0; x < columns; x += 1) {
          const here = depth[y * columns + x];
          if (x + 1 < columns) {
            const there = depth[y * columns + x + 1];
            if (here - there >= 2) pairs.push([y, x + 1, y, x]);
            else if (there - here >= 2) pairs.push([y, x, y, x + 1]);
          }
          if (y + 1 < rows) {
            const there = depth[(y + 1) * columns + x];
            if (here - there >= 2) pairs.push([y + 1, x, y, x]);
            else if (there - here >= 2) pairs.push([y, x, y + 1, x]);
          }
        }
      }
      if (!pairs.length) {
        settled = true;
        break;
      }
      const splits = new Map();
      pairs.forEach(([cy, cx]) => {
        const coarse = depth[cy * columns + cx];
        const size = 2 ** (deepest - coarse);
        const top = cy - (cy % size);
        const left = cx - (cx % size);
        let least = Infinity;
        for (let y = top; y < top + size; y += 1) {
          for (let x = left; x < left + size; x += 1) least = Math.min(least, cap[y * columns + x]);
        }
        if (least > coarse) splits.set(`${top},${left},${coarse}`, [top, left, coarse]);
      });
      if (splits.size) {
        splits.forEach(([top, left, coarse]) => fill(depth, top, left, 2 ** (deepest - coarse), coarse + 1));
        continue;
      }
      const joins = new Map();
      pairs.forEach(([, , fy, fx]) => {
        const parent = depth[fy * columns + fx] - 1;
        const size = 2 ** (deepest - parent);
        joins.set(`${fy - (fy % size)},${fx - (fx % size)},${parent}`, [fy - (fy % size), fx - (fx % size), parent]);
      });
      joins.forEach(([top, left, parent]) => {
        const size = 2 ** (deepest - parent);
        fill(depth, top, left, size, parent, true);
        fill(cap, top, left, size, parent, true);
      });
    }
    if (!settled) return null;
    const leaves = [];
    for (let level = 0; level <= deepest; level += 1) {
      const block = 2 ** (deepest - level);
      for (let gy = 0; gy < rows / block; gy += 1) {
        for (let gx = 0; gx < columns / block; gx += 1) {
          if (depth[gy * block * columns + gx * block] === level) leaves.push([level, gx, gy]);
        }
      }
    }
    return leaves;
  }

  // Level bricks in steps, worked out on the page while the point or the
  // ring moves: the page's copy of clayline.graded_tiles.brick_depths, its
  // balance and brick_leaves (docs/plan-shaped-tiles.md, section 9.2),
  // pinned to them by a test. Worked on a raster: a column is half a brick
  // at the smallest size, a row one course there. Gives each brick as
  // { level, course, start, end } on the raster, with the raster's size in
  // the wall's fired mm, or null when there is nothing to work out.
  function brickLeaves(job, wall, sizes) {
    const point = job.grow_point;
    const [wide, tall] = wall;
    if (!point || !(sizes >= 1) || !(point[2] > 0) || !(job.columns >= 1 && job.rows >= 1)) return null;
    const gap = Math.max(0, Number(job.joint_mm) || 0);
    const pitchU = (wide + gap) / job.columns;
    const pitchV = (tall + gap) / job.rows;
    const deepest = sizes - 1;
    const rows = job.rows * 2 ** deepest;
    const columns = job.columns * 2 ** (deepest + 1);
    if (rows * columns > 4000000) return null;
    const across = pitchU / 2 ** (deepest + 1);
    const up = pitchV / 2 ** deepest;
    const px = point[0] * wide;
    const py = point[1] * tall;
    const reach = point[2] * wide;
    const depth = new Int16Array(rows * columns);
    const cap = new Int16Array(rows * columns).fill(deepest);
    const course = (level) => [2 ** (deepest + 1 - level), 2 ** (deepest - level)];
    const bricksAt = (level) => {
      const [long, high] = course(level);
      const half = long / 2;
      const count = Math.ceil((columns + half) / long);
      const found = [];
      for (let line = 0; line < rows / high; line += 1) {
        const offset = (line % 2) * half;
        const row = line * high * columns;
        for (let brick = 0; brick < count; brick += 1) {
          const first = brick * long - offset;
          const left = first >= 0 && first + half <= columns && depth[row + first] >= level;
          const right = first + half >= 0 && first + long <= columns && depth[row + first + half] >= level;
          if (!left && !right) continue;
          found.push({
            level, course: line, start: left ? first : first + half, end: right ? first + long : first + half,
          });
        }
      }
      return found;
    };
    const holding = (level, y, x) => {
      const [long, high] = course(level);
      const half = long / 2;
      const line = Math.floor(y / high);
      const offset = (line % 2) * half;
      const first = Math.floor((x + offset) / long) * long - offset;
      const row = line * high * columns;
      const halves = [first, first + half].filter((a) => a >= 0 && a + half <= columns
        && ((a <= x && x < a + half) || depth[row + a] >= level));
      return { level, course: line, start: halves[0], end: halves[halves.length - 1] + half };
    };
    const put = (array, leaf, value, least) => {
      const [, high] = course(leaf.level);
      for (let y = leaf.course * high; y < (leaf.course + 1) * high; y += 1) {
        for (let x = leaf.start; x < leaf.end; x += 1) {
          const at = y * columns + x;
          array[at] = least ? Math.min(array[at], value) : value;
        }
      }
    };
    const capOf = (leaf) => {
      const [, high] = course(leaf.level);
      let least = Infinity;
      for (let y = leaf.course * high; y < (leaf.course + 1) * high; y += 1) {
        for (let x = leaf.start; x < leaf.end; x += 1) least = Math.min(least, cap[y * columns + x]);
      }
      return least;
    };
    // The brick the point is on never splits: in a gap the nearest, the lower
    // one on a tie, then the left.
    let best = null;
    bricksAt(0).forEach((leaf) => {
      const [, high] = course(0);
      const left = leaf.start * across;
      const right = leaf.end * across - gap;
      const bottom = leaf.course * high * up;
      const top = (leaf.course + 1) * high * up - gap;
      const far = Math.hypot(Math.max(left - px, 0, px - right), Math.max(bottom - py, 0, py - top));
      if (best === null || far < best[0] - 1e-9) best = [far, leaf];
    });
    put(cap, best[1], 0, false);
    for (let level = 0; level < deepest; level += 1) {
      const [, high] = course(level);
      bricksAt(level).forEach((leaf) => {
        let least = Infinity;
        for (let x = leaf.start; x < leaf.end; x += 1) least = Math.min(least, cap[leaf.course * high * columns + x]);
        if (least <= level) return;
        const middleU = ((leaf.start + leaf.end) * across) / 2 - gap / 2;
        const middleV = ((2 * leaf.course + 1) * high * up) / 2 - gap / 2;
        const far = Math.hypot(middleU - px, middleV - py);
        if (Math.min(deepest, Math.floor((far * deepest) / reach + 1e-9)) > level) put(depth, leaf, level + 1, false);
      });
    }
    let settled = deepest === 0;
    for (let turn = 0; turn < 100000 && !settled; turn += 1) {
      const pairs = [];
      for (let y = 0; y < rows; y += 1) {
        for (let x = 0; x < columns; x += 1) {
          const here = depth[y * columns + x];
          if (x + 1 < columns) {
            const there = depth[y * columns + x + 1];
            if (here - there >= 2) pairs.push([y, x + 1, y, x]);
            else if (there - here >= 2) pairs.push([y, x, y, x + 1]);
          }
          if (y + 1 < rows) {
            const there = depth[(y + 1) * columns + x];
            if (here - there >= 2) pairs.push([y + 1, x, y, x]);
            else if (there - here >= 2) pairs.push([y, x, y + 1, x]);
          }
        }
      }
      if (!pairs.length) {
        settled = true;
        break;
      }
      const splits = new Map();
      pairs.forEach(([cy, cx]) => {
        const leaf = holding(depth[cy * columns + cx], cy, cx);
        if (capOf(leaf) > leaf.level) splits.set(`${leaf.level},${leaf.course},${leaf.start}`, leaf);
      });
      if (splits.size) {
        splits.forEach((leaf) => put(depth, leaf, leaf.level + 1, false));
        continue;
      }
      const joins = new Map();
      pairs.forEach(([, , fy, fx]) => {
        const leaf = holding(depth[fy * columns + fx] - 1, fy, fx);
        joins.set(`${leaf.level},${leaf.course},${leaf.start}`, leaf);
      });
      joins.forEach((leaf) => {
        put(depth, leaf, leaf.level, true);
        put(cap, leaf, leaf.level, true);
      });
    }
    if (!settled) return null;
    const leaves = [];
    for (let level = 0; level <= deepest; level += 1) {
      const [, high] = course(level);
      bricksAt(level).forEach((leaf) => {
        if (depth[leaf.course * high * columns + leaf.start] === level) leaves.push(leaf);
      });
    }
    return { leaves, across, up, course };
  }

  // The push that makes tiles change size smoothly: the page's copy of
  // clayline.smooth_tiles.field and warp (docs/plan-shaped-tiles.md, section
  // 9.3), pinned to them by a test. Every length is the wall's, fired: the
  // push is the same at any scale. Null when the smallest tile is no smaller
  // than the biggest.
  function smoothField(job, wall) {
    const point = job.grow_point;
    const [wide, tall] = wall;
    if (!point || !(point[2] > 0) || !(job.columns >= 1 && job.rows >= 1)) return null;
    const gap = Math.max(0, Number(job.joint_mm) || 0);
    const pitchU = (wide + gap) / job.columns;
    const pitchV = (tall + gap) / job.rows;
    const smallest = job.smallest_mm === null || job.smallest_mm === undefined
      ? (pitchU - gap) / 2
      : job.smallest_mm;
    if (!(smallest > 0) || smallest > pitchU - gap + 1e-9) return null;
    const big = pitchU / (smallest + gap);
    const ring = point[2] * wide;
    return {
      px: point[0] * wide,
      py: point[1] * tall,
      big,
      reach: (2 * ring) / (big + 1),
      pitchU: pitchU / big,
      pitchV: pitchV / big,
    };
  }

  function smoothWarp(field, u, v) {
    const du = u - field.px;
    const dv = v - field.py;
    const r = Math.hypot(du, dv);
    const t = Math.min(r / field.reach, 1);
    const pushed = t - t ** 3 + t ** 4 / 2;
    const scale = r > 0 ? 1 + ((field.big - 1) * field.reach * pushed) / r : field.big;
    return [field.px + scale * du, field.py + scale * dv];
  }

  // A convex outline cut to the wall.
  function onWall(points, wide, tall) {
    let kept = points;
    [[1, 0, 0], [-1, 0, wide], [0, 1, 0], [0, -1, tall]].forEach(([a, b, c]) => {
      const inside = (point) => a * point[0] + b * point[1] + (a < 0 || b < 0 ? c : -c);
      const next = [];
      kept.forEach((point, index) => {
        const after = kept[(index + 1) % kept.length];
        const d0 = inside(point);
        const d1 = inside(after);
        if (d0 >= 0) next.push(point);
        if ((d0 >= 0) !== (d1 >= 0)) {
          const share = d0 / (d0 - d1);
          next.push([point[0] + (after[0] - point[0]) * share, point[1] + (after[1] - point[1]) * share]);
        }
      });
      kept = next;
    });
    return kept;
  }

  const areaOf = (points) => Math.abs(points.reduce((sum, [x1, y1], index) => {
    const [x2, y2] = points[(index + 1) % points.length];
    return sum + x1 * y2 - x2 * y1;
  }, 0)) / 2;

  // The tiles worked out on the page while the point or the ring moves, and
  // the readout that goes with them: in steps, the real split; smoothly, the
  // pushed grid cut to the wall, before part tiles at its edges are joined.
  // Null when there is nothing to work out.
  function liveTiles(job, wall, sizes) {
    const [wide, tall] = wall;
    const gap = Math.max(0, Number(job.joint_mm) || 0);
    if (inSteps(job) && job.shape === "brick") {
      const split = brickLeaves(job, wall, sizes);
      if (!split) return null;
      const pitchU = (wide + gap) / job.columns;
      const pitchV = (tall + gap) / job.rows;
      const levels = new Set(split.leaves.map((leaf) => leaf.level));
      const smallest = Math.max(...levels);
      const over = split.leaves.length > MOST_TILES;
      const share = 2 ** smallest;
      const words = levels.size === 1
        ? `${count(split.leaves.length, "tile")} · each ${size([pitchU - gap, pitchV - gap])} fired`
        : `${count(split.leaves.length, "tile")} in ${levels.size} sizes · ${size([pitchU - gap, pitchV - gap])}`
          + ` down to ${size([pitchU / share - gap, pitchV / share - gap])} fired`;
      const tiles = over ? [] : split.leaves.map((leaf) => {
        const [, high] = split.course(leaf.level);
        const left = leaf.start * split.across;
        const bottom = leaf.course * high * split.up;
        const right = leaf.end * split.across - gap;
        const top = bottom + high * split.up - gap;
        return [[left, bottom], [right, bottom], [right, top], [left, top]];
      });
      return { words: over ? `${words} · at most ${count(MOST_TILES, "tile")}` : words, over, tiles };
    }
    if (inSteps(job)) {
      const leaves = stepsLeaves(job, wall, sizes);
      if (!leaves) return null;
      const pitchU = (wide + gap) / job.columns;
      const pitchV = (tall + gap) / job.rows;
      const levels = new Set(leaves.map(([level]) => level));
      const smallest = Math.max(...levels);
      const over = leaves.length > MOST_TILES;
      const share = 2 ** smallest;
      const words = levels.size === 1
        ? `${count(leaves.length, "tile")} · each ${size([pitchU - gap, pitchV - gap])} fired`
        : `${count(leaves.length, "tile")} in ${levels.size} sizes · ${size([pitchU - gap, pitchV - gap])} down to `
          + `${size([pitchU / share - gap, pitchV / share - gap])} fired`;
      const tiles = over ? [] : leaves.map(([level, gx, gy]) => {
        const across = pitchU / 2 ** level;
        const up = pitchV / 2 ** level;
        const left = gx * across;
        const bottom = gy * up;
        return [[left, bottom], [left + across - gap, bottom], [left + across - gap, bottom + up - gap],
          [left, bottom + up - gap]];
      });
      return { words: over ? `${words} · at most ${count(MOST_TILES, "tile")}` : words, over, tiles };
    }
    if (!inSmooth(job)) return null;
    const field = smoothField(job, wall);
    if (!field) return null;
    const first = (from, pitch) => Math.floor((0 - from) / pitch - 0.5) - 1;
    const last = (from, pitch, far) => Math.ceil((far - from) / pitch + 0.5) + 1;
    const [i0, i1] = [first(field.px, field.pitchU), last(field.px, field.pitchU, wide)];
    const [j0, j1] = [first(field.py, field.pitchV), last(field.py, field.pitchV, tall)];
    if ((i1 - i0 + 1) * (j1 - j0 + 1) > 4 * MOST_TILES) {
      return { words: `More than ${count(MOST_TILES, "tile")}`, over: true, tiles: [] };
    }
    const corners = [];
    for (let j = j0; j <= j1 + 1; j += 1) {
      const row = [];
      for (let i = i0; i <= i1 + 1; i += 1) {
        row.push(smoothWarp(field, field.px + (i - 0.5) * field.pitchU, field.py + (j - 0.5) * field.pitchV));
      }
      corners.push(row);
    }
    const tiles = [];
    let biggest = -Infinity;
    let smallest = Infinity;
    for (let j = 0; j <= j1 - j0; j += 1) {
      for (let i = 0; i <= i1 - i0; i += 1) {
        const quad = [corners[j][i], corners[j][i + 1], corners[j + 1][i + 1], corners[j + 1][i]];
        const kept = onWall(quad, wide, tall);
        if (kept.length < 3 || areaOf(kept) < 1e-6) continue;
        tiles.push(kept);
        if (areaOf(kept) < areaOf(quad) - 1e-6) continue;
        // A whole tile's size: its four sides averaged, less the gap.
        const sides = quad.map(([x1, y1], index) => {
          const [x2, y2] = quad[(index + 1) % 4];
          return Math.hypot(x2 - x1, y2 - y1);
        });
        const mean = (sides[0] + sides[1] + sides[2] + sides[3]) / 4 - gap;
        biggest = Math.max(biggest, mean);
        smallest = Math.min(smallest, mean);
      }
    }
    const over = tiles.length > MOST_TILES;
    let words = Number.isFinite(biggest)
      ? smoothWords(biggest, smallest, tiles.length)
      : count(tiles.length, "tile");
    if (over) words += ` · at most ${count(MOST_TILES, "tile")}`;
    return { words, over, tiles: over ? [] : tiles };
  }

  // How many screen pixels one of the wall's millimetres takes on the wall view.
  function pixelsPerMm() {
    const plan = S.plan;
    const box = $("#tessWallGrid").getBoundingClientRect();
    if (!plan || !plan.facts || !(box.width > 0)) return 0;
    return box.width / plan.facts.wall_fired[0];
  }

  // A pointer's place on the wall, fired millimetres from its bottom left.
  function wallPlace(event) {
    const plan = S.plan;
    const box = $("#tessWallGrid").getBoundingClientRect();
    if (!plan || !plan.facts || !(box.width > 0 && box.height > 0)) return null;
    const [wide, tall] = plan.facts.wall_fired;
    return {
      x: ((event.clientX - box.left) / box.width) * wide,
      y: (1 - (event.clientY - box.top) / box.height) * tall,
      wide,
      tall,
      scale: box.width / wide,
    };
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

  // What the plan says of a tile that may sag as it prints, or null for one
  // that holds (requested 2026-12-07).
  function sagOf(plan, tile) {
    if (!plan || !Array.isArray(plan.sag) || !tile) return null;
    return plan.sag.find((each) => each.row === tile.row && each.column === tile.column) || null;
  }

  // A tile's name on the wall, from its row and column.
  const tileName = (plan, tile) => (plan.names[tile.row] ? plan.names[tile.row][tile.column] || "" : "");

  // A shaped wall's tile, as the plan lists it, or null on a wall of rectangles.
  function shapedTile(plan, tile) {
    if (!plan || !plan.tiles || !plan.tiles.length || !tile) return null;
    return plan.tiles.find((each) => each.row === tile.row && each.column === tile.column) || null;
  }

  // One tile's outline as a path in the drawing, which runs down from the top.
  const outlinePath = (tile, tall) => tile.outline_mm
    .map(([x, y], index) => `${index ? "L" : "M"}${at(x)} ${at(tall - y)}`).join("") + "Z";

  // A wall of bricks: one closed outline for each tile, its name at its middle.
  function drawShapedGrid(plan, wide, tall) {
    const drawing = shape("svg", {
      viewBox: `0 0 ${at(wide)} ${at(tall)}`,
      preserveAspectRatio: "none",
      "aria-hidden": "true",
    });
    hoverMark = shape("path", { class: "tess-tile-hover", visibility: "hidden" });
    chosenMark = shape("path", { class: "tess-tile-chosen", visibility: "hidden" });
    const outlines = plan.tiles.map((tile) => outlinePath(tile, tall)).join("");
    // A wall cut by an outline shows it, and the wall outside it greyed.
    drawing.append(
      ...outlineOver(plan, wide, tall),
      shape("path", { class: "tess-gap-lines", d: outlines }),
    );
    const sagging = plan.sag.map((tile) => shapedTile(plan, tile)).filter(Boolean)
      .map((tile) => outlinePath(tile, tall)).join("");
    if (sagging) drawing.append(shape("path", { class: "tess-tile-sag", d: sagging }));
    drawing.append(hoverMark, chosenMark);
    if (plan.tiles.length <= MOST_NAMED_TILES) {
      const letters = plan.tiles.reduce((most, tile) => Math.max(most, String(tile.name).length), 1);
      const [tileWide, tileTall] = plan.facts.tile_fired;
      const most = Math.min(tileTall * 0.26, (tileWide * 0.82) / (letters * 0.62), wide / 45, tall / 24);
      // Tiles in steps or changing size smoothly are of many sizes, and so
      // are the pieces an outline cuts: each name fits its own tile.
      const graded = plannedPointed(plan.facts) || Boolean(plan.outline);
      plan.tiles.forEach((tile) => {
        const own = String(tile.name).length;
        const height = graded
          ? Math.min(most, tile.h_mm * 0.26, (tile.w_mm * 0.82) / (own * 0.62))
          : most;
        const words = shape("text", {
          class: "tess-tile-name",
          x: at(tile.label_mm[0]),
          y: at(tall - tile.label_mm[1]),
          "font-size": at(height),
          "stroke-width": at(height * 0.22),
        });
        words.textContent = tile.name;
        drawing.append(words);
      });
    }
    if (plannedPointed(plan.facts)) drawing.append(shape("g", { class: "tess-grow" }));
    $("#tessWallGrid").replaceChildren(drawing);
  }

  function drawGrid(plan, wide, tall) {
    if (plan.tiles && plan.tiles.length) {
      drawShapedGrid(plan, wide, tall);
      return;
    }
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
    drawing.append(shape("path", { class: "tess-gap-lines", d: gaps }));
    // Each tile that may sag, a red hue over its own clay (requested 2026-12-07).
    const sagging = plan.sag
      .filter((tile) => tile.row < rows && tile.column < columns)
      .map((tile) => `M${at(tile.column * across)} ${at(tall - (tile.row * up + tileTall))}`
        + `h${at(tileWide)}v${at(tileTall)}h${at(-tileWide)}Z`)
      .join("");
    if (sagging) drawing.append(shape("path", { class: "tess-tile-sag", d: sagging }));
    drawing.append(hoverMark, chosenMark);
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
    // A tile that may sag says why while the pointer is over it (requested 2026-12-07).
    const grid = $("#tessWallGrid");
    const sagging = sagOf(plan, S.hover);
    const told = sagging ? `Tile ${sagging.name || tileName(plan, S.hover)}: ${sagging.says}` : "";
    if (told && grid.getAttribute("title") !== told) grid.setAttribute("title", told);
    else if (!told && grid.getAttribute("title") !== null) grid.removeAttribute("title");
    const { tall, across, up, tileWide, tileTall } = layout(plan);
    // Each mark frames the tile's own clay, not the gap beside it.
    [[hoverMark, S.hover], [chosenMark, S.selected]].forEach(([mark, tile]) => {
      if (!mark) return;
      if (!tile) {
        mark.setAttribute("visibility", "hidden");
        return;
      }
      const own = shapedTile(plan, tile);
      if (own) {
        mark.setAttribute("d", outlinePath(own, tall));
        mark.setAttribute("visibility", "visible");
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
    if (S.plan.tiles && S.plan.tiles.length) return shapedTileAt(S.plan.tiles, right, above);
    const column = Math.floor((right + gap / 2) / across);
    const row = Math.floor((above + gap / 2) / up);
    if (!Number.isInteger(column) || !Number.isInteger(row)) return null;
    return { row: clamp(row, 0, rows - 1), column: clamp(column, 0, columns - 1) };
  }

  // The brick under a point of the wall: the one whose outline holds it, or
  // in a joint the one whose middle is nearest.
  function shapedTileAt(tiles, x, y) {
    const inside = (outline) => {
      let holds = false;
      outline.forEach(([x1, y1], index) => {
        const [x2, y2] = outline[(index + 1) % outline.length];
        if ((y1 > y) !== (y2 > y) && x < ((x2 - x1) * (y - y1)) / (y2 - y1) + x1) holds = !holds;
      });
      return holds;
    };
    let found = tiles.find((tile) => inside(tile.outline_mm));
    if (!found) {
      let far = Infinity;
      tiles.forEach((tile) => {
        const here = Math.hypot(tile.label_mm[0] - x, tile.label_mm[1] - y);
        if (here < far) {
          far = here;
          found = tile;
        }
      });
    }
    return found ? { row: found.row, column: found.column } : null;
  }

  function pick(row, column) {
    const names = S.plan.names[row];
    const name = names ? names[column] : "";
    if (!name) return;
    S.selected = { row, column, name };
    if (S.dotChosen) {
      S.dotChosen = false;
      drawGrowPoint();
    }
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
    // A chosen dot takes the arrow keys (wirePoint).
    if (S.dotChosen && S.job.grow_point && pointed(S.job)) return;
    event.preventDefault();
    const { columns, rows } = S.plan.facts;
    const from = S.selected;
    if (!from) {
      pick(0, 0);
      return;
    }
    // Tiles in steps or changing size smoothly are of many sizes, and rows
    // bend around the big ones: the choice moves to the tile whose middle is
    // nearest in the arrow's direction (docs/plan-shaped-tiles.md, section 9.1).
    if (plannedPointed(S.plan.facts) && S.plan.tiles.length) {
      const near = nearestTile(S.plan.tiles, from, step);
      if (near) pick(near.row, near.column);
      return;
    }
    const row = clamp(from.row + step[0], 0, rows - 1);
    // A row of bricks may hold a part brick more than the next.
    const across = S.plan.names[row] ? S.plan.names[row].length : columns;
    pick(row, clamp(from.column + step[1], 0, across - 1));
  }

  // The tile whose middle is nearest the chosen one's in an arrow's direction,
  // within an eighth of a turn of it, those straight ahead before those to
  // the side; null at the wall's edge.
  // `step` is [up, across] as the arrow moves.
  function nearestTile(tiles, from, step) {
    const middle = (tile) => (Array.isArray(tile.label_mm) && tile.label_mm.length === 2
      ? tile.label_mm
      : tile.outline_mm.reduce((sum, [x, y]) => [sum[0] + x / tile.outline_mm.length, sum[1] + y / tile.outline_mm.length], [0, 0]));
    const here = tiles.find((tile) => tile.row === from.row && tile.column === from.column);
    if (!here) return null;
    const [hx, hy] = middle(here);
    const [dy, dx] = step;
    let best = null;
    tiles.forEach((tile) => {
      if (tile === here) return;
      const [x, y] = middle(tile);
      const ahead = (x - hx) * dx + (y - hy) * dy;
      if (ahead <= 1e-6) return;
      const aside = Math.abs((x - hx) * dy - (y - hy) * dx);
      // Only tiles within an eighth of a turn either side of the arrow.
      if (aside > ahead) return;
      const score = ahead + 2 * aside;
      if (best === null || score < best[0]) best = [score, tile];
    });
    return best ? best[1] : null;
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
      ...wallOnly(plan.request),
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
        // A one-line tile is one open line a layer: Mesh Mode turns off for
        // it what needs a closed loop, as its print files do (requested 2026-12-07).
        oneLine: Boolean(plan.facts && plan.facts.design === "line"),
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
      ...wallOnly(plan.request),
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
      // The wall saved, so its print files' figures go with it alone.
      asked: plan.asked,
    };
    S.saving = saving;
    S.note = null;
    // Only the newest save's print files give the exact figures.
    S.exact = null;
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
    // Every tile got its print file, so the line above Save into gives the
    // exact clay and printing time they add up to.
    const files = status.print_files;
    const clay = files && typeof files === "object" ? clayFrom(files.clay) : null;
    if (status.state === "finished" && clay && Array.isArray(files.without) && !files.without.length
      && clay.tiles === saving.total) {
      S.exact = { asked: saving.asked, clay, folder: saving.folder };
    }
    render();
  }

  // A few tiles are named; past that they are counted, and the sheet names them
  // all. A save cut short wrote no sheet, so there every one is named.
  function tilesNamed(names, every = false) {
    if (!every && names.length > MOST_NAMED_UNPRINTED) return "";
    if (names.length < 3) return names.join(" and ");
    return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
  }

  // The first reason a save gives for tiles without a print file: its sentence
  // and those of its tiles that are without one. Null when it gives none.
  function firstReason(reasons, without) {
    if (!Array.isArray(reasons)) return null;
    for (const reason of reasons) {
      if (!reason || typeof reason.sentence !== "string" || !reason.sentence.trim()) continue;
      const tiles = Array.isArray(reason.tiles)
        ? reason.tiles.map(String).filter((name) => without.includes(name))
        : [];
      if (tiles.length) return { sentence: reason.sentence.trim(), tiles };
    }
    return null;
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
    // Mesh Mode's own words for the first tiles it refused, when it said why
    // in words for the potter (requested 2026-12-07). They stand where the
    // line would send the potter to Mesh Mode to find out, and when they are
    // not the reason for every tile without, the others are sent there still.
    const reason = firstReason(report.reasons, without);
    const why = (ask) => {
      if (!reason) return ask;
      if (reason.tiles.length >= without.length) return reason.sentence;
      const those = tilesNamed(reason.tiles, cutShort) || `${reason.tiles.length} of them`;
      return `${reason.sentence} That is the reason for ${those}; `
        + "open the others in Mesh Mode to see why.";
    };
    let beside = "";
    let after = "";
    if (!without.length) {
      beside = one ? " and its print file" : " and their print files";
    } else if (without.length === 1 && (cutShort || saving.done > 1)) {
      after += ` ${without[0]} has no print file: ${why("open it in Mesh Mode to see why.")}`;
    } else if (without.length >= saving.done) {
      if (cutShort) {
        after += ` None of the ${saving.done} tiles saved has a print file: `
          + why("open one in Mesh Mode to see why.");
      } else {
        after += one
          ? ` Its print file could not be made: ${why("open it in Mesh Mode to see why.")}`
          : ` None of their print files could be made: ${why("open one in Mesh Mode to see why.")}`;
      }
    } else {
      const those = cutShort ? `the ${saving.done} tiles saved` : "them";
      after += ` ${without.length} of ${those} have no print file${listed(without)}: `
        + why("open one in Mesh Mode to see why.");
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

  // ------------------------------------------------------------ the outline
  // Requested 2026-12-07 (docs/plan-wall-outlines.md). A drawn outline is a
  // closed line of points, fired millimetres across and up from the wall's
  // bottom left, joined straight or by the smooth curve the tile maker cuts
  // by (wall_outlines.smooth_points).

  // How far, fired, a drawn outline started from a long line, such as the
  // sculpture's own outline or an SVG shape, may stray from that line: well
  // under a coil, so every point it keeps shapes what prints, however many.
  const THIN_MM = 1;
  // An oval to start from: this many points, smoothly curved.
  const OVAL_POINTS = 12;
  // The fewest points that make an outline.
  const LEAST_OUTLINE_POINTS = 3;
  // How many outline changes Undo can step back through.
  const MOST_OUTLINE_STEPS = 200;
  // How near, in screen pixels, a press has to be to a point to take hold of
  // it, or to the line to add a point there, and how large a point is drawn.
  const POINT_HOLD_PX = 10;
  const LINE_HOLD_PX = 8;
  const POINT_DRAWN_PX = 5;
  // What the line over the Outline view says.
  const OUTLINE_DRAWN_WORDS = "Click the line to add a point, drag a point to move it, and double-click "
    + "a point or press Delete to take it away.";
  const OUTLINE_START_WORDS = "Start from an oval, from this outline or from an SVG shape to shape the "
    + "outline by hand.";
  const OUTLINE_FEWEST = "An outline needs three points at least, so this one stays.";
  const SVG_NO_SHAPE = "That SVG has no closed shape in it. Choose one whose shape's line goes all the "
    + "way round.";
  const SVG_NOT_READ = "Clayline couldn't read that SVG. Choose another.";

  // The wall the outline is drawn on, fired: the job's own size, so the
  // Outline view stands even while the wall has a problem to fix there.
  function outlineWall() {
    const wide = S.job.wall_width_mm;
    const tall = S.relief ? wallHeight() : null;
    return wide > 0 && tall > 0 ? [wide, tall] : null;
  }

  // An oval filling the wall, through a few points from its right end round.
  function ovalPoints([wide, tall]) {
    return Array.from({ length: OVAL_POINTS }, (_, at) => {
      const turn = (2 * Math.PI * at) / OVAL_POINTS;
      return [(wide / 2) * (1 + Math.cos(turn)), (tall / 2) * (1 + Math.sin(turn))];
    });
  }

  // How far a point is from the straight line between two others.
  function awayFrom([x, y], [x1, y1], [x2, y2]) {
    const dx = x2 - x1;
    const dy = y2 - y1;
    const long = dx * dx + dy * dy;
    const along = long > 0 ? clamp(((x - x1) * dx + (y - y1) * dy) / long, 0, 1) : 0;
    return Math.hypot(x - (x1 + along * dx), y - (y1 + along * dy));
  }

  // A closed line kept to the points that shape it: every point left out
  // lies within `within` of the line through the points kept. Never thinned
  // further to a count, which would round off the shape the potter chose.
  function thinned(points, within = THIN_MM) {
    const count = points.length;
    if (count <= 4) return points.map(([x, y]) => [x, y]);
    const far = (from) => points.reduce((best, point, at) => (
      Math.hypot(point[0] - points[from][0], point[1] - points[from][1])
        > Math.hypot(points[best][0] - points[from][0], points[best][1] - points[from][1]) ? at : best
    ), from);
    const first = far(0);
    const second = far(first);
    const keep = new Uint8Array(count);
    keep[first] = 1;
    keep[second] = 1;
    const open = [[first, second], [second, first]];
    while (open.length) {
      const [from, to] = open.pop();
      let most = -1;
      let at = -1;
      for (let step = (from + 1) % count; step !== to; step = (step + 1) % count) {
        const away = awayFrom(points[step], points[from], points[to]);
        if (away > most) {
          most = away;
          at = step;
        }
      }
      if (at >= 0 && most > within) {
        keep[at] = 1;
        open.push([from, at], [at, to]);
      }
    }
    return points.filter((_, at) => keep[at]).map(([x, y]) => [x, y]);
  }

  // The outline the wall has now, as points to start a drawn one from.
  function outlineNowAsPoints(size) {
    const [wide, tall] = size;
    const kind = S.job.outline;
    if (kind === "oval") return { points: ovalPoints(size), smooth: true };
    const shares = kind === "relief" ? footprintOf() : null;
    if (shares) return { points: thinned(shares.map(([u, v]) => [u * wide, v * tall])), smooth: false };
    if (kind === "drawn" && S.job.outline_points) {
      return { points: S.job.outline_points.map(([x, y]) => [x, y]), smooth: Boolean(S.job.outline_smooth) };
    }
    return { points: [[0, 0], [wide, 0], [wide, tall], [0, tall]], smooth: false };
  }

  // A drawn outline keeps its place on the wall as a share of the wall's
  // width and height: a new width or height, or a quarter turn, stretches
  // it with the wall. Drawn chosen before there was a wall starts as an oval.
  function fitOutlineToWall() {
    const size = outlineWall();
    if (!size) return;
    const points = S.job.outline_points;
    if (!points) {
      if (S.job.outline !== "drawn") return;
      S.job.outline_points = ovalPoints(size);
      S.job.outline_smooth = true;
      S.outlineFor = size;
      return;
    }
    const was = S.outlineFor || size;
    S.outlineFor = size;
    if (was[0] === size[0] && was[1] === size[1]) return;
    S.job.outline_points = points.map(([x, y]) => [(x * size[0]) / was[0], (y * size[1]) / was[1]]);
  }

  // Undo and Redo step through the outline's changes while the Outline view
  // shows (requested 2026-12-07): each change made anywhere is one step, a
  // point dragged from where it was to where it was let go is one.
  const outlineSteps = { back: [], ahead: [] };
  function outlineNow() {
    return {
      outline: S.job.outline,
      points: S.job.outline_points ? S.job.outline_points.map(([x, y]) => [x, y]) : null,
      smooth: Boolean(S.job.outline_smooth),
      size: S.outlineFor ? [...S.outlineFor] : null,
    };
  }
  const sameOutline = (one, other) => JSON.stringify({ ...one, size: null })
    === JSON.stringify({ ...other, size: null });
  const syncHistory = () => window.claylineHistoryControls?.sync?.();

  // A change to the outline, from what it was before: whether there was one.
  function outlineChanged(before) {
    if (sameOutline(before, outlineNow())) return false;
    outlineSteps.back.push(before);
    if (outlineSteps.back.length > MOST_OUTLINE_STEPS) outlineSteps.back.shift();
    outlineSteps.ahead.length = 0;
    syncHistory();
    return true;
  }

  // An outline from a step put back, stretched to the wall as it is now.
  function putOutline(step) {
    const size = outlineWall();
    let points = step.points ? step.points.map(([x, y]) => [x, y]) : null;
    if (points && size && step.size) {
      points = points.map(([x, y]) => [(x * size[0]) / step.size[0], (y * size[1]) / step.size[1]]);
    }
    S.job.outline = step.outline;
    S.job.outline_points = points;
    S.job.outline_smooth = step.smooth;
    S.outlineFor = points ? size || step.size : null;
    S.outlinePicked = null;
    sizesLetGo();
  }

  function stepOutline(direction) {
    const from = direction === "redo" ? outlineSteps.ahead : outlineSteps.back;
    const to = direction === "redo" ? outlineSteps.back : outlineSteps.ahead;
    const step = from.pop();
    if (!step) return false;
    to.push(outlineNow());
    putOutline(step);
    S.outlineNote = "";
    showOutline();
    changed(true);
    syncHistory();
    return true;
  }

  // The header's Undo and Redo, the keys and the Mac app's Edit menu reach
  // the outline only while the Outline view shows, and never while a box is
  // being typed in: there the text keeps its own.
  function outlineUndoable() {
    if (!S.showing || S.look !== "outline") return false;
    const focused = document.activeElement;
    if (!focused) return true;
    if (focused.localName === "textarea") return false;
    return !(focused.localName === "input" && ["number", "text", "search"].includes(focused.type));
  }
  const undo = () => outlineUndoable() && stepOutline("undo");
  const redo = () => outlineUndoable() && stepOutline("redo");
  function historyState() {
    const able = outlineUndoable();
    return { canUndo: able && outlineSteps.back.length > 0, canRedo: able && outlineSteps.ahead.length > 0 };
  }

  // Every outline chosen under Wall comes through here. Drawn starts from
  // the outline the wall had, or from an oval on a rectangle wall, and opens
  // the Outline view to shape it in. Points drawn before are kept for it.
  function chooseOutline(kind) {
    if (!OUTLINES.includes(kind) || kind === S.job.outline) return;
    const before = outlineNow();
    const size = outlineWall();
    if (kind === "drawn" && !(S.job.outline_points && S.job.outline_points.length >= LEAST_OUTLINE_POINTS) && size) {
      const start = S.job.outline === "rectangle" ? { points: ovalPoints(size), smooth: true } : outlineNowAsPoints(size);
      S.job.outline_points = start.points;
      S.job.outline_smooth = start.smooth;
      S.outlineFor = size;
    }
    S.job.outline = kind;
    S.outlineNote = "";
    S.outlinePicked = null;
    outlineChanged(before);
    sizesLetGo();
    showOutline();
    if (kind === "drawn") pickLook("outline");
    changed(true);
  }

  // A relief with no outline of its own leaves Follow the relief for the
  // Rectangle.
  function outlineFollowsRelief() {
    if (S.job.outline === "relief" && !footprintOf()) S.job.outline = "rectangle";
  }

  // The outline the tiles were cut by, over the wall, and the wall outside
  // it greyed.
  function outlineOver(plan, wide, tall) {
    const cut = plan.outline;
    if (!cut) return [];
    const line = `${cut.points.map(([x, y], index) => `${index ? "L" : "M"}${at(x)} ${at(tall - y)}`).join("")}Z`;
    return [
      shape("path", { class: "tess-outline-outside", d: `M0 0H${at(wide)}V${at(tall)}H0Z${line}`, "fill-rule": "evenodd" }),
      shape("path", { class: "tess-outline-line", d: line }),
    ];
  }

  // The two points either side of the piece of a closed line that runs from
  // point `at` to the next, as the smooth curve reads them.
  const around = (points, at) => [-1, 0, 1, 2].map((shift) => points[(at + shift + points.length) % points.length]);

  // A point on the smooth curve between point `at` and the next, `t` of the
  // way along: the uniform Catmull-Rom curve the tile maker cuts by.
  function curveAt(points, at, t) {
    const [p0, p1, p2, p3] = around(points, at);
    const t2 = t * t;
    const t3 = t2 * t;
    return [0, 1].map((axis) => 0.5 * (
      2 * p1[axis]
      + (p2[axis] - p0[axis]) * t
      + (2 * p0[axis] - 5 * p1[axis] + 4 * p2[axis] - p3[axis]) * t2
      + (3 * p1[axis] - p0[axis] - 3 * p2[axis] + p3[axis]) * t3
    ));
  }

  // A drawn outline as a path in a drawing that runs down from the top. The
  // smooth curve between two points is exactly one cubic piece.
  function drawnPath(points, smooth, tall) {
    const place = ([x, y]) => `${at(x)} ${at(tall - y)}`;
    if (!smooth) return `${points.map((point, index) => `${index ? "L" : "M"}${place(point)}`).join("")}Z`;
    let path = `M${place(points[0])}`;
    points.forEach((_, index) => {
      const [p0, p1, p2, p3] = around(points, index);
      const first = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
      const second = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
      path += `C${place(first)} ${place(second)} ${place(p2)}`;
    });
    return `${path}Z`;
  }

  // The wall's outline as it stands now, as a path over the wall.
  function outlinePathNow([wide, tall]) {
    const kind = S.job.outline;
    const points = S.job.outline_points;
    if (kind === "drawn" && points && points.length >= LEAST_OUTLINE_POINTS) {
      return drawnPath(points, Boolean(S.job.outline_smooth), tall);
    }
    const shares = kind === "relief" ? footprintOf() : null;
    if (shares) return drawnPath(shares.map(([u, v]) => [u * wide, v * tall]), false, tall);
    if (kind === "oval") {
      const [rx, ry] = [at(wide / 2), at(tall / 2)];
      return `M${at(wide)} ${ry}A${rx} ${ry} 0 1 0 0 ${ry}A${rx} ${ry} 0 1 0 ${at(wide)} ${ry}Z`;
    }
    return `M0 0H${at(wide)}V${at(tall)}H0Z`;
  }

  // Where on a drawn outline a place on the wall is nearest: the piece of
  // the line it is beside (from point `after` to the next), the nearest
  // point on it, and how far away that is, fired.
  function nearestOnLine(points, smooth, [x, y]) {
    let best = { after: 0, at: points[0], away: Infinity };
    points.forEach((point, index) => {
      const pieces = smooth ? 24 : 1;
      let from = point;
      for (let step = 1; step <= pieces; step += 1) {
        const to = smooth ? curveAt(points, index, step / pieces) : points[(index + 1) % points.length];
        const dx = to[0] - from[0];
        const dy = to[1] - from[1];
        const long = dx * dx + dy * dy;
        const along = long > 0 ? clamp(((x - from[0]) * dx + (y - from[1]) * dy) / long, 0, 1) : 0;
        const near = [from[0] + along * dx, from[1] + along * dy];
        const away = Math.hypot(x - near[0], y - near[1]);
        if (away < best.away) best = { after: index, at: near, away };
        from = to;
      }
    });
    return best;
  }

  // The Outline view: the wall at its size, the picture of it when there is
  // one, the wall outside the outline greyed, and the outline, with a drawn
  // one's points to take hold of.
  function drawOutline() {
    const size = outlineWall();
    const edit = $("#tessOutlineEdit");
    const drawn = S.job.outline === "drawn" && Array.isArray(S.job.outline_points);
    const smooth = $("#tessOutlineSmooth");
    if (smooth.checked !== (drawn && Boolean(S.job.outline_smooth))) smooth.checked = drawn && Boolean(S.job.outline_smooth);
    able("#tessOutlineSmooth", drawn);
    able("#tessOutlineCurrent", S.job.outline !== "drawn" && Boolean(size));
    able("#tessOutlineOval", Boolean(size));
    able("#tessOutlineSvgButton", Boolean(size));
    say("#tessOutlineSays", outlineWords());
    if (!size) {
      edit.replaceChildren();
      return;
    }
    const [wide, tall] = size;
    const frame = $("#tessOutlineWall");
    const proportions = `--tess-wall-ratio: ${at(wide / tall)}`;
    if (frame.getAttribute("style") !== proportions) frame.setAttribute("style", proportions);
    const picture = $("#tessOutlinePicture");
    const shot = S.plan && S.plan.picture ? S.plan.picture : "";
    if (shot && picture.getAttribute("src") !== shot) picture.setAttribute("src", shot);
    hide("#tessOutlinePicture", !shot);
    const drawing = shape("svg", {
      viewBox: `0 0 ${at(wide)} ${at(tall)}`,
      preserveAspectRatio: "none",
      "aria-hidden": "true",
    });
    const line = outlinePathNow(size);
    drawing.append(
      shape("path", { class: "tess-outline-outside", d: `M0 0H${at(wide)}V${at(tall)}H0Z${line}`, "fill-rule": "evenodd" }),
      shape("path", { class: drawn ? "tess-outline-line is-drawn" : "tess-outline-line", d: line }),
    );
    if (drawn) {
      const box = edit.getBoundingClientRect();
      const scale = box.width > 0 ? box.width / wide : 0;
      const radius = scale > 0 ? POINT_DRAWN_PX / scale : wide / 120;
      S.job.outline_points.forEach(([x, y], index) => {
        drawing.append(shape("circle", {
          class: index === S.outlinePicked ? "tess-outline-point is-picked" : "tess-outline-point",
          cx: at(x),
          cy: at(tall - y),
          r: at(radius),
        }));
      });
    }
    edit.replaceChildren(drawing);
  }

  // The line over the Outline view: what to do there, what the last thing
  // done there had to say, or why the wall can't be made from the outline.
  function outlineWords() {
    if (S.outlineNote) return S.outlineNote;
    const plan = S.plan;
    if (plan && !plan.ok && plan.problems.length && plan.request.job.outline) return plan.problems.join(" ");
    if (S.job.outline === "drawn") return OUTLINE_DRAWN_WORDS;
    return OUTLINE_START_WORDS;
  }

  // Tiles an outline cuts don't change size smoothly, and bricks it cuts stay
  // one size, so the point is let go, as it is for a shape that can't take
  // it: every way an outline comes to cut the wall goes through here.
  function sizesLetGo() {
    const steps = S.job.tile_sizes === "steps" && !grades(S.job);
    const smooth = S.job.tile_sizes === "smooth" && !smooths(S.job);
    if (!steps && !smooth) {
      // Which sizes the outline greys, and why.
      showTileSizes();
      return;
    }
    S.job.tile_sizes = "same";
    S.job.grow_point = null;
    S.job.sizes = null;
    S.job.smallest_mm = null;
    S.dotChosen = false;
    showAll();
    drawGrowPoint();
  }

  // A drawn outline started again from these points, as one step.
  function startOutline(start) {
    const size = outlineWall();
    if (!size || !start || start.points.length < LEAST_OUTLINE_POINTS) return;
    const before = outlineNow();
    S.job.outline = "drawn";
    S.job.outline_points = start.points.map(([x, y]) => [clamp(x, 0, size[0]), clamp(y, 0, size[1])]);
    S.job.outline_smooth = Boolean(start.smooth);
    S.outlineFor = size;
    S.outlinePicked = null;
    S.outlineNote = "";
    outlineChanged(before);
    sizesLetGo();
    showOutline();
    changed(true);
  }

  // A point taken away, as one step. An outline keeps three at least, and
  // says so where it is drawn.
  function removePoint(index) {
    const points = S.job.outline_points;
    if (S.job.outline !== "drawn" || !points || !(index >= 0 && index < points.length)) return;
    if (points.length <= LEAST_OUTLINE_POINTS) {
      S.outlineNote = OUTLINE_FEWEST;
      render();
      return;
    }
    const before = outlineNow();
    S.job.outline_points = points.filter((_, at) => at !== index);
    S.outlinePicked = null;
    S.outlineNote = "";
    outlineChanged(before);
    changed(true);
  }

  // A place on the Outline view, fired millimetres from the wall's bottom
  // left, kept on the wall, with how many screen pixels a millimetre takes
  // across and up there.
  function outlinePlace(event) {
    const size = outlineWall();
    const box = $("#tessOutlineEdit").getBoundingClientRect();
    if (!size || !(box.width > 0 && box.height > 0)) return null;
    const [wide, tall] = size;
    return {
      x: clamp(((event.clientX - box.left) / box.width) * wide, 0, wide),
      y: clamp((1 - (event.clientY - box.top) / box.height) * tall, 0, tall),
      across: box.width / wide,
      up: box.height / tall,
    };
  }

  // The drawn point under a press, the nearest within reach, or -1.
  function pointUnder(here) {
    let found = -1;
    let far = POINT_HOLD_PX;
    S.job.outline_points.forEach(([x, y], index) => {
      const away = Math.hypot((x - here.x) * here.across, (y - here.y) * here.up);
      if (away <= far) {
        far = away;
        found = index;
      }
    });
    return found;
  }

  // Pressing a point takes hold of it, and pressing the line adds a point
  // there and takes hold of that; dragging moves it, and letting go makes
  // the move one step. Escape while dragging puts it back. Double-click or
  // Delete takes the picked point away; the arrow keys nudge it a
  // millimetre, ten with Shift. Listened for on the view's box, which keeps
  // the pointer while the drawing inside it is drawn again.
  let outlineDrag = null;
  function wireOutline() {
    const edit = $("#tessOutlineEdit");
    const finish = (event, keep) => {
      const drag = outlineDrag;
      if (!drag) return;
      outlineDrag = null;
      edit.classList.remove("is-moving-point");
      try {
        edit.releasePointerCapture?.(event.pointerId);
      } catch {
        // Already let go.
      }
      if (!keep) {
        putOutline(drag.before);
        render();
        return;
      }
      S.outlinePicked = drag.index;
      if (outlineChanged(drag.before)) changed(true);
      else render();
    };
    edit.addEventListener("pointerdown", (event) => {
      const points = S.job.outline_points;
      if (event.button > 0 || S.job.outline !== "drawn" || !points || outlineDrag) return;
      const here = outlinePlace(event);
      if (!here) return;
      const before = outlineNow();
      let index = pointUnder(here);
      if (index < 0) {
        // The line is measured on screen, where the pointer is.
        const near = nearestOnLine(
          points.map(([x, y]) => [x * here.across, y * here.up]),
          Boolean(S.job.outline_smooth),
          [here.x * here.across, here.y * here.up],
        );
        if (near.away > LINE_HOLD_PX) {
          if (S.outlinePicked !== null) {
            S.outlinePicked = null;
            drawOutline();
          }
          return;
        }
        index = near.after + 1;
        S.job.outline_points = [
          ...points.slice(0, index),
          [near.at[0] / here.across, near.at[1] / here.up],
          ...points.slice(index),
        ];
      }
      S.outlinePicked = index;
      S.outlineNote = "";
      outlineDrag = { index, before, client: [event.clientX, event.clientY], moved: false };
      try {
        edit.setPointerCapture?.(event.pointerId);
      } catch {
        // A pointer the page no longer has: the drag still follows it here.
      }
      edit.focus?.();
      event.preventDefault?.();
      render();
    });
    edit.addEventListener("pointermove", (event) => {
      const drag = outlineDrag;
      if (!drag) return;
      if (!drag.moved && Math.hypot(event.clientX - drag.client[0], event.clientY - drag.client[1]) < DRAG_PX) return;
      drag.moved = true;
      edit.classList.add("is-moving-point");
      const here = outlinePlace(event);
      if (!here) return;
      S.job.outline_points = S.job.outline_points.map((point, at) => (at === drag.index ? [here.x, here.y] : point));
      drawOutline();
    });
    edit.addEventListener("pointerup", (event) => finish(event, true));
    edit.addEventListener("pointercancel", (event) => finish(event, false));
    edit.addEventListener("dblclick", (event) => {
      if (S.job.outline !== "drawn" || !S.job.outline_points) return;
      const here = outlinePlace(event);
      const index = here ? pointUnder(here) : -1;
      if (index >= 0) removePoint(index);
    });
    edit.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && outlineDrag) {
        event.preventDefault?.();
        finish(event, false);
        return;
      }
      const index = S.outlinePicked;
      const points = S.job.outline_points;
      if (S.job.outline !== "drawn" || !points || index === null || !points[index] || outlineDrag) return;
      if (event.key === "Delete" || event.key === "Backspace") {
        event.preventDefault?.();
        removePoint(index);
        return;
      }
      const steps = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] };
      const step = steps[event.key];
      const size = outlineWall();
      if (!step || !size) return;
      event.preventDefault?.();
      const by = event.shiftKey ? 10 : 1;
      const before = outlineNow();
      S.job.outline_points = points.map((point, at) => (at === index
        ? [clamp(point[0] + step[0] * by, 0, size[0]), clamp(point[1] + step[1] * by, 0, size[1])]
        : point));
      if (outlineChanged(before)) changed(true);
    });

    $("#tessOutlineOval").addEventListener("click", () => {
      const size = outlineWall();
      if (size) startOutline({ points: ovalPoints(size), smooth: true });
    });
    $("#tessOutlineCurrent").addEventListener("click", () => {
      const size = outlineWall();
      if (size && S.job.outline !== "drawn") startOutline(outlineNowAsPoints(size));
    });
    $("#tessOutlineSmooth").addEventListener("change", () => {
      if (S.job.outline !== "drawn" || !S.job.outline_points) return;
      const before = outlineNow();
      S.job.outline_smooth = $("#tessOutlineSmooth").checked;
      if (outlineChanged(before)) changed(true);
    });
    const input = $("#tessOutlineSvgInput");
    $("#tessOutlineSvgButton").addEventListener("click", () => {
      // The Mac app picks an SVG panel from this one-shot marker.
      document.body.dataset.claylineFileRequest = "outline";
      input.click();
    });
    input.addEventListener("change", () => {
      const file = input.files && input.files[0];
      // Emptied, so choosing the same file again still counts as a change.
      input.value = "";
      if (file) outlineFromSvg(file);
    });
  }

  // An SVG's shape as the outline: its largest closed shape, scaled to fill
  // the wall's width, or its height where that is the tighter fit, and
  // centred, joined by straight lines (requested 2026-12-07).
  async function outlineFromSvg(file) {
    let text = "";
    try {
      text = await file.text();
    } catch {
      text = "";
    }
    const size = outlineWall();
    if (!size) return;
    const found = text ? svgShape(text) : null;
    if (!found) {
      S.outlineNote = text ? SVG_NO_SHAPE : SVG_NOT_READ;
      render();
      return;
    }
    const xs = found.map(([x]) => x);
    const ys = found.map(([, y]) => y);
    const [left, right, bottom, top] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    const scale = Math.min(size[0] / (right - left), size[1] / (top - bottom));
    const across = (size[0] - (right - left) * scale) / 2;
    const up = (size[1] - (top - bottom) * scale) / 2;
    const placed = found.map(([x, y]) => [across + (x - left) * scale, up + (y - bottom) * scale]);
    startOutline({ points: thinned(placed), smooth: false });
  }

  // The largest closed shape in an SVG, as points with y up, read the way
  // Draw in Clay reads a drawing (draw-core.js), filled shapes as well as
  // lines. A shape covering the whole page, such as a background, is passed
  // over while there is another. Null when there is no closed shape.
  function svgShape(text) {
    const core = window.ClaylineDrawCore;
    if (!core || typeof core.fromSVG !== "function") return null;
    let doc = null;
    try {
      doc = core.fromSVG(text, { fills: true });
    } catch {
      return null;
    }
    const shapes = [];
    (doc.strokes || []).forEach((stroke) => {
      if (!stroke.closed || stroke.pts.length < 2) return;
      let points = core.flattenStroke(stroke).pts.map(({ x, y }) => [x, y]);
      const [first, last] = [points[0], points[points.length - 1]];
      if (points.length > 1 && Math.hypot(first[0] - last[0], first[1] - last[1]) < 1e-9) points = points.slice(0, -1);
      if (points.length < LEAST_OUTLINE_POINTS) return;
      const area = Math.abs(points.reduce((total, [x, y], at) => {
        const [nx, ny] = points[(at + 1) % points.length];
        return total + x * ny - nx * y;
      }, 0)) / 2;
      if (!(area > 0)) return;
      const xs = points.map(([x]) => x);
      const ys = points.map(([, y]) => y);
      const page = doc.width > 0 && doc.height > 0
        && Math.max(...xs) - Math.min(...xs) >= doc.width * 0.99
        && Math.max(...ys) - Math.min(...ys) >= doc.height * 0.99;
      shapes.push({ points, area, page });
    });
    const pool = shapes.some((found) => !found.page) ? shapes.filter((found) => !found.page) : shapes;
    if (!pool.length) return null;
    return pool.reduce((best, found) => (found.area > best.area ? found : best)).points;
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
      // The wall's settings with Mesh Mode's printer, as a plan is asked for them.
      job: fullJob(),
      blankHeight: isBlank() ? S.blankHeight : null,
      patternOn: S.patternOn,
      patterned: Boolean(S.pattern),
      plan: plan
        ? {
          ok: plan.ok,
          problems: [...plan.problems],
          warnings: [...plan.warnings],
          facts: plan.facts ? JSON.parse(JSON.stringify(plan.facts)) : null,
          pattern: plan.pattern ? { ...plan.pattern } : null,
          sag: plan.sag.map((tile) => ({ ...tile })),
          // Each tile of a wall that is not a grid: its outline, name and,
          // when it changes size smoothly, its angle.
          tiles: JSON.parse(JSON.stringify(plan.tiles || [])),
        }
        : null,
      selected: S.selected ? { ...S.selected } : null,
      exporting: Boolean(S.saving),
      status: $("#tessResponseState").textContent,
      // Which view of the wall is chosen, what the 3D view was told last,
      // and the grid it draws, in brief.
      look: S.look,
      surface: S.surface
        ? { kind: S.surface.kind, problems: [...S.surface.problems], words: S.surface.words }
        : null,
      surfaceWorking: S.surfaceWorking,
      grid: S.grid ? gridBrief(S.grid) : null,
      viewerOpen: Boolean(viewer),
      // The outline as the page holds it, and the one the newest plan's tiles
      // were cut by (requested 2026-12-07).
      outline: {
        kind: S.job.outline,
        points: S.job.outline_points ? S.job.outline_points.map(([x, y]) => [x, y]) : null,
        smooth: Boolean(S.job.outline_smooth),
        picked: S.outlinePicked,
        says: $("#tessOutlineSays").textContent,
        steps: [outlineSteps.back.length, outlineSteps.ahead.length],
        cut: plan && plan.outline ? { ...plan.outline, points: plan.outline.points.map((point) => [...point]) } : null,
      },
    };
  }

  function gridBrief(grid) {
    let highest = 0;
    // Each height times its place in the grid, added up, to tell two grids apart.
    let weighed = 0;
    grid.heights.forEach((height, at) => {
      if (height > highest) highest = height;
      weighed += height * (at + 1);
    });
    return {
      number: grid.number,
      columns: grid.columns,
      rows: grid.rows,
      width_mm: grid.width_mm,
      height_mm: grid.height_mm,
      depth_mm: grid.depth_mm,
      highest,
      weighed,
      gaps: grid.joint.reduce((total, gap) => total + (gap ? 1 : 0), 0),
      // The bottom left sample, and the one at the top right.
      first: grid.heights[0],
      last: grid.heights[grid.heights.length - 1],
      // What draws the tiles whole.
      tiles: grid.tiles.length,
      design: grid.design,
      back: grid.back ? grid.back.map((point) => [...point]) : null,
      coil_mm: grid.coil_mm,
      rail: grid.rail ? JSON.parse(JSON.stringify(grid.rail)) : null,
      // Tiles in steps: each size's own back, and how many tiles of each size.
      ...(grid.backs ? {
        backs: grid.backs.map((own) => own.map((point) => [...point])),
        sizes: grid.tiles.map((tile) => tile.size),
      } : {}),
    };
  }

  // The folder and the starting job come from the server once. Until they do,
  // and if they never do, the markup's own values stand. The printer is Mesh
  // Mode's, so the printers the server offers are its to list.
  async function start() {
    let answer = null;
    try {
      answer = await answerOf(await fetch(`${API}/defaults`));
    } catch {
      return;
    }
    if (!answer || typeof answer !== "object") return;
    S.start = jobFrom(answer.job, S.start);
    if (!S.touched) S.job = { ...S.start };
    if (typeof answer.folder === "string" && $("#tessFolder").value === "") showFolder(answer.folder);
    showAll();
    render();
  }

  // The point and the ring on the wall, with tiles in steps (requested
  // 2026-12-07). With no point yet, a click places it, and a press dragged
  // out places it with its ring through the pointer. Once it is there, the
  // dot drags the point and the ring's edge drags the reach; a click
  // anywhere else picks a tile as always. Escape during a drag puts the
  // point back. Listened for on the wall's box, which keeps the pointer
  // while the drawing inside it is drawn again.
  let pointDrag = null;
  let pointClick = false;
  // The ring's reach, a share of the wall's width, kept where its edge can
  // still be taken hold of: outside the dot's own grip, and crossing the
  // wall, never wholly past its farthest corner. Only the Ring box takes it
  // past the wall. `x` and `y` are the point and `reach` the ring, in the
  // wall's fired mm.
  function heldReach(x, y, reach, here) {
    const far = Math.max(
      Math.hypot(x, y),
      Math.hypot(here.wide - x, y),
      Math.hypot(x, here.tall - y),
      Math.hypot(here.wide - x, here.tall - y),
    );
    const least = (DOT_PX + RING_PX) / here.scale;
    const most = Math.max(least, far - RING_PX / here.scale);
    return clamp(reach, least, most) / here.wide;
  }
  function wirePoint(grid) {
    const finish = (event, keep) => {
      const drag = pointDrag;
      if (!drag) return;
      pointDrag = null;
      grid.classList.remove("is-moving-point");
      try {
        grid.releasePointerCapture?.(event.pointerId);
      } catch {
        // Already let go.
      }
      // The click that follows letting go, or putting a drag back, picks no tile.
      pointClick = true;
      if (!keep) {
        S.job.grow_point = drag.before;
        drawGrowPoint();
        render();
        return;
      }
      if (drag.kind === "place" && !drag.moved) {
        const { x, y, wide, tall } = drag.start;
        const reach = drag.before ? drag.before[2] : RING_START;
        S.job.grow_point = [x / wide, y / tall, heldReach(x, y, reach * wide, drag.start)];
      }
      // A click on the dot chooses it: the arrow keys then move it, and
      // Delete takes it away. Picking a tile lets go of it.
      if (drag.kind === "dot" && !drag.moved) {
        S.dotChosen = true;
        S.selected = null;
        grid.focus?.({ preventScroll: true });
      }
      const before = JSON.stringify(drag.before);
      if (JSON.stringify(S.job.grow_point) === before) {
        drawGrowPoint();
        render();
        return;
      }
      showTileSizes();
      drawGrowPoint();
      changed(true);
    };
    // The live tiles and readout for the point as it is now.
    const relive = (drag) => {
      const plan = S.plan;
      if (!plan || !plan.facts) return;
      // The page lays the whole grid, not the outline's cut: on a wall an
      // outline cuts, the tiles and their count wait for the plan.
      if ((S.job.outline || "rectangle") !== "rectangle") {
        drag.live = null;
        return;
      }
      drag.live = liveTiles(S.job, plan.facts.wall_fired, stepsCount(plan));
    };
    grid.addEventListener("pointerdown", (event) => {
      pointClick = false;
      if (event.button > 0 || view() !== "wall" || !pointed(S.job) || !S.plan || !S.plan.ok) return;
      const here = wallPlace(event);
      if (!here) return;
      const point = S.job.grow_point;
      let kind = "place";
      if (point) {
        const dx = (here.x - point[0] * here.wide) * here.scale;
        const dy = (here.y - point[1] * here.tall) * here.scale;
        const away = Math.hypot(dx, dy);
        if (away <= DOT_PX) kind = "dot";
        else if (Math.abs(away - point[2] * here.wide * here.scale) <= RING_PX) kind = "ring";
        else return;
      }
      pointDrag = {
        kind,
        start: here,
        client: [event.clientX, event.clientY],
        before: point ? [...point] : null,
        moved: false,
        // A ring typed past the wall stays where it was typed while the dot moves.
        past: Boolean(point) && point[2] * here.wide > farCorner(point, [here.wide, here.tall]) + 1e-6,
        live: null,
      };
      try {
        grid.setPointerCapture?.(event.pointerId);
      } catch {
        // A pointer the page no longer has: the drag still follows it here.
      }
    });
    grid.addEventListener("pointermove", (event) => {
      const drag = pointDrag;
      if (!drag) return;
      if (!drag.moved && Math.hypot(event.clientX - drag.client[0], event.clientY - drag.client[1]) < DRAG_PX) return;
      drag.moved = true;
      grid.classList.add("is-moving-point");
      const here = wallPlace(event);
      if (!here) return;
      const point = S.job.grow_point ? [...S.job.grow_point] : null;
      const share = (value) => clamp(value, 0, 1);
      if (drag.kind === "dot" && point) {
        // The ring goes with the dot, and stays where it can be reached.
        const across = share(here.x / here.wide);
        const up = share(here.y / here.tall);
        const reach = drag.past
          ? point[2]
          : heldReach(across * here.wide, up * here.tall, point[2] * here.wide, here);
        S.job.grow_point = [across, up, reach];
      } else {
        // The ring, or a point being placed with its ring dragged out.
        const across = share((drag.kind === "ring" && point ? point[0] * here.wide : drag.start.x) / here.wide);
        const up = share((drag.kind === "ring" && point ? point[1] * here.tall : drag.start.y) / here.tall);
        const x = across * here.wide;
        const y = up * here.tall;
        S.job.grow_point = [across, up, heldReach(x, y, Math.hypot(here.x - x, here.y - y), here)];
      }
      relive(drag);
      drawGrowPoint();
      showPointBoxes();
      render();
    });
    grid.addEventListener("pointerup", (event) => finish(event, true));
    grid.addEventListener("pointercancel", (event) => finish(event, false));
    // A chosen dot: the arrow keys move it 5 mm (Shift, 25 mm) and Delete or
    // Backspace takes it away. They are the dot's alone while it is chosen.
    const nudges = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] };
    grid.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && pointDrag) {
        event.preventDefault();
        finish(event, false);
        return;
      }
      const point = S.job.grow_point;
      if (!S.dotChosen || !point || !pointed(S.job) || view() !== "wall" || pointDrag) return;
      const wall = wallSize();
      const nudge = nudges[event.key];
      if (nudge && wall) {
        event.preventDefault();
        event.stopImmediatePropagation();
        const step = event.shiftKey ? NUDGE_FAR_MM : NUDGE_MM;
        S.job.grow_point = [
          clamp(point[0] + (nudge[0] * step) / wall[0], 0, 1),
          clamp(point[1] + (nudge[1] * step) / wall[1], 0, 1),
          point[2],
        ];
      } else if (event.key === "Delete" || event.key === "Backspace") {
        event.preventDefault();
        event.stopImmediatePropagation();
        S.job.grow_point = null;
        S.dotChosen = false;
      } else {
        return;
      }
      if (JSON.stringify(S.job.grow_point) === JSON.stringify(point)) return;
      showTileSizes();
      drawGrowPoint();
      changed(true);
    });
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
      take(file);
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
    // Mesh Mode's Printer panel at the top of the rail. Its own handlers
    // answer first; the wall then looks at the printer, the coil width and the
    // layer height they leave. Typing waits for a pause, as in the wall's boxes.
    const printerHost = $("#tessPrinterHost");
    ["input", "change", "click"].forEach((name) => {
      printerHost.addEventListener(name, () => {
        // A Printer panel setting the plan does not carry, such as Start
        // charge, still changes the print files: their figures no longer stand.
        if (name === "change" && S.exact) {
          S.exact = null;
          render();
        }
        lookAtPrinter(name !== "input");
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
      take(event.dataTransfer?.files?.[0]);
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
      ...POINT_BOXES.map(([selector]) => selector),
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
    POINT_BOXES.forEach(([selector, index]) => {
      $(selector).addEventListener("input", () => pointTyped(selector, index, false));
      $(selector).addEventListener("change", () => pointTyped(selector, index, true));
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
      // A cleat or a ledge cannot stand on its bottom or top edge: one chosen
      // for another design goes back to the left edge.
      if (HANGERS.includes(radio.value) && !HANGER_EDGES.includes(S.job.stand_on)) S.job.stand_on = "left";
      showDesign();
      changed(true);
    }));
    $$('input[name="tessStandOn"]').forEach((radio) => radio.addEventListener("change", () => {
      if (!radio.checked || radio.disabled) return;
      S.job.stand_on = radio.value;
      showDesign();
      changed(true);
    }));
    // The tiles' shape and the kind of brick. Leaning bricks have flat backs
    // and stand on their bottom or top edge, so a hanger or a left or right
    // edge chosen before goes to the flat tile on its bottom edge; the
    // one-line tile stays (requested 2026-12-07).
    // A shape that takes neither In steps nor Smoothly lets go of the point.
    const sizesStillTaken = () => {
      if (S.job.tile_sizes === "steps" && !grades(S.job)) S.job.tile_sizes = "same";
      if (S.job.tile_sizes === "smooth" && !smooths(S.job)) S.job.tile_sizes = "same";
      if (S.job.tile_sizes === "same") {
        S.job.grow_point = null;
        S.job.sizes = null;
        S.job.smallest_mm = null;
        S.dotChosen = false;
      }
    };
    const shapeChosen = () => {
      if (flatOnly(S.job)) {
        const allowed = shapeEdges(S.job);
        if (designGreyed(S.job, S.job.design)) S.job.design = "flat";
        if (!allowed.includes(S.job.stand_on)) S.job.stand_on = allowed[0];
        $$('input[name="tessDesign"]').forEach((radio) => { radio.checked = radio.value === S.job.design; });
      }
      // Triangles are flat, each on its own long side, with the rows that
      // start their sides nearest 30° from upright.
      if (triangles(S.job)) {
        if (HANGERS.includes(S.job.design)) S.job.design = "flat";
        S.job.stand_on = "bottom";
        $$('input[name="tessDesign"]').forEach((radio) => { radio.checked = radio.value === S.job.design; });
        const rows = squareRows();
        if (rows !== null) S.job.rows = rows;
        showAll();
      }
      if (scales(S.job)) {
        // Flat, on a straight side, with the rows that start them three
        // quarters as tall as they are wide.
        const rows = scaleRows();
        if (rows !== null) S.job.rows = rows;
        showAll();
        changed(true);
        return;
      }
      showDesign();
      changed(true);
    };
    $$('input[name="tessShape"]').forEach((radio) => radio.addEventListener("change", () => {
      if (!radio.checked) return;
      S.job.shape = radio.value;
      sizesStillTaken();
      // Hexagons, diamonds and fish scales get the rows that start them in
      // their own shape.
      if (SHAPE_EDGES[S.job.shape] && S.relief) {
        const rows = squareRows();
        if (rows !== null) S.job.rows = rows;
        show("#tessRows", S.job.rows);
        showSizes();
      }
      shapeChosen();
    }));
    $$('input[name="tessBrickKind"]').forEach((radio) => radio.addEventListener("change", () => {
      if (!radio.checked) return;
      S.job.brick_kind = radio.value;
      sizesStillTaken();
      shapeChosen();
    }));
    // Tall or wide diamonds: the rows that start them in their own shape, and
    // the edge moved to one the kind stands on (Bottom for tall, Left for wide).
    $$('input[name="tessDiamondKind"]').forEach((radio) => radio.addEventListener("change", () => {
      if (!radio.checked) return;
      S.job.diamond_kind = radio.value;
      if (S.relief) {
        const rows = squareRows();
        if (rows !== null) S.job.rows = rows;
        show("#tessRows", S.job.rows);
        showSizes();
      }
      shapeChosen();
    }));
    // Tile sizes. All the same lets go of the point and the ring; In steps
    // and Smoothly share them.
    $$('input[name="tessTileSizes"]').forEach((radio) => radio.addEventListener("change", () => {
      if (!radio.checked || radio.disabled) return;
      S.job.tile_sizes = radio.value;
      if (radio.value === "same") {
        S.job.grow_point = null;
        S.job.sizes = null;
        S.job.smallest_mm = null;
        S.dotChosen = false;
      }
      showAll();
      drawGrowPoint();
      changed(true);
    }));
    // The wall's outline (requested 2026-12-07).
    $$('input[name="tessOutline"]').forEach((radio) => radio.addEventListener("change", () => {
      if (!radio.checked || radio.disabled) return;
      chooseOutline(radio.value);
    }));
    // A one-line tile's brackets, and how long they are while they are on.
    $("#tessBrackets").addEventListener("change", () => {
      S.job.brackets = $("#tessBrackets").checked;
      showDesign();
      changed(true);
    });
    // The relief stays loaded; every setting of the wall goes back to where it
    // started. The printer is Mesh Mode's and stays as it is.
    $("#tessResetButton").addEventListener("click", () => {
      const before = outlineNow();
      S.job = { ...S.start };
      S.outlineFor = null;
      S.outlinePicked = null;
      S.outlineNote = "";
      outlineChanged(before);
      S.dotChosen = false;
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

    // Wall, 3D and Outline, by click or, with one of them focused, the keys
    // Draw's tabs take: the arrows step to the next or the one before, round
    // from the end, and Home and End go to the first and the last.
    LOOKS.forEach((look, at) => {
      const tab = $(LOOK_TABS[look]);
      tab.addEventListener("click", () => pickLook(look));
      tab.addEventListener("keydown", (event) => {
        let next = null;
        if (event.key === "ArrowRight" || event.key === "ArrowDown") next = (at + 1) % LOOKS.length;
        if (event.key === "ArrowLeft" || event.key === "ArrowUp") next = (at - 1 + LOOKS.length) % LOOKS.length;
        if (event.key === "Home") next = 0;
        if (event.key === "End") next = LOOKS.length - 1;
        if (next === null) return;
        event.preventDefault();
        pickLook(LOOKS[next]);
        $(LOOK_TABS[LOOKS[next]]).focus?.();
      });
    });
    $("#tess3dViews").addEventListener("click", turnView);

    wireOutline();

    const grid = $("#tessWallGrid");
    wirePoint(grid);
    grid.addEventListener("click", (event) => {
      // The click that ends placing or dragging the point picks no tile.
      if (pointClick) {
        pointClick = false;
        return;
      }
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
    printerChanged,
    // Mesh Mode's Images ask these of the wall (requested 2026-12-06).
    imageChosen,
    wallPrintedSize,
    state,
    // The header's Undo and Redo, the keys and the Mac app's Edit menu step
    // through the outline's changes while the Outline view shows
    // (requested 2026-12-07).
    undo,
    redo,
    historyState,
    // The tiles worked out on the page while the point or the ring moves,
    // for the test that pins them to the tile maker's own.
    liveTiles: (job, wall, sizes) => liveTiles(job, wall, sizes),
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
