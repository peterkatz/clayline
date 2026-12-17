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
  // A printer this Clayline does not have, as the plan refuses one.
  const PROFILE_UNKNOWN = "tessellations_profile_unknown";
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
  // With changing sizes each tile that can take a groove has its own rail.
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
  // A leaning brick's lean in degrees, 30 until one is typed
  // (clayline.shaped_tiles.lean_of).
  const leanOf = (job) => (Number.isFinite(job.brick_angle_deg) ? job.brick_angle_deg : 30);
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
  // Rectangles, bricks, triangles and hexagons come in steps (requested
  // 2026-12-08): rectangles and level bricks split into four of themselves,
  // and the rest are laid smaller and cut to fit where the sizes meet
  // (clayline.graded_shapes). Diamonds and fish scales stay one size.
  const GRADED_SHAPES = ["rectangle", "brick", "triangle", "hexagon"];
  // The shapes cut to fit where sizes meet, rather than split into four.
  const cutToFit = (job) => job.shape !== "rectangle" && !(job.shape === "brick" && !leaning(job));
  // The shape's name in a line of words, many of them.
  const STEPS_NOUNS = {
    brick: "bricks", triangle: "triangles", hexagon: "hexagons",
  };
  // Rectangles and bricks change size smoothly, and hexagons, triangles and
  // tall diamonds on a grid of their own (requested 2026-12-08); wide
  // diamonds and fish scales stay one size.
  const SMOOTH_SHAPES = ["rectangle", "brick", "hexagon", "triangle", "diamond"];
  // The shapes laid on a grid of their own cells when they change size
  // smoothly (requested 2026-12-08).
  const LATTICE_SHAPES = ["hexagon", "triangle", "diamond"];
  // Grid proportions from projects saved before fitted Smooth sizing.
  const smallestShare = (job) => (LATTICE_SHAPES.includes(job.shape) ? 0.8 : 0.5);
  // The grid a plan of one of those shapes was laid on, while the job is
  // still the one it was planned for; null otherwise.
  const smoothGrid = (plan) => {
    const facts = plan && plan.facts;
    if (!facts || !facts.smooth_grid || facts.shape !== S.job.shape) return null;
    if (S.job.shape === "diamond" && facts.diamond_kind !== S.job.diamond_kind) return null;
    if (facts.columns !== S.job.columns || facts.rows !== S.job.rows) return null;
    return facts.smooth_grid;
  };
  // The big tiles a plan in steps of a shape cut to fit was laid from, while
  // the job is still the one it was planned for; null otherwise.
  const stepsBig = (plan) => {
    const facts = plan && plan.facts;
    if (!facts || !facts.steps_big || facts.shape !== S.job.shape) return null;
    if (S.job.shape === "brick" && facts.brick_kind !== S.job.brick_kind) return null;
    if (facts.columns !== S.job.columns || facts.rows !== S.job.rows) return null;
    return facts.steps_big;
  };
  // The shapes that come in steps, and that change size smoothly, on any
  // wall, inside an outline too (requested 2026-12-08: sizes inside
  // outlines; clayline.relief_tiles.grades and smooths).
  const grades = (job) => GRADED_SHAPES.includes(job.shape);
  const smooths = (job) => SMOOTH_SHAPES.includes(job.shape) && !wideDiamonds(job);
  // The Rails list on a wall of tiles in steps, whose tiles each hang on a
  // short rail of their own (requested 2026-12-07).
  const RAIL_PIECES_HINT = "Each tile hangs on a short rail of its own, as long as the tile is wide. "
    + "The sheet says where each one goes.";
  const RAIL_OWN_HINT = "Each tile with a groove has its own short, level rail. "
    + "Positions are measured from the wall's bottom and left edges.";
  // Why In steps or Smoothly is greyed for a shape, and what brings it back.
  const STEPS_BACK = " Choose rectangles, bricks, triangles or hexagons to use In steps.";
  const SMOOTH_BACK = " Choose any other shape to use Smoothly.";
  const SMOOTH_TALL = " Choose tall diamonds to use Smoothly.";
  // Where sizes meet, the shapes that don't split into four are cut to fit.
  const stepsCutHint = (job) => ` Where sizes meet, ${STEPS_NOUNS[job.shape]} are cut to fit.`;
  const SIZES_GREYED = {
    // Every other shape comes in steps (requested 2026-12-08). Measured again
    // on 2026-12-09 on 120 walls of each with the dot in 15 places, pieces where
    // the sizes meet stood on no edge even joined: tall diamonds never planned,
    // wide diamonds planned on 2 of the 90 walls that plan at one size but left
    // 12 pieces out of each (lined up the other way, on 30, leaving 6 to 20
    // out), and fish scales left 20 to 183 out of every wall
    // (docs/plan-size-fields-and-outline-shapes.md, section 3, as built).
    steps: {
      diamond: "Diamonds don't come in steps: with their points cut flat, the smaller diamonds where "
        + "the sizes meet are cut into pieces that can't stand to print on any edge, even joined to a "
        + "tile beside them.",
      fish_scale: "Fish scales don't come in steps: a small scale's round never lies along a big "
        + "scale's, so where the sizes meet the small scales are cut into pieces that can't stand to "
        + "print on any edge, even joined to a tile beside them.",
    },
    smooth: {
      diamond: "Wide diamonds stay one size: once they change size, the pieces cut at the wall's top and "
        + "bottom edges are mostly too narrow to stand whole on any edge, even joined to a neighbour.",
      fish_scale: "Fish scales' curved sides already lean as far as the clay holds, so they can't "
        + "change size.",
    },
  };
  function sizesGreyedWhy(job, value) {
    if (value === "steps" && !grades(job)) return (SIZES_GREYED.steps[job.shape] || "") + STEPS_BACK;
    if (value === "smooth" && wideDiamonds(job)) return SIZES_GREYED.smooth.diamond + SMOOTH_TALL;
    if (value === "smooth" && !SMOOTH_SHAPES.includes(job.shape)) {
      return (SIZES_GREYED.smooth[job.shape] || "") + SMOOTH_BACK;
    }
    return null;
  }
  const STEPS_PLACE = "Click the wall where the biggest tiles go. Tiles further out split into smaller ones.";
  const STEPS_MOVE = "Drag the dot to move the biggest tiles, and its dashed Reach to set where the smallest start.";
  const SMOOTH_PLACE = "Click the wall where the biggest tiles go. Tiles get smaller little by little further out.";
  const SMOOTH_MOVE = "Drag the dot to move the biggest tiles, and its dashed Reach to set where tiles are small again.";
  // A wall of places of other kinds (requested 2026-12-08).
  const STEPS_PLACES = "Tiles are biggest in each place and split into smaller ones out to its dashed Reach.";
  const SMOOTH_PLACES = "Tiles are biggest in each place and get smaller little by little out to its dashed Reach.";
  // Said beside a place under Smoothly, and beside one off the wall
  // (docs/plan-size-fields-and-outline-shapes.md, section 11).
  const STRAIGHT_SIDES = "Tiles stay long beside a straight side. An oval place, or In steps, keeps them even.";
  const OFF_THE_WALL = "This place is off the wall. Move it onto the wall.";
  // The Wall view's tools for places (requested 2026-12-08: Tiles | Dot |
  // Ring | Box | Polygon | Shape above the wall, docs/plan-size-fields-and-
  // outline-shapes.md, section 11). Tiles does what a click always did, and a
  // click on a place's own line chooses the place (section 8).
  const WALL_TILES_TITLE = "Click a tile to choose it, or the edge of a place to choose the place. With no "
    + "place yet, the first click puts a dot where the biggest tiles go. Drag a dot to move it, or the "
    + "dashed Reach round a place to change how far out the tiles get smaller.";
  const WALL_TILES_HINT = "Click a tile, or a place's edge, to choose it. Drag a dot, or a dashed Reach, to move it.";
  // Not the words under Tile sizes again: the two lines show together.
  const WALL_FIRST_HINT = "The first click puts a dot. Dot, Ring, Box, Polygon and Shape make more places.";
  const WALL_DOT_TITLE = "Click the wall to put another dot where big tiles go, or press and drag out to set "
    + "its Reach as you put it. Drag a dot to move it.";
  const WALL_DOT_HINT = "Click to put a dot where big tiles go; drag out from it to set its Reach.";
  // Under a wall drawn too small to show each layer, while a Weave or Image
  // changes layer by layer (requested 2026-12-09: Skip layers showed nothing).
  const WALL_LAYERS_HINT = "Scroll or pinch to zoom in and see each layer as it prints.";
  const WALL_SHAPE_WORDS = {
    ring: "Drag from the middle out to make an oval place, or hold Shift for a circle. The biggest tiles "
      + "go inside it. Hold Space over it later to move, resize or turn it.",
    box: "Drag from one corner to the other to make a box place, or hold Shift to keep it square. The "
      + "biggest tiles go inside it. Hold Space over it later to move, resize or turn it.",
    polygon: "Drag from the middle out to a corner to make an even-sided place with as many sides as "
      + "Sides says. The biggest tiles go inside it. Hold Space over it later to move, resize or turn it.",
    shape: "Click to lay each corner of a place of your own; click the first corner again, or press "
      + "Enter, to close it. The biggest tiles go inside it. Hold Space over it later to move, resize "
      + "or turn it.",
  };
  const WALL_PICKED_WORDS = "Delete takes the chosen place away; the arrow keys move it, Shift for five "
    + "times as far. Hold Space over a shape to move, resize or turn it.";
  // Said on that line when the only place on the wall is kept on it.
  const PLACE_HELD = "This place keeps a part on the wall, since no other place is on it. Put another "
    + "place on the wall to move this one off.";
  const PLACE_STAYS = "This is the only place on the wall. Take away the places off the wall first, or "
    + "put another place on it.";
  const PLACE_KIND_WORDS = {
    point: "A dot", oval: "An oval", box: "A box", polygon: "A polygon", shape: "A shape of your own",
  };
  const PLACE_CHIP_TITLE = ". Choose it to type its Reach, move it with the arrow keys or take it away "
    + "with Delete.";
  const ADD_PLACE_TITLE = "Puts another dot in the middle of the wall, where more big tiles go. Drag it "
    + "where you want them, or make an oval, a box, a polygon or a shape with the tools above the wall.";
  // A new point's Reach goes a third of the way across the wall; half way
  // for triangles, tall diamonds and leaning bricks, the Reach measured to
  // plan on the starting wall (requested 2026-12-08;
  // docs/plan-size-fields-and-outline-shapes.md, section 5).
  const RING_START = 1 / 3;
  const ringStart = (job) => (
    job.shape === "triangle" || job.shape === "diamond" || leaning(job) ? 1 / 2 : RING_START
  );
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
  // Alternate the edge it stands on (requested 2026-12-08): off, every other
  // tile or every other row stands on the edge a quarter turn from the one
  // chosen. Offered on rectangles and level bricks, Flat and One-line tiles;
  // greyed anywhere else, its tooltip saying why
  // (clayline.relief_tiles.alternate_refusal says the same).
  const ALTERNATES = ["off", "tiles", "rows"];
  const ALTERNATE_GREYED = {
    hanger: "A cleat or ledge tile stands on its left or right edge so its groove runs along the "
      + "layers, so every tile's coil lines run up the wall. Choose Flat tile to alternate.",
    hexagon: "A quarter turn would stand a hexagon on a point.",
    triangle: "Each triangle stands on its own long side, and a quarter turn would stand it on a point.",
    diamond: "A diamond stands on the flat at its top or bottom point, and a quarter turn would stand "
      + "it on a side point.",
    wide_diamond: "A wide diamond stands on the flat at a side point, and a quarter turn would stand it "
      + "on its top or bottom point.",
    leaning: "A leaning brick stands on a long side, and a quarter turn would stand it on a slanted end.",
    fish_scale: "A fish scale has one straight side to stand on.",
    smooth: "Each tile already stands on the edge its shape prints best on.",
  };
  const GREYED_SHAPES = ["hexagon", "triangle", "fish_scale"];
  function alternateRefusal(job) {
    if (HANGERS.includes(job.design)) return ALTERNATE_GREYED.hanger;
    if (job.shape === "diamond") return ALTERNATE_GREYED[wideDiamonds(job) ? "wide_diamond" : "diamond"];
    if (leaning(job)) return ALTERNATE_GREYED.leaning;
    if (GREYED_SHAPES.includes(job.shape)) return ALTERNATE_GREYED[job.shape];
    if (inSmooth(job)) return ALTERNATE_GREYED.smooth;
    return "";
  }
  // Whether a job's tiles alternate their edge: chosen, where it is offered.
  const alternating = (job) => ALTERNATES.includes(job.alternate) && job.alternate !== "off"
    && !alternateRefusal(job);
  // Each Weave's and Image's own choice (requested 2026-12-09): "weaves" or
  // "images", counted from 0. A missing one is across the wall.
  const laysOf = (job, kind) => {
    const lays = job[kind === "weaves" ? "weave_lays" : "image_lays"];
    return Array.isArray(lays) ? lays : [];
  };
  const layOf = (job, kind, index) => (laysOf(job, kind)[index] === "same" ? "same" : "across");
  // Each one's Skip layers and fades choice (requested 2026-12-10). A missing
  // one counts on each tile.
  const skipsOf = (job, kind) => {
    const skips = job[kind === "weaves" ? "weave_skips" : "image_skips"];
    return Array.isArray(skips) ? skips : [];
  };
  // Keep the user's choices on the job. Smooth sizing and Vase mode override
  // them only while active, including when the job is saved and reopened.
  const skipOf = (job, kind, index) => !job.vase && (inSmooth(job) || skipsOf(job, kind)[index] === "wall")
    ? "wall" : "tile";
  // A tile may have extra layers of its own, including layers added in Mesh Mode.
  function smoothSkips(pattern, tiles = []) {
    const all = (kind) => Array(tiles.reduce((count, tile) =>
      Math.max(count, tile?.[kind]?.length || 0), termCount(pattern, kind))).fill("wall");
    return { weaves: all("weaves"), images: all("images") };
  }
  function setSmoothSkips(job, pattern) {
    const skips = smoothSkips(pattern, Object.values(job.tile_settings || {}));
    job.weave_skips = skips.weaves;
    job.image_skips = skips.images;
  }
  // A Weave's or an Image's own settings in a pattern's JSON, Weave 1 first.
  const termSettings = (pattern, kind, index) => {
    if (!pattern) return null;
    if (kind === "images") return (Array.isArray(pattern.images) ? pattern.images : [])[index] || null;
    if (index === 0) return pattern.settings || null;
    const extra = (Array.isArray(pattern.extra_weaves) ? pattern.extra_weaves : [])[index - 1];
    return extra ? extra.settings || null : null;
  };
  // Whether one counts layers at all: Skip layers or a fade on.
  const countsLayers = (pattern, kind, index) => {
    const own = termSettings(pattern, kind, index);
    return Boolean(own) && (own.layer_skip_enabled === true
      || Number(own.fade_in_layers) > 0 || Number(own.fade_out_layers) > 0);
  };
  // Why the Skip layers and fades choice is greyed, or nothing.
  const skipGreyed = (job) => (job.vase ? SKIP_VASE : inSmooth(job) ? SKIP_SMOOTH : "");
  // Whether a wall with a choice has any active Along the wall settings.
  const countedAlong = (job, pattern) => !skipGreyed(job) && Boolean(pattern)
    && ["weaves", "images"].some((kind) => skipsOf(job, kind)
      .some((skip, index) => skip === "wall" && countsLayers(pattern, kind, index)));
  // Whether any of a job's Weaves and Images is laid the same on every tile:
  // chosen, on a wall whose tiles are not each their own size.
  const laidSame = (job) => !inSmooth(job)
    && (laysOf(job, "weaves").includes("same") || laysOf(job, "images").includes("same"));
  // Each tile's own settings, by name: only tiles that have some.
  const tileSettingsOf = (job) => {
    const own = job.tile_settings;
    if (!own || typeof own !== "object") return null;
    const kept = Object.entries(own).filter(([, one]) => one && typeof one === "object"
      && ["weaves", "images"].some((part) => Array.isArray(one[part]) && one[part].some(Boolean)));
    return kept.length ? Object.fromEntries(kept) : null;
  };
  // Which way a tile's coil lines run on the wall, standing on an edge.
  const COIL_RUNS = { left: "up", right: "up", bottom: "across", top: "across" };
  // Whether a plan's wall came in steps, or smoothly: the facts say so only then.
  const plannedInSteps = (facts) => Boolean(facts) && facts.tile_sizes === "steps";
  const plannedSmooth = (facts) => Boolean(facts) && facts.tile_sizes === "smooth";
  const plannedPointed = (facts) => plannedInSteps(facts) || plannedSmooth(facts);
  // The title of a warning that a hanger was left off these tiles.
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

  // The shrinkage test bar beside Clay shrinkage (requested 2026-12-08): its
  // length and height as printed until the server says what it built, the
  // studio's own record of it, and what the page says about its figures.
  const TEST_BAR_START = [120, 50];
  const BAR_STATE = "tessellations_clay";
  const BAR_SCHEMA = "clayline.tessellations-clay.v1";
  const BAR_FILE = "shrinkage-test-bar.gcode";
  // Under 50%: a tile is printed 1 / (1 - shrinkage) larger.
  const MOST_SHRINKAGE = 50;
  const BAR_LONGER = "After firing the bar can't be longer than when it came off the printer. "
    + "Measure it again end to end.";
  const BAR_TALLER = "After firing the bar can't be taller than when it came off the printer. "
    + "Measure it again top to bottom.";
  const barTooMuch = (shrank, how) => `That would be ${String(shrank)}% shrinkage, more than Clay `
    + `shrinkage takes (under ${MOST_SHRINKAGE}%). Measure it again ${how}.`;
  const BAR_NO_SETTINGS = "Clayline couldn't read how Mesh Mode is set, so it can't make the test "
    + "bar. Try again.";
  const BAR_FAILED = "Clayline couldn't make the test bar's print file. Try again.";
  // Each of the bar's four boxes: which figures it holds and which of the two.
  const BAR_BOXES = [
    ["#tessBarPrintedLength", "printed", 0],
    ["#tessBarPrintedHeight", "printed", 1],
    ["#tessBarFiredLength", "fired", 0],
    ["#tessBarFiredHeight", "fired", 1],
  ];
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
  // Each Weave's and Image's choice (requested 2026-12-08; each its own,
  // 2026-12-09): across the wall, or the same on every tile, each weave
  // nudged to repeat every tile and the gap beside it (clayline.same_pattern
  // says the same words).
  const LAYS = ["across", "same"];
  // How each Weave's and Image's Skip layers and fades count (requested
  // 2026-12-10): on each tile, from the edge it stands on, or along the whole
  // wall, from the wall's edge (clayline.same_pattern.SKIPS).
  const SKIPS = ["tile", "wall"];
  const SKIP_SMOOTH = "With smooth tile sizes, skips and fades continue across the joints, even on angled tiles.";
  const SKIP_VASE = "Vase mode climbs in one line, so Skip layers and fades count on each tile.";
  const SKIP_OWN_FILES = "Every tile then comes out different, so each has its own print file.";
  // What a tile's own settings may change of a Weave, as a pattern's JSON
  // names it (clayline.same_pattern.WEAVE_PARTS and weave_setting_keys,
  // requested 2026-12-09): its wave, clay track, name and seed beside it, and
  // its own settings. The wall's settings are never a tile's own.
  const WEAVE_PARTS = ["wave", "extrusion", "name", "seed"];
  const WEAVE_OWN_KEYS = [
    "amplitude", "wavelength", "twist", "extrusion_phase_offset", "follow_lobes", "follow_coves",
    "layer_skip_enabled", "layer_skip_start", "layer_skip_on", "layer_skip_off", "layer_skip_end",
    "fade_in_layers", "fade_out_layers", "flow_lobes", "flow_coves", "wavelength_follows_nozzle",
    "wave_on", "hold_wave_count", "rotate_deg", "rotate_design", "band_spacing_mm", "wave_sharp", "wave_lean",
    "stretch_mode", "stretch_ratio", "stretch_repeats",
    "swell_mode", "swell_axis", "swell_amount", "swell_repeats",
    "twirl_mode", "twirl_amount", "twirl_repeats",
  ];
  const LAY_SMOOTH = "Smoothly makes every tile its own size, so the pattern can't repeat tile by tile. "
    + "All the same or In steps under Tile sizes brings it back.";
  const LAY_SHARED = "Tiles that are the same share one print file: the number after print in its name "
    + "says how many to print.";
  const LAY_SHARED_PLAIN = "Tiles that are the same share one file: the number after print in its name "
    + "says how many it makes.";
  const SUPPORTS_ON = "This wall has Supports on. A wall with Weaves or Images prints without them: "
    + "turn Supports off under Inside each tile before you save.";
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
  // Save project's tooltip, and the guide's words (requested 2026-12-08).
  const ABOUT_PROJECTS = "Save project keeps the relief, the wall, its Weaves and Images in one file. "
    + "A wall you haven't saved is gone when Clayline quits.";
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
  // What a wall's print files lay inside each tile: nothing, ribs, or clay
  // all through (requested 2026-12-08), in Mesh Mode's own words.
  const INTERIORS = ["hollow", "infill", "solid"];
  const OUTLINE_HINTS = {
    oval: "The tiles the oval cuts print as part tiles, each standing on a straight side.",
    relief: "The tiles the sculpture's outline cuts print as part tiles, each standing on a straight side.",
    drawn: "Shape the line in the Outline view, beside Wall and 3D.",
  };
  // A tile left out (requested 2026-12-08): what its card says, its button,
  // and the words when the place of a tile left out is lost to an opening.
  const LEFT_OUT_WORDS = "Left out: no print file, no clay. Put it back to print it.";
  const LEAVE_OUT = "Leave this tile out";
  const PUT_BACK = "Put it back";
  const GAP_GONE_WORDS = "A tile you left out is gone: the opening covers its place now.";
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
    shrinkageHint: $("#tessShrinkageHint").textContent,
    barHint: $("#tessBarHint").textContent,
    footnote: $("#tessSaveFootnote").textContent,
    reading: $("#tessLoadingLabel").textContent,
    title: $("#tessPreviewTitle").textContent,
    chip: $("#tessResponseState").textContent,
    saveAll: $("#tessSaveAllLabel").textContent,
    pickTile: $("#tessTileName").textContent,
    tileHint: $("#tessTileHint").textContent,
    errorTitle: $("#tessErrorTitle").textContent,
    patternOff: $("#tessPatternHint").textContent,
    railHint: $("#tessRailHint").textContent,
    filesCopy: $('section[data-section="files"] .section-copy').textContent,
    printFilesHint: $("#tessPrintFilesHint").textContent,
  };

  // Mesh Mode's panels that this rail borrows while the wall is showing, and
  // where each sits on it: the Printer first of all, the Pattern and Images
  // under the wall's own switch. Its Inside panel, its Vase mode switch and
  // its Supports panel sit under Inside each tile, holding the wall's own
  // values (requested 2026-12-08). Each lent panel's heading says whose its
  // settings are.
  const SHARED = "shared with Mesh Mode";
  const OWN = "this wall's own";
  const LENT_PANELS = [
    ['section[data-weave-section="printer"]', "#tessPrinterHost", SHARED],
    ['section[data-weave-section="pattern"]', "#tessPatternHost", SHARED],
    ['section[data-weave-section="images"]', "#tessPatternHost", SHARED],
    ['section[data-weave-section="inside"]', "#tessInsideHost", OWN],
    ["#weaveZBlendRow", "#tessInsideHost", ""],
    ['section[data-weave-section="supports"]', "#tessSupportsHost", OWN],
  ];
  // The five settings of the wall's job that Inside each tile holds.
  const INSIDE_KEYS = ["bottom_layers", "interior", "roof_layers", "supports", "vase"];
  const INSIDE_START = { bottom_layers: 0, interior: "hollow", roof_layers: 0, supports: false, vase: false };
  const INTERIOR_WORDS = { hollow: "Hollow", infill: "Ribs", solid: "Solid" };
  const SUPPORTS_PATTERNED = "A wall with Weaves or Images prints without supports: they are built "
    + "round the plain tile and would not fit its face.";
  const SUPPORTS_OFF_HINT = "Most tiles stand without them.";
  const SUPPORTS_ON_HINT = "Built round each tile as Mesh Mode's Supports below are set.";
  // What those panels say about a pot, and what is true of a wall instead.
  // Each is put back as it was when the panels go home.
  const labelOf = (key) => {
    const input = $(`[data-image-key="${key}"]`);
    return input ? input.closest("label") : null;
  };
  const insideLabel = (selector) => $(selector)?.closest("label")?.querySelector("span") || null;
  const insidePanel = () => $('section[data-weave-section="inside"]');
  // The Bottom heading of Mesh Mode's Inside panel, not the Solid or Infill ones.
  const bottomHead = () => [...(insidePanel()?.querySelectorAll(".scope-subhead") || [])]
    .find((head) => !head.closest(".weave-control-block")) || null;
  // A panel's own title: its folding heading's, or its plain heading's.
  const panelTitle = (panel) => {
    const toggle = panel?.querySelector(".palette-toggle strong");
    if (toggle) return toggle;
    const heading = panel?.querySelector("h2");
    return heading && !heading.children.length ? heading : null;
  };
  const WALL_WORDS = [
    // Inside each tile speaks of a tile's edges, not a pot's floor and top.
    [() => insideLabel("#weaveBottomLayers"), "text", "Close the edge it stands on (layers)"],
    [() => $("#weaveBottomLayers")?.closest("label"), "title",
      "Layers of clay laid across the edge the tile stands on to print, closing it. 0 leaves it open, "
      + "and the tile hangs just the same."],
    [() => insideLabel("#weaveInfillBaseLayers"), "text", "Close the edge it stands on (layers)"],
    [() => $("#weaveInfillBaseLayers")?.closest("label"), "title",
      "Layers laid dense across the edge the tile stands on, closing it over the ribs. 0 leaves the ribs open there."],
    [() => insideLabel("#weaveInfillCapLayers"), "text", "Close the last edge (layers)"],
    [() => $("#weaveInfillCapLayers")?.closest("label"), "title",
      "Layers laid dense across the last edge the tile prints, closing it over the ribs. 0 leaves the ribs open there."],
    [() => $('input[name="weaveInterior"][value="infill"]')?.closest("label")?.querySelector("span"), "text", "Ribs"],
    [() => $("#weaveZBlendRow strong"), "text", "One unbroken line up each tile"],
    [() => $('section[data-weave-section="inside"] .section-copy'), "text",
      "What the nozzle lays inside each tile, and across the edges it stands on and ends on."],
    [() => bottomHead()?.querySelector("span"), "text", "Edge it stands on"],
    [() => bottomHead()?.querySelector("strong"), "text", "closed in spirals"],
    [() => panelTitle(insidePanel()), "text", "Inside and edges"],
    // Inside each tile's Bottom switch, beside the wall's own Alternate
    // (requested 2026-12-08): two Alternates on one rail would read alike.
    [() => $("#weaveBottomAlternateRow strong"), "text", "Cross the closing layers"],
    [() => $("#weaveBottomAlternateRow"), "title",
      "Each closing layer crosses the one below, which bonds the edge stronger."],
    [() => $('[data-twist-preset="0"]'), "title",
      "Line the wave's peaks up from layer to layer: ridges that run level along the wall."],
    [() => $('[data-twist-preset="0.1"]'), "title",
      "Step the wave a little further on each layer: ridges that climb across the wall."],
    [() => $("#weaveWaveRotateField"), "title",
      "Turns the whole weave on the wall about its middle, by this many degrees: at 0 its ridges run level, at 90 they run straight up the wall. The waves keep their spacing across the ridges and run on from tile to tile. Twist is different: it steps each layer's wave a little further, which tilts the ridges but packs them closer together."],
    // On a wall Twist, not Wavelength, sets how far apart the ridges lie
    // across it (found 2026-12-10: Wavelength seemed to do nothing with
    // Twist on, and the old words promised it set that spacing).
    [() => $("#weaveWavelengthField"), "title",
      "Crest-to-crest spacing, in millimetres, straight up the wall while Rotate is 0. A wall keeps it "
      + "exactly, with no rounding to a whole count. It is the spacing across the ridges only at Twist 0: "
      + "Twist packs them closer."],
    [() => $("#weaveTwistField"), "title",
      "How far each layer's wave steps on from the layer before, in cycles. On a wall this alone sets how "
      + "far apart the ridges lie across it: the layer height divided by Twist, so 15 mm at 0.1 with 1.5 mm "
      + "layers. Wavelength then tilts the ridges, and once it is much longer than that spacing it changes little."],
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
  // Laid the same on every tile (requested 2026-12-08), the rail's words are
  // a tile's, laid over the wall's; Across the wall keeps the wall's. Each
  // speaks for the Weave or the Image shown, or for either (requested
  // 2026-12-09). The rail's title says nothing of shared print files: Skip
  // layers and fades counted along the wall (requested 2026-12-10), or a
  // Weave left across it, give every tile its own, and the line under each
  // choice says which.
  const TILE_WORDS = [
    [() => $('section[data-section="weaves"] .section-copy'), "text",
      "The same on every tile, meeting at the joints where they can.", "any"],
    [() => $("#tessPatternRow"), "title",
      "Lays the Weaves and Images below the same on the face of every tile. Each weave is nudged so it "
      + "repeats every tile and the gap beside it, and meets at the joints. Waves run up each tile, and "
      + "Twist steps them across it layer by layer. An Image hangs upright, and its Position starts from "
      + "the middle of each tile and the gap beside it. Skip layers and the fades count each tile's own "
      + "layers, or along the whole wall where you choose. The same Weaves and Images are Mesh Mode's: a "
      + "change here shows there too, and the boxes keep your numbers.", "any"],
    [() => $("#weaveWavelengthField"), "title",
      "Crest-to-crest spacing, in millimetres, straight up the wall while Rotate is 0; Twist packs the "
      + "ridges closer. On each tile it is nudged so the waves run on from one tile to the next.", "weaves"],
    [() => $("#weaveWaveRotateField"), "title",
      "Turns the whole weave by this many degrees: at 0 its ridges run level, at 90 they run straight up "
      + "the wall. On each tile it is nudged with the Wavelength so the ridges run on from one tile to the next.",
      "weaves"],
    [() => labelOf("pattern_size_mm")?.querySelector("small"), "text",
      "Whole copies fit in each tile and the gap beside it, so they run on from tile to tile.", "images"],
    [() => labelOf("offset_around_deg"), "title",
      "Where the Image sits across each tile and the gap beside it. 0 is the tile's middle, and 360° its "
      + "whole width with the gap.", "images"],
    [() => labelOf("offset_height_mm"), "title",
      "Where the Image sits up each tile and the gap above it, measured from the middle of the tile's height "
      + "with the gap.", "images"],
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
      own: "Your own depth. Click to go back to the least that prints.",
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
      own: () => "Click to fit the smallest tiles to this wall again.",
      follows: (job) => job.smooth_fit
        ? "Auto fits the smallest tiles to the wall and coil width. Type a width to set it yourself."
        : "This wall uses its original sizing. Click Auto to fit the smallest tiles again.",
    },
    {
      // Up the tile (requested 2026-12-08): on auto it shows the whole
      // tiles' height; a row the outline trims from above may sit lower,
      // and the Rails list says so.
      box: "#tessRailUp",
      chip: "#tessRailUpFollow",
      key: "rail_up_mm",
      fact: (facts) => (facts.rail || {}).up_fired,
      own: "Your own height, for every row's rail. Click to go back to each row's rail where the most of its tiles keep a groove.",
    },
  ].map((depth) => ({ follows: $(depth.chip).title, ...depth }));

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
    // The place chosen on the wall, by its number in the list, or null: one
    // thing is chosen at a time, a tile or a place, and the arrow keys and
    // Delete go to it (requested 2026-12-08).
    placeChosen: null,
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
    // Everything Mesh Mode's Inside, Supports and Vase mode controls hold for
    // this wall, as they last held it on its rail (requested 2026-12-08).
    // The job carries the five settings a print file takes from it.
    inside: null,
    reading: false,
    // Why the last file could not be read.
    refusal: "",
    // The newest plan, with the relief and job it answers.
    plan: null,
    // A newer plan is on its way, so the wall on screen is out of date.
    working: false,
    followed: { relief_depth_mm: null, body_depth_mm: null, point_flat_mm: null, sizes: null, rail_up_mm: null },
    selected: null,
    hover: null,
    tileBusy: false,
    tileNote: "",
    // A tile left out whose place an opening now covers, said under Outline
    // until the next change to the openings or the tiles left out; and once
    // on the card, a tile left out that is another tile now the sizes changed.
    gapsGone: "",
    gapNote: "",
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
    // Each print file's own clay and printing time by its tile's name, from
    // the newest save of this same wall, for the tile card (requested
    // 2026-12-08): { asked, perTile }, or null.
    fromFiles: null,
    // The shrinkage test bar (requested 2026-12-08): its size as built, the
    // sizes typed as it came off the printer (null where it is as built) and
    // after its last firing, the shrinkage it last set Clay shrinkage to with
    // each way it shrank, and what saving it has to say.
    bar: {
      planned: [...TEST_BAR_START],
      printed: [null, null],
      fired: [null, null],
      set: null,
      ways: null,
      note: "",
      saving: false,
    },
    // The wall's size, fired, that a drawn outline's points were placed on,
    // the point picked in the Outline view, and what the last thing done
    // there has to say, such as an SVG with no closed shape in it
    // (requested 2026-12-07).
    outlineFor: null,
    outlinePicked: null,
    outlineNote: "",
    // The outline's shapes while one is dragged, and the shape tools' line
    // for the tool chosen (requested 2026-12-08).
    outlineLive: null,
    outlineToolWords: "",
    // A wall opened from a file (requested 2026-12-08): the shrinkage it was
    // made for and the test bar's figures it was made with, kept while that
    // shrinkage stands; and the project's name, for the next save.
    made: null,
    projectName: null,
    // What a shape made on a drawn outline does: "adds" or "cuts"
    // (requested 2026-12-08). On any other outline it cuts.
    shapeDoes: "adds",
  };

  // A late answer finds a newer turn and is dropped.
  let readTurn = 0;
  let readAbort = null;
  let planTurn = 0;
  let planTimer = 0;
  let planAbort = null;
  let planAsked = "";
  let planDeferred = false;
  // A count correction belongs to the edit that asked for this plan.
  let gridFit = null;
  let gridNote = "";
  let pendingSurfaceProblem = null;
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
  // How many tiles each grid's answer listed, so a part's tiles are known
  // by the same numbers (requested 2026-12-09).
  const gridListed = new WeakMap();
  // Up close in 3D (requested 2026-12-09): the view's newest look, the part
  // of the wall asked for and the part it shows, with the grid it is of and
  // the wall it covers, [left, bottom, right, top].
  let nearLook = null;
  let nearTimer = 0;
  let nearTurn = 0;
  let nearAbort = null;
  let nearShown = null;
  // The flat wall enlarged (requested 2026-12-09): how many times, and the
  // wall's share left of the view and above it; 1, 0, 0 is the whole wall.
  // Its picture up close, asked for and shown, with the plan it is of; a
  // drag sliding it; and the size of the wall it was enlarged on.
  const zoom = { scale: 1, left: 0, top: 0 };
  let zoomWall = "";
  let partTimer = 0;
  let partTurn = 0;
  let partAbort = null;
  let partShown = null;
  let slide = null;
  let pinched = 0;
  let gridPlan = null;
  let showBacking = false;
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
  let wordsSaid = false;
  // A tile's words laid over the wall's while the Weave or Image shown is
  // the same on every tile: which of the two they speak for now.
  const tileWordsBefore = [];
  let tileWordsSaid = "";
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
    // Another weave picked shows its own Amplitude, its own choice and its
    // own numbers on each tile.
    showAmplitudeBoth();
    showLay();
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
  // A tile's own Weaves and Images came back from Mesh Mode while the wall
  // was away (requested 2026-12-09): the wall is planned again when it shows.
  let tileCameBack = false;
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
  const size = (pair, places = 0) => `${amount(pair[0], places)} × ${amount(pair[1], places)} ${units().label()}`;
  const count = (number, word) => `${number.toLocaleString("en-US")} ${word}${number === 1 ? "" : "s"}`;
  // How many tiles the potter left out (requested 2026-12-08), and the
  // tiles counted with them: "16 tiles (2 left out)".
  const leftOutCount = (facts) => (facts && facts.gaps && Array.isArray(facts.gaps.left_out) ? facts.gaps.left_out.length : 0);
  const tilesCount = (facts) => count(facts.tiles, "tile")
    + (leftOutCount(facts) ? ` (${leftOutCount(facts)} left out)` : "");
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
  // A size Clayline worked out is shown one place shorter than one typed;
  // in inches every box reads to three places (requested 2026-12-08).
  function show(selector, number, workedOut = false) {
    const box = $(selector);
    if (!box) return;
    let words = "";
    if (typeof number === "number" && Number.isFinite(number)) {
      if (box.dataset.unit === "mm") {
        const places = boxesInUnit && inInches() ? 3 : 2 - (workedOut ? 1 : 0);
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
      wall_width_mm: held("#tessWallWidth", 914.4),
      columns: held("#tessColumns", 6),
      rows: held("#tessRows", 4),
      design: checked("tessDesign") || "cleat",
      joint_mm: held("#tessJoint", 3),
      shrinkage_percent: held("#tessShrinkage", 0),
      relief_depth_mm: null,
      body_depth_mm: null,
      lean_coils: held("#tessLean", 0.4),
      rail_thickness_mm: held("#tessRailThickness", 19),
      rail_height_mm: held("#tessRailHeight", 38),
      rail_clearance_mm: held("#tessRailClearance", 2),
      // How far up each tile its rail's top edge sits, fired; null while it
      // follows auto (requested 2026-12-08).
      rail_up_mm: null,
      // Which edge the tile prints standing on, and a one-line tile's
      // brackets, fired like every length typed (requested 2026-12-07).
      stand_on: checked("tessStandOn") || "left",
      // Every other tile or row on the edge a quarter turn from it
      // (requested 2026-12-08).
      alternate: checked("tessAlternate") || "off",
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
      // Tile sizes, the places where the tiles are biggest (requested
      // 2026-12-08: each a dot, an oval, a box, a polygon or a drawn shape,
      // as shares of the wall, with its Reach; today's dot is one place), and
      // how many sizes, left to the most that print (requested 2026-12-07).
      tile_sizes: checked("tessTileSizes") || "same",
      grow_fields: null,
      sizes: null,
      // The wall's outline, and a drawn one's points, fired millimetres
      // across and up from the wall's bottom left, with whether the line
      // through them is smoothly curved (requested 2026-12-07).
      outline: checked("tessOutline") || "rectangle",
      outline_points: null,
      outline_smooth: false,
      // A drawn outline's rings, boxes and polygons, each a dict in shares
      // of the wall's width and height (tess-shapes.js), joined with the
      // points where they overlap (requested 2026-12-08).
      outline_shapes: null,
      // The wall's openings, each a box, an oval or a polygon with its left,
      // bottom, width, height and turn in fired millimetres that never
      // stretch, sent with every outline; and the tiles left out, one point
      // each in shares of the wall (requested 2026-12-08).
      openings: null,
      gaps: null,
      // The smallest tile when they change size smoothly, fired, left to
      // follow half the biggest.
      smallest_mm: null,
      smooth_fit: false,
      // The wall's own Inside for its print files, kept apart from a pot's in
      // Mesh Mode (requested 2026-12-08): no bottom, hollow, no supports and
      // no vase mode until the wall asks.
      bottom_layers: 0,
      interior: "hollow",
      roof_layers: 0,
      supports: false,
      vase: false,
      // The most the wall may stand out, fired; blank as the Weaves and
      // Images ask (requested 2026-12-08).
      stand_out_mm: null,
      // Each Weave's and Image's own choice, Weave 1 first: across the wall,
      // or the same on every tile (requested 2026-12-08; each its own,
      // 2026-12-09). Empty is every one across the wall.
      weave_lays: [],
      image_lays: [],
      // Each Weave's and Image's Skip layers and fades, Weave 1 first: on
      // each tile, or along the wall (requested 2026-12-10). Empty is every
      // one on each tile.
      weave_skips: [],
      image_skips: [],
      // Each tile's own settings, by its name: for each Weave and Image, the
      // fields it changes and its own choice (requested 2026-12-09).
      tile_settings: null,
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
    if (job.tile_sizes !== "smooth" || !job.smooth_fit) delete job.smooth_fit;
    // Alternate goes only while it is on and offered, so every other wall is
    // asked for exactly as before (requested 2026-12-08).
    if (!alternating(job)) delete job.alternate;
    // The choices go only while some Weave or Image is the same on every
    // tile, and a tile's own settings only while some tile has them, each
    // with Weaves and Images to lay: every other wall is asked for exactly as
    // before (requested 2026-12-08 and 2026-12-09).
    if (laidSame(job) && S.pattern) {
      job.weave_lays = [...laysOf(job, "weaves")];
      job.image_lays = [...laysOf(job, "images")];
    } else {
      delete job.weave_lays;
      delete job.image_lays;
    }
    const own = S.pattern ? tileSettingsOf(job) : null;
    if (own) job.tile_settings = JSON.parse(JSON.stringify(own));
    else delete job.tile_settings;
    if (S.pattern && inSmooth(job) && !job.vase) {
      setSmoothSkips(job, S.pattern);
    } else if (countedAlong(job, S.pattern)) {
      job.weave_skips = [...skipsOf(job, "weaves")];
      job.image_skips = [...skipsOf(job, "images")];
    } else {
      delete job.weave_skips;
      delete job.image_skips;
    }
    // The places go as they are, and a wall of exactly one dot sends it as
    // its point too, the way it always went (requested 2026-12-08).
    const places = placesOf(job);
    job.grow_fields = places.length ? places.map(copyPlace) : null;
    const dot = oneDot(job);
    job.grow_point = dot ? [...dot] : null;
    // A drawn outline sends its shapes only when it has some, so an outline
    // drawn without them is asked for exactly as before (requested 2026-12-08).
    const shapes = job.outline === "drawn" ? drawnShapes() : [];
    delete job.outline_shapes;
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
      if (shapes.length) job.outline_shapes = shapes.map((one) => ({ ...one }));
    }
    // Openings and tiles left out go only when there are some, so every
    // other wall is asked for exactly as before (requested 2026-12-08).
    const openings = openingsOf(job);
    if (openings.length) job.openings = openings.map((one) => ({ ...one }));
    else delete job.openings;
    const gaps = gapsOf(job);
    if (gaps.length) job.gaps = gaps.map(([x, y]) => [x, y]);
    else delete job.gaps;
    return job;
  }

  // The wall's openings and tiles left out as the page holds them.
  const openingsOf = (job = S.job) => (Array.isArray(job.openings) ? job.openings : []);
  const gapsOf = (job = S.job) => (Array.isArray(job.gaps) ? job.gaps : []);
  // An opening as the server reads one: its kind's keys, in fired millimetres.
  function isOpening(one) {
    if (!one || typeof one !== "object" || !OPENING_KINDS.includes(one.kind)) return false;
    const numbers = ["left", "bottom", "width", "height", "turn"].map((key) => one[key]);
    if (!numbers.every((value) => typeof value === "number" && Number.isFinite(value))) return false;
    if (!(one.width > 0 && one.height > 0)) return false;
    if (one.kind === "polygon" && !(Number.isInteger(one.sides) && one.sides >= 3 && one.sides <= 12)) return false;
    return one.kind === "oval" || (typeof one.round === "number" && one.round >= 0 && one.round <= 1);
  }
  const isGap = (point) =>
    Array.isArray(point) && point.length === 2 && point.every((value) => typeof value === "number" && Number.isFinite(value));
  // The tiles left out as the wall's answer lists them, each with its place
  // in the job's list of gaps (requested 2026-12-08).
  const gapTilesOf = (plan) => (plan && Array.isArray(plan.gaps) ? plan.gaps : []);
  // The tiles left out, as the job holds them, for a step to undo.
  const gapsNow = () => (gapsOf().length ? gapsOf().map(([x, y]) => [x, y]) : null);

  // A drawn outline's shapes as the page holds them, kept while another
  // outline is chosen, as its points are.
  const heldShapes = () => (Array.isArray(S.job.outline_shapes) ? S.job.outline_shapes : []);
  const drawnShapes = () => (S.job.outline === "drawn" ? heldShapes() : []);
  // What a shape made in the Outline view does now: adds to a drawn
  // outline, or cuts an opening (requested 2026-12-08).
  const shapeDoes = () => (S.job.outline === "drawn" ? S.shapeDoes : "cuts");
  // An opening as the shape tools hold it: in shares of the wall as it is
  // now, marked as an opening; and back, in fired millimetres, so it never
  // stretches when the wall is retyped (requested 2026-12-08).
  function openingShape(one, [wide, tall]) {
    const shape = {
      kind: one.kind,
      x: (one.left + one.width / 2) / wide,
      y: (one.bottom + one.height / 2) / tall,
      w: one.width / wide,
      h: one.height / tall,
      turn: Number(one.turn) || 0,
      cut: true,
    };
    if (one.kind === "polygon") shape.sides = one.sides;
    if (one.kind !== "oval") shape.round = Number(one.round) || 0;
    return shape;
  }
  const mmKept = (number) => Number(number.toFixed(6));
  function openingFrom(shape, [wide, tall]) {
    const width = Number(shape.w) * wide;
    const height = Number(shape.h) * tall;
    const one = {
      kind: shape.kind,
      left: mmKept(Number(shape.x) * wide - width / 2),
      bottom: mmKept(Number(shape.y) * tall - height / 2),
      width: mmKept(width),
      height: mmKept(height),
      turn: Number(shape.turn) || 0,
    };
    if (shape.kind === "polygon") one.sides = Math.round(Number(shape.sides) || 6);
    if (shape.kind !== "oval") one.round = clamp(Number(shape.round) || 0, 0, 1);
    return one;
  }
  // The openings as shapes on the wall as it is now.
  function openingShapes() {
    const size = outlineWall();
    return size ? openingsOf().map((one) => openingShape(one, size)) : [];
  }
  // Every shape the Outline view's tools hold: the drawn outline's, then the
  // openings.
  const toolShapes = () => [...drawnShapes(), ...openingShapes()];
  // Whether a drawn outline has its line of points.
  const hasLine = () => Array.isArray(S.job.outline_points) && S.job.outline_points.length >= LEAST_OUTLINE_POINTS;
  // A shape as the server reads one: the keys its kind takes, in shares.
  function isShape(one) {
    if (!one || typeof one !== "object" || !OUTLINE_SHAPE_KINDS.includes(one.kind)) return false;
    const numbers = ["x", "y", "w", "h", "turn"].map((key) => one[key]);
    if (!numbers.every((value) => typeof value === "number" && Number.isFinite(value))) return false;
    if (!(one.w > 0 && one.h > 0)) return false;
    if (one.kind === "polygon" && !(Number.isInteger(one.sides) && one.sides >= 3 && one.sides <= 12)) return false;
    return one.kind === "oval" || (typeof one.round === "number" && one.round >= 0 && one.round <= 1);
  }

  // The whole job a plan is asked for: the wall's settings and Mesh Mode's printer.
  const fullJob = () => ({ ...sentJob(), ...printer() });

  // ------------------------------------------------------- every job key
  // One reader for every key of a wall's job (requested 2026-12-08,
  // docs/plan-size-fields-and-outline-shapes.md, 13.1), shared by jobFrom,
  // which lays the server's starting job over the page's, and by the wall
  // file's reader (wallFromFile). A reader is handed the value and the whole
  // job it came in, and gives the value the page holds, or UNREAD for one it
  // can't take. Every field of the tile maker's TileJob has a row: the page
  // holds most of them; the rest are Mesh Mode's printer, worked out from the
  // Weaves and Images, or sent in another form, so the page never holds them
  // and a wall file never carries them. tests/test_tessellations_wall_file.py
  // fails when a field has no row. A piece that adds a key adds its row here.
  const UNREAD = Symbol("unread");
  const anyNumber = (value) => (isNumber(value) ? value : UNREAD);
  // A depth or count that follows auto, or Stands out at most, blank as null.
  const numberOrNone = (value) => (value === null || isNumber(value) ? value : UNREAD);
  const oneOf = (choices) => (value) => (choices.includes(value) ? value : UNREAD);
  const onOrOff = (value) => (typeof value === "boolean" ? value : UNREAD);
  // A Weave's or an Image's choices: each across or the same on every tile.
  const laysRead = (value) => (Array.isArray(value) && value.every((one) => LAYS.includes(one))
    ? [...value] : UNREAD);
  // Each one's Skip layers and fades: on each tile or along the wall.
  const skipsRead = (value) => (Array.isArray(value) && value.every((one) => SKIPS.includes(one))
    ? [...value] : UNREAD);
  // Each tile's own settings: by its name, its Weaves and Images, each null
  // or the fields it changes; or none at all.
  const tileSettingsRead = (value) => {
    if (value === null) return null;
    const plain = (one) => Boolean(one) && typeof one === "object" && !Array.isArray(one);
    const each = (part) => part === undefined
      || (Array.isArray(part) && part.every((one) => one === null || plain(one)));
    const fits = plain(value) && Object.values(value).every((own) => plain(own)
      && Object.keys(own).every((part) => part === "weaves" || part === "images")
      && each(own.weaves) && each(own.images));
    return fits ? JSON.parse(JSON.stringify(value)) : UNREAD;
  };
  const JOB_KEYS = Object.freeze({
    wall_width_mm: { read: anyNumber },
    columns: { read: anyNumber },
    rows: { read: anyNumber },
    design: { read: oneOf(DESIGNS) },
    joint_mm: { read: anyNumber },
    shrinkage_percent: { read: anyNumber },
    relief_depth_mm: { read: numberOrNone },
    body_depth_mm: { read: numberOrNone },
    lean_coils: { read: anyNumber },
    rail_thickness_mm: { read: anyNumber },
    rail_height_mm: { read: anyNumber },
    rail_clearance_mm: { read: anyNumber },
    rail_up_mm: { read: numberOrNone },
    stand_on: { read: oneOf(EDGES) },
    alternate: { read: oneOf(ALTERNATES) },
    brackets: { read: onOrOff },
    bracket_mm: { read: anyNumber },
    shape: { read: oneOf(SHAPES) },
    brick_kind: { read: oneOf(BRICK_KINDS) },
    // The page holds the lean it shows, 30 until one is typed.
    brick_angle_deg: { read: anyNumber },
    point_flat_mm: { read: numberOrNone },
    diamond_kind: { read: oneOf(DIAMOND_KINDS) },
    tile_sizes: { read: oneOf(TILE_SIZES) },
    // The places, or else the one dot an older job's point stands for.
    grow_fields: {
      read: (_value, sent) => {
        const places = placesFrom(sent);
        return places === undefined ? UNREAD : places;
      },
    },
    sizes: { read: numberOrNone },
    outline: { read: oneOf(OUTLINES) },
    outline_points: {
      read: (value) => {
        if (value === null) return null;
        return Array.isArray(value) && value.every(isPoint) ? value.map(([x, y]) => [x, y]) : UNREAD;
      },
    },
    outline_smooth: { read: onOrOff },
    outline_shapes: {
      read: (value) => {
        if (value === null) return null;
        return Array.isArray(value) && value.every(isShape) ? value.map((one) => ({ ...one })) : UNREAD;
      },
    },
    // The wall's openings and the tiles left out (requested 2026-12-08):
    // none is held as null.
    openings: {
      read: (value) => {
        if (value === null) return null;
        if (!Array.isArray(value) || !value.every(isOpening)) return UNREAD;
        return value.length ? value.map((one) => ({ ...one })) : null;
      },
    },
    gaps: {
      read: (value) => {
        if (value === null) return null;
        if (!Array.isArray(value) || !value.every(isGap)) return UNREAD;
        return value.length ? value.map(([x, y]) => [x, y]) : null;
      },
    },
    smallest_mm: { read: numberOrNone },
    smooth_fit: { read: onOrOff },
    bottom_layers: { read: anyNumber },
    interior: { read: oneOf(INTERIORS) },
    roof_layers: { read: anyNumber },
    supports: { read: onOrOff },
    vase: { read: onOrOff },
    stand_out_mm: { read: numberOrNone },
    // Each Weave's and Image's own choice, Weave 1 first (requested
    // 2026-12-08; each its own, 2026-12-09).
    weave_lays: { read: laysRead },
    image_lays: { read: laysRead },
    // How each one's Skip layers and fades count, Weave 1 first (requested
    // 2026-12-10). A file without them counts them on each tile.
    weave_skips: { read: skipsRead },
    image_skips: { read: skipsRead },
    // Each tile's own settings, by its name (requested 2026-12-09).
    tile_settings: { read: tileSettingsRead },
    // Mesh Mode's printer, coil width and layer height (printer()): a wall
    // file carries them in Mesh Mode's own snapshot.
    profile: { from: "Mesh Mode" },
    coil_mm: { from: "Mesh Mode" },
    layer_mm: { from: "Mesh Mode" },
    // Worked out from the wall's Weaves and Images on the server.
    swing_in_mm: { from: "worked out" },
    swing_out_mm: { from: "worked out" },
    pressed: { from: "worked out" },
    // Sent for a wall of exactly one dot, from its places (sentJob).
    grow_point: { from: "places" },
  });

  // The job the server starts a wall from, laid over the one already here so
  // a key it leaves out, or sends as something else, keeps its number.
  function jobFrom(sent, base) {
    const job = { ...base };
    if (!sent || typeof sent !== "object") return job;
    Object.keys(job).forEach((key) => {
      const row = JOB_KEYS[key];
      if (!row || !row.read) return;
      const value = row.read(sent[key], sent);
      if (value !== UNREAD) job[key] = value;
    });
    return job;
  }

  // A wall file's job, laid over Reset's (requested 2026-12-08). Strict
  // where jobFrom is lenient: a key this Clayline doesn't know is a newer
  // Clayline's, and a known key with a value it can't take, or one the page
  // never holds, is damage. A key left out is from a file older than the
  // key, so it takes the value Reset gives it, which keeps every wall as it
  // was. Gives the job, or throws the codec's refusal.
  function jobFromFile(sent, base) {
    const codec = window.ClaylineProjectFile;
    const refused = (code, detail) => (codec ? new codec.ProjectFileError(code, detail) : new Error(detail));
    if (!sent || typeof sent !== "object" || Array.isArray(sent)) throw refused("not-a-project", "the job is missing");
    Object.keys(sent).forEach((key) => {
      if (!Object.hasOwn(JOB_KEYS, key)) throw refused("newer-version", `job key ${key} is a newer Clayline's`);
      if (!JOB_KEYS[key].read) throw refused("not-a-project", `job key ${key} is never held by the page`);
    });
    const job = { ...base };
    Object.keys(job).forEach((key) => {
      const row = JOB_KEYS[key];
      if (!row || !row.read || !Object.hasOwn(sent, key)) return;
      const value = row.read(sent[key], sent);
      if (value === UNREAD) throw refused("not-a-project", `job key ${key} can't be read`);
      job[key] = value;
    });
    return job;
  }

  const isBlank = () => Boolean(S.relief) && S.relief.blank === true;
  const previewWallName = () => isBlank()
    ? window.claylineWallStudio?.layoutName?.(S.job.shape) || BLANK_TITLE : S.relief?.name;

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
  function squareRows(job = S.job) {
    if (scales(job)) return scaleRows();
    if (wideDiamonds(job)) return wideDiamondRows();
    if (SHAPE_EDGES[job.shape]) return shapeRows(job);
    const { wall_width_mm: width, columns, joint_mm: gap } = job;
    const height = wallHeight();
    if (height === null || !(width > 0 && height > 0 && columns >= 1)) return null;
    if (triangles(job)) return triangleRows(width, height, columns, gap);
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
  function shapeRows(job = S.job) {
    const { wall_width_mm: width, columns, joint_mm: gap } = job;
    const height = wallHeight();
    if (height === null || !(width > 0 && height > 0 && columns >= 1)) return null;
    const hexagon = job.shape === "hexagon";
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
      const said = follows ? depth.follows : depth.own;
      const title = typeof said === "function" ? said(S.job) : said;
      if (chip.title !== title) chip.title = title;
      if (chip.textContent === words) return;
      chip.textContent = words;
      chip.classList.toggle("is-manual", !follows);
      chip.setAttribute("aria-pressed", String(follows));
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
    return (flat + hangerSizes(design, needs) + tallestRail(design, facts)).trim();
  }

  // A size the line names as the most it may be, rounded down to the half
  // millimetre the boxes step by, so the number named is one that holds.
  function atMost(mm) {
    const inches = inInches();
    const steps = inches ? 100 : 2;
    const number = Math.floor(units().fromMm(mm) * steps + 1e-6) / steps;
    const words = number.toLocaleString("en-US", {
      minimumFractionDigits: inches ? 2 : 0,
      maximumFractionDigits: inches ? 2 : 1,
    });
    return `${words} ${units().label()}`;
  }

  // What costs the tiles height, after what the hanger needs (requested
  // 2026-12-08): the tallest rail every tile that hangs keeps its hook on,
  // and how thin a rail a cleat's sloped hook can sit on. Said only while the
  // tiles hang, from the newest plan.
  function tallestRail(design, facts) {
    const rail = facts.rail;
    const most = rail ? Number(rail.tallest) : NaN;
    if (!Number.isFinite(most)) return "";
    const [wood, held] = design === "ledge" ? ["strip", "notch"] : ["rail", "hook"];
    const tiles = Number(facts.parts) > 0 ? "Every tile and part tile" : "Every tile";
    let words = ` ${tiles} that hangs by its ${held} keeps it on a ${wood} up to ${atMost(most)} tall`;
    const thinnest = Number(facts.hanger_needs.rail_thickness);
    if (design === "cleat" && thinnest > 0) {
      words += `; a sloped hook needs a rail only ${atLeast(thinnest)} out`;
    }
    return `${words}.`;
  }

  // Up the tile is read on rectangles and level bricks, all the same size or
  // in steps (requested 2026-12-08). Every other shape hangs by the band its
  // layers share, where the groove sits at the band's top.
  function railUpRead(job) {
    return !(["hexagon", "fish_scale"].includes(job.shape) || wideDiamonds(job) || inSmooth(job));
  }

  // What the newest plan says beside Up the tile, for the design chosen: why
  // a height typed there is not taken, or which smaller tiles keep auto's.
  function railUpNote() {
    const facts = S.plan && S.plan.facts;
    if (!facts || facts.design_asked !== S.job.design || !facts.rail) return "";
    if (S.plan.request.job.rail_up_mm !== S.job.rail_up_mm) return "";
    return typeof facts.rail.up_note === "string" ? facts.rail.up_note : "";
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
    // Only offer a height when the user can actually set it. Shaped rows
    // can have different rail heights, listed in Rail positions.
    const upRead = hanger && railUpRead(S.job);
    hide("#tessRailUpField", !upRead);
    const upBox = $("#tessRailUp");
    if (upBox.disabled === upRead) upBox.disabled = !upRead;
    const upNote = upRead ? railUpNote() : "";
    say("#tessRailUpNote", upNote);
    hide("#tessRailUpNote", !upNote);
    hide("#tessBracketsGroup", !line);
    hide("#tessBracketLengthField", !(line && S.job.brackets));
    hide("#tessBodyDepthField", line);
    let hint = FLAT_HINT;
    if (design === "cleat") hint = MARKUP.cleatHint;
    else if (design === "ledge") hint = LEDGE_HINT;
    else if (line) hint = LINE_HINT;
    if (hanger && placesOf(S.job).length && pointed(S.job) && WHOLE_ROW.test(hint)) {
      const wood = OWN_RAIL[design];
      hint = hint.replace(WHOLE_ROW, inSmooth(S.job)
        ? ` Each tile with room for a level groove hangs on its own short ${wood}.`
        : ` Each tile hangs on a short ${wood} of its own.`);
    }
    say("#tessDesignHint", hint);
    // Report what will print here. The inspector holds the reason and actions.
    const missing = hanger && S.plan?.facts?.design_asked === design && S.plan?.backing?.missing?.length;
    const status = flat ? "All tiles will print with flat backs."
      : missing ? `${count(missing, "tile")} will print without a groove.` : "";
    say("#tessDesignMadeFlat", status);
    hide("#tessDesignMadeFlat", !status);
    hide("#tessShrinkageCaution", !(hanger && !flat && S.job.shrinkage_percent === 0));
    showEdges(hanger);
    showAlternate();
    showShape();
    say("#tessDesignSummary", designSummary());
  }

  // Alternate the edge it stands on (requested 2026-12-08): greyed where it
  // is not offered, the reason in the tooltip over the control's, and under
  // it the lines the newest plan says of what it does to this wall.
  function showAlternate() {
    const control = $("#tessAlternateControl");
    if (!control) return;
    const why = alternateRefusal(S.job);
    const shown = why ? "off" : (ALTERNATES.includes(S.job.alternate) ? S.job.alternate : "off");
    $$('input[name="tessAlternate"]').forEach((radio) => {
      const greyed = Boolean(why);
      if (radio.disabled !== greyed) radio.disabled = greyed;
      const chosen = radio.value === shown;
      if (radio.checked !== chosen) radio.checked = chosen;
    });
    if (control.dataset.ownTitle === undefined) control.dataset.ownTitle = control.getAttribute("title") || "";
    const title = why || control.dataset.ownTitle;
    if (control.getAttribute("title") !== title) control.setAttribute("title", title);
    control.classList.toggle("is-greyed", Boolean(why));
    const on = alternating(S.job);
    const plan = S.plan;
    const told = on && plan && plan.ok && plan.alternate && plan.facts && plan.facts.alternate
      && plan.facts.alternate.choice === S.job.alternate ? plan.alternate : null;
    // Part tiles stand where the piece rules put them: said only where the
    // wall has some.
    const parts = Boolean(told) && Array.isArray(plan.tiles) && plan.tiles.some((tile) => tile.part);
    hide("#tessAlternateHint", !(on && parts));
    const lines = told && Array.isArray(told.lines)
      ? told.lines.filter((line) => typeof line === "string" && line) : [];
    const host = $("#tessAlternateLines");
    const before = Array.from(host.children).map((line) => line.textContent);
    if (before.join("\n") !== lines.join("\n")) {
      host.replaceChildren(...lines.map((line) => {
        const said = document.createElement("p");
        said.className = "field-hint";
        said.textContent = line;
        return said;
      }));
    }
    hide("#tessAlternateLines", !lines.length);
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
    // Nothing placed yet, one dot, or places of other kinds (requested 2026-12-08).
    const placed = placesOf(job).length > 0;
    let hint = smooth ? SMOOTH_PLACE : STEPS_PLACE;
    if (manyPlaces(job)) hint = smooth ? SMOOTH_PLACES : STEPS_PLACES;
    else if (placed) hint = smooth ? SMOOTH_MOVE : STEPS_MOVE;
    if (steps && cutToFit(job)) hint += stepsCutHint(job);
    say("#tessStepsHint", hint);
    // The boxes are the chosen place's: across, up and Reach for a dot,
    // Reach for any other place; a wall of one dot has them as it always had
    // (docs/plan-size-fields-and-outline-shapes.md, section 11).
    showPointBoxes();
    showPlaceChips();
    // The tools above the wall and their one hint line under it.
    const tools = pointed(job);
    hide("#tessWallTools", !tools);
    if (tools) hide("#tessWallSays", false);
    else showLayerHint();
    $("#tessWallState")?.classList.toggle("has-wall-tools", tools);
    if (wallTools) wallTools.refresh();
  }

  // The places as chips under Tile sizes, as Weaves have them: "Place 1 |
  // Place 2 | Add place", the chosen one pressed (requested 2026-12-08).
  function showPlaceChips() {
    const box = $("#tessPlaceChips");
    if (!box) return;
    const shown = pointed(S.job);
    hide("#tessPlaceChips", !shown);
    if (!shown) return;
    const places = placesOf(S.job);
    const key = JSON.stringify([places.map((place) => place.kind), S.placeChosen]);
    if (box.dataset.shown === key) return;
    box.dataset.shown = key;
    const chips = places.map((place, k) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.dataset.placeChip = String(k);
      const on = S.placeChosen === k;
      chip.className = on ? "is-active" : "";
      chip.setAttribute("aria-pressed", on ? "true" : "false");
      chip.title = `${PLACE_KIND_WORDS[place.kind] || "A place"}${PLACE_CHIP_TITLE}`;
      const area = { point: "Point", oval: "Oval", box: "Box", polygon: "Polygon", shape: "Shape" };
      chip.textContent = (window.claylineWallStudio ? area[place.kind] || "Place" : "Place") + " " + (k+1);
      return chip;
    });
    const add = document.createElement("button");
    add.type = "button";
    add.id = "tessAddPlace";
    add.title = ADD_PLACE_TITLE;
    add.textContent = window.claylineWallStudio ? "Add point" : "Add place";
    box.replaceChildren(...chips, add);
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
    // With openings, how many, and where to shape them (requested
    // 2026-12-08); once, a tile left out that an opening now covers.
    const openings = openingsOf(job).length;
    let hint = OUTLINE_HINTS[job.outline] || "";
    if (openings) hint = `${count(openings, "opening")} · shape ${openings === 1 ? "it" : "them"} in the Outline view.`;
    if (S.gapsGone) hint = S.gapsGone;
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
    showInside();
    sayInside();
    showStandOff();
  }

  // Every change to a setting comes through here. What stood under the Save
  // button, and a file that could not be read, are about the wall before it.
  function changed(atOnce, fitGrid = true) {
    showBacking = false;
    S.touched = true;
    S.note = null;
    S.refusal = "";
    // The wall that comes back is the relief as it was last read.
    if (S.relief) {
      S.flip = Boolean(S.relief.flip);
      S.turns = Number(S.relief.turns) || 0;
    }
    askSoon(atOnce, fitGrid);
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
    if (key === "rows" && number !== S.job.rows) delete heldLayout.rows;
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

  // The place the boxes hold: the chosen one, or a wall's one dot; null
  // for none.
  function boxedPlace() {
    const places = placesOf(S.job);
    if (S.placeChosen !== null && places[S.placeChosen]) return S.placeChosen;
    return oneDot(S.job) ? 0 : null;
  }

  function showPointBoxes(skip = "") {
    const places = placesOf(S.job);
    const k = boxedPlace();
    const place = k === null ? null : places[k];
    // Across and up for a dot (or for the first dot, before there is one);
    // Reach for any place.
    const dot = place ? place.kind === "point" : places.length === 0;
    hide("#tessPointAcrossField", !dot);
    hide("#tessPointUpField", !dot);
    hide("#tessRingField", !(place || places.length === 0));
    const point = place ? [place.x, place.y, place.reach] : null;
    const wall = wallSize();
    POINT_BOXES.forEach(([selector, index]) => {
      if (selector === skip || beingTyped(selector)) return;
      const number = point && wall ? point[index] * wall[index === 1 ? 1 : 0] : null;
      show(selector, number, true);
    });
  }

  // A typed place or ring sets the chosen dot, or places one, or sets the
  // chosen place's Reach. A place past the wall's edge lands on the edge; a
  // ring may reach past the wall. What is typed is one step to undo, taken
  // when the box is left.
  let typedBefore;
  function pointTyped(selector, index, leaving) {
    const number = typed(selector);
    const wall = wallSize();
    const places = placesOf(S.job);
    const k = boxedPlace();
    const place = k === null ? null : places[k];
    const takes = place ? index === 2 || place.kind === "point" : places.length === 0;
    if (number === null || !wall || !pointed(S.job) || !takes || (index === 2 && !(number > 0))) {
      if (leaving) {
        if (typedBefore !== undefined) placesChanged(typedBefore);
        typedBefore = undefined;
        showPointBoxes();
      }
      return;
    }
    if (typedBefore === undefined) typedBefore = placesNow();
    if (!place || place.kind === "point") {
      const point = place ? [place.x, place.y, place.reach] : [0.5, 0.5, ringStart(S.job)];
      if (index === 2) point[2] = number / wall[0];
      else point[index] = clamp(number / wall[index], 0, 1);
      setPlaceAt(place ? k : 0, dotPlace(point));
    } else {
      setPlaceAt(k, { ...place, reach: number / wall[0] });
    }
    if (leaving) {
      placesChanged(typedBefore);
      typedBefore = undefined;
    }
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
    const point = oneDot(S.job);
    const after = wallSize();
    if (!point || !before || !after) return;
    if (point[2] * before[0] > farCorner(point, before) + 1e-6) return;
    const scale = pixelsPerMm();
    const most = farCorner(point, after) - (scale > 0 ? RING_PX / scale : 0);
    if (most > 0 && point[2] * after[0] > most) {
      setDot([point[0], point[1], most / after[0]]);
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
    const refit = depth.key === "smallest_mm" && !S.job.smooth_fit;
    if (refit) S.job.smooth_fit = true;
    if (!refit && S.job[depth.key] === null) {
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
  // too, with the file that is already loaded. Either is a step of the
  // wall's once it lands (requested 2026-12-09), unless an Undo or Redo asked
  // for it: then `landed` is told whether it landed, and finishes the step.
  async function readRelief(file, flip, turns, landed = null) {
    // What was changed before is a step of its own.
    if (!landed) recordStep(true);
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
    // Undo and Redo are greyed while it is read (requested 2026-12-09).
    syncHistory();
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
      if (landed) landed(false);
      syncHistory();
      return;
    }
    const before = S.relief;
    const wall = wallSize();
    if (file !== S.file) {
      S.selected = null;
      if (!landed) clearWallArtwork();
      // A new studio wall starts with a clean surface, ready for edits on
      // either the wall or one tile. A saved wall restores its own switch.
      S.patternOn = Boolean(window.claylineWallStudio && !landed);
      readPattern();
      // A new wall, not the one a file was opened as.
      if (!landed) wallArrives(file);
      S.made = null;
      S.projectName = null;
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
    askSoon(true, !landed);
    if (landed) landed(true);
    else recordStep(true);
    syncHistory();
  }

  // A flat face of any size, with no file behind it. It starts as wide as the
  // wall is set and as tall as it is asked for, or half as wide, with the rows
  // that leave its tiles nearest to square, and with Weaves and Images on:
  // they are what it is for. The wall is asked for by whoever started it.
  // A blank wall starts at 36 × 24 inches. A picture brings its own proportions.
  const blankHeight = (width) => width * 2 / 3;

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
    S.made = null;
    S.projectName = null;
    S.relief = {
      blank: true, kind: "blank", name: BLANK_TITLE, filename: "", relief_id: "", flip: false, turns: 0,
    };
    outlineFollowsRelief();
    S.blankHeight = Number.isFinite(height) && height > 0
      ? clamp(height, WALL_LEAST, WALL_MOST)
      : blankHeight(S.job.wall_width_mm);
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

  // A blank wall is one step of the wall's (requested 2026-12-09).
  function clearWallArtwork() {
    if (!window.claylineWallStudio) return;
    window.claylineWeaveMode.clearWallSurface();
    Object.assign(S.job, {
      tile_settings: null, weave_lays: [], image_lays: [], weave_skips: [], image_skips: [],
    });
  }

  function newBlank() {
    recordStep(true);
    wallArrives(null);
    clearWallArtwork();
    startBlank(null);
    showAll();
    askSoon(true);
    recordStep(true);
  }

  function copyMeshSurface() {
    const mesh = window.claylineWeaveMode;
    if (!S.relief || !S.showing || S.reading || S.saving || !mesh.meshSurfaceName()) return;
    recordStep(true);
    if (!mesh.copyMeshSurface()) return;
    Object.assign(S.job, {
      tile_settings: null, weave_lays: [], image_lays: [], weave_skips: [], image_skips: [],
    });
    S.patternOn = true;
    $("#tessPattern").checked = true;
    readPattern();
    openPatternPanels();
    changed(true);
    recordStep(true);
  }

  // A picture goes on a blank wall of its own proportions as one of Mesh
  // Mode's Images, fitted to the whole wall, with Weaves and Images on
  // (requested 2026-12-06). Its Scale, Skew and Fit to wall are then the
  // Image's own. A wall already loaded stays as it was if the picture cannot
  // be laid on one.
  async function readPicture(file) {
    // What was changed before is a step of its own; the picture is one.
    recordStep(true);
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
    // Undo and Redo are greyed while it is read (requested 2026-12-09).
    syncHistory();
    const mesh = window.claylineWeaveMode;
    let added = null;
    let failure = null;
    // Mesh Mode's Weaves and Images just before the picture's Image goes on,
    // when the wall has been left while the picture was read: the picture's
    // step starts there, so a wall Undo takes the Image away and leaves
    // what was changed in Mesh Mode meanwhile.
    let meshBefore = null;
    const beforeAdding = () => {
      if (window.claylineWallStudio) return clearWallArtwork();
      if (S.showing) return;
      try {
        meshBefore = mesh.readWallStep(() => mesh.wallSnapshot(), true).pattern_json;
      } catch {
        meshBefore = null;
      }
    };
    // The Image that arrives turns the wall's switch on below, with the
    // wall it belongs on, not here.
    placingPicture = true;
    try {
      if (!mesh || typeof mesh.addPictureImage !== "function") throw new Error("");
      added = await mesh.addPictureImage(file, {
        beforeAdding, freshWall: Boolean(window.claylineWallStudio),
        stillWanted: () => turn === readTurn && (!window.claylineWallStudio || S.showing),
      });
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
      syncHistory();
      return;
    }
    const wide = Number(added.width);
    const tall = Number(added.height);
    wallArrives(null);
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
    // The picture's Image is part of its step, even if the wall was left
    // while it was read.
    recordStep(true, meshBefore === null ? {} : { weaves: meshBefore });
  }

  // A picture goes on a blank wall, and a saved wall opens as itself
  // (requested 2026-12-08); anything else is read as a relief.
  function take(file) {
    if (!file) return;
    const name = String(file.name || "");
    if (name.toLowerCase().endsWith(PROJECT_SUFFIX)) window.claylineProjectFiles?.open(file, name);
    else if (PICTURE.test(name)) readPicture(file);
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
  function readPattern(wallEdit = false) {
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
    if (wallEdit && window.claylineWallStudio && S.pattern && S.job.tile_settings)
      overrideTileFields(S.pattern, held.pattern);
    patternJson = json;
    S.pattern = held.pattern;
    patternCount += 1;
    patternMarks.set(S.pattern, patternCount);
    keepChoicesToPattern();
    return true;
  }

  // A Weave or an Image gone by any way (Reset, a texture, Undo, a project)
  // takes its choice and every tile's own settings for it along: a Weave
  // added later starts across the wall (requested 2026-12-09).
  function keepChoicesToPattern() {
    if (!S.pattern) return;
    const counts = { weaves: termCount(S.pattern, "weaves"), images: termCount(S.pattern, "images") };
    Object.entries(counts).forEach(([kind, count]) => {
      [kind === "weaves" ? "weave_lays" : "image_lays", kind === "weaves" ? "weave_skips" : "image_skips"]
        .forEach((key) => {
          if (Array.isArray(S.job[key]) && S.job[key].length > count) S.job[key] = S.job[key].slice(0, count);
        });
    });
    const all = S.job.tile_settings;
    if (!all || typeof all !== "object") return;
    const kept = {};
    Object.entries(all).forEach(([name, own]) => {
      const cleaned = cleanOwn({
        weaves: (own?.weaves || []).map((row, i) => i < counts.weaves || row?.local ? row : null),
        images: (own?.images || []).map((row, i) => i < counts.images || row?.local ? row : null),
      });
      if (cleaned) kept[name] = cleaned;
    });
    S.job.tile_settings = Object.keys(kept).length ? kept : null;
  }

  // The Weaves and Images are looked at again. A drag asks for the wall after
  // a pause; a finished change asks at once.
  function lookAtPattern(atOnce) {
    if (!S.patternOn) return;
    if (readPattern(true)) changed(atOnce);
    // A slider's release often repeats its last input. Send that pending
    // value now instead of leaving it on the typing timer.
    else if (atOnce && (planTimer || surfaceTimer)) askSoon(true);
    else render();
  }

  // Mesh Mode says its Weaves and Images have changed while the wall is
  // showing, or the wall's own Inside, Supports or Vase mode in its lent
  // controls (requested 2026-12-08).
  function patternChanged(atOnce) {
    heardFromMeshMode = true;
    if (landing) return;
    if (readInside()) {
      if (S.patternOn) readPattern();
      changed(true);
      return;
    }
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
    if (landing) return;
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
    // Start on the wall. The dedicated Surface tab has its own pattern controls.
    if (window.claylineWallStudio) return;
    const strip = $("#weaveStrip");
    if (strip) window.claylinePalette?.reveal(strip);
    const row = $("#tessPatternRow");
    if (row) window.claylinePalette?.reveal(row);
  }

  // One tooltip, said for a wall. Mesh Mode keeps its own copy of a tooltip
  // it swaps for a reason while the control is greyed, so that copy is changed
  // too, and so is the control inside it, which Mesh Mode gives the same
  // tooltip whenever it greys or frees the control. Gives back what puts it
  // right again, the control's included, so no wall words stay in Mesh Mode.
  function swapTitle(part, words) {
    const kept = part.dataset.enabledTitle;
    const before = part.getAttribute("title");
    const inner = kept === undefined ? null : part.querySelector("input, select, textarea");
    if (kept !== undefined) part.dataset.enabledTitle = words;
    if (kept === undefined || before === kept) part.setAttribute("title", words);
    if (inner && inner.getAttribute("title") === kept) inner.setAttribute("title", words);
    return () => {
      if (inner && inner.getAttribute("title") === words) inner.setAttribute("title", kept);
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

  // A small word on a panel's heading saying whose its settings are: Mesh
  // Mode's shared with the wall, or the wall's own (requested 2026-12-08).
  // Gives back what takes it off again; one kept for good gives back nothing.
  function tagHeading(panel, words, keep = false) {
    const title = panelTitle(panel) || panel?.querySelector("h2");
    if (!title || !title.parentNode) return () => {};
    let tag = title.parentNode.querySelector(".tess-whose");
    if (!tag) {
      tag = document.createElement("small");
      tag.className = "tess-whose";
      const siblings = [...title.parentNode.childNodes];
      title.parentNode.insertBefore(tag, siblings[siblings.indexOf(title) + 1] || null);
    }
    tag.textContent = words;
    return keep ? () => {} : () => tag.remove();
  }

  // The wall's own Inside, Supports and Vase mode go into Mesh Mode's
  // controls while they sit on this rail. The job holds the five settings a
  // print file takes; the rest of what the controls hold (rib spacing, what
  // supports build) is kept in S.inside. Nothing of a pot's is changed.
  function showInside() {
    const mesh = window.claylineWeaveMode;
    if (!lentFrom.size || !mesh || typeof mesh.lendInside !== "function") return;
    try {
      S.inside = mesh.insideFor(S.job, S.inside);
      mesh.lendInside(S.inside);
    } catch {
      return;
    }
    sayInside();
  }

  // What the lent controls hold now, taken into the wall. Says whether any
  // of the job's five settings moved.
  function readInside() {
    const mesh = window.claylineWeaveMode;
    if (!lentFrom.size || !mesh || typeof mesh.insideNow !== "function") return false;
    let now = null;
    try {
      now = mesh.insideNow();
    } catch {
      return false;
    }
    S.inside = now.record;
    const moved = INSIDE_KEYS.some((key) => S.job[key] !== now.job[key]);
    if (moved) S.job = { ...S.job, ...now.job };
    sayInside();
    return moved;
  }

  // The settings a tile opened in Mesh Mode takes with it: the wall's, as
  // its print files have them. A one-line tile's are none at all.
  function insideOfTile(job) {
    const mesh = window.claylineWeaveMode;
    if (!mesh || typeof mesh.insideFor !== "function") return null;
    const own = job.design === "line" ? INSIDE_START : job;
    try {
      return mesh.insideFor(own, S.inside);
    } catch {
      return null;
    }
  }

  // The closed heading's line, the Supports row and what a one-line tile greys.
  function insideWords(job) {
    if (job.design === "line") return "One open line · nothing inside";
    const interior = INTERIOR_WORDS[job.interior] || INTERIOR_WORDS.hollow;
    const layers = (count) => `${count} ${count === 1 ? "layer" : "layers"}`;
    let edges = "open edges";
    if (job.interior === "solid") edges = "clay all through";
    else if (job.interior === "infill" && job.bottom_layers && job.roof_layers) {
      edges = `edges closed ${layers(job.bottom_layers)} and ${layers(job.roof_layers)}`;
    } else if (job.interior === "infill" && job.roof_layers) {
      edges = `last edge closed ${layers(job.roof_layers)}`;
    } else if (job.bottom_layers) edges = `edge it stands on closed ${layers(job.bottom_layers)}`;
    const said = [interior, edges];
    if (job.vase && job.interior === "hollow") said.push("one unbroken line");
    if (job.supports) said.push("supports");
    return said.join(" · ");
  }

  function sayInside() {
    const job = S.job;
    const line = job.design === "line";
    say("#tessInsideSummary", insideWords(job));
    hide("#tessInsideOneLine", !line);
    const host = $("#tessInsideHost");
    if (host) {
      host.classList.toggle("is-greyed", line);
      if (line) host.setAttribute("inert", "");
      else host.removeAttribute("inert");
    }
    const toggle = $("#tessSupports");
    const on = Boolean(job.supports) && !line;
    if (toggle.checked !== on) toggle.checked = on;
    const patterned = hasWallPattern();
    // Off and greyed where the wall can't have them; on, it stays usable, so
    // they can always be turned off.
    toggle.disabled = line || (patterned && !on);
    say("#tessSupportsWord", `Supports · ${on ? "on" : "off"}`);
    say("#tessSupportsHint", patterned && !line ? SUPPORTS_PATTERNED : on ? SUPPORTS_ON_HINT : SUPPORTS_OFF_HINT);
    hide("#tessSupportsHost", !on);
  }

  // Mesh Mode's Printer, Pattern and Images panels sit on this rail while the
  // wall is showing, and go home before Mesh Mode is seen again. An empty
  // piece of text keeps each one's place there: it changes nothing about how
  // the rail is laid out.
  function lend(lending) {
    if (!lending) {
      // The Inside controls go home holding what they held before the wall
      // showed, never the wall's (requested 2026-12-08).
      if (lentFrom.size) window.claylineWeaveMode?.returnInside?.();
      lentFrom.forEach((place, panel) => {
        const home = place.parentNode;
        if (!home) return;
        home.insertBefore(panel, place);
        home.removeChild(place);
      });
      lentFrom.clear();
      lendTermLays(false);
      tileWordsSaid = "";
      tileWordsBefore.splice(0).reverse().forEach((putBack) => putBack());
      wordsBefore.splice(0).forEach((putBack) => putBack());
      showAmplitudeBoth();
      showOnEachTile();
      return;
    }
    LENT_PANELS.forEach(([selector, hostSelector, whose]) => {
      const panel = $(selector);
      const host = $(hostSelector);
      const home = panel ? panel.parentNode : null;
      if (!home || !host || lentFrom.has(panel)) return;
      const place = document.createTextNode("");
      home.insertBefore(place, panel);
      host.append(panel);
      if (whose) wordsBefore.push(tagHeading(panel,
        window.claylineWallStudio && hostSelector === "#tessPatternHost" ? OWN : whose));
      if (window.claylineWallStudio && panel.dataset.weaveSection === "pattern") {
        const title = panelTitle(panel);
        if (title) {
          const toggle = title.closest("button");
          const label = toggle?.getAttribute("aria-label");
          wordsBefore.push(swapWords(title, "Detailed weave controls"));
          if (toggle && label) {
            toggle.setAttribute("aria-label", title.textContent);
            wordsBefore.push(() => toggle.setAttribute("aria-label", label));
          }
        }
      }
      // Another Weave or Image picked in the panel: its own far end.
      if (!panel.dataset.depthWatch) {
        panel.dataset.depthWatch = "1";
        panel.addEventListener("click", () => window.setTimeout(showDepthMost, 0));
      }
      lentFrom.set(panel, place);
    });
    lendTermLays(true);
    showInside();
    if (wordsSaid) return;
    wordsSaid = true;
    wordsBefore.push(() => { wordsSaid = false; });
    tagHeading($('section[data-section="inside"]'), OWN, true);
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
    sayTileWords();
  }

  // The mode buttons say when the wall is shown and when it is put away. The
  // printer, or the Weaves and Images, may have changed in Mesh Mode meanwhile.
  function shown(showing) {
    // What was changed on the wall last is its step before the panels go home.
    if (S.showing && !showing) recordStep(true);
    S.showing = Boolean(showing);
    lend(S.showing);
    if (!S.showing) {
      // Any of Mesh Mode's settings can change while the wall is away, so
      // the print files' figures no longer stand.
      S.exact = null;
      S.fromFiles = null;
      // Away from the wall, its 3D view lets go of everything it holds and
      // is not asked for. It opens again when the wall is back.
      dropSurface();
      closeViewer();
      return;
    }
    viewerRefused = false;
    const printerNew = printerMoved() && Boolean(S.relief);
    const tileNew = tileCameBack;
    tileCameBack = false;
    // Opening a project activates this mode before takeWallSettings restores
    // its layers. Reading the previous surface now would prune the incoming
    // per-tile placement, skips and local edits. landWall plans once it's ready.
    if (landing) return;
    if (readPattern() || printerNew || tileNew || planDeferred) {
      changed(true);
    } else {
      askSurfaceSoon(true);
      render();
    }
    // What was changed in Mesh Mode meanwhile is Mesh Mode's, not a step here.
    rebaseSteps(true);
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

  // The plan asks for the flat picture only while that tab is selected.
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
    planDeferred = false;
    // A different edit superseded the calculation. Keep any requested
    // draft as it stood, and let history retry the fit if it returns here.
    finishGridFit(null, true);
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
    pendingSurfaceProblem = null;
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
  const editingWall = () => S.showing && window.claylineSurfaceEditor?.wallVisible?.();

  // The 3D view is asked for at the same moments as the wall's plan, with
  // the same pause after typing, and only while it is showing.
  function askSurfaceSoon(atOnce) {
    if (!S.relief || S.reading) return;
    if (!threeShowing() && !editingWall()) {
      // A result from an editor that just closed must never be cached as
      // the answer to a subsequent edit made in the flat wall view.
      const pending = surfaceAsked || pendingSurfaceProblem?.asked;
      if (pending && pending !== keyOf(surfaceRequest())) dropSurface();
      return;
    }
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
    const request = surfaceRequest();
    surfaceAsked = keyOf(request);
    let answer = null;
    let failure = null;
    try {
      answer = await withRelief(async () => {
        // A re-upload may replace the relief id. The rest of the request
        // belongs to this exact edit, even if the controls have moved on.
        if (request.relief_id) request.relief_id = S.relief.relief_id;
        return answerOf(await send("/surface", { ...request, picture: true }, controller.signal));
      });
    } catch (error) {
      failure = error;
    }
    if (turn !== surfaceTurn) return;
    // Retry once. After that show a failed preview, never the last grid
    // with the "updating" indicator removed.
    if (!failure && answer && answer.overtaken === true) {
      if (again) {
        askSurface(false);
        return;
      }
      failure = true;
    }
    surfaceAbort = null;
    surfaceAsked = "";
    S.surfaceWorking = false;
    // Any failure of the 3D view is said in the one plain sentence about it:
    // the wall itself is the flat picture's to judge.
    const surface = failure
      ? { kind: "failed", problems: [], words: NO_SURFACE, request, asked: "" }
      : surfaceFrom(answer, request);
    // A bed check can finish in 3D before the plan has found a fitting grid.
    // Keep the last good preview until we know whether this problem stands.
    if (surface.kind === "problems" && gridFit && !planDeferred) {
      pendingSurfaceProblem = surface;
      S.surfaceWorking = true;
      return;
    }
    S.surface = surface;
    S.grid = S.surface.kind === "grid" ? S.surface.grid : null;
    // Repeating tiles need the planner's placement decisions in the editor.
    // Smooth layouts have no repeats. Finish their print checks on close.
    if (planDeferred && !inSmooth(S.job)) askPlan();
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
    const grid = {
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
    gridListed.set(grid, Array.isArray(sent.tiles) ? sent.tiles.length : 0);
    return grid;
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
        const sections = tile.back_sections_mm;
        if (Array.isArray(sections) && sections.length > 1 && sections.every((line, k) => (
          Array.isArray(line) && Number.isFinite(line[0]) && (!k || line[0] > sections[k - 1][0])
          && Array.isArray(line[1]) && line[1].length >= 2 && line[1].every(isPoint)
        ))) kept.back_sections_mm = sections;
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
    dropNear(false);
    nearLook = null;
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

  function canPickSolid() {
    return Boolean(window.claylineWallStudio && S.look === "3d" && S.grid?.tiles?.length
      && viewer && viewerShows === S.grid && S.surface?.kind === "grid"
      && !S.working && !S.surfaceWorking && view() === "wall");
  }

  function clearSelection() {
    if (S.tileBusy || !S.selected) return;
    S.selected = null;
    S.tileNote = "";
    render();
  }

  function pickSolid(tile) {
    if (!canPickSolid() || S.saving || S.tileBusy) return;
    if (tile) pick(tile.row, tile.column);
    else clearSelection();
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
        made = maker && typeof maker.open === "function" ? maker.open($("#tess3dView"), {
          looked: lookedAt,
          pick: window.claylineWallStudio ? pickSolid : undefined,
        }) : null;
      } catch {
        made = null;
      }
      viewer = made && typeof made.show === "function" ? made : null;
      viewerRefused = !viewer;
    }
    if (viewer && viewerShows !== grid) {
      try {
        // The part shown up close was of the grid before; the view says
        // where it looks again once it has drawn the new one.
        dropNear(false);
        viewer.show(grid, window.claylineWeaveMode?.surface?.model()?.layer);
        viewerShows = grid;
      } catch {
        closeViewer();
        viewerRefused = true;
      }
    }
    // The tiles that may sag are red in 3D too (requested 2026-12-07).
    const sagging = S.plan && S.plan.ok ? S.plan.sag : [];
    const support = showBacking && S.plan?.ok ? backingTiles(S.plan) : [];
    const key = [sagging, support].map((tiles) =>
      tiles.map((tile) => `${tile.row},${tile.column}`).join(" ")).join("|");
    if (viewer && typeof viewer.tint === "function" && key !== viewerTinted) {
      try {
        viewer.tint(sagging.map((tile) => ({ row: tile.row, column: tile.column })), support);
        viewerTinted = key;
      } catch {
        // The wall stays drawn in its own clay.
      }
    }
    viewer?.select?.(S.selected?.left ? null : S.selected);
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

  // ------------------------------------------------------------- up close
  // Skip layers, fades and Start and End plain show on a big wall once
  // either view is brought up close (requested 2026-12-09): the whole
  // wall's 3D grid and its picture are coarser than a layer there. The
  // part of the wall in view is asked for again, one row to each printed
  // layer, each row where its tile lays that layer.

  // A layer drawn taller than this many pixels in 3D asks for the part in
  // view; it goes again once a layer is drawn shorter than the second.
  const NEAR_PX = 3;
  const NEAR_BACK_PX = 2.5;

  // A printed layer, fired, on the wall the plan on screen is of.
  function firedLayer() {
    const facts = S.plan && S.plan.facts;
    if (!facts) return 0;
    return Number(facts.layer_mm) * (1 - (Number(facts.shrinkage_percent) || 0) / 100);
  }

  // Whether `outer` holds all of `box`, each [left, bottom, right, top].
  const holds = (outer, box) => Boolean(outer && box) && box[0] >= outer[0] - 1e-6
    && box[1] >= outer[1] - 1e-6 && box[2] <= outer[2] + 1e-6 && box[3] <= outer[3] + 1e-6;

  // What the route answered of a part of the wall, checked: where it is,
  // fired, its samples and the tiles it holds whole; or null.
  function partFrom(answer) {
    const part = answer && answer.ok === true && answer.overtaken !== true ? answer.part : null;
    if (!part || typeof part !== "object") return null;
    const { columns, rows } = part;
    if (!(Number.isInteger(columns) && columns >= 2 && Number.isInteger(rows) && rows >= 2)) return null;
    const [x, y, width, height] = ["x_mm", "y_mm", "width_mm", "height_mm"].map((key) => Number(part[key]));
    if (![x, y, width, height].every(Number.isFinite) || !(width > 0 && height > 0)) return null;
    const inside = Array.isArray(part.inside)
      ? part.inside.filter((index) => Number.isInteger(index) && index >= 0)
      : [];
    return { part, columns, rows, x, y, width, height, inside, box: [x, y, x + width, y + height] };
  }

  // A tile of the whole grid placed from the part's bottom left instead of
  // the wall's.
  function tileFrom(tile, x, y) {
    const moved = { ...tile, x_mm: tile.x_mm - x, y_mm: tile.y_mm - y };
    if (tile.outline_mm) moved.outline_mm = tile.outline_mm.map(([u, v]) => [u - x, v - y]);
    if (tile.back_mm) moved.back_mm = tile.back_mm.map(([up, out]) => [up - y, out]);
    if (tile.back_sections_mm) {
      moved.back_sections_mm = tile.back_sections_mm.map(([u, line]) => [
        u - x, line.map(([up, out]) => [up - y, out]),
      ]);
    }
    return moved;
  }

  // The part as the 3D view draws it: a grid of its own with the tiles it
  // holds whole, or null when it has none or cannot be read.
  function nearGrid(read, grid) {
    if (!read || !grid || !grid.tiles.length || gridListed.get(grid) !== grid.tiles.length) return null;
    const { part, columns, rows, x, y } = read;
    if (typeof part.heights !== "string" || typeof part.joint !== "string") return null;
    let raw = null;
    let gaps = null;
    try {
      raw = bytesOf(part.heights);
      gaps = bytesOf(part.joint);
    } catch {
      return null;
    }
    const samples = columns * rows;
    if (raw.length !== samples * 4 || gaps.length !== samples) return null;
    const bytes = new DataView(raw.buffer);
    const heights = new Float32Array(samples);
    for (let at = 0; at < samples; at += 1) {
      const out = bytes.getFloat32(at * 4, true);
      heights[at] = Number.isFinite(out) ? out : 0;
    }
    const inside = read.inside.filter((index) => index < grid.tiles.length);
    if (!inside.length) return null;
    const near = {
      columns,
      rows,
      width_mm: read.width,
      height_mm: read.height,
      depth_mm: grid.depth_mm,
      heights,
      joint: gaps,
      tiles: inside.map((index) => tileFrom(grid.tiles[index], x, y)),
      design: grid.design,
      back: grid.back,
      coil_mm: grid.coil_mm,
      rail: null,
      x_mm: x,
      y_mm: y,
      inside,
    };
    if (grid.backs) near.backs = grid.backs;
    return near;
  }

  // Where the 3D view looks, told each time it has moved: up close, the
  // part in view is asked for after a pause, unless the part shown holds it;
  // further off, the whole grid's tiles come back.
  function lookedAt(look) {
    nearLook = look;
    if (!viewer || !S.grid) return;
    const layer = firedLayer();
    const near = layer > 0 && look && look.facing && look.box && look.mmPerPx > 0
      && layer / look.mmPerPx > (nearShown || nearTimer ? NEAR_BACK_PX : NEAR_PX);
    if (!near) {
      dropNear(true);
      return;
    }
    window.clearTimeout(nearTimer);
    nearTimer = 0;
    if (nearShown && nearShown.grid === S.grid && holds(nearShown.box, look.box)) return;
    nearTimer = window.setTimeout(askNear, TYPING_PAUSE_MS);
  }

  // Stops asking for a part; `off` takes the one shown off the view too.
  function dropNear(off) {
    window.clearTimeout(nearTimer);
    nearTimer = 0;
    nearTurn += 1;
    if (nearAbort) nearAbort.abort();
    nearAbort = null;
    if (off && nearShown && viewer && typeof viewer.showPart === "function") {
      try {
        viewer.showPart(null);
      } catch {
        // The view keeps what it shows.
      }
    }
    nearShown = null;
  }

  async function askNear() {
    nearTimer = 0;
    const look = nearLook;
    const grid = S.grid;
    const surface = S.surface;
    if (!viewer || typeof viewer.showPart !== "function" || !grid || !look || !look.box) return;
    if (!surface || surface.kind !== "grid" || surface.grid !== grid) return;
    nearTurn += 1;
    const turn = nearTurn;
    if (nearAbort) nearAbort.abort();
    const controller = new AbortController();
    nearAbort = controller;
    const [left, bottom, right, top] = look.box;
    let answer = null;
    try {
      answer = await answerOf(await send("/surface", {
        ...surface.request,
        picture: true,
        part: { x_mm: left, y_mm: bottom, w_mm: right - left, h_mm: top - bottom, focus_mm: look.focus },
      }, controller.signal));
    } catch {
      answer = null;
    }
    if (turn !== nearTurn || S.grid !== grid || !viewer) return;
    nearAbort = null;
    const near = nearGrid(partFrom(answer), grid);
    if (!near) return;
    try {
      viewer.showPart(near);
      nearShown = { grid, box: [near.x_mm, near.y_mm, near.x_mm + near.width_mm, near.y_mm + near.height_mm] };
    } catch {
      nearShown = null;
    }
  }

  // The most the flat wall is enlarged: about four coils across the view,
  // the clay's own detail.
  function mostZoom() {
    const facts = S.plan && S.plan.ok ? S.plan.facts : null;
    if (!facts) return 1;
    const coil = Number(facts.coil_mm) * (1 - (Number(facts.shrinkage_percent) || 0) / 100);
    const wide = Number(facts.wall_fired[0]);
    return coil > 0 && wide > 0 ? Math.max(1, wide / (4 * coil)) : 1;
  }

  const share = (part) => `${at(part * 100)}%`;

  // A pointer's place in the wall's view, as shares of its width and height.
  function inView(event) {
    const box = $("#tessWallView").getBoundingClientRect();
    if (!(box.width > 0 && box.height > 0) || !Number.isFinite(event.clientX)) return [0.5, 0.5];
    return [clamp((event.clientX - box.left) / box.width, 0, 1), clamp((event.clientY - box.top) / box.height, 0, 1)];
  }

  // Enlarged `scale` times round the place in view [x, y], which stays put.
  function zoomTo(scale, [x, y]) {
    const next = clamp(scale, 1, mostZoom());
    const across = zoom.left + x / zoom.scale;
    const down = zoom.top + y / zoom.scale;
    zoom.scale = next;
    zoom.left = clamp(across - x / next, 0, 1 - 1 / next);
    zoom.top = clamp(down - y / next, 0, 1 - 1 / next);
    showZoom();
  }

  // The wall drawn as enlarged: its picture, tiles, marks and notes on one
  // sheet, that many times the view, the view showing its part of it. The
  // marks drawn at their own size in pixels are drawn again.
  function showZoom() {
    const sheet = $("#tessWallSheet");
    const frame = $("#tessWallView");
    if (!sheet || !frame) return;
    if (!(zoom.scale > 1 + 1e-9)) Object.assign(zoom, { scale: 1, left: 0, top: 0 });
    const enlarged = zoom.scale > 1;
    if (enlarged) {
      sheet.setAttribute("style", [
        `left: ${share(-zoom.left * zoom.scale)}`,
        `top: ${share(-zoom.top * zoom.scale)}`,
        `width: ${share(zoom.scale)}`,
        `height: ${share(zoom.scale)}`,
      ].join("; "));
    } else if (sheet.getAttribute("style") !== null) {
      sheet.removeAttribute("style");
    }
    frame.classList.toggle("is-enlarged", enlarged);
    if (S.plan && gridPlan === S.plan) {
      drawGrowPoint();
      drawTurns();
    }
    partSoon();
    showLayerHint();
  }

  // The part of the wall in view, while it is enlarged past the picture's
  // own detail: [left, bottom, right, top], fired, and its middle; or null.
  function partWanted() {
    const plan = S.plan;
    if (!(zoom.scale > 1) || !plan || !plan.ok || !plan.facts || !plan.picture || gridPlan !== plan) return null;
    // The picture's own pixels against the screen's, on a sharp screen too.
    const sharp = Number(window.devicePixelRatio) > 0 ? Number(window.devicePixelRatio) : 1;
    const shown = $("#tessWallView").getBoundingClientRect().width * zoom.scale * sharp;
    if (!(plan.pictureWide > 0) || !(shown > plan.pictureWide)) return null;
    const [wide, tall] = plan.facts.wall_fired;
    const left = zoom.left * wide;
    const right = (zoom.left + 1 / zoom.scale) * wide;
    const top = (1 - zoom.top) * tall;
    const bottom = (1 - zoom.top - 1 / zoom.scale) * tall;
    return { box: [left, bottom, right, top], focus: [(left + right) / 2, (bottom + top) / 2] };
  }

  // Whether a wall's Weaves or Images change from one layer to the next:
  // Skip layers, with its plain start and end, or a fade, on one that lays
  // anything.
  function changesByLayer(pattern) {
    if (!pattern || typeof pattern !== "object") return false;
    const weaves = [pattern.settings, ...(pattern.extra_weaves || []).map((entry) => entry && entry.settings)]
      .filter((settings) => settings && settings.wave_on !== false && Number(settings.amplitude) > 0);
    const images = (Array.isArray(pattern.images) ? pattern.images : [])
      .filter((image) => image && image.enabled !== false && Number(image.amplitude) > 0);
    return [...weaves, ...images].some((own) => own.layer_skip_enabled === true
      || Number(own.fade_in_layers) > 0 || Number(own.fade_out_layers) > 0);
  }

  // The wall view's one line under the wall, while its place tools are away
  // (requested 2026-12-09): a wall whose pattern changes layer by layer,
  // drawn with a layer shorter than NEAR_PX pixels, says to zoom in. The
  // part's own picture, once shown, has a row for each layer.
  function layerHint() {
    const plan = S.plan;
    if (!S.job || pointed(S.job) || !plan || !plan.ok || !plan.picture || gridPlan !== plan) return "";
    if (!changesByLayer(plan.request && plan.request.pattern)) return "";
    if (partShown && partShown.plan === plan) return "";
    const tall = firedLayer() * pixelsPerMm();
    return tall > 0 && tall < NEAR_PX ? WALL_LAYERS_HINT : "";
  }

  function showLayerHint() {
    if (S.job && pointed(S.job)) return;
    const words = layerHint();
    say("#tessWallSays", words);
    hide("#tessWallSays", !words);
  }

  // Asked for after a pause, unless the part shown holds the view.
  function partSoon() {
    window.clearTimeout(partTimer);
    partTimer = 0;
    const wanted = partWanted();
    if (!wanted) {
      dropPart();
      return;
    }
    if (partShown && partShown.plan === S.plan && holds(partShown.box, wanted.box)) return;
    partTimer = window.setTimeout(askPart, TYPING_PAUSE_MS);
  }

  function dropPart() {
    window.clearTimeout(partTimer);
    partTimer = 0;
    partTurn += 1;
    if (partAbort) partAbort.abort();
    partAbort = null;
    partShown = null;
    const picture = $("#tessWallPart");
    if (picture && picture.getAttribute("src") !== null) picture.removeAttribute("src");
    hide("#tessWallPart", true);
    showLayerHint();
  }

  async function askPart() {
    partTimer = 0;
    const plan = S.plan;
    const wanted = partWanted();
    if (!wanted) return;
    partTurn += 1;
    const turn = partTurn;
    if (partAbort) partAbort.abort();
    const controller = new AbortController();
    partAbort = controller;
    const [left, bottom, right, top] = wanted.box;
    let answer = null;
    try {
      answer = await answerOf(await send("/surface", {
        ...wallOnly(plan.request),
        picture: true,
        part: {
          x_mm: left, y_mm: bottom, w_mm: right - left, h_mm: top - bottom, focus_mm: wanted.focus, picture: true,
        },
      }, controller.signal));
    } catch {
      answer = null;
    }
    if (turn !== partTurn || S.plan !== plan) return;
    partAbort = null;
    const read = partFrom(answer);
    const picture = read && read.part.picture;
    if (typeof picture !== "string" || !picture.startsWith("data:image/png;base64,")) return;
    const [wide, tall] = plan.facts.wall_fired;
    const place = $("#tessWallPart");
    place.setAttribute("src", picture);
    place.setAttribute("style", [
      `left: ${share(read.x / wide)}`,
      `top: ${share(1 - (read.y + read.height) / tall)}`,
      `width: ${share(read.width / wide)}`,
      `height: ${share(read.height / tall)}`,
    ].join("; "));
    hide("#tessWallPart", false);
    partShown = { plan, box: read.box };
    showLayerHint();
  }

  // The wheel and a pinch enlarge the flat wall round the pointer, a drag
  // slides it while it is enlarged, and a double-click shows it whole
  // (requested 2026-12-09). Wired after the wall's own listeners, so a press
  // they took never slides it.
  function wireZoom(grid) {
    const usable = () => view() === "wall" && S.plan && S.plan.ok && mostZoom() > 1;
    grid.addEventListener("wheel", (event) => {
      if (!usable()) return;
      event.preventDefault();
      // Safari's pinch comes as its own gesture, never as the wheel too.
      if (pinched && event.ctrlKey) return;
      const lines = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? 400 : 1;
      const delta = clamp((Number(event.deltaY) || 0) * lines, -60, 60);
      zoomTo(zoom.scale * Math.exp(-delta * (event.ctrlKey ? 0.01 : 0.004)), inView(event));
    }, { passive: false });
    grid.addEventListener("gesturestart", (event) => {
      if (!usable()) return;
      event.preventDefault();
      pinched = 1;
    });
    grid.addEventListener("gesturechange", (event) => {
      if (!pinched || !(Number(event.scale) > 0)) return;
      event.preventDefault();
      const by = Number(event.scale) / pinched;
      pinched = Number(event.scale);
      zoomTo(zoom.scale * by, inView(event));
    });
    grid.addEventListener("gestureend", () => {
      pinched = 0;
    });
    grid.addEventListener("pointerdown", (event) => {
      slide = null;
      if (!(zoom.scale > 1) || event.button > 0 || pointDrag || pointClick || view() !== "wall") return;
      slide = { client: [event.clientX, event.clientY], from: [zoom.left, zoom.top], moved: false };
    });
    grid.addEventListener("pointermove", (event) => {
      if (!slide) return;
      const dx = event.clientX - slide.client[0];
      const dy = event.clientY - slide.client[1];
      if (!slide.moved && Math.hypot(dx, dy) < DRAG_PX) return;
      if (!slide.moved) {
        slide.moved = true;
        grid.classList.add("is-sliding");
        try {
          grid.setPointerCapture?.(event.pointerId);
        } catch {
          // The slide still follows the pointer while it is over the wall.
        }
      }
      const box = $("#tessWallView").getBoundingClientRect();
      if (!(box.width > 0 && box.height > 0)) return;
      zoom.left = clamp(slide.from[0] - dx / (box.width * zoom.scale), 0, 1 - 1 / zoom.scale);
      zoom.top = clamp(slide.from[1] - dy / (box.height * zoom.scale), 0, 1 - 1 / zoom.scale);
      showZoom();
    });
    const slid = (event) => {
      const was = slide;
      slide = null;
      if (!was || !was.moved) return;
      grid.classList.remove("is-sliding");
      try {
        grid.releasePointerCapture?.(event.pointerId);
      } catch {
        // Already let go.
      }
      // The click that ends a slide picks no tile.
      pointClick = true;
    };
    grid.addEventListener("pointerup", slid);
    grid.addEventListener("pointercancel", slid);
    grid.addEventListener("dblclick", (event) => {
      if (!(zoom.scale > 1)) return;
      event.preventDefault();
      zoom.scale = 1;
      showZoom();
    });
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
    render();
  }

  // Typing waits for a pause before it asks; a finished change asks at once.
  // A newer ask abandons the one before it.
  function askSoon(atOnce, fitGrid = true) {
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
    gridNote = "";
    if (fitGrid) gridFit = { step: null };
    S.working = true;
    // A plan computes clay, print time and sag, even without a picture.
    // It shares the drawing lock with the editor's grid. Let the grid go
    // first and keep Save and Open tile disabled until the full check lands.
    if (editingWall() && (S.surfaceWorking || inSmooth(S.job))) {
      planDeferred = true;
      render();
      return;
    }
    planAsked = wanted;
    if (atOnce) askPlan();
    else planTimer = window.setTimeout(askPlan, TYPING_PAUSE_MS);
    render();
  }

  async function askPlan(again = true) {
    planDeferred = false;
    planTimer = 0;
    const turn = planTurn;
    const controller = new AbortController();
    planAbort = controller;
    const request = planRequest();
    planAsked = keyOf(request);
    let answer = null;
    let failure = null;
    try {
      answer = await withRelief(async () => {
        if (request.relief_id) request.relief_id = S.relief.relief_id;
        return answerOf(await send("/plan", {
          ...request, picture: pictureWanted(), fit_grid: Boolean(gridFit),
        }, controller.signal));
      });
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
    if (gridFit && answer?.ok === false && answer.fit_grid && keyOf(request) === keyOf(planRequest())) {
      const { columns, rows } = answer.fit_grid;
      if (Number.isInteger(columns) && Number.isInteger(rows)
        && columns >= S.job.columns && rows >= S.job.rows
        && (columns > S.job.columns || rows > S.job.rows)) {
        // Tile dimensions use the existing counts to set the wall size.
        // Let that input finish before changing its multiplier.
        if (beingTyped("#tessTileWidth") || beingTyped("#tessTileHeight")) {
          gridFit.waiting = true;
          return;
        }
        fitTileCounts(columns, rows);
        return;
      }
    }
    finishGridFit();
    if (pendingSurfaceProblem) {
      S.surface = pendingSurfaceProblem;
      pendingSurfaceProblem = null;
      S.surfaceWorking = false;
      S.grid = null;
    }
    S.working = false;
    S.plan = failure
      ? { ...planFrom(null, request), problems: [sentenceOf(failure, NO_WALL)], asked: "" }
      : planFrom(answer, request);
    planAnswered();
    render();
  }

  // Save project snapshots all settings when requested. Only the counts
  // depend on the outstanding fit for that exact edit.
  function finishGridFit(counts = null, interrupted = false) {
    const fit = gridFit;
    gridFit = null;
    if (fit?.step && !interrupted) delete fit.step.pendingFit;
    if (fit?.save) {
      if (counts) Object.assign(fit.save.settings.job, counts);
      writeProject(fit.save);
    }
  }

  // Only the preview can propose counts. Apply them to the actual job and
  // run the normal plan and surface requests once, just like a manual edit.
  function fitTileCounts(columns, rows) {
    const added = [];
    if (columns > S.job.columns) added.push(count(columns - S.job.columns, "column"));
    if (rows > S.job.rows) {
      added.push(count(rows - S.job.rows, "row"));
      delete heldLayout.rows;
    }
    S.job.columns = columns;
    S.job.rows = rows;
    includeFitInStep(gridFit.step);
    finishGridFit({ columns, rows });
    showAll();
    changed(true, false);
    gridNote = `Added ${added.join(" and ")} to fit the printer.`;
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
      backing: sent.backing || {},
      facts,
      names: Array.isArray(sent.names) ? sent.names : [],
      // Each tile's outline on the wall, fired, when the tiles are not a grid:
      // a wall cut by an outline is a list of tiles too (requested 2026-12-07).
      // So is a wall whose tiles alternate the edge they stand on (requested
      // 2026-12-08).
      tiles: Array.isArray(sent.tiles) && facts
        && (facts.shape || plannedPointed(facts) || facts.outline || facts.alternate || facts.openings || facts.gaps)
        ? sent.tiles
        : [],
      // The holes the openings cut, each with the numbers of the openings in
      // it; what is said beside an opening, by its number; the tiles left
      // out, each with its place in the job's gaps; and the places of tiles
      // left out that an opening covers now (requested 2026-12-08).
      holes: Array.isArray(sent.holes) ? sent.holes : [],
      openingSays: sent.opening_says && typeof sent.opening_says === "object" ? sent.opening_says : {},
      gaps: Array.isArray(sent.gaps) ? sent.gaps : [],
      gaps_gone: Array.isArray(sent.gaps_gone) ? sent.gaps_gone : [],
      // What Alternate does to this wall, for the lines under it, or null
      // while it is off (requested 2026-12-08).
      alternate: sent.alternate && typeof sent.alternate === "object" ? sent.alternate : null,
      // Laid the same on every tile, the wall's steps, the numbers laid on
      // each tile and the tiles that share a print file (requested
      // 2026-12-08), or null while laid across the wall.
      lay: layFrom(sent.lay),
      // The outline the tiles were cut by, fired, or null for the rectangle.
      outline: outlineFrom(sent.outline),
      stem: typeof sent.stem === "string" ? sent.stem : "",
      eased: eased && Number.isFinite(eased.most_mm) && Number.isFinite(eased.share) ? eased : null,
      picture: typeof sent.picture === "string" ? sent.picture : "",
      // How many pixels wide the picture is: enlarged past that, the part in
      // view is asked for at its layers (requested 2026-12-09).
      pictureWide: Array.isArray(sent.picture_size) && Number(sent.picture_size[0]) > 0
        ? Number(sent.picture_size[0])
        : 0,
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
      // How far the wall stands out and what makes that up, fired, and how
      // far its Weaves and Images were pressed to Stands out at most
      // (requested 2026-12-08); null when not given.
      depth: depthFrom(sent.depth),
      pressed: sent.pressed && typeof sent.pressed === "object"
        && Number.isFinite(sent.pressed.share) && Number.isFinite(sent.pressed.stand_out_fired)
        ? sent.pressed
        : null,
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

  // What the plan says of the Weaves and Images laid the same on every tile,
  // checked, or null.
  function layFrom(sent) {
    if (!sent || typeof sent !== "object") return null;
    const text = (value) => (typeof value === "string" ? value : "");
    const steps = sent.steps && typeof sent.steps === "object"
      && ["across", "shift", "up"].every((key) => Number.isFinite(sent.steps[key]))
      ? { across: sent.steps.across, shift: sent.steps.shift, up: sent.steps.up }
      : null;
    const listed = (items, ok) => (Array.isArray(items) ? items.filter((item) => item && ok(item)) : []);
    // Each tile's hand-over to Mesh Mode and whether it has settings of its
    // own, by its name (requested 2026-12-09).
    const tiles = {};
    if (sent.tiles && typeof sent.tiles === "object" && !Array.isArray(sent.tiles)) {
      Object.entries(sent.tiles).forEach(([name, tile]) => {
        if (tile && typeof tile === "object" && tile.wall_lay && typeof tile.wall_lay === "object") {
          tiles[name] = { wall_lay: tile.wall_lay, own: tile.own === true };
        }
      });
    }
    return {
      steps,
      files: text(sent.files),
      weaves: listed(sent.weaves, (weave) => Number.isInteger(weave.weave)),
      images: listed(sent.images, (image) => Number.isInteger(image.image)),
      groups: listed(sent.groups, (group) => Number.isInteger(group.count) && Array.isArray(group.tiles)),
      tiles,
    };
  }

  // How far a wall stands out and its parts, checked, or null.
  const DEPTH_PARTS = ["stands_out", "back", "hanger", "trough", "crest", "relief", "least",
    "least_back", "flat_back", "line_back"];
  function depthFrom(sent) {
    if (!sent || typeof sent !== "object") return null;
    return DEPTH_PARTS.every((key) => Number.isFinite(sent[key])) ? sent : null;
  }

  // The outline a plan's tiles were cut by, checked, or null.
  function outlineFrom(sent) {
    if (!sent || typeof sent !== "object" || !Array.isArray(sent.points_mm)) return null;
    const points = sent.points_mm;
    if (points.length < LEAST_OUTLINE_POINTS || !points.every(isPoint)) return null;
    // An outline of shapes that don't touch is in parts, the first being
    // points_mm (requested 2026-12-08).
    const parts = Array.isArray(sent.parts_mm)
      && sent.parts_mm.every((part) => Array.isArray(part) && part.length >= LEAST_OUTLINE_POINTS && part.every(isPoint))
      ? sent.parts_mm
      : [points];
    return {
      kind: OUTLINES.includes(sent.kind) ? sent.kind : "drawn",
      smooth: sent.smooth === true,
      points: points.map(([x, y]) => [x, y]),
      parts: parts.map((part) => part.map(([x, y]) => [x, y])),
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
    // Tiles that share a print file count it once each (requested 2026-12-08).
    const sharing = Boolean(exact) && Number.isInteger(exact.files) && exact.files < tiles;
    let source = "Worked out from the wall as it stands; Save all tiles with Print files on adds up the print files exactly.";
    if (sharing) {
      source = `Added up from the ${count(exact.files, "print file")} in ${exact.folder}, each counted once for `
        + "every tile it prints.";
    } else if (exact) source = `Added up from the ${tiles.toLocaleString("en-US")} print files in ${exact.folder}.`;
    const told = [
      `All ${tiles.toLocaleString("en-US")} tiles, printed one after another. Wet clay at 1.8 g per cm³.`,
      "The time between tiles, to clear the bed and fill the printer, is not counted, nor the clay pushed out before each tile starts.",
      source,
    ];
    const tileSays = (name, tile) => `${name}, takes about ${clayWeight(tile.wet_weight_g)} and ${printTime(tile.print_seconds)}.`;
    const heaviest = clay.heaviest;
    if (heaviest && typeof heaviest.name === "string") told.push(`The heaviest tile, ${tileSays(heaviest.name, heaviest)}`);
    // A picked tile's own figures are on its card (requested 2026-12-08), so
    // they are said once.
    const job = plan.request.job || {};
    if (plan.facts && plan.facts.design === "line" && job.brackets) told.push("The brackets count: they are printed, then wired off.");
    if (!exact && plan.clay.solid_inside) told.push("With a solid inside, the print files can hold up to about 30% more clay and time than this.");
    if (inInches()) told.push(`That is about ${oneDecimal(clay.wet_weight_g / 453.59237 / 25)} bags of 25 lb.`);
    return { words, title: told.join(" ") };
  }

  // A picked tile's clay and printing time, in the wall line's order and
  // format (requested 2026-12-08): its print file's figures after a save of
  // this same wall, otherwise the count's, said as about so much, or at least
  // so much with a solid inside. Supports are not in the count, so the line
  // says so while they are on. Empty while the wall works or with no count.
  function tileClayWords(plan, name) {
    if (S.working || !plan || !plan.ok) return "";
    const files = S.fromFiles && S.fromFiles.asked === plan.asked ? S.fromFiles.perTile : null;
    const exact = files ? clayFrom(files[name]) : null;
    const counted = plan.clay && plan.clay.per_tile && typeof plan.clay.per_tile === "object"
      ? clayFrom(plan.clay.per_tile[name])
      : null;
    const clay = exact || counted;
    if (!clay) return "";
    const figures = `${clayWeight(clay.wet_weight_g)} of wet clay · ${printTime(clay.print_seconds)} to print`;
    if (exact) return `${figures}, from its print file`;
    const print = plan.request && plan.request.print;
    // A one-line tile is printed without supports (the save's one-line rule).
    const oneLine = Boolean(plan.facts && plan.facts.design === "line");
    const without = print && print.supports === true && !oneLine ? ", without supports" : "";
    return `${plan.clay.solid_inside ? "At least" : "About"} ${figures}${without}`;
  }

  // The bar's length (0) or height (1) as it came off the printer: what was
  // typed, or the size it was built.
  const barPrinted = (index) => (S.bar.printed[index] === null ? S.bar.planned[index] : S.bar.printed[index]);

  // What the bar's figures say (requested 2026-12-08): each way's shrinkage,
  // 100 x (1 - fired / printed) to one decimal, and the smaller one, which
  // Clay shrinkage takes so no tile fires bigger than its place; or why the
  // figures can't be right. Null with nothing measured after firing.
  function barReading() {
    const ways = [0, 1].map((index) => {
      const printed = barPrinted(index);
      const fired = S.bar.fired[index];
      if (fired === null || !(printed > 0)) return null;
      return { fired, printed, shrank: Math.round(1000 * (1 - fired / printed)) / 10 };
    });
    const [along, up] = ways;
    if (!along && !up) return null;
    if (along && along.fired > along.printed) return { refused: BAR_LONGER };
    if (up && up.fired > up.printed) return { refused: BAR_TALLER };
    // Either way past what Clay shrinkage takes was measured wrong, even when
    // the other way would set it: the hint would say the bar shrank that much.
    const past = [along, up].find((way) => way && way.shrank >= MOST_SHRINKAGE);
    if (past) return { refused: barTooMuch(past.shrank, past === along ? "end to end" : "top to bottom") };
    const taken = along && (!up || along.shrank <= up.shrank) ? along : up;
    return { set: taken.shrank, along: along ? along.shrank : null, up: up ? up.shrank : null };
  }

  // The bar's figures, and the shrinkage they set, kept over a quit
  // (requested 2026-12-08): a bar measured off the printer is fired days
  // later, so its figures are kept from the first one. Each launch starts the
  // jobs afresh and carries this record across (app.js restoreDrawSettings).
  function keepBar() {
    const studio = window.ClaylineStudioState;
    if (!studio) return;
    studio.saveMode(studio.settingsStorage(window), BAR_STATE, {
      schema: BAR_SCHEMA,
      shrinkage_percent: S.bar.set,
      ways: S.bar.ways,
      planned: S.bar.planned,
      printed: S.bar.printed,
      fired: S.bar.fired,
    });
  }

  function restoreBar() {
    const studio = window.ClaylineStudioState;
    const pair = (sent) => (Array.isArray(sent) && sent.length === 2
      ? sent.map((number) => (Number.isFinite(number) && number >= 0 ? number : null))
      : [null, null]);
    const kept = studio?.loadMode(studio.settingsStorage(window), BAR_STATE, (row) => (
      row && row.schema === BAR_SCHEMA && (row.shrinkage_percent === null
        || (Number.isFinite(row.shrinkage_percent)
          && row.shrinkage_percent >= 0 && row.shrinkage_percent < MOST_SHRINKAGE))
    ));
    if (!kept) return;
    S.bar.set = kept.shrinkage_percent;
    const ways = kept.ways && typeof kept.ways === "object" ? kept.ways : {};
    S.bar.ways = {
      along: Number.isFinite(ways.along) ? ways.along : null,
      up: Number.isFinite(ways.up) ? ways.up : null,
    };
    const planned = pair(kept.planned);
    S.bar.planned = planned.every((number) => number > 0) ? planned : [...TEST_BAR_START];
    S.bar.printed = pair(kept.printed);
    S.bar.fired = pair(kept.fired);
  }

  // A number typed in one of the bar's boxes. Figures that set a shrinkage
  // set Clay shrinkage once the box is left, so a figure half typed (105 on
  // the way to 1056) sets nothing (checked 2026-12-09); figures that can't be
  // right leave it as it was, and say so once the box is left.
  function barTyped(selector, kind, index, leaving) {
    S.bar[kind][index] = typed(selector);
    S.bar.note = "";
    const reading = leaving ? barReading() : null;
    if (reading && reading.set !== undefined) {
      S.bar.set = reading.set;
      S.bar.ways = { along: reading.along, up: reading.up };
      keepBar();
      // Reset and New blank relief start from it: it is the clay's, even when
      // the wall was already at it.
      S.start.shrinkage_percent = reading.set;
      if (S.job.shrinkage_percent !== reading.set) {
        S.job.shrinkage_percent = reading.set;
        showAll();
        changed(leaving);
        return;
      }
    } else {
      keepBar();
    }
    render();
  }

  // What the line under the bar's boxes says.
  function barHint() {
    if (S.bar.saving) return "Saving the test bar…";
    if (S.bar.note) return S.bar.note;
    const reading = barReading();
    const typing = BAR_BOXES.some(([selector]) => beingTyped(selector));
    if (reading && reading.refused && !typing) return reading.refused;
    return MARKUP.barHint;
  }

  // What the line under Clay shrinkage says once a test bar has set it
  // (requested 2026-12-08). When the bar shrank more one way than the other,
  // it says how much smaller each tile comes out that way.
  function shrinkageHint(facts) {
    const bar = S.bar.set;
    if (bar === null) return MARKUP.shrinkageHint;
    if (S.job.shrinkage_percent !== bar) {
      // An opened wall still at the shrinkage it was made for says so
      // (requested 2026-12-08).
      const made = S.made && S.job.shrinkage_percent === S.made.shrinkage ? S.made.shrinkage : null;
      const madeFor = made === null ? "" : `This wall was made for ${String(made)}%. `;
      return `${madeFor}Your last test bar measured ${String(bar)}%.`;
    }
    const said = `Set from your test bar: ${String(bar)}%.`;
    const ways = S.bar.ways || {};
    if (!Number.isFinite(ways.along) || !Number.isFinite(ways.up) || ways.along === ways.up) return said;
    const upMore = ways.up > ways.along;
    const other = upMore ? ways.up : ways.along;
    const way = `${upMore ? "Up the layers" : "Along the coil"} it shrank ${String(other)}%`;
    if (!facts || !Array.isArray(facts.tile_fired)) return `${said} ${way}.`;
    // A tile standing on its left or right edge has its width up the layers.
    const [wide, tall] = facts.tile_fired;
    const upright = S.job.stand_on === "left" || S.job.stand_on === "right";
    const across = upMore === upright ? wide : tall;
    const smaller = (across * (other - bar)) / (100 - bar);
    return `${said} ${way}, so each tile comes out about ${length(smaller, 1)} smaller `
      + `${upMore ? "across" : "along"} its layers, and the joints that much wider.`;
  }

  // The bar's boxes, its button and its two lines of words.
  function showBar(facts) {
    BAR_BOXES.forEach(([selector, kind, index]) => {
      if (beingTyped(selector)) return;
      show(selector, kind === "printed" ? barPrinted(index) : S.bar.fired[index]);
    });
    $$(".tess-bar-unit").forEach((unit) => {
      if (unit.textContent !== units().label()) unit.textContent = units().label();
    });
    able("#tessTestBarButton", !S.bar.saving);
    say("#tessBarHint", barHint());
    say("#tessShrinkageHint", shrinkageHint(facts));
  }

  // The bar's print file, written through the same save panel as Save this
  // tile (requested 2026-12-08). It is sliced as Save all tiles slices a
  // tile, with Mesh Mode's printer, coil, layer and Start and no pattern;
  // nothing in Mesh Mode changes.
  async function saveTestBar() {
    if (S.bar.saving) return;
    let body = null;
    try {
      body = {
        printer: printer(),
        print_files: window.claylineWeaveMode.wallTileRequests({ patterned: false }),
      };
    } catch {
      body = null;
    }
    if (!body) {
      S.bar.note = BAR_NO_SETTINGS;
      render();
      return;
    }
    S.bar.saving = true;
    S.bar.note = "";
    render();
    try {
      const response = await send("/test-bar", body);
      if (!response.ok) throw await refusalOf(response);
      const blob = await response.blob();
      // The bar as built: 120 long, and a whole number of layers tall.
      const built = String(response.headers.get("X-Clayline-Bar-Size") || "").split(" ").map(Number);
      if (built.length === 2 && built.every((number) => Number.isFinite(number) && number > 0)) {
        S.bar.planned = built;
        keepBar();
      }
      download(blob, namedBy(response) || BAR_FILE);
    } catch (error) {
      S.bar.note = sentenceOf(error, BAR_FAILED);
    }
    S.bar.saving = false;
    render();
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
    // A tile left out, or put back, is found by its name (requested
    // 2026-12-08); one left out that is another tile now, as the sizes
    // changed, says so once on the card.
    const was = S.selected;
    const moves = gapsMoved(plan);
    const leftOut = was ? gapTilesOf(plan).find((each) => each.name === was.name) : null;
    const moved = was && was.left && !leftOut ? moves.find((move) => move.from === was.name) : null;
    if (leftOut || moved) {
      const own = leftOut || moved.tile;
      S.selected = { row: own.row, column: own.column, name: own.name, left: true };
    } else if (tile && (plannedPointed(plan.facts) || tile.left || tile.back)) {
      const row = plan.names.findIndex((names) => names.includes(tile.name));
      S.selected = row >= 0 ? { row, column: plan.names[row].indexOf(tile.name), name: tile.name } : null;
    } else {
      const name = tile && plan.names[tile.row] ? plan.names[tile.row][tile.column] : "";
      S.selected = name ? { row: tile.row, column: tile.column, name } : null;
    }
    S.hover = null;
    if (!S.tileBusy) S.tileNote = "";
    S.gapNote = moves.length
      ? `Tile ${moves[0].from} you left out is tile ${moves[0].tile.name} now: the tiles changed, and the tile in its place is left out instead.`
      : "";
    // A tile left out whose place an opening covers is dropped, and said so.
    const gone = Array.isArray(plan.gaps_gone) ? plan.gaps_gone : [];
    if (gone.length && plan.request && plan.request.job && Array.isArray(plan.request.job.gaps)
      && JSON.stringify(plan.request.job.gaps) === JSON.stringify(gapsOf())) {
      const kept = gapsOf().filter((_, index) => !gone.includes(index)).map(([x, y]) => [x, y]);
      S.job.gaps = kept.length ? kept : null;
      S.gapsGone = (plan.facts && plan.facts.gaps && typeof plan.facts.gaps.says === "string" && plan.facts.gaps.says)
        || GAP_GONE_WORDS;
      showOutline();
      changed(true);
    }
    showFollowing();
    if (sizedByPlan(S.job)) showSizes();
    if (plan.bed) bedDeep = plan.bed[1];
    amplitudeMost = plan.most_amplitude || null;
    showDepthMost();
    showStandOff();
    sayInside();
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
      // Tiles that share a file are all drawn before their files are
      // written, so the line counts files, not tiles (requested 2026-12-08).
      const shared = saving.shared;
      if (shared) {
        const files = count(shared.files, saving.printFiles ? "print file" : "file");
        return `Saving ${files} for ${count(shared.tiles, "tile")}…`;
      }
      const tile = `tile ${Math.min(saving.done + 1, saving.total)} of ${saving.total}`;
      return saving.printFiles ? `Saving ${tile} and its print file…` : `Saving ${tile}…`;
    }
    if (now === "wall") {
      // Tiles that are the same share one print file (requested 2026-12-08).
      const shared = layNow() ? sharedFiles(S.plan) : null;
      if (shared) {
        const files = S.printFiles
          ? `${count(shared.tiles, "tile")} and ${count(shared.files, "print file")} (${shared.prints})`
          : `${count(shared.files, "file")} for ${count(shared.tiles, "tile")} (${shared.prints})`;
        return `${files} into a new folder, with a picture of the wall and a sheet to print.`;
      }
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
    } else if (facts && facts.alternate) {
      // With Alternate on every tile says its edge, and which way its coil
      // lines run (requested 2026-12-08).
      said.push(`Stands on its ${edge} edge: coil lines ${COIL_RUNS[edge]} the wall.`);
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
    // How far the wall stands out, said with the face's moves (requested
    // 2026-12-08), and how far a cap pressed the Weaves and Images.
    const depth = plan.depth;
    const standing = depth ? ` The wall stands out up to ${length(depth.stands_out, 1)}.` : "";
    const press = pressedWords(plan);
    let moves = "";
    if (inward >= 0.05 && outward >= 0.05) {
      moves = `The face moves up to ${length(inward, 1)} in and ${length(outward, 1)} out.`;
    } else if (inward >= 0.05) moves = `The face moves up to ${length(inward, 1)} in.`;
    else if (outward >= 0.05) moves = `The face moves up to ${length(outward, 1)} out.`;
    if (!moves && !press) return PATTERN_CLAY_ONLY;
    return ["On.", press, moves, standing.trim()].filter(Boolean).join(" ");
  }

  // What Stands out at most did to the Weaves and Images, or nothing when
  // they fit as set. Where the back alone stands out further, it says what
  // the back needs.
  function pressedWords(plan) {
    const pressed = plan.pressed;
    const depth = plan.depth;
    if (!pressed || !depth || pressed.share >= 1) return "";
    const cap = pressed.stand_out_fired;
    // What does not move with the Weaves and Images: the back, the relief,
    // and a Tile depth typed.
    const still = depth.stands_out - depth.crest - depth.trough;
    if (pressed.share <= 0 && still > cap + 0.05) {
      return `The back and the relief alone stand out ${length(still, 1)}, more than the `
        + `${length(cap, 1)} typed, so the Weaves and Images are pressed flat. `
        + `Stands out at most ${atLeast(still)} or more brings them back.`;
    }
    const share = Math.round(pressed.share * 100);
    return `Pressed to ${share < 1 ? "less than 1" : share}% to stand out ${length(cap, 1)}.`;
  }

  // Under Tile depth, what holds the wall at its depth; beside the hanger,
  // what each design adds to how far the wall stands out (requested
  // 2026-12-08: the shallowest wall covering possible).
  function showStandOff() {
    const plan = S.plan;
    const depth = plan && plan.facts ? plan.depth : null;
    const facts = depth ? plan.facts : null;
    const built = facts ? facts.design : "";
    let least = "";
    if (depth && built !== "line") {
      const parts = [];
      if (depth.hanger > 0.05) parts.push(`${built} ${amount(depth.least_back)}`);
      else parts.push(`back ${amount(depth.least_back)}`);
      if (depth.trough >= 0.05) parts.push(`deepest trough ${amount(depth.trough)}`);
      least = `Shallowest for this wall: ${length(depth.least)} (${parts.join(", ")}).`;
    }
    say("#tessDepthLeast", least);
    hide("#tessDepthLeast", !least);
    let adds = "";
    if (depth) {
      const flat = length(depth.flat_back);
      const line = length(depth.line_back);
      if (HANGERS.includes(built) && depth.hanger > 0.05) {
        adds = `The ${built} and the back's coils add ${length(depth.least_back)} to how far the `
          + `wall stands out. Flat adds ${flat}, a one-line tile ${line}.`;
      } else if (built === "line") {
        adds = `A one-line tile adds least to how far the wall stands out: its one coil, ${line}.`;
      } else {
        adds = `Flat adds ${length(depth.least_back)} to how far the wall stands out: the back's `
          + `coils. A one-line tile adds ${line}.`;
      }
    }
    say("#tessDesignStandOff", adds);
    hide("#tessDesignStandOff", !adds);
    if (!beingTyped("#tessStandOut")) show("#tessStandOut", S.job.stand_out_mm);
    showAmplitudeBoth();
  }

  // On the wall's rail only, beside Amplitude: how far the face moves each
  // way and from trough to crest (requested 2026-12-08). Pots are unchanged.
  function showAmplitudeBoth() {
    const slider = $("#weaveAmplitude");
    const field = $("#weaveAmplitudeField");
    if (!slider || !field) return;
    let note = field.querySelector(".tess-amplitude-both");
    if (!lentFrom.size) {
      if (note) note.remove();
      return;
    }
    if (!note) {
      note = document.createElement("small");
      note.className = "tess-amplitude-both";
      note.id = "tessAmplitudeBoth";
      field.append(note);
    }
    const amplitude = Number(slider.value) || 0;
    const reach = window.claylineWeaveMode?.waveReach?.() || { low: -1, high: 1 };
    const down = amplitude * Math.max(0, -reach.low);
    const up = amplitude * Math.max(0, reach.high);
    const span = length(down + up, 1);
    note.textContent = Math.abs(down - up) < 0.05
      ? `${length(up, 1)} each way, ${span} from trough to crest`
      : `${length(down, 1)} in and ${length(up, 1)} out, ${span} from trough to crest`;
  }

  // Laid tile by tile (requested 2026-12-08 and 2026-12-09): what the plan
  // on screen says of it, while it is this wall's, or null.
  function layNow() {
    const plan = S.plan;
    if (!plan || !plan.ok || !plan.lay || !S.patternOn) return null;
    if (!plan.request.pattern || plan.request.pattern !== S.pattern) return null;
    return plan.lay;
  }

  // Each tile that shares a print file, by name, with its group: from a
  // plan's own lay, so the wall drawn and its letters always agree.
  const groupsByName = new WeakMap();
  function groupOf(plan, name) {
    if (!plan || !plan.lay || !plan.lay.steps) return null;
    let byName = groupsByName.get(plan);
    if (!byName) {
      byName = new Map();
      plan.lay.groups.forEach((group) => {
        if (typeof group.letter !== "string" || !group.letter || group.count < 2) return;
        group.tiles.forEach((tile) => byName.set(String(tile), group));
      });
      groupsByName.set(plan, byName);
    }
    return byName.get(String(name)) || null;
  }

  // A tile's name on the Wall view, with its print file's letter when it shares one.
  function nameOn(plan, name) {
    const group = groupOf(plan, name);
    return group ? `${name} ${group.letter}` : String(name);
  }

  // The tiles and the print files a wall laid the same on every tile takes,
  // when some share one: { tiles, files, prints }, or null.
  function sharedFiles(plan) {
    if (!plan || !plan.lay || !plan.lay.steps) return null;
    const groups = plan.lay.groups;
    const shared = groups.filter((group) => group.count > 1);
    if (!shared.length) return null;
    const alone = groups.length - shared.length;
    const prints = shared.map((group) => `print ${group.count}`);
    if (alone) prints.push(alone === 1 ? "1 for one tile" : `${alone} for one tile each`);
    const said = prints.length > 1
      ? `${prints.slice(0, -1).join(", ")} and ${prints[prints.length - 1]}`
      : prints[0];
    const tiles = groups.reduce((sum, group) => sum + group.count, 0);
    return { tiles, files: groups.length, prints: said };
  }

  // The plan's lengths are millimetres; in inches each is said in inches.
  const inUnits = (words) => (inInches()
    ? words.replace(/(-?\d+(?:\.\d+)?) mm\b/g, (_all, number) => length(Number(number), 1))
    : words);
  // With Print files off a save writes each tile's file alone.
  const filesWords = (words) => (S.printFiles
    ? words
    : words.replace(/print files?\b/g, (found) => (found === "print files" ? "files" : "file")));

  // Each Weave's and Image's own choice, under its picker in the lent panels
  // while the wall shows them: greyed under Smoothly with the clay's reason in
  // place, and under it what the newest plan says of the one shown
  // (requested 2026-12-08; each its own, 2026-12-09).
  const TERM_LAYS = {
    weaves: {
      box: "#tessWeaveLay", name: "tessWeaveLay", hint: "#tessWeaveLayHint", files: "#tessWeaveLayFiles",
      skip: "#tessWeaveSkip", skipName: "tessWeaveSkip", skipHint: "#tessWeaveSkipHint",
    },
    images: {
      box: "#tessImageLay", name: "tessImageLay", hint: "#tessImageLayHint", files: "#tessImageLayFiles",
      skip: "#tessImageSkip", skipName: "tessImageSkip", skipHint: "#tessImageSkipHint",
    },
  };
  // How many Weaves and Images the wall's pattern has.
  const termCount = (pattern, kind) => (!pattern ? 0 : kind === "weaves"
    ? 1 + (Array.isArray(pattern.extra_weaves) ? pattern.extra_weaves.length : 0)
    : (Array.isArray(pattern.images) ? pattern.images.length : 0));
  const shownTerms = () => window.claylineWeaveMode?.wallSelection?.() || { weaves: 0, images: 0 };

  function showLay() {
    const chosen = shownTerms();
    const lay = layNow();
    Object.keys(TERM_LAYS).forEach((kind) => showTermLay(kind, chosen[kind], lay));
    // The Files section says how a wall of shared files is named.
    const shared = sharedFiles(lay ? S.plan : null);
    say('section[data-section="files"] .section-copy', shared
      ? "Tiles that are the same share one file, named for their letter on the wall and how many it "
        + "makes. Every other tile has its own, named for its place on the wall."
      : MARKUP.filesCopy);
    say("#tessPrintFilesHint", shared
      ? "One beside each file, inside as Inside each tile is set, with Mesh Mode's printer and start."
      : MARKUP.printFilesHint);
    sayTileWords();
    showOnEachTile();
  }

  function showTermLay(kind, index, lay) {
    const ids = TERM_LAYS[kind];
    const box = $(ids.box);
    if (!box) return;
    hide(ids.box, !S.patternOn || !lentFrom.size || index >= termCount(S.pattern, kind));
    const why = inSmooth(S.job) ? LAY_SMOOTH : "";
    const shown = why ? "across" : layOf(S.job, kind, index);
    $$('input[name="' + ids.name + '"]').forEach((radio) => {
      const greyed = Boolean(why);
      if (radio.disabled !== greyed) radio.disabled = greyed;
      const paused = window.claylineWallStudio && lay?.[kind]?.[index]?.choice === shown
        && lay[kind][index].refused;
      const picked = radio.value === (paused ? "across" : shown);
      if (radio.checked !== picked) radio.checked = picked;
    });
    box.querySelector("fieldset")?.classList.toggle("is-greyed", Boolean(why));
    const term = !why && lay ? (lay[kind] || [])[index] : null;
    const answered = term && term.choice === shown ? term : null;
    const words = why || (answered ? inUnits(answered.refused || answered.line) : "");
    const title = answered ? inUnits(answered.title) : "";
    const files = answered && lay.steps && shown === "same" && !answered.refused ? filesWords(lay.files) : "";
    say(ids.hint, words);
    hide(ids.hint, !words);
    const hint = $(ids.hint);
    if (title && hint.getAttribute("title") !== title) hint.setAttribute("title", title);
    else if (!title && hint.hasAttribute("title")) hint.removeAttribute("title");
    say(ids.files, files);
    hide(ids.files, !files);
    showTermSkip(kind, index);
  }

  // How the shown one's Skip layers and fades count (requested 2026-12-10):
  // shown only while it has Skip layers or a fade on, greyed under Smoothly
  // and in Vase mode with the reason in place.
  function showTermSkip(kind, index) {
    const ids = TERM_LAYS[kind];
    if (!$(ids.skip)) return;
    hide(ids.skip, !countsLayers(S.pattern, kind, index));
    const why = skipGreyed(S.job);
    const shown = skipOf(S.job, kind, index);
    $$('input[name="' + ids.skipName + '"]').forEach((radio) => {
      const greyed = Boolean(why);
      if (radio.disabled !== greyed) radio.disabled = greyed;
      const picked = radio.value === shown;
      if (radio.checked !== picked) radio.checked = picked;
    });
    $(ids.skip).querySelector("fieldset")?.classList.toggle("is-greyed", Boolean(why));
    const words = why || (shown === "wall" && layOf(S.job, kind, index) === "same" ? filesWords(SKIP_OWN_FILES) : "");
    say(ids.skipHint, words);
    hide(ids.skipHint, !words);
  }

  // The choice boxes sit under the pickers of the lent panels, and go home
  // with them.
  function lendTermLays(lending) {
    const home = $("#tessTermLayHome");
    [["#tessWeaveLay", "#weaveStrip"], ["#tessImageLay", "#weaveImageStrip"]].forEach(([box, strip]) => {
      const choice = $(box);
      const picker = $(strip);
      if (!choice || !home) return;
      if (lending && picker && picker.parentNode) {
        const row = [...picker.parentNode.children];
        picker.parentNode.insertBefore(choice, row[row.indexOf(picker) + 1] || null);
      } else if (!lending && choice.parentNode !== home) home.append(choice);
    });
  }

  // The rail speaks of a tile while The same on every tile is chosen, and of
  // the wall again once it is not. Laid over the wall's own words, and put
  // back before them.
  // Each of its words follows the Weave or the Image shown while that one is
  // the same on every tile (requested 2026-12-09).
  function sayTileWords() {
    const chosen = shownTerms();
    const on = lentFrom.size > 0 && wordsSaid && S.patternOn && !inSmooth(S.job);
    const terms = ["weaves", "images"].filter((kind) => on
      && chosen[kind] < termCount(S.pattern, kind) && layOf(S.job, kind, chosen[kind]) === "same");
    const want = terms.join(" ");
    if (want === tileWordsSaid) return;
    tileWordsBefore.splice(0).reverse().forEach((putBack) => putBack());
    tileWordsSaid = want;
    if (!want) return;
    TILE_WORDS.forEach(([find, kind, words, term]) => {
      if (term !== "any" && !terms.includes(term)) return;
      const part = find();
      if (part) tileWordsBefore.push(kind === "title" ? swapTitle(part, words) : swapWords(part, words));
    });
  }

  // Beside each nudged box on the wall's rail, the number laid on each tile
  // (requested 2026-12-08). The boxes keep the potter's numbers, which
  // Across the wall and Mesh Mode use.
  function showOnEachTile() {
    const lay = lentFrom.size ? layNow() : null;
    const chosen = window.claylineWeaveMode?.wallSelection?.() || { weaves: 0, images: 0 };
    const weave = lay && lay.steps
      ? lay.weaves.find((one) => one.weave === chosen.weaves + 1 && one.choice === "same") : null;
    const was = weave && Array.isArray(weave.was) && weave.was.length === 3 ? weave.was : null;
    const moved = (index, now, tolerance) => Boolean(weave && weave.lays && was)
      && Number.isFinite(now) && Math.abs(now - was[index]) > tolerance;
    noteOn($("#weaveWavelengthField"), moved(0, weave?.wavelength, 0.005)
      ? `on each tile: ${length(weave.wavelength, 1)}` : "");
    noteOn($("#weaveWaveRotateField"), moved(1, weave?.rotate_deg, 0.05)
      ? `on each tile: ${short(weave.rotate_deg)}°` : "");
    noteOn($("#weaveTwistField"), moved(2, weave?.twist, 0.0005)
      ? `on each tile: ${Number(weave.twist.toFixed(3))} cycles` : "");
    const image = lay && lay.steps
      ? lay.images.find((one) => one.image === chosen.images + 1 && one.choice === "same") : null;
    const copies = image && image.lays && image.kind === "repeat" && Array.isArray(image.copies)
      && Array.isArray(image.size_mm) ? image : null;
    noteOn(labelOf("pattern_size_mm"), copies ? `on each tile: ${length(copies.size_mm[0], 1)}` : "");
    // Copies around counts copies by their width: a copy turned a quarter
    // lies across the tile by its height, so that box has no number to show.
    noteOn(labelOf("repeats"), copies && !copies.quarter ? `on each tile: ${copies.copies[0]}` : "");
    noteOn($("#weaveImageHeightField"), copies ? `on each tile: ${length(copies.size_mm[1], 1)}` : "");
  }

  function noteOn(field, words) {
    if (!field) return;
    let note = field.querySelector(".tess-on-each-tile");
    if (!words) {
      if (note) note.remove();
      return;
    }
    if (!note) {
      note = document.createElement("small");
      note.className = "tess-on-each-tile";
      field.append(note);
    }
    if (note.textContent !== words) note.textContent = words;
  }

  // Smooth tiles can each have a different amount of room for the same
  // level groove. An entirely flat fallback has no individual missing list.
  function smoothRailFit(plan) {
    const facts = plan?.facts;
    if (!plannedSmooth(facts) || !HANGERS.includes(facts.design_asked) || !facts.tiles) return null;
    const { missing = [], partial = [] } = plan.backing || {};
    const total = facts.tiles;
    const fits = facts.design === "flat" ? 0 : total - missing.length - partial.length;
    return fits < total ? { fits, total } : null;
  }

  function shorterRail(plan, fit) {
    const rail = plan?.backing?.shorter_rail;
    if (!fit || !rail || !Number.isInteger(rail.fits) || rail.fits <= fit.fits || rail.fits > fit.total) return null;
    return [rail.thickness_mm, rail.height_mm].every((n) => Number.isFinite(n) && n > 0)
      && rail.height_mm < plan.request.job.rail_height_mm ? rail : null;
  }

  function backingTiles(plan) {
    if (smoothRailFit(plan)?.fits === 0) return plan.tiles || [];
    const { missing = [], partial = [] } = plan.backing || {};
    const names = new Set([...missing, ...partial]);
    return names.size ? (plan.tiles || []).filter((tile) => names.has(tile.name)) : [];
  }

  function revealWallBox(pane, selector) {
    const box = $(selector);
    if (window.claylineWallStudio) window.claylineWallStudio.show(pane, box);
    else box.focus?.();
  }

  // Reuse the normal controls so history, dirty state and output update
  // together. A suggestion never changes the job until it is chosen.
  function warningAction(action) {
    const box = $("#tessRows");
    if (action === "highlight") {
      showBacking = !showBacking;
      if (showBacking && S.look === "outline") $(LOOK_TABS.wall).click();
      render();
      $("#tessWarningList [aria-pressed]")?.focus?.({ preventScroll: true });
    } else if (action === "shrinkage") {
      revealWallBox("wall", "#tessShrinkage");
    } else if (action === "rail") {
      revealWallBox("tiles", "#tessRailHeight");
    } else if (action === "shorter-rail") {
      if (S.working || !S.plan?.ok) return;
      const rail = shorterRail(S.plan, smoothRailFit(S.plan));
      if (!rail) return;
      // Commit the two dimensions as one edit, without round-tripping
      // through the rounded inch values displayed in the boxes.
      S.job.rail_thickness_mm = rail.thickness_mm;
      S.job.rail_height_mm = rail.height_mm;
      showAll();
      changed(true);
      wallChangedSoon(true);
    } else if (action === "flat") {
      $('input[name="tessDesign"][value="flat"]').click();
    } else if (action === "uniform") {
      $('input[name="tessTileSizes"][value="same"]').click();
    } else if (action === "depth") {
      $("#tessBodyDepthFollow").click();
    } else if (action === "rows" && S.plan?.backing?.action === "rows") {
      const rows = S.plan.backing.rows;
      if (!Number.isInteger(rows) || rows <= 0 || rows >= S.job.rows) return;
      box.value = String(rows);
      box.dispatchEvent(new Event("change", { bubbles: true }));
      revealWallBox("tiles", "#tessRows");
    }
  }

  function backingWarning(plan, fit) {
    const { action, rows } = plan.backing || {};
    const facts = plan.facts;
    const job = plan.request.job;
    const design = facts.design_asked === "cleat" ? "Cleat" : "Ledge";
    const needs = facts.hanger_needs || {};
    const labels = { rows: `Use ${rows} ${rows === 1 ? "row" : "rows"}`, uniform: "Use uniform tiles",
      depth: "Use automatic depth" };
    const shallow = job.body_depth_mm != null && job.body_depth_mm < needs.tile_depth_fired;
    if (fit) {
      const { fits, total } = fit;
      const missing = total - fits;
      const rail = shorterRail(plan, fit);
      const actions = [["highlight", showBacking ? "Hide highlights" : "Show tiles", showBacking]];
      const why = [`A level groove needs at least ${atLeast(needs.tile_height_fired)} of clear height after firing.`];
      if (shallow) why.push(`The tiles also need to be at least ${atLeast(needs.tile_depth_fired)} deep.`);
      why.push(`${count(missing, "tile")} ${missing === 1 ? "needs" : "need"} separate support.`);
      if (rail) {
        const dimensions = size([rail.thickness_mm, rail.height_mm], 2);
        why.push(`A smaller rail would fit ${rail.fits} of ${total} tiles. Use matching hardware.`);
        actions.push(["shorter-rail", `Use ${dimensions} rail`]);
      } else if (!shallow) {
        why.push("Try larger tiles or a shorter rail.");
      }
      actions.push(["rail", "Edit rail size"]);
      if (labels[action]) actions.push([action, labels[action]]);
      if (facts.design === "flat") actions.push(["flat", "Keep flat backs"]);
      return [`${design} fits ${fits} of ${total} tiles`, why.join(" "), actions];
    }
    let why;
    if (shallow) {
      why = `The groove needs a tile at least ${atLeast(needs.tile_depth_fired)} deep.`;
    } else if (needs.point_flat_fired) {
      why = `Each diamond needs a straight side at least ${atLeast(needs.point_flat_fired)} long.`;
    } else if (needs.tile_height_fired > facts.tile_fired?.[1]) {
      why = `This rail needs tiles at least ${atLeast(needs.tile_height_fired)} tall. `
        + `These are ${length(facts.tile_fired[1], 1)} tall.`;
    } else {
      why = "The rail and groove need more space on the back of each tile.";
    }
    const actions = [labels[action] ? [action, labels[action]] : ["rail", "Edit rail size"],
      ["flat", "Keep flat backs"]];
    return [`${design} won’t fit`, `${why} The backs will print flat.`, actions];
  }

  // What the potter should know before printing a wall that can be made.
  function warnings() {
    const plan = S.plan;
    const relief = S.relief;
    const facts = plan.facts || {};
    const built = typeof facts.design === "string" ? facts.design : plan.request.job.design;
    const found = [];
    const flat = HANGERS.includes(facts.design_asked) && facts.design_asked !== built;
    const { missing = [], partial = [] } = plan.backing || {};
    const fit = smoothRailFit(plan);
    if (flat || fit) found.push(backingWarning(plan, fit));
    if (!fit && (missing.length || partial.length)) {
      const total = missing.length + partial.length;
      const through = partial.length;
      const why = [];
      if (missing.length) why.push(missing.length === 1
        ? "One tile has no room for a level groove."
        : `${missing.length} tiles have no room for a level groove.`);
      if (through) why.push(missing.length
        ? `The rail passes through ${through} more, with only a short hook on each.`
        : "The rail passes through these tiles, but only part of each hook fits.");
      const actions = [["highlight", showBacking ? "Hide highlights" : "Show tiles", showBacking]];
      if (plan.backing.action === "rows") {
        why.push(`With ${plan.backing.rows} rows, every tile fits this rail.`);
        actions.push(["rows", `Use ${plan.backing.rows} rows`]);
      }
      found.push([`${count(total, "tile")} ${total === 1 ? "needs" : "need"} extra support`, why.join(" "), actions]);
    }
    plan.warnings.forEach((words, index) => {
      const kind = (plan.warningKinds || [])[index];
      if ((flat && (kind === "backing" || index === 0)) || (kind === "joined" && facts.joined?.length)) return;
      if (kind === "partial" && (fit || missing.length)) return;
      if (kind === "omitted" && facts.left_out?.length) {
        found.push([`${count(facts.left_out.length, "edge piece")} left out`,
          "These pieces are too small or uneven to print. Adjust the tile size or outline."]);
        return;
      }
      if (kind === "corner" && facts.level_tops) return;
      if (kind === "level" && facts.level_tops) {
        const tops = facts.level_tops;
        found.push(["Wider gaps at corners", `Printing level tops on ${count(tops.count, "tile")} `
          + `adds up to ${length(tops.gap_fired, 1)} to a corner gap.`]);
        return;
      }
      const titles = { lean: LINE_LEAN, breaks: LINE_BREAKS, sag: MAY_SAG, partial: "Some tiles have flat backs",
        omitted: "Pieces left out", corner: "Trimmed corners", level: "Wider gaps at corners" };
      const title = titles[kind] || "Wall layout";
      found.push([title, words]);
    });
    if (plan.eased && plan.eased.most_mm > 0.5) {
      const share = plan.eased.share * 100;
      found.push(["Steep edges eased",
        `${share < 1 ? "Less than 1%" : `About ${Math.round(share)}%`} of the wall climbs faster than a layer `
        + `can lean, so those edges print as slopes, up to ${length(plan.eased.most_mm, 1)} from the `
        + "sculpture. A shallower relief keeps more of its edges."]);
    }
    if (relief.kind === "mesh" && relief.flat_back === false) {
      found.push(["No flat back", NO_FLAT_BACK]);
    }
    return found;
  }

  function warningItem([title, words, actions = []]) {
    const item = document.createElement("article");
    item.className = "warning-item tess-warning";
    item.dataset.severity = "warning";
    const mark = document.createElement("span");
    mark.className = "warning-mark";
    mark.setAttribute("aria-hidden", "true");
    const body = document.createElement("div");
    body.className = "warning-row-body";
    body.append(line("strong", title), line("p", words));
    if (actions.length) {
      const links = document.createElement("div");
      links.className = "tess-warning-actions";
      for (const [action, label, pressed] of actions) {
        const button = line("button", label);
        button.type = "button";
        button.className = "wall-link";
        button.dataset.fix = action;
        if (pressed !== undefined) button.setAttribute("aria-pressed", String(pressed));
        button.addEventListener("click", () => warningAction(action));
        links.append(button);
      }
      body.append(links);
    }
    item.append(mark, body);
    return item;
  }

  // Everything on screen is worked out here from what the page holds, in one
  // place, so no line is left saying what was true a moment ago.
  function render() {
    window.claylineWallStudio?.notify?.();
    window.claylineSurfaceEditor?.notify?.();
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
      onWall = `${size(facts.wall_fired, 1)} on the wall`;
      // A blank relief has no sculpture to give a depth for.
      if (!blank) onWall += ` · relief ${length(facts.relief_depth_fired)} deep`;
    }
    say("#tessWallReadout", onWall);
    hide("#tessReliefDepthField", blank);
    let tiles = "";
    const steps = plannedInSteps(facts) && Array.isArray(facts.sizes) && facts.sizes.length ? facts.sizes : null;
    const smooth = plannedSmooth(facts) && facts.biggest_on_wall && facts.smallest_on_wall ? facts : null;
    const dragging = pointDrag || shapeDrag;
    const live = dragging && dragging.live ? dragging.live : null;
    // What the wall means to hang: the short rails, one behind each tile that
    // hangs, of a wall in steps or one that changes size smoothly (requested
    // 2026-12-08). Only the planner knows which tiles hang, so the words
    // worked out while the dot moves leave them out until it answers.
    const shortRails = facts && facts.rail && Array.isArray(facts.rail.pieces) ? facts.rail.pieces.length : 0;
    const hung = shortRails ? ` · ${count(shortRails, "short rail")}` : "";
    if (live) {
      // Worked out on the page while the point or the ring moves.
      tiles = live.words;
    } else if (smooth) {
      // Tiles that change size smoothly: the biggest and the smallest on the
      // wall, each about so wide, and how many there are.
      tiles = smoothWords(
        meanSide(smooth.biggest_on_wall.size_fired), meanSide(smooth.smallest_on_wall.size_fired), facts.tiles,
      ) + hung;
    } else if (steps) {
      // Tiles in steps: how many, in how many sizes, biggest to smallest.
      const smallest = steps[steps.length - 1];
      tiles = steps.length === 1
        ? `${count(facts.tiles, "tile")} · each ${size(facts.tile_fired)} fired`
        : `${count(facts.tiles, "tile")} in ${steps.length} sizes · ${size(facts.tile_fired)} down to ${size(smallest.tile_fired)} fired`;
      tiles += hung;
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
    // Tiles left out are no tiles to print, and are counted beside them
    // (requested 2026-12-08): "16 tiles (2 left out)".
    if (!live && tiles && leftOutCount(facts)) {
      tiles = tiles.replace(count(facts.tiles, "tile"), tilesCount(facts));
    }
    say("#tessGridReadout", tiles);
    say("#tessGridFit", wall && !S.working ? gridNote : "");
    hide("#tessGridFit", !wall || S.working || !gridNote);
    $("#tessGridReadout").classList.toggle("is-over", Boolean(live && live.over));
    say("#tessSizesSummary", sizesSummary(facts));
    showBar(facts);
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
    if (relief && window.claylineWallStudio) {
      // The inputs describe the grid. Offset edges, cutouts and omitted tiles
      // change the number of pieces, so use the same count as the print plan.
      title = facts ? `${previewWallName()} · ${tilesCount(facts)}` : previewWallName();
    } else if (relief) {
      title = facts ? `${relief.name} · ${facts.columns} × ${facts.rows} tiles` : relief.name;
      if (steps) title = `${relief.name} · ${count(facts.tiles, "tile")} in steps`;
      else if (facts && OUTLINE_TITLES[facts.outline]) {
        title = `${relief.name} · ${count(facts.tiles, "tile")} in ${OUTLINE_TITLES[facts.outline]}`;
      }
      if (smooth) title = `${relief.name} · ${count(facts.tiles, "tile")} changing size smoothly`;
    }
    // Save project is greyed until there is a wall to keep (requested 2026-12-08).
    able("#tessSaveProjectButton", wallToKeep());
    const keepTitle = wallToKeep() ? ABOUT_PROJECTS : LOAD_FIRST;
    const keep = $("#tessSaveProjectButton");
    if (keep.getAttribute("title") !== keepTitle) keep.setAttribute("title", keepTitle);
    // A new blank relief is a button, here and on the empty stage.
    able("#tessBlankButton", !S.reading && !S.saving);
    able("#tessEmptyBlankButton", !S.reading && !S.saving);
    say("#tessPreviewTitle", title);

    const saving = S.saving;
    able("#tessSaveAllButton", wall && !S.working && !saving && !(window.claylineWallStudio && supportConflict()));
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
    showLay();
    // Only the wall on screen says whether anything is laid on it. A one-line
    // tile's print files are made with Supports off whatever Mesh Mode has
    // (requested 2026-12-07), so they need no word about them, and Vase mode
    // lays the Weaves and Images on the face as it climbs.
    let caution = "";
    if (wall && plan.pattern) {
      const oneLine = facts.design === "line";
      if (!S.printFiles) caution = PATTERN_NOT_SAVED;
      else if (S.job.supports && !oneLine) caution = SUPPORTS_ON;
    }
    say("#tessPrintFilesCaution", caution);
    hide("#tessPrintFilesCaution", !caution);

    hide("#tessInspectorQuiet", Boolean(facts));
    hide("#tessReportSummary", !facts);
    if (facts) {
      say("#tessStatTiles", facts.tiles.toLocaleString("en-US")
        + (leftOutCount(facts) ? ` (${leftOutCount(facts)} left out)` : ""));
      say("#tessStatLayers", facts.layers.toLocaleString("en-US"));
      say("#tessStatWallFired", size(facts.wall_fired, 1));
      say("#tessStatWallPrinted", size(facts.wall_printed, 1));
      say("#tessStatTileFired", size(facts.tile_fired));
      say("#tessStatTilePrinted", size(facts.tile_printed));
      say("#tessStatRelief", length(facts.relief_depth_fired));
      // The wall to the furthest point of the face, with the back's share
      // under it (requested 2026-12-08).
      const depth = plan.depth;
      say("#tessStatDepth", length(depth ? depth.stands_out : facts.tile_depth_fired[1]));
      say("#tessStatBack", depth ? `${length(depth.back)} of it is the back.` : "");
    }

    // The card is there with every wall, asking for a tile until one is picked.
    const tile = wall ? S.selected : null;
    hide("#tessTileCard", !wall);
    say("#tessTileName", tile ? `Tile ${tile.name}` : MARKUP.pickTile);
    const across = tile && S.plan.names[tile.row] ? S.plan.names[tile.row].length : facts && facts.columns;
    const own = tile ? ownTile(S.plan, tile) : null;
    const left = Boolean(tile && tile.left);
    let place = "";
    if (left) {
      // A tile left out keeps its name and its row (requested 2026-12-08).
      place = `row ${tile.row + 1} · left out`;
    } else if (tile && plannedInSteps(facts)) {
      // A tile in steps is a quarter of the tile named before its last suffix;
      // a brick is cut from it, and a -5 brick runs on across the next one.
      // A piece an outline cut in two ends in one more -2, past the quarters
      // its size counts.
      const full = String(tile.name).split("-");
      const quarters = own && Number.isInteger(own.size) ? own.size : full.length - 1;
      // So does a piece an opening cut, -2, -3 and on (requested 2026-12-08).
      const opened = Boolean(facts.openings);
      const second = (Boolean(facts.outline) || opened) && full.length - 1 > quarters;
      const parts = second ? full.slice(0, -1) : full;
      const parent = parts.slice(0, -1).join("-");
      let kind = parts.length > 1 ? `a quarter of ${parent}` : "a whole tile";
      if (second && !opened) kind = `the second piece of ${parts.join("-")}, which the outline cut in two`;
      else if (second) {
        const by = facts.outline ? "the outline and the openings" : "an opening";
        kind = `piece ${full[full.length - 1]} of ${parts.join("-")}, which ${by} cut`;
      }
      else if (facts.steps_big) {
        // A shape cut to fit where sizes meet (requested 2026-12-08): a small
        // tile is named after the big tile its middle is in, with a letter.
        const big = String(tile.name).replace(/[a-z]+$/, "");
        const steps = own && Number.isInteger(own.size) ? own.size : 0;
        if (!steps && own && own.cut) kind = "a whole tile, with a small piece joined on";
        else if (!steps) kind = own && own.part ? "a part tile at the wall's edge" : "a whole tile";
        else {
          const smaller = `${steps === 1 ? "a size" : `${steps} sizes`} smaller`;
          kind = own && own.cut ? `a piece cut to fit, ${smaller}, in ${big}` : `a tile ${smaller}, in ${big}`;
        }
      } else if (facts.shape === "brick") {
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
    say("#tessTileHint", S.look === "wall" ? MARKUP.tileHint : TILE_HINT_3D);
    // A tile left out says so where its edge would be (requested 2026-12-08).
    let edgeWords = tile ? tileEdgeWords(facts, own ? own.edge : "", own ? own.angle : null) : "";
    if (left) edgeWords = LEFT_OUT_WORDS;
    say("#tessTileEdge", edgeWords);
    // The tile's own clay and printing time, under its edge (requested
    // 2026-12-08). Nothing while the wall works or with no count.
    const clayed = tile && !left ? tileClayWords(S.plan, tile.name) : "";
    say("#tessTileClay", clayed);
    hide("#tessTileClay", !clayed);
    // A tile that may sag says so when it is picked (requested 2026-12-07).
    const sagging = sagOf(S.plan, tile);
    say("#tessTileSag", sagging ? sagging.says : "");
    hide("#tessTileSag", !sagging);
    const support = tile && !left ? S.plan?.backing : null;
    const backingNote = support && (support.missing?.includes(tile.name) || smoothRailFit(S.plan)?.fits === 0)
      ? "No groove on this tile. It needs separate support."
      : support?.partial?.includes(tile.name)
        ? "The rail passes through this tile. Its short hook needs extra support." : "";
    say("#tessTileBacking", backingNote);
    hide("#tessTileBacking", !backingNote);
    // A tile that shares its print file says so (requested 2026-12-08).
    const group = tile && !left && layNow() ? groupOf(S.plan, tile.name) : null;
    let grouped = "";
    if (group) {
      grouped = S.printFiles
        ? `Its print file ${group.letter} prints ${count(group.count, "tile")}.`
        : `Its file ${group.letter} is shared by ${count(group.count, "tile")}.`;
    }
    say("#tessTileGroup", grouped);
    hide("#tessTileGroup", !grouped);
    // A tile left out has no Weaves or Images of its own to show.
    showTileTerms(left ? null : tile);
    able("#tessOpenTileButton", Boolean(tile) && !left && !S.working && !S.tileBusy);
    able("#tessSaveTileButton", Boolean(tile) && !left && !S.working && !S.tileBusy);
    // Leave this tile out, or Put it back, last on the card (requested
    // 2026-12-08). Once, a tile left out that is another tile now.
    say("#tessLeaveTileButton", left ? PUT_BACK : LEAVE_OUT);
    able("#tessLeaveTileButton", Boolean(tile) && !S.working && (left ? Boolean(own) : Boolean(tileMiddle(S.plan, tile))));
    say("#tessTileStatus", tile ? S.tileNote || S.gapNote : S.gapNote);

    const found = wall ? warnings() : [];
    hide("#tessWarningSection", !found.length);
    say("#tessWarningBadge", String(found.length));
    list("#tessWarningList", found, warningItem);
    const joined = wall && facts.joined?.length && plan.warningKinds.includes("joined") && facts.joined.length;
    say("#tessJoinedNote", joined ? `${count(joined, "small edge piece")} `
      + (joined === 1 ? "prints with its neighbor." : "print with neighboring tiles.") : "");
    hide("#tessJoinedNote", !joined);

    // One rail carries a row, so the list has one line a row, bottom row first.
    // Tiles in steps each hang on a short rail of their own (requested
    // 2026-12-07): the list has one line a size, and the sheet every rail.
    // Otherwise one rail carries a row; a row made flat all along hangs on
    // no rail, and its line says so (requested 2026-12-07).
    let rails = [];
    const pieces = wall && facts.rail && Array.isArray(facts.rail.pieces) && Array.isArray(facts.sizes);
    // Smooth walls list the level rail that fits each supported tile.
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
      // A row whose rail sits lower than the rest, so more of its part tiles
      // keep a groove, says how far up its tiles (requested 2026-12-08).
      const ups = Array.isArray(facts.rail.rows_up_fired) ? facts.rail.rows_up_fired : [];
      const usual = Number(facts.rail.up_fired);
      rails = facts.rail.top_edges_fired.map((edge, row) => {
        if (!Number.isFinite(edge)) return `Row ${row + 1}: needs no rail`;
        const up = Number(ups[row]);
        const own = Number.isFinite(up) && Math.abs(up - usual) > 1e-6 ? `, ${length(up)} up its tiles` : "";
        return `Row ${row + 1}: ${length(edge)}${own}`;
      });
    }
    say("#tessRailHint", ownRails ? RAIL_OWN_HINT : pieces ? RAIL_PIECES_HINT : MARKUP.railHint);
    hide("#tessRailSection", !rails.length);
    list("#tessRailList", rails, (words) => line("li", words));

    // The wall is drawn last, so nothing above waits on it.
    // The editor has its own renderer. Build the main wall only when it
    // can be seen, including on return from the editor.
    if (editingWall()) return;
    if (wall) drawWall(plan);
    if (shows === "solid") {
      drawSolid();
      if (canPickSolid()) say("#tessTileHint", "Click a tile to see its settings and print options.");
    }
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
      // The picture up close was of the wall before. A wall of another
      // size is shown whole again; the same wall stays as enlarged, as far
      // as its coil allows, and its part in view is asked for again.
      dropPart();
      const size = `${wide} ${tall}`;
      const enlarged = zoom.scale > 1;
      if (zoomWall !== size) zoom.scale = 1;
      zoomWall = size;
      if (enlarged) zoomTo(zoom.scale, [0, 0]);
    }
    markTiles();
    const support = $("#tessWallGrid .tess-tile-support");
    if (support) support.setAttribute("visibility", showBacking ? "visible" : "hidden");
    drawGrowPoint();
    drawTurns();
    showLayerHint();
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

  // The places the biggest tiles grow in, each with its dashed Reach, where
  // the smallest start (in steps, with fainter dashed lines where each size
  // gives way to the next) or where tiles are small again (smoothly): a dot
  // as a dot and a circle, an oval, a box, a polygon or a drawn shape as its
  // outline and the outline grown by its Reach (requested 2026-12-08). Under
  // Smoothly a place that dents in is pushed as its outline made round-out,
  // drawn dotted. While a dot or its Reach moves, the tiles worked out on the
  // page are drawn under them. Drawn on the wall only, over the tiles; the 3D
  // view shows the tiles alone.
  function drawGrowPoint() {
    const plan = S.plan;
    const drawing = $("#tessWallGrid svg");
    if (!drawing) return;
    let group = drawing.querySelector(".tess-grow");
    const places = placesOf(S.job);
    const shown = plan && plan.ok && gridPlan === plan && pointed(S.job);
    const wanted = shown && places.length;
    // What the shape tools have under way: a shape dragged out or laid, and
    // Space's frame with its grips.
    const tools = shown && wallTools ? [wallTools.layer(pixelsPerMm())] : [];
    if (!wanted) {
      if (group) group.replaceChildren(...tools);
      else if (tools.length) {
        group = shape("g", { class: "tess-grow" });
        group.append(...tools);
        drawing.append(group);
      }
      showPlaceNotes([], null);
      return;
    }
    if (!group) {
      group = shape("g", { class: "tess-grow" });
      drawing.append(group);
    }
    const [wide, tall] = plan.facts.wall_fired;
    const scale = pixelsPerMm();
    const marks = [];
    const dragging = pointDrag || shapeDrag;
    const live = dragging && dragging.live ? dragging.live : null;
    if (live && live.tiles.length) {
      const lines = shape("g", {});
      lines.append(shape("path", { class: "tess-grow-live", d: partsPath(live.tiles, tall) }));
      if (live.cut?.length) {
        lines.append(shape("path", { class: "tess-grow-live-cut", d: partsPath(live.cut, tall) }));
      }
      if (plan.outline || plan.holes?.length) {
        // Only the preview grid is clipped. Keep the dot and Reach draggable
        // even when they cross an opening or extend beyond the outline.
        const mask = shape("mask", { id: "tessGrowMask", maskUnits: "userSpaceOnUse",
          x: 0, y: 0, width: wide, height: tall });
        const edge = plan.outline ? partsPath(plan.outline.parts, tall) : `M0 0H${at(wide)}V${at(tall)}H0Z`;
        mask.append(shape("path", { fill: "white", d: edge }));
        for (const hole of plan.holes || []) {
          mask.append(shape("path", { fill: "black", d: partsPath([hole.points_mm], tall) }));
        }
        marks.push(mask);
        lines.setAttribute("mask", "url(#tessGrowMask)");
      }
      marks.push(lines);
    }
    const sizes = inSteps(S.job) ? stepsCount(plan) : 1;
    const smooth = inSmooth(S.job);
    const lines = (outlines) => outlines.map((outline) => outline
      .map(([u, v], index) => `${index ? "L" : "M"}${at(u)} ${at(tall - v)}`).join("") + "Z").join("");
    const worked = manyPlaces(S.job) ? placesWorked(places, wide, tall) : null;
    // A place that is not a dot: its outline, and its Reach as the place's
    // part on the wall grown by it (In steps), or as the outline the push
    // takes, made round-out where the part dents in, grown by it (Smoothly).
    if (worked) {
      // Each mark says which place it is for, by its number in the list.
      places.forEach((place, k) => {
        if (place.kind === "point") return;
        const outline = placeOutline(place, wide, tall);
        if (outline && outline.length >= 3) {
          marks.push(shape("path", {
            class: S.placeChosen === k ? "tess-grow-place is-chosen" : "tess-grow-place",
            "data-place": k,
            d: lines([outline]),
          }));
        }
      });
      if (smooth) {
        worked.places.forEach((joined) => {
          if (joined.members.every((k) => places[k].kind === "point")) return;
          const first = joined.members[0];
          if (joined.dented) {
            marks.push(shape("path", { class: "tess-grow-hull", "data-place": first, d: lines([joined.hull]) }));
          }
          marks.push(shape("path", {
            class: "tess-grow-reach", "data-place": first, d: lines([grownOutline(joined.hull, joined.reach)]),
          }));
        });
      } else {
        places.forEach((place, k) => {
          const part = worked.sizer.parts[k];
          if (place.kind === "point" || !part) return;
          const reach = worked.sizer.reaches[k];
          const levels = [];
          for (let step = 1; step < sizes - 1; step += 1) levels.push((reach * step) / (sizes - 1));
          levels.push(reach);
          const drawn = reachLines(worked, k, levels);
          drawn.slice(0, -1).forEach((outlines) => {
            if (outlines.length) marks.push(shape("path", { class: "tess-grow-step", "data-place": k, d: lines(outlines) }));
          });
          marks.push(shape("path", { class: "tess-grow-reach", "data-place": k, d: lines(drawn[drawn.length - 1]) }));
        });
      }
    }
    // Each dot, with its Reach as a circle.
    places.forEach((place, k) => {
      if (place.kind !== "point") return;
      const x = place.x * wide;
      const y = tall - place.y * tall;
      const reach = place.reach * wide;
      for (let step = 1; step < sizes - 1; step += 1) {
        marks.push(shape("circle", {
          class: "tess-grow-step", cx: at(x), cy: at(y), r: at((reach * step) / (sizes - 1)),
        }));
      }
      marks.push(shape("circle", { class: "tess-grow-ring tess-grow-reach", cx: at(x), cy: at(y), r: at(reach) }));
      marks.push(shape("circle", {
        class: S.placeChosen === k ? "tess-grow-dot is-chosen" : "tess-grow-dot",
        "data-place": k,
        cx: at(x),
        cy: at(y),
        r: at(scale > 0 ? 6 / scale : wide / 100),
      }));
    });
    group.replaceChildren(...marks, ...tools);
    showPlaceNotes(places, worked);
  }

  // The wall's places, set from elsewhere: the shape tools that make them
  // (docs/plan-size-fields-and-outline-shapes.md, section 8, second wave) and
  // the tests. Anything that is not a list of places changes nothing.
  function setPlaces(list) {
    if (!Array.isArray(list)) return false;
    const places = list.map(copyPlace);
    if (!places.every(Boolean)) return false;
    const before = placesNow();
    S.job.grow_fields = places.length ? places : null;
    choosePlace(null);
    placesChanged(before);
    showTileSizes();
    drawGrowPoint();
    changed(true);
    return true;
  }

  // The places on a wall as the page works them out, for the test that pins
  // them to the tile maker's own: each place's outline, and the places
  // joined, with what is off the wall.
  function placesOn(job, [wide, tall]) {
    const places = placesOf(job);
    const worked = joinedPlaces(places, wide, tall);
    return {
      outlines: places.map((place) => placeOutline(place, wide, tall)),
      places: worked.places,
      off: worked.off,
      broken: worked.sizer.broken,
    };
  }

  // The places on a wall worked out once for its drawing, kept while
  // nothing about them changes.
  let placesMemo = null;
  function placesWorked(places, wide, tall) {
    const key = JSON.stringify([places.map(copyPlace), wide, tall]);
    if (!placesMemo || placesMemo.key !== key) placesMemo = { key, worked: joinedPlaces(places, wide, tall) };
    return placesMemo.worked;
  }

  // A round-out outline grown by `reach`: its sides moved out, joined by
  // arcs round its corners. One corner grows into a circle.
  function grownOutline(hull, reach) {
    const count = hull.length;
    const arc = (cx, cy, from, to) => {
      let end = to;
      while (end < from) end += 2 * Math.PI;
      const steps = Math.max(1, Math.ceil((end - from) / (Math.PI / 24)));
      return Array.from({ length: steps + 1 }, (_, k) => {
        const angle = from + ((end - from) * k) / steps;
        return [cx + reach * Math.cos(angle), cy + reach * Math.sin(angle)];
      });
    };
    if (count === 1) return arc(hull[0][0], hull[0][1], 0, 2 * Math.PI - Math.PI / 24);
    // Each side's way out, to its right as the outline runs counter-clockwise.
    const outward = hull.map(([x, y], k) => {
      const [nx, ny] = hull[(k + 1) % count];
      const long = Math.hypot(nx - x, ny - y) || 1;
      return Math.atan2(-(nx - x) / long, (ny - y) / long);
    });
    return hull.flatMap(([x, y], k) => arc(x, y, outward[(k - 1 + count) % count], outward[k]));
  }

  // A place's Reach, and the lines where each size gives way In steps, as
  // closed lines: the part on the wall grown by each distance. A part that
  // is round-out grows exactly; one that dents in is traced where the
  // distance to it is each one.
  function reachLines(worked, k, levels) {
    // Kept with the places worked out, so drawing again traces nothing again.
    const key = `${k}|${levels.join(",")}`;
    worked.drawn = worked.drawn || new Map();
    if (!worked.drawn.has(key)) worked.drawn.set(key, reachLinesNow(worked, k, levels));
    return worked.drawn.get(key);
  }

  function reachLinesNow(worked, k, levels) {
    const part = worked.sizer.parts[k];
    const hull = roundOut(part.corners);
    const hullArea = hull.length >= 3 ? Math.abs(signedArea(hull)) : 0;
    if (!(hullArea - part.area > 1e-6 * Math.max(hullArea, 1))) {
      return levels.map((level) => [grownOutline(hull, level)]);
    }
    const xs = part.corners.map(([x]) => x);
    const ys = part.corners.map(([, y]) => y);
    const far = Math.max(...levels) * 1.05;
    const box = [Math.min(...xs) - far, Math.min(...ys) - far, Math.max(...xs) + far, Math.max(...ys) + far];
    return traced((x, y) => worked.sizer.distance(k, x, y), box, levels);
  }

  // Where a distance over a box is each of `levels`, as closed lines, traced
  // over a grid of squares.
  function traced(distance, [x0, y0, x1, y1], levels, cells = 96) {
    const step = Math.max(x1 - x0, y1 - y0) / cells;
    const nx = Math.ceil((x1 - x0) / step) + 1;
    const ny = Math.ceil((y1 - y0) / step) + 1;
    const values = new Float64Array(nx * ny);
    for (let j = 0; j < ny; j += 1) {
      for (let i = 0; i < nx; i += 1) values[j * nx + i] = distance(x0 + i * step, y0 + j * step);
    }
    const value = (i, j) => values[j * nx + i];
    return levels.map((level) => {
      // Where the level crosses each side of a square, named by the side.
      const crossing = (i, j, di, dj) => {
        const a = value(i, j);
        const b = value(i + di, j + dj);
        const share = (level - a) / (b - a);
        return [x0 + (i + di * share) * step, y0 + (j + dj * share) * step];
      };
      const ends = new Map();
      const spots = new Map();
      const link = (one, other) => {
        ends.set(one[0], [...(ends.get(one[0]) || []), other[0]]);
        ends.set(other[0], [...(ends.get(other[0]) || []), one[0]]);
        spots.set(one[0], one[1]);
        spots.set(other[0], other[1]);
      };
      for (let j = 0; j < ny - 1; j += 1) {
        for (let i = 0; i < nx - 1; i += 1) {
          const under = [value(i, j), value(i + 1, j), value(i + 1, j + 1), value(i, j + 1)].map((v) => v < level);
          const sides = [];
          if (under[0] !== under[1]) sides.push([`h${i},${j}`, crossing(i, j, 1, 0)]);
          if (under[1] !== under[2]) sides.push([`v${i + 1},${j}`, crossing(i + 1, j, 0, 1)]);
          if (under[2] !== under[3]) sides.push([`h${i},${j + 1}`, crossing(i, j + 1, 1, 0)]);
          if (under[3] !== under[0]) sides.push([`v${i},${j}`, crossing(i, j, 0, 1)]);
          if (sides.length === 2) link(sides[0], sides[1]);
          else if (sides.length === 4) {
            link(sides[0], sides[1]);
            link(sides[2], sides[3]);
          }
        }
      }
      // The pieces walked into closed lines.
      const seen = new Set();
      const outlines = [];
      ends.forEach((_, first) => {
        if (seen.has(first)) return;
        const line = [];
        let at = first;
        let before = null;
        while (at !== undefined && !seen.has(at)) {
          seen.add(at);
          line.push(spots.get(at));
          const onward = (ends.get(at) || []).find((key) => key !== before && !seen.has(key));
          before = at;
          at = onward;
        }
        if (line.length >= 3) outlines.push(line);
      });
      return outlines;
    });
  }

  // What is said beside a place on the wall (requested 2026-12-08): that it
  // is too small to hold a tile, or off the wall, as the newest plan says
  // while it answers these places; and under Smoothly, beside a box, a
  // polygon, a drawn shape with straight sides or a place that dents in, that
  // tiles stay long beside a straight side.
  function showPlaceNotes(places, worked) {
    const box = $("#tessPlaceNotes");
    if (!box) return;
    const plan = S.plan;
    const notes = [];
    if (worked && plan && plan.facts) {
      const [wide, tall] = plan.facts.wall_fired;
      const facts = plan.facts;
      const answers = Array.isArray(facts.grow_fields)
        && JSON.stringify(facts.grow_fields.map(copyPlace)) === JSON.stringify(places.map(copyPlace));
      // Under the place, or over it near the wall's bottom; kept on the wall.
      const beside = (points, words) => {
        const xs = points.map(([x]) => x);
        const ys = points.map(([, y]) => y);
        const x = clamp((Math.min(...xs) + Math.max(...xs)) / 2, 0, wide);
        const low = Math.min(...ys);
        const under = low > tall * 0.2;
        const y = clamp(under ? low : Math.max(...ys), 0, tall);
        notes.push({ left: (x / wide) * 100, top: (1 - y / tall) * 100, under, words });
      };
      const outlineOf = (k) => (places[k].kind === "point"
        ? [[places[k].x * wide, places[k].y * tall]]
        : placeOutline(places[k], wide, tall) || [[places[k].x * wide, places[k].y * tall]]);
      worked.places.forEach((joined, index) => {
        const said = [];
        const told = answers && Array.isArray(facts.places) && facts.places[index];
        if (told && typeof told.says === "string" && told.says) said.push(told.says);
        const straight = joined.dented || joined.members.some((k) => ["box", "polygon"].includes(places[k].kind)
          || (places[k].kind === "shape" && !places[k].smooth));
        if (inSmooth(S.job) && straight) said.push(STRAIGHT_SIDES);
        if (said.length) beside(joined.members.flatMap(outlineOf), said);
      });
      // Off the wall is worked out here, so it is said as the place moves.
      if (Array.isArray(worked.off)) {
        worked.off.forEach((k) => {
          if (!places[k]) return;
          const points = outlineOf(k).map(([x, y]) => [clamp(x, 0, wide), clamp(y, 0, tall)]);
          beside(points, [OFF_THE_WALL]);
        });
      }
    }
    // Laid again only when what is said, or where, changes.
    const said = JSON.stringify(notes);
    if (box.dataset.said !== said) {
      box.dataset.said = said;
      box.replaceChildren(...notes.map(({ left, top, under, words }) => {
        const note = document.createElement("p");
        note.className = under ? "tess-place-note" : "tess-place-note is-over";
        note.style.left = `${at(clamp(left, 12, 88))}%`;
        note.style.top = `${at(top)}%`;
        note.textContent = words.join(" ");
        return note;
      }));
    }
    hide("#tessPlaceNotes", !notes.length);
    spreadNotes(box);
  }

  // Notes that would cover one another are moved apart, each away from its
  // place: one under its place moves down, one over it moves up. Worked out
  // again whenever the wall is drawn, as its size on the screen may change.
  function spreadNotes(box) {
    const placed = [];
    [...box.children].forEach((note) => {
      note.style.translate = "";
      const rect = note.getBoundingClientRect();
      if (!(rect.width > 0 && rect.height > 0)) return;
      const up = note.classList.contains("is-over");
      let shift = 0;
      for (let round = 0; round <= placed.length; round += 1) {
        const top = rect.top + shift;
        const bottom = rect.bottom + shift;
        const hit = placed.find((other) => rect.left < other.right && other.left < rect.right
          && top < other.bottom && other.top < bottom);
        if (!hit) break;
        shift = up ? hit.top - rect.bottom - 4 : hit.bottom - rect.top + 4;
      }
      if (shift) note.style.translate = `0 ${Math.round(shift)}px`;
      placed.push({ left: rect.left, right: rect.right, top: rect.top + shift, bottom: rect.bottom + shift });
    });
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

  // The Tile sizes panel's line when it is closed (requested 2026-12-08):
  // the choice, how many places, and In steps how many sizes the newest plan
  // gives, as "In steps · 3 places · 4 sizes".
  function sizesSummary(facts) {
    const job = S.job;
    if (!pointed(job)) return "All the same";
    const placed = placesOf(job).length;
    const said = [inSmooth(job) ? "Smoothly" : "In steps", placed ? count(placed, "place") : "no places yet"];
    const sizes = inSteps(job) && plannedInSteps(facts) && Array.isArray(facts.sizes) ? facts.sizes.length : 0;
    if (sizes) said.push(count(sizes, "size"));
    return said.join(" · ");
  }

  // A tile's size as one number: about how wide it is, its two sides averaged.
  const meanSide = (pair) => (Array.isArray(pair) && pair.length === 2 ? (pair[0] + pair[1]) / 2 : NaN);
  function smoothWords(biggest, smallest, tiles) {
    return `Biggest ${length(biggest)} · smallest on this wall ${length(smallest)} · ${count(tiles, "tile")}`;
  }

  // ---------------------------------------------------------------- places
  //
  // Places where the tiles are biggest (requested 2026-12-08; docs/plan-size-
  // fields-and-outline-shapes.md, sections 1, 2, 4 and 11): the page's copy of
  // clayline.size_fields, pinned to it by tests. A place is kept as the job
  // carries it, as shares of the wall: its `kind` (point, oval, box, polygon
  // or shape), its centre `x` and `y`, its size `w` and `h`, its `turn` in
  // degrees counter-clockwise, a polygon's `sides`, a box's or polygon's
  // corner `round`, a drawn shape's `points` and `smooth`, and its `reach`, a
  // share of the wall's width, shown as Reach. Today's dot is one point place.
  // Every length worked out here is the wall's, fired: the planner's are the
  // same grown by the clay's shrinkage, which changes no step and no push.
  const PLACE_KINDS = ["point", "oval", "box", "polygon", "shape"];
  const SIZED_PLACES = ["oval", "box", "polygon"];
  const LEAST_SIDES = 3;
  const MOST_SIDES = 12;
  const LEAST_PLACE_POINTS = 3;
  // A part on the wall with less area than this, in square millimetres, is none.
  const NO_AREA = 1e-6;
  const isNumber = (value) => typeof value === "number" && Number.isFinite(value);

  // A place as the job carries it, only the keys its kind reads; null for
  // anything that is not a place.
  function copyPlace(place) {
    if (!place || typeof place !== "object" || !PLACE_KINDS.includes(place.kind)) return null;
    if (![place.x, place.y, place.reach].every(isNumber)) return null;
    const out = { kind: place.kind, x: place.x, y: place.y };
    if (SIZED_PLACES.includes(place.kind)) {
      if (!isNumber(place.w) || !isNumber(place.h)) return null;
      out.w = place.w;
      out.h = place.h;
    }
    if (place.kind !== "point") {
      const turn = place.turn ?? 0;
      if (!isNumber(turn)) return null;
      out.turn = turn;
    }
    if (place.kind === "polygon") {
      if (!Number.isInteger(place.sides) || place.sides < LEAST_SIDES || place.sides > MOST_SIDES) return null;
      out.sides = place.sides;
    }
    if (place.kind === "box" || place.kind === "polygon") {
      const round = place.round ?? 0;
      if (!isNumber(round) || round < 0 || round > 1) return null;
      out.round = round;
    }
    if (place.kind === "shape") {
      const smooth = place.smooth ?? false;
      const pairs = Array.isArray(place.points)
        && place.points.every((pair) => Array.isArray(pair) && pair.length === 2 && pair.every(isNumber));
      if (!pairs || typeof smooth !== "boolean") return null;
      out.points = place.points.map(([x, y]) => [x, y]);
      out.smooth = smooth;
    }
    out.reach = place.reach;
    return out;
  }

  const dotPlace = ([x, y, reach]) => ({ kind: "point", x, y, reach });

  // A job's places: its list, or else the one dot an older job's point stands for.
  function placesOf(job) {
    if (Array.isArray(job.grow_fields) && job.grow_fields.length) return job.grow_fields;
    const point = job.grow_point;
    if (Array.isArray(point) && point.length === 3 && point.every(isNumber)) return [dotPlace(point)];
    return [];
  }

  // The places a job sent from elsewhere holds: its list, or else the one dot
  // its point stands for; null for none, and undefined when it says nothing
  // readable, so what was here stays.
  function placesFrom(sent) {
    const list = sent.grow_fields;
    if (Array.isArray(list) && list.length) {
      const places = list.map(copyPlace);
      return places.every(Boolean) ? places : undefined;
    }
    const point = sent.grow_point;
    if (Array.isArray(point) && point.length === 3 && point.every(isNumber)) return [dotPlace(point)];
    if (point !== undefined && point !== null) return undefined;
    return "grow_fields" in sent || "grow_point" in sent ? null : undefined;
  }

  // The wall's one dot as [across, up, reach] when its places are exactly
  // one dot, which today's dot handles and boxes work; otherwise null.
  function oneDot(job) {
    const places = placesOf(job);
    if (places.length !== 1 || places[0].kind !== "point") return null;
    const [{ x, y, reach }] = places;
    return [x, y, reach];
  }
  // Whether the wall has more than one place, or a place that is not a dot.
  const manyPlaces = (job) => placesOf(job).length > 0 && oneDot(job) === null;
  // The wall's one dot, set or taken away.
  function setDot(point) {
    S.job.grow_fields = point ? [dotPlace(point)] : null;
  }
  // One place set, by its number in the list; one past the end adds it.
  function setPlaceAt(index, place) {
    const places = [...placesOf(S.job)];
    places[index] = place;
    S.job.grow_fields = places;
  }
  // The wall's places as a step to undo keeps them, or null for none.
  function placesNow() {
    const places = placesOf(S.job);
    return places.length ? places.map(copyPlace) : null;
  }

  function signedArea(points) {
    return points.reduce((sum, [x1, y1], index) => {
      const [x2, y2] = points[(index + 1) % points.length];
      return sum + x1 * y2 - x2 * y1;
    }, 0) / 2;
  }

  // A place's corners on a wall `wide` by `tall`, counter-clockwise; null for
  // a dot. A place lies on the same line as an outline shape made from the
  // same dict (requested 2026-12-08): the shape module's shapePoints, which
  // clayline.wall_outlines.shape_points and so clayline.size_fields.outline
  // follow point for point.
  function placeOutline(place, wide, tall) {
    if (place.kind === "point") return null;
    const points = window.ClaylineTessShapes.shapePoints(place, [wide, tall]);
    if (points.length >= 3 && signedArea(points) < 0) points.reverse();
    return points;
  }

  // Whether two straight pieces meet, touching included.
  function piecesMeet([ax, ay], [bx, by], [cx, cy], [dx, dy]) {
    const side = (px, py, qx, qy, rx, ry) => (qx - px) * (ry - py) - (qy - py) * (rx - px);
    const within = (px, py, qx, qy, rx, ry) => Math.min(px, qx) <= rx && rx <= Math.max(px, qx)
      && Math.min(py, qy) <= ry && ry <= Math.max(py, qy);
    const d1 = side(cx, cy, dx, dy, ax, ay);
    const d2 = side(cx, cy, dx, dy, bx, by);
    const d3 = side(ax, ay, bx, by, cx, cy);
    const d4 = side(ax, ay, bx, by, dx, dy);
    if (((d1 > 0 && d2 < 0) || (d1 < 0 && d2 > 0)) && ((d3 > 0 && d4 < 0) || (d3 < 0 && d4 > 0))) return true;
    return (d1 === 0 && within(cx, cy, dx, dy, ax, ay)) || (d2 === 0 && within(cx, cy, dx, dy, bx, by))
      || (d3 === 0 && within(ax, ay, bx, by, cx, cy)) || (d4 === 0 && within(ax, ay, bx, by, dx, dy));
  }

  // Whether a closed line crosses itself, which the tile maker refuses.
  function crossesItself(line) {
    // A point given twice in a row is one corner, as the tile maker reads it;
    // kept, its two neighbours' pieces would seem to touch.
    const points = line.filter(([x, y], k) => {
      const [px, py] = line[(k - 1 + line.length) % line.length];
      return x !== px || y !== py;
    });
    const count = points.length;
    for (let i = 0; i < count; i += 1) {
      for (let j = i + 2; j < count; j += 1) {
        if (i === 0 && j === count - 1) continue;
        if (piecesMeet(points[i], points[(i + 1) % count], points[j], points[(j + 1) % count])) return true;
      }
    }
    return false;
  }

  // Whether a spot is inside a closed line, on it included.
  function insideOutline(points, x, y) {
    let inside = false;
    for (let i = 0, j = points.length - 1; i < points.length; j = i, i += 1) {
      const [xi, yi] = points[i];
      const [xj, yj] = points[j];
      if ((xj - xi) * (y - yi) - (yj - yi) * (x - xi) === 0
        && Math.min(xi, xj) <= x && x <= Math.max(xi, xj) && Math.min(yi, yj) <= y && y <= Math.max(yi, yj)) {
        return true;
      }
      if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
    }
    return inside;
  }

  function pieceDistance(x, y, [ax, ay], [bx, by]) {
    const ex = bx - ax;
    const ey = by - ay;
    const long = ex * ex + ey * ey;
    const along = long > 0 ? clamp(((x - ax) * ex + (y - ay) * ey) / long, 0, 1) : 0;
    return Math.hypot(x - (ax + along * ex), y - (ay + along * ey));
  }

  // The part of a straight piece on the wall, or null.
  function pieceOnWall(from, to, wide, tall) {
    const [ax, ay] = from;
    const [bx, by] = to;
    const dx = bx - ax;
    const dy = by - ay;
    let t0 = 0;
    let t1 = 1;
    for (const [p, q] of [[-dx, ax], [dx, wide - ax], [-dy, ay], [dy, tall - ay]]) {
      if (p === 0) {
        if (q < 0) return null;
      } else if (p < 0) {
        const r = q / p;
        if (r > t1) return null;
        if (r > t0) t0 = r;
      } else {
        const r = q / p;
        if (r < t0) return null;
        if (r < t1) t1 = r;
      }
    }
    return [t0 === 0 ? from : [ax + t0 * dx, ay + t0 * dy], t1 === 1 ? to : [ax + t1 * dx, ay + t1 * dy]];
  }

  const onTheWall = ([x, y], wide, tall) => x >= 0 && x <= wide && y >= 0 && y <= tall;

  // A place's part on the wall: for a dot its spot, for any other kind its
  // outline, the pieces of the part's edge (the outline's pieces on the wall,
  // and the wall's own edge inside the outline), its corners and its area.
  // Null when none of it is on the wall, or when it can't be a place (a line
  // that crosses itself, no size), which the tile maker refuses.
  function placePart(place, wide, tall) {
    if (place.kind === "point") {
      const spot = [place.x * wide, place.y * tall];
      return onTheWall(spot, wide, tall) ? { dot: spot, corners: [spot], edges: [], area: 0 } : null;
    }
    const outline = placeOutline(place, wide, tall);
    if (!outline || outline.length < 3 || crossesItself(outline)) return null;
    const area = areaOf(onWall(outline, wide, tall));
    if (!(area >= NO_AREA)) return null;
    const edges = [];
    const corners = outline.filter((point) => onTheWall(point, wide, tall));
    outline.forEach((point, index) => {
      const piece = pieceOnWall(point, outline[(index + 1) % outline.length], wide, tall);
      if (!piece) return;
      edges.push(piece);
      corners.push(piece[0], piece[1]);
    });
    const wallCorners = [[0, 0], [wide, 0], [wide, tall], [0, tall]];
    wallCorners.forEach((corner, index) => {
      if (insideOutline(outline, ...corner)) corners.push(corner);
      // The wall's own edge inside the outline is the part's edge too.
      const next = wallCorners[(index + 1) % 4];
      const crossings = [0, 1];
      outline.forEach((point, k) => {
        const after = outline[(k + 1) % outline.length];
        const ex = next[0] - corner[0];
        const ey = next[1] - corner[1];
        const fx = after[0] - point[0];
        const fy = after[1] - point[1];
        const across = ex * fy - ey * fx;
        if (across === 0) return;
        const t = ((point[0] - corner[0]) * fy - (point[1] - corner[1]) * fx) / across;
        const u = ((point[0] - corner[0]) * ey - (point[1] - corner[1]) * ex) / across;
        if (t > 0 && t < 1 && u >= 0 && u <= 1) crossings.push(t);
      });
      crossings.sort((one, other) => one - other);
      crossings.slice(1).forEach((t, k) => {
        const s = crossings[k];
        if (t - s <= 1e-12) return;
        const at = (share) => [corner[0] + (next[0] - corner[0]) * share, corner[1] + (next[1] - corner[1]) * share];
        if (insideOutline(outline, ...at((s + t) / 2))) edges.push([at(s), at(t)]);
      });
    });
    return { dot: null, outline, edges, corners, area };
  }

  // Places worked out once on one wall, for asking the step at many spots:
  // the page's copy of clayline.size_fields.Sizer. `broken` says a place
  // can't be one (the tile maker refuses the wall and says why).
  function placeSizer(places, wide, tall) {
    const parts = places.map((place) => placePart(place, wide, tall));
    const counted = parts.flatMap((part, k) => (part ? [k] : []));
    const reaches = places.map((place) => place.reach * wide);
    // What the tile maker refuses: no Reach, no size, a dot off the wall, a
    // drawn line with too few points or crossing itself.
    const unusable = (place, k) => {
      if (!(place.reach > 0)) return true;
      if (place.kind === "point") return !parts[k];
      if (SIZED_PLACES.includes(place.kind) && !(place.w > 0 && place.h > 0)) return true;
      if (place.kind === "shape" && new Set((place.points || []).map(String)).size < LEAST_PLACE_POINTS) return true;
      if (parts[k]) return false;
      const outline = placeOutline(place, wide, tall);
      return !outline || outline.length < 3 || crossesItself(outline);
    };
    const broken = places.some(unusable);
    const distance = (k, x, y) => {
      const part = parts[k];
      if (!part) return Infinity;
      if (part.dot) return Math.hypot(x - part.dot[0], y - part.dot[1]);
      if (onTheWall([x, y], wide, tall) && insideOutline(part.outline, x, y)) return 0;
      return part.edges.reduce((least, edge) => Math.min(least, pieceDistance(x, y, ...edge)), Infinity);
    };
    return {
      parts,
      counted,
      reaches,
      broken: broken || !counted.length,
      distance,
      // The step asked at a spot: the smallest any place asks (section 2).
      asked(x, y, deepest) {
        return counted.reduce((least, k) => Math.min(
          least,
          Math.min(deepest, Math.floor((distance(k, x, y) * deepest) / reaches[k] + 1e-9)),
        ), deepest);
      },
      // Whether a spot is inside a place that is not a dot, its edge included.
      inside(x, y) {
        return counted.some((k) => !parts[k].dot && distance(k, x, y) <= 0);
      },
      dots() {
        return counted.filter((k) => parts[k].dot).map((k) => parts[k].dot);
      },
    };
  }

  // Whether two parts on the wall touch or overlap.
  function partsMeet(one, other, sizer, a, b) {
    if (one.dot && other.dot) return one.dot[0] === other.dot[0] && one.dot[1] === other.dot[1];
    if (one.dot) return sizer.distance(b, ...one.dot) <= 0;
    if (other.dot) return sizer.distance(a, ...other.dot) <= 0;
    if (one.edges.some((edge) => other.edges.some((there) => piecesMeet(...edge, ...there)))) return true;
    return one.corners.some((corner) => sizer.distance(b, ...corner) <= 0)
      || other.corners.some((corner) => sizer.distance(a, ...corner) <= 0);
  }

  // The round-out outline round points, counter-clockwise, with no corner on
  // a straight side: one point, two, or more.
  function roundOut(points) {
    const sorted = [...new Map(points.map((point) => [String(point), point])).values()]
      .sort((one, other) => one[0] - other[0] || one[1] - other[1]);
    if (sorted.length <= 2) return sorted;
    const turn = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
    const half = (list) => {
      const kept = [];
      list.forEach((point) => {
        while (kept.length >= 2 && turn(kept[kept.length - 2], kept[kept.length - 1], point) <= 0) kept.pop();
        kept.push(point);
      });
      kept.pop();
      return kept;
    };
    const hull = [...half(sorted), ...half([...sorted].reverse())];
    return hull.length >= 3 ? hull : [sorted[0], sorted[sorted.length - 1]];
  }

  // The middle of a round-out outline: its centre of area, or of a line.
  function outlineMiddle(hull) {
    if (hull.length === 1) return [...hull[0]];
    if (hull.length === 2) return [(hull[0][0] + hull[1][0]) / 2, (hull[0][1] + hull[1][1]) / 2];
    let area = 0;
    let mx = 0;
    let my = 0;
    hull.forEach(([x1, y1], index) => {
      const [x2, y2] = hull[(index + 1) % hull.length];
      const cross = x1 * y2 - x2 * y1;
      area += cross;
      mx += (x1 + x2) * cross;
      my += (y1 + y2) * cross;
    });
    return [mx / (3 * area), my / (3 * area)];
  }

  // The places on a wall, those touching or overlapping joined into one, in
  // the order of their first place, and the places with none of their part
  // on the wall: the page's copy of clayline.size_fields.places. Each joined
  // place gives its places' numbers, its round-out outline, its middle, its
  // Reach (the longest of theirs) and whether its part on the wall dents in.
  function joinedPlaces(places, wide, tall) {
    const sizer = placeSizer(places, wide, tall);
    const { parts, counted } = sizer;
    const owner = new Map(counted.map((k) => [k, k]));
    const root = (k) => {
      let at = k;
      while (owner.get(at) !== at) {
        owner.set(at, owner.get(owner.get(at)));
        at = owner.get(at);
      }
      return at;
    };
    counted.forEach((a, index) => counted.slice(index + 1).forEach((b) => {
      if (partsMeet(parts[a], parts[b], sizer, a, b)) owner.set(root(b), root(a));
    }));
    const groups = new Map();
    counted.forEach((k) => {
      const top = root(k);
      if (!groups.has(top)) groups.set(top, []);
      groups.get(top).push(k);
    });
    const found = [...groups.values()].sort((one, other) => one[0] - other[0]).map((members) => {
      const hull = roundOut(members.flatMap((k) => parts[k].corners));
      const hullArea = hull.length >= 3 ? Math.abs(signedArea(hull)) : 0;
      let dented = false;
      if (members.length === 1 && !parts[members[0]].dot) {
        dented = hullArea - parts[members[0]].area > 1e-6 * Math.max(hullArea, 1);
      } else if (hull.length >= 3) {
        // Places joined: the round-out outline dents in where its sides run
        // over ground none of them covers.
        const size = Math.sqrt(hullArea) || 1;
        dented = hull.some((corner, index) => {
          const next = hull[(index + 1) % hull.length];
          for (let step = 1; step < 32; step += 1) {
            const x = corner[0] + ((next[0] - corner[0]) * step) / 32;
            const y = corner[1] + ((next[1] - corner[1]) * step) / 32;
            if (members.every((k) => sizer.distance(k, x, y) > 1e-7 * size)) return true;
          }
          return false;
        });
      }
      return {
        members,
        hull,
        middle: outlineMiddle(hull),
        reach: Math.max(...members.map((k) => sizer.reaches[k])),
        dented,
      };
    });
    return { places: found, off: places.flatMap((_, k) => (parts[k] ? [] : [k])), sizer };
  }

  // One place's push at a spot of the grid of the smallest tiles, given from
  // its middle there: the page's copy of clayline.smooth_tiles._shove.
  function shovePlace(place, big, qx, qy) {
    const corners = place.corners;
    let nearX = corners[0][0];
    let nearY = corners[0][1];
    if (corners.length >= 2) {
      let best = Infinity;
      const sides = corners.length >= 3 ? corners.length : 1;
      let inside = true;
      for (let k = 0; k < sides; k += 1) {
        const [ax, ay] = corners[k];
        const [bx, by] = corners[(k + 1) % corners.length];
        const ex = bx - ax;
        const ey = by - ay;
        const along = clamp(((qx - ax) * ex + (qy - ay) * ey) / (ex * ex + ey * ey), 0, 1);
        const sx = ax + along * ex;
        const sy = ay + along * ey;
        const far = (qx - sx) ** 2 + (qy - sy) ** 2;
        if (far < best) {
          best = far;
          nearX = sx;
          nearY = sy;
        }
        inside = inside && ex * (qy - ay) - ey * (qx - ax) >= 0;
      }
      if (corners.length >= 3 && inside) {
        nearX = qx;
        nearY = qy;
      }
    }
    const outX = qx - nearX;
    const outY = qy - nearY;
    const d = Math.hypot(outX, outY);
    const t = Math.min(d / place.reach, 1);
    const falling = (big - 1) * place.reach * (t - t ** 3 + t ** 4 / 2);
    const wayX = d > 0 ? outX / d : 0;
    const wayY = d > 0 ? outY / d : 0;
    return [(big - 1) * nearX + falling * wayX, (big - 1) * nearY + falling * wayY];
  }

  // A small set of straight equations solved, or null when they have no one answer.
  function solved(rows, right) {
    const n = right.length;
    const grid = rows.map((row, k) => [...row, right[k]]);
    for (let column = 0; column < n; column += 1) {
      let pivot = column;
      for (let row = column + 1; row < n; row += 1) {
        if (Math.abs(grid[row][column]) > Math.abs(grid[pivot][column])) pivot = row;
      }
      if (grid[pivot][column] === 0) return null;
      [grid[column], grid[pivot]] = [grid[pivot], grid[column]];
      for (let row = column + 1; row < n; row += 1) {
        const share = grid[row][column] / grid[column][column];
        for (let k = column; k <= n; k += 1) grid[row][k] -= share * grid[column][k];
      }
    }
    const answer = new Array(n).fill(0);
    for (let row = n - 1; row >= 0; row -= 1) {
      let sum = grid[row][n];
      for (let k = row + 1; k < n; k += 1) sum -= grid[row][k] * answer[k];
      answer[row] = sum / grid[row][row];
    }
    return answer;
  }

  // Each place's middle on the grid of the smallest tiles, so it lands on its
  // middle on the wall once every other place's push is added: the page's
  // copy of clayline.smooth_tiles._land (Newton's way, a few rounds), or
  // null when they can't all keep their spots.
  function landPlaces(shapes, big, targets) {
    const count = shapes.length;
    let centres = targets.map(([x, y]) => [x, y]);
    if (count === 1) return centres;
    const pairs = (flat) => Array.from({ length: count }, (_, k) => [flat[2 * k], flat[2 * k + 1]]);
    const missed = (at) => at.flatMap(([x, y], k) => {
      let px = 0;
      let py = 0;
      shapes.forEach((shape, other) => {
        if (other === k) return;
        const [cx, cy] = at[other];
        const [sx, sy] = shovePlace(shape, big, x - cx, y - cy);
        px += sx;
        py += sy;
      });
      return [x + px - targets[k][0], y + py - targets[k][1]];
    });
    const scale = Math.max(1, ...targets.flat().map(Math.abs));
    const step = 1e-6 * scale;
    const size = (gap) => Math.sqrt(gap.reduce((sum, value) => sum + value * value, 0));
    let gap = missed(centres);
    for (let round = 0; round < 60; round += 1) {
      if (Math.max(...gap.map(Math.abs)) < 1e-7) break;
      const flat = centres.flat();
      const slope = flat.map(() => new Array(flat.length).fill(0));
      flat.forEach((_, k) => {
        const moved = [...flat];
        moved[k] += step;
        const there = missed(pairs(moved));
        there.forEach((value, row) => { slope[row][k] = (value - gap[row]) / step; });
      });
      const change = solved(slope, gap) || [...gap];
      // Each round's step halved until the miss shrinks, as the tile maker does.
      const before = size(gap);
      let share = 1;
      let trial = centres;
      let trialGap = gap;
      for (let half = 0; half < 30; half += 1) {
        trial = pairs(flat.map((value, k) => value - share * change[k]));
        trialGap = missed(trial);
        if (size(trialGap) < before) break;
        share /= 2;
      }
      centres = trial;
      gap = trialGap;
    }
    // Places that can't keep their spots: the tile maker refuses the wall.
    return Math.max(...gap.map(Math.abs)) <= 0.01 ? centres : null;
  }

  // The smallest tiles of a job's shape on the grid, each kind's corners about
  // one of them and the corners of the smallest whole tile it is measured
  // against: the page's copy of clayline.smooth_tiles._tiles_of. A
  // rectangle; a brick, and a half brick against a whole one, leaning by their
  // lean; or the cells of a hexagon, triangle or diamond wall, from the grid
  // its plan was laid on.
  function smallestTiles(job, across, up, grid) {
    if (LATTICE_SHAPES.includes(job.shape) && grid) return grid.corners.map((cell) => [cell, cell]);
    const lean = leaning(job) ? Math.tan((leanOf(job) * Math.PI) / 180) : 0;
    const tile = (wide) => [[0, 0], [wide, 0], [wide + up * lean, up], [up * lean, up]];
    const whole = tile(across);
    // Bricks end their courses, and are built, as half bricks too: no bigger
    // than a whole brick, each line against the same line of a whole one.
    return job.shape === "brick" ? [[whole, whole], [tile(across / 2), whole]] : [[whole, whole]];
  }

  // The most the places' pushes, added, stretch a tile of the smallest size
  // (each kind in tiles) anywhere on the wall: the longest line between two
  // corners over the same line of the whole tile it is measured against. The
  // page's copy of clayline.smooth_tiles._most_stretch (ruled 2026-12-09: no
  // tile under Smoothly bigger than the tile asked).
  function mostStretch(places, grows, targets, wall, tiles) {
    const [wide, tall] = wall;
    const lines = [];
    tiles.forEach(([, whole], kind) => {
      for (let j = 0; j < whole.length; j += 1) {
        for (let k = j + 1; k < whole.length; k += 1) {
          lines.push([kind, j, k, Math.hypot(whole[k][0] - whole[j][0], whole[k][1] - whole[j][1])]);
        }
      }
    });
    const every = tiles.flatMap(([corners]) => corners);
    const across = Math.max(...every.map(([u]) => u)) - Math.min(...every.map(([u]) => u));
    const up = Math.max(...every.map(([, v]) => v)) - Math.min(...every.map(([, v]) => v));
    const pushed = (u, v) => {
      let x = 0;
      let y = 0;
      places.forEach((place) => {
        const [px, py] = shovePlace(place, grows, u - place.cx, v - place.cy);
        x += px;
        y += py;
      });
      return [u + x, v + y];
    };
    // The most stretched line of each kind of tile laid at a spot, if it may
    // be on the wall.
    const stretched = (qx, qy) => {
      let greatest = -Infinity;
      tiles.forEach(([corners], kind) => {
        const points = corners.map(([a, b]) => pushed(qx + a, qy + b));
        // Any of it may be on the wall: a tile pushed past the wall's size can
        // have every corner off it.
        const xs = points.map(([x]) => x);
        const ys = points.map(([, y]) => y);
        if (Math.min(...xs) > wide || Math.max(...xs) < 0 || Math.min(...ys) > tall || Math.max(...ys) < 0) return;
        let most = 0;
        lines.forEach(([lineKind, j, k, length]) => {
          if (lineKind !== kind) return;
          most = Math.max(most, Math.hypot(points[k][0] - points[j][0], points[k][1] - points[j][1]) / length);
        });
        greatest = Math.max(greatest, most);
      });
      return greatest;
    };
    const stepU = across / 2;
    const stepV = up / 2;
    let left = places[0].cx - targets[0][0] - across;
    let right = places[0].cx + (wide - targets[0][0]);
    let low = places[0].cy - targets[0][1] - up;
    let high = places[0].cy + (tall - targets[0][1]);
    let spots = [];
    for (let spread = 0; spread < 8; spread += 1) {
      const countU = Math.ceil((right - left) / stepU) + 1;
      const countV = Math.ceil((high - low) / stepV) + 1;
      spots = [];
      let edge = false;
      for (let b = 0; b < countV; b += 1) {
        for (let a = 0; a < countU; a += 1) {
          const x = left + a * stepU;
          const y = low + b * stepV;
          const value = stretched(x, y);
          spots.push([value, x, y]);
          if ((b === 0 || b === countV - 1 || a === 0 || a === countU - 1) && value > -Infinity) edge = true;
        }
      }
      if (!edge) break;
      const widerU = (right - left) / 4;
      const widerV = (high - low) / 4;
      left -= widerU;
      right += widerU;
      low -= widerV;
      high += widerV;
    }
    // The most stretched, the first found of equals first, looked at closer.
    const order = spots.map((spot, index) => [spot[0], index])
      .sort((p, q) => (q[0] - p[0]) || (p[1] - q[1]) || 0)
      .slice(0, 8)
      .filter(([value]) => value > -Infinity);
    if (!order.length) return 1;
    let greatest = -Infinity;
    order.forEach(([start, index]) => {
      let [value, x, y] = [start, spots[index][1], spots[index][2]];
      let sizeU = stepU;
      let sizeV = stepV;
      for (let closer = 0; closer < 12; closer += 1) {
        sizeU /= 2;
        sizeV /= 2;
        let best = -Infinity;
        let bestX = x;
        let bestY = y;
        for (const dv of [-1, 0, 1]) {
          for (const du of [-1, 0, 1]) {
            const nx = x + du * sizeU;
            const ny = y + dv * sizeV;
            const near = stretched(nx, ny);
            if (near > best) {
              best = near;
              bestX = nx;
              bestY = ny;
            }
          }
        }
        if (best > value) {
          value = best;
          x = bestX;
          y = bestY;
        }
      }
      greatest = Math.max(greatest, value);
    });
    return greatest;
  }

  // How much each of several places grows the tiles on it so that no tile on
  // the wall is bigger than the tile asked: the page's copy of
  // clayline.smooth_tiles._eased (false position between no push and the
  // full one, keeping a share that holds).
  function easedPush(big, places, pushes, targets, wall, tiles) {
    const over = (grows, found) => mostStretch(found, grows, targets, wall, tiles) - big;
    let high = big;
    let highOver = over(big, places);
    if (highOver <= 0) return { grows: big, places };
    let low = 1;
    let lowOver = 1 - big;
    let lowPlaces = null;
    let side = 0;
    for (let round = 0; round < 60; round += 1) {
      if (high - low <= 1e-6 * (big - 1)) break;
      let grows = high - (highOver * (high - low)) / (highOver - lowOver);
      if (!(low < grows && grows < high)) grows = (low + high) / 2;
      const found = pushes(grows);
      const now = found ? over(grows, found) : Infinity;
      if (now <= 0 && found) {
        low = grows;
        lowOver = now;
        lowPlaces = found;
        if (side === -1) highOver /= 2;
        side = -1;
      } else {
        high = grows;
        highOver = Math.max(now, 0);
        if (side === 1) lowOver /= 2;
        side = 1;
      }
    }
    return { grows: low, places: lowPlaces || pushes(low) };
  }

  // Whether a pushed grid's outer edge goes round the whole wall: every
  // corner of the wall inside it and none of it crossing the wall.
  function gridCovers(corners, wide, tall) {
    const last = corners.length - 1;
    const end = corners[0].length - 1;
    const ring = [
      ...corners[0],
      ...corners.slice(1).map((row) => row[end]),
      ...[...corners[last]].reverse().slice(1),
      ...corners.slice(1, last).map((row) => row[0]).reverse(),
    ];
    const wallCorners = [[0, 0], [wide, 0], [wide, tall], [0, tall]];
    if (!wallCorners.every(([x, y]) => insideOutline(ring, x, y))) return false;
    return ring.every((point, index) => {
      const piece = pieceOnWall(point, ring[(index + 1) % ring.length], wide, tall);
      if (!piece) return true;
      const [[ax, ay], [bx, by]] = piece;
      const [mx, my] = [(ax + bx) / 2, (ay + by) / 2];
      return !(Math.hypot(bx - ax, by - ay) > 0 && mx > 0 && mx < wide && my > 0 && my < tall);
    });
  }

  // Tiles in steps, worked out on the page while the point or the ring moves:
  // the page's copy of clayline.graded_tiles.split_depths and its balance
  // (docs/plan-shaped-tiles.md, section 9.2), pinned to it by a test. Every
  // length is the wall's, fired: the split is the same at any scale. Gives
  // each tile as [level, gx, gy], counted in tiles of its own size from the
  // wall's bottom left, or null when there is nothing to work out.
  function stepsLeaves(job, wall, sizes) {
    const [wide, tall] = wall;
    // Any number of places of any kind (requested 2026-12-08), or one dot.
    const many = manyPlaces(job);
    const point = many ? null : oneDot(job);
    if (!(many || (point && point[2] > 0)) || !(sizes >= 1) || !(job.columns >= 1 && job.rows >= 1)) return null;
    const sizer = many ? placeSizer(placesOf(job), wide, tall) : null;
    if (sizer && sizer.broken) return null;
    const gap = Math.max(0, Number(job.joint_mm) || 0);
    const pitchU = (wide + gap) / job.columns;
    const pitchV = (tall + gap) / job.rows;
    const deepest = sizes - 1;
    const fine = 2 ** deepest;
    // The big tile a dot is on: in a gap the nearest, the lower one on a
    // tie, then the left.
    const tileOf = (px, py) => {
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
      return best;
    };
    // The step asked at a tile's middle: the smallest any place asks.
    let ask;
    if (many) {
      ask = (u, v) => sizer.asked(u, v, deepest);
    } else {
      const px = point[0] * wide;
      const py = point[1] * tall;
      const reach = point[2] * wide;
      ask = (u, v) => Math.min(deepest, Math.floor((Math.hypot(u - px, v - py) * deepest) / reach + 1e-9));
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
    // The tile each dot is on stays whole, and so does every tile whose
    // middle is inside a place.
    (many ? sizer.dots() : [[point[0] * wide, point[1] * tall]]).forEach(([px, py]) => {
      const best = tileOf(px, py);
      fill(cap, best[1] * fine, best[2] * fine, fine, 0);
    });
    if (many) {
      for (let row = 0; row < job.rows; row += 1) {
        for (let column = 0; column < job.columns; column += 1) {
          if (sizer.inside(column * pitchU + (pitchU - gap) / 2, row * pitchV + (pitchV - gap) / 2)) {
            fill(cap, row * fine, column * fine, fine, 0);
          }
        }
      }
    }
    for (let level = 0; level < deepest; level += 1) {
      const block = 2 ** (deepest - level);
      const across = pitchU / 2 ** level;
      const up = pitchV / 2 ** level;
      for (let gy = 0; gy < rows / block; gy += 1) {
        for (let gx = 0; gx < columns / block; gx += 1) {
          const at = gy * block * columns + gx * block;
          if (depth[at] !== level || cap[at] <= level) continue;
          const asked = ask(gx * across + (across - gap) / 2, gy * up + (up - gap) / 2);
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

  // How far a point is from a tile's outline: nothing inside it.
  function farFromOutline(outline, x, y) {
    if (insideOutline(outline, x, y)) return 0;
    let least = Infinity;
    outline.forEach(([ax, ay], index) => {
      const [bx, by] = outline[(index + 1) % outline.length];
      const run = (bx - ax) ** 2 + (by - ay) ** 2;
      const share = run > 0 ? clamp(((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / run, 0, 1) : 0;
      least = Math.min(least, Math.hypot(x - (ax + share * (bx - ax)), y - (ay + share * (by - ay))));
    });
    return least;
  }

  // Every shape but rectangles and level bricks in steps (requested
  // 2026-12-08), worked out on the page while a place moves: which big tiles
  // stay whole and how many steps smaller the rest are laid. The page's copy
  // of clayline.graded_shapes.big_steps and its balance, pinned to it by a
  // test. ``big`` is the big tiles the planner laid, from its facts: each
  // one's outline and middle, fired, its row and column, and the tiles
  // beside it by number. Gives each big tile's step, or null.
  function shapeSteps(job, wall, sizes, big) {
    const [wide, tall] = wall;
    const many = manyPlaces(job);
    const point = many ? null : oneDot(job);
    if (!(many || (point && point[2] > 0)) || !(sizes >= 1) || !Array.isArray(big) || !big.length) return null;
    const sizer = many ? placeSizer(placesOf(job), wide, tall) : null;
    if (sizer && sizer.broken) return null;
    const deepest = sizes - 1;
    let ask;
    if (many) {
      ask = (u, v) => sizer.asked(u, v, deepest);
    } else {
      const px = point[0] * wide;
      const py = point[1] * tall;
      const reach = point[2] * wide;
      ask = (u, v) => Math.min(deepest, Math.floor((Math.hypot(u - px, v - py) * deepest) / reach + 1e-9));
    }
    const cap = big.map(() => deepest);
    // The big tile each dot is on stays the biggest: in a gap the nearest,
    // the lower one on a tie, then the left.
    (many ? sizer.dots() : [[point[0] * wide, point[1] * tall]]).forEach(([px, py]) => {
      let best = null;
      big.forEach((tile, k) => {
        const key = [Math.round(farFromOutline(tile.outline, px, py) * 1e9) / 1e9, tile.row, tile.column];
        const before = best && (key[0] - best[0][0] || key[1] - best[0][1] || key[2] - best[0][2]) >= 0;
        if (!best || !before) best = [key, k];
      });
      if (best) cap[best[1]] = 0;
    });
    // So does every big tile whose middle is inside a place.
    if (many) big.forEach((tile, k) => { if (sizer.inside(tile.middle[0], tile.middle[1])) cap[k] = 0; });
    const steps = big.map((tile, k) => Math.min(ask(tile.middle[0], tile.middle[1]), cap[k]));
    // No big tile beside one two or more steps smaller: the coarser goes a
    // step smaller while it may; when none may, the finer goes back a step
    // and stays there.
    for (let turn = 0; turn < 100000; turn += 1) {
      const pairs = [];
      big.forEach((tile, a) => tile.around.forEach((b) => {
        if (a < b && Math.abs(steps[a] - steps[b]) >= 2) pairs.push(steps[a] < steps[b] ? [a, b] : [b, a]);
      }));
      if (!pairs.length) return steps;
      const coarse = new Set(pairs.filter(([a]) => cap[a] > steps[a]).map(([a]) => a));
      if (coarse.size) {
        coarse.forEach((a) => { steps[a] += 1; });
        continue;
      }
      new Set(pairs.map(([, b]) => b)).forEach((b) => {
        steps[b] -= 1;
        cap[b] = Math.min(cap[b], steps[b]);
      });
    }
    return null;
  }

  // Level bricks in steps, worked out on the page while the point or the
  // ring moves: the page's copy of clayline.graded_tiles.brick_depths, its
  // balance and brick_leaves (docs/plan-shaped-tiles.md, section 9.2),
  // pinned to them by a test. Worked on a raster: a column is half a brick
  // at the smallest size, a row one course there. Gives each brick as
  // { level, course, start, end } on the raster, with the raster's size in
  // the wall's fired mm, or null when there is nothing to work out.
  function brickLeaves(job, wall, sizes) {
    const [wide, tall] = wall;
    // Any number of places of any kind (requested 2026-12-08), or one dot.
    const many = manyPlaces(job);
    const point = many ? null : oneDot(job);
    if (!(many || (point && point[2] > 0)) || !(sizes >= 1) || !(job.columns >= 1 && job.rows >= 1)) return null;
    const sizer = many ? placeSizer(placesOf(job), wide, tall) : null;
    if (sizer && sizer.broken) return null;
    const gap = Math.max(0, Number(job.joint_mm) || 0);
    const pitchU = (wide + gap) / job.columns;
    const pitchV = (tall + gap) / job.rows;
    const deepest = sizes - 1;
    const rows = job.rows * 2 ** deepest;
    const columns = job.columns * 2 ** (deepest + 1);
    if (rows * columns > 4000000) return null;
    const across = pitchU / 2 ** (deepest + 1);
    const up = pitchV / 2 ** deepest;
    // The step asked at a brick's middle: the smallest any place asks.
    let ask;
    if (many) {
      ask = (u, v) => sizer.asked(u, v, deepest);
    } else {
      const px = point[0] * wide;
      const py = point[1] * tall;
      const reach = point[2] * wide;
      ask = (u, v) => Math.min(deepest, Math.floor((Math.hypot(u - px, v - py) * deepest) / reach + 1e-9));
    }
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
    // The brick a dot is on never splits: in a gap the nearest, the lower
    // one on a tie, then the left. Nor does a brick whose middle is inside a place.
    const whole = bricksAt(0);
    const [, wholeHigh] = course(0);
    (many ? sizer.dots() : [[point[0] * wide, point[1] * tall]]).forEach(([px, py]) => {
      let best = null;
      whole.forEach((leaf) => {
        const left = leaf.start * across;
        const right = leaf.end * across - gap;
        const bottom = leaf.course * wholeHigh * up;
        const top = (leaf.course + 1) * wholeHigh * up - gap;
        const far = Math.hypot(Math.max(left - px, 0, px - right), Math.max(bottom - py, 0, py - top));
        if (best === null || far < best[0] - 1e-9) best = [far, leaf];
      });
      put(cap, best[1], 0, false);
    });
    if (many) {
      whole.forEach((leaf) => {
        const middleU = ((leaf.start + leaf.end) * across) / 2 - gap / 2;
        const middleV = ((2 * leaf.course + 1) * wholeHigh * up) / 2 - gap / 2;
        if (sizer.inside(middleU, middleV)) put(cap, leaf, 0, false);
      });
    }
    for (let level = 0; level < deepest; level += 1) {
      const [, high] = course(level);
      bricksAt(level).forEach((leaf) => {
        let least = Infinity;
        for (let x = leaf.start; x < leaf.end; x += 1) least = Math.min(least, cap[leaf.course * high * columns + x]);
        if (least <= level) return;
        const middleU = ((leaf.start + leaf.end) * across) / 2 - gap / 2;
        const middleV = ((2 * leaf.course + 1) * high * up) / 2 - gap / 2;
        if (ask(middleU, middleV) > level) put(depth, leaf, level + 1, false);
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
  // than the biggest. A hexagon, triangle or diamond wall's places are eased
  // for the cells of the grid its plan was laid on (smoothGrid).
  function smoothField(job, wall, grid = null) {
    const [wide, tall] = wall;
    // Any number of places of any kind (requested 2026-12-08), or one dot.
    const many = manyPlaces(job);
    const point = many ? null : oneDot(job);
    if (!(many || (point && point[2] > 0)) || !(job.columns >= 1 && job.rows >= 1)) return null;
    const gap = Math.max(0, Number(job.joint_mm) || 0);
    const pitchU = (wide + gap) / job.columns;
    const pitchV = (tall + gap) / job.rows;
    const smallest = job.smallest_mm === null || job.smallest_mm === undefined
      ? (pitchU - gap) * smallestShare(job)
      : job.smallest_mm;
    if (!(smallest > 0) || smallest > pitchU - gap + 1e-9) return null;
    const big = pitchU / (smallest + gap);
    if (many) return placesPush(job, wall, big, pitchU, pitchV, grid);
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

  // The push of a wall of places (requested 2026-12-08): the page's copy of
  // clayline.smooth_tiles._places_field. Places that touch are one, pushed as
  // their part on the wall made round-out, shrunk by M about its middle onto
  // the grid of the smallest tiles, with the longest Reach of theirs; each
  // middle there is found so it lands on its middle on the wall. The grid is
  // centred on the first place's middle.
  function placesPush(job, wall, big, pitchU, pitchV, grid) {
    const [wide, tall] = wall;
    const worked = joinedPlaces(placesOf(job), wide, tall);
    if (worked.sizer.broken || !worked.places.length) return null;
    const targets = worked.places.map((place) => place.middle);
    // Each place shrunk onto the grid about its middle by how much it grows,
    // and its reach there, as one place alone is by M.
    const pushes = (grows) => {
      const shapes = worked.places.map((place) => ({
        corners: place.hull.map(([x, y]) => [(x - place.middle[0]) / grows, (y - place.middle[1]) / grows]),
        reach: (2 * place.reach) / (grows + 1),
      }));
      const centres = landPlaces(shapes, grows, targets);
      return centres && shapes.map((shape, k) => ({ ...shape, cx: centres[k][0], cy: centres[k][1] }));
    };
    let places = pushes(big);
    if (!places) return null;
    let grows = big;
    // Several places that push the same tiles are eased so that no tile is
    // bigger than the tile asked (ruled 2026-12-09).
    if (places.length >= 2) {
      const tiles = smallestTiles(job, pitchU / big, pitchV / big, grid);
      ({ grows, places } = easedPush(big, places, pushes, targets, wall, tiles));
    }
    return {
      px: places[0].cx,
      py: places[0].cy,
      big,
      reach: Math.max(...places.map((place) => place.reach)),
      pitchU: pitchU / big,
      pitchV: pitchV / big,
      places,
      grows,
    };
  }

  function smoothWarp(field, u, v) {
    if (field.places) {
      // Their pushes add: each is the slope of a bowl, so the grid never
      // folds; each grows the tiles on it field.grows times.
      let x = 0;
      let y = 0;
      field.places.forEach((place) => {
        const [px, py] = shovePlace(place, field.grows ?? field.big, u - place.cx, v - place.cy);
        x += px;
        y += py;
      });
      return [u + x, v + y];
    }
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
  function liveTiles(job, wall, sizes, grid) {
    const [wide, tall] = wall;
    const gap = Math.max(0, Number(job.joint_mm) || 0);
    if (inSteps(job) && cutToFit(job)) {
      // The big tiles that stay whole, and in a lighter tone those laid
      // smaller, each step a region; the real pieces come with the plan.
      const big = grid && Array.isArray(grid.tiles) ? grid.tiles : null;
      const steps = shapeSteps(job, wall, sizes, big);
      if (!steps) return null;
      const levels = new Set(steps);
      const kept = steps.filter((step) => step === 0).length;
      const split = steps.length - kept;
      const words = split
        ? `${count(levels.size, "size")} · ${count(kept, "whole tile")}, ${split.toLocaleString("en-US")} laid smaller`
        : `${count(kept, "whole tile")}`;
      return {
        words,
        over: false,
        tiles: big.filter((_, k) => steps[k] === 0).map((tile) => tile.outline),
        cut: big.filter((_, k) => steps[k] > 0).map((tile) => tile.outline),
        steps,
      };
    }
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
    const field = smoothField(job, wall, grid);
    if (!field) return null;
    if (job.shape === "brick") {
      // Leaning bricks lean every joint of a course by their lean (requested
      // 2026-12-08), as clayline.smooth_tiles._Grid lays them.
      const lean = leaning(job) ? Math.tan((leanOf(job) * Math.PI) / 180) : 0;
      return liveSmoothBricks(field, wall, gap, lean);
    }
    if (LATTICE_SHAPES.includes(job.shape)) return grid ? liveSmoothLattice(field, grid, wall, gap) : null;
    const first = (from, pitch) => Math.floor((0 - from) / pitch - 0.5) - 1;
    const last = (from, pitch, far) => Math.ceil((far - from) / pitch + 0.5) + 1;
    let [i0, i1] = [first(field.px, field.pitchU), last(field.px, field.pitchU, wide)];
    let [j0, j1] = [first(field.py, field.pitchV), last(field.py, field.pitchV, tall)];
    let corners = [];
    // Pushed by places on every side, the grid laid over the wall may not
    // reach its edges: it is laid wider until it does (requested 2026-12-08).
    for (let widen = 0; widen < 40; widen += 1) {
      if ((i1 - i0 + 1) * (j1 - j0 + 1) > 4 * MOST_TILES) {
        return { words: `More than ${count(MOST_TILES, "tile")}`, over: true, tiles: [] };
      }
      corners = [];
      for (let j = j0; j <= j1 + 1; j += 1) {
        const row = [];
        for (let i = i0; i <= i1 + 1; i += 1) {
          row.push(smoothWarp(field, field.px + (i - 0.5) * field.pitchU, field.py + (j - 0.5) * field.pitchV));
        }
        corners.push(row);
      }
      if (!field.places || gridCovers(corners, wide, tall)) break;
      i0 -= 2;
      i1 += 2;
      j0 -= 2;
      j1 += 2;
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

  // Level bricks changing size smoothly, worked out on the page while the
  // point or the ring moves (requested 2026-12-08): the page's copy of
  // clayline.smooth_tiles._Grid with bricks, pinned to it by a test. The grid
  // is of half bricks, a cell's side through the point; on the point's
  // course and every other one from it a brick's left cell is odd, on the
  // courses between even. Each brick is its two pushed cells cut to the
  // wall, before the planner builds any as halves or joins part bricks.
  function liveSmoothBricks(field, wall, gap, lean = 0) {
    const [wide, tall] = wall;
    const across = field.pitchU / 2;
    // A leaning grid reaches along by its lean as far as the wall is tall.
    const slant = lean ? Math.ceil((Math.abs(lean) * (tall + field.pitchV)) / across) + 1 : 0;
    const i0 = Math.floor((0 - field.px) / across) - 1 - slant;
    const i1 = Math.ceil((wide - field.px) / across) + 1 + slant;
    const j0 = Math.floor((0 - field.py) / field.pitchV - 0.5) - 1;
    const j1 = Math.ceil((tall - field.py) / field.pitchV + 0.5) + 1;
    if ((i1 - i0 + 1) * (j1 - j0 + 1) > 8 * MOST_TILES) {
      return { words: `More than ${count(MOST_TILES, "tile")}`, over: true, tiles: [] };
    }
    const corner = (i, j) => {
      const v = field.py + (j - 0.5) * field.pitchV;
      return smoothWarp(field, field.px + i * across + (v - field.py) * lean, v);
    };
    const odd = (n) => ((n % 2) + 2) % 2;
    const tiles = [];
    let biggest = -Infinity;
    let smallest = Infinity;
    for (let j = j0; j <= j1; j += 1) {
      const first = odd(i0 - odd(j + 1)) === 0 ? i0 : i0 - 1;
      for (let i = first; i <= i1; i += 2) {
        const outline = [corner(i, j), corner(i + 1, j), corner(i + 2, j), corner(i + 2, j + 1),
          corner(i + 1, j + 1), corner(i, j + 1)];
        const kept = onWall(outline, wide, tall);
        if (kept.length < 3 || areaOf(kept) < 1e-6) continue;
        tiles.push(kept);
        if (areaOf(kept) < areaOf(outline) - 1e-6) continue;
        // A whole brick's size: its length along the course and its height,
        // each averaged over its two sides, then the two averaged, less the gap.
        const [a, , b, c, , d] = outline;
        const long = (Math.hypot(b[0] - a[0], b[1] - a[1]) + Math.hypot(c[0] - d[0], c[1] - d[1])) / 2;
        const high = (Math.hypot(d[0] - a[0], d[1] - a[1]) + Math.hypot(c[0] - b[0], c[1] - b[1])) / 2;
        const mean = (long + high) / 2 - gap;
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

  // Hexagons, triangles and diamonds changing size smoothly, worked out on the
  // page while the point or the reach moves (requested 2026-12-08). The grid
  // of the shape's own cells at the smallest size comes with the plan (the
  // facts' smooth_grid, clayline.smooth_tiles.lattice), laid about the point:
  // only the push moves it, so the page lays it from the point and pushes
  // each corner with its copy of the warp, each cell cut to the wall, before
  // part tiles at the wall's edges are joined. Pinned to the planner's
  // clayline.smooth_tiles._Grid by a test.
  function liveSmoothLattice(field, grid, wall, gap) {
    const [wide, tall] = wall;
    const { across, up, shifted, corners } = grid;
    const all = corners[0].concat(corners[1]);
    const reachU = Math.max(...all.map(([u]) => Math.abs(u)));
    const reachV = Math.max(...all.map(([, v]) => Math.abs(v)));
    const j0 = Math.floor((0 - field.py - reachV) / up) - 1;
    const j1 = Math.ceil((tall - field.py + reachV) / up) + 1;
    const i0 = Math.floor((0 - field.px - reachU) / across) - 2;
    const i1 = Math.ceil((wide - field.px + reachU) / across) + 2;
    if ((i1 - i0 + 1) * (j1 - j0 + 1) > 8 * MOST_TILES) {
      return { words: `More than ${count(MOST_TILES, "tile")}`, over: true, tiles: [] };
    }
    const odd = (n) => ((n % 2) + 2) % 2;
    const tiles = [];
    let biggest = -Infinity;
    let smallest = Infinity;
    for (let j = j0; j <= j1; j += 1) {
      for (let i = i0; i <= i1; i += 1) {
        const middleU = field.px + (i + (shifted && odd(j) ? 0.5 : 0)) * across;
        const middleV = field.py + j * up;
        const at = corners[odd(i + j)].map(([u, v]) => [u + middleU, v + middleV]);
        const us = at.map(([u]) => u);
        const vs = at.map(([, v]) => v);
        if (Math.max(...us) < 0 || Math.min(...us) > wide || Math.max(...vs) < 0 || Math.min(...vs) > tall) continue;
        const pushed = at.map(([u, v]) => smoothWarp(field, u, v));
        const kept = onWall(pushed, wide, tall);
        if (kept.length < 3 || areaOf(kept) < 1e-6) continue;
        tiles.push(kept);
        if (areaOf(kept) < areaOf(pushed) - 1e-6) continue;
        // A whole tile's size: how wide and how tall it is on the wall,
        // averaged, less the gap.
        const xs = pushed.map(([u]) => u);
        const ys = pushed.map(([, v]) => v);
        const mean = (Math.max(...xs) - Math.min(...xs) + Math.max(...ys) - Math.min(...ys)) / 2 - gap;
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
    if (!plan || !Array.isArray(plan.sag) || !tile || tile.left) return null;
    return plan.sag.find((each) => each.row === tile.row && each.column === tile.column) || null;
  }

  // A tile's name on the wall, from its row and column.
  const tileName = (plan, tile) => (plan.names[tile.row] ? plan.names[tile.row][tile.column] || "" : "");

  // A shaped wall's tile, as the plan lists it, or null on a wall of rectangles.
  function shapedTile(plan, tile) {
    if (!plan || !plan.tiles || !plan.tiles.length || !tile) return null;
    return plan.tiles.find((each) => each.row === tile.row && each.column === tile.column) || null;
  }

  // A tile picked on the wall as the plan lists it: one of its tiles, or one
  // left out (requested 2026-12-08), found by its name.
  function ownTile(plan, tile) {
    if (!tile) return null;
    if (tile.left) return gapTilesOf(plan).find((each) => each.name === tile.name) || null;
    return shapedTile(plan, tile);
  }

  // A point inside a tile on the wall, fired from its bottom left: inside
  // its outline, or the middle of a tile of a grid of rectangles.
  function tileMiddle(plan, tile) {
    if (!plan || !plan.ok || !plan.facts || !tile || tile.left) return null;
    const own = shapedTile(plan, tile);
    if (own) return insidePoint(own.outline_mm);
    if (plan.tiles && plan.tiles.length) return null;
    const { across, up, tileWide, tileTall } = layout(plan);
    return [tile.column * across + tileWide / 2, tile.row * up + tileTall / 2];
  }

  // A point inside a tile's outline, even one that dents in: the middle of
  // the widest run across it at its middle height, or a little off it.
  function insidePoint(outline) {
    if (!Array.isArray(outline) || outline.length < 3) return null;
    const heights = outline.map(([, y]) => y);
    const low = Math.min(...heights);
    const high = Math.max(...heights);
    for (const share of [0.5, 0.37, 0.63, 0.25, 0.75]) {
      const y = low + (high - low) * share;
      const crossings = [];
      outline.forEach(([x1, y1], index) => {
        const [x2, y2] = outline[(index + 1) % outline.length];
        if ((y1 > y) !== (y2 > y)) crossings.push(x1 + ((y - y1) * (x2 - x1)) / (y2 - y1));
      });
      crossings.sort((one, other) => one - other);
      let best = null;
      for (let index = 0; index + 1 < crossings.length; index += 2) {
        const wide = crossings[index + 1] - crossings[index];
        if (!best || wide > best.wide) best = { wide, x: (crossings[index] + crossings[index + 1]) / 2 };
      }
      if (best && best.wide > 0) return [best.x, y];
    }
    return null;
  }

  // One tile's outline as a path in the drawing, which runs down from the top.
  const outlinePath = (tile, tall) => tile.outline_mm
    .map(([x, y], index) => `${index ? "L" : "M"}${at(x)} ${at(tall - y)}`).join("") + "Z";

  // While Alternate is on (requested 2026-12-08), faint lines on each tile
  // the way its coil lines run, from the edge it stands on, kept inside the
  // tiles, so the texture can be seen before printing. Every few layers, so
  // the lines stay apart on a large wall.
  function coilLines(plan, wide, tall, outlines) {
    if (!plan.facts || !plan.facts.alternate) return [];
    const shrink = 1 - (Number(plan.facts.shrinkage_percent) || 0) / 100;
    const layer = Number(plan.facts.layer_mm) * shrink;
    if (!(layer > 0)) return [];
    const step = layer * Math.max(1, Math.ceil(Math.max(wide, tall) / 160 / layer));
    let lines = "";
    plan.tiles.forEach((tile) => {
      const { x_mm: x, y_mm: y, w_mm: w, h_mm: h, edge } = tile;
      if (edge === "left" || edge === "right") {
        for (let along = step; along < w - 1e-6; along += step) {
          const across = edge === "left" ? x + along : x + w - along;
          lines += `M${at(across)} ${at(tall - y)}V${at(tall - y - h)}`;
        }
      } else {
        for (let along = step; along < h - 1e-6; along += step) {
          const up = edge === "bottom" ? y + along : y + h - along;
          lines += `M${at(x)} ${at(tall - up)}H${at(x + w)}`;
        }
      }
    });
    if (!lines) return [];
    const clip = shape("clipPath", { id: "tessCoilClip" });
    clip.append(shape("path", { d: outlines }));
    return [clip, shape("path", { class: "tess-coil-lines", d: lines, "clip-path": "url(#tessCoilClip)" })];
  }

  // The holes the openings make in the wall, as the tile maker cut them,
  // and the outline of each tile left out, dashed (requested 2026-12-08).
  function openingsOver(plan, tall) {
    const marks = [];
    const holes = Array.isArray(plan.holes) ? plan.holes : [];
    const cut = holes.filter((hole) => Array.isArray(hole.points_mm) && hole.points_mm.length >= 3)
      .map((hole) => hole.points_mm.map(([x, y], index) => `${index ? "L" : "M"}${at(x)} ${at(tall - y)}`).join("") + "Z")
      .join("");
    if (cut) marks.push(shape("path", { class: "tess-opening", d: cut }));
    const gaps = gapTilesOf(plan).map((tile) => outlinePath(tile, tall)).join("");
    if (gaps) marks.push(shape("path", { class: "tess-tile-gap", d: gaps }));
    return marks;
  }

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
    drawing.append(...outlineOver(plan, wide, tall), ...coilLines(plan, wide, tall, outlines));
    // Pieces cut to fit where the sizes meet, in a lighter tone (requested 2026-12-08).
    const cut = plan.tiles.filter((tile) => tile.cut).map((tile) => outlinePath(tile, tall)).join("");
    if (cut) drawing.append(shape("path", { class: "tess-tile-cut", d: cut }));
    drawing.append(shape("path", { class: "tess-gap-lines", d: outlines }));
    // The openings, and each tile left out dashed and still picked
    // (requested 2026-12-08).
    drawing.append(...openingsOver(plan, tall));
    const support = backingTiles(plan).map((tile) => outlinePath(tile, tall)).join("");
    if (support) drawing.append(shape("path", { class: "tess-tile-support", d: support }));
    const sagging = plan.sag.map((tile) => shapedTile(plan, tile)).filter(Boolean)
      .map((tile) => outlinePath(tile, tall)).join("");
    if (sagging) drawing.append(shape("path", { class: "tess-tile-sag", d: sagging }));
    drawing.append(hoverMark, chosenMark);
    if (plan.tiles.length <= MOST_NAMED_TILES) {
      const letters = plan.tiles.reduce((most, tile) => Math.max(most, nameOn(plan, tile.name).length), 1);
      const [tileWide, tileTall] = plan.facts.tile_fired;
      const most = Math.min(tileTall * 0.26, (tileWide * 0.82) / (letters * 0.62), wide / 45, tall / 24);
      // Tiles in steps or changing size smoothly are of many sizes, and so
      // are the pieces an outline cuts: each name fits its own tile.
      const graded = plannedPointed(plan.facts) || Boolean(plan.outline) || Boolean(plan.holes && plan.holes.length);
      [...plan.tiles, ...gapTilesOf(plan)].forEach((tile) => {
        const own = nameOn(plan, tile.name).length;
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
        words.textContent = nameOn(plan, tile.name);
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
        (most, names) => names.reduce((longest, name) => Math.max(longest, nameOn(plan, name).length), most),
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
        words.textContent = nameOn(plan, name);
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
      const own = ownTile(plan, tile);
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
    if (S.plan.tiles && S.plan.tiles.length) return shapedTileAt(S.plan.tiles, right, above, gapTilesOf(S.plan));
    const column = Math.floor((right + gap / 2) / across);
    const row = Math.floor((above + gap / 2) / up);
    if (!Number.isInteger(column) || !Number.isInteger(row)) return null;
    return { row: clamp(row, 0, rows - 1), column: clamp(column, 0, columns - 1) };
  }

  // The brick under a point of the wall: the one whose outline holds it, or
  // in a joint the one whose middle is nearest.
  function shapedTileAt(tiles, x, y, gaps = []) {
    const inside = (outline) => {
      let holds = false;
      outline.forEach(([x1, y1], index) => {
        const [x2, y2] = outline[(index + 1) % outline.length];
        if ((y1 > y) !== (y2 > y) && x < ((x2 - x1) * (y - y1)) / (y2 - y1) + x1) holds = !holds;
      });
      return holds;
    };
    // A tile left out is picked as a tile is (requested 2026-12-08).
    const left = gaps.find((tile) => inside(tile.outline_mm));
    if (left) return { row: left.row, column: left.column, name: left.name, left: true };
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
    if (S.placeChosen !== null) {
      choosePlace(null);
      drawGrowPoint();
    }
    if (!S.tileBusy) S.tileNote = "";
    render();
  }

  // Each tile left out by its point, so a point that falls in another tile
  // once the sizes change is told (requested 2026-12-08): the tile it was,
  // and the tile left out there now.
  const gapNames = new Map();
  function gapsMoved(plan) {
    const asked = plan.request && plan.request.job && Array.isArray(plan.request.job.gaps) ? plan.request.job.gaps : [];
    const moves = [];
    gapTilesOf(plan).forEach((tile) => {
      const point = asked[tile.gap];
      if (!point) return;
      const key = JSON.stringify(point);
      const before = gapNames.get(key);
      if (before && before !== tile.name) moves.push({ from: before, tile });
      gapNames.set(key, tile.name);
    });
    return moves;
  }

  // A tile left out, picked by its name (requested 2026-12-08).
  function pickLeftOut(name) {
    if (!gapTilesOf(S.plan).some((tile) => tile.name === name)) return;
    const own = gapTilesOf(S.plan).find((tile) => tile.name === name);
    S.selected = { row: own.row, column: own.column, name, left: true };
    if (S.placeChosen !== null) {
      choosePlace(null);
      drawGrowPoint();
    }
    if (!S.tileBusy) S.tileNote = "";
    render();
  }

  // Leave the picked tile out, or put a tile left out back, each one step
  // of the Wall view's Undo (requested 2026-12-08). A tile left out is kept
  // as a point inside it, in shares of the wall's width and height, so its
  // place stays when the wall is retyped; it keeps its name.
  function leaveTileOut() {
    const plan = S.plan;
    const tile = S.selected;
    if (!plan || !plan.ok || !tile || tile.left) return;
    const [wide, tall] = plan.facts.wall_fired;
    const inside = tileMiddle(plan, tile);
    if (!inside || !(wide > 0 && tall > 0)) return;
    const before = gapsNow();
    S.job.gaps = [...gapsOf().map(([x, y]) => [x, y]), [inside[0] / wide, inside[1] / tall]];
    S.selected = { row: tile.row, column: tile.column, name: tile.name, left: true };
    S.gapsGone = "";
    gapsChanged(before);
    changed(true);
  }
  function putTileBack() {
    const tile = S.selected;
    const own = tile && tile.left ? ownTile(S.plan, tile) : null;
    if (!own || !Number.isInteger(own.gap)) return;
    const before = gapsNow();
    // Every point the tile holds: two tiles left out side by side are one
    // tile on a wall of half as many columns.
    const held = Array.isArray(own.held) && own.held.length ? own.held : [own.gap];
    const kept = gapsOf().filter((_, index) => !held.includes(index)).map(([x, y]) => [x, y]);
    S.job.gaps = kept.length ? kept : null;
    // Found by its name when the wall comes back.
    S.selected = { row: tile.row, column: tile.column, name: tile.name, back: true };
    S.gapsGone = "";
    gapsChanged(before);
    changed(true);
  }
  const leaveOrPutBack = () => (S.selected && S.selected.left ? putTileBack() : leaveTileOut());

  function hoverOver(tile) {
    const was = S.hover;
    if ((was && tile && was.row === tile.row && was.column === tile.column && Boolean(was.left) === Boolean(tile.left))
      || (!was && !tile)) return;
    S.hover = tile;
    markTiles();
  }

  // With the wall focused the arrow keys move the choice. Up is up the wall,
  // and the first press picks the bottom left tile.
  function stepChoice(event) {
    const steps = { ArrowLeft: [0, -1], ArrowRight: [0, 1], ArrowUp: [1, 0], ArrowDown: [-1, 0] };
    const step = steps[event.key];
    if (!step || view() !== "wall") return;
    // A chosen place takes the arrow keys (the shape tools).
    if (wallTools && wallTools.taken(event)) return;
    if (S.placeChosen !== null && placesOf(S.job)[S.placeChosen] && pointed(S.job)) return;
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

  async function tileFile(plan, tile, fileType, signal) {
    const response = await send("/tile", {
      ...wallOnly(plan.request),
      row: tile.row,
      column: tile.column,
      file_type: fileType,
    }, signal);
    if (!response.ok) throw await refusalOf(response);
    const blob = await response.blob();
    return {
      blob,
      name: namedBy(response) || `${plan.stem}-${tile.name}.${fileType}`,
      lay: handedBy(response),
    };
  }

  // On a wall whose every Weave and Image is laid across it, the server
  // sends with a tile what Mesh Mode is handed with it (requested
  // 2026-12-09): the wall's two steps and where the tile lies on them. Null
  // for any other wall, whose plan hands it over.
  function handedBy(response) {
    let sent = null;
    try {
      sent = JSON.parse(response.headers.get("X-Clayline-Wall-Lay") || "null");
    } catch {
      sent = null;
    }
    return sent && typeof sent === "object" && !Array.isArray(sent)
      && ["across", "shift", "up"].every((key) => Number.isFinite(sent[key])) ? sent : null;
  }

  const tileReady = () => view() === "wall" && Boolean(S.selected) && !S.selected.left && !S.working && !S.tileBusy;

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
  // The editor may deepen a tile beyond its original face allowance.
  // Ask the same builder used by Save all tiles for the updated source.
  // This is a dry run until the tile is handed back to its original wall.
  function tileSource(tile) {
    const ground = wallHistory.ground;
    const { name, row, column } = tile;
    const linked = () => ground === wallHistory.ground;
    const prepare = (base, now, lays) => {
      if (!linked() || !S.relief || !S.patternOn) return null;
      const request = surfaceRequest();
      const own = ownChanges(base, now, lays);
      request.job.tile_settings = own ? { [name]: own } : null;
      request.pattern = base;
      if (inSmooth(request.job) && !request.job.vase) setSmoothSkips(request.job, base);
      return {
        key: JSON.stringify(request),
        draw: (signal) => tileFile({ request }, { name, row, column }, "obj", signal),
      };
    };
    return { linked, prepare, key: null };
  }

  function openTile() {
    withTile("obj", ({ blob, name, lay }, plan, tile) => {
      const file = new File([blob], name, { type: "application/octet-stream" });
      const mesh = window.claylineWeaveMode;
      // Where the tile lies on the wall's steps and each Weave's and Image's
      // choice for it, from the plan, or on a wall laid all across it from
      // what came with the tile (requested 2026-12-08 and 2026-12-09).
      const handed = tileHandOver(plan, tile.name, lay);
      const opened = Boolean(mesh) && mesh.openWallTile(file, {
        name: tile.name,
        ...(window.claylineWallStudio ? { source: tileSource(tile) } : {}),
        coilMm: plan.request.job.coil_mm,
        layerMm: plan.request.job.layer_mm,
        // A wall with Weaves and Images keeps them on when its tile is opened.
        patterned: Boolean(plan.pattern || (window.claylineWallStudio && S.pattern)),
        // A one-line tile is one open line a layer: Mesh Mode turns off for
        // it what needs a closed loop, as its print files do (requested 2026-12-07).
        oneLine: Boolean(plan.facts && plan.facts.design === "line"),
        // The wall's own Inside, Supports and Vase mode, as its print files
        // have them (requested 2026-12-08).
        inside: insideOfTile(plan.request.job),
        // Pressed to Stands out at most, its Weaves and Images print pressed
        // as the wall's own print files do (requested 2026-12-08).
        pressed: plan.pressed ? plan.pressed.share : 1,
        // The wall's two steps, where the tile lies on them and each Weave's
        // and Image's choice for it, so Mesh Mode shows each choice and lays
        // them as the print files do (requested 2026-12-08 and 2026-12-09).
        // A smooth wall can hand over the layer count without repeat steps.
        ...(handed ? { lay: handed } : {}),
        // The tile's own settings, which Mesh Mode shows and hands back
        // with whatever is changed there (requested 2026-12-09). A tile with
        // none is handed over as before.
        ...(ownOf(tile.name) ? { own: copied(ownOf(tile.name)) } : {}),
      });
      return opened ? "" : NOT_OPENED;
    });
  }

  // A file handed to the save panel, as a link would download it.
  function download(blob, name) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
  }

  function saveTile() {
    withTile(S.fileType, ({ blob, name }) => {
      download(blob, name);
      return "";
    });
  }

  const saveReady = () => view() === "wall" && !S.working && !S.saving
    && !(window.claylineWallStudio && supportConflict());

  function saveAll() {
    if (!saveReady() || patternMoved()) return false;
    startSave();
    return true;
  }

  // The tiles are written by the server while the page asks how far it has got.
  async function startSave() {
    const plan = S.plan;
    // The wall file goes in the folder too (requested 2026-12-08), kept as
    // the wall stands now and sent once the folder is made.
    let kept = null;
    try {
      kept = wallNow();
    } catch {
      kept = null;
    }
    // The save keeps the clay settings: it counts every tile's clay and
    // printing time for the sheet, with Print files on or off (requested
    // 2026-12-08).
    const asked = {
      ...plan.request,
      file_type: S.fileType,
      folder: String($("#tessFolder").value || ""),
    };
    if (kept) asked.wall_file = true;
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
      // Laid the same on every tile, the files its tiles share, or null.
      shared: layNow() ? sharedFiles(plan) : null,
    };
    S.saving = saving;
    S.note = null;
    // Only the newest save's print files give the exact figures.
    S.exact = null;
    S.fromFiles = null;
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
    if (kept) sendWallFile(saving, kept);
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
      // Tiles that share a print file count it once each (requested
      // 2026-12-08): how many files there are, when fewer than the tiles.
      const groups = Array.isArray(status.groups) ? status.groups.length : null;
      S.exact = { asked: saving.asked, clay, folder: saving.folder, files: groups };
    }
    // Each tile that got its print file has that file's own figures, by its
    // name, for its card (requested 2026-12-08).
    const perTile = status.state === "finished" && clay && clay.per_tile && typeof clay.per_tile === "object"
      ? clay.per_tile
      : null;
    if (perTile) S.fromFiles = { asked: saving.asked, perTile };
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
      // Tiles that are the same share one print file (requested 2026-12-08).
      const groups = Array.isArray(status.groups) ? status.groups : [];
      const sharing = groups.some((group) => group && Number.isInteger(group.count) && group.count > 1);
      const share = sharing ? ` ${saving.printFiles ? LAY_SHARED : LAY_SHARED_PLAIN}` : "";
      return {
        words: `Saved ${tiles}${files.beside} into ${saving.folder}.${share}${files.after}${map}`,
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

  // ---------------------------------------------------------- the wall file
  // A wall kept in a file (requested 2026-12-08, docs/plan-size-fields-and-
  // outline-shapes.md, 13.1). A wall is weeks of printing and firing, and a
  // cracked tile can't be made again, so Save project keeps the relief, the
  // wall's settings, its own Inside, the test bar's figures and Mesh Mode's
  // whole snapshot in one Clayline project, and Open project gives back the
  // same wall: the same plan, tiles and print files.
  const WALL_SETTINGS_SCHEMA = "clayline.wall-settings.v1";
  const WALL_SETTINGS_KEYS = [
    "schema", "relief", "blank", "job", "outline_for", "inside", "pattern_on", "file_type",
    "print_files", "test_bar", "weave",
  ];
  const PROJECT_SUFFIX = ".clayline";
  const LOAD_FIRST = "Load a relief or start a blank one first.";
  const NO_PROJECT_FILE = "Clayline couldn't make a project file from this wall.";
  const NO_WALL_FILE_SAVED = "The wall's project file couldn't go in the folder with its tiles. "
    + "Save project keeps it.";
  const OPENED_WORDS = "Its printer, coil width, layer height, Weaves and Images are Mesh Mode's now too; "
    + "your flow and start are as you had them.";
  // The settings a wall file holds that are plain words, read into a page
  // selector only once they are.
  const PLAIN_WORD = /^[A-Za-z0-9_-]*$/;
  const plainObject = (value) => Boolean(value) && typeof value === "object" && !Array.isArray(value);
  const copyOf = (value) => JSON.parse(JSON.stringify(value));
  // A newer open, or a relief read after one began, takes its place.
  let openTurn = 0;
  // Set while an opened wall lands, so what Mesh Mode says meanwhile is not
  // taken for a change of the potter's.
  let landing = false;

  // The wall's own status line, under Open project and Save project.
  function projectStatus(message) {
    const line = $("#tessProjectStatus");
    if (!line) return false;
    line.textContent = message || "";
    line.hidden = !message;
    return true;
  }

  // In the packaged Mac app a save goes through its panel, which says what
  // was chosen; a plain browser downloads, and the page never claims a save
  // it cannot see.
  const nativeShell = () => Boolean(window.webkit && window.webkit.messageHandlers);

  // A name as a browser's download takes it, and as the potter wrote it.
  function projectStem(value) {
    const leaf = String(value || "").replaceAll("\\", "/").split("/").pop().trim();
    return leaf
      .replace(/\.(clayline|stl|obj|ply|3mf|png|jpe?g|tiff?|webp|bmp|heic|heif)$/i, "")
      .replace(/[^A-Za-z0-9._-]+/g, "-")
      .replace(/^[-._]+|[-._]+$/g, "")
      .slice(0, 80);
  }
  function projectDisplayName(value) {
    const leaf = String(value || "").replaceAll("\\", "/").split("/").pop().trim();
    return leaf.replace(/\.clayline$/i, "").replace(/[\u0000-\u001f\u007f]+/g, " ").trim().slice(0, 80);
  }
  // Named after the relief, as its tiles are.
  function suggestedProjectName() {
    return S.projectName || projectStem(S.file && S.file.name) || projectStem(S.plan && S.plan.stem) || "wall";
  }

  // A wall to keep: a relief that was read, or a blank wall.
  const wallToKeep = () => Boolean(S.relief) && !S.reading && (isBlank() || Boolean(S.file));

  // The test bar's figures as the studio holds them.
  function barFigures() {
    return copyOf({
      planned: S.bar.planned,
      printed: S.bar.printed,
      fired: S.bar.fired,
      set: S.bar.set,
      ways: S.bar.ways,
    });
  }

  // The relief a wall file and a step name: its file and the way it faces,
  // none for a blank wall.
  function reliefFacing() {
    return isBlank() || !S.file
      ? null
      : { name: S.file.name, flip: Boolean(S.relief.flip), turns: Number(S.relief.turns) || 0 };
  }

  // Everything the wall file holds besides its relief.
  function wallSettings() {
    const mesh = window.claylineWeaveMode;
    // The lent panels may hold more than the wall last read from them.
    if (lentFrom.size && readInside()) changed(true);
    // An opened wall keeps the bar it was made with while its shrinkage
    // still stands; otherwise the studio's bar is the one it is made for.
    const bar = S.made && S.job.shrinkage_percent === S.made.shrinkage ? S.made.bar : barFigures();
    const settings = {
      schema: WALL_SETTINGS_SCHEMA,
      relief: reliefFacing(),
      blank: isBlank() ? { height_mm: S.blankHeight } : null,
      job: copyOf(S.job),
      outline_for: S.outlineFor ? [...S.outlineFor] : null,
      inside: S.inside ? copyOf(S.inside) : null,
      pattern_on: S.patternOn,
      file_type: S.fileType,
      print_files: S.printFiles,
      test_bar: copyOf(bar),
      weave: mesh.wallSnapshot(),
    };
    // Keep walls that don't need a fitted Smooth grid readable in older apps.
    if (settings.job.tile_sizes !== "smooth" || !settings.job.smooth_fit) delete settings.job.smooth_fit;
    // A wall that uses a wave setting added after 0.25.4 is the next version
    // (requested 2026-12-10), so an older Clayline refuses it as newer.
    const codec = window.ClaylineProjectFile;
    if (codec && codec.wallSettingsSchemaFor) settings.schema = codec.wallSettingsSchemaFor(settings);
    return settings;
  }

  // The wall as it stands, to keep: its settings and its relief, taken at
  // once, so a save keeps the wall it was started on.
  function wallNow() {
    if (!window.ClaylineProjectFile || !wallToKeep()) throw new Error("no wall to keep");
    return { settings: wallSettings(), file: isBlank() ? null : S.file };
  }

  // The relief's name inside the file. The codec keeps a name without the
  // spaces at its ends and takes none with a backslash, which a Mac file name
  // may hold; the wall's settings keep the name as it was read.
  const keptName = (name) => String(name).trim().replaceAll("\\", "_");

  // That wall as one Clayline project.
  async function wallFile(kept) {
    return window.ClaylineProjectFile.write({
      mode: "tessellations",
      settings: kept.settings,
      sources: kept.file ? [{ name: keptName(kept.file.name), bytes: kept.file }] : [],
      savedWith: window.claylineProjectFiles?.appVersion?.() ?? null,
    });
  }

  // Save project, and Command-S on the wall: the same panel and words as a
  // pot's project, named after the relief.
  function saveProject() {
    if (!wallToKeep()) {
      projectStatus(LOAD_FIRST);
      return false;
    }
    let kept = null;
    try {
      kept = wallNow();
    } catch {
      projectStatus(NO_PROJECT_FILE);
      return false;
    }
    if (window.claylineProjectFiles?.beginSave?.("tessellations", kept.settings.job) === false) return false;
    if (gridFit && !planDeferred && !gridFit.waiting) {
      gridFit.save = kept;
      if (planTimer) {
        window.clearTimeout(planTimer);
        askPlan();
      }
    } else writeProject(kept);
    return true;
  }

  async function writeProject(kept) {
    let blob = null;
    try {
      blob = await wallFile(kept);
    } catch {
      window.claylineProjectFiles?.finishSave?.(false);
      projectStatus(NO_PROJECT_FILE);
      return;
    }
    const downloadName = (projectStem(suggestedProjectName()) || "wall") + PROJECT_SUFFIX;
    if (nativeShell()) {
      projectStatus("Saving project…");
    } else {
      S.projectName = projectDisplayName(downloadName);
      projectStatus("Project file downloaded");
    }
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = downloadName;
    link.click();
    if (!nativeShell()) window.claylineProjectFiles?.finishSave?.(true);
    window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
  }

  // The Mac app's answer to a save. A cancelled panel says nothing.
  function projectSaveResult(payload) {
    if (!plainObject(payload)) return;
    if (payload.ok) {
      const name = projectDisplayName(payload.name);
      if (name) S.projectName = name;
      projectStatus("Project saved · " + (name || suggestedProjectName()) + PROJECT_SUFFIX);
      return;
    }
    projectStatus(payload.reason ? "That project could not be saved: " + payload.reason + "." : "");
  }

  // The codec's own refusals, so the potter reads one of its three sentences.
  function refused(code, detail) {
    const codec = window.ClaylineProjectFile;
    if (codec) return new codec.ProjectFileError(code, detail);
    const error = new Error(detail);
    error.name = "ProjectFileError";
    return error;
  }
  const damaged = (detail) => refused("not-a-project", detail);

  // The wall's own Inside as the file has it, checked against the controls
  // it goes into: only their own names, and plain values.
  function insideFromFile(sent) {
    if (sent === null) return null;
    let now = null;
    try {
      now = window.claylineWeaveMode.insideNow().record;
    } catch {
      now = null;
    }
    if (!now || !plainObject(sent)) throw damaged("the wall's inside can't be read");
    const fits = (part, check) => plainObject(sent[part])
      && Object.entries(sent[part]).every(([key, value]) => Object.hasOwn(now[part], key) && check(value));
    const seam = sent.previousSeam;
    if (!fits("boxes", (value) => typeof value === "string" && value.length <= 64)
      || !fits("radios", (value) => typeof value === "string" && PLAIN_WORD.test(value))
      || !fits("switches", (value) => typeof value === "boolean")
      || !(seam === undefined || seam === null || (typeof seam === "string" && PLAIN_WORD.test(seam)))
      || !(sent.supports === undefined || plainObject(sent.supports))
      || !(sent.held === undefined || plainObject(sent.held))) {
      throw damaged("the wall's inside can't be read");
    }
    return copyOf(sent);
  }

  // The test bar's figures as the file has them. A size is read as it was
  // typed, a slip of the key included: a wall the page kept opens again.
  function barFromFile(sent) {
    const pair = (value, check) => Array.isArray(value) && value.length === 2 && value.every(check);
    const measured = (number) => number === null || Number.isFinite(number);
    const ways = sent && sent.ways;
    if (!plainObject(sent)
      || !pair(sent.planned, (number) => Number.isFinite(number) && number > 0)
      || !pair(sent.printed, measured) || !pair(sent.fired, measured)
      || !(sent.set === null || (Number.isFinite(sent.set) && sent.set >= 0 && sent.set < MOST_SHRINKAGE))
      || !(ways === null || (plainObject(ways) && measured(ways.along ?? null) && measured(ways.up ?? null)))) {
      throw damaged("the test bar's figures can't be read");
    }
    return copyOf(sent);
  }

  // Everything a wall file holds, read and checked before anything changes.
  // Gives the wall to land, or throws the codec's refusal.
  function wallFromFile(project) {
    const mesh = window.claylineWeaveMode;
    const settings = project && project.settings;
    if (!plainObject(settings) || !mesh) throw damaged("the wall's settings are missing");
    Object.keys(settings).forEach((key) => {
      if (!WALL_SETTINGS_KEYS.includes(key)) {
        throw refused("newer-version", "wall setting " + key + " is a newer Clayline's");
      }
    });
    const job = jobFromFile(settings.job, S.start);
    const sources = Array.isArray(project.sources) ? project.sources : [];
    const { relief, blank } = settings;
    let file = null;
    if (plainObject(relief) && blank === null) {
      const source = sources.length === 1 ? sources[0] : null;
      // The relief goes back under the name it was read as (keptName).
      if (!source || typeof relief.name !== "string" || keptName(source.name) !== keptName(relief.name)
        || typeof relief.flip !== "boolean" || ![0, 1, 2, 3].includes(relief.turns)) {
        throw damaged("the relief can't be read");
      }
      file = new File([source.bytes], relief.name, { type: "application/octet-stream" });
    } else if (plainObject(blank) && relief === null) {
      // Any height the box held: one a wall can't be opens with its reason.
      if (sources.length || !Number.isFinite(blank.height_mm)) {
        throw damaged("the blank wall can't be read");
      }
    } else {
      throw damaged("the wall has no relief and is not blank");
    }
    const outlineFor = settings.outline_for;
    if (!(outlineFor === null || (Array.isArray(outlineFor) && outlineFor.length === 2
      && outlineFor.every((number) => Number.isFinite(number) && number > 0)))) {
      throw damaged("the outline's size can't be read");
    }
    if (typeof settings.pattern_on !== "boolean" || typeof settings.print_files !== "boolean"
      || !["obj", "stl"].includes(settings.file_type)) {
      throw damaged("the wall's switches can't be read");
    }
    if (!mesh.validSettings(settings.weave)) throw damaged("Mesh Mode's settings can't be read");
    return {
      job,
      file,
      flip: file ? relief.flip : false,
      turns: file ? relief.turns : 0,
      blankHeight: file ? null : blank.height_mm,
      outlineFor: outlineFor ? [...outlineFor] : null,
      inside: insideFromFile(settings.inside),
      patternOn: settings.pattern_on,
      fileType: settings.file_type,
      printFiles: settings.print_files,
      bar: barFromFile(settings.test_bar),
      weave: settings.weave,
    };
  }

  // The plan the file's wall would be asked for, with the printer it brings:
  // a printer this Clayline doesn't have, or a job it can't make, is refused
  // here, before anything changes. A wall that answers with problems still
  // opens, as it was saved.
  async function checkWall(wall, relief) {
    const held = S.job;
    const heldPattern = S.pattern;
    let job = null;
    S.job = wall.job;
    // Each Weave's and Image's choice and each tile's own settings go with
    // the Weaves and Images the file brings, as they will once it lands
    // (requested 2026-12-09), whatever the wall here holds now.
    S.pattern = wall.patternOn ? JSON.parse(wall.weave.pattern_json) : null;
    try {
      job = sentJob();
    } finally {
      S.job = held;
      S.pattern = heldPattern;
    }
    const brought = window.claylineWeaveMode.printerOf(wall.weave.slice);
    ["coil_mm", "layer_mm"].forEach((key) => {
      brought[key] = Number(Number(brought[key]).toPrecision(12));
    });
    const request = relief
      ? { relief_id: relief.relief_id, job: { ...job, ...brought } }
      : { blank: { height_mm: wall.blankHeight }, job: { ...job, ...brought } };
    if (wall.patternOn) request.pattern = JSON.parse(wall.weave.pattern_json);
    request.print = claySettings();
    request.picture = false;
    try {
      await answerOf(await send("/plan", request));
    } catch (failure) {
      if (failure && failure.code === PROFILE_UNKNOWN) {
        throw refused("newer-version", "the printer is a newer Clayline's");
      }
      throw damaged("the wall can't be planned: " + String(failure && failure.code));
    }
  }

  // Opens a wall file app.js has read (Open project, a drop, the menu,
  // Finder), in this order: everything checked; the relief sent under its own
  // name and read; the file's wall planned once with the printer it brings;
  // only then the wall, Mesh Mode's printer and pattern and the lent panels
  // change together, and the wall is planned. Anything refused leaves every
  // mode as it was and throws one of the codec's three refusals. Gives true
  // once the wall is open, false when a newer open or relief took its place.
  async function openProject(project, name) {
    openTurn += 1;
    const turn = openTurn;
    const readAt = readTurn;
    const wall = wallFromFile(project);
    projectStatus("Opening " + name + "…");
    let relief = null;
    try {
      if (wall.file) {
        try {
          relief = await postRelief(wall.file, wall.flip, wall.turns);
        } catch {
          throw damaged("the relief can't be read");
        }
        if (!(relief && typeof relief.relief_id === "string" && relief.aspect > 0)) {
          throw damaged("the relief can't be read");
        }
      }
      await checkWall(wall, relief);
    } catch (failure) {
      // A newer open, or a relief read meanwhile, took its place: this one's
      // failure says nothing about its file (Clayline keeps only the last
      // two reliefs it read). A newer open's line stands; after a relief
      // read the line no longer says it opens.
      if (turn === openTurn) projectStatus("");
      if (turn !== openTurn || readAt !== readTurn) return false;
      throw failure;
    }
    if (turn !== openTurn || readAt !== readTurn) {
      // A relief read meanwhile took its place: the line no longer says it opens.
      if (turn === openTurn) projectStatus("");
      return false;
    }
    landWall(wall, relief, name);
    return true;
  }

  // The checked wall goes in, all at once.
  function landWall(wall, relief, name) {
    const mesh = window.claylineWeaveMode;
    // A tile held in Mesh Mode's panels with settings of its own gives them
    // back to the wall it came from before this one takes its place, never
    // to the wall the file brings (requested 2026-12-09).
    mesh.giveTileBack?.();
    const before = mesh.wallSnapshot().export;
    wallArrives(wall.file);
    dropPlan();
    dropSurface();
    readTurn += 1;
    if (readAbort) readAbort.abort();
    readAbort = null;
    S.reading = false;
    S.refusal = "";
    S.note = null;
    // A late starting job from the server never takes the wall's place.
    S.touched = true;
    S.job = wall.job;
    S.file = wall.file;
    S.flip = wall.flip;
    S.turns = wall.turns;
    S.relief = relief || {
      blank: true, kind: "blank", name: BLANK_TITLE, filename: "", relief_id: "", flip: false, turns: 0,
    };
    S.blankHeight = wall.blankHeight;
    S.outlineFor = wall.outlineFor;
    S.outlinePicked = null;
    S.outlineNote = "";
    // What was said of another wall's tiles left out goes with it.
    S.gapsGone = "";
    S.gapNote = "";
    S.inside = wall.inside;
    S.patternOn = wall.patternOn;
    S.fileType = wall.fileType;
    S.printFiles = wall.printFiles;
    S.plan = null;
    forgetSurface();
    S.selected = null;
    S.hover = null;
    S.exact = null;
    S.fromFiles = null;
    Object.keys(S.followed).forEach((key) => { S.followed[key] = null; });
    S.made = { shrinkage: wall.job.shrinkage_percent, bar: wall.bar };
    S.projectName = projectDisplayName(name) || null;
    $("#tessPattern").checked = S.patternOn;
    $$('input[name="tessFileType"]').forEach((radio) => { radio.checked = radio.value === S.fileType; });
    $("#tessPrintFiles").checked = S.printFiles;
    placesLetGo();
    syncHistory();
    landing = true;
    try {
      // The wall shows first, with its own Inside lent to Mesh Mode's
      // panels; then Mesh Mode takes the printer and the Weaves and Images
      // the tiles are drawn for, and the panels keep the wall's Inside.
      if (S.showing) showInside();
      else mesh.activateWall();
      mesh.takeWallSettings(wall.weave);
    } finally {
      landing = false;
    }
    readPattern();
    if (S.patternOn) openPatternPanels();
    // The Images were saved fitted to this wall: they stay as they are.
    const size = wallPrintedSize();
    fittedSize = size ? sizeKey(size) : "";
    showAll();
    changed(true, false);
    wallStepsStart();
    // What Open leaves as Mesh Mode has it, said when the file had other.
    const then = wall.weave.export || {};
    const kept = [];
    if (Number.isFinite(then.flow_multiplier) && then.flow_multiplier !== before.flow_multiplier) {
      kept.push("flow " + then.flow_multiplier.toFixed(2));
    }
    const charge = Number.isFinite(then.start_charge_e) ? then.start_charge_e : null;
    if (charge !== (Number.isFinite(before.start_charge_e) ? before.start_charge_e : null)) {
      kept.push(charge === null ? "the printer's own start charge" : "a start charge of " + String(charge));
    }
    const printed = kept.length ? " It was printed with " + kept.join(" and ") + "." : "";
    const applied = window.claylineWallStudio
      ? "The wall keeps its own weaves, images and tile settings. "
      : OPENED_WORDS;
    projectStatus("Opened " + name + ". " + applied + printed);
  }

  // The wall file goes into the folder Save all tiles writes, beside the
  // sheet and the print files, so the folder is enough to make any tile
  // again. It is built as the save starts and sent once the folder is made.
  async function sendWallFile(saving, kept) {
    let blob = null;
    try {
      blob = await wallFile(kept);
    } catch {
      // Sent empty, it is refused, and the save's sheet goes on without it.
      blob = null;
    }
    try {
      await answerOf(await fetch(API + "/export/" + encodeURIComponent(saving.id) + "/wall-file", {
        method: "POST",
        headers: { "Content-Type": "application/octet-stream" },
        body: blob || new Blob([]),
      }));
    } catch {
      // Save project keeps the wall only when a file could be made of it.
      projectStatus(blob ? NO_WALL_FILE_SAVED : NO_PROJECT_FILE);
    }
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
  // The shapes a drawn outline may have besides its points (requested 2026-12-08).
  const OUTLINE_SHAPE_KINDS = ["oval", "box", "polygon"];
  // The shapes an opening may be (requested 2026-12-08, clayline.wall_openings).
  const OPENING_KINDS = ["box", "oval", "polygon"];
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
  // With shapes and no line of points (requested 2026-12-08).
  const OUTLINE_SHAPES_WORDS = "The shapes make the outline. Start from brings back a line of points "
    + "to shape by hand.";
  const OUTLINE_LINE_GONE = "The line of points is taken away, so the shapes make the outline. Undo "
    + "brings it back.";
  const OUTLINE_NOTHING_LEFT = "An outline needs a line of points or a shape, so this one stays.";
  // Adds to the wall joins a drawn outline only, so on any other outline a
  // shape made cuts an opening (requested 2026-12-08), said on the choice.
  const ADDS_DRAWN_ONLY = "Adds to the wall joins shapes to a drawn outline. Choose Drawn under Wall "
    + "to add to the wall; on this outline a shape cuts an opening.";
  const OUTLINE_POINTS_TITLE = "Shape the line of points: click the line to add a point, drag a point "
    + "to move it, and double-click a point or press Delete to take it away.";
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
      if (S.job.outline !== "drawn" || heldShapes().length) return;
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

  // The outline as it is, to tell a change to it, and to put back the one a
  // drag started from when the drag is let go of.
  function outlineNow() {
    return {
      outline: S.job.outline,
      points: S.job.outline_points ? S.job.outline_points.map(([x, y]) => [x, y]) : null,
      smooth: Boolean(S.job.outline_smooth),
      // Shapes are shares of the wall, so they follow it with no stretching.
      shapes: S.job.outline_shapes ? S.job.outline_shapes.map((one) => ({ ...one })) : null,
      // Openings are fired millimetres, so they never stretch (requested
      // 2026-12-08); they are steps of the outline's Undo.
      openings: openingsOf().length ? openingsOf().map((one) => ({ ...one })) : null,
      size: S.outlineFor ? [...S.outlineFor] : null,
    };
  }
  const sameOutline = (one, other) => JSON.stringify({ ...one, size: null })
    === JSON.stringify({ ...other, size: null });
  const syncHistory = () => window.claylineHistoryControls?.sync?.();

  // A change to the outline, from what it was before: whether there was one.
  // Each one is a step of the wall's (requested 2026-12-07): a point dragged
  // from where it was to where it was let go is one.
  function outlineChanged(before) {
    if (sameOutline(before, outlineNow())) return false;
    wallChangedSoon(true);
    return true;
  }

  // An outline put back, stretched to the wall as it is now.
  function putOutline(step) {
    const size = outlineWall();
    let points = step.points ? step.points.map(([x, y]) => [x, y]) : null;
    if (points && size && step.size) {
      points = points.map(([x, y]) => [(x * size[0]) / step.size[0], (y * size[1]) / step.size[1]]);
    }
    S.job.outline = step.outline;
    S.job.outline_points = points;
    S.job.outline_smooth = step.smooth;
    S.job.outline_shapes = step.shapes ? step.shapes.map((one) => ({ ...one })) : null;
    S.job.openings = step.openings ? step.openings.map((one) => ({ ...one })) : null;
    S.outlineFor = points ? size || step.size : null;
    S.outlinePicked = null;
    S.outlineLive = null;
    outlineTools?.pick(null);
    sizesLetGo();
  }

  // A change to the places, from what they were before: whether there was
  // one. Every place made, moved, resized, turned, typed or taken away is a
  // step of the wall's (requested 2026-12-08).
  function placesChanged(before) {
    if (JSON.stringify(before ?? null) === JSON.stringify(placesNow())) return false;
    wallChangedSoon(true);
    return true;
  }
  // Tiles left out and put back are steps of the wall's one history, on
  // every wall (requested 2026-12-08).
  function gapsChanged(before) {
    if (JSON.stringify(before ?? null) === JSON.stringify(gapsNow())) return false;
    wallChangedSoon(true);
    return true;
  }
  // All the same, Reset or a shape that can't take places lets them go:
  // nothing is chosen any more. Undo brings them back with what let them go.
  function placesLetGo() {
    S.placeChosen = null;
    wallTools?.pick(null);
    typedBefore = undefined;
  }

  // ------------------------------------------------------------ undo and redo
  // One history for everything on the wall (requested 2026-12-09): every
  // setting on its rail, the outline, the places and the shape tools, the
  // relief's facing, the Inside choices, the test bar, and Mesh Mode's
  // Printer, Weaves and Images panels while they sit on the rail. A change is
  // one step: a typed number once its box is left, a drag once it is let go,
  // a click once its handlers are done, a change in a lent panel once Mesh
  // Mode has settled it. A step keeps only the parts of the wall it changed,
  // as wallSettings() holds them, before and after; a part held by the step
  // before it or after it is that same part, not a copy, and a picture is
  // kept once however many steps name it. Undo and Redo put a step's parts
  // back: a change made in Mesh Mode meanwhile stays, unless the step changed
  // the same setting.
  // Loading a relief, a picture or a blank wall is one step, as loading a
  // model is in Mesh Mode (requested 2026-12-09): the steps before it stay,
  // and Undo puts the wall before it back, its relief read again from the
  // file kept for it. The steps that need a relief no longer kept are let go
  // from the bottom of the history, never put onto another relief. Opening a
  // wall file starts the history again from it.
  // The most steps kept: 200, as the outline's and the places' each were, so
  // no one has fewer to step back through than before (Mesh Mode keeps 100).
  // Only memory asks for a limit, and little: a step keeps only what it
  // changed, and no picture or relief file is copied into one.
  const MOST_WALL_STEPS = 200;
  // The reliefs kept for Undo, the one showing among them, and the most their
  // files may come to together, as Mesh Mode keeps its models
  // (WEAVE_MODEL_LIMIT, WEAVE_MODEL_BYTES): a scan can be 100-200 MB, held in
  // memory only. The relief showing is always kept.
  const MOST_RELIEFS = 3;
  const MOST_RELIEF_BYTES = 300 * 1024 * 1024;
  // The printer and the rest of the Printer panel, as a step holds them.
  const STEP_SLICE = [
    "profile", "nozzle", "layer_height", "first_layer_height", "sample_spacing", "bead_width",
    "first_layer_follows", "sample_spacing_auto", "layer_height_follows_nozzle",
    "bead_width_follows_nozzle", "wavelength_follows_nozzle",
  ];
  const STEP_EXPORT = ["flow_multiplier", "start_charge_e", "lead_in", "keep_clay_flowing"];
  // Mesh Mode's parts of a step, put back through its own appliers.
  const MESH_PARTS = ["weaves", "printer"];
  const wallHistory = {
    back: [], ahead: [], now: null, timer: 0, forced: false, busy: false, ground: null,
  };
  // Every wall that has arrived since the history started, by a name only
  // Undo uses (`ground`, never in a wall file or a plan): its relief file,
  // none for a blank wall, and the wall file it was opened as with the name
  // it was saved under, so Undo puts back the wall the potter had.
  const wallGrounds = new Map();
  let groundCount = 0;
  const sameStep = (one, other) => one === other || JSON.stringify(one) === JSON.stringify(other);
  const partsChanged = (one, other) => [...new Set([...Object.keys(one), ...Object.keys(other)])]
    .filter((part) => !sameStep(one[part], other[part]));
  const partsOf = (whole, parts) => Object.fromEntries(parts.map((part) => [part, whole[part]]));

  // The wall as one step: what a wall file holds, the wall it stands on, the
  // test bar's figures as typed (with the shrinkage Reset starts from, which
  // they set), and Mesh Mode's Weaves and Images and Printer panel as Undo
  // puts them back. Mesh Mode is read once for it, and only after a change
  // there, unless `fresh` asks (requested 2026-12-09).
  function stepNow(fresh = false) {
    const { weave, test_bar: _bar, ...wall } = window.claylineWeaveMode.readWallStep(() => wallSettings(), fresh);
    let weaves = weave.pattern_json;
    if (wallHistory.now && weaves === wallHistory.now.weaves) weaves = wallHistory.now.weaves;
    const pick = (from, keys) => Object.fromEntries(keys.map((key) => [key, from[key] ?? null]));
    return {
      ...wall,
      ground: wallHistory.ground,
      heldLayout: copyOf(heldLayout),
      bar: { ...pick(copyOf(S.bar), ["printed", "fired", "set", "ways"]), start: S.start.shrinkage_percent },
      weaves,
      printer: { slice: pick(weave.slice, STEP_SLICE), export: pick(weave.export, STEP_EXPORT) },
    };
  }

  function projectRevision() {
    if (!S.relief) return null;
    // Leaving the wall captures its last step before the shared controls
    // go back to the form. Never read the form's artwork as the wall's.
    const step = S.showing ? stepNow(true) : wallHistory.now;
    if (!step) return null;
    const { heldLayout: _held, ...revision } = step;
    return revision;
  }

  // A box typed in, and whether one has the keys: its number is a step once
  // it is left.
  const textBox = (box) => Boolean(box) && (box.localName === "textarea"
    || (box.localName === "input" && ["number", "text", "search"].includes(box.type)));
  const typingNow = () => textBox(document.activeElement);
  const dragging = () => Boolean(outlineDrag || pointDrag || shapeDrag
    || outlineTools?.busy() || wallTools?.busy());

  // Something may have changed: it is looked at once whatever changed it is
  // done. `forced` looks even while a box has the keys.
  function wallChangedSoon(forced = false) {
    if (wallHistory.busy) return;
    wallHistory.forced = wallHistory.forced || forced;
    if (!wallHistory.timer) wallHistory.timer = window.setTimeout(() => recordStep(), 0);
  }

  // The change since the last step, recorded as one step holding only the
  // parts it changed. A relief being read, a drag and a step being put back
  // are waited for. While the wall is away nothing is a step of its own but
  // a wall that lands meanwhile: a relief or a picture chosen on the wall
  // before it was left, or a quarter turn or flip pressed there, is still
  // one step, as it would have been. Mesh
  // Mode's Weaves, Images and printer are Mesh Mode's then, so that step
  // keeps them as the wall left them, but for what came with the wall
  // itself: `landing` holds where such a part starts from, Mesh Mode's own
  // as it was just before the wall's change went into it (a picture's
  // Image), so that what Mesh Mode changed meanwhile is no part of the step.
  function recordStep(forced = false, landing = {}) {
    window.clearTimeout(wallHistory.timer);
    wallHistory.timer = 0;
    const look = forced || wallHistory.forced;
    wallHistory.forced = false;
    const before = wallHistory.now;
    const away = !S.showing;
    const landed = look && Boolean(before)
      && (before.ground !== wallHistory.ground || !sameStep(before.relief, reliefFacing()));
    // A queued save can land just after the first movement of a surface
    // slider. Its release already commits the entire drag as one step.
    if ((away && !landed) || wallHistory.busy || S.reading || dragging()
        || (!look && (typingNow() || window.claylineSurfaceEditor?.isAdjusting?.()))) {
      return false;
    }
    let next = null;
    try {
      next = stepNow();
    } catch {
      return false;
    }
    const was = away ? { ...before, ...landing } : before;
    if (away) {
      MESH_PARTS.forEach((part) => {
        if (!(part in landing)) next[part] = before[part];
      });
    }
    wallHistory.now = next;
    const parts = was ? partsChanged(was, next) : [];
    if (!parts.length) return false;
    const dropping = wallHistory.ahead.length > 0 || wallHistory.back.length >= MOST_WALL_STEPS;
    // `terms`: the Weaves and Images the step was made on, which tell what
    // Mesh Mode has added or taken off since.
    wallHistory.back.push({ before: partsOf(was, parts), after: partsOf(next, parts), terms: next.weaves });
    if (gridFit && !gridFit.step) {
      gridFit.step = wallHistory.back.at(-1);
      gridFit.step.pendingFit = true;
    }
    if (wallHistory.back.length > MOST_WALL_STEPS) wallHistory.back.shift();
    wallHistory.ahead.length = 0;
    if (parts.includes("ground")) keepRecentReliefs();
    else if (dropping) letGo();
    syncHistory();
    return true;
  }

  // A number still being typed will be recorded with the new grid on commit.
  // If the edit was already recorded, extend just that step. A height or
  // printer change may not have needed a job snapshot until now.
  function includeFitInStep(step) {
    if (!step || !wallHistory.back.includes(step)) return;
    const now = wallHistory.now;
    for (const [part, value] of Object.entries({
      job: { ...now.job, columns: S.job.columns, rows: S.job.rows },
      heldLayout: copyOf(heldLayout),
    })) {
      if (sameStep(now[part], value)) continue;
      if (!(part in step.before)) step.before[part] = now[part];
      step.after[part] = now[part] = value;
    }
    if (!partsChanged(step.before, step.after).length) {
      wallHistory.back.splice(wallHistory.back.indexOf(step), 1);
      syncHistory();
    }
  }

  // What no step names any more is let go: the pictures Mesh Mode keeps for
  // the steps, and every wall kept for them but the one showing.
  function letGo() {
    const weaves = new Set([wallHistory.now?.weaves]);
    const grounds = new Set([wallHistory.ground]);
    [...wallHistory.back, ...wallHistory.ahead].forEach(({ before, after }) => [before, after].forEach((side) => {
      if ("weaves" in side) weaves.add(side.weaves);
      if ("ground" in side) grounds.add(side.ground);
    }));
    window.claylineWeaveMode?.keepWallPictures?.([...weaves]);
    [...wallGrounds.keys()].forEach((token) => {
      if (!grounds.has(token)) wallGrounds.delete(token);
    });
  }

  // The last three reliefs stay undoable, or fewer when their files together
  // pass MOST_RELIEF_BYTES, as in Mesh Mode (keepRecentWeaveModels). One
  // more lets the oldest go, and with it every step up to the newest that
  // needs it: below that step the wall stood on that relief.
  function keepRecentReliefs() {
    const reliefs = [];
    const named = (token) => {
      if (wallGrounds.get(token)?.file && !reliefs.includes(token)) reliefs.push(token);
    };
    wallHistory.back.forEach(({ before, after }) => [before, after].forEach((side) => named(side.ground)));
    named(wallHistory.ground);
    const held = () => reliefs.reduce((sum, token) => sum + (Number(wallGrounds.get(token).file.size) || 0), 0);
    while (reliefs.length > 1 && reliefs[0] !== wallHistory.ground
      && (reliefs.length > MOST_RELIEFS || held() > MOST_RELIEF_BYTES)) {
      const oldest = reliefs.shift();
      const needs = ({ before, after }) => before.ground === oldest || after.ground === oldest;
      let last = wallHistory.back.length - 1;
      while (last >= 0 && !needs(wallHistory.back[last])) last -= 1;
      wallHistory.back.splice(0, last + 1);
    }
    letGo();
  }

  // A relief, a picture's blank wall, a blank wall or a wall file has
  // arrived: a wall of its own to Undo, kept with its file.
  function wallArrives(file) {
    heldLayout = {};
    leaveGround();
    groundCount += 1;
    wallHistory.ground = `wall-${groundCount}`;
    wallGrounds.set(wallHistory.ground, { file: file || null, made: null, name: null });
  }

  // The wall file the wall showing was opened as, and its saved name, are
  // kept with it as it is left.
  function leaveGround() {
    const kept = wallGrounds.get(wallHistory.ground);
    if (kept) Object.assign(kept, { made: S.made, name: S.projectName });
  }

  // An Undo or Redo has put another wall back: its wall file and name with
  // it. The wall left was kept as it was left (leaveGround).
  function groundBack(token) {
    const kept = wallGrounds.get(token) || null;
    wallHistory.ground = token;
    S.made = kept ? kept.made : null;
    S.projectName = kept ? kept.name : null;
  }

  // What the wall holds now is where the next change starts from: after a
  // step is put back, and after what the page changes by itself. Mesh Mode
  // is read afresh when `fresh` asks: as the wall comes back, as Mesh Mode
  // has come up, and as the history starts.
  function rebaseSteps(fresh = false) {
    window.clearTimeout(wallHistory.timer);
    wallHistory.timer = 0;
    wallHistory.forced = false;
    try {
      wallHistory.now = stepNow(fresh);
    } catch {
      wallHistory.now = null;
    }
    letGo();
    syncHistory();
  }

  // A wall file has arrived, or the studio's starting job: the history
  // starts again from it.
  function wallStepsStart() {
    wallHistory.back.length = 0;
    wallHistory.ahead.length = 0;
    wallHistory.now = null;
    rebaseSteps(true);
  }

  // Undo and Redo. Whatever was changed and not yet recorded, a number still
  // in its box included, is its own step first. A step is read from the
  // controls themselves, so a change Mesh Mode has yet to settle is in it.
  // A step that would change nothing on the wall as it is now, such as one
  // Mesh Mode has already taken back, is passed over, so every press changes
  // something.
  function stepWall(direction) {
    if (wallHistory.busy || S.reading || dragging()) return false;
    window.claylineHistoryControls?.commitField?.();
    recordStep(true);
    const undoing = direction === "undo";
    const [from, to] = undoing ? [wallHistory.back, wallHistory.ahead] : [wallHistory.ahead, wallHistory.back];
    while (from.length) {
      const entry = from.pop();
      const [was, wanted] = undoing ? [entry.after, entry.before] : [entry.before, entry.after];
      // A wall no longer kept is never stood in for by another: the steps
      // that need it go.
      if (wanted.ground && !wallGrounds.has(wanted.ground)) {
        from.length = 0;
        break;
      }
      // Nor is a step laid that would take back Weaves or Images Mesh Mode
      // added or took off: it and the steps beyond it go too.
      if (termsCrossed(was, wanted)) {
        from.length = 0;
        break;
      }
      to.push(entry);
      const step = stepOver(was, wanted, entry.terms);
      const parts = wallHistory.now ? partsChanged(wallHistory.now, step) : Object.keys(wanted);
      if (!parts.length) continue;
      putStep(step, parts, () => {
        // The wall could not be put back: the step stays where it was.
        to.pop();
        from.push(entry);
      });
      return true;
    }
    letGo();
    syncHistory();
    return false;
  }

  // The wall as it is now with a step's parts put back. Mesh Mode's Weaves,
  // Images and Printer panel may have been changed in Mesh Mode since the
  // step, while the wall was away, and with them the wall's own choice for
  // each Weave and Image and the tiles' own settings (a Weave taken off
  // there, a tile given its own there). Those changes stay: only the
  // settings the step itself changed go back, so a wall Undo or Redo never
  // takes back a change made in Mesh Mode. A step that took a Weave or an
  // Image off, or brought one back, moves the choices and the tiles' own
  // settings of the ones after it along with them, those Mesh Mode gave
  // meanwhile too. A Weave or an Image Mesh Mode added or took off since
  // the step (`terms`: the ones the step was made on) stays added or taken
  // off: the step's choices and tiles' own settings follow the ones that
  // stay.
  function stepOver(was, wanted, terms = null) {
    const now = wallHistory.now;
    if (!now) return { ...wanted };
    const step = { ...now };
    const moved = "weaves" in wanted ? termsMovedBy(now.weaves, was.weaves, wanted.weaves, true) : null;
    const [made, madeOn] = "weaves" in wanted ? [wanted.weaves, was.weaves] : [terms, terms];
    const meshMoved = typeof made === "string" ? termsMovedBy(made, madeOn, now.weaves) : null;
    const source = "job" in wanted ? wanted.job : null;
    const nowJob = moved ? jobShifted(now.job, moved, source) : now.job;
    let wasJob = moved && source ? jobShifted(was.job, moved, source) : was.job;
    let wantedJob = wanted.job;
    if (meshMoved && source) {
      wasJob = jobShifted(wasJob, meshMoved, now.job);
      wantedJob = jobShifted(wantedJob, meshMoved, now.job);
    }
    if (moved) step.job = nowJob;
    Object.keys(wanted).forEach((part) => {
      if (part === "job") step.job = sameStep(nowJob, wasJob) ? wantedJob : jobOver(nowJob, wasJob, wantedJob);
      else if (sameStep(now[part], was[part])) step[part] = wanted[part];
      else if (part === "weaves") step.weaves = weavesOver(now.weaves, was.weaves, wanted.weaves);
      else if (part === "printer") step.printer = keptOver(now.printer, was.printer, wanted.printer);
      else if (part === "job") step.job = jobOver(now.job, was.job, wanted.job);
      else step[part] = wanted[part];
    });
    return step;
  }

  // Whether `here` is `from` with Weaves or Images added after it, as Mesh
  // Mode's Add Weave and Add Image add them: every one of `from` there first,
  // as it was.
  const addedAfter = (from, here) => here.length > from.length
    && from.every((entry, index) => sameStep(entry, here[index]));

  // Whether a step that added or took off a Weave or an Image meets a list
  // Mesh Mode has taken from, or changed as well as added to, since, the
  // wall away: then nothing tells which of the step's Weaves or Images is
  // which of those now, and laid, the step would take back what Mesh Mode
  // did (a wall Undo never does, requested 2026-12-09), or lay a later step
  // on the wrong one. Ones Mesh Mode only added after the rest are told
  // apart, and stay. One whose list is the one there now changes nothing in
  // it. Across another version the step's own go back whole, as weavesOver
  // lays them.
  function termsCrossed(was, wanted) {
    const now = wallHistory.now;
    if (!now || !("weaves" in wanted) || !("weaves" in was)) return false;
    let lists = null;
    try {
      lists = [now.weaves, was.weaves, wanted.weaves].map((json) => JSON.parse(json));
    } catch {
      return false;
    }
    const [here, from, to] = lists;
    if (here?.version !== from?.version || from?.version !== to?.version) return false;
    return ["extra_weaves", "images"].some((key) => {
      const [h, f, t] = [here, from, to].map((one) => (Array.isArray(one?.[key]) ? one[key] : []));
      return f.length !== t.length && h.length !== f.length && !sameStep(h, t) && !addedAfter(f, h);
    });
  }

  // Where a step's own lists of Weaves and of Images gained or lost
  // entries, by Weave and Image number (Weave 1 is never taken off): null
  // for none, or when Mesh Mode has since added or taken one off too, so
  // that the lists no longer match, unless `after` lets Mesh Mode have only
  // added some after the rest: those come after the step's own.
  function termsMovedBy(here, from, to, after = false) {
    let lists = null;
    try {
      lists = [here, from, to].map((json) => JSON.parse(json));
    } catch {
      return null;
    }
    const [now, was, wanted] = lists;
    if (now?.version !== was?.version || was?.version !== wanted?.version) return null;
    const moved = {};
    [["weaves", "extra_weaves", 1], ["images", "images", 0]].forEach(([kind, key, first]) => {
      const [h, f, t] = [now, was, wanted].map((one) => (Array.isArray(one[key]) ? one[key] : []));
      if (f.length === t.length || (h.length !== f.length && !(after && addedAfter(f, h)))) return;
      const run = spliceOf(f, t);
      moved[kind] = { ...run, at: run.at + first };
    });
    return Object.keys(moved).length ? moved : null;
  }

  // Where `wanted` differs from `was` as one run of entries: from `at`,
  // `gone` entries of `was` in place of `added` of `wanted`'s.
  function spliceOf(was, wanted) {
    let at = 0;
    while (at < was.length && at < wanted.length && sameStep(was[at], wanted[at])) at += 1;
    let end = 0;
    while (end < was.length - at && end < wanted.length - at
      && sameStep(was[was.length - 1 - end], wanted[wanted.length - 1 - end])) end += 1;
    return { at, gone: was.length - at - end, added: wanted.length - at - end };
  }

  // A job's choices and tiles' own settings moved as its Weaves and Images
  // were (`moved`), the entries brought back taken from `source`, the
  // step's own job, where it has them.
  function jobShifted(job, moved, source) {
    if (!plainObject(job)) return job;
    const shifted = { ...job };
    const shift = (list, { at, gone, added }, fill, from) => {
      const brought = Array.from({ length: added }, (_, step) => (at + step < from.length ? from[at + step] : fill));
      if (list.length <= at && brought.every((one) => sameStep(one, fill))) return list;
      const kept = [...list];
      while (kept.length < at) kept.push(fill);
      kept.splice(at, gone, ...brought);
      return kept;
    };
    Object.entries(moved).forEach(([kind, run]) => {
      const key = kind === "weaves" ? "weave_lays" : "image_lays";
      const lays = shift(laysOf(job, kind), run, "across", source ? laysOf(source, kind) : []);
      if (!sameStep(lays, laysOf(job, kind))) shifted[key] = lays;
      // Its Skip layers and fades choice moves with it (requested 2026-12-10).
      const skipKey = kind === "weaves" ? "weave_skips" : "image_skips";
      const skips = shift(skipsOf(job, kind), run, "tile", source ? skipsOf(source, kind) : []);
      if (!sameStep(skips, skipsOf(job, kind))) shifted[skipKey] = skips;
    });
    const tiles = (one) => (plainObject(one?.tile_settings) ? one.tile_settings : {});
    const [mine, theirs] = [tiles(job), tiles(source)];
    const own = {};
    new Set([...Object.keys(mine), ...Object.keys(theirs)]).forEach((name) => {
      const tile = { ...(mine[name] || {}) };
      Object.entries(moved).forEach(([kind, run]) => {
        const list = Array.isArray(tile[kind]) ? tile[kind] : [];
        const from = Array.isArray(theirs[name]?.[kind]) ? theirs[name][kind] : [];
        tile[kind] = shift(list, run, null, from);
      });
      const cleaned = cleanOwn(tile);
      if (cleaned) own[name] = cleaned;
    });
    if (Object.keys(own).length) shifted.tile_settings = own;
    else if ("tile_settings" in shifted) shifted.tile_settings = null;
    return shifted;
  }

  // The lists that hold one entry for each Weave or each Image, as a step
  // holds them: the pattern's own Weaves and Images, the wall's choice for
  // each, and a tile's own settings for each. A choice not made yet is
  // across the wall, and a tile with none of its own for one has null.
  const TERMS = { list: true };
  const PATTERN_TERMS = { extra_weaves: TERMS, images: TERMS };
  const LAYS_LIST = { list: true, fill: "across" };
  const SKIPS_LIST = { list: true, fill: "tile" };
  const JOB_TERMS = {
    weave_lays: LAYS_LIST, image_lays: LAYS_LIST, weave_skips: SKIPS_LIST, image_skips: SKIPS_LIST,
  };
  // A tile with none of its own for a Weave or Image changes no field of
  // it, so in a step it is an empty change, merged field by field: a step
  // that takes back a switch on the tile's card leaves the Amplitude Mesh
  // Mode gave that same tile (cleanOwn makes it none again).
  const OWN_LIST = { list: true, fill: {} };
  const OWN_TERMS = { weaves: OWN_LIST, images: OWN_LIST };

  // The job as it is now with what the step changed in it made as in
  // `wanted`. Each tile's own settings are a setting of their own, so a
  // step that gave one tile its own never takes another's away, and so is
  // each tile's own for each Weave and Image; none at all is kept as none
  // (null), as the wall keeps it.
  function jobOver(now, was, wanted) {
    const job = keptOver(now, was, wanted, JOB_TERMS);
    if (!plainObject(job) || !plainObject(now) || !plainObject(was) || !plainObject(wanted)
      || sameStep(was.tile_settings ?? null, wanted.tile_settings ?? null)) return job;
    const tiles = (one) => (plainObject(one.tile_settings) ? one.tile_settings : {});
    const entries = (list) => (Array.isArray(list) ? list.map((one) => (plainObject(one) ? one : {})) : []);
    const lists = (one) => ({ weaves: entries(one?.weaves), images: entries(one?.images) });
    const [here, from, to] = [tiles(now), tiles(was), tiles(wanted)];
    const own = {};
    new Set([...Object.keys(here), ...Object.keys(from), ...Object.keys(to)]).forEach((name) => {
      const mine = sameStep(from[name], to[name])
        ? here[name]
        : cleanOwn(keptOver(lists(here[name]), lists(from[name]), lists(to[name]), OWN_TERMS));
      if (mine) own[name] = mine;
    });
    if (Object.keys(own).length) job.tile_settings = own;
    else if ("tile_settings" in job) job.tile_settings = null;
    return job;
  }

  // A pattern's version says which settings it carries: across another
  // version the step's own Weaves and Images go back whole.
  function weavesOver(here, from, to) {
    try {
      const [now, was, wanted] = [here, from, to].map((json) => JSON.parse(json));
      if (now.version === was.version && was.version === wanted.version) {
        return JSON.stringify(keptOver(now, was, wanted, PATTERN_TERMS));
      }
    } catch {
      // The step's own Weaves and Images, whole.
    }
    return to;
  }

  // `now` with what changed from `was` to `wanted` made as in `wanted`. A
  // list is one setting, taken whole (a wave's points are one wave), but for
  // a list of `terms`, one entry for each Weave or Image: there each entry
  // is a setting of its own, so a step on one Weave never takes back what
  // Mesh Mode changed on another meanwhile (requested 2026-12-09).
  function keptOver(now, was, wanted, terms = null) {
    if (sameStep(was, wanted)) return now;
    if (terms?.list) return termsOver(now, was, wanted, terms);
    if (!plainObject(now) || !plainObject(was) || !plainObject(wanted)) return wanted;
    const kept = { ...now };
    new Set([...Object.keys(was), ...Object.keys(wanted)]).forEach((key) => {
      if (sameStep(was[key], wanted[key])) return;
      const inner = terms && Object.hasOwn(terms, key) ? terms[key] : null;
      if (key in wanted) kept[key] = keptOver(now[key], was[key], wanted[key], inner);
      else if (inner?.list) {
        // A step without extra Weaves or Images has an empty list of them,
        // and the ones Mesh Mode added since stay.
        const list = termsOver(now[key], was[key], [], inner);
        if (Array.isArray(list) && list.length) kept[key] = list;
        else delete kept[key];
      } else delete kept[key];
    });
    return kept;
  }

  // A list of Weaves or Images with what the step changed in it, entry by
  // entry. The pattern's own lists are as long as its Weaves and Images:
  // where they have gained or lost entries, by the step or since in Mesh
  // Mode, the entries are matched across the run that came or went; where
  // both the step and Mesh Mode added or took off some, only the ones Mesh
  // Mode added after the rest are told apart, and stay after the step's
  // own; stepWall lays no other such step (termsCrossed). A list of
  // choices or of a tile's own may be shorter than its Weaves or Images,
  // the rest being its `fill`, and it ends where `now` did unless the
  // step's own entries go on; stepOver has moved it along with any Weave or
  // Image added or taken off.
  function termsOver(now, was, wanted, { fill }) {
    const filled = fill !== undefined;
    // None at all is an empty list.
    const [here, from, to] = [now, was, wanted]
      .map((list) => (Array.isArray(list) ? list : (filled || list == null ? [] : list)));
    if (!Array.isArray(here) || !Array.isArray(from) || !Array.isArray(to)) return wanted;
    if (!filled && here.length !== from.length) {
      // Mesh Mode added or took off Weaves or Images since the step: the
      // step's entries are matched to the ones that stay, and the ones Mesh
      // Mode added, or changed where it took one off, stay as they are now.
      // A step that added or took off some too is laid only when Mesh Mode
      // added them after the rest (termsCrossed): they stay after the step's.
      if (from.length !== to.length) {
        if (!addedAfter(from, here)) return wanted;
        const { at, gone, added } = spliceOf(from, to);
        return [...here.slice(0, at), ...to.slice(at, at + added), ...here.slice(at + gone)];
      }
      const { at, gone, added } = spliceOf(from, here);
      const matched = (list) => [...list.slice(0, at), ...here.slice(at, at + added), ...list.slice(at + gone)];
      return termsOver(here, matched(from), matched(to), { fill });
    }
    if (!filled && from.length !== to.length) {
      // The step added or took off Weaves or Images: the same ones come and
      // go, the others staying as they are now.
      const { at, gone, added } = spliceOf(from, to);
      return [...here.slice(0, at), ...to.slice(at, at + added), ...here.slice(at + gone)];
    }
    const at = (list, index) => (index < list.length ? list[index] : fill);
    const length = Math.max(here.length, from.length, to.length);
    const kept = Array.from({ length }, (_, index) => keptOver(at(here, index), at(from, index), at(to, index)));
    while (kept.length > here.length && sameStep(kept[kept.length - 1], fill)) kept.pop();
    return kept;
  }
  const undo = () => stepWall("undo");
  const redo = () => stepWall("redo");
  function historyState() {
    const able = !wallHistory.busy && !S.reading;
    return { canUndo: able && wallHistory.back.length > 0, canRedo: able && wallHistory.ahead.length > 0 };
  }

  // A step put back. A step made on another relief, or another facing of
  // this one, has its relief read again first, from the file kept for it;
  // only once it has landed are the step's settings laid over it, every
  // setting of the wall's own, since reading a relief sets some. One made on
  // a blank wall, or before any wall, has that put back at once. A relief
  // that cannot be read, or another one opened meanwhile, leaves the wall as
  // it is, and the step where it was (`refused`).
  function putStep(step, parts, refused) {
    const has = (part) => parts.includes(part);
    const file = has("ground") ? wallGrounds.get(step.ground)?.file || null : S.file;
    const facing = step.relief || { flip: false, turns: 0 };
    const turned = Boolean(S.relief?.flip) !== facing.flip || (Number(S.relief?.turns) || 0) !== facing.turns;
    const everything = Object.keys(step).filter((part) => !MESH_PARTS.includes(part) || has(part));
    // The wall left is kept as it is, before reading another clears it.
    if (has("ground")) leaveGround();
    if (file && (file !== S.file || turned)) {
      readRelief(file, facing.flip, facing.turns, (landed) => {
        if (!landed) {
          refused();
          return;
        }
        if (has("ground")) groundBack(step.ground);
        layStep(step, everything);
      });
      return;
    }
    if (has("ground")) {
      wallWithoutFile(step.blank);
      groundBack(step.ground);
    }
    layStep(step, has("ground") ? everything : parts);
  }

  // The wall a step was made on, put back without a file: a blank wall of
  // the step's height, or no wall at all, as the page opens.
  function wallWithoutFile(blank) {
    dropPlan();
    readTurn += 1;
    if (readAbort) readAbort.abort();
    readAbort = null;
    S.reading = false;
    S.refusal = "";
    S.note = null;
    S.file = null;
    S.flip = false;
    S.turns = 0;
    S.relief = blank ? {
      blank: true, kind: "blank", name: BLANK_TITLE, filename: "", relief_id: "", flip: false, turns: 0,
    } : null;
    S.blankHeight = blank ? blank.height_mm : null;
    S.plan = null;
    forgetSurface();
    S.selected = null;
    S.hover = null;
  }

  // A step's settings laid over the wall, recording nothing: every setting
  // of a wall file but its test bar and Mesh Mode's, which are the step's
  // own bar, weaves and printer. A setting a wall file gains needs its line
  // here (tests/test_tessellations_undo.py says so); its relief and blank
  // height are putStep's. Mesh Mode's Weaves and Images and printer go back
  // through its own appliers, its Inside panels keeping the wall's own.
  function layStep(step, parts) {
    const has = (part) => parts.includes(part);
    wallHistory.busy = true;
    try {
      typingIn = "";
      if (has("job")) S.job = copyOf(step.job);
      if (has("heldLayout")) heldLayout = copyOf(step.heldLayout);
      if (has("blank") && step.blank && isBlank()) S.blankHeight = step.blank.height_mm;
      if (has("outline_for")) S.outlineFor = step.outline_for ? [...step.outline_for] : null;
      if (has("inside")) S.inside = step.inside ? copyOf(step.inside) : null;
      if (has("pattern_on")) S.patternOn = step.pattern_on;
      if (has("file_type")) S.fileType = step.file_type;
      if (has("print_files")) S.printFiles = step.print_files;
      $("#tessPattern").checked = S.patternOn;
      $$('input[name="tessFileType"]').forEach((radio) => { radio.checked = radio.value === S.fileType; });
      $("#tessPrintFiles").checked = S.printFiles;
      if (has("bar")) {
        const { start, ...bar } = copyOf(step.bar);
        Object.assign(S.bar, bar, { note: "" });
        S.start.shrinkage_percent = start;
        keepBar();
      }
      // The wall's Inside goes into the lent panels first, so Mesh Mode keeps
      // it there as it takes the rest, as a wall file opens.
      if (has("job") || has("inside")) showInside();
      const shared = {};
      if (has("weaves")) shared.pattern_json = step.weaves;
      if (has("printer")) Object.assign(shared, step.printer);
      if (Object.keys(shared).length) {
        landing = true;
        try {
          window.claylineWeaveMode.takeWallStep(shared);
        } finally {
          landing = false;
        }
      }
      // The step's Images were fitted to its wall: they stay as they are.
      const size = has("weaves") ? wallPrintedSize() : null;
      if (size) fittedSize = sizeKey(size);
      if (has("printer") || has("ground")) {
        S.exact = null;
        S.fromFiles = null;
      }
      S.outlinePicked = null;
      S.outlineLive = null;
      S.outlineNote = "";
      // What was said of a tile left out that an opening covered goes with
      // the step: its plan says it again where the step leaves one covered
      // (requested 2026-12-08).
      S.gapsGone = "";
      outlineTools?.pick(null);
      placesLetGo();
      readPattern();
      showAll();
      drawGrowPoint();
      // Undo may have interrupted the fit before it could amend this edit.
      // Only resume that unfinished edit, never an intentionally saved draft.
      const entry = wallHistory.back.at(-1);
      changed(true, Boolean(entry?.pendingFit));
      if (gridFit && entry?.pendingFit) gridFit.step = entry;
    } finally {
      wallHistory.busy = false;
    }
    rebaseSteps();
  }

  // How many steps back and ahead change a part of the job, for tests.
  function stepsChanging(part) {
    const changes = ({ before, after }) => "job" in before && !sameStep(part(before.job), part(after.job));
    return [wallHistory.back.filter(changes).length, wallHistory.ahead.filter(changes).length];
  }
  // The outline's steps take its openings too, and the places' the tiles
  // left out, as their own histories did before there was one (2026-12-08).
  const outlineOfJob = (job) => [
    job.outline, job.outline_points ?? null, Boolean(job.outline_smooth), job.outline_shapes ?? null,
    job.openings ?? null,
  ];
  const placesAndGaps = (job) => [placesOf(job), job.gaps ?? null];

  // Reset's Weaves and Images: back to where Mesh Mode starts them, by its
  // own start (requested 2026-12-09), the wall's Inside kept in its panels.
  function weavesToStart() {
    const mesh = window.claylineWeaveMode;
    if (!mesh || typeof mesh.takeWallStart !== "function") return;
    landing = true;
    try {
      mesh.takeWallStart();
    } catch {
      // The Weaves and Images stay as they are.
    } finally {
      landing = false;
    }
    readPattern();
  }

  // Undo and Redo hear of the changes made on the wall's page: a box's
  // change and a click once their own handlers are done, and Mesh Mode's
  // settled changes in the panels it has lent (wallChangedSoon).
  function wireSteps() {
    const page = $("#tessellationsWorkspace");
    page.addEventListener("change", () => wallChangedSoon(true));
    // A click into a box being typed in is not the end of its number.
    page.addEventListener("click", (event) => wallChangedSoon(!textBox(event.target)));
  }

  // Every outline chosen under Wall comes through here. Drawn starts from
  // the outline the wall had, or from an oval on a rectangle wall, and opens
  // the Outline view to shape it in. Points drawn before are kept for it.
  function chooseOutline(kind) {
    if (!OUTLINES.includes(kind) || kind === S.job.outline) return;
    const before = outlineNow();
    const size = outlineWall();
    if (kind === "drawn" && !hasLine() && !heldShapes().length && size) {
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
    // Every part of it: parts never overlap, so the wall outside them all
    // is the wall less each (requested 2026-12-08).
    const line = partsPath(cut.parts, tall);
    const marks = [
      shape("path", { class: "tess-outline-outside", d: `M0 0H${at(wide)}V${at(tall)}H0Z${line}`, "fill-rule": "evenodd" }),
      shape("path", { class: "tess-outline-line", d: line }),
    ];
    // The shapes the outline was drawn with, faintly, as the Outline view
    // makes them (requested 2026-12-08).
    const tools = window.ClaylineTessShapes;
    const shapes = drawnShapes();
    if (tools && shapes.length && cut.kind === "drawn") marks.push(tools.faint(shapes, [wide, tall], 0));
    return marks;
  }

  // An outline's parts, fired, as one path in a drawing that runs down from
  // the top.
  const partsPath = (parts, tall) => parts
    .map((part) => `${part.map(([x, y], index) => `${index ? "L" : "M"}${at(x)} ${at(tall - y)}`).join("")}Z`)
    .join("");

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
    able("#tessOutlineStart", Boolean(size));
    outlineTools?.refresh();
    showShapeDoes();
    edit.classList.toggle("is-making-shapes", Boolean(outlineTools && outlineTools.tool() !== "points"));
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
    const box = edit.getBoundingClientRect();
    const scale = box.width > 0 ? box.width / wide : 0;
    const toolsNow = outlineShapesDrawn();
    const shapes = toolsNow.filter((one) => !one.cut);
    const planned = shapes.length ? plannedParts() : null;
    if (!shapes.length) {
      const line = outlinePathNow(size);
      drawing.append(
        shape("path", { class: "tess-outline-outside", d: `M0 0H${at(wide)}V${at(tall)}H0Z${line}`, "fill-rule": "evenodd" }),
        shape("path", { class: drawn ? "tess-outline-line is-drawn" : "tess-outline-line", d: line }),
      );
    } else if (planned) {
      // At rest, the outline the tiles were cut by, holes filled as on the
      // wall (requested 2026-12-08).
      const line = partsPath(planned, tall);
      drawing.append(
        shape("path", { class: "tess-outline-outside", d: `M0 0H${at(wide)}V${at(tall)}H0Z${line}`, "fill-rule": "evenodd" }),
        shape("path", { class: "tess-outline-line is-drawn is-planned", d: line }),
      );
    } else {
      drawing.append(...joinedOutline(size, shapes, drawn));
    }
    // The openings, each a hole in the wall (requested 2026-12-08).
    const kit = window.ClaylineTessShapes;
    const openings = outlineTools && outlineTools.busy() && S.outlineLive
      ? toolsNow.filter((one) => one.cut)
      : openingShapes();
    if (kit && openings.length) {
      drawing.append(shape("path", {
        class: "tess-outline-opening",
        d: openings.map((one) => kit.shapeOutline(one, size)).join(""),
      }));
    }
    // The places for big tiles, faintly, as the Wall view has them
    // (requested 2026-12-08), and the shapes with their frame and grips.
    const tools = window.ClaylineTessShapes;
    if (tools) drawing.append(tools.faint(outlinePlaces(), size, scale));
    if (outlineTools) drawing.append(outlineTools.layer(scale));
    if (drawn) {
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

  // Adds to the wall / Cuts an opening (requested 2026-12-08): both on a
  // drawn outline, only Cuts an opening on any other, which says why.
  function showShapeDoes() {
    const does = shapeDoes();
    const drawn = S.job.outline === "drawn";
    $$('input[name="tessOutlineCut"]').forEach((radio) => {
      const chosen = radio.value === does;
      if (radio.checked !== chosen) radio.checked = chosen;
      const greyed = radio.value === "adds" && !drawn;
      if (radio.disabled !== greyed) radio.disabled = greyed;
      const label = radio.closest("label");
      if (!label) return;
      if (greyed && label.getAttribute("title") !== ADDS_DRAWN_ONLY) label.setAttribute("title", ADDS_DRAWN_ONLY);
      else if (!greyed && label.getAttribute("title") !== null) label.removeAttribute("title");
    });
  }

  // A drawn outline of a line and shapes, joined where they overlap
  // (requested 2026-12-08): the wall outside every one of them greyed, and
  // the line round them all, each drawn through one mask of what lies
  // outside them, so where they overlap neither shows. The tile maker joins
  // the same shapes into the outline it cuts by.
  function joinedOutline([wide, tall], shapes, lined) {
    const tools = window.ClaylineTessShapes;
    const pieces = [
      ...(lined && hasLine() ? [drawnPath(S.job.outline_points, Boolean(S.job.outline_smooth), tall)] : []),
      ...(tools ? shapes.map((one) => tools.shapeOutline(one, [wide, tall])) : []),
    ];
    const mask = shape("mask", {
      id: "tessOutlineJoin",
      maskUnits: "userSpaceOnUse",
      x: at(-wide),
      y: at(-tall),
      width: at(3 * wide),
      height: at(3 * tall),
    });
    mask.append(
      shape("rect", { x: at(-wide), y: at(-tall), width: at(3 * wide), height: at(3 * tall), fill: "#fff" }),
      ...pieces.map((d) => shape("path", { d, fill: "#000" })),
    );
    const defs = shape("defs");
    defs.append(mask);
    const line = shape("g", { class: "tess-outline-joined", mask: "url(#tessOutlineJoin)" });
    line.append(...pieces.map((d) => shape("path", { class: "tess-outline-line is-drawn is-joined", d })));
    return [
      defs,
      shape("path", { class: "tess-outline-outside", d: `M0 0H${at(wide)}V${at(tall)}H0Z`, mask: "url(#tessOutlineJoin)" }),
      line,
    ];
  }

  // The parts of the outline the tile maker joined the shapes into and cut
  // the tiles by, fired, when its answer is for the outline as it is now and
  // no shape is being dragged; null otherwise, and the page joins them itself
  // (joinedOutline), which leaves a hole inside a ring of shapes open while
  // the tile maker fills it.
  function plannedParts() {
    // Mid-drag the outline is not the one the answer was for.
    if ((outlineTools && outlineTools.busy()) || (outlineDrag && outlineDrag.moved)) return null;
    const plan = S.plan;
    if (!plan || !plan.ok || !plan.outline || plan.outline.kind !== "drawn") return null;
    return plan.asked === keyOf(planRequest()) ? plan.outline.parts : null;
  }

  // The outline's shapes as drawn now: while one is dragged, where it is.
  const outlineShapesDrawn = () => (outlineTools && outlineTools.busy() && S.outlineLive ? S.outlineLive : toolShapes());

  // The places for big tiles the Wall view has, drawn faintly over the
  // outline (requested 2026-12-08): today the one point tiles in steps or
  // smoothly grow around. Read through this one adapter, so several places
  // can be drawn here later.
  function outlinePlaces() {
    if (!pointed(S.job)) return [];
    return placesOf(S.job).filter((place) => place && place.kind === "point").map(copyPlace);
  }

  // The line over the Outline view: what to do there, what the last thing
  // done there had to say, or why the wall can't be made from the outline.
  function outlineWords() {
    if (S.outlineNote) return S.outlineNote;
    const plan = S.plan;
    // A wall with openings says why it can't be made here too, a Rectangle
    // one included (requested 2026-12-08).
    const asked = plan && plan.request && plan.request.job ? plan.request.job : {};
    if (plan && !plan.ok && plan.problems.length && (asked.outline || asked.openings)) return plan.problems.join(" ");
    // The chosen tool's own line, or what to do with the chosen shape
    // (requested 2026-12-08).
    // A chosen opening says what the wall says of it (requested 2026-12-08).
    const chosen = outlineTools ? outlineTools.picked() : null;
    if (Number.isInteger(chosen) && chosen >= drawnShapes().length && plan && plan.openingSays) {
      const said = plan.openingSays[String(chosen - drawnShapes().length + 1)];
      if (said) return said;
    }
    if (outlineTools && (outlineTools.tool() !== "points" || outlineTools.picked() !== null)) return S.outlineToolWords;
    if (S.job.outline === "drawn") return hasLine() || !drawnShapes().length ? OUTLINE_DRAWN_WORDS : OUTLINE_SHAPES_WORDS;
    return window.claylineWallStudio
      ? "Choose Start from to edit the edge, or draw an oval, box or polygon to cut an opening."
      : OUTLINE_START_WORDS;
  }

  // Every way an outline comes to cut the wall goes through here: sizes come
  // inside an outline too (requested 2026-12-08), so the point is only let
  // go for a shape that can't take it.
  function sizesLetGo() {
    const steps = S.job.tile_sizes === "steps" && !grades(S.job);
    const smooth = S.job.tile_sizes === "smooth" && !smooths(S.job);
    if (!steps && !smooth) {
      // Which sizes the outline greys, and why.
      showTileSizes();
      return;
    }
    S.job.tile_sizes = "same";
    S.job.grow_fields = null;
    S.job.sizes = null;
    S.job.smallest_mm = null;
    placesLetGo();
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
    // Starting again starts the whole outline again, its shapes too.
    S.job.outline_shapes = null;
    outlineTools?.pick(null);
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
      if (drawnShapes().length) {
        // With shapes, the line can go whole: they make the outline
        // (requested 2026-12-08).
        const before = outlineNow();
        S.job.outline_points = null;
        S.outlineFor = null;
        S.outlinePicked = null;
        S.outlineNote = OUTLINE_LINE_GONE;
        outlineChanged(before);
        changed(true);
        return;
      }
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

  // The outline's shapes after a change made with the tools, as one step
  // (requested 2026-12-08). The first shape made on another outline makes
  // the outline drawn, of the shapes alone; an outline keeps a line of
  // points or a shape at least, and says so where it is drawn.
  //
  // The tools hold the drawn outline's shapes and the openings in one list
  // (requested 2026-12-08): each goes back to its own key, the openings in
  // fired millimetres. A shape made on Rectangle, Oval or Follow the relief
  // is an opening and never turns the outline Drawn; Mirror with none
  // chosen mirrors the outline's shapes and leaves the openings.
  function shapesChanged(next, step) {
    S.outlineLive = null;
    const size = outlineWall();
    if (!size) return;
    const held = toolShapes().length;
    const mirroredAll = step === "mirror" && outlineTools && outlineTools.picked() === null;
    const list = mirroredAll ? next.filter((one, index) => index < held || !one.cut) : next;
    const adds = list.filter((one) => !one.cut);
    const cuts = list.filter((one) => one.cut);
    const drawn = S.job.outline === "drawn";
    if (drawn && !adds.length && !hasLine()) {
      S.outlineNote = OUTLINE_NOTHING_LEFT;
      drawOutline();
      return;
    }
    const before = outlineNow();
    if (drawn) S.job.outline_shapes = adds.length ? adds.map(({ cut, ...one }) => one) : null;
    S.job.openings = cuts.length ? cuts.map((one) => openingFrom(one, size)) : null;
    S.outlinePicked = null;
    S.outlineNote = "";
    S.gapsGone = "";
    // The chosen shape keeps its choice where the two lists put it.
    const picked = outlineTools ? outlineTools.picked() : null;
    if (Number.isInteger(picked) && list[picked]) {
      const ahead = list.slice(0, picked).filter((one) => Boolean(one.cut) === Boolean(list[picked].cut)).length;
      const kept = list[picked].cut ? (drawn ? adds.length : 0) + ahead : ahead;
      if (kept !== picked) outlineTools.pick(kept);
    }
    if (!outlineChanged(before)) {
      drawOutline();
      return;
    }
    sizesLetGo();
    showOutline();
    changed(true);
  }

  // Whether a press in the Outline view is on the line of points or one of
  // them, which the Points tool keeps for itself.
  function onTheLine(event) {
    const points = S.job.outline_points;
    if (S.job.outline !== "drawn" || !points || !points.length) return false;
    const here = outlinePlace(event);
    if (!here) return false;
    if (pointUnder(here) >= 0) return true;
    const near = nearestOnLine(
      points.map(([x, y]) => [x * here.across, y * here.up]),
      Boolean(S.job.outline_smooth),
      [here.x * here.across, here.y * here.up],
    );
    return near.away <= LINE_HOLD_PX;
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
  // Draw in Clay's shapes in the Outline view (tess-shapes.js, requested
  // 2026-12-08): the strip Points | Ring | Box | Polygon over the wall. Made
  // before the view's own listeners, so it hears a press first, and a press
  // it takes is left alone here.
  let outlineTools = null;
  function wireOutline() {
    const edit = $("#tessOutlineEdit");
    const kit = window.ClaylineTessShapes;
    if (kit) {
      outlineTools = kit.create({
        surface: edit,
        strip: $("#tessOutlineShapes"),
        tools: ["points", "ring", "box", "polygon"],
        start: "points",
        words: { points: { label: "Points", title: OUTLINE_POINTS_TITLE, hint: OUTLINE_DRAWN_WORDS } },
        wall: outlineWall,
        shapes: toolShapes,
        // A shape made while Cuts an opening is chosen is an opening
        // (requested 2026-12-08), with a Turn box beside its frame.
        made: (shape) => (shapeDoes() === "cuts" ? { ...shape, cut: true } : shape),
        turnBox: true,
        active: () => Boolean(S.showing && S.look === "outline"),
        free: (event) => !onTheLine(event),
        changed: shapesChanged,
        live: (next) => {
          S.outlineLive = next;
          drawOutline();
        },
        redraw: () => {
          if (outlineTools && !outlineTools.busy()) S.outlineLive = null;
          drawOutline();
        },
        toolChosen: () => {
          S.outlineNote = "";
          S.outlinePicked = null;
          drawOutline();
        },
        picked: (index) => {
          if (index !== null) S.outlinePicked = null;
        },
        hint: (words) => {
          S.outlineToolWords = words;
          say("#tessOutlineSays", outlineWords());
        },
      });
    }
    const taken = (event) => Boolean(outlineTools && outlineTools.taken(event));
    const finish = (event, keep) => {
      const drag = outlineDrag;
      if (taken(event) || !drag) return;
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
      if (taken(event) || event.button > 0 || S.job.outline !== "drawn" || !points || outlineDrag) return;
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
      if (taken(event) || !drag) return;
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
      if (S.job.outline !== "drawn" || !S.job.outline_points || outlineTools?.tool() !== "points") return;
      const here = outlinePlace(event);
      const index = here ? pointUnder(here) : -1;
      if (index >= 0) removePoint(index);
    });
    edit.addEventListener("keydown", (event) => {
      if (taken(event)) return;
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

    // Start from: an oval, this outline or an SVG shape, in one menu
    // (requested 2026-12-08).
    const startButton = $("#tessOutlineStart");
    const startMenu = $("#tessOutlineStartMenu");
    const closeStart = () => {
      startMenu.hidden = true;
      startButton.setAttribute("aria-expanded", "false");
    };
    startButton.addEventListener("click", () => {
      if (startButton.disabled) return;
      startMenu.hidden = !startMenu.hidden;
      startButton.setAttribute("aria-expanded", startMenu.hidden ? "false" : "true");
    });
    startMenu.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      closeStart();
      startButton.focus?.();
    });
    document.addEventListener("click", (event) => {
      const target = event.target;
      if (!startMenu.hidden && target && !startButton.contains(target) && !startMenu.contains(target)) closeStart();
    });
    $("#tessOutlineOval").addEventListener("click", () => {
      closeStart();
      const size = outlineWall();
      if (size) startOutline({ points: ovalPoints(size), smooth: true });
    });
    $("#tessOutlineCurrent").addEventListener("click", () => {
      closeStart();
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
      closeStart();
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
      // The wall's steps to undo and to redo (requested 2026-12-09).
      steps: [wallHistory.back.length, wallHistory.ahead.length],
      plan: plan
        ? {
          ok: plan.ok,
          problems: [...plan.problems],
          warnings: [...plan.warnings],
          facts: plan.facts ? JSON.parse(JSON.stringify(plan.facts)) : null,
          pattern: plan.pattern ? { ...plan.pattern } : null,
          // How far the wall stands out and its parts, and how far a cap
          // pressed its Weaves and Images (requested 2026-12-08).
          depth: plan.depth ? { ...plan.depth } : null,
          pressed: plan.pressed ? { ...plan.pressed } : null,
          sag: plan.sag.map((tile) => ({ ...tile })),
          // Each tile of a wall that is not a grid: its outline, name and,
          // when it changes size smoothly, its angle.
          tiles: JSON.parse(JSON.stringify(plan.tiles || [])),
          // Laid the same on every tile, what the plan said of it (requested 2026-12-08).
          lay: plan.lay ? JSON.parse(JSON.stringify(plan.lay)) : null,
          // The holes the openings cut, the tiles left out, and the places
          // of tiles left out an opening covers (requested 2026-12-08).
          holes: JSON.parse(JSON.stringify(plan.holes || [])),
          gaps: JSON.parse(JSON.stringify(plan.gaps || [])),
          gapsGone: [...(plan.gaps_gone || [])],
        }
        : null,
      selected: S.selected ? { ...S.selected } : null,
      exporting: Boolean(S.saving),
      // The shrinkage test bar (requested 2026-12-08).
      bar: JSON.parse(JSON.stringify(S.bar)),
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
        steps: stepsChanging(outlineOfJob),
        cut: plan && plan.outline
          ? {
            ...plan.outline,
            points: plan.outline.points.map((point) => [...point]),
            parts: plan.outline.parts.map((part) => part.map((point) => [...point])),
          }
          : null,
        // Its shapes, the tool chosen and the shape chosen (requested 2026-12-08).
        shapes: S.job.outline_shapes ? S.job.outline_shapes.map((one) => ({ ...one })) : null,
        tool: outlineTools ? outlineTools.tool() : null,
        shapePicked: outlineTools ? outlineTools.picked() : null,
        // The openings, fired, and what a shape made does (requested 2026-12-08).
        openings: openingsOf().map((one) => ({ ...one })),
        does: shapeDoes(),
      },
      // The Wall view's places: the tool chosen above the wall, the place
      // chosen, what its line says and the steps to undo (requested 2026-12-08).
      places: {
        tool: wallTools ? wallTools.tool() : null,
        chosen: S.placeChosen,
        says: $("#tessWallSays").textContent,
        steps: stepsChanging(placesAndGaps),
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
    // A shrinkage set from a test bar is the clay's, so the wall starts from it.
    if (S.bar.set !== null) S.start.shrinkage_percent = S.bar.set;
    if (!S.touched) S.job = { ...S.start };
    if (typeof answer.folder === "string" && $("#tessFolder").value === "") showFolder(answer.folder);
    showAll();
    render();
    // The studio's starting job is where the history starts, not a step.
    if (!S.touched) wallStepsStart();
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
  // The tools above the wall that make places (tess-shapes.js), once wired.
  let wallTools = null;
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
  // The live tiles and readout for the places as they are now, while a dot,
  // a Reach or a shape moves.
  function relive(drag) {
    const plan = S.plan;
    if (!plan || !plan.facts) return;
    const grid = inSteps(S.job) ? stepsBig(plan) : smoothGrid(plan);
    // Drag on the exact pitch the planner chose, until it refits on release.
    const job = S.job.smooth_fit && S.job.smallest_mm == null && plan.facts.smallest_fired > 0
      ? { ...S.job, smallest_mm: plan.facts.smallest_fired } : S.job;
    drag.live = liveTiles(job, plan.facts.wall_fired, stepsCount(plan), grid);
    if (drag.live && !drag.live.over && (plan.outline || plan.holes?.length || gapTilesOf(plan).length)) {
      // Edge pieces can split or join once the planner has cut the grid.
      drag.live.words = "Release to fit the edge tiles and update the count.";
    }
  }

  // The distance from a spot on the wall, fired mm, out to a closed line it
  // is outside of; 0 inside it.
  function outsideBy(points, x, y) {
    if (points.length >= 3 && insideOutline(points, x, y)) return 0;
    if (points.length === 1) return Math.hypot(x - points[0][0], y - points[0][1]);
    return points.reduce((least, point, k) => Math.min(
      least, pieceDistance(x, y, point, points[(k + 1) % points.length]),
    ), Infinity);
  }

  // The handle of a place under the pointer: a dot, or a dashed Reach,
  // nearest first; null for none (requested 2026-12-08: each place's Reach
  // has its own handle). A Reach round a place that is not a dot is measured
  // from its part on the wall in steps, and from the round-out outline its
  // push takes when tiles change size smoothly, as each is drawn. With
  // `edges`, a place's own line comes after those: a click on it chooses the
  // place (docs/plan-size-fields-and-outline-shapes.md, section 8: click a
  // place to choose it), and a click inside still picks the tile there.
  function placeHandle(here, places, edges = false) {
    const { wide, tall, scale } = here;
    let found = null;
    let best = Infinity;
    places.forEach((place, k) => {
      if (place.kind !== "point") return;
      const away = Math.hypot((here.x - place.x * wide) * scale, (here.y - place.y * tall) * scale);
      if (away <= DOT_PX && away < best) {
        best = away;
        found = { kind: "dot", index: k };
      }
    });
    if (found) return found;
    best = RING_PX;
    const near = (off, handle) => {
      if (off <= best) {
        best = off;
        found = handle;
      }
    };
    places.forEach((place, k) => {
      if (place.kind !== "point") return;
      const away = Math.hypot((here.x - place.x * wide) * scale, (here.y - place.y * tall) * scale);
      near(Math.abs(away - place.reach * wide * scale), { kind: "ring", index: k });
    });
    if (!manyPlaces(S.job)) return found;
    const worked = placesWorked(places, wide, tall);
    if (inSmooth(S.job)) {
      worked.places.forEach((joined) => {
        if (joined.members.every((k) => places[k].kind === "point")) return;
        // The Reach drawn is the farthest of the joined places': it is that one's.
        const owner = joined.members.reduce((one, other) => (
          worked.sizer.reaches[other] > worked.sizer.reaches[one] ? other : one));
        const hull = joined.hull;
        const distance = (x, y) => outsideBy(hull, x, y);
        near(Math.abs(distance(here.x, here.y) - joined.reach) * scale, {
          kind: "ring", index: owner, distance, members: joined.members,
        });
      });
    } else {
      places.forEach((place, k) => {
        if (place.kind === "point" || !worked.sizer.parts[k]) return;
        const { sizer } = worked;
        const distance = (x, y) => sizer.distance(k, x, y);
        near(Math.abs(distance(here.x, here.y) - sizer.reaches[k]) * scale, { kind: "ring", index: k, distance });
      });
    }
    if (found || !edges) return found;
    // A place's own line, nearest first, after every dot and Reach.
    best = RING_PX;
    places.forEach((place, k) => {
      if (place.kind === "point") return;
      const outline = placeOutline(place, wide, tall);
      if (!outline || outline.length < 3) return;
      const off = outline.reduce((least, point, j) => Math.min(
        least, pieceDistance(here.x, here.y, point, outline[(j + 1) % outline.length]),
      ), Infinity);
      near(off * scale, { kind: "edge", index: k });
    });
    return found;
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
        S.job.grow_fields = drag.places ? drag.places.map(copyPlace) : null;
        drawGrowPoint();
        render();
        return;
      }
      if (drag.kind === "place" && !drag.moved) {
        const { x, y, wide, tall } = drag.start;
        setPlaceAt(drag.index, dotPlace([x / wide, y / tall, heldReach(x, y, ringStart(S.job) * wide, drag.start)]));
      }
      // A click on a dot, or on a place's line, chooses it: the arrow keys
      // then move it, and Delete takes it away. Picking a tile lets go of it.
      // A dot put with Dot is chosen too, as a shape made is; the first dot a
      // click puts with Tiles is not, as it never was.
      const put = drag.kind === "place" && drag.tool === "dot";
      if (drag.kind === "edge" || (drag.kind === "dot" && !drag.moved) || put) {
        S.selected = null;
        choosePlace(drag.index);
        grid.focus?.({ preventScroll: true });
      }
      if (JSON.stringify(placesNow()) === JSON.stringify(drag.places)) {
        drawGrowPoint();
        render();
        return;
      }
      placesChanged(drag.places);
      showTileSizes();
      drawGrowPoint();
      changed(true);
    };
    grid.addEventListener("pointerdown", (event) => {
      pointClick = false;
      // A press the shape tools took (a shape made, laid or grabbed) picks no tile.
      if (wallTools && wallTools.taken(event)) {
        pointClick = true;
        return;
      }
      if (event.button > 0 || view() !== "wall" || !pointed(S.job) || !S.plan || !S.plan.ok) return;
      // Tiles does what a click always did, and takes hold of a dot or a
      // Reach; Dot puts another dot. The other tools are the shape tools'.
      const tool = wallTools ? wallTools.tool() : "tiles";
      if ((tool !== "tiles" && tool !== "dot") || (wallTools && wallTools.spaceHeld())) return;
      const here = wallPlace(event);
      if (!here) return;
      const places = placesOf(S.job);
      // With Tiles a press on a place's own line chooses it; Dot puts a dot there.
      const handle = placeHandle(here, places, tool === "tiles");
      let kind = "place";
      let index = places.length;
      if (handle) ({ kind, index } = handle);
      else if (tool !== "dot" && places.length) return;
      const place = places[index];
      const point = place && place.kind === "point" ? [place.x, place.y, place.reach] : null;
      pointDrag = {
        kind,
        index,
        tool,
        start: here,
        client: [event.clientX, event.clientY],
        places: placesNow(),
        moved: false,
        // A ring typed past the wall stays where it was typed while the dot moves.
        past: Boolean(point) && point[2] * here.wide > farCorner(point, [here.wide, here.tall]) + 1e-6,
        // A place's Reach is measured out from the place, as it is drawn.
        distance: handle && handle.distance ? handle.distance : null,
        // Smoothly, the places whose Reaches join into the one drawn.
        members: handle && handle.members ? handle.members : null,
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
      // A press on a place's line only chooses it, when it is let go.
      if (!drag || drag.kind === "edge") return;
      if (!drag.moved && Math.hypot(event.clientX - drag.client[0], event.clientY - drag.client[1]) < DRAG_PX) return;
      drag.moved = true;
      grid.classList.add("is-moving-point");
      const here = wallPlace(event);
      if (!here) return;
      const place = placesOf(S.job)[drag.index];
      const point = place && place.kind === "point" ? [place.x, place.y, place.reach] : null;
      const share = (value) => clamp(value, 0, 1);
      if (drag.kind === "dot" && point) {
        // The ring goes with the dot, and stays where it can be reached.
        const across = share(here.x / here.wide);
        const up = share(here.y / here.tall);
        const reach = drag.past
          ? point[2]
          : heldReach(across * here.wide, up * here.tall, point[2] * here.wide, here);
        setPlaceAt(drag.index, dotPlace([across, up, reach]));
      } else if (drag.kind === "ring" && place && drag.distance) {
        // A place's Reach, kept out of the place's own edge.
        const reach = Math.max(drag.distance(here.x, here.y), (2 * RING_PX) / here.scale);
        setPlaceAt(drag.index, { ...place, reach: reach / here.wide });
        // Smoothly a joined Reach is drawn at the longest of its places'
        // Reaches, so the others come in with it, never out past where they
        // were: the line follows the hand both ways.
        (drag.members || []).forEach((k) => {
          const was = drag.places && drag.places[k];
          const now = placesOf(S.job)[k];
          if (k === drag.index || !was || !now) return;
          setPlaceAt(k, { ...now, reach: Math.min(was.reach, reach / here.wide) });
        });
      } else {
        // The ring, or a point being placed with its ring dragged out.
        const across = share((drag.kind === "ring" && point ? point[0] * here.wide : drag.start.x) / here.wide);
        const up = share((drag.kind === "ring" && point ? point[1] * here.tall : drag.start.y) / here.tall);
        const x = across * here.wide;
        const y = up * here.tall;
        setPlaceAt(drag.index, dotPlace([across, up, heldReach(x, y, Math.hypot(here.x - x, here.y - y), here)]));
      }
      relive(drag);
      drawGrowPoint();
      showPointBoxes();
      render();
    });
    grid.addEventListener("pointerup", (event) => finish(event, true));
    grid.addEventListener("pointercancel", (event) => finish(event, false));
    // The chosen place's arrow keys and Delete are the shape tools'; Escape
    // puts back a dot or a Reach being dragged.
    grid.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && pointDrag) {
        event.preventDefault();
        finish(event, false);
      }
    });
  }

  // The place chosen, by its number, or none; the shape tools keep the same
  // one, so there is one chosen thing on the wall.
  function choosePlace(index) {
    const next = Number.isInteger(index) && placesOf(S.job)[index] ? index : null;
    S.placeChosen = next;
    if (wallTools && wallTools.picked() !== next) wallTools.pick(next);
  }

  // The shape tools chose a place, or let go of one: a tile chosen is let go.
  function placePicked(index) {
    S.placeChosen = Number.isInteger(index) && placesOf(S.job)[index] ? index : null;
    if (S.placeChosen !== null && S.selected) {
      S.selected = null;
      render();
    }
    showPointBoxes();
    showPlaceChips();
    drawGrowPoint();
  }

  // A shape moved, resized or turned on the wall, before it is let go: the
  // places as they were, kept for the step to undo, and the live tiles.
  let shapeDrag = null;
  let shapesBefore;

  // The places a change from the shape tools leaves, kept so that a place
  // stays on the wall: a wall plans only with a place on it ("No place for
  // the biggest tiles is on the wall"), and while it is refused the wall and
  // its tools are hidden, so a place moved wholly off could not be moved
  // back by hand. A dot has always been kept on the wall; the only place on
  // the wall with a shape stops at the wall's edge with a part still on it,
  // when moved, and any other change that would leave no place on the wall
  // is not taken, nor is taking it away while the others are off the wall.
  // Places made pass, as does any change while another place is on the wall
  // (requested 2026-12-08: a place may hang off the wall, and only its part
  // on it counts).
  function heldOnWall(now, next) {
    const wall = S.plan && S.plan.facts ? S.plan.facts.wall_fired : wallSize();
    if (!wall || !next.length) return next;
    // On the wall as the tile maker counts it: any part at all.
    const part = (place) => (place ? placePart(place, wall[0], wall[1]) : null);
    const on = (place) => Boolean(part(place));
    if (next.some(on) || !now.some(on)) return next;
    // Taking away the only place on the wall while others are off it is not
    // taken either: the places off the wall go first, or one comes on.
    if (next.length !== now.length) return next.length < now.length ? now : next;
    const k = next.findIndex((place, i) => JSON.stringify(place) !== JSON.stringify(now[i]));
    const was = now[k];
    const goes = next[k];
    if (!was || !goes || was.kind !== goes.kind) return now;
    // Moved, and nothing else: every other key the same, any points shifted alike.
    const dx = goes.x - was.x;
    const dy = goes.y - was.y;
    const kit = window.ClaylineTessShapes;
    const moved = (share) => kit.movedBy(was, dx * share, dy * share);
    // A size worked back from millimetres may differ in its last digit.
    const near = (one, other) => (typeof one === "number" && typeof other === "number"
      ? Math.abs(one - other) <= 1e-9 * Math.max(1, Math.abs(one), Math.abs(other))
      : JSON.stringify(one) === JSON.stringify(other));
    const keys = new Set([...Object.keys(was), ...Object.keys(goes)]);
    const same = [...keys].every((key) => ["x", "y", "points"].includes(key) || near(was[key], goes[key]));
    const along = moved(1);
    const shifted = !Array.isArray(goes.points) || (Array.isArray(along.points)
      && along.points.length === goes.points.length
      && along.points.every(([x, y], i) => near(x, goes.points[i][0]) && near(y, goes.points[i][1])));
    if (!same || !shifted) return now;
    // Where it stops: a square millimetre of it still on the wall, well clear
    // of the tile maker's own least, or half of a place smaller than that.
    const outline = placeOutline(was, wall[0], wall[1]);
    const least = Math.min(1, outline && outline.length >= 3 ? areaOf(outline) / 2 : 1);
    const stays = (place) => {
      const kept = part(place);
      return Boolean(kept && (kept.dot || kept.area >= least));
    };
    let lo = 0;
    let hi = 1;
    for (let round = 0; round < 40; round += 1) {
      const middle = (lo + hi) / 2;
      if (stays(moved(middle))) lo = middle;
      else hi = middle;
    }
    // Already at the edge, it stays as it is: a step that moves nothing is none.
    const far = Math.hypot(dx * wall[0], dy * wall[1]) * lo;
    return far >= 1e-3 ? next.map((place, i) => (i === k ? moved(lo) : place)) : now;
  }
  // The line under the wall says so while a place is kept on it, and takes
  // it back once the place moves freely again; a drag let go where it was
  // held keeps the words.
  let heldSaid = false;
  let liveHeld = false;
  function sayHeld(words, mayClear) {
    if (!wallTools) return;
    if (words) {
      heldSaid = true;
      wallTools.note(words);
    } else if (heldSaid && mayClear) {
      heldSaid = false;
      wallTools.note("");
    }
  }

  function placesLive(asked) {
    const next = heldOnWall(placesOf(S.job), asked);
    liveHeld = next !== asked;
    sayHeld(liveHeld ? PLACE_HELD : "", true);
    const now = next.length ? next.map(copyPlace) : null;
    if (shapesBefore === undefined) shapesBefore = placesNow();
    // A grab put back hands the places back as they were.
    if (JSON.stringify(now) === JSON.stringify(shapesBefore)) {
      S.job.grow_fields = now;
      shapesBefore = undefined;
      shapeDrag = null;
      drawGrowPoint();
      render();
      return next;
    }
    S.job.grow_fields = now;
    shapeDrag = shapeDrag || { live: null };
    relive(shapeDrag);
    drawGrowPoint();
    showPointBoxes();
    render();
    // The drag goes on from the places as they are held.
    return next;
  }

  // A finished change from the shape tools: one step to undo.
  function placesTook(asked) {
    const before = shapesBefore !== undefined ? shapesBefore : placesNow();
    shapesBefore = undefined;
    shapeDrag = null;
    const was = placesOf(S.job);
    const next = heldOnWall(was, asked);
    sayHeld(next === asked ? "" : asked.length < was.length ? PLACE_STAYS : PLACE_HELD, !liveHeld);
    liveHeld = false;
    const kept = next.map(copyPlace);
    if (!kept.every(Boolean)) {
      drawGrowPoint();
      return;
    }
    S.job.grow_fields = kept.length ? kept : null;
    if (S.placeChosen !== null && !kept[S.placeChosen]) S.placeChosen = null;
    if (!placesChanged(before)) {
      drawGrowPoint();
      render();
      return;
    }
    showTileSizes();
    drawGrowPoint();
    changed(true);
  }

  // The arrow keys move a chosen place 5 mm, Shift 25 mm; a dot stays on
  // the wall, as it always has.
  function nudgedPlace(place, step, far) {
    const wall = wallSize();
    if (!wall) return place;
    const by = far ? NUDGE_FAR_MM : NUDGE_MM;
    if (place.kind === "point") {
      return dotPlace([
        clamp(place.x + (step[0] * by) / wall[0], 0, 1),
        clamp(place.y + (step[1] * by) / wall[1], 0, 1),
        place.reach,
      ]);
    }
    return window.ClaylineTessShapes.movedBy(place, (step[0] * by) / wall[0], (step[1] * by) / wall[1]);
  }

  // Add place: another dot in the middle of the wall, chosen, as one step.
  function addPlace() {
    if (!pointed(S.job)) return;
    const before = placesNow();
    const places = [...placesOf(S.job), dotPlace([0.5, 0.5, ringStart(S.job)])];
    S.job.grow_fields = places;
    placesChanged(before);
    S.selected = null;
    choosePlace(places.length - 1);
    showTileSizes();
    drawGrowPoint();
    changed(true);
  }

  // The tools above the wall with In steps or Smoothly: Tiles | Dot | Ring |
  // Box | Polygon | Shape, Draw in Clay's shape making on the wall's places
  // (docs/plan-size-fields-and-outline-shapes.md, sections 8 and 11). Made
  // before the wall's own listeners, so they stand aside for what it takes.
  function wireWallTools(grid) {
    const kit = window.ClaylineTessShapes;
    if (!kit) return;
    const shapeWords = Object.fromEntries(Object.entries(WALL_SHAPE_WORDS).map(([tool, title]) => [tool, { title }]));
    wallTools = kit.create({
      surface: grid,
      strip: $("#tessWallShapes"),
      label: "Places for the biggest tiles",
      tools: ["tiles", "dot", "ring", "box", "polygon", "shape"],
      start: "tiles",
      words: {
        ...shapeWords,
        tiles: { label: "Tiles", title: WALL_TILES_TITLE, hint: () => {
          if (!window.claylineWallStudio) return placesOf(S.job).length ? WALL_TILES_HINT : WALL_FIRST_HINT;
          return placesOf(S.job).length
            ? "Click a tile or shape to select it. Drag the dot to move it or pull the dashed line to resize."
            : "Click where you want the biggest tiles, or draw an area using the tools above.";
        } },
        dot: { label: "Dot", title: WALL_DOT_TITLE, hint: WALL_DOT_HINT },
        picked: WALL_PICKED_WORDS,
      },
      // The wall draws every place and its Reach itself.
      outlines: false,
      // A press with Tiles or Dot lets go of a place only when it chooses something else.
      keepsChoice: true,
      wall: () => (S.plan && S.plan.facts ? S.plan.facts.wall_fired : wallSize()),
      shapes: () => placesOf(S.job),
      active: () => Boolean(S.showing && S.look === "wall" && view() === "wall" && pointed(S.job)),
      free: () => false,
      made: (made) => ({ ...made, reach: ringStart(S.job) }),
      nudged: nudgedPlace,
      changed: placesTook,
      live: placesLive,
      redraw: () => drawGrowPoint(),
      toolChosen: (tool) => {
        grid.dataset.tool = tool;
      },
      picked: placePicked,
      // Their line is theirs while they show; away, it may say to zoom in.
      hint: (words) => {
        if (S.job && pointed(S.job)) say("#tessWallSays", words);
      },
    });
    grid.dataset.tool = wallTools.tool();
    // The tools stand in the room's padding over the wall. When they wrap to
    // more lines than that padding holds (a chosen shape's boxes beside the
    // tools), the padding grows to hold them, so they never cover the wall
    // (app.css, .tess-wall-state.has-wall-tools). Where nothing is laid
    // out, nothing is measured and the padding stays as it is.
    const room = $("#tessWallState");
    const strip = $("#tessWallTools");
    if (room && strip && typeof ResizeObserver === "function") {
      new ResizeObserver(() => {
        const tall = strip.offsetHeight;
        if (Number.isFinite(tall)) room.style.setProperty("--tess-wall-tools-height", `${tall}px`);
      }).observe(strip);
      // A wall drawn larger or smaller with the window: its layers too.
      new ResizeObserver(() => showLayerHint()).observe($("#tessWall"));
    }
    // A chip chooses its place, and Add place makes one; either way the
    // wall takes the keys next, so Delete and the arrows go to that place
    // (the chips are made again, so the one clicked would let go of them).
    $("#tessPlaceChips")?.addEventListener("click", (event) => {
      const chip = event.target.closest?.("button");
      if (!chip) return;
      if (chip.id === "tessAddPlace") {
        addPlace();
        grid.focus({ preventScroll: true });
        return;
      }
      const k = Number(chip.dataset.placeChip);
      if (!Number.isInteger(k)) return;
      S.selected = null;
      choosePlace(k);
      render();
      grid.focus({ preventScroll: true });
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
    // Open project takes any Clayline project, with the panel the Mac app
    // keeps for projects; a wall file opens here (requested 2026-12-08).
    ["#tessOpenProjectButton", "#tessEmptyOpenProjectButton"].forEach((selector) => {
      $(selector).addEventListener("click", () => window.claylineProjectFiles?.chooser());
    });
    $("#tessSaveProjectButton").addEventListener("click", () => saveProject());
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
      // The Supports row is usable again once the Weaves and Images are off.
      sayInside();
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
        if (name === "change" && (S.exact || S.fromFiles)) {
          S.exact = null;
          S.fromFiles = null;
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
      "#tessWallHeight", "#tessTileWidth", "#tessTileHeight", "#tessStandOut",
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
        if (gridFit?.waiting) askSoon(true);
      });
    });
    BOXES.forEach(([selector, key]) => {
      $(selector).addEventListener("input", () => settingTyped(selector, key, false));
      $(selector).addEventListener("change", () => settingTyped(selector, key, true));
    });
    $("#tessCheckShrinkage").addEventListener("click", () => warningAction("shrinkage"));
    $("#tessWallHeight").addEventListener("input", () => heightTyped(false));
    $("#tessWallHeight").addEventListener("change", () => heightTyped(true));
    // Stands out at most: blank is as the Weaves and Images ask.
    ["input", "change"].forEach((name) => $("#tessStandOut").addEventListener(name, () => {
      const number = typed("#tessStandOut");
      if (number === S.job.stand_out_mm) return;
      S.job.stand_out_mm = number;
      changed(name === "change");
    }));
    $("#weaveAmplitude")?.addEventListener("input", showAmplitudeBoth);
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
      delete heldLayout.design;
      S.job.design = radio.value;
      // A cleat or a ledge cannot stand on its bottom or top edge: one chosen
      // for another design goes back to the left edge.
      if (HANGERS.includes(radio.value) && !HANGER_EDGES.includes(S.job.stand_on)) S.job.stand_on = "left";
      showDesign();
      changed(true);
    }));
    $$('input[name="tessStandOn"]').forEach((radio) => radio.addEventListener("change", () => {
      if (!radio.checked || radio.disabled) return;
      delete heldLayout.stand_on;
      S.job.stand_on = radio.value;
      showDesign();
      changed(true);
    }));
    $$('input[name="tessAlternate"]').forEach((radio) => radio.addEventListener("change", () => {
      if (!radio.checked || radio.disabled) return;
      S.job.alternate = radio.value;
      showDesign();
      changed(true);
    }));
    // Each Weave's and Image's own choice: across the wall, or the same on
    // every tile (requested 2026-12-08; each its own, 2026-12-09).
    Object.entries(TERM_LAYS).forEach(([kind, ids]) => {
      $$('input[name="' + ids.name + '"]').forEach((radio) => radio.addEventListener("change", () => {
        if (!radio.checked || radio.disabled) return;
        const index = shownTerms()[kind];
        const key = kind === "weaves" ? "weave_lays" : "image_lays";
        const lays = [...laysOf(S.job, kind)];
        while (lays.length <= index) lays.push("across");
        lays[index] = radio.value;
        S.job[key] = lays;
        if (window.claylineWallStudio) clearTileFields(kind, index, ["lay"]);
        changed(true);
      }));
      // How its Skip layers and fades count (requested 2026-12-10).
      $$('input[name="' + ids.skipName + '"]').forEach((radio) => radio.addEventListener("change", () => {
        if (!radio.checked || radio.disabled) return;
        const index = shownTerms()[kind];
        const key = kind === "weaves" ? "weave_skips" : "image_skips";
        const skips = [...skipsOf(S.job, kind)];
        while (skips.length <= index) skips.push("tile");
        skips[index] = radio.value;
        S.job[key] = skips;
        changed(true);
      }));
    });
    // A tile's Weaves and Images, each on or off for it alone, and the
    // wall's own back (requested 2026-12-09).
    $("#tessTileTermList")?.addEventListener("change", (event) => {
      const box = event.target;
      if (!S.selected || !box || !box.dataset || !box.dataset.termKind) return;
      switchTerm(S.selected.name, box.dataset.termKind, Number(box.dataset.termIndex), box.checked);
    });
    $("#tessTileWallSettings")?.addEventListener("click", () => {
      if (!S.selected) return;
      setOwn(S.selected.name, null);
    });
    // The tiles' shape and the kind of brick. Leaning bricks have flat backs
    // and stand on their bottom or top edge, so a hanger or a left or right
    // edge chosen before goes to the flat tile on its bottom edge; the
    // one-line tile stays (requested 2026-12-07).
    // A shape that takes neither In steps nor Smoothly lets go of the point.
    const sizesStillTaken = () => {
      if (S.job.tile_sizes === "steps" && !grades(S.job)) S.job.tile_sizes = "same";
      if (S.job.tile_sizes === "smooth" && !smooths(S.job)) S.job.tile_sizes = "same";
      if (S.job.tile_sizes === "same") {
        S.job.grow_fields = null;
        S.job.sizes = null;
        S.job.smallest_mm = null;
        placesLetGo();
      }
    };
    // A point kept from another shape takes the new shape's starting ring
    // when the two start apart, so it lands where the new shape plans
    // (requested 2026-12-08); held inside the wall's farthest corner, as a
    // click holds it. A ring the potter dragged or typed stays where it is:
    // only one still at the old shape's start follows.
    const startAt = (point, wall, share) => {
      const scale = pixelsPerMm();
      const most = farCorner(point, wall) - (scale > 0 ? RING_PX / scale : 0);
      return most > 0 ? Math.min(share * wall[0], most) : share * wall[0];
    };
    const ringFollows = (before) => {
      const point = oneDot(S.job);
      const wall = wallSize();
      if (S.job.tile_sizes !== "smooth" || !point || !wall) return;
      const start = ringStart(S.job);
      if (start === before) return;
      const reach = point[2] * wall[0];
      const near = (mm) => Math.abs(mm - reach) < 0.05;
      if (!near(before * wall[0]) && !near(startAt(point, wall, before))) return;
      setDot([point[0], point[1], startAt(point, wall, start) / wall[0]]);
    };
    followRing = ringFollows;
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
      if (window.claylineWallStudio) {
        showShape();
        window.claylineWallStudio.requestLayout(radio.value, "shape");
        return;
      }
      const before = ringStart(S.job);
      S.job.shape = radio.value;
      sizesStillTaken();
      ringFollows(before);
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
      if (window.claylineWallStudio) {
        showShape();
        window.claylineWallStudio.requestLayout(radio.value, "brick_kind");
        return;
      }
      const before = ringStart(S.job);
      S.job.brick_kind = radio.value;
      sizesStillTaken();
      ringFollows(before);
      shapeChosen();
    }));
    // Tall or wide diamonds: the rows that start them in their own shape, and
    // the edge moved to one the kind stands on (Bottom for tall, Left for wide).
    $$('input[name="tessDiamondKind"]').forEach((radio) => radio.addEventListener("change", () => {
      if (!radio.checked) return;
      if (window.claylineWallStudio) {
        showShape();
        window.claylineWallStudio.requestLayout(radio.value, "diamond_kind");
        return;
      }
      const before = ringStart(S.job);
      S.job.diamond_kind = radio.value;
      // Wide diamonds stay one size: Smoothly lets go of the point.
      sizesStillTaken();
      ringFollows(before);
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
      if (heldLayout.sizing) {
        const { sizing, ...remaining } = heldLayout;
        heldLayout = remaining;
      }
      S.job.tile_sizes = radio.value;
      S.job.smooth_fit = radio.value === "smooth";
      if (radio.value === "same") {
        S.job.grow_fields = null;
        S.job.sizes = null;
        S.job.smallest_mm = null;
        placesLetGo();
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
    // The wall's Supports, one row until they are on: then Mesh Mode's own
    // Supports controls open under it, holding the wall's settings
    // (requested 2026-12-08).
    $("#tessSupports").addEventListener("change", () => {
      S.job.supports = $("#tessSupports").checked;
      showInside();
      changed(true);
    });
    // The relief stays loaded; every setting of the wall goes back to where it
    // started, and the Weaves and Images to where Mesh Mode starts them
    // (requested 2026-12-09). The printer is Mesh Mode's and stays as it is.
    // One step: Undo brings all of it back.
    $("#tessResetButton").addEventListener("click", () => {
      heldLayout = {};
      S.job = { ...S.start };
      if (isBlank()) S.blankHeight = blankHeight(S.job.wall_width_mm);
      S.outlineFor = null;
      S.outlinePicked = null;
      S.outlineNote = "";
      S.gapsGone = "";
      placesLetGo();
      weavesToStart();
      showAll();
      changed(true);
      wallChangedSoon(true);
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
    wireWallTools(grid);
    wirePoint(grid);
    grid.addEventListener("click", (event) => {
      // The click that ends placing or dragging the point picks no tile.
      if (pointClick) {
        pointClick = false;
        return;
      }
      const tile = tileUnder(event);
      if (tile && tile.left) pickLeftOut(tile.name);
      else if (tile) pick(tile.row, tile.column);
    });
    grid.addEventListener("pointermove", (event) => hoverOver(tileUnder(event)));
    grid.addEventListener("pointerleave", () => hoverOver(null));
    grid.addEventListener("keydown", stepChoice);
    wireZoom(grid);
    // Delete on a picked tile leaves it out (requested 2026-12-08); a place
    // chosen keeps Delete for itself, and the two are never chosen at once.
    grid.addEventListener("keydown", (event) => {
      if (event.key !== "Delete" && event.key !== "Backspace") return;
      if (!S.selected || S.selected.left || S.placeChosen !== null || view() !== "wall") return;
      event.preventDefault();
      leaveTileOut();
    });
    $("#tessLeaveTileButton").addEventListener("click", leaveOrPutBack);
    // What a shape made in the Outline view does (requested 2026-12-08).
    $$('input[name="tessOutlineCut"]').forEach((radio) => radio.addEventListener("change", () => {
      if (!radio.checked || radio.disabled) return;
      if (S.job.outline === "drawn") S.shapeDoes = radio.value;
      showShapeDoes();
    }));

    $("#tessOpenTileButton").addEventListener("click", openTile);
    $("#tessSaveTileButton").addEventListener("click", saveTile);
    $("#tessTestBarButton").addEventListener("click", saveTestBar);
    BAR_BOXES.forEach(([selector, kind, index]) => {
      const box = $(selector);
      box.addEventListener("input", () => {
        typingIn = selector;
        barTyped(selector, kind, index, false);
      });
      box.addEventListener("change", () => {
        if (typingIn === selector) typingIn = "";
        barTyped(selector, kind, index, true);
      });
      box.addEventListener("blur", () => {
        if (typingIn === selector) typingIn = "";
        render();
      });
    });
    $("#tessSaveAllButton").addEventListener("click", () => saveAll());
    $("#tessStopButton").addEventListener("click", stopSave);
    wireSteps();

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

  // ------------------------------------------------ a tile's own settings
  // A tile stores only its differences. A later wall edit wins for the
  // fields it touches, without losing unrelated local changes or pictures.
  const ownOf = (name) => {
    const all = S.job.tile_settings;
    return all && typeof all === "object" && all[name] ? all[name] : null;
  };
  const copied = (value) => JSON.parse(JSON.stringify(value));
  const alike = (a, b) => JSON.stringify(a === undefined ? null : a) === JSON.stringify(b === undefined ? null : b);
  // A version upgrade writes the neutral partner of a flow or contour
  // multiplier. That must not look like an edit to the other multiplier.
  const sameSurfaceValue = (key, a, b) => /^(flow|follow)_(lobes|coves)$/.test(key)
    ? (a ?? 1) === (b ?? 1) : alike(a, b);

  function clearTileFields(kind, index, fields) {
    if (!S.job.tile_settings || fields?.length === 0) return;
    const all = {};
    for (const [name, own] of Object.entries(S.job.tile_settings)) {
      const row = own[kind]?.[index];
      if (!row) { all[name] = own; continue; }
      const keep = fields ? { ...row } : {};
      for (const key of fields || []) delete keep[key];
      const list = own[kind].slice();
      list[index] = keep;
      const cleaned = cleanOwn({ ...own, [kind]: list });
      if (cleaned) all[name] = cleaned;
    }
    S.job.tile_settings = Object.keys(all).length ? all : null;
  }

  function overrideTileFields(before, after) {
    for (const kind of ["weaves", "images"]) {
      const rows = (p) => kind === "images" ? p.images || [] : [p, ...(p.extra_weaves || [])];
      const was = rows(before);
      rows(after).forEach((entry, index) => {
        if (!was[index]) {
          // A new wall layer replaces a tile-only layer in that slot.
          clearTileFields(kind, index, null);
          return;
        }
        const fields = (item) => kind === "images" ? item : { ...item.settings,
          wave: item.wave, name: item.name, seed: item.seed, extrusion: item.extrusion };
        const a = fields(was[index]), b = fields(entry);
        const keys = [...new Set([...Object.keys(a), ...Object.keys(b)])]
          .filter((k) => !sameSurfaceValue(k, a[k], b[k]));
        const linked = kind === "images" ? ["name", "source_id", "data_base64"] : ["name", "wave", "seed"];
        if (keys.some((key) => linked.includes(key))) keys.push(...linked);
        // Turning the wall replaces the entire rotation, including any
        // pot-only spacing attached to that turn in a saved recipe.
        const turn = ["rotate_deg", "rotate_design", "band_spacing_mm"];
        if (kind === "weaves" && turn.some((key) => keys.includes(key))) keys.push(...turn);
        clearTileFields(kind, index, keys);
      });
    }
  }

  // The wall's pattern, as its JSON holds it, with a tile's own changes made
  // (clayline.same_pattern.apply_own says the same).
  function applyOwn(pattern, own) {
    if (!pattern || !own) return pattern;
    const laid = copied(pattern);
    const extras = Array.isArray(laid.extra_weaves) ? laid.extra_weaves : [];
    (Array.isArray(own.weaves) ? own.weaves : []).forEach((change, index) => {
      if (change?.local && index === extras.length + 1) {
        extras.push({ settings: {}, seed: null });
        laid.extra_weaves = extras;
      }
      const top = index === 0 ? laid : extras[index - 1];
      if (!change || !top) return;
      top.settings = top.settings || {};
      Object.entries(change).forEach(([key, value]) => {
        const target = WEAVE_PARTS.includes(key) ? top : WEAVE_OWN_KEYS.includes(key) ? top.settings : null;
        if (!target) return;
        if (value === null && target === top.settings) delete target[key];
        else target[key] = copied(value);
      });
      if (index === 0) {
        for (const [version, prefix] of [[3, "flow"], [2, "follow"]]) {
          const keys = [prefix + "_lobes", prefix + "_coves"];
          if (keys.some((key) => key in top.settings)) laid.version = Math.max(laid.version || 1, version);
          if (laid.version >= version) for (const key of keys) top.settings[key] ??= 1;
        }
      }
    });
    const images = Array.isArray(laid.images) ? laid.images : [];
    (Array.isArray(own.images) ? own.images : []).forEach((change, index) => {
      if (change?.local && index === images.length) {
        images.push({});
        laid.images = images;
      }
      if (!change || !images[index]) return;
      Object.entries(change).forEach(([key, value]) => {
        if (key !== "lay" && key !== "local") images[index][key] = copied(value);
      });
    });
    return laid;
  }

  // Only the Weaves and Images a tile really changes, or null for none.
  function cleanOwn(own) {
    if (!own || typeof own !== "object") return null;
    const kept = {};
    ["weaves", "images"].forEach((part) => {
      const list = (Array.isArray(own[part]) ? own[part] : [])
        .map((change) => (change && typeof change === "object" && Object.keys(change).length ? change : null));
      while (list.length && !list[list.length - 1]) list.pop();
      if (list.length) kept[part] = list;
    });
    return Object.keys(kept).length ? kept : null;
  }

  // What a tile changes of the wall's Weaves and Images: ``base`` is the
  // wall's as Mesh Mode held it when the tile came, ``now`` the tile's as it
  // goes back, ``lays`` its own choices.
  function ownChanges(base, now, lays) {
    const own = { weaves: [], images: [] };
    const privateTile = Boolean(window.claylineWallStudio);
    const count = (kind) => Math.max(termCount(base, kind), privateTile ? termCount(now, kind) : 0);
    for (let index = 0; index < count("weaves"); index += 1) {
      const was = index === 0 ? base : base.extra_weaves?.[index - 1];
      const is = index === 0 ? now : (Array.isArray(now.extra_weaves) ? now.extra_weaves[index - 1] : null);
      const change = {};
      if (privateTile && !was && is) {
        change.local = true;
        for (const key of WEAVE_PARTS) if (key in is) change[key] = copied(is[key]);
        for (const key of WEAVE_OWN_KEYS) if (key in is.settings) change[key] = copied(is.settings[key]);
      } else if (privateTile && was && !is) {
        if (was.settings?.wave_on !== false) change.wave_on = false;
      } else if (was && is) {
        WEAVE_PARTS.forEach((key) => {
          if (key in is && !alike(was[key], is[key])) change[key] = copied(is[key]);
          else if (privateTile && key in was && !(key in is)) change[key] = null;
        });
        WEAVE_OWN_KEYS.forEach((key) => {
          const after = (is.settings || {})[key];
          if (sameSurfaceValue(key, was.settings?.[key], after)) return;
          if (after !== undefined) change[key] = copied(after);
          else if (privateTile && after === undefined && key in was.settings) change[key] = null;
        });
      }
      const chosen = lays && Array.isArray(lays.weaves) ? lays.weaves[index] : undefined;
      if (LAYS.includes(chosen) && chosen !== layOf(S.job, "weaves", index)) change.lay = chosen;
      own.weaves.push(change);
    }
    for (let index = 0; index < count("images"); index += 1) {
      const was = base.images?.[index];
      const is = Array.isArray(now.images) ? now.images[index] : null;
      const change = {};
      if (privateTile && !was && is) Object.assign(change, copied(is), { local: true });
      else if (privateTile && was && !is) {
        if (was.enabled !== false) change.enabled = false;
      } else if (was && is) {
        Object.keys(is).forEach((key) => {
          if (!alike(was[key], is[key])) change[key] = copied(is[key]);
        });
      }
      const chosen = lays && Array.isArray(lays.images) ? lays.images[index] : undefined;
      if (LAYS.includes(chosen) && chosen !== layOf(S.job, "images", index)) change.lay = chosen;
      own.images.push(change);
    }
    return cleanOwn(own);
  }

  // A tile's own settings, or none: the wall is planned again with them.
  function setOwn(name, own) {
    const all = { ...(S.job.tile_settings || {}) };
    const cleaned = cleanOwn(own);
    if (cleaned) all[name] = cleaned;
    else delete all[name];
    S.job.tile_settings = Object.keys(all).length ? all : null;
    changed(true);
  }

  // One Weave or Image switched on or off for one tile alone. As the wall
  // has it, the tile's own word for it goes.
  function switchTerm(name, kind, index, on) {
    const pattern = S.pattern;
    if (!pattern) return;
    const key = kind === "weaves" ? "wave_on" : "enabled";
    const top = kind === "weaves"
      ? (index === 0 ? pattern : (pattern.extra_weaves || [])[index - 1])
      : (pattern.images || [])[index];
    const own = copied(ownOf(name) || {});
    if (!top && !own[kind]?.[index]?.local) return;
    const wallOn = kind === "weaves" ? top?.settings?.wave_on !== false : top?.enabled !== false;
    const part = Array.isArray(own[kind]) ? own[kind] : [];
    while (part.length <= index) part.push(null);
    const change = { ...(part[index] || {}) };
    if (top && on === wallOn) delete change[key];
    else change[key] = on;
    part[index] = change;
    own[kind] = part;
    setOwn(name, own);
  }

  // The picked tile's card lists the wall's Weaves and Images, each on or
  // off for this tile, and says when it has settings of its own.
  function showTileTerms(tile) {
    const pattern = S.pattern;
    const on = Boolean(tile) && S.patternOn && Boolean(pattern);
    hide("#tessTileTerms", !on);
    if (!on) return;
    const own = ownOf(tile.name);
    const laid = applyOwn(pattern, own);
    const items = [];
    for (let index = 0; index < termCount(laid, "weaves"); index += 1) {
      const entry = index === 0 ? laid : laid.extra_weaves[index - 1];
      items.push(["weaves", index, "Weave " + (index + 1), !(entry && entry.settings && entry.settings.wave_on === false)]);
    }
    for (let index = 0; index < termCount(laid, "images"); index += 1) {
      items.push(["images", index, "Image " + (index + 1), Boolean(laid.images[index]) && laid.images[index].enabled !== false]);
    }
    const list = $("#tessTileTermList");
    const shown = JSON.stringify([tile.name, items]);
    if (list && list.dataset.shown !== shown) {
      list.dataset.shown = shown;
      list.replaceChildren(...items.map(([kind, index, word, checked]) => {
        const label = document.createElement("label");
        label.className = "switch-row tess-tile-term";
        const words = document.createElement("span");
        const strong = document.createElement("strong");
        strong.textContent = word;
        words.append(strong);
        const box = document.createElement("input");
        box.type = "checkbox";
        box.setAttribute("role", "switch");
        box.dataset.termKind = kind;
        box.dataset.termIndex = String(index);
        box.checked = checked;
        label.append(words, box);
        return label;
      }));
    }
    const has = Boolean(cleanOwn(own));
    hide("#tessTileOwn", !has);
    hide("#tessTileWallSettings", !has);
  }

  // Each Weave's and Image's choice for one tile as the wall stands now: its
  // own where it has one, else the wall's; all across the wall under Smoothly.
  function tileLaysNow(name) {
    const own = ownOf(name) || {};
    const pick = (kind) => Array.from({ length: Math.max(termCount(S.pattern, kind), own[kind]?.length || 0) }, (_, index) => {
      if (inSmooth(S.job)) return "across";
      const mine = ((Array.isArray(own[kind]) ? own[kind] : [])[index] || {}).lay;
      return LAYS.includes(mine) ? mine : layOf(S.job, kind, index);
    });
    return { weaves: pick("weaves"), images: pick("images") };
  }

  // What Mesh Mode is handed with a tile of a wall laid tile by tile, from
  // the plan on screen, with the tile's choices as they stand, or null.
  function tileHandOver(plan, name, fromTile) {
    // Smooth tiles have no repeat steps. Carry the wall count alone,
    // even if the first fade is added after the tile reaches Mesh Mode.
    if (inSmooth(S.job)) {
      return S.pattern && !S.job.vase ? { skips: smoothSkips(S.pattern, [ownOf(name)]) } : null;
    }
    const steps = plan.lay?.steps
      ? plan.lay.tiles?.[name]?.wall_lay || plan.lay.steps
      : (plan.pattern || (window.claylineWallStudio && S.pattern)) && fromTile;
    if (!steps) return null;
    const handed = { ...copied(steps), ...tileLaysNow(name) };
    const skips = tileSkipsNow();
    if (skips) handed.skips = skips;
    else delete handed.skips;
    return handed;
  }

  // How each one's Skip layers and fades count, as a tile is handed to Mesh
  // Mode with them (requested 2026-12-10), or null where none counts along
  // the wall.
  function tileSkipsNow() {
    if (!countedAlong(S.job, S.pattern)) return null;
    const pick = (kind) => Array.from({ length: termCount(S.pattern, kind) }, (_, index) => skipOf(S.job, kind, index));
    return { weaves: pick("weaves"), images: pick("images") };
  }

  // A Weave or an Image taken off in Mesh Mode's panels, by its button or by
  // Undo or Redo: the choices and every tile's own settings follow the ones
  // that stay (requested 2026-12-09). What it had of them is kept, newest
  // last, so Undo brings them back with it. ``term`` tells it apart.
  const termsTaken = [];
  function termRemoved(kind, index, term = null) {
    const key = kind === "weaves" ? "weave_lays" : "image_lays";
    const skipKey = kind === "weaves" ? "weave_skips" : "image_skips";
    if (!Number.isInteger(index) || index < 0) return;
    const before = JSON.stringify([S.job[key] ?? null, S.job.tile_settings ?? null, S.job[skipKey] ?? null]);
    const lays = laysOf(S.job, kind);
    const skips = skipsOf(S.job, kind);
    const taken = { kind, index, term, lay: lays[index] ?? null, skip: skips[index] ?? null, tiles: {} };
    if (index < lays.length) S.job[key] = lays.filter((_, at) => at !== index);
    if (index < skips.length) S.job[skipKey] = skips.filter((_, at) => at !== index);
    const all = S.job.tile_settings;
    if (all && typeof all === "object") {
      const kept = {};
      Object.entries(all).forEach(([name, own]) => {
        const mine = own && Array.isArray(own[kind]) ? own[kind][index] : null;
        if (mine) taken.tiles[name] = copied(mine);
        const part = own && Array.isArray(own[kind]) ? own[kind].filter((_, at) => at !== index) : null;
        const cleaned = cleanOwn(part ? { ...own, [kind]: part } : own);
        if (cleaned) kept[name] = cleaned;
      });
      S.job.tile_settings = Object.keys(kept).length ? kept : null;
    }
    termsTaken.push(taken);
    termsMoved(key, before, skipKey);
  }

  // A Weave or an Image brought back by Undo or Redo at ``index``: its
  // choice and every tile's own settings for it come back with it, and the
  // others stay with their own (requested 2026-12-09). One nothing was kept
  // for comes back across the wall.
  function termRestored(kind, index, term = null) {
    const key = kind === "weaves" ? "weave_lays" : "image_lays";
    const skipKey = kind === "weaves" ? "weave_skips" : "image_skips";
    if (!Number.isInteger(index) || index < 0) return;
    const at = takenAt(termsTaken, kind, index, term);
    const back = at >= 0 ? termsTaken.splice(at, 1)[0] : null;
    const before = JSON.stringify([S.job[key] ?? null, S.job.tile_settings ?? null, S.job[skipKey] ?? null]);
    // Its Skip layers and fades choice comes back with it (requested 2026-12-10).
    const skips = [...skipsOf(S.job, kind)];
    const skip = back && SKIPS.includes(back.skip) ? back.skip : "tile";
    if (index < skips.length) skips.splice(index, 0, skip);
    else if (skip === "wall") {
      while (skips.length < index) skips.push("tile");
      skips.push(skip);
    }
    if (skips.length !== skipsOf(S.job, kind).length) S.job[skipKey] = skips;
    const lays = [...laysOf(S.job, kind)];
    const lay = back && LAYS.includes(back.lay) ? back.lay : "across";
    if (index < lays.length) lays.splice(index, 0, lay);
    else if (lay === "same") {
      while (lays.length < index) lays.push("across");
      lays.push(lay);
    }
    if (lays.length !== laysOf(S.job, kind).length) S.job[key] = lays;
    const all = { ...(S.job.tile_settings || {}) };
    const names = new Set([...Object.keys(all), ...Object.keys(back ? back.tiles : {})]);
    names.forEach((name) => {
      const own = copied(all[name] || {});
      const part = Array.isArray(own[kind]) ? own[kind] : [];
      const mine = back && back.tiles[name] ? back.tiles[name] : null;
      if (index < part.length) part.splice(index, 0, mine);
      else if (mine) {
        while (part.length < index) part.push(null);
        part.push(mine);
      }
      own[kind] = part;
      const cleaned = cleanOwn(own);
      if (cleaned) all[name] = cleaned;
      else delete all[name];
    });
    S.job.tile_settings = Object.keys(all).length ? all : null;
    termsMoved(key, before, skipKey);
  }

  // Which kept Weave or Image is the one brought back: the newest that was
  // this one at this place, or else the newest taken from this place.
  function takenAt(taken, kind, index, term) {
    for (let at = taken.length - 1; at >= 0; at -= 1) {
      if (taken[at].kind === kind && taken[at].index === index && taken[at].term === term) return at;
    }
    const last = taken.length - 1;
    return last >= 0 && taken[last].kind === kind && taken[last].index === index ? last : -1;
  }

  // The wall is planned again when a choice or a tile's own settings moved;
  // otherwise the pattern's own change plans it.
  function termsMoved(key, before, skipKey) {
    if (JSON.stringify([S.job[key] ?? null, S.job.tile_settings ?? null, S.job[skipKey] ?? null]) === before) return;
    tileCameBack = true;
    if (S.showing) {
      tileCameBack = false;
      changed(true);
    }
  }

  // Mesh Mode hands a wall tile's Weaves and Images back as it leaves them:
  // whatever differs from the wall's is the tile's own (requested 2026-12-09).
  function tileBack(name, base, now, lays) {
    if (!S.pattern || !base || !now || typeof name !== "string" || !name) return;
    const own = ownChanges(base, now, lays);
    if (JSON.stringify(own) === JSON.stringify(cleanOwn(ownOf(name)))) return;
    const all = { ...(S.job.tile_settings || {}) };
    if (own) all[name] = own;
    else delete all[name];
    S.job.tile_settings = Object.keys(all).length ? all : null;
    tileCameBack = true;
    if (S.showing) {
      tileCameBack = false;
      changed(true);
    }
  }

  // What Mesh Mode shows again for a wall tile still on its table: its own
  // settings and its choices, as the wall stands now. Mesh Mode shows the
  // choices only for a tile it was handed the wall's steps with; under
  // Smoothly nothing repeats, so it is handed none.
  function tileOwn(name) {
    return { own: ownOf(name), lay: S.pattern && !inSmooth(S.job) ? tileLaysNow(name) : null };
  }

  let followRing = null;
  // Retain choices made unavailable by a shape only for this wall's edit
  // history. Nothing dormant enters a request, project, estimate or print.
  let heldLayout = {};
  const sizeKeys = ["tile_sizes", "grow_fields", "sizes", "smallest_mm", "smooth_fit"];
  const canSize = (job, mode) => mode === "steps" ? grades(job) : mode === "smooth" ? smooths(job) : true;
  const automaticRows = (job) => triangles(job) || Boolean(SHAPE_EDGES[job.shape]);

  function planLayout(value, key = "shape") {
    const allowed = { shape: SHAPES, brick_kind: BRICK_KINDS, diamond_kind: DIAMOND_KINDS };
    if (!Object.hasOwn(allowed, key) || !allowed[key].includes(value) || value === S.job[key]) return null;
    const job = { ...S.job, [key]: value };
    const held = { ...heldLayout };
    const changes = [];
    const label = (name) => ({
      left:"Left", right:"Right", top:"Top", bottom:"Bottom", cleat:"Cleat", ledge:"Ledge",
      flat:"Flat", line:"One-line", steps:"In steps", smooth:"Smoothly", same:"All the same",
    }[name] ?? String(name));

    // Only restore an untouched automatic value. Choosing a different edge,
    // backing or row count in the meantime always takes precedence.
    function resolve(field, title, constrain) {
      const before = S.job[field];
      const previous = held[field];
      const wanted = previous && previous.applied === before ? previous.wanted : before;
      const result = constrain(wanted);
      job[field] = result;
      if (result === wanted) delete held[field];
      else held[field] = { wanted, applied: result };
      if (result !== before) changes.push({ title, from: label(before), to: label(result),
        restores: Boolean(previous && result === previous.wanted) });
    }
    resolve("design", "Backing", (wanted) => designGreyed(job, wanted) ? "flat" : wanted);
    resolve("stand_on", "Print edge", (wanted) => {
      const edges = triangles(job) ? ["bottom"] : shapeEdges(job)
        || (HANGERS.includes(job.design) ? HANGER_EDGES : null);
      return edges && !edges.includes(wanted) ? edges[0] : wanted;
    });
    resolve("rows", "Rows", (wanted) => {
      if (key === "brick_kind" || !automaticRows(job) || !S.relief) return wanted;
      return squareRows(job) ?? wanted;
    });
    if (held.sizing && job.tile_sizes !== "same") delete held.sizing;
    if (held.sizing && canSize(job, held.sizing.tile_sizes)) {
      Object.assign(job, held.sizing);
      delete held.sizing;
    } else if (!canSize(job, job.tile_sizes)) {
      held.sizing = Object.fromEntries(sizeKeys.map((key) => [key, job[key]]));
      Object.assign(job, { tile_sizes: "same", grow_fields: null, sizes: null, smallest_mm: null, smooth_fit: false });
    }
    if (S.job.tile_sizes !== job.tile_sizes) {
      const places = placesOf(held.sizing || job).length;
      changes.push({ title: "Tile sizes", from: label(S.job.tile_sizes), to: label(job.tile_sizes),
        places, restores: !held.sizing });
    }
    return { key, value, job, held, changes };
  }

  function editorLayout(value, key = "shape") {
    const plan = planLayout(value, key);
    if (!plan || S.saving || S.reading) return;
    recordStep(true);
    const start = ringStart(S.job);
    const oldMode = S.job.tile_sizes;
    S.job = plan.job;
    heldLayout = plan.held;
    if (oldMode !== S.job.tile_sizes) placesLetGo();
    else followRing?.(start);
    showAll();
    changed(true);
    recordStep(true);
  }

  function wallStudioState() {
    const plan = S.plan;
    const job = S.job;
    const ready = view() === "wall" && !S.working && plan?.ok;
    const lay = ready ? layNow() : null;
    return {
      shape: job.shape, rows: job.rows, columns: job.columns, sizing: job.tile_sizes,
      stand: job.stand_on, design: job.design, backing: ready ? plan.facts?.design : null,
      railFit: ready ? smoothRailFit(plan) : null,
      outline: job.outline, fileType: S.fileType, printFiles: S.printFiles,
      patternOn: S.patternOn, patterned: Boolean(S.patternOn && S.pattern),
      customized: Object.keys(job.tile_settings || {}).length,
      conflict: supportConflict(), fileCount: ready ? (lay && sharedFiles(plan)?.files) || plan.facts?.tiles : null,
      tiles: ready ? plan.facts?.tiles : null, held: Object.keys(heldLayout),
      pickSolid: canPickSolid(),
      selected: S.selected?.name, own: Boolean(S.selected && ownOf(S.selected.name)),
      source: S.relief?.name, blank: isBlank(), showing: S.showing, look: S.look,
      busy: S.reading || S.working, deferred: planDeferred, saving: Boolean(S.saving),
      ready: !!ready, error: S.refusal || (!ready && !S.working && plan?.problems?.[0]),
      placements: lay ? { weaves: lay.weaves, images: lay.images } : null,
      requested: [...laysOf(job, "weaves")],
    };
  }

  // A new wall has an editable flat layer. Use the planner's result so
  // supports stay available until the surface changes the clay.
  function hasWallPattern() {
    const actual = S.plan?.request?.pattern === S.pattern ? S.plan?.pattern : S.pattern;
    return Boolean(S.patternOn && actual);
  }

  function supportConflict() {
    return S.printFiles && S.job.supports && S.job.design !== "line" && hasWallPattern();
  }

  function editorWall(kind = "weaves") {
    const { shape, columns, rows, design, stand_on } = S.job;
    const current = !S.working && !S.reading && S.plan;
    const error = current?.problems?.[0] || S.refusal;
    return {
      name: previewWallName(), size: wallSize(), columns, rows, shape, design, stand_on,
      // Retain the last guide during a drag while the next plan is in flight.
      depthGuide: amplitudeMost?.[kind]?.[shownTerms()[kind]] ?? null,
      patternOn: S.patternOn, smooth: inSmooth(S.job),
      supports: Boolean(S.job.supports) && design !== "line",
      reading: S.reading, busy: S.reading || S.surfaceWorking,
      saving: S.saving, blank: isBlank(), requested: [...laysOf(S.job, kind)],
      skip: skipOf(S.job, kind, shownTerms()[kind]),
      skipReason: skipGreyed(S.job),
      decisions: current ? layNow()?.[kind] : null,
      facts: current?.facts, error,
      grid: !error && !S.reading && S.surface?.kind === "grid" ? S.surface.grid : null,
      problem: S.surfaceWorking ? "" : S.surface?.problems?.[0] || S.surface?.words,
    };
  }

  const surfaceEditor = Object.freeze({
    read: editorWall,
    copyMeshSurface,
    drop: take,
    refresh: () => askSurfaceSoon(true),
    closed() {
      if (!S.showing) return;
      if (!threeShowing() && surfaceTimer) dropSurface();
      if (planDeferred) askPlan();
      render();
    },
    layout: editorLayout,
    describeLayout: (value, key) => planLayout(value, key)?.changes ?? [],
    studio: wallStudioState,
    clearSelection,
    look: pickLook,
    commit: () => recordStep(true),
    countLayers(choice, kind = "weaves") {
      const radio = $('input[name="' + TERM_LAYS[kind].skipName + '"][value="' + choice + '"]');
      if (radio && !radio.disabled) radio.click();
      recordStep(true);
    },
    place(choice, kind = "weaves") {
      const radio = $('input[name="' + TERM_LAYS[kind].name + '"][value="' + choice + '"]');
      if (radio && !radio.disabled) {
        // Across is already drawn active during a fallback. Explicitly choosing
        // to keep it must also change the recipe saved with the wall.
        if (radio.checked && layOf(S.job, kind, shownTerms()[kind]) !== choice)
          radio.dispatchEvent(new Event("change", { bubbles: true }));
        else radio.click();
      }
      recordStep(true);
    },
  });

  window.claylineTessellations = Object.freeze({
    surface: surfaceEditor,
    applyOwn,
    smoothSkips,
    open,
    saveAll,
    explain,
    explainGcode: () => explain(ABOUT_PRINT_FILES),
    // The wall file (requested 2026-12-08): Save project and Command-S,
    // the Mac app's answer to a save, the open app.js routes here, and the
    // wall's own status line.
    saveProject,
    projectRevision,
    automationStatus() {
      return {
        name: S.file?.name || (isBlank() ? "Blank wall" : null),
        busy: Boolean(S.reading || S.working || S.surfaceWorking || S.saving || planTimer),
        error: S.refusal || S.plan?.problems?.[0] || null,
        warnings: S.plan?.warnings || [],
        facts: S.plan?.facts || null,
        tiles: S.plan?.tiles?.length ?? null,
      };
    },
    automationSettings: wallSettings,
    automationOpen: take,
    async automationCopy() {
      if (gridFit && !planDeferred && !gridFit.waiting) throw new Error("Wait for the wall to fit.");
      const name = (projectStem(suggestedProjectName()) || "wall") + PROJECT_SUFFIX;
      return { name, blob: await wallFile(wallNow()) };
    },
    projectSaveResult,
    openProject,
    projectStatus,
    folderChosen,
    newBlank,
    shown,
    patternChanged,
    printerChanged,
    // A wall tile's own Weaves and Images, back from Mesh Mode, and what
    // Mesh Mode shows again for it (requested 2026-12-09).
    tileBack,
    tileOwn,
    termRemoved,
    termRestored,
    // Mesh Mode's Images ask these of the wall (requested 2026-12-06).
    imageChosen,
    wallPrintedSize,
    state,
    // The header's Undo and Redo, the keys and the Mac app's Edit menu step
    // through everything done on the wall (requested 2026-12-09), and Mesh
    // Mode says when a change in a panel it has lent has settled.
    undo,
    redo,
    historyState,
    meshSettled: () => wallChangedSoon(false),
    meshReady: () => rebaseSteps(true),
    // The tiles worked out on the page while the point or the ring moves,
    // for the test that pins them to the tile maker's own.
    liveTiles: (job, wall, sizes, grid) => liveTiles(job, wall, sizes, grid),
    // The push under Smoothly, for the test that pins it to the tile maker's.
    smoothField: (job, wall, grid) => smoothField(job, wall, grid),
    // The places where the tiles are biggest (requested 2026-12-08): read,
    // set by the shape tools that make them, and worked out for the tests.
    places: () => placesOf(S.job).map(copyPlace),
    setPlaces,
    placesOn,
    // Every job key's row, for the test that fails when a field of the tile
    // maker's job has none (requested 2026-12-08): "page" for a key the page
    // holds and a wall file carries, or where else the key comes from. With
    // the keys the page holds.
    jobKeys: () => ({
      rows: Object.fromEntries(Object.entries(JOB_KEYS).map(([key, row]) => [key, row.read ? "page" : row.from])),
      held: Object.keys(S.start),
      start: JSON.parse(JSON.stringify(S.start)),
    }),
    // A wall file's job as its reader takes it, laid over Reset's, or the
    // codec's refusal: for the test that writes and reads every key.
    jobFromFile: (sent) => {
      try {
        return { job: jobFromFile(sent, S.start) };
      } catch (error) {
        return { refused: error.code || error.message };
      }
    },
  });

  S.job = markupJob();
  restoreBar();
  if (S.bar.set !== null) S.job.shrinkage_percent = S.bar.set;
  S.start = { ...S.job };
  S.fileType = checked("tessFileType") || "obj";
  S.printFiles = $("#tessPrintFiles").checked;
  S.patternOn = $("#tessPattern").checked;
  wire();
  showAll();
  render();
  wallStepsStart();
  // The mode buttons call shown; this is for a page that opens on the wall.
  if (document.body.dataset.claylineMode === "tessellations") shown(true);
  start();
})();
