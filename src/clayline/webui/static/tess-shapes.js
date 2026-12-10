"use strict";

// Clayline · Tessellations — Draw in Clay's shapes on a wall (requested
// 2026-12-08, docs/plan-size-fields-and-outline-shapes.md, section 8).
//
// One module gives a wall view drawn as SVG the shape making Draw in Clay
// has: Ring (an oval; a circle with Shift), Box and Polygon, dragged out on
// the wall; Space held over a shape puts a frame round it with a grip at each
// corner and a turn grip above it (drag inside to move it, a corner to resize
// it about the opposite corner, the turn grip to turn it); Corner and
// "Round these 4 corners" for boxes and polygons; Mirror, left to right or up
// and down.  The Outline view makes outlines with it, and the Wall view can
// make places for big tiles with the same tools.
//
// A shape is a plain dict, the one docs/plan-size-fields-and-outline-shapes.md
// section 1 gives a place (without the place's reach):
//
//   { kind: "oval" | "box" | "polygon", x, y, w, h, turn, sides, round }
//
// x and y are its middle and w and h its full size across and up before it is
// turned, as shares of the wall's width and height from its bottom left; turn
// is degrees counter-clockwise, applied on the wall in millimetres, so a
// turned box keeps square corners on a wall of any shape.  A polygon has
// `sides` corners on the oval w by h, its first to the right of its middle
// before turning, so it is even-sided when w and h come to the same
// millimetres.  `round` rounds every corner of a box or polygon by that share
// of the most that fits.  clayline.wall_outlines.shape_points draws the same
// line from the same dict, point for point.
//
// A place for big tiles is the same dict with its `reach`, and lies on the
// same line (requested 2026-12-08).  A place may also be a shape laid point by
// point, the Shape tool's, { kind: "shape", x, y, turn, points, smooth }: its
// points are shares of the wall from its bottom left, curved through when
// `smooth`, and turned about x and y; or a dot, { kind: "point", x, y }, which
// is the host's to draw and take hold of.
//
// The module keeps no shapes of its own: the host holds the list (and its
// undo), hands it over on every call, and is told of each finished change.
//
//   const tools = ClaylineTessShapes.create({
//     surface,      the element the wall is drawn in: pointer presses and keys
//                   arrive there, and its box on screen is the wall
//     strip,        an empty element the tool strip and its tray are built in
//     tools,        the strip's tools in order, e.g. ["points", "ring", "box",
//                   "polygon"]; "ring", "box" and "polygon" are the module's,
//                   any other name is the host's own tool and only shown
//     words,        { [tool]: { label, title, hint } } for the host's own tools
//     start,        the tool chosen first (the first in `tools` if left out)
//     wall(),       the wall's [width, height] in millimetres, or null
//     shapes(),     the host's list of shape dicts, never changed here
//     active(),     whether the view shows, so Space and keys are its own
//     free(event),  optional: whether a press in one of the host's own tools
//                   may pick the shape under it (false where the host has
//                   something of its own under the pointer)
//     changed(shapes, step), a finished change, one step to undo
//     live(shapes), the shapes while a drag is under way, not a step; it
//                   may hand back the shapes as it holds them, and the drag
//                   goes on from those
//     redraw(),     draw again (the frame or the shape being made changed)
//     toolChosen(tool), picked(index), hint(words)
//     And, all optional, for the Wall view's places (requested 2026-12-08):
//     label         the strip's name for a screen reader
//     outlines      false when the host draws the shapes at rest itself; the
//                   module then draws only what is under way
//     keepsChoice   true when a press with one of the host's own tools lets go
//                   of the chosen shape only through pick(null)
//     made(shape)   a new shape as the host keeps it (a place adds its Reach)
//     nudged(shape, [dx, dy], far)  the shape an arrow key moves it to
//     units         the page's unit (window.claylineUnits by default): the
//                   tray's Left, Bottom, Width and Height read and take it
//     turnBox       true for a Turn box beside them, in degrees
//                   counter-clockwise (the Outline view's openings,
//                   requested 2026-12-08)
//     words.picked  the line while a shape is chosen; a tool's hint may be a
//                   function, asked each time the line is said
//   });
//   tools.layer(scale)   an SVG group to append over the host's drawing, in
//                        the wall's millimetres with y down: every shape, the
//                        chosen one marked, the frame and grips while Space is
//                        over a shape, the shape being dragged out
//   tools.taken(event)   whether the module took that pointer or key event; a
//                        host listening on the same surface stands aside
//   tools.laying()       whether a shape is being laid point by point
//   tools.tool() / setTool(name) / picked() / pick(index) / sides() / setSides(n)
//   tools.refresh()      the strip and tray follow the shapes and the choice
//   tools.destroy()
//
// The tray holds Left, Bottom, Width and Height for the chosen shape: its
// frame before it is turned, fired, in the page's unit (Width and Height keep
// its left side and bottom where they are; a polygon stays even-sided), then
// Sides, Corner, Round these corners and Mirror.
//
// And, with no host at all: shapePoints(shape, wall), shapeOutline(shape,
// wall) (an SVG path in a drawing that runs down from the top), mirrorShape(
// shape, way), movedBy(shape, dx, dy), frameOf(shape, wall), cornerMost(shape, wall), faint(shapes,
// wall, scale) (a group drawing other shapes and places faintly: a "point"
// place is a dot with its reach dashed round it).
//
// Draw in Clay's own frame rules are used, not copied: draw-core's frameHit
// finds the grip or the inside under the pointer, grabResize gives the scale a
// corner drag asks for, and polygonStroke lays a polygon's corners.

((root, factory) => {
  const core = root.ClaylineDrawCore
    || (typeof module === "object" && typeof require === "function" ? require("./draw-core.js") : null);
  const api = factory(core);
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.ClaylineTessShapes = api;
})(typeof window !== "undefined" ? window : globalThis, (core) => {
  const SVG_SPACE = "http://www.w3.org/2000/svg";
  // The most a curve drawn as straight pieces strays from the curve, as the
  // tile maker draws it (wall_outlines._CHORD_ERROR_MM).
  const CHORD_ERROR_MM = 0.1;
  const KINDS = ["oval", "box", "polygon"];
  // The kinds the module draws and takes hold of: its three, and a shape laid
  // point by point (a place for big tiles, requested 2026-12-08). A host's own
  // kinds in the same list, such as a place that is a dot, are the host's.
  const OWN = [...KINDS, "shape"];
  const owns = (shape) => Boolean(shape && OWN.includes(shape.kind));
  // The fewest corners a shape laid point by point closes with.
  const LEAST_POINTS = 3;
  // Which shape each of the module's tools makes.
  const MAKES = { ring: "oval", box: "box", polygon: "polygon" };
  const LEAST_SIDES = 3;
  const MOST_SIDES = 12;
  // How near a press has to be, in screen pixels, to take hold of a grip, and
  // how far a press has to move to be a drag: Draw in Clay's own.
  const GRIP_PX = core ? core.ANCHOR_PX : 10;
  const DRAG_PX = core ? core.DRAG_PX : 4;
  // How far above its frame the turn grip stands, in screen pixels.
  const TURN_PX = 22;
  // The least a shape can be made, in screen pixels, so a click is never a shape.
  const LEAST_PX = 2;
  // Shift steadies a turn to these steps: twelve to the half turn, as Draw's.
  const TURN_STEP = 15;
  const NUDGE_MM = 1;
  const NUDGE_FAR_MM = 10;
  // Keys typed into a box belong to the box, and Space on a focused button or
  // link presses it, as in Draw in Clay.
  const TYPING = new Set(["INPUT", "TEXTAREA", "SELECT", "OPTION", "BUTTON", "A"]);

  const WORDS = {
    ring: {
      label: "Ring",
      title: "Drag from the middle out to make an oval, or hold Shift for a circle. Where it "
        + "overlaps the outline or another shape they join into one; apart from them it makes "
        + "a part of its own. Hold Space over it later to move, resize or turn it.",
      hint: "Drag from the middle out for an oval, Shift for a circle. Hold Space over a "
        + "shape to move, resize or turn it.",
    },
    box: {
      label: "Box",
      title: "Drag from one corner to the other to make a box, or hold Shift to keep it square. "
        + "Its corners are sharp until you round them. Hold Space over it later to move, resize "
        + "or turn it.",
      hint: "Drag from corner to corner for a box, Shift for a square. Hold Space over a shape "
        + "to move, resize or turn it.",
    },
    polygon: {
      label: "Polygon",
      title: "Drag from the middle out to a corner to make an even-sided shape, aimed where you "
        + "drag, with as many sides as Sides says. Its corners are sharp until you round them. "
        + "Hold Space over it later to move, resize or turn it.",
      hint: "Drag from the middle out to a corner for an even-sided shape. Hold Space over a "
        + "shape to move, resize or turn it.",
    },
    shape: {
      label: "Shape",
      title: "Click to lay each corner of a shape of your own. Click the first corner again, or "
        + "press Enter, to close it; Backspace takes back the last corner and Escape lets it go. "
        + "Hold Space over it later to move, resize or turn it.",
      hint: "Click to lay each corner; click the first one again, or press Enter, to close the "
        + "shape. Escape lets it go.",
    },
  };
  // The chosen shape's frame, typed: one set of words wherever the tools are
  // (requested 2026-12-08). Each is fired, in the wall's own unit.
  const FRAME_FIELDS = [
    ["left", "Left", "How far the chosen shape's left side is from the wall's left edge, after "
      + "firing. A turned shape is measured as it stood before it was turned."],
    ["bottom", "Bottom", "How far the chosen shape's bottom is from the wall's bottom edge, after "
      + "firing. A turned shape is measured as it stood before it was turned."],
    ["width", "Width", "How wide the chosen shape is, after firing, before it is turned. Its left "
      + "side stays where it is. A polygon keeps its sides even, so its height follows."],
    ["height", "Height", "How tall the chosen shape is, after firing, before it is turned. Its "
      + "bottom stays where it is. A polygon keeps its sides even, so its width follows."],
  ];
  const FRAME_NONE = "A shape needs some size: type a number more than 0.";
  const TURN_TITLE = "How far the chosen shape is turned, in degrees, counter-clockwise as the "
    + "wall hangs. Left, Bottom, Width and Height are its frame before it is turned.";
  const SHAPE_FEW = "A shape needs three corners or more: click to lay another, or Escape to let it go.";
  const SHAPE_CROSSES = "This line crosses itself, so it doesn't close round one space. Backspace "
    + "takes back the last corner; Escape lets it go.";
  const SIDES_TITLE = "How many sides a polygon has, three to twelve. More sides means gentler "
    + "corners. Changes the chosen polygon too.";
  const SIDES_ENDS = "A polygon has three to twelve sides, as in Draw in Clay.";
  const CORNER_TITLE ="How round the chosen box's or polygon's corners are, in millimetres. "
    + "Leave it empty for the widest its sides allow; 0 is sharp.";
  const ROUND_TITLE = "Rounds every corner of the chosen box or polygon as wide as its sides allow. "
    + "Type in Corner for less.";
  const ROUND_NONE = "Choose a box or a polygon to round its corners: click it, or hold Space "
    + "over it.";
  // Draw in Clay's own words for the button (draw.js, fixLabel): one shape's
  // every corner is rounded at once, so it names how many.
  const roundLabel = (count) => (count > 1 ? `Round these ${count} corners` : "Round this corner");
  const MIRROR_TITLE = "Lays a mirror image of each shape, or of the chosen one, across the "
    + "middle of the wall: left to right, or up and down. Where it overlaps, they join.";
  const MIRROR_NONE = "Make a shape first: Mirror lays a mirror image of the shapes.";
  const PICKED_WORDS = "Delete takes the chosen shape away; the arrow keys nudge it, Shift for "
    + "ten times as far. Hold Space over it to move, resize or turn it.";
  const roundest = (mm) => `These corners can be ${mmWords(mm)} mm round at most, as far as `
    + "the sides allow.";

  const mmWords = (mm) => (Math.round(mm * 10) / 10).toString();
  const at = (number) => Number(number.toFixed(3));
  const clamp = (value, low, high) => Math.min(high, Math.max(low, value));

  /* ---------- geometry: the same line the tile maker cuts by ------------- */

  // A shape in millimetres on the wall, y up: its middle, its half sizes in
  // its own frame, and its turn in radians.
  function shapeMm(shape, [wide, tall]) {
    return {
      kind: shape.kind,
      cx: Number(shape.x) * wide,
      cy: Number(shape.y) * tall,
      a: (Number(shape.w) * wide) / 2,
      b: (Number(shape.h) * tall) / 2,
      turn: ((Number(shape.turn) || 0) * Math.PI) / 180,
      sides: Math.round(Number(shape.sides) || 6),
      round: clamp(Number(shape.round) || 0, 0, 1),
    };
  }

  // A shape's mm form back to a dict in shares, keeping what it doesn't say.
  function shapeFrom(mm, [wide, tall], keep) {
    let turn = (mm.turn * 180) / Math.PI;
    turn = ((((turn + 180) % 360) + 360) % 360) - 180;
    turn = Math.abs(turn) < 1e-9 ? 0 : Number(turn.toFixed(6));
    // A shape laid point by point has no size of its own: its points say it.
    if (keep.kind === "shape") return { ...keep, x: mm.cx / wide, y: mm.cy / tall, turn };
    return {
      ...keep,
      x: mm.cx / wide,
      y: mm.cy / tall,
      w: (2 * mm.a) / wide,
      h: (2 * mm.b) / tall,
      turn,
    };
  }

  // A shape moved by shares of the wall across and up: a shape laid point by
  // point takes its points with it.
  function movedBy(shape, dx, dy) {
    const moved = { ...shape, x: Number(shape.x) + dx, y: Number(shape.y) + dy };
    if (shape.kind === "shape" && Array.isArray(shape.points)) {
      moved.points = shape.points.map(([x, y]) => [Number(x) + dx, Number(y) + dy]);
    }
    return moved;
  }

  // A shape grown `sx` across and `sy` up in its own frame, about its middle,
  // with its middle then set at `middle` on the wall, in millimetres.
  function rescaled(shape, wall, sx, sy, [cx, cy]) {
    const mm = shapeMm(shape, wall);
    if (shape.kind !== "shape") return shapeFrom({ ...mm, cx, cy, a: mm.a * sx, b: mm.b * sy }, wall, shape);
    const [wide, tall] = wall;
    const points = (Array.isArray(shape.points) ? shape.points : []).map(([x, y]) => [
      (cx + (Number(x) * wide - mm.cx) * sx) / wide,
      (cy + (Number(y) * tall - mm.cy) * sy) / tall,
    ]);
    return { ...shape, x: cx / wide, y: cy / tall, points };
  }

  const turned = (u, v, mm) => [
    mm.cx + u * Math.cos(mm.turn) - v * Math.sin(mm.turn),
    mm.cy + u * Math.sin(mm.turn) + v * Math.cos(mm.turn),
  ];
  // A place on the wall in a shape's own frame, about its middle.
  const unturned = ([x, y], mm) => {
    const dx = x - mm.cx;
    const dy = y - mm.cy;
    return [dx * Math.cos(mm.turn) + dy * Math.sin(mm.turn), -dx * Math.sin(mm.turn) + dy * Math.cos(mm.turn)];
  };

  function arcSteps(radius, sweep) {
    if (radius <= CHORD_ERROR_MM) return Math.max(1, Math.ceil(sweep / (Math.PI / 2)));
    return Math.max(1, Math.ceil(sweep / (2 * Math.acos(1 - CHORD_ERROR_MM / radius))));
  }

  // A box's or polygon's corners in its own frame, unrounded: a polygon's from
  // Draw in Clay's own polygonStroke, on a circle of one, stretched to w by h.
  function ownCorners(mm) {
    if (mm.kind === "box") return [[-mm.a, -mm.b], [mm.a, -mm.b], [mm.a, mm.b], [-mm.a, mm.b]];
    const stroke = core ? core.polygonStroke({ x: 0, y: 0 }, 1, mm.sides, 0) : null;
    const unit = stroke
      ? stroke.pts.map(({ x, y }) => [x, y])
      : Array.from({ length: mm.sides }, (_, i) => [Math.cos((2 * Math.PI * i) / mm.sides), Math.sin((2 * Math.PI * i) / mm.sides)]);
    return unit.map(([x, y]) => [x * mm.a, y * mm.b]);
  }

  // Each corner's angle and the sides beside it, and the largest radius that
  // rounds every corner with each arc taking at most half of each side.
  function cornerRoom(corners) {
    const count = corners.length;
    const room = corners.map((corner, i) => {
      const before = corners[(i - 1 + count) % count];
      const after = corners[(i + 1) % count];
      const tb = [before[0] - corner[0], before[1] - corner[1]];
      const ta = [after[0] - corner[0], after[1] - corner[1]];
      const lb = Math.hypot(...tb);
      const la = Math.hypot(...ta);
      const cos = clamp((tb[0] * ta[0] + tb[1] * ta[1]) / (lb * la), -1, 1);
      const angle = Math.acos(cos);
      return { corner, tb, ta, lb, la, angle, halfTan: Math.tan(angle / 2) };
    });
    const largest = Math.min(...room.map(({ lb, la, halfTan }) => (Math.min(lb, la) / 2) * halfTan));
    return { room, largest };
  }

  // A closed counter-clockwise outline with every corner rounded by `share`
  // of the most that fits: wall_outlines.rounded_corners, step for step.
  function roundedCorners(corners, share) {
    if (!(share > 0) || corners.length < 3) return corners;
    const { room, largest } = cornerRoom(corners);
    const radius = Math.min(share, 1) * largest;
    if (!(radius > 0)) return corners;
    const out = [];
    room.forEach(({ corner, tb, ta, lb, la, angle, halfTan }) => {
      const towardsBefore = [tb[0] / lb, tb[1] / lb];
      const towardsAfter = [ta[0] / la, ta[1] / la];
      const tangent = radius / halfTan;
      const start = [corner[0] + towardsBefore[0] * tangent, corner[1] + towardsBefore[1] * tangent];
      let middle = [towardsBefore[0] + towardsAfter[0], towardsBefore[1] + towardsAfter[1]];
      const long = Math.hypot(...middle);
      middle = [middle[0] / long, middle[1] / long];
      const away = radius / Math.sin(angle / 2);
      const centre = [corner[0] + middle[0] * away, corner[1] + middle[1] * away];
      const sweep = Math.PI - angle;
      const first = Math.atan2(start[1] - centre[1], start[0] - centre[0]);
      const steps = arcSteps(radius, sweep);
      for (let step = 0; step <= steps; step += 1) {
        const t = first + (step * sweep) / steps;
        out.push([centre[0] + radius * Math.cos(t), centre[1] + radius * Math.sin(t)]);
      }
    });
    const xs = out.map(([x]) => x);
    const ys = out.map(([, y]) => y);
    const span = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), 1);
    return out.filter((point, i) => {
      const next = out[(i + 1) % out.length];
      return Math.hypot(next[0] - point[0], next[1] - point[1]) > 1e-9 * span;
    });
  }

  // A closed line smoothly curved through its points: the uniform Catmull-Rom
  // curve wall_outlines.smooth_points cuts by, each piece sampled about every
  // 2 mm and at least eight times.
  function smoothPoints(points) {
    const count = points.length;
    const out = [];
    for (let index = 0; index < count; index += 1) {
      const [p0, p1, p2, p3] = [-1, 0, 1, 2].map((shift) => points[(index + shift + count) % count]);
      const steps = Math.max(8, Math.ceil(Math.hypot(p2[0] - p1[0], p2[1] - p1[1]) / 2));
      for (let step = 0; step < steps; step += 1) {
        const t = step / steps;
        const t2 = t * t;
        const t3 = t2 * t;
        out.push([0, 1].map((axis) => 0.5 * (
          2 * p1[axis]
          + (p2[axis] - p0[axis]) * t
          + (2 * p0[axis] - 5 * p1[axis] + 4 * p2[axis] - p3[axis]) * t2
          + (3 * p1[axis] - p0[axis] - 3 * p2[axis] + p3[axis]) * t3
        )));
      }
    }
    return out;
  }

  function signedArea(points) {
    return points.reduce((sum, [x1, y1], index) => {
      const [x2, y2] = points[(index + 1) % points.length];
      return sum + x1 * y2 - x2 * y1;
    }, 0) / 2;
  }

  // A drawn shape's line in its own frame, about its middle, before turning:
  // its points from the wall's bottom left, curved through when it is smooth.
  function drawnOwn(shape, wall, mm) {
    let drawn = (Array.isArray(shape.points) ? shape.points : [])
      .map(([x, y]) => [Number(x) * wall[0], Number(y) * wall[1]]);
    if (shape.smooth && drawn.length >= 3) drawn = smoothPoints(drawn);
    return drawn.map(([x, y]) => [x - mm.cx, y - mm.cy]);
  }

  // A shape's line in millimetres on the wall, y up, counter-clockwise, as
  // straight pieces within a tenth of a millimetre of it: the points
  // wall_outlines.shape_points gives for the same dict.  A place for big
  // tiles is drawn by the same line (requested 2026-12-08), and a "shape" is
  // one drawn point by point: its points, turned about its middle.
  function shapePoints(shape, wall) {
    const mm = shapeMm(shape, wall);
    if (mm.kind === "shape") {
      const points = drawnOwn(shape, wall, mm).map(([u, v]) => turned(u, v, mm));
      return points.length >= 3 && signedArea(points) < 0 ? points.reverse() : points;
    }
    if (mm.kind === "oval") {
      const radius = Math.max(mm.a, mm.b);
      const ratio = radius > 0 ? Math.max(0, 1 - CHORD_ERROR_MM / radius) : 0;
      let count = ratio < 1 ? Math.max(64, Math.ceil(Math.PI / Math.acos(ratio))) : 64;
      count = 4 * Math.ceil(count / 4);
      return Array.from({ length: count }, (_, i) => {
        const t = (i * 2 * Math.PI) / count;
        return turned(mm.a * Math.cos(t), mm.b * Math.sin(t), mm);
      });
    }
    const corners = ownCorners(mm).map(([u, v]) => turned(u, v, mm));
    return roundedCorners(corners, mm.round);
  }

  // The same line as a path in a drawing that runs down from the top.
  function shapeOutline(shape, wall) {
    const tall = wall[1];
    return `${shapePoints(shape, wall).map(([x, y], i) => `${i ? "L" : "M"}${at(x)} ${at(tall - y)}`).join("")}Z`;
  }

  // The roundest a box's or polygon's corners can be, in millimetres.
  function cornerMost(shape, wall) {
    const mm = shapeMm(shape, wall);
    if (mm.kind !== "box" && mm.kind !== "polygon") return 0;
    return cornerRoom(ownCorners(mm)).largest;
  }

  // A shape's mirror image across the middle of the wall: "across" mirrors it
  // left to right, "up" up and down.  An oval, a box and a polygon are each
  // their own mirror image across their own level middle line, so the mirror
  // image is the same shape turned the other way.  An oval, a box and a
  // polygon of even sides are their own mirror image across their upright
  // middle line too, so left to right they are only turned the other way, and
  // their turn grip stays above them; a polygon of odd sides is the half turn
  // of its own mirror image, so it turns the other way from a half turn.
  // A dot is only moved. A shape laid point by point has its points mirrored
  // and turns the other way.
  function mirrorShape(shape, way) {
    const turn = Number(shape.turn) || 0;
    if (shape.kind === "point") {
      return way === "across" ? { ...shape, x: 1 - Number(shape.x) } : { ...shape, y: 1 - Number(shape.y) };
    }
    if (shape.kind === "shape") {
      const across = way === "across";
      const points = (Array.isArray(shape.points) ? shape.points : [])
        .map(([x, y]) => (across ? [1 - Number(x), Number(y)] : [Number(x), 1 - Number(y)]));
      const moved = across ? { x: 1 - Number(shape.x) } : { y: 1 - Number(shape.y) };
      return { ...shape, ...moved, points, turn: normalTurn(-turn) };
    }
    if (way === "across") {
      const odd = shape.kind === "polygon" && Math.round(Number(shape.sides) || 6) % 2 === 1;
      return { ...shape, x: 1 - Number(shape.x), turn: normalTurn(odd ? 180 - turn : -turn) };
    }
    return { ...shape, y: 1 - Number(shape.y), turn: normalTurn(-turn) };
  }
  const normalTurn = (turn) => {
    const wrapped = ((((turn + 180) % 360) + 360) % 360) - 180;
    return Math.abs(wrapped) < 1e-9 ? 0 : Number(wrapped.toFixed(6));
  };

  // The frame Space puts round a shape: its box in its own frame, as
  // draw-core's frames are made, with the corners and the turn grip set on
  // the wall.  `lift` is how far above the frame the turn grip stands, in mm.
  function frameOf(shape, wall, lift = 0) {
    const mm = shapeMm(shape, wall);
    let own;
    if (mm.kind === "oval") own = [[-mm.a, -mm.b], [mm.a, mm.b]];
    else if (mm.kind === "shape") own = drawnOwn(shape, wall, mm);
    else own = ownCorners(mm);
    if (!own.length) own = [[0, 0]];
    const us = own.map(([u]) => u);
    const vs = own.map(([, v]) => v);
    const minX = Math.min(...us);
    const maxX = Math.max(...us);
    const minY = Math.min(...vs);
    const maxY = Math.max(...vs);
    const corners = [
      { x: minX, y: minY }, { x: maxX, y: minY },
      { x: maxX, y: maxY }, { x: minX, y: maxY },
    ];
    return {
      mm,
      own: { minX, minY, maxX, maxY, center: { x: (minX + maxX) / 2, y: (minY + maxY) / 2 }, corners },
      corners: corners.map(({ x, y }) => turned(x, y, mm)),
      turnGrip: turned((minX + maxX) / 2, maxY + lift, mm),
      topMiddle: turned((minX + maxX) / 2, maxY, mm),
    };
  }

  // Whether a closed line crosses itself: two of its sides that are not
  // neighbours cross.
  function crossesItself(points) {
    const count = points.length;
    const side = (a, b, c) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
    const cross = (a, b, c, d) => {
      const one = side(c, d, a);
      const two = side(c, d, b);
      const three = side(a, b, c);
      const four = side(a, b, d);
      return one * two < 0 && three * four < 0;
    };
    for (let i = 0; i < count; i += 1) {
      for (let j = i + 2; j < count; j += 1) {
        if (i === 0 && j === count - 1) continue;
        if (cross(points[i], points[(i + 1) % count], points[j], points[(j + 1) % count])) return true;
      }
    }
    return false;
  }

  // Whether a place on the wall lies inside a closed line of points.
  function inside([x, y], points) {
    let within = false;
    for (let i = 0, j = points.length - 1; i < points.length; j = i, i += 1) {
      const [xi, yi] = points[i];
      const [xj, yj] = points[j];
      if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) within = !within;
    }
    return within;
  }

  function svg(tag, marks = {}) {
    const drawing = document.createElementNS(SVG_SPACE, tag);
    Object.entries(marks).forEach(([name, value]) => drawing.setAttribute(name, String(value)));
    return drawing;
  }

  // Other shapes and places, faint: what the other view has made.  A place
  // that is a point is a dot with its reach dashed round it.
  function faint(shapes, wall, scale) {
    const group = svg("g", { class: "tess-shapes-faint" });
    const tall = wall[1];
    (shapes || []).forEach((shape) => {
      if (!shape) return;
      if (shape.kind === "point") {
        const x = Number(shape.x) * wall[0];
        const y = tall - Number(shape.y) * tall;
        if (Number(shape.reach) > 0) {
          group.append(svg("circle", { class: "tess-place-reach", cx: at(x), cy: at(y), r: at(Number(shape.reach) * wall[0]) }));
        }
        group.append(svg("circle", { class: "tess-place-dot", cx: at(x), cy: at(y), r: at(scale > 0 ? 4 / scale : wall[0] / 150) }));
        return;
      }
      if (!owns(shape) || shapePoints(shape, wall).length < LEAST_POINTS) return;
      group.append(svg("path", { class: "tess-shape is-faint", d: shapeOutline(shape, wall) }));
    });
    return group;
  }

  /* ---------- the tools, on a host's wall view ---------------------------- */

  function create(host) {
    const order = Array.isArray(host.tools) && host.tools.length ? host.tools : ["ring", "box", "polygon"];
    const state = {
      tool: order.includes(host.start) ? host.start : order[0],
      picked: null,
      sides: 6,
      space: false,
      hover: null, // while Space is held: { index, grip } under the pointer
      cursor: null, // where the pointer last was over the wall, on screen
      gesture: null,
      note: "",
      drawing: null, // a shape being laid point by point: its corners on the wall, mm
    };
    // The host may draw its shapes itself, with the module drawing only what
    // is under way (a shape dragged out or laid, the frame and its grips).
    const drawsShapes = host.outlines !== false;
    const unitsNow = () => host.units || (typeof window === "object" ? window.claylineUnits : null) || null;
    let destroyed = false;
    const shapesNow = () => (typeof host.shapes === "function" ? host.shapes() || [] : []);
    const wallNow = () => (typeof host.wall === "function" ? host.wall() : null);
    const isActive = () => (typeof host.active === "function" ? Boolean(host.active()) : true);
    const call = (name, ...args) => (typeof host[name] === "function" ? host[name](...args) : undefined);
    const taken = new WeakSet();
    const take = (event) => {
      taken.add(event);
      try {
        event.claylineShapeTaken = true;
      } catch {
        // A frozen event is still in the set.
      }
    };

    // The strip: one button a tool, then the tray of what the tools take.
    const strip = host.strip;
    const nav = document.createElement("nav");
    nav.className = "unit-switch tess-shape-tools";
    nav.setAttribute("aria-label", host.label || "Outline tools");
    const buttons = {};
    order.forEach((name) => {
      const words = { ...(WORDS[name] || {}), ...((host.words && host.words[name]) || {}) };
      const button = document.createElement("button");
      button.setAttribute("type", "button");
      button.setAttribute("data-tess-shape-tool", name);
      button.setAttribute("aria-pressed", "false");
      if (words.title) button.setAttribute("title", words.title);
      button.textContent = words.label || name;
      button.addEventListener("click", () => setTool(name));
      buttons[name] = button;
      nav.append(button);
    });
    const tray = document.createElement("div");
    tray.className = "tess-shape-tray";
    const field = (key, label, title, attrs) => {
      const wrap = document.createElement("label");
      wrap.className = "compact-field tess-shape-field";
      wrap.setAttribute("data-tess-shape-field", key);
      wrap.setAttribute("title", title);
      const span = document.createElement("span");
      span.textContent = label;
      const input = document.createElement("input");
      Object.entries(attrs).forEach(([name, value]) => input.setAttribute(name, value));
      wrap.append(span, input);
      return { wrap, input };
    };
    const sidesField = field("sides", "Sides", SIDES_TITLE, { type: "number", min: "3", max: "12", step: "1", value: "6" });
    const unitWord = () => (unitsNow() && typeof unitsNow().label === "function" ? unitsNow().label() : "mm");
    const frameFields = FRAME_FIELDS.map(([key, label, title]) => {
      const one = field(key, `${label} (${unitWord()})`, title, { type: "number", step: "any" });
      one.key = key;
      one.label = label;
      return one;
    });
    // Corner reads and takes the page's unit, like the four boxes beside it,
    // so its label and its number agree in inches too.
    const cornerField = field("corner", `Corner (${unitWord()})`, CORNER_TITLE, { type: "number", min: "0", step: "0.5", placeholder: "Widest" });
    // The chosen shape's turn, typed, where the host asks for it.
    const turnField = host.turnBox ? field("turn", "Turn (°)", TURN_TITLE, { type: "number", step: "any" }) : null;
    const action = (key, label, title) => {
      const button = document.createElement("button");
      button.className = "secondary-button compact-button tess-shape-action";
      button.setAttribute("type", "button");
      button.setAttribute("data-tess-shape-action", key);
      button.setAttribute("title", title);
      button.textContent = label;
      return button;
    };
    const roundButton = action("round", roundLabel(4), ROUND_TITLE);
    const mirrorButton = action("mirror", "Mirror", MIRROR_TITLE);
    mirrorButton.setAttribute("aria-haspopup", "menu");
    mirrorButton.setAttribute("aria-expanded", "false");
    const mirrorMenu = document.createElement("div");
    mirrorMenu.className = "tess-shape-menu";
    mirrorMenu.setAttribute("role", "menu");
    mirrorMenu.hidden = true;
    [["across", "Left to right"], ["up", "Up and down"]].forEach(([way, label]) => {
      const item = document.createElement("button");
      item.setAttribute("type", "button");
      item.setAttribute("role", "menuitem");
      item.setAttribute("data-tess-shape-mirror", way);
      item.textContent = label;
      item.addEventListener("click", () => {
        mirrorMenu.hidden = true;
        mirrorButton.setAttribute("aria-expanded", "false");
        mirror(way);
      });
      mirrorMenu.append(item);
    });
    const mirrorWrap = document.createElement("div");
    mirrorWrap.className = "tess-shape-menu-wrap";
    mirrorWrap.append(mirrorButton, mirrorMenu);
    tray.append(
      ...frameFields.map((one) => one.wrap),
      ...(turnField ? [turnField.wrap] : []),
      sidesField.wrap,
      cornerField.wrap,
      roundButton,
      mirrorWrap,
    );
    if (strip) strip.replaceChildren(nav, tray);

    function pickedShape() {
      const shapes = shapesNow();
      return state.picked !== null && shapes[state.picked] ? shapes[state.picked] : null;
    }

    function hintNow() {
      if (state.note) return state.note;
      if (state.drawing) return (WORDS.shape || {}).hint || "";
      if (pickedShape()) return (host.words && host.words.picked) || PICKED_WORDS;
      const words = { ...(WORDS[state.tool] || {}), ...((host.words && host.words[state.tool]) || {}) };
      return (typeof words.hint === "function" ? words.hint() : words.hint) || "";
    }

    function refresh() {
      order.forEach((name) => {
        const on = name === state.tool;
        buttons[name].classList.toggle("is-active", on);
        buttons[name].setAttribute("aria-pressed", on ? "true" : "false");
      });
      const chosen = pickedShape();
      const wall = wallNow();
      const polygon = state.tool === "polygon" || (chosen && chosen.kind === "polygon");
      sidesField.wrap.hidden = !polygon;
      const shownSides = chosen && chosen.kind === "polygon" ? chosen.sides : state.sides;
      if (document.activeElement !== sidesField.input) sidesField.input.value = String(shownSides);
      const cornered = Boolean(chosen && (chosen.kind === "box" || chosen.kind === "polygon") && wall);
      cornerField.wrap.hidden = !cornered;
      roundButton.hidden = !cornered && state.tool !== "box" && state.tool !== "polygon";
      roundButton.disabled = !cornered;
      roundButton.setAttribute("title", cornered ? ROUND_TITLE : ROUND_NONE);
      // As many corners as the chosen shape has, or the one the tool makes.
      const cornerCount = (kind, sides) => (kind === "polygon" ? sides : 4);
      const counted = cornered
        ? cornerCount(chosen.kind, chosen.sides)
        : cornerCount(state.tool === "polygon" ? "polygon" : "box", state.sides);
      const label = roundLabel(counted);
      if (roundButton.textContent !== label) roundButton.textContent = label;
      // The chosen shape's frame before it is turned, in the wall's unit.
      const framed = Boolean(chosen && owns(chosen) && wall) && !state.drawing;
      const frame = framed ? frameOf(chosen, wall) : null;
      const unit = unitsNow();
      const inches = unitWord() === "in";
      const shown = (mm) => {
        const number = unit && typeof unit.fromMm === "function" ? unit.fromMm(mm) : mm;
        return String(Number(number.toFixed(inches ? 3 : 1)));
      };
      const cornerWords = `Corner (${unitWord()})`;
      if (cornerField.wrap.firstChild && cornerField.wrap.firstChild.textContent !== cornerWords) {
        cornerField.wrap.firstChild.textContent = cornerWords;
      }
      cornerField.input.step = inches ? "any" : "0.5";
      if (cornered && document.activeElement !== cornerField.input) {
        const radius = (Number(chosen.round) || 0) * cornerMost(chosen, wall);
        cornerField.input.value = radius > 0 ? (inches ? shown(radius) : mmWords(radius)) : "0";
      }
      frameFields.forEach((one) => {
        one.wrap.hidden = !framed;
        const words = `${one.label} (${unitWord()})`;
        const span = one.wrap.firstChild;
        if (span && span.textContent !== words) span.textContent = words;
        if (!frame || document.activeElement === one.input) return;
        const { minX, minY, maxX, maxY } = frame.own;
        const mm = { left: frame.mm.cx + minX, bottom: frame.mm.cy + minY, width: maxX - minX, height: maxY - minY }[one.key];
        const value = Number.isFinite(mm) ? shown(mm) : "";
        if (one.input.value !== value) one.input.value = value;
      });
      if (turnField) {
        turnField.wrap.hidden = !framed;
        if (framed && document.activeElement !== turnField.input) {
          const value = String(Number((Number(chosen.turn) || 0).toFixed(1)));
          if (turnField.input.value !== value) turnField.input.value = value;
        }
      }
      const any = shapesNow().length > 0;
      mirrorButton.disabled = !any;
      mirrorButton.setAttribute("title", any ? MIRROR_TITLE : MIRROR_NONE);
      if (!any) mirrorMenu.hidden = true;
      call("hint", hintNow());
    }

    function setTool(name) {
      if (!order.includes(name)) return;
      state.tool = name;
      state.note = "";
      state.gesture = null;
      state.drawing = null;
      refresh();
      call("toolChosen", name);
      call("redraw");
    }

    function pick(index) {
      const shapes = shapesNow();
      const next = Number.isInteger(index) && shapes[index] ? index : null;
      if (next === state.picked) return;
      state.picked = next;
      state.note = "";
      refresh();
      call("picked", next);
      call("redraw");
    }

    // A finished change: the host keeps it as one step.
    function commit(shapes, step, picked = state.picked) {
      state.picked = Number.isInteger(picked) && shapes[picked] ? picked : null;
      call("changed", shapes, step);
      refresh();
      call("picked", state.picked);
    }

    function setSides(count) {
      const sides = Math.round(Number(count));
      if (!(sides >= LEAST_SIDES && sides <= MOST_SIDES)) return false;
      state.sides = sides;
      const chosen = pickedShape();
      if (chosen && chosen.kind === "polygon" && chosen.sides !== sides) {
        const shapes = shapesNow().map((shape, i) => (i === state.picked ? { ...shape, sides } : shape));
        commit(shapes, "sides");
      } else {
        refresh();
      }
      return true;
    }

    function setCorner(radius, roundestAsked = false) {
      const chosen = pickedShape();
      const wall = wallNow();
      if (!chosen || chosen.kind === "oval" || !wall) return;
      const most = cornerMost(chosen, wall);
      let share = roundestAsked ? 1 : clamp(radius / most, 0, 1);
      if (!(most > 0) || !Number.isFinite(share)) share = 0;
      state.note = !roundestAsked && radius > most + 1e-9 ? roundest(most) : "";
      const round = Number(share.toFixed(6));
      if (Math.abs((Number(chosen.round) || 0) - round) < 1e-9) {
        refresh();
        return;
      }
      commit(shapesNow().map((shape, i) => (i === state.picked ? { ...shape, round } : shape)), "round");
    }

    // The chosen shape's frame typed: Left and Bottom move it, Width and
    // Height resize it keeping its left side and bottom where they are.
    function reframe(key, mm) {
      const chosen = pickedShape();
      const wall = wallNow();
      if (!chosen || !owns(chosen) || !wall) return;
      const frame = frameOf(chosen, wall);
      const { minX, minY, maxX, maxY } = frame.own;
      const { cx, cy } = frame.mm;
      let next;
      if (key === "left" || key === "bottom") {
        const dx = key === "left" ? mm - (cx + minX) : 0;
        const dy = key === "bottom" ? mm - (cy + minY) : 0;
        if (Math.abs(dx) < 1e-9 && Math.abs(dy) < 1e-9) {
          refresh();
          return;
        }
        next = chosen.kind === "shape"
          ? movedBy(chosen, dx / wall[0], dy / wall[1])
          : shapeFrom({ ...frame.mm, cx: cx + dx, cy: cy + dy }, wall, chosen);
      } else {
        const wide = maxX - minX;
        const tall = maxY - minY;
        const was = key === "width" ? wide : tall;
        if (!(mm > 0) || !(was > 0)) {
          state.note = FRAME_NONE;
          refresh();
          return;
        }
        if (Math.abs(mm - was) < 1e-9) {
          refresh();
          return;
        }
        let sx = key === "width" ? mm / wide : 1;
        let sy = key === "height" ? mm / tall : 1;
        if (chosen.kind === "polygon") {
          sx = key === "width" ? sx : sy;
          sy = sx;
        }
        next = rescaled(chosen, wall, sx, sy, [cx + minX - minX * sx, cy + minY - minY * sy]);
      }
      state.note = "";
      commit(shapesNow().map((shape, i) => (i === state.picked ? next : shape)), key === "left" || key === "bottom" ? "move" : "resize");
    }
    // A turn typed turns the chosen shape about its middle, as one step.
    turnField?.input.addEventListener("change", () => {
      const chosen = pickedShape();
      const typed = turnField.input.value.trim();
      const number = Number(typed);
      if (!chosen || !owns(chosen) || typed === "" || !Number.isFinite(number)) {
        refresh();
        return;
      }
      const turn = normalTurn(number);
      if (Math.abs((Number(chosen.turn) || 0) - turn) < 1e-9) {
        refresh();
        return;
      }
      state.note = "";
      commit(shapesNow().map((shape, i) => (i === state.picked ? { ...shape, turn } : shape)), "turn");
    });
    frameFields.forEach((one) => {
      one.input.addEventListener("change", () => {
        const typed = one.input.value.trim();
        const number = Number(typed);
        if (typed === "" || !Number.isFinite(number)) {
          refresh();
          return;
        }
        const unit = unitsNow();
        reframe(one.key, unit && typeof unit.toMm === "function" ? unit.toMm(number) : number);
      });
    });

    // Mirror images of the chosen shape, or of every shape, laid beside them.
    function mirror(way) {
      const shapes = shapesNow();
      if (!shapes.length) return;
      const source = pickedShape() ? [pickedShape()] : shapes;
      const made = source.map((shape) => mirrorShape(shape, way));
      state.note = "";
      commit([...shapes, ...made], "mirror", pickedShape() ? shapes.length : null);
    }

    // A number past either end is taken to that end, as Draw in Clay's Sides
    // box takes it, and the line says so; anything else puts the box back.
    sidesField.input.addEventListener("change", () => {
      const typed = Math.round(Number(sidesField.input.value));
      if (Number.isFinite(typed) && sidesField.input.value.trim() !== "") {
        const kept = clamp(typed, LEAST_SIDES, MOST_SIDES);
        state.note = kept !== typed ? SIDES_ENDS : "";
        sidesField.input.value = String(kept);
        setSides(kept);
        return;
      }
      sidesField.input.value = String(pickedShape() && pickedShape().kind === "polygon" ? pickedShape().sides : state.sides);
    });
    // Empty is the widest, as Draw in Clay's Corner box reads it.
    cornerField.input.addEventListener("change", () => {
      const typed = cornerField.input.value.trim();
      if (typed === "") {
        setCorner(Infinity, true);
        return;
      }
      const number = Number(typed);
      if (!(number >= 0)) {
        refresh();
        return;
      }
      const unit = unitsNow();
      setCorner(unit && typeof unit.toMm === "function" ? unit.toMm(number) : number);
    });
    roundButton.addEventListener("click", () => setCorner(Infinity, true));
    mirrorButton.addEventListener("click", () => {
      if (mirrorButton.disabled) return;
      mirrorMenu.hidden = !mirrorMenu.hidden;
      mirrorButton.setAttribute("aria-expanded", mirrorMenu.hidden ? "false" : "true");
    });
    // The menu closes on a click anywhere else, or Escape, as Start from's does.
    const closeMirror = () => {
      mirrorMenu.hidden = true;
      mirrorButton.setAttribute("aria-expanded", "false");
    };
    const onElsewhere = (event) => {
      const target = event.target;
      if (!mirrorMenu.hidden && target && !mirrorWrap.contains(target)) closeMirror();
    };
    mirrorMenu.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      closeMirror();
      mirrorButton.focus?.();
    });

    /* ---------- pointer and keys ---------------------------------------- */

    const surface = host.surface;
    // Where a press is on the wall, in millimetres from its bottom left, and
    // how many screen pixels a millimetre takes.  Never kept on the wall: a
    // shape may hang off it, and only its part on the wall counts.
    function place(event) {
      const wall = wallNow();
      const box = surface.getBoundingClientRect();
      if (!wall || !(box.width > 0 && box.height > 0)) return null;
      const [wide, tall] = wall;
      return {
        x: ((event.clientX - box.left) / box.width) * wide,
        y: (1 - (event.clientY - box.top) / box.height) * tall,
        scale: box.width / wide,
        client: [event.clientX, event.clientY],
      };
    }

    // The shape whose inside a place is in, the topmost first.
    function shapeUnder(p) {
      const wall = wallNow();
      const shapes = shapesNow();
      for (let i = shapes.length - 1; i >= 0; i -= 1) {
        if (owns(shapes[i]) && inside([p.x, p.y], shapePoints(shapes[i], wall))) return i;
      }
      return null;
    }

    // What Space finds under the pointer: the chosen shape's grips first, then
    // any shape's turn grip or corner grip, then insides, topmost first, as
    // draw-core's grab finds them.
    function grabTarget(p) {
      const wall = wallNow();
      const shapes = shapesNow();
      const grip = GRIP_PX / p.scale;
      const lift = TURN_PX / p.scale;
      const looked = shapes.map((_, i) => i).reverse().filter((i) => owns(shapes[i]));
      if (state.picked !== null && owns(shapes[state.picked])) looked.unshift(state.picked);
      let interior = null;
      for (const i of looked) {
        const frame = frameOf(shapes[i], wall, lift);
        if (Math.hypot(p.x - frame.turnGrip[0], p.y - frame.turnGrip[1]) <= grip) return { index: i, grip: "turn" };
        const [u, v] = unturned([p.x, p.y], frame.mm);
        const hit = core
          ? core.frameHit(frame.own, { x: u, y: v }, grip, 0)
          : (u >= frame.own.minX && u <= frame.own.maxX && v >= frame.own.minY && v <= frame.own.maxY ? { grip: null } : null);
        if (!hit) continue;
        if (hit.grip !== null) return { index: i, grip: hit.grip };
        if (!interior && inside([p.x, p.y], shapePoints(shapes[i], wall))) interior = { index: i, grip: null };
      }
      return interior;
    }

    // A grab's shape from where it started.
    function grabbed(g, p, shiftKey) {
      const wall = wallNow();
      const base = g.base;
      const mm = shapeMm(base, wall);
      if (g.grip === null) {
        if (base.kind === "shape") return movedBy(base, (p.x - g.from.x) / wall[0], (p.y - g.from.y) / wall[1]);
        return shapeFrom({ ...mm, cx: mm.cx + p.x - g.from.x, cy: mm.cy + p.y - g.from.y }, wall, base);
      }
      if (g.grip === "turn") {
        const was = Math.atan2(g.from.y - mm.cy, g.from.x - mm.cx);
        const now = Math.atan2(p.y - mm.cy, p.x - mm.cx);
        let turn = mm.turn + now - was;
        if (shiftKey) turn = (Math.round(((turn * 180) / Math.PI) / TURN_STEP) * TURN_STEP * Math.PI) / 180;
        return shapeFrom({ ...mm, turn }, wall, base);
      }
      // A corner: resized about the opposite corner in the shape's own frame.
      // A polygon always keeps its sides even, a ring and a box only with Shift.
      const frame = frameOf(base, wall);
      const [u, v] = unturned([p.x, p.y], mm);
      const uniform = base.kind === "polygon" || Boolean(shiftKey);
      const scale = core
        ? core.grabResize(frame.own, g.grip, { x: u, y: v }, { uniform, min: LEAST_PX / p.scale })
        : null;
      if (!scale) return base;
      const { anchor, sx, sy } = scale;
      const middle = [anchor.x + (0 - anchor.x) * sx, anchor.y + (0 - anchor.y) * sy];
      const [cx, cy] = turned(middle[0], middle[1], mm);
      if (base.kind === "shape") return rescaled(base, wall, sx, sy, [cx, cy]);
      return shapeFrom({ ...mm, cx, cy, a: mm.a * sx, b: mm.b * sy }, wall, base);
    }

    // The shape a drag with one of the module's tools describes.
    function madeShape(g, shiftKey) {
      const wall = wallNow();
      const kind = MAKES[g.tool];
      const least = LEAST_PX / g.scale;
      const dx = g.b.x - g.a.x;
      const dy = g.b.y - g.a.y;
      let mm;
      if (kind === "oval") {
        const radius = Math.hypot(dx, dy);
        mm = shiftKey
          ? { kind, cx: g.a.x, cy: g.a.y, a: radius, b: radius, turn: 0 }
          : { kind, cx: g.a.x, cy: g.a.y, a: Math.max(Math.abs(dx), least), b: Math.max(Math.abs(dy), least), turn: 0 };
      } else if (kind === "box") {
        let [ex, ey] = [dx, dy];
        if (shiftKey) {
          const side = Math.max(Math.abs(dx), Math.abs(dy));
          ex = dx < 0 ? -side : side;
          ey = dy < 0 ? -side : side;
        }
        mm = {
          kind,
          cx: g.a.x + ex / 2,
          cy: g.a.y + ey / 2,
          a: Math.max(Math.abs(ex), least) / 2,
          b: Math.max(Math.abs(ey), least) / 2,
          turn: 0,
        };
      } else {
        const radius = Math.hypot(dx, dy);
        let turn = Math.atan2(dy, dx);
        if (shiftKey) turn = (Math.round(((turn * 180) / Math.PI) / TURN_STEP) * TURN_STEP * Math.PI) / 180;
        mm = { kind, cx: g.a.x, cy: g.a.y, a: radius, b: radius, turn };
      }
      const keep = kind === "polygon" ? { kind, sides: state.sides, round: 0 } : kind === "box" ? { kind, round: 0 } : { kind };
      return shapeFrom(mm, wall, keep);
    }

    // A new shape as the host keeps it: a host may add what it carries, such
    // as a place's Reach.
    const keptNew = (shape) => call("made", shape) || shape;

    // A shape laid point by point: each click lays a corner; the first corner
    // clicked again, or the last one clicked twice, closes it.
    function layCorner(p) {
      const drawing = state.drawing;
      if (!drawing) {
        state.drawing = { points: [[p.x, p.y]] };
        state.note = "";
        refresh();
        call("redraw");
        return;
      }
      const grip = GRIP_PX / p.scale;
      const near = ([x, y]) => Math.hypot(p.x - x, p.y - y) <= grip;
      const last = drawing.points[drawing.points.length - 1];
      if (drawing.points.length >= LEAST_POINTS && (near(drawing.points[0]) || near(last))) {
        closeShape();
        return;
      }
      if (near(last)) return;
      drawing.points.push([p.x, p.y]);
      state.note = "";
      refresh();
      call("redraw");
    }

    function closeShape() {
      const drawing = state.drawing;
      const wall = wallNow();
      if (!drawing || !wall) return;
      if (drawing.points.length < LEAST_POINTS || crossesItself(drawing.points)) {
        state.note = drawing.points.length < LEAST_POINTS ? SHAPE_FEW : SHAPE_CROSSES;
        refresh();
        return;
      }
      state.drawing = null;
      const xs = drawing.points.map(([x]) => x);
      const ys = drawing.points.map(([, y]) => y);
      const made = keptNew({
        kind: "shape",
        x: (Math.min(...xs) + Math.max(...xs)) / 2 / wall[0],
        y: (Math.min(...ys) + Math.max(...ys)) / 2 / wall[1],
        turn: 0,
        points: drawing.points.map(([x, y]) => [x / wall[0], y / wall[1]]),
        smooth: false,
      });
      const shapes = [...shapesNow(), made];
      state.note = "";
      commit(shapes, "make", shapes.length - 1);
      call("redraw");
    }

    function onDown(event) {
      if (event.button > 0 || state.gesture || !isActive()) return;
      const p = place(event);
      if (!p) return;
      if (state.space) {
        const target = grabTarget(p);
        if (!target) return;
        take(event);
        state.picked = target.index;
        state.note = "";
        state.gesture = {
          kind: "grab",
          index: target.index,
          grip: target.grip,
          base: { ...shapesNow()[target.index] },
          from: { x: p.x, y: p.y },
          client: p.client,
          moved: false,
          shapes: shapesNow(),
        };
        capture(event);
        refresh();
        call("picked", state.picked);
        call("redraw");
        return;
      }
      if (state.tool === "shape") {
        take(event);
        surface.focus?.();
        event.preventDefault?.();
        layCorner(p);
        return;
      }
      if (MAKES[state.tool]) {
        take(event);
        state.gesture = {
          kind: "make",
          tool: state.tool,
          a: { x: p.x, y: p.y },
          b: { x: p.x, y: p.y },
          scale: p.scale,
          client: p.client,
          moved: false,
          under: shapeUnder(p),
          shiftKey: Boolean(event.shiftKey),
        };
        capture(event);
        return;
      }
      // One of the host's own tools: a press on a shape picks it, where the
      // host has nothing of its own under the pointer.
      const under = shapeUnder(p);
      if (under !== null && typeof host.free === "function" && host.free(event)) {
        take(event);
        state.gesture = { kind: "pick", index: under };
        return;
      }
      // A host may keep its choice, letting go only when it chooses something else.
      if (state.picked !== null && !host.keepsChoice) pick(null);
    }

    function capture(event) {
      try {
        surface.setPointerCapture?.(event.pointerId);
      } catch {
        // A pointer the page no longer has: the drag still follows it here.
      }
      surface.focus?.();
      event.preventDefault?.();
    }

    // The frame Space shows under the pointer, found again where it is.
    function hoverAt(p) {
      const target = p ? grabTarget(p) : null;
      const same = (target && state.hover && target.index === state.hover.index && target.grip === state.hover.grip)
        || (!target && !state.hover);
      state.hover = target;
      if (!same) call("redraw");
    }

    function onMove(event) {
      const g = state.gesture;
      const p = place(event);
      // Where the pointer rests, so Space pressed over a shape frames it at
      // once, as Draw in Clay's does, without a move to find it.
      state.cursor = { clientX: event.clientX, clientY: event.clientY };
      if (!g) {
        if (!state.space || !p || !isActive()) return;
        hoverAt(p);
        return;
      }
      if (g.kind === "pick" || !p) {
        if (g.kind === "pick") take(event);
        return;
      }
      take(event);
      if (!g.moved && Math.hypot(p.client[0] - g.client[0], p.client[1] - g.client[1]) < DRAG_PX) return;
      g.moved = true;
      if (g.kind === "grab") {
        const next = g.shapes.map((shape, i) => (i === g.index ? grabbed(g, p, event.shiftKey) : shape));
        // A host may hold the shapes back (the Wall view keeps a place on the
        // wall); the drag then goes on from what it holds.
        const held = call("live", next);
        g.live = Array.isArray(held) ? held : next;
        call("redraw");
        return;
      }
      // Making a shape: Space carries it at the size it has.
      if (state.space && g.last) {
        const dx = p.x - g.last.x;
        const dy = p.y - g.last.y;
        g.a = { x: g.a.x + dx, y: g.a.y + dy };
      }
      g.b = { x: p.x, y: p.y };
      g.last = { x: p.x, y: p.y };
      g.shiftKey = Boolean(event.shiftKey);
      call("redraw");
    }

    function onUp(event, keep = true) {
      const g = state.gesture;
      if (!g) return;
      take(event);
      state.gesture = null;
      try {
        surface.releasePointerCapture?.(event.pointerId);
      } catch {
        // Already let go.
      }
      if (g.kind === "pick") {
        if (keep) pick(g.index);
        return;
      }
      if (g.kind === "grab") {
        if (keep && g.moved && g.live) {
          commit(g.live, g.grip === null ? "move" : g.grip === "turn" ? "turn" : "resize", g.index);
        } else {
          if (g.live) call("live", g.shapes);
          refresh();
          call("redraw");
        }
        return;
      }
      // A drag that never moved picks the shape under it, or lets go of one.
      if (!keep) {
        call("redraw");
        return;
      }
      if (!g.moved) {
        pick(g.under);
        call("redraw");
        return;
      }
      const made = keptNew(madeShape(g, g.shiftKey || Boolean(event.shiftKey)));
      const shapes = [...shapesNow(), made];
      state.note = "";
      commit(shapes, "make", shapes.length - 1);
    }

    function nudge(event) {
      const steps = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] };
      const step = steps[event.key];
      const wall = wallNow();
      const chosen = pickedShape();
      if (!step || !chosen || !wall) return false;
      // A host may move its places its own way (how far, and a dot kept on
      // the wall); otherwise a millimetre, Shift for ten.
      const asked = call("nudged", chosen, step, Boolean(event.shiftKey));
      const by = event.shiftKey ? NUDGE_FAR_MM : NUDGE_MM;
      const moved = asked || (chosen.kind === "shape"
        ? movedBy(chosen, (step[0] * by) / wall[0], (step[1] * by) / wall[1])
        : { ...chosen, x: chosen.x + (step[0] * by) / wall[0], y: chosen.y + (step[1] * by) / wall[1] });
      commit(shapesNow().map((shape, i) => (i === state.picked ? moved : shape)), "nudge");
      return true;
    }

    function onKey(event) {
      if (!isActive()) return;
      if (state.drawing && ["Escape", "Enter", "Backspace", "Delete"].includes(event.key)) {
        take(event);
        event.preventDefault?.();
        if (event.key === "Enter") {
          closeShape();
          return;
        }
        if (event.key === "Escape") state.drawing = null;
        else state.drawing.points.pop();
        if (state.drawing && !state.drawing.points.length) state.drawing = null;
        state.note = "";
        refresh();
        call("redraw");
        return;
      }
      if (event.key === "Escape" && state.gesture) {
        take(event);
        event.preventDefault?.();
        onUp(event, false);
        return;
      }
      if (state.gesture) return;
      if ((event.key === "Delete" || event.key === "Backspace") && pickedShape()) {
        take(event);
        event.preventDefault?.();
        const index = state.picked;
        state.note = "";
        commit(shapesNow().filter((_, i) => i !== index), "delete", null);
        return;
      }
      if (pickedShape() && nudge(event)) {
        take(event);
        event.preventDefault?.();
      }
    }

    const typing = (event) => {
      const target = event.target;
      if (target && target.isContentEditable) return true;
      const tag = target && (target.localName || target.tagName);
      return Boolean(tag && TYPING.has(String(tag).toUpperCase()));
    };
    const isSpace = (event) => event.key === " " || event.code === "Space";
    function onSpaceDown(event) {
      if (!isSpace(event) || !isActive() || typing(event)) return;
      event.preventDefault?.();
      if (state.space) return;
      state.space = true;
      if (!state.gesture && state.cursor) hoverAt(place(state.cursor));
    }
    function onSpaceUp(event) {
      if (!isSpace(event)) return;
      state.space = false;
      if (state.hover) {
        state.hover = null;
        call("redraw");
      }
    }
    const onBlur = () => {
      state.space = false;
      state.hover = null;
    };
    const onLeave = () => {
      state.cursor = null;
    };

    const listening = [
      [surface, "pointerdown", onDown],
      [surface, "pointermove", onMove],
      [surface, "pointerleave", onLeave],
      [surface, "pointerup", (event) => onUp(event, true)],
      [surface, "pointercancel", (event) => onUp(event, false)],
      [surface, "keydown", onKey],
      [window, "keydown", onSpaceDown],
      [window, "keyup", onSpaceUp],
      [window, "blur", onBlur],
      [typeof document === "object" ? document : null, "click", onElsewhere],
    ];
    listening.forEach(([target, type, listener]) => target && target.addEventListener(type, listener));

    /* ---------- what the module draws --------------------------------- */

    function layer(scale) {
      const wall = wallNow();
      const group = svg("g", { class: "tess-shapes" });
      if (!wall) return group;
      const tall = wall[1];
      const g = state.gesture;
      const shapes = g && g.kind === "grab" && g.live ? g.live : shapesNow();
      shapes.forEach((shape, i) => {
        if (!drawsShapes || !owns(shape)) return;
        group.append(svg("path", {
          class: i === state.picked ? "tess-shape is-picked" : "tess-shape",
          d: shapeOutline(shape, wall),
          "data-shape": i,
        }));
      });
      if (g && g.kind === "make" && g.moved) {
        group.append(svg("path", { class: "tess-shape is-ghost", d: shapeOutline(madeShape(g, g.shiftKey), wall) }));
      }
      // A shape being laid point by point: its line so far, and its corners.
      if (state.drawing) {
        const px = scale > 0 ? 1 / scale : wall[0] / 300;
        const laid = state.drawing.points;
        group.append(svg("polyline", {
          class: "tess-shape is-ghost is-laying",
          points: laid.map(([x, y]) => `${at(x)},${at(tall - y)}`).join(" "),
        }));
        laid.forEach(([x, y], corner) => {
          group.append(svg("circle", {
            class: corner ? "tess-shape-grip" : "tess-shape-grip is-first",
            cx: at(x),
            cy: at(tall - y),
            r: at(4 * px),
            "data-corner": corner,
          }));
        });
      }
      // The frame: round the shape being grabbed, or the one Space is over.
      const framed = g && g.kind === "grab" ? g.index : state.space && state.hover ? state.hover.index : null;
      if (framed !== null && owns(shapes[framed])) {
        const px = scale > 0 ? 1 / scale : wall[0] / 300;
        const frame = frameOf(shapes[framed], wall, TURN_PX * px);
        const down = ([x, y]) => `${at(x)},${at(tall - y)}`;
        group.append(svg("polygon", { class: "tess-shape-frame", points: frame.corners.map(down).join(" ") }));
        group.append(svg("line", {
          class: "tess-shape-turn-arm",
          x1: at(frame.topMiddle[0]),
          y1: at(tall - frame.topMiddle[1]),
          x2: at(frame.turnGrip[0]),
          y2: at(tall - frame.turnGrip[1]),
        }));
        frame.corners.forEach(([x, y], corner) => {
          group.append(svg("circle", { class: "tess-shape-grip", cx: at(x), cy: at(tall - y), r: at(5 * px), "data-grip": corner }));
        });
        group.append(svg("circle", {
          class: "tess-shape-turn",
          cx: at(frame.turnGrip[0]),
          cy: at(tall - frame.turnGrip[1]),
          r: at(5 * px),
        }));
      }
      return group;
    }

    // The frame's boxes follow the page's unit.
    const unit = unitsNow();
    if (unit && typeof unit.onChange === "function") {
      unit.onChange(() => {
        if (!destroyed) refresh();
      });
    }

    refresh();

    return {
      tool: () => state.tool,
      setTool,
      picked: () => state.picked,
      pick,
      sides: () => state.sides,
      setSides,
      spaceHeld: () => state.space,
      busy: () => Boolean(state.gesture),
      laying: () => Boolean(state.drawing),
      layer,
      taken: (event) => taken.has(event) || Boolean(event && event.claylineShapeTaken),
      refresh,
      note(words) {
        state.note = words || "";
        refresh();
      },
      destroy() {
        destroyed = true;
        listening.forEach(([target, type, listener]) => target && target.removeEventListener(type, listener));
        if (strip) strip.replaceChildren();
      },
    };
  }

  return Object.freeze({
    KINDS,
    OWN,
    LEAST_SIDES,
    MOST_SIDES,
    shapePoints,
    shapeOutline,
    cornerMost,
    mirrorShape,
    movedBy,
    frameOf,
    faint,
    create,
  });
});
