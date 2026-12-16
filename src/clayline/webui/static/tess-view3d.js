/* The whole wall in the round, for Tessellations' 3D tab (requested 2026-12-06).
 *
 * tessellations.js asks for the wall's heights and hands this file the grid,
 * decoded: { columns, rows, width_mm, height_mm, depth_mm, heights, joint },
 * where heights is a Float32Array and joint a Uint8Array, rows by columns,
 * row 0 at the bottom and column 0 at the left, and joint is 1 in the gaps
 * between tiles. This file only draws it. It is not Mesh Mode's view
 * (viewport3d.js) and shares nothing with it but the look: paper #fbfaf6,
 * the wall #efe9dd, clay #b86a4c, plain matte clay with no shine.
 *
 * Since 2026-12-07 each tile is drawn whole, as it hangs, so its back can be
 * looked at from behind (requested that day). The grid then also carries
 * tiles ([{ x_mm, y_mm, w_mm, h_mm }], each tile's place on the wall), back
 * (the clay's own back up a tile, [[up, out], ...] from its bottom edge and
 * the wall, the same for every tile; null for a one-line tile), coil_mm (a
 * one-line tile is one coil thick) and rail (null, or { section, tops_mm }:
 * the outline of a rail's end, [[up, out], ...] from its bottom edge at the
 * wall, and each rail's top edge up the wall). A grid without tiles is
 * drawn as before, its front alone. A tile may also carry outline_mm, its
 * corners counter-clockwise from the wall's bottom left: a leaning brick, or
 * a piece of one, is then drawn as that outline, its ends slanting
 * (requested 2026-12-07). A tile of any other outline on a flat back, a
 * hexagon, blunt diamond, triangle or fish scale or a piece of one, is drawn
 * as its outline too, one side for each edge (requested 2026-12-07); a
 * rectangle is drawn by its box. A hexagon or fish scale with a cleat or a
 * ledge also carries back_mm, its own back up the wall ([[up, out], ...]
 * from the wall's bottom edge and the wall, from its bottom edge to its
 * top), and is drawn as its outline with its own groove across its back
 * where its print file lays it (requested 2026-12-07); any other outline on
 * a back that is not flat, with no back of its own, is drawn by its box. A
 * one-line tile of any other outline, a leaning brick included, is drawn as
 * a rectangle's is, one coil thick behind its face all over (requested
 * 2026-12-07). Its brackets are not drawn: they are wired off before the
 * tile hangs. On a cleat or ledge wall of tiles in steps (requested
 * 2026-12-07) each tile also carries size, how many times it was split; the
 * grid carries backs, each size's own back the biggest first; and the rail
 * carries pieces ([{ left_mm, width_mm, top_mm }]), one short rail behind
 * each tile that hangs, drawn in place of the rows' rails. A piece whose
 * outline dips in from its top or bottom, two hexagons or two fish scales
 * joined at an oval's edge among them, is drawn as its outline too
 * (requested 2026-12-10: such pieces were drawn by their boxes, flat slabs
 * past the wall's outline): cut level across at each dip into parts that
 * each cross every height once, drawn as one solid with no seam.
 *
 * window.claylineTessView3d.open(host) builds a view inside host and gives
 * back { show(grid), view(name), close() }, or null when this page cannot
 * draw in 3D. view("front" | "side" | "back") turns it to look at the wall
 * that way. close() lets go of everything the view held, its drawing
 * context included, so the page asks for a new view each time the 3D tab is
 * chosen. tint(tiles) gives the tiles listed ([{ row, column }], as the
 * grid's tiles name them) a red hue over their clay, the tiles that may sag
 * as they print (requested 2026-12-07); an empty list takes it away. A grid
 * shown later keeps the tiles tinted until the next tint.
 *
 * Up close (requested 2026-12-09: Skip layers showed nothing on a wall four
 * feet wide, whose whole grid is coarser than a layer), open(host, {
 * looked }) also tells looked(look) where the view looks, each time it
 * moves: { facing, box, focus, mmPerPx }, as sight() works it out. The page
 * asks for the part of the wall in view at one row to each printed layer
 * and hands it to showPart(part): a grid as show() takes, of that part
 * alone, with the tiles it holds whole placed from its own bottom left, and
 * x_mm and y_mm, where that corner is on the wall, and inside, which of the
 * whole wall's tiles those are, as the whole grid lists them. Those tiles
 * are drawn from the part in place of the whole grid's, until showPart(null)
 * or the next show().
 *
 * The wall lies in x (across, from its left edge) and y (up, from its bottom
 * edge), in fired millimetres, and the clay stands out from it along z.
 */
(() => {
  "use strict";

  const PAPER = 0xfbfaf6;
  const WALL = 0xefe9dd;
  const CLAY = 0xb86a4c;
  // A tile that may sag as it prints: the clay with a red hue (requested 2026-12-07).
  const SAGGING = 0xd23c2e;
  // The wooden rail a cleat or ledge tile hangs on: plain light wood.
  const WOOD = 0xd9b98b;
  // The camera's field of view, top to bottom, in degrees.
  const FIELD = 35;
  // The view starts facing the wall a little from the left and a little above.
  const START_TURN = (-22 * Math.PI) / 180;
  const START_TILT = (8 * Math.PI) / 180;
  // Where each way of looking puts the view: the first view, straight at the
  // front, along the wall from its right end, and from behind it. The view
  // turns all the way round; it never looks straight down or up.
  const VIEWS = Object.freeze({
    first: { turn: START_TURN, tilt: START_TILT },
    front: { turn: 0, tilt: 0 },
    side: { turn: Math.PI / 2, tilt: 0 },
    back: { turn: Math.PI, tilt: 0 },
  });
  const MOST_TILT = (80 * Math.PI) / 180;
  // How far a drag of one pixel turns the view, in radians.
  const TURN_PER_PIXEL = 0.008;
  // Room round the wall in the first view, as a share of what it needs.
  const FRAME_ROOM = 1.12;
  // Looking at the wall's front this squarely or more, up close, the view
  // tells the page what part of the wall it sees (requested 2026-12-09).
  const FACING = 0.2;

  // One vertex per sample, at the middle of its cell, standing out by its
  // height; two triangles per square of four samples, wound to face out of
  // the wall. A square that touches a gap is left out, so each tile is a
  // piece of its own. Plain arithmetic, so a check can run it without a page.
  function wallGeometry(grid) {
    const { columns, rows, heights, joint } = grid;
    const across = grid.width_mm / columns;
    const up = grid.height_mm / rows;
    const positions = new Float32Array(columns * rows * 3);
    for (let row = 0; row < rows; row += 1) {
      for (let column = 0; column < columns; column += 1) {
        const at = row * columns + column;
        positions[at * 3] = (column + 0.5) * across;
        positions[at * 3 + 1] = (row + 0.5) * up;
        positions[at * 3 + 2] = heights[at];
      }
    }
    const most = Math.max(0, columns - 1) * Math.max(0, rows - 1) * 6;
    const corners = new Uint32Array(most);
    let count = 0;
    for (let row = 0; row + 1 < rows; row += 1) {
      for (let column = 0; column + 1 < columns; column += 1) {
        const low = row * columns + column;
        const high = low + columns;
        if (joint[low] || joint[low + 1] || joint[high] || joint[high + 1]) continue;
        // Bottom left, bottom right, top right; then bottom left, top right,
        // top left: both turn the same way seen from in front of the wall.
        corners[count] = low;
        corners[count + 1] = low + 1;
        corners[count + 2] = high + 1;
        corners[count + 3] = low;
        corners[count + 4] = high + 1;
        corners[count + 5] = high;
        count += 6;
      }
    }
    return { positions, corners: corners.slice(0, count) };
  }

  // How far the clay stands out at its highest.
  function highest(grid) {
    let most = 0;
    for (let at = 0; at < grid.heights.length; at += 1) {
      if (grid.heights[at] > most) most = grid.heights[at];
    }
    return most;
  }

  // Triangles over a simple outline of [x, y] points going counter-clockwise,
  // as index triples, each counter-clockwise too. Every point is used, those
  // on a straight run as well, so the triangles meet the faces beside them
  // point for point and the solid has no cracks.
  function earClip(points) {
    const count = points.length;
    const triangles = [];
    if (count < 3) return triangles;
    let low = Infinity;
    let high = -Infinity;
    for (const [x, y] of points) {
      low = Math.min(low, x, y);
      high = Math.max(high, x, y);
    }
    // Turns smaller than this count as straight.
    const flat = 1e-12 * Math.max(1, (high - low) * (high - low));
    const previous = new Int32Array(count);
    const following = new Int32Array(count);
    for (let k = 0; k < count; k += 1) {
      previous[k] = (k + count - 1) % count;
      following[k] = (k + 1) % count;
    }
    const turn = (a, b, c) => (
      (points[b][0] - points[a][0]) * (points[c][1] - points[a][1])
      - (points[b][1] - points[a][1]) * (points[c][0] - points[a][0])
    );
    const same = (a, b) => points[a][0] === points[b][0] && points[a][1] === points[b][1];
    // No other point that is not a plain outward corner lies in or on the
    // triangle: a plain outward corner never can unless one of these does.
    const isEar = (a, b, c) => {
      if (turn(a, b, c) <= flat) return false;
      for (let p = following[c]; p !== a; p = following[p]) {
        if (same(p, a) || same(p, b) || same(p, c)) continue;
        if (turn(previous[p], p, following[p]) > flat) continue;
        if (turn(a, b, p) >= -flat && turn(b, c, p) >= -flat && turn(c, a, p) >= -flat) return false;
      }
      return true;
    };
    let left = count;
    let at = 0;
    let misses = 0;
    while (left > 3) {
      const a = previous[at];
      const c = following[at];
      if (isEar(a, at, c)) {
        triangles.push([a, at, c]);
        following[a] = c;
        previous[c] = a;
        left -= 1;
        misses = 0;
        at = a;
        continue;
      }
      at = c;
      misses += 1;
      if (misses < left) continue;
      // No clean ear anywhere: an outline this tangled is cut at its sharpest
      // outward corner, so the drawing still ends. What is left with no
      // outward corner at all has no area to draw.
      let best = -1;
      let most = flat;
      let p = at;
      for (let k = 0; k < left; k += 1, p = following[p]) {
        const bend = turn(previous[p], p, following[p]);
        if (bend > most) {
          most = bend;
          best = p;
        }
      }
      if (best < 0) return triangles;
      triangles.push([previous[best], best, following[best]]);
      following[previous[best]] = following[best];
      previous[following[best]] = previous[best];
      left -= 1;
      misses = 0;
      at = previous[best];
    }
    if (turn(previous[at], at, following[at]) > flat) {
      triangles.push([previous[at], at, following[at]]);
    }
    return triangles;
  }

  // The signed area of an outline of [x, y] points: more than 0 when it
  // goes counter-clockwise.
  function area(points) {
    let twice = 0;
    for (let k = 0; k < points.length; k += 1) {
      const [x0, y0] = points[k];
      const [x1, y1] = points[(k + 1) % points.length];
      twice += x0 * y1 - x1 * y0;
    }
    return twice / 2;
  }

  // Points and triangles, kept as they are added. A smooth triangle is shaded
  // with the points' own lean, as the relief is; a facet is shaded flat, as
  // a tile's sides and back are, so it can share its points with the faces
  // beside it and its edges still read sharp. done() gives the smooth ones
  // first, `smooth` of the corners, then the facets.
  function builder() {
    const positions = [];
    const smooth = [];
    const facets = [];
    return {
      point(x, y, z) {
        positions.push(x, y, z);
        return positions.length / 3 - 1;
      },
      // How many points are made so far.
      size() {
        return positions.length / 3;
      },
      smooth(a, b, c) {
        smooth.push(a, b, c);
      },
      facet(a, b, c) {
        facets.push(a, b, c);
      },
      done() {
        const corners = new Uint32Array(smooth.length + facets.length);
        corners.set(smooth, 0);
        corners.set(facets, smooth.length);
        return { positions: Float32Array.from(positions), corners, smooth: smooth.length };
      },
    };
  }

  // Which of `count` samples `cell` apart fall on a tile from `start` to
  // `end`, leaving out the gaps; and where the tile's face is drawn through
  // them: from the tile's own edge to its other edge, so each tile is drawn
  // its true size. A tile with only one sample its way is drawn flat from
  // edge to edge by it, and one with none at all by its depth (index -1).
  function across(start, end, count, cell, gap) {
    const picked = [];
    const first = Math.max(0, Math.floor(start / cell - 0.5));
    const last = Math.min(count - 1, Math.ceil(end / cell - 0.5));
    for (let k = first; k <= last; k += 1) {
      const middle = (k + 0.5) * cell;
      if (middle < start - 1e-9 || middle > end + 1e-9 || gap[k]) continue;
      picked.push(k);
    }
    if (picked.length === 0) return { samples: [-1, -1], places: [start, end] };
    if (picked.length === 1) return { samples: [picked[0], picked[0]], places: [start, end] };
    const places = picked.map((k) => (k + 0.5) * cell);
    places[0] = start;
    places[places.length - 1] = end;
    return { samples: picked, places };
  }

  // A tile's two ends when it is a leaning brick or a piece of one (requested
  // 2026-12-07: the 3D view draws each brick as its real outline). Its
  // outline_mm is four corners, two on its bottom edge and two on its top,
  // and at least one end slants; each end is given by where it is at the
  // bottom and at the top. Anything else, a rectangle among them, gives null
  // and is drawn by its box, exactly as before.
  function slantedEnds(tile) {
    const outline = tile.outline_mm;
    if (!Array.isArray(outline)) return null;
    const corners = [];
    for (const point of outline) {
      if (!Array.isArray(point) || point.length !== 2 || !point.every((value) => Number.isFinite(value))) {
        return null;
      }
      const before = corners[corners.length - 1];
      if (before && before[0] === point[0] && before[1] === point[1]) continue;
      corners.push(point);
    }
    const first = corners[0];
    const final = corners[corners.length - 1];
    if (corners.length > 1 && first[0] === final[0] && first[1] === final[1]) corners.pop();
    if (corners.length !== 4) return null;
    const bottom = tile.y_mm;
    const top = tile.y_mm + tile.h_mm;
    const near = 1e-6;
    const low = corners.filter(([, y]) => Math.abs(y - bottom) <= near).map(([x]) => x);
    const high = corners.filter(([, y]) => Math.abs(y - top) <= near).map(([x]) => x);
    if (low.length !== 2 || high.length !== 2) return null;
    const [leftLow, rightLow] = low.sort((a, b) => a - b);
    const [leftHigh, rightHigh] = high.sort((a, b) => a - b);
    if (!(rightLow - leftLow > near) || !(rightHigh - leftHigh > near)) return null;
    if (Math.abs(leftHigh - leftLow) <= near && Math.abs(rightHigh - rightLow) <= near) return null;
    return { leftLow, rightLow, leftHigh, rightHigh };
  }

  // Heights or places closer than this are drawn as one, so no sliver too
  // thin to draw is left between them.
  const SPECK = 2.5e-3;

  // Where a side of an outline is across at height v: the side is [x, y]
  // points going up.
  function sideAt(side, v) {
    for (let k = 0; k + 1 < side.length; k += 1) {
      const [x0, y0] = side[k];
      const [x1, y1] = side[k + 1];
      if (v > y1) continue;
      if (v <= y0) return x0;
      if (v === y1) return x1;
      return x0 + ((x1 - x0) * (v - y0)) / (y1 - y0);
    }
    return side[side.length - 1][0];
  }

  // A tile of any other outline (requested 2026-12-07: hexagons, blunt
  // diamonds, triangles and fish scales are drawn as their real shapes):
  // its corners as drawn, counter-clockwise from the left end of its
  // bottom, in four parts: the run along its bottom (one corner when it
  // comes to a point there), the side up its right, the run along its top,
  // and the side down its left. Every height across it then crosses it once
  // on each side, as each shape and most pieces of a wall do, a fish scale's
  // round and point too. Corners closer in height than a speck are drawn
  // level with each other. An outline that fills its box gives null, and so
  // is drawn by its box as every rectangle is; so does one crossed more than
  // once on a side at some height, a piece that dips in from its top or
  // bottom, which notchedParts cuts into parts that are not.
  function outlineOf(tile) {
    const kept = levelled(tile.outline_mm);
    if (!kept) return null;
    const size = area(kept);
    if (!(size > 0) || size >= (1 - 1e-9) * tile.w_mm * tile.h_mm) return null;
    return shapeOf(kept);
  }

  // An outline's corners counter-clockwise, those closer in height than a
  // speck level with each other, and a corner within a speck of the one
  // before it at the same height left out; null for anything but three
  // corners or more.
  function levelled(outline) {
    if (!Array.isArray(outline) || outline.length < 3) return null;
    const points = [];
    for (const point of outline) {
      if (!Array.isArray(point) || point.length !== 2 || !point.every((value) => Number.isFinite(value))) {
        return null;
      }
      points.push([point[0], point[1]]);
    }
    if (area(points) < 0) points.reverse();
    const heights = points.map(([, y]) => y).sort((a, b) => a - b);
    const level = new Map();
    let start = heights[0];
    for (const y of heights) {
      if (y - start > SPECK) start = y;
      level.set(y, start);
    }
    const kept = [];
    for (const [x, y] of points) {
      const v = level.get(y);
      const before = kept[kept.length - 1];
      if (before && before[1] === v && Math.abs(before[0] - x) <= SPECK) continue;
      kept.push([x, v]);
    }
    while (kept.length > 1) {
      const [x0, y0] = kept[0];
      const [x1, y1] = kept[kept.length - 1];
      if (y0 !== y1 || Math.abs(x0 - x1) > SPECK) break;
      kept.pop();
    }
    return kept.length >= 3 ? kept : null;
  }

  // The four parts of a levelled outline, as outlineOf gives them, or null
  // when some height crosses it more than once on a side.
  function shapeOf(kept) {
    const count = kept.length;
    const low = Math.min(...kept.map(([, y]) => y));
    const high = Math.max(...kept.map(([, y]) => y));
    let first = -1;
    for (let k = 0; k < count && first < 0; k += 1) {
      if (kept[k][1] === low && kept[(k + count - 1) % count][1] !== low) first = k;
    }
    if (first < 0 || !(high > low)) return null;
    const ring = kept.slice(first).concat(kept.slice(0, first));
    let k = 0;
    while (k + 1 < count && ring[k + 1][1] === low) {
      if (!(ring[k + 1][0] > ring[k][0])) return null;
      k += 1;
    }
    const bottomEnd = k;
    while (k + 1 < count && ring[k + 1][1] > ring[k][1]) k += 1;
    if (ring[k][1] !== high) return null;
    const topStart = k;
    while (k + 1 < count && ring[k + 1][1] === high) {
      if (!(ring[k + 1][0] < ring[k][0])) return null;
      k += 1;
    }
    const topEnd = k;
    while (k + 1 < count && ring[k + 1][1] < ring[k][1]) k += 1;
    if (k !== count - 1) return null;
    const right = ring.slice(bottomEnd, topStart + 1);
    const left = ring.slice(topEnd).concat([ring[0]]).reverse();
    // Each side wholly to the left of the other.
    for (const [x, y] of right) {
      if (y > low && y < high && !(sideAt(left, y) < x)) return null;
    }
    for (const [x, y] of left) {
      if (y > low && y < high && !(x < sideAt(right, y))) return null;
    }
    return {
      ring, low, high, bottomEnd, topStart, topEnd,
      leftAt: (v) => sideAt(left, v),
      rightAt: (v) => sideAt(right, v),
    };
  }

  // The heights of a levelled outline's dips (requested 2026-12-10): each
  // corner, or level run of corners, lower than the corners either side of
  // it with the clay below it, the low point between two hexagons' tops
  // joined at an oval's edge; or higher than both with the clay above it,
  // the high point between two bottoms. The outline's own lowest and highest
  // corners turn the other way. Lowest first, each once; and which corners
  // are dips by themselves, not on a level run.
  function dipsOf(kept) {
    const count = kept.length;
    const heights = new Set();
    const alone = new Array(count).fill(false);
    let first = 0;
    while (first < count && kept[first][1] === kept[(first + count - 1) % count][1]) first += 1;
    if (first === count) return { heights: [], alone };
    let k = first;
    do {
      let end = k;
      while (kept[(end + 1) % count][1] === kept[k][1]) end = (end + 1) % count;
      const y = kept[k][1];
      const before = kept[(k + count - 1) % count];
      const after = kept[(end + 1) % count];
      let dip = false;
      if (before[1] > y && after[1] > y) {
        // Counter-clockwise, a bottom runs left to right and a dip in a top
        // right to left; a corner alone turns left at a bottom.
        dip = k === end ? turn(before, kept[k], after) < 0 : kept[end][0] < kept[k][0];
      } else if (before[1] < y && after[1] < y) {
        dip = k === end ? turn(before, kept[k], after) < 0 : kept[end][0] > kept[k][0];
      }
      if (dip) {
        heights.add(y);
        if (k === end) alone[k] = true;
      }
      k = (end + 1) % count;
    } while (k !== first);
    return { heights: [...heights].sort((a, b) => a - b), alone };
  }

  // Which way a path turns at b, coming from a and going on to c: more than
  // 0 to the left.
  function turn(a, b, c) {
    return (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]);
  }

  // A levelled outline that dips in from its top or bottom, cut level across
  // at each dip's height into parts that each cross every height once
  // (requested 2026-12-10). Between two cuts, each part's sides are the
  // outline's own edges, split where a cut crosses them, and its bottom and
  // top are the cuts or the outline's own. Gives { parts, cuts }: each part
  // levelled, counter-clockwise, with a corner on each of its cuts wherever
  // a part on the cut's other side has one, so the two meet corner for
  // corner; and each cut as { y, from, to }, a stretch of a level line with
  // clay above and below it. Null for an outline with no dip, or one these
  // steps cannot cut whole.
  function notchedParts(kept) {
    const { heights: cutsAt, alone } = dipsOf(kept);
    if (!cutsAt.length) return null;
    // The outline with a corner wherever a cut crosses an edge; a dip by
    // itself ends one part's side and starts the next's.
    const ring = [];
    const dip = [];
    kept.forEach((p, k) => {
      const q = kept[(k + 1) % kept.length];
      ring.push(p);
      dip.push(alone[k]);
      const crossed = cutsAt.filter((h) => (p[1] < h && h < q[1]) || (q[1] < h && h < p[1]));
      if (q[1] < p[1]) crossed.reverse();
      for (const h of crossed) {
        ring.push([p[0] + ((h - p[1]) / (q[1] - p[1])) * (q[0] - p[0]), h]);
        dip.push(false);
      }
    });
    const count = ring.length;
    const parts = [];
    const cuts = [];
    for (let band = 0; band <= cutsAt.length; band += 1) {
      const lo = band === 0 ? -Infinity : cutsAt[band - 1];
      const hi = band === cutsAt.length ? Infinity : cutsAt[band];
      // An edge on a cut's line is on the side its clay is: a bottom runs
      // left to right, with clay above it.
      const inside = ring.map((p, k) => {
        const q = ring[(k + 1) % count];
        if (p[1] < lo || p[1] > hi || q[1] < lo || q[1] > hi) return false;
        if (p[1] === q[1] && p[1] === lo) return q[0] > p[0];
        if (p[1] === q[1] && p[1] === hi) return q[0] < p[0];
        return true;
      });
      const runs = [];
      for (let k = 0; k < count; k += 1) {
        if (!inside[k] || (inside[(k + count - 1) % count] && !dip[k])) continue;
        const run = [ring[k]];
        let at = k;
        do {
          at = (at + 1) % count;
          run.push(ring[at]);
        } while (inside[at] && !dip[at] && at !== k);
        if (at === k) return null;
        const [s, e] = [run[0], run[run.length - 1]];
        if ((s[1] !== lo && s[1] !== hi) || (e[1] !== lo && e[1] !== hi)) return null;
        runs.push(run);
      }
      // Each run joined to the next along a cut: along the bottom one left
      // to right, along the top one right to left, to the nearest start.
      const used = runs.map(() => false);
      for (let r0 = 0; r0 < runs.length; r0 += 1) {
        if (used[r0]) continue;
        const part = [];
        let r = r0;
        for (;;) {
          if (used[r]) return null;
          used[r] = true;
          part.push(...runs[r]);
          const end = runs[r][runs[r].length - 1];
          const rightward = end[1] === lo;
          let next = -1;
          runs.forEach((other, o) => {
            const [x, y] = other[0];
            if (y !== end[1] || !(rightward ? x > end[0] : x < end[0])) return;
            if (next < 0 || (rightward ? x < runs[next][0][0] : x > runs[next][0][0])) next = o;
          });
          if (next < 0) return null;
          const to = runs[next][0][0];
          cuts.push({ y: end[1], from: Math.min(end[0], to), to: Math.max(end[0], to) });
          if (next === r0) break;
          r = next;
        }
        parts.push(part);
      }
    }
    // Every corner on a cut, from either side of it, on each part along it.
    const onCut = (x, y) => cuts.some((cut) => cut.y === y && x >= cut.from && x <= cut.to);
    const corners = new Map();
    parts.forEach((part) => part.forEach(([x, y]) => {
      if (!onCut(x, y)) return;
      if (!corners.has(y)) corners.set(y, new Set());
      corners.get(y).add(x);
    }));
    const met = parts.map((part) => {
      const out = [];
      part.forEach((p, k) => {
        const q = part[(k + 1) % part.length];
        out.push(p);
        if (p[1] !== q[1] || !corners.has(p[1])) return;
        const [from, to] = [Math.min(p[0], q[0]), Math.max(p[0], q[0])];
        const between = [...corners.get(p[1])].filter((x) => x > from && x < to);
        between.sort((a, b) => (q[0] > p[0] ? a - b : b - a));
        between.forEach((x) => out.push([x, p[1]]));
      });
      return out;
    });
    return { parts: met, cuts };
  }

  // How far past a groove's reach up a piece its corners on the sides go, in
  // millimetres, where the back is on the wall again.
  const GROOVE_ROOM = 0.5;

  const isPoint = (point) => (
    Array.isArray(point) && point.length === 2 && point.every((value) => Number.isFinite(value))
  );

  // A piece's own back, when the answer gives one (requested 2026-12-07: a
  // hexagon's or fish scale's groove drawn where its print file lays it):
  // back_mm, [up, out] from the wall's bottom edge and the wall, from the
  // piece's bottom edge to its top. Gives null for a tile without one, which
  // is drawn as before; and otherwise { groove, full }: the groove alone
  // (null for a piece flat on the wall), from where the back leaves the wall
  // to where it meets it again, and on along the wall as far up as the
  // groove reaches: a cleat's hook reaches higher up the piece than where
  // the back comes back to the wall below it. Then the whole back from the
  // piece's bottom edge to its top exactly, up the wall.
  function ownBack(tile) {
    const back = tile.back_mm;
    if (!Array.isArray(back) || back.length < 2 || !back.every(isPoint)) return null;
    const bottom = tile.y_mm;
    const top = tile.y_mm + tile.h_mm;
    let first = -1;
    let last = -1;
    back.forEach(([, out], k) => {
      if (Math.abs(out) <= 1e-9) return;
      if (first < 0) first = k;
      last = k;
    });
    if (first < 0) return { groove: null, full: [[bottom, 0], [top, 0]] };
    // A back that leaves the wall at the piece's edge is none a piece has.
    if (first === 0 || last === back.length - 1) return null;
    const groove = back.slice(first - 1, last + 2).map(([up, out]) => [up, out]);
    groove[0][1] = 0;
    groove[groove.length - 1][1] = 0;
    const lowest = Math.min(...groove.map(([up]) => up));
    const highest = Math.max(...groove.map(([up]) => up));
    // A little past its reach, so its corner on each side is clear of it.
    if (lowest < groove[0][0]) groove.unshift([lowest - GROOVE_ROOM, 0]);
    if (highest > groove[groove.length - 1][0]) groove.push([highest + GROOVE_ROOM, 0]);
    if (!(groove[0][0] > bottom + SPECK) || !(groove[groove.length - 1][0] < top - SPECK)) return null;
    return { groove, full: [[bottom, 0], ...groove, [top, 0]] };
  }

  // A piece's outline with a corner on each upright side where its groove
  // leaves the wall and where it meets it again, so its back and its sides
  // can turn there (requested 2026-12-07). Gives null unless both its sides
  // stand upright at its left and right edges all the way from the groove's
  // bottom to its top, as every grooved hexagon and fish scale has them: the
  // groove then runs straight across the whole piece, as in its print file.
  function groovedOutline(tile, groove) {
    const outline = tile.outline_mm;
    if (!Array.isArray(outline) || outline.length < 3 || !outline.every(isPoint)) return null;
    let points = outline.map(([x, y]) => [x, y]);
    if (area(points) < 0) points.reverse();
    const low = groove[0][0];
    const high = groove[groove.length - 1][0];
    const left = Math.min(...points.map(([x]) => x));
    const right = Math.max(...points.map(([x]) => x));
    const near = 1e-9 * Math.max(1, right - left);
    // A corner at the height of the groove's ends would leave a sliver.
    if (points.some(([, y]) => Math.abs(y - low) <= 2 * SPECK || Math.abs(y - high) <= 2 * SPECK)) return null;
    // Points on an upright side within the groove's reach lie on a straight
    // run there, and change nothing when left out.
    const onSide = (x) => Math.abs(x - left) <= near || Math.abs(x - right) <= near;
    points = points.filter(([x, y]) => !(onSide(x) && y > low && y < high));
    const result = [];
    let rightOnes = 0;
    let leftOnes = 0;
    points.forEach((point, k) => {
      const next = points[(k + 1) % points.length];
      result.push(point);
      const [px, py] = point;
      const [qx, qy] = next;
      if (Math.abs(px - right) <= near && Math.abs(qx - right) <= near && py < low && qy > high) {
        result.push([right, low], [right, high]);
        rightOnes += 1;
      } else if (Math.abs(px - left) <= near && Math.abs(qx - left) <= near && py > high && qy < low) {
        result.push([left, high], [left, low]);
        leftOnes += 1;
      }
    });
    if (rightOnes !== 1 || leftOnes !== 1) return null;
    return { tile: { ...tile, outline_mm: result }, left, right, low, high };
  }

  // The back's points as drawn, up the wall: from the tile's bottom edge to
  // its top edge exactly, with points that fall together kept once.
  function backOf(back, bottom, top) {
    const end = back[back.length - 1][0];
    const scale = end > 0 ? (top - bottom) / end : 1;
    const kept = [];
    back.forEach(([up, out], at) => {
      let v = bottom + up * scale;
      if (at === 0) v = bottom;
      if (at === back.length - 1) v = top;
      const before = kept[kept.length - 1];
      if (before && Math.abs(before[0] - v) < 1e-7 && Math.abs(before[1] - out) < 1e-7) return;
      kept.push([v, out]);
    });
    return kept.length >= 2 ? kept : [[bottom, 0], [top, 0]];
  }

  // How much a point bends the outline it sits on: the area of the triangle
  // it makes with the points either side of it, more than 0 where the
  // outline turns to its left.
  function bend(before, at, after) {
    return (
      (at[0] - before[0]) * (after[1] - before[1]) - (at[1] - before[1]) * (after[0] - before[0])
    ) / 2;
  }

  // The back's outline with no more points than a wall of many tiles can
  // afford, the same for every tile (requested 2026-12-07: the backs must add
  // little to the drawing however many tiles there are). Points on a straight
  // run go first, which changes nothing. Then, while there are more than
  // `most`, the points round the coil's turns, the smallest bend first, so a
  // turn becomes a cut corner. The clay lies to the outline's left, so a
  // point where it turns left is taken only from the clay, never added to
  // it: one bending less than `round` goes. One where it turns right goes
  // only when it bends less than a fiftieth of that, a speck in a corner of
  // the groove. The groove's own corners always stay, and the rail, which
  // touches the full outline without entering it, never passes through clay.
  function thinned(back, most, round) {
    const points = back.map(([up, out]) => [up, out]);
    let low = Infinity;
    let high = -Infinity;
    for (const [up, out] of points) {
      low = Math.min(low, up, out);
      high = Math.max(high, up, out);
    }
    const straight = 1e-9 * Math.max(1, (high - low) * (high - low));
    while (points.length > 2) {
      let best = -1;
      let least = Infinity;
      for (let k = 1; k + 1 < points.length; k += 1) {
        const turn = bend(points[k - 1], points[k], points[k + 1]);
        const size = Math.abs(turn);
        // What a point may bend and still go once the wall must thin.
        const allowed = turn > 0 ? round : round / 50;
        if (size > straight && size > allowed) continue;
        if (size < least) {
          least = size;
          best = k;
        }
      }
      if (best < 0 || (least > straight && points.length <= most)) break;
      points.splice(best, 1);
    }
    return points;
  }

  // Triangles between two straight rows of points across a tile, `low` at
  // lowXs and `high` at highXs, each row running left to right from the same
  // left edge to the same right edge, each laid by `lay`. Wound so they face
  // away from the clay, as the turn from the lower row to the upper leaves
  // the clay on its left.
  function stitch(lay, low, lowXs, high, highXs) {
    let i = 0;
    let j = 0;
    while (i < low.length - 1 || j < high.length - 1) {
      const stepLow = j >= high.length - 1
        || (i < low.length - 1 && lowXs[i + 1] <= highXs[j + 1]);
      if (stepLow) {
        lay(low[i], high[j], low[i + 1]);
        i += 1;
      } else {
        lay(low[i], high[j], high[j + 1]);
        j += 1;
      }
    }
  }

  // Triangles over an outline of [up, out] points going counter-clockwise,
  // whose points are `ids`, laid by `lay`: facing right when `right`, else
  // left.
  function cap(lay, ids, outline, right) {
    earClip(outline).forEach(([a, b, c]) => {
      if (right) lay(ids[a], ids[b], ids[c]);
      else lay(ids[a], ids[c], ids[b]);
    });
  }

  // A strip of a rail's own, between two rows of new points: one at `lower`
  // and one at `upper` on its end's outline, each [up, out].
  function railStrip(mesh, lowerXs, lower, upperXs, upper) {
    const low = lowerXs.map((x) => mesh.point(x, lower[0], lower[1]));
    const high = upperXs.map((x) => mesh.point(x, upper[0], upper[1]));
    stitch(mesh.smooth, low, lowerXs, high, upperXs);
  }

  // One flat end of a rail, at x, of new points.
  function railEnd(mesh, x, outline, right) {
    cap(mesh.smooth, outline.map(([v, out]) => mesh.point(x, v, out)), outline, right);
  }

  // Every tile as a closed solid as it hangs (requested 2026-12-07): the face
  // from the grid, with its Weaves and Images; four sides; and the back, the
  // tile's own with its groove, or for a one-line tile the face again one
  // coil nearer the wall. The face (and a one-line tile's back) is smooth;
  // the sides and the back are facets that share the face's edge points and
  // one row of points across the tile at each point of the back's outline,
  // so a tile adds little but its face to the drawing. Every triangle faces
  // out of the clay. Then each row's rail, a plain strip across the wall.
  // Plain arithmetic, so a check can run it without a page.
  function wallSolids(grid) {
    const { columns, rows, heights, joint } = grid;
    const cellAcross = grid.width_mm / columns;
    const cellUp = grid.height_mm / rows;
    // A whole column or row in a gap is a gap between tiles.
    const gapColumn = new Uint8Array(columns).fill(1);
    const gapRow = new Uint8Array(rows).fill(1);
    for (let row = 0; row < rows; row += 1) {
      for (let column = 0; column < columns; column += 1) {
        if (!joint[row * columns + column]) {
          gapColumn[column] = 0;
          gapRow[row] = 0;
        }
      }
    }
    const depth = Number.isFinite(grid.depth_mm) ? grid.depth_mm : 0;
    const coil = Number(grid.coil_mm) > 0 ? Number(grid.coil_mm) : 0;
    const back = Array.isArray(grid.back) && grid.back.length >= 2 ? grid.back : null;
    const clay = builder();

    // The samples of one row of the grid that fall on a tile from `start` to
    // `end` across, leaving out that row's gaps; a row with no samples is
    // drawn by the tile's depth.
    const rowGap = (row) => (
      typeof joint.subarray === "function"
        ? joint.subarray(row * columns, (row + 1) * columns)
        : Array.prototype.slice.call(joint, row * columns, (row + 1) * columns)
    );
    const alongRow = (start, end, row) => (
      row < 0
        ? { samples: [-1, -1], places: [start, end] }
        : across(start, end, columns, cellAcross, rowGap(row))
    );
    // A leaning brick's ends at any height up it, and each row of its face
    // from its left end to its right end at that row's height (requested
    // 2026-12-07). Exact at the bottom and top edges, so the rows there meet
    // the outline's corners.
    const slantOf = (ends, bottom, top, tall) => {
      const line = (low, high) => (v) => {
        const t = (v - bottom) / (top - bottom);
        return (1 - t) * low + t * high;
      };
      const leftAt = line(ends.leftLow, ends.leftHigh);
      const rightAt = line(ends.rightLow, ends.rightHigh);
      const lines = tall.samples.map((row, j) => (
        alongRow(leftAt(tall.places[j]), rightAt(tall.places[j]), row)
      ));
      return { leftAt, rightAt, lines };
    };
    // How far out a flat back is, the same all the way up; null for any
    // other back. Tiles of other outlines are drawn as themselves on a flat
    // back, or on a back of their own (requested 2026-12-07: a hexagon's or
    // fish scale's cleat or ledge). A wall with no back is a wall of one-line
    // tiles: one of another outline is drawn as a rectangle's is, one coil
    // thick behind its face (requested 2026-12-07).
    const flatOut = back && back.every(([, out]) => Math.abs(out - back[0][1]) <= 1e-9) ? back[0][1] : (back ? null : 0);
    const shell = back ? 0 : coil;
    // A tile of any other outline (requested 2026-12-07): a row of its face
    // at each row of samples it covers, from its left side to its right side
    // at that height, as slantedOf gives a leaning brick. The bottom and top
    // rows lie along its bottom and top, with the corners there among their
    // points; a row within a speck of a corner's height is drawn at that
    // height exactly, so the corner is the row's end. Its cost is every
    // point it adds: the rows, the corners between them, and its back.
    //
    // A part of a piece cut at its dips (requested 2026-12-10) takes its row
    // along a cut from the row both parts there share, seams.low at its
    // bottom and seams.high at its top, so the two meet point for point;
    // along a stretch of that run that is the outline's own level edge, with
    // air past it, the row goes through its own samples, as any other row
    // does, and each corner where a cut ends is as high as the shared row
    // has it.
    const shapedRows = (shape, seams = null) => {
      const { ring, low, high } = shape;
      const tall = across(low, high, rows, cellUp, gapRow);
      const last = tall.places.length - 1;
      const lines = tall.places.map((place, j) => {
        const seam = seams && (j === 0 ? seams.low : (j === last ? seams.high : null));
        if (seam) {
          const run = j === 0
            ? ring.slice(0, shape.bottomEnd + 1)
            : ring.slice(shape.topStart, shape.topEnd + 1).reverse();
          const shared = (x) => seam.xs.indexOf(x);
          const row = tall.samples[j];
          const xs = [];
          const zs = [];
          const add = (x, z) => {
            if (xs.length && xs[xs.length - 1] === x) return;
            xs.push(x);
            zs.push(z);
          };
          for (let k = 0; k + 1 < run.length; k += 1) {
            const a = run[k][0];
            const b = run[k + 1][0];
            if (seams.alongCut(place, a, b)) {
              seam.xs.forEach((x, i) => {
                if (x >= a && x <= b) add(x, seam.zs[i]);
              });
              continue;
            }
            const own = alongRow(a, b, row);
            const ownZs = own.samples.map((column) => (row < 0 || column < 0 ? depth : heights[row * columns + column]));
            own.places.forEach((x, i) => {
              const at = i === 0 || i === own.places.length - 1 ? shared(x) : -1;
              add(x, at >= 0 ? seam.zs[at] : ownZs[i]);
            });
          }
          if (xs.length < 2) return { v: place, xs: [run[0][0]], zs: [zs.length ? zs[0] : depth] };
          return { v: place, xs, zs };
        }
        let v = place;
        if (j > 0 && j < last) {
          let nearest = SPECK;
          for (const [, y] of ring) {
            if (Math.abs(y - place) <= nearest) {
              nearest = Math.abs(y - place);
              v = y;
            }
          }
        }
        const row = tall.samples[j];
        const xl = shape.leftAt(v);
        const xr = shape.rightAt(v);
        const { samples, places } = alongRow(xl, xr, row);
        const zs = samples.map((column) => (row < 0 || column < 0 ? depth : heights[row * columns + column]));
        if (xr - xl <= SPECK) return { v, xs: [xl], zs: [zs[0]] };
        const xs = places.slice();
        let run = [];
        if (j === 0) run = ring.slice(1, shape.bottomEnd);
        else if (j === last) run = ring.slice(shape.topStart + 1, shape.topEnd);
        run.forEach(([x]) => {
          let best = 0;
          for (let i = 1; i < xs.length; i += 1) {
            if (Math.abs(xs[i] - x) < Math.abs(xs[best] - x)) best = i;
          }
          if (best > 0 && best < xs.length - 1 && Math.abs(xs[best] - x) <= SPECK) {
            xs[best] = x;
            return;
          }
          const at = xs.findIndex((place) => place > x);
          xs.splice(at, 0, x);
          zs.splice(at, 0, zs[best]);
        });
        return { v, xs, zs };
      });
      const events = new Set(lines.map(({ v }) => v));
      const between = ring.filter(([, y]) => !events.has(y)).length;
      const cost = lines.reduce((sum, { xs }) => sum + xs.length, 0) + between + ring.length;
      return { shape, lines, cost };
    };

    // The row along a cut at height h that the parts either side of it share
    // (requested 2026-12-10): through the samples of the row of the grid
    // nearest the cut, leaving out its gaps, along each stretch of the cut,
    // and through every corner on it, each corner as high as the sample
    // nearest it on that stretch. The stretches have clay either side, so
    // the row's samples along them are the piece's own.
    const seamRow = (h, stretches, corners) => {
      let row = -1;
      for (let r = 0; r < rows; r += 1) {
        if (gapRow[r]) continue;
        if (row < 0 || Math.abs((r + 0.5) * cellUp - h) < Math.abs((row + 0.5) * cellUp - h)) row = r;
      }
      const xs = [];
      const zs = [];
      stretches.forEach(([from, to]) => {
        const samples = [];
        if (row >= 0) {
          const firstColumn = Math.max(0, Math.floor(from / cellAcross - 0.5));
          const lastColumn = Math.min(columns - 1, Math.ceil(to / cellAcross - 0.5));
          for (let column = firstColumn; column <= lastColumn; column += 1) {
            const middle = (column + 0.5) * cellAcross;
            if (middle <= from || middle >= to || joint[row * columns + column]) continue;
            samples.push([middle, heights[row * columns + column]]);
          }
        }
        const nearest = (x) => {
          let z = depth;
          let off = Infinity;
          samples.forEach(([middle, height]) => {
            if (Math.abs(middle - x) < off) [off, z] = [Math.abs(middle - x), height];
          });
          return z;
        };
        const on = corners.filter((x) => x >= from && x <= to);
        const points = on.map((x) => [x, nearest(x)]);
        samples.forEach(([middle, height]) => {
          if (on.every((x) => Math.abs(x - middle) > SPECK)) points.push([middle, height]);
        });
        points.sort((a, b) => a[0] - b[0]);
        points.forEach(([x, z]) => {
          xs.push(x);
          zs.push(z);
        });
      });
      return { xs, zs };
    };

    // A piece that dips in from its top or bottom (requested 2026-12-10), cut
    // into parts by notchedParts: each part's rows, its rows along cuts
    // shared with the parts across them. Null, and so drawn by its box as
    // before, unless every part is an outline outlineOf would draw and they
    // fill the piece exactly.
    const notchedRows = (tile) => {
      const kept = levelled(tile.outline_mm);
      if (!kept || !(area(kept) > 0)) return null;
      const cut = notchedParts(kept);
      if (!cut) return null;
      const shapes = cut.parts.map((part) => (part.length >= 3 && area(part) > 0 ? shapeOf(part) : null));
      if (shapes.some((shape) => !shape)) return null;
      const filled = cut.parts.reduce((sum, part) => sum + area(part), 0);
      if (Math.abs(filled - area(kept)) > 1e-6 * area(kept)) return null;
      const alongCut = (y, x0, x1) => cut.cuts.some((c) => (
        c.y === y && Math.min(x0, x1) >= c.from && Math.max(x0, x1) <= c.to
      ));
      // Whether a part's bottom (from its first corner) or top run lies along
      // a cut anywhere: the bottom of a dip with a level edge, along the top
      // of the part below it, is that part's own edge between two cuts.
      const runAlong = (ring, from, to) => {
        for (let k = from; k < to; k += 1) {
          if (alongCut(ring[k][1], ring[k][0], ring[k + 1][0])) return true;
        }
        return false;
      };
      const ends = shapes.map(({ ring, bottomEnd, topStart, topEnd }) => ({
        low: runAlong(ring, 0, bottomEnd),
        high: runAlong(ring, topStart, topEnd),
      }));
      // Each cut's line: its stretches, joined where they touch, and every
      // corner on them.
      const seams = new Map();
      [...new Set(cut.cuts.map(({ y }) => y))].forEach((y) => {
        const stretches = cut.cuts.filter((c) => c.y === y).map((c) => [c.from, c.to]).sort((a, b) => a[0] - b[0]);
        const joined = [];
        stretches.forEach(([from, to]) => {
          const before = joined[joined.length - 1];
          if (before && from <= before[1]) before[1] = Math.max(before[1], to);
          else joined.push([from, to]);
        });
        const corners = new Set();
        cut.parts.forEach((part) => part.forEach(([x, py]) => {
          if (py === y && joined.some(([from, to]) => x >= from && x <= to)) corners.add(x);
        }));
        seams.set(y, seamRow(y, joined, [...corners].sort((a, b) => a - b)));
      });
      const parts = shapes.map((shape, k) => shapedRows(shape, {
        low: ends[k].low ? seams.get(shape.low) : null,
        high: ends[k].high ? seams.get(shape.high) : null,
        alongCut,
      }));
      return { parts, alongCut, cost: parts.reduce((sum, part) => sum + part.cost, 0) };
    };

    // Where a grooved piece's groove meets its outline's upright sides
    // (requested 2026-12-07): the four corners groovedOutline put there, as
    // places round the ring, each side's two one after the other. Null when
    // the outline as drawn lost any of them.
    const grooveCorners = (shape, sides) => {
      const { ring } = shape;
      const at = (x, y) => ring.findIndex(([px, py]) => px === x && py === y);
      const corners = {
        lowRight: at(sides.right, sides.low),
        highRight: at(sides.right, sides.high),
        highLeft: at(sides.left, sides.high),
        lowLeft: at(sides.left, sides.low),
      };
      const count = ring.length;
      if (Object.values(corners).some((k) => k < 0)) return null;
      if (corners.highRight !== corners.lowRight + 1) return null;
      if (corners.lowLeft !== (corners.highLeft + 1) % count || corners.lowLeft === 0) return null;
      if (corners.lowRight < shape.bottomEnd || corners.highRight > shape.topStart) return null;
      if (corners.highLeft < shape.topEnd) return null;
      return corners;
    };

    // Where each tile's face is drawn through the samples. A piece with a
    // back of its own is drawn by its outline with its own groove (requested
    // 2026-12-07); a leaning brick with a back is drawn by its outline, and
    // so is a tile of any other outline on a flat back, one that dips in from
    // its top or bottom in parts (requested 2026-12-10); every other tile by
    // its box, as before.
    const laid = (grid.tiles || []).map((tile) => {
      if (back && tile.back_sections_mm?.length > 1) {
        return { sections: tile.back_sections_mm };
      }
      const tall = across(tile.y_mm, tile.y_mm + tile.h_mm, rows, cellUp, gapRow);
      const own = back ? ownBack(tile) : null;
      let ends = null;
      let rowsOf = null;
      if (own && own.groove) {
        const sides = groovedOutline(tile, own.groove);
        const shape = sides ? outlineOf(sides.tile) : null;
        const corners = shape ? grooveCorners(shape, sides) : null;
        if (corners) {
          rowsOf = shapedRows(shape);
          rowsOf.groove = { profile: own.groove, corners, left: sides.left, right: sides.right };
          rowsOf.cost += 2 * own.groove.length;
        } else {
          // A wall outline may cut through a groove. Keep the actual face
          // and trim the back to it instead of drawing the whole tile box.
          const cut = outlineOf(tile);
          rowsOf = cut ? shapedRows(cut) : notchedRows(tile);
          // A notch at a tip can split the outline above or below the
          // groove. Keep the back on the part spanning its entire height.
          const part = cut ? rowsOf : rowsOf?.parts.find(({ shape }) => (
            shape.low < own.groove[0][0] && shape.high > own.groove.at(-1)[0]
          ));
          if (part) {
            part.cutBack = own.full;
            rowsOf.cost += 2 * (part.shape.ring.length + own.full.length);
          }
        }
      } else if (own) {
        const shape = outlineOf(tile);
        rowsOf = shape ? shapedRows(shape) : notchedRows(tile);
      } else {
        ends = back ? slantedEnds(tile) : null;
        const shape = ends || flatOut === null ? null : outlineOf(tile);
        if (shape) rowsOf = shapedRows(shape);
        else if (!ends && flatOut !== null) rowsOf = notchedRows(tile);
      }
      if (rowsOf) rowsOf.base = own ? 0 : flatOut;
      return {
        shaped: rowsOf,
        // A rectangular piece with its own back.
        own: own ? own.full : null,
        // How many times a tile in steps was split, for its own size's back.
        size: Number.isInteger(tile.size) ? tile.size : 0,
        left: tile.x_mm,
        right: tile.x_mm + tile.w_mm,
        bottom: tile.y_mm,
        top: tile.y_mm + tile.h_mm,
        wide: across(tile.x_mm, tile.x_mm + tile.w_mm, columns, cellAcross, gapColumn),
        tall,
        slant: ends ? slantOf(ends, tile.y_mm, tile.y_mm + tile.h_mm, tall) : null,
      };
    });
    // The back's outline, counted before anything is built: each tile's face
    // and the bottom and top rows of its back cost what they cost, and the
    // rows between, two points each, have what is left of twice the samples.
    // The turns of the coil give up their points first; the groove's corners
    // never do.
    let shape = back;
    // Tiles in steps each have their own size's back, the biggest first
    // (requested 2026-12-07), thinned as the wall's own is.
    const sizedBacks = back && Array.isArray(grid.backs) ? grid.backs : null;
    let shapes = null;
    if (back && laid.length) {
      let fixed = 0;
      laid.forEach(({ wide, tall, slant, shaped, sections }) => {
        if (sections) {
          for (const [, line] of sections) {
            fixed += line.length + Math.ceil((line[line.length - 1][0] - line[0][0]) / cellUp);
          }
          return;
        }
        if (shaped) {
          fixed += shaped.cost;
          return;
        }
        if (slant) {
          const counts = slant.lines.map(({ places }) => places.length);
          fixed += counts.reduce((sum, count) => sum + count, 0) + counts[0] + counts[counts.length - 1];
          return;
        }
        fixed += wide.places.length * (tall.places.length + 2);
      });
      const spare = Math.max(0, 2 * columns * rows - fixed);
      const most = 2 + Math.floor(spare / (2 * laid.length));
      shape = thinned(back, most, (coil * coil) / 8);
      if (sizedBacks) {
        shapes = sizedBacks.map((own) => (
          Array.isArray(own) && own.length >= 2 ? thinned(own, most, (coil * coil) / 8) : shape
        ));
      }
    }

    // A leaning brick, or a piece of one, as its real outline (requested
    // 2026-12-07): the same parts as a tile drawn by its box, but each row of
    // its face and of its back runs from its left end to its right end at
    // that height, so its ends slant with the joints. The face carries the
    // samples inside the outline, each row its own; the bottom and top sides
    // are level, as a box's are; each end is one flat facet standing on its
    // slanted edge, from the face down to the back. Leaning bricks have flat
    // backs, and the back's outline is the answer's, as for every tile.
    function slantedSolid(tall, slant, profile) {
      const ys = tall.places;
      const ny = ys.length;
      const { leftAt, rightAt, lines } = slant;
      const front = [];
      const out = [];
      lines.forEach(({ samples, places }, j) => {
        const row = tall.samples[j];
        const zs = samples.map((column) => (
          row < 0 || column < 0 ? depth : heights[row * columns + column]
        ));
        out.push(zs);
        front.push(places.map((x, i) => clay.point(x, ys[j], zs[i])));
      });
      // The face, facing out of the wall: stitch winds its triangles to face
      // the wall, so they are laid the other way round.
      const outward = (a, b, c) => clay.smooth(a, c, b);
      for (let j = 0; j + 1 < ny; j += 1) {
        stitch(outward, front[j], lines[j].places, front[j + 1], lines[j + 1].places);
      }

      // The back: a row of points across the tile at each point of its
      // outline, from end to end at that height. The bottom and top rows
      // carry the face's own points along those edges.
      const last = profile.length - 1;
      const backRows = profile.map(([v, away], k) => {
        let rowXs = [leftAt(v), rightAt(v)];
        if (k === 0) rowXs = lines[0].places;
        else if (k === last) rowXs = lines[ny - 1].places;
        return { xs: rowXs, ids: rowXs.map((x) => clay.point(x, v, away)) };
      });
      for (let k = 0; k < last; k += 1) {
        stitch(clay.facet, backRows[k].ids, backRows[k].xs, backRows[k + 1].ids, backRows[k + 1].xs);
      }

      // The bottom and top sides, from the face's edge down to the back.
      const bottomFront = front[0];
      const topFront = front[ny - 1];
      const bottomBack = backRows[0].ids;
      const topBack = backRows[last].ids;
      for (let i = 0; i + 1 < bottomFront.length; i += 1) {
        clay.facet(bottomBack[i], bottomBack[i + 1], bottomFront[i + 1]);
        clay.facet(bottomBack[i], bottomFront[i + 1], bottomFront[i]);
      }
      for (let i = 0; i + 1 < topFront.length; i += 1) {
        clay.facet(topBack[i], topFront[i + 1], topBack[i + 1]);
        clay.facet(topBack[i], topFront[i], topFront[i + 1]);
      }

      // The two ends: the back's outline up the slanted edge and the face's
      // edge back down it, counter-clockwise across [up, out].
      [false, true].forEach((faceRight) => {
        const end = (list) => (faceRight ? list[list.length - 1] : list[0]);
        const outline = profile.slice();
        const ids = backRows.map((backRow) => end(backRow.ids));
        for (let j = ny - 1; j >= 0; j -= 1) {
          outline.push([ys[j], end(out[j])]);
          ids.push(end(front[j]));
        }
        cap(clay.facet, ids, outline, faceRight);
      });
    }

    // Sweep the back up a cut tile. A row stops on each side of the outline,
    // with a row at every bend of either side as well as of the back. A
    // cleat doubles back below its crest. Only the width that reaches the
    // crest carries the hook, just as in wall_outlines.clipped_backs.
    function clippedBack(shape, profile, put) {
      const { ring, low, high, leftAt, rightAt, bottomEnd, topStart, topEnd } = shape;
      const levels = [...new Set(ring.map(([, y]) => y))].sort((a, b) => a - b);
      const rows = [];
      const at = new Map();
      const add = (y, z) => {
        if (!at.has(y)) at.set(y, rows.length);
        const xs = y === low ? ring.slice(0, bottomEnd + 1).map(([x]) => x)
          : y === high ? ring.slice(topStart, topEnd + 1).map(([x]) => x).reverse()
            : [leftAt(y), rightAt(y)];
        const ids = xs.map((x) => put(x, y, z));
        rows.push({ y, z, xs, ids });
      };
      add(low, 0);
      for (let k = 1; k < profile.length; k += 1) {
        const { y: start, z: out } = rows.at(-1);
        const [end, z] = k === profile.length - 1 ? [high, 0] : profile[k];
        if (end < start) {
          // Close the two exposed ends of the undercut. Its contact with
          // the wall resumes at the crest on the shortened side.
          const crest = rows.at(-1);
          const hook = [crest];
          while (k < profile.length && profile[k][0] < start) {
            const [v, away] = profile[k++];
            const ids = crest.xs.map((x) => put(x, v, away));
            hook.push({ y: v, z: away, xs: crest.xs, ids });
          }
          add(start, 0);
          rows.at(-1).underCut = true;
          hook.push(rows.at(-1));
          const outline = hook.map(({ y, z }) => [y, z]);
          cap(clay.facet, hook.map(({ ids }) => ids[0]), outline, false);
          cap(clay.facet, hook.map(({ ids }) => ids[1]), outline, true);
          for (let i = 1; i < hook.length; i += 1) {
            stitch(clay.facet, hook[i - 1].ids, crest.xs, hook[i].ids, crest.xs);
          }
          k -= 1;
          continue;
        }
        for (const y of levels) {
          if (y > start && y < end) add(y, out + (z - out) * (y - start) / (end - start));
        }
        add(end, z);
      }
      for (let k = 1; k < rows.length; k += 1) {
        const a = rows[k - 1];
        const b = rows[k];
        if (b.underCut) continue; // already swept round the hook
        stitch(clay.facet, a.ids, a.xs, b.ids, b.xs);
      }
      const corners = ring.map(([, y], k) => {
        const { ids } = rows[at.get(y)];
        if (y === low) return ids[k];
        if (y === high) return ids[topEnd - k];
        return ids[k < topStart ? 1 : 0];
      });
      const side = (py, qy) => {
        const rising = qy > py;
        const slice = rows.slice(at.get(Math.min(py, qy)), at.get(Math.max(py, qy)) + 1);
        if (!rising) slice.reverse();
        return slice.map(({ ids }) => rising ? ids.at(-1) : ids[0]);
      };
      return { corners, side };
    }

    // A tile of any other outline as its real shape, on a flat back
    // (requested 2026-12-07): the face from its rows; the back flat, the
    // outline itself; and one flat side for each edge of the outline, from
    // the face down to the back. A strip of the face between two rows that
    // holds corners of the outline is stitched across its middle as any
    // other strip is, and filled corner to corner at each end, so the face
    // turns at every corner and each side meets it point for point. Only the
    // outline's own corners are added to the rows, so a fish scale's round
    // costs no more than its corners.
    //
    // A piece with a groove of its own (requested 2026-12-07: a hexagon's or
    // fish scale's cleat or ledge) has its back flat on the wall below the
    // groove and above it, and across it the groove's own outline carried
    // straight from its left side to its right, which stand upright there;
    // the sides on those two upright edges follow the groove too. A one-line
    // piece (requested 2026-12-07) has no back of its own: the face again one
    // coil nearer the wall, and each side a strip one coil wide.
    //
    // A part of a piece cut at its dips (requested 2026-12-10) is given
    // joined: { shared, alongCut }. Its points are kept in shared, one point
    // for each place, so the parts of one piece share every point where they
    // meet; and no side is drawn along a cut, which has clay either side.
    function shapedSolid({ shape, lines, groove, cutBack, base }, joined = null) {
      const { ring, bottomEnd, topStart, topEnd } = shape;
      const count = ring.length;
      const spot = new Map();
      const point = (x, y, z) => {
        if (!joined) return clay.point(x, y, z);
        const key = `${x},${y},${z}`;
        if (!joined.shared.has(key)) joined.shared.set(key, clay.point(x, y, z));
        return joined.shared.get(key);
      };
      const put = (x, y, z) => {
        const id = point(x, y, z);
        spot.set(id, [x, y, z]);
        return id;
      };
      const rowIds = lines.map(({ v, xs, zs }) => xs.map((x, i) => put(x, v, zs[i])));
      const lastRow = lines.length - 1;
      const levels = lines.map(({ v }) => v);
      const nearestOn = (k, x) => {
        const { xs } = lines[k];
        let best = 0;
        for (let i = 1; i < xs.length; i += 1) {
          if (Math.abs(xs[i] - x) < Math.abs(xs[best] - x)) best = i;
        }
        return rowIds[k][best];
      };

      // Each corner's point on the face: on a row, the row's own point;
      // between two rows, a point of its own, as far out as the rows' ends
      // either side of it.
      const faceOf = new Array(count);
      const leftIn = levels.map(() => []);
      const rightIn = levels.map(() => []);
      ring.forEach(([x, y], p) => {
        if (p <= bottomEnd) {
          faceOf[p] = nearestOn(0, x);
          return;
        }
        if (p >= topStart && p <= topEnd) {
          faceOf[p] = nearestOn(lastRow, x);
          return;
        }
        const onRight = p < topStart;
        const k = levels.indexOf(y);
        if (k >= 0) {
          faceOf[p] = onRight ? rowIds[k][rowIds[k].length - 1] : rowIds[k][0];
          return;
        }
        let below = 0;
        while (below + 1 < lastRow && levels[below + 1] < y) below += 1;
        const end = (zs) => (onRight ? zs[zs.length - 1] : zs[0]);
        const zLow = end(lines[below].zs);
        const zHigh = end(lines[below + 1].zs);
        const t = (y - levels[below]) / (levels[below + 1] - levels[below]);
        faceOf[p] = put(x, y, zLow + t * (zHigh - zLow));
        (onRight ? rightIn : leftIn)[below].push(p);
      });

      // The face, facing out of the wall; kept for a one-line piece's back.
      const faceTriangles = [];
      const faced = (a, b, c) => {
        clay.smooth(a, b, c);
        if (shell) faceTriangles.push(a, b, c);
      };
      const outward = (a, b, c) => faced(a, c, b);
      const fill = (ids) => {
        earClip(ids.map((id) => spot.get(id))).forEach(([a, b, c]) => faced(ids[a], ids[b], ids[c]));
      };
      const lastBelow = (xs, least) => {
        for (let i = xs.length - 1; i >= 0; i -= 1) if (xs[i] < least) return i;
        return -1;
      };
      for (let k = 0; k < lastRow; k += 1) {
        const low = rowIds[k];
        const high = rowIds[k + 1];
        const lowXs = lines[k].xs;
        const highXs = lines[k + 1].xs;
        const onLeft = leftIn[k];
        const onRight = rightIn[k];
        if (!onLeft.length && !onRight.length) {
          stitch(outward, low, lowXs, high, highXs);
          continue;
        }
        // The middle runs between the first points of both rows clear of
        // the left side's corners and the last clear of the right side's.
        let [i, j, i2, j2] = [0, 0, low.length - 1, high.length - 1];
        if (onLeft.length) {
          const most = Math.max(...onLeft.map((p) => ring[p][0]));
          i = lowXs.findIndex((x) => x > most);
          j = highXs.findIndex((x) => x > most);
        }
        if (onRight.length) {
          const least = Math.min(...onRight.map((p) => ring[p][0]));
          i2 = lastBelow(lowXs, least);
          j2 = lastBelow(highXs, least);
        }
        const leftIds = onLeft.map((p) => faceOf[p]);
        const rightIds = onRight.map((p) => faceOf[p]);
        if (i < 0 || j < 0 || i2 < 0 || j2 < 0 || i > i2 || j > j2) {
          fill(low.concat(rightIds, high.slice().reverse(), leftIds));
          continue;
        }
        if (leftIds.length) fill(low.slice(0, i + 1).concat(high.slice(0, j + 1).reverse(), leftIds));
        if (i2 > i || j2 > j) {
          stitch(outward, low.slice(i, i2 + 1), lowXs.slice(i, i2 + 1), high.slice(j, j2 + 1), highXs.slice(j, j2 + 1));
        }
        if (rightIds.length) fill(low.slice(i2).concat(rightIds, high.slice(j2).reverse()));
      }

      // A one-line piece's back: every point of its face one coil nearer the
      // wall, its triangles turned to face the wall.
      const rear = new Map();
      if (shell) {
        for (const [id, [x, y, z]] of [...spot]) rear.set(id, point(x, y, z - shell));
        for (let k = 0; k < faceTriangles.length; k += 3) {
          const [a, b, c] = faceTriangles.slice(k, k + 3).map((id) => rear.get(id));
          clay.smooth(a, c, b);
        }
      }

      // The back, flat, facing the wall: the outline itself, or for a piece
      // with a groove the outline below the groove and the outline above it.
      const clipped = cutBack ? clippedBack(shape, cutBack, put) : null;
      const backIds = clipped ? clipped.corners : shell ? [] : ring.map(([x, y]) => put(x, y, base));
      const flatPart = (indices) => {
        const ids = indices.map((k) => backIds[k]);
        earClip(indices.map((k) => ring[k])).forEach(([a, b, c]) => clay.facet(ids[a], ids[c], ids[b]));
      };
      // Across the groove, each side's points round it, from its bottom up.
      let leftGroove = null;
      let rightGroove = null;
      if (shell || clipped) {
        // None: its face and its back are drawn already.
      } else if (groove) {
        const { profile, corners, left, right } = groove;
        const { lowRight, highRight, highLeft, lowLeft } = corners;
        const below = [];
        for (let k = lowLeft; k < count; k += 1) below.push(k);
        for (let k = 0; k <= lowRight; k += 1) below.push(k);
        flatPart(below);
        const above = [];
        for (let k = highRight; k <= highLeft; k += 1) above.push(k);
        flatPart(above);
        const last = profile.length - 1;
        leftGroove = profile.map(([v, out], k) => {
          if (k === 0) return backIds[lowLeft];
          if (k === last) return backIds[highLeft];
          return put(left, v, out);
        });
        rightGroove = profile.map(([v, out], k) => {
          if (k === 0) return backIds[lowRight];
          if (k === last) return backIds[highRight];
          return put(right, v, out);
        });
        for (let k = 0; k < last; k += 1) {
          stitch(
            clay.facet,
            [leftGroove[k], rightGroove[k]], [left, right],
            [leftGroove[k + 1], rightGroove[k + 1]], [left, right],
          );
        }
      } else {
        earClip(ring).forEach(([a, b, c]) => clay.facet(backIds[a], backIds[c], backIds[b]));
      }

      // One side for each edge, from the face's points along it down to the
      // back's two corners, across [along the edge, out]; on the two upright
      // edges across a groove, down to the groove's outline; for a one-line
      // piece, a strip down to its back.
      for (let p = 0; p < count; p += 1) {
        const q = (p + 1) % count;
        const [px, py] = ring[p];
        const [qx, qy] = ring[q];
        if (joined && py === qy && joined.alongCut(py, px, qx)) continue;
        let edge;
        if (py === qy) {
          const k = p <= bottomEnd ? 0 : lastRow;
          const { xs } = lines[k];
          const [from, to] = px < qx ? [px, qx] : [qx, px];
          edge = rowIds[k].filter((id, i) => xs[i] >= from && xs[i] <= to);
          if (qx < px) edge.reverse();
        } else {
          const rising = qy > py;
          const inside = [];
          levels.forEach((v, k) => {
            if (v > Math.min(py, qy) && v < Math.max(py, qy)) {
              inside.push(rising ? rowIds[k][rowIds[k].length - 1] : rowIds[k][0]);
            }
          });
          if (!rising) inside.reverse();
          edge = [faceOf[p], ...inside, faceOf[q]];
        }
        if (shell) {
          // Two triangles a step, each turning the same way as a side's
          // outline does across [along the edge, out].
          for (let m = 0; m + 1 < edge.length; m += 1) {
            const [near, far] = [edge[m], edge[m + 1]];
            const [nearBack, farBack] = [rear.get(near), rear.get(far)];
            clay.facet(nearBack, farBack, far);
            clay.facet(nearBack, far, near);
          }
          continue;
        }
        const length = Math.hypot(qx - px, qy - py);
        const ux = (qx - px) / length;
        const uy = (qy - py) / length;
        let ids = [backIds[p], backIds[q]];
        let outline = [[0, base], [length, base]];
        if (clipped && py !== qy) {
          ids = clipped.side(py, qy);
          outline = ids.map((id) => {
            const [x, y, z] = spot.get(id);
            return [(x - px) * ux + (y - py) * uy, z];
          });
        } else if (groove && p === groove.corners.lowRight) {
          // Up the right side across the groove, from its bottom.
          const { profile } = groove;
          ids = rightGroove.slice();
          outline = profile.map(([v, out]) => [v - py, out]);
        } else if (groove && p === groove.corners.highLeft) {
          // Down the left side across the groove, from its top.
          const { profile } = groove;
          ids = leftGroove.slice().reverse();
          outline = profile.map(([v, out]) => [py - v, out]).reverse();
        }
        for (let m = edge.length - 1; m >= 0; m -= 1) {
          const [x, y, z] = spot.get(edge[m]);
          ids.push(edge[m]);
          outline.push([(x - px) * ux + (y - py) * uy, z]);
        }
        cap(clay.facet, ids, outline, true);
      }
    }

    // A groove cut by the outline can leave the tile through its lower or
    // upper edge. Join upright sections along the print direction. Anchor
    // the arc lengths at the recessed face so the two hooks still line up
    // when the outline cuts the lip off one section.
    function channelSolid(sections) {
      const gap = new Uint8Array(rows);
      let previous = null;
      sections.forEach(([x, profile], k) => {
        const last = profile.length - 1;
        const column = Math.min(columns - 1, Math.max(0, Math.floor(x / cellAcross)));
        for (let j = 0; j < rows; j += 1) gap[j] = joint[j * columns + column];
        const { samples, places } = across(profile[0][0], profile[last][0], rows, cellUp, gap);
        const face = samples.map((j, i) => [places[i], j < 0 ? depth : heights[j * columns + column]]);
        const front = face.map(([y, z]) => clay.point(x, y, z));
        const rear = profile.map(([y, z]) => clay.point(x, y, z));
        const distance = [0];
        let anchor = 0;
        for (let j = 1; j < profile.length; j += 1) {
          const [y, z] = profile[j];
          const [py, pz] = profile[j - 1];
          distance.push(distance[j - 1] + Math.hypot(y - py, z - pz));
          if (z > profile[anchor][1]) anchor = j;
        }
        const offset = profile[anchor][0] - distance[anchor];
        const along = distance.map((v) => v + offset);
        if (previous) {
          stitch(clay.smooth, previous.front, previous.places, front, places);
          stitch(clay.facet, rear, along, previous.rear, previous.along);
          clay.facet(previous.rear[0], rear[0], front[0]);
          clay.facet(previous.rear[0], front[0], previous.front[0]);
          const p = previous.rear[previous.rear.length - 1];
          const q = front[front.length - 1];
          clay.facet(p, previous.front[previous.front.length - 1], q);
          clay.facet(p, q, rear[last]);
        }
        if (k === 0 || k === sections.length - 1) {
          cap(clay.facet, rear.concat(front.slice().reverse()), profile.concat(face.reverse()), k > 0);
        }
        previous = { front, places, rear, along };
      });
    }

    // Where each tile's own points start, in the order of grid.tiles, and
    // where the last one's end: each tile is built whole before the next.
    const starts = [];
    laid.forEach(({ size, left, right, bottom, top, wide, tall, slant, shaped, sections, own: pieceBack }) => {
      starts.push(clay.size());
      if (sections) {
        channelSolid(sections);
        return;
      }
      if (shaped && shaped.parts) {
        const joined = { shared: new Map(), alongCut: shaped.alongCut };
        shaped.parts.forEach((part) => shapedSolid({ ...part, base: shaped.base }, joined));
        return;
      }
      if (shaped) {
        shapedSolid(shaped);
        return;
      }
      const own = shapes && shapes[size] ? shapes[size] : shape;
      if (slant && own) {
        slantedSolid(tall, slant, backOf(own, bottom, top));
        return;
      }
      const xs = wide.places;
      const ys = tall.places;
      const nx = xs.length;
      const ny = ys.length;
      const face = (j, i) => {
        const row = tall.samples[j];
        const column = wide.samples[i];
        return row < 0 || column < 0 ? depth : heights[row * columns + column];
      };

      // The face, facing out of the wall. Its edge points are the edges of
      // the sides too.
      const front = [];
      for (let j = 0; j < ny; j += 1) {
        for (let i = 0; i < nx; i += 1) front.push(clay.point(xs[i], ys[j], face(j, i)));
      }
      for (let j = 0; j + 1 < ny; j += 1) {
        for (let i = 0; i + 1 < nx; i += 1) {
          const low = front[j * nx + i];
          const lowNext = front[j * nx + i + 1];
          const high = front[(j + 1) * nx + i];
          const highNext = front[(j + 1) * nx + i + 1];
          clay.smooth(low, lowNext, highNext);
          clay.smooth(low, highNext, high);
        }
      }
      const frontAt = (j, i) => front[j * nx + i];

      if (!own) {
        // A one-line tile's back follows its face, one coil nearer the wall.
        const rear = [];
        for (let j = 0; j < ny; j += 1) {
          for (let i = 0; i < nx; i += 1) rear.push(clay.point(xs[i], ys[j], face(j, i) - coil));
        }
        for (let j = 0; j + 1 < ny; j += 1) {
          for (let i = 0; i + 1 < nx; i += 1) {
            const low = rear[j * nx + i];
            const lowNext = rear[j * nx + i + 1];
            const high = rear[(j + 1) * nx + i];
            const highNext = rear[(j + 1) * nx + i + 1];
            clay.smooth(low, highNext, lowNext);
            clay.smooth(low, high, highNext);
          }
        }
        const rearAt = (j, i) => rear[j * nx + i];
        // Its bottom and top sides, one coil thick.
        for (let i = 0; i + 1 < nx; i += 1) {
          clay.facet(rearAt(0, i), rearAt(0, i + 1), frontAt(0, i + 1));
          clay.facet(rearAt(0, i), frontAt(0, i + 1), frontAt(0, i));
          clay.facet(rearAt(ny - 1, i), frontAt(ny - 1, i + 1), rearAt(ny - 1, i + 1));
          clay.facet(rearAt(ny - 1, i), frontAt(ny - 1, i), frontAt(ny - 1, i + 1));
        }
        // Its left and right ends, one coil thick all the way up.
        for (let j = 0; j + 1 < ny; j += 1) {
          clay.facet(rearAt(j, 0), frontAt(j + 1, 0), rearAt(j + 1, 0));
          clay.facet(rearAt(j, 0), frontAt(j, 0), frontAt(j + 1, 0));
          clay.facet(rearAt(j, nx - 1), rearAt(j + 1, nx - 1), frontAt(j + 1, nx - 1));
          clay.facet(rearAt(j, nx - 1), frontAt(j + 1, nx - 1), frontAt(j, nx - 1));
        }
        return;
      }

      // The back: a row of points straight across the tile at each point of
      // its outline. The bottom and top rows carry the face's columns, so
      // the bottom and top sides meet them point for point.
      // A piece's own back is its own, from its bottom edge to its top as it
      // is (requested 2026-12-07), never stretched to the box.
      const profile = pieceBack || backOf(own, bottom, top);
      const last = profile.length - 1;
      const backRows = profile.map(([v, out], k) => {
        const rowXs = k === 0 || k === last ? xs : [left, right];
        return { xs: rowXs, ids: rowXs.map((x) => clay.point(x, v, out)) };
      });
      for (let k = 0; k < last; k += 1) {
        stitch(clay.facet, backRows[k].ids, backRows[k].xs, backRows[k + 1].ids, backRows[k + 1].xs);
      }

      // The bottom and top sides, from the face's edge down to the back.
      const bottomBack = backRows[0].ids;
      const topBack = backRows[last].ids;
      for (let i = 0; i + 1 < nx; i += 1) {
        clay.facet(bottomBack[i], bottomBack[i + 1], frontAt(0, i + 1));
        clay.facet(bottomBack[i], frontAt(0, i + 1), frontAt(0, i));
        clay.facet(topBack[i], frontAt(ny - 1, i + 1), topBack[i + 1]);
        clay.facet(topBack[i], frontAt(ny - 1, i), frontAt(ny - 1, i + 1));
      }

      // The left and right ends: the back's outline up the tile and the
      // face's edge back down it, counter-clockwise across [up, out].
      [[0, false], [nx - 1, true]].forEach(([i, faceRight]) => {
        const outline = profile.slice();
        const ids = backRows.map((backRow) => backRow.ids[i === 0 ? 0 : backRow.ids.length - 1]);
        for (let j = ny - 1; j >= 0; j -= 1) {
          outline.push([ys[j], face(j, i)]);
          ids.push(frontAt(j, i));
        }
        cap(clay.facet, ids, outline, faceRight);
      });
    });

    // Each row's rail, across the whole wall: its end's outline carried from
    // the wall's left edge to its right edge. Tiles in steps each hang on a
    // short rail of their own, as long as the tile is wide (requested
    // 2026-12-07).
    const wood = builder();
    const rail = grid.rail;
    if (rail && Array.isArray(rail.section) && rail.section.length >= 3 && Array.isArray(rail.tops_mm)) {
      let section = rail.section.map(([up, out]) => [up, out]);
      if (area(section) < 0) section = section.reverse();
      const tall = Math.max(...section.map(([up]) => up));
      const runs = Array.isArray(rail.pieces) && rail.pieces.length
        ? rail.pieces.map((piece) => [piece.top_mm, piece.left_mm, piece.left_mm + piece.width_mm])
        : rail.tops_mm.map((railTop) => [railTop, 0, grid.width_mm]);
      runs.forEach(([railTop, from, to]) => {
        const outline = section.map(([up, out]) => [railTop - tall + up, out]);
        railEnd(wood, from, outline, false);
        railEnd(wood, to, outline, true);
        for (let k = 0; k < outline.length; k += 1) {
          railStrip(wood, [from, to], outline[k], [from, to], outline[(k + 1) % outline.length]);
        }
      });
    }
    starts.push(clay.size());
    return { clay: { ...clay.done(), starts }, wood: wood.done() };
  }

  // Each point's colour, three numbers a point: `plain` on every tile and
  // `marked` on the tiles listed ([{ row, column }]), or null when none of
  // the solid's tiles is listed (requested 2026-12-07: tiles that may sag are
  // red in 3D too). `solid` is wallSolids' clay, whose starts say where each
  // of the grid's tiles' points begin.
  function tileShades(solid, tiles, listed, plain, marked, support = marked) {
    const starts = solid && Array.isArray(solid.starts) ? solid.starts : null;
    if (!starts || !Array.isArray(tiles) || starts.length !== tiles.length + 1) return null;
    const wanted = new Map((listed || []).map((tile) =>
      [`${tile.row},${tile.column}`, tile.support ? support : marked]));
    const colors = tiles.map((tile) => wanted.get(`${tile.row},${tile.column}`));
    if (!colors.some(Boolean)) return null;
    const count = solid.positions.length / 3;
    const shades = new Float32Array(count * 3);
    for (let at = 0; at < count; at += 1) shades.set(plain, at * 3);
    colors.forEach((color, index) => {
      if (!color) return;
      for (let at = starts[index]; at < starts[index + 1]; at += 1) shades.set(color, at * 3);
    });
    return shades;
  }

  // What of the wall a camera at `eye` looking at `target` sees (requested
  // 2026-12-09), plain arithmetic so a check can run it without a page:
  // `facing`, whether it looks at the wall's front, square enough to read
  // its layers; `box`, [left, bottom, right, top] of the wall in the
  // picture, across the middle of the clay's depth and kept on the wall
  // (the whole wall when an edge of the picture looks past the wall's
  // plane), or null; `focus`, the point in the middle of the picture; and
  // `mmPerPx`, how many of the wall's millimetres one pixel up the picture
  // spans there. `aspect` is the picture's width over its height, `tall`
  // its height in pixels.
  function sight({ eye, target, aspect, tall, width, height, deep, field = FIELD }) {
    const unit = (a) => {
      const length = Math.hypot(a[0], a[1], a[2]) || 1;
      return [a[0] / length, a[1] / length, a[2] / length];
    };
    const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
    const toward = unit([eye[0] - target[0], eye[1] - target[1], eye[2] - target[2]]);
    const none = { facing: false, box: null, focus: null, mmPerPx: Infinity };
    if (!(toward[2] > FACING) || !(tall > 0) || !(aspect > 0)) return none;
    const right = unit(cross([0, 1, 0], toward));
    const upward = cross(toward, right);
    const slope = Math.tan((field * Math.PI) / 360);
    const plane = Math.max(0, deep) / 2;
    // Where the line of sight through a point of the picture, -1 to 1 each
    // way, meets the wall's plane, and how far along it; null if never.
    const hit = (sx, sy) => {
      const way = [0, 1, 2].map((k) => -toward[k] + right[k] * sx * slope * aspect + upward[k] * sy * slope);
      if (!(way[2] < -1e-12)) return null;
      const t = (plane - eye[2]) / way[2];
      return t > 0 ? [eye[0] + t * way[0], eye[1] + t * way[1], t] : null;
    };
    const middle = hit(0, 0);
    if (!middle) return none;
    const corners = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([sx, sy]) => hit(sx, sy));
    let box = [0, 0, width, height];
    if (corners.every(Boolean)) {
      const xs = corners.map((corner) => corner[0]);
      const ys = corners.map((corner) => corner[1]);
      box = [
        Math.max(0, Math.min(...xs)),
        Math.max(0, Math.min(...ys)),
        Math.min(width, Math.max(...xs)),
        Math.min(height, Math.max(...ys)),
      ];
    }
    return {
      facing: true,
      box: box[2] > box[0] && box[3] > box[1] ? box : null,
      focus: [middle[0], middle[1]],
      mmPerPx: (2 * middle[2] * slope) / tall,
    };
  }

  // The corners of a solid with the triangles of the tiles listed left out:
  // each tile's triangles use its own points alone, from starts[k] up to
  // starts[k + 1], so a triangle is known by its first point. The smooth
  // triangles still come first, `smooth` of them.
  function cornersWithout(solid, listed) {
    const { corners, starts } = solid;
    const smooth = Number.isInteger(solid.smooth) ? solid.smooth : corners.length;
    const tiles = starts.length - 1;
    const drop = new Uint8Array(Math.max(0, tiles));
    listed.forEach((index) => {
      if (Number.isInteger(index) && index >= 0 && index < tiles) drop[index] = 1;
    });
    const owner = (point) => {
      let low = 0;
      let high = tiles - 1;
      while (low < high) {
        const mid = (low + high + 1) >> 1;
        if (starts[mid] <= point) low = mid;
        else high = mid - 1;
      }
      return low;
    };
    const kept = new Uint32Array(corners.length);
    let count = 0;
    let keptSmooth = 0;
    for (let at = 0; at + 2 < corners.length; at += 3) {
      if (tiles > 0 && drop[owner(corners[at])]) continue;
      kept[count] = corners[at];
      kept[count + 1] = corners[at + 1];
      kept[count + 2] = corners[at + 2];
      count += 3;
      if (at < smooth) keptSmooth = count;
    }
    return { corners: kept.slice(0, count), smooth: keptSmooth };
  }

  // The 3D views open now, each able to take the 3D mouse's motion while it
  // shows (requested 2026-12-10: the 3D mouse moved Mesh Mode's view only).
  const openViews = new Set();

  // The Mac shell's 3D-mouse report, handed on by Mesh Mode's entry point
  // (window.claylineSpaceMouse.motion in viewport3d.js) when its own view is
  // not showing: the wall view showing takes it. Whether any view moved.
  function spaceMouseMotion(tx, ty, tz, rx, ry, rz, reports) {
    const raw = [tx, ty, tz, rx, ry, rz].map(Number);
    if (!raw.every(Number.isFinite)) return false;
    for (const view of openViews) {
      if (view(raw, reports)) return true;
    }
    return false;
  }

  // The smooth triangles come first and are drawn with the first material,
  // the facets after them with the second. The points' leans come from the
  // smooth triangles alone, so the relief's edges shade as the relief does
  // where the facets share their points.
  function geometryOf({ positions, corners, smooth = corners.length }) {
    const THREE = window.THREE;
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    geometry.setIndex(new THREE.BufferAttribute(corners.subarray(0, smooth), 1));
    geometry.computeVertexNormals();
    geometry.setIndex(new THREE.BufferAttribute(corners, 1));
    geometry.addGroup(0, smooth, 0);
    if (corners.length > smooth) geometry.addGroup(smooth, corners.length - smooth, 1);
    return geometry;
  }

  function open(host, options = {}) {
    const THREE = window.THREE;
    const looked = options && typeof options.looked === "function" ? options.looked : null;
    if (!host || !THREE || typeof THREE.WebGLRenderer !== "function") return null;
    let renderer = null;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: !!window.claylineFinish });
    } catch {
      // No 3D on this computer: the page says so in a sentence instead.
      return null;
    }
    const canvas = renderer.domElement;
    // WKWebView loses drawing contexts under pressure: 1.5 is plenty for
    // matte clay, as in Mesh Mode.
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
    host.append(canvas);

    const scene = new THREE.Scene();
    function refreshAppearance() {
      const paper = window.claylineAppearance?.dark ? 0x24221e : PAPER;
      renderer.setClearColor(paper, window.claylineFinish ? 0 : 1);
      if (!window.claylineFinish) scene.background = new THREE.Color(paper);
    }
    refreshAppearance();
    const camera = new THREE.PerspectiveCamera(FIELD, 1, 1, 10000);
    camera.up.set(0, 1, 0);
    // Soft light from all round, and one light from over the viewer's left
    // shoulder, whichever way the view is turned, so the relief's shape reads
    // from in front and a tile's back reads from behind. Together they light
    // a face turned to the viewer at about full strength, so the wall keeps
    // its own colour.
    scene.add(new THREE.HemisphereLight(0xffffff, 0xdcd5c8, 0.7));
    const sun = new THREE.DirectionalLight(0xffffff, 0.5);
    scene.add(sun);
    scene.add(sun.target);

    // Every surface is seen from its own side only: the wall from in front,
    // so from behind it the backs of the tiles and their rails show.
    const wallMaterial = window.claylineFinish
      ? new THREE.MeshBasicMaterial({ transparent: true, depthWrite: false })
      : new THREE.MeshLambertMaterial({ color: WALL });
    const clayMaterial = new THREE.MeshLambertMaterial({ color: CLAY });
    // A tile's sides and back, each flat piece shaded flat.
    const clayFacets = new THREE.MeshLambertMaterial({ color: CLAY, flatShading: true });
    const finishFace = window.claylineFinish?.coat(clayMaterial, true);
    const finishSides = window.claylineFinish?.coat(clayFacets, true);
    const woodMaterial = new THREE.MeshLambertMaterial({ color: WOOD });
    // The same clay coloured point by point, while any tile is tinted.
    const tintedMaterial = new THREE.MeshLambertMaterial({ color: 0xffffff, vertexColors: true });
    const tintedFacets = new THREE.MeshLambertMaterial({
      color: 0xffffff, vertexColors: true, flatShading: true,
    });
    const plainShade = new THREE.Color(CLAY).toArray();
    const sagShade = new THREE.Color(SAGGING).toArray();
    const supportShade = new THREE.Color(0x227c79).toArray();
    let wall = null;
    let clay = null;
    let wood = null;
    // The clay shown and the tiles it was built from, and the tiles tinted.
    let shownSolid = null;
    let shownTiles = null;
    let tinted = [];
    let selection = null;
    // The part of the wall shown up close (requested 2026-12-09): its clay,
    // what it was built from, and the whole grid's tiles it stands in for.
    let near = null;
    let nearSolid = null;
    let nearTiles = null;
    // Whether the view has moved since the page was last told where it looks.
    let moved = false;

    // Where the view looks, how far from it, and from which way.
    const look = {
      target: new THREE.Vector3(),
      distance: 1000,
      turn: START_TURN,
      tilt: START_TILT,
    };
    // The wall's size, which way of looking was chosen last, and whether the
    // view is still as it was framed: until the potter turns, slides or zooms
    // it, a new size of window frames the wall again the way chosen.
    let size = null;
    let chosen = "first";
    let untouched = true;
    let closed = false;
    let lost = false;
    let frame = 0;

    // Which way the eye is from the middle of the view.
    function towardEye() {
      return new THREE.Vector3(
        Math.cos(look.tilt) * Math.sin(look.turn),
        Math.sin(look.tilt),
        Math.cos(look.tilt) * Math.cos(look.turn),
      );
    }

    // How near the middle of the view the eye may come from `toward`. Never
    // inside the box round the wall, its tiles and its rails, so a zoom or a
    // turn never puts the eye in the clay: looking along a long wall, its
    // middle is far inside it (Side, 2026-12-07). The room left past the box
    // is more than the nearest the camera draws, a 200th of the distance.
    function nearest(toward) {
      const reach = size ? Math.max(size.width, size.height, 1) : 1000;
      const least = reach * 0.05;
      if (!size) return least;
      const from = [look.target.x, look.target.y, look.target.z];
      const way = [toward.x, toward.y, toward.z];
      const most = [size.width, size.height, size.deep];
      let enter = -Infinity;
      let leave = Infinity;
      for (let axis = 0; axis < 3; axis += 1) {
        if (Math.abs(way[axis]) < 1e-12) {
          // Looking square to this way: in the box's span or never in it.
          if (from[axis] < 0 || from[axis] > most[axis]) return least;
          continue;
        }
        const a = -from[axis] / way[axis];
        const b = (most[axis] - from[axis]) / way[axis];
        enter = Math.max(enter, Math.min(a, b));
        leave = Math.min(leave, Math.max(a, b));
      }
      if (leave < Math.max(enter, 0)) return least;
      return Math.max(least, leave * 1.01 + reach * 0.01);
    }

    function place() {
      const toward = towardEye();
      const distance = Math.max(look.distance, nearest(toward));
      camera.position.copy(look.target).addScaledVector(toward, distance);
      camera.lookAt(look.target);
      const reach = size ? Math.max(size.width, size.height, size.deep) : 1000;
      camera.near = Math.max(0.5, distance / 200);
      camera.far = distance * 4 + reach * 4;
      camera.updateProjectionMatrix();
      // The light follows the view: up and to the left of it, and toward it.
      const right = new THREE.Vector3(1, 0, 0).applyQuaternion(camera.quaternion);
      const upward = new THREE.Vector3(0, 1, 0).applyQuaternion(camera.quaternion);
      sun.target.position.copy(look.target);
      sun.position
        .copy(look.target)
        .addScaledVector(right, -reach)
        .addScaledVector(upward, reach)
        .addScaledVector(toward, reach * 1.2);
      moved = true;
    }

    function draw() {
      frame = 0;
      if (closed || lost) return;
      renderer.render(scene, camera);
      tell();
    }

    // Where the view looks, told once it has drawn there (requested
    // 2026-12-09), so the page's answer never runs inside a show().
    function tell() {
      if (!looked || !moved || !size) return;
      moved = false;
      try {
        looked(sight({
          eye: camera.position.toArray(),
          target: look.target.toArray(),
          aspect: camera.aspect,
          tall: host.clientHeight,
          width: size.width,
          height: size.height,
          deep: size.deep,
        }));
      } catch {
        // The view goes on as it was.
      }
    }

    function repaint() {
      refreshAppearance();
      drawSoon();
    }
    window.addEventListener("claylineappearance", repaint);

    function drawSoon() {
      if (closed || frame) return;
      frame = window.requestAnimationFrame(draw);
    }

    // The whole wall in view, looked at the way chosen last: near enough
    // that every corner of the wall and its tiles fits the picture, with a
    // little room round it.
    function frameWall() {
      if (!size) return;
      const slope = Math.tan((FIELD * Math.PI) / 360);
      const aspect = camera.aspect > 0 ? camera.aspect : 1;
      const way = VIEWS[chosen] || VIEWS.first;
      look.turn = way.turn;
      look.tilt = way.tilt;
      look.target.set(size.width / 2, size.height / 2, size.deep / 2);
      const toward = new THREE.Vector3(
        Math.cos(way.tilt) * Math.sin(way.turn),
        Math.sin(way.tilt),
        Math.cos(way.tilt) * Math.cos(way.turn),
      );
      const right = new THREE.Vector3(0, 1, 0).cross(toward).normalize();
      const upward = toward.clone().cross(right);
      let distance = 0;
      for (const x of [-size.width / 2, size.width / 2]) {
        for (const y of [-size.height / 2, size.height / 2]) {
          for (const z of [-size.deep / 2, size.deep / 2]) {
            const corner = new THREE.Vector3(x, y, z);
            const sideways = Math.abs(corner.dot(right)) / (slope * aspect);
            const up = Math.abs(corner.dot(upward)) / slope;
            const room = window.claylineFinish ? 1.28 : FRAME_ROOM;
            distance = Math.max(distance, corner.dot(toward) + room * Math.max(sideways, up));
          }
        }
      }
      look.distance = Math.max(distance, 1);
      untouched = true;
      place();
    }

    // Front, Side or Back: the view turned to look at the wall that way.
    function view(name) {
      if (closed || !Object.prototype.hasOwnProperty.call(VIEWS, name)) return;
      chosen = name;
      frameWall();
      drawSoon();
    }

    function fit() {
      if (closed) return;
      const wide = host.clientWidth;
      const tall = host.clientHeight;
      // A hidden host has no size: the view waits until it has one.
      if (!(wide > 0 && tall > 0)) return;
      renderer.setSize(wide, tall);
      camera.aspect = wide / tall;
      if (untouched) frameWall();
      else place();
      drawSoon();
    }

    // Puts `geometry` in the mesh held, or in a new one, letting go of the
    // shape it held before. No geometry takes the mesh away.
    function swap(mesh, geometry, material) {
      if (mesh) {
        mesh.geometry.dispose();
        if (!geometry) {
          scene.remove(mesh);
          return null;
        }
        mesh.geometry = geometry;
        return mesh;
      }
      if (!geometry) return null;
      const made = new THREE.Mesh(geometry, material);
      scene.add(made);
      return made;
    }

    function show(grid, layerPitch) {
      if (closed || !grid) return;
      // The part shown up close was of the wall before.
      dropNear();
      // A grid that says where its tiles are is drawn tile by tile, whole;
      // one that does not, as its front alone.
      const whole = Array.isArray(grid.tiles) && grid.tiles.length > 0;
      const solids = whole ? wallSolids(grid) : { clay: wallGeometry(grid), wood: null };
      clay = swap(clay, geometryOf(solids.clay), [clayMaterial, clayFacets]);
      finishFace?.(clay?.geometry, layerPitch);
      finishSides?.(clay?.geometry, layerPitch);
      if (finishFace) canvas.dataset.clayView = "wall";
      shownSolid = solids.clay;
      shownTiles = whole ? grid.tiles : null;
      paint();
      const hasWood = solids.wood && solids.wood.corners.length > 0;
      wood = swap(wood, hasWood ? geometryOf(solids.wood) : null, woodMaterial);
      const railDeep = hasWood && grid.rail ? Number(grid.rail.thickness_mm) || 0 : 0;
      const next = {
        width: grid.width_mm,
        height: grid.height_mm,
        deep: Math.max(highest(grid), railDeep),
      };
      // The wall the tiles hang on, a little larger than the piece, behind it.
      const margin = Math.max(next.width, next.height) * 0.08;
      if (window.claylineFinish) {
        wallMaterial.map?.dispose();
        wallMaterial.map = window.claylineFinish.wallShadow(grid, margin);
        wallMaterial.needsUpdate = true;
      }
      const plane = new THREE.PlaneGeometry(next.width + 2 * margin, next.height + 2 * margin);
      if (wall) {
        wall.geometry.dispose();
        wall.geometry = plane;
      } else {
        wall = new THREE.Mesh(plane, wallMaterial);
        scene.add(wall);
      }
      wall.position.set(next.width / 2, next.height / 2, 0);
      // A new wall is framed again; the same wall keeps the view it was
      // turned to, so a change of settings does not throw it away.
      const same = size
        && Math.abs(next.width / size.width - 1) < 0.01
        && Math.abs(next.height / size.height - 1) < 0.01;
      size = next;
      if (!same) untouched = true;
      // fit frames an untouched view for the host's own shape.
      fit();
      if (untouched) frameWall();
      else place();
      drawSoon();
    }

    // The tinted tiles' red over the clay shown, or the plain clay when none
    // of its tiles is tinted; the part shown up close too.
    function paint() {
      [[clay, shownSolid, shownTiles], [near, nearSolid, nearTiles]].forEach(([mesh, solid, tiles]) => {
        if (!mesh) return;
        if (finishFace) {
          // A byte per vertex keeps the same finish for all tiles, including
          // those raised for inspection or marked by the sag check.
          let marks = mesh.geometry.getAttribute("clayMark");
          if (!marks) {
            marks = new THREE.BufferAttribute(new Uint8Array(mesh.geometry.getAttribute("position").count), 1);
            mesh.geometry.setAttribute("clayMark", marks);
          } else marks.array.fill(0);
          if (tiles && solid.starts && (selection || tinted.length)) {
            const marksByTile = new Map(tinted.map((t) => [`${t.row},${t.column}`, t.support ? 4 : 2]));
            tiles.forEach(({ row, column }, i) => {
              const picked = selection && selection.row === row && selection.column === column;
              const mark = (picked ? 1 : 0) + (marksByTile.get(`${row},${column}`) || 0);
              if (mark) marks.array.fill(mark, solid.starts[i], solid.starts[i + 1]);
            });
          }
          marks.needsUpdate = true;
          return;
        }
        const shades = tileShades(solid, tiles, tinted, plainShade, sagShade, supportShade);
        if (shades) {
          mesh.geometry.setAttribute("color", new THREE.BufferAttribute(shades, 3));
          mesh.material = [tintedMaterial, tintedFacets];
        } else {
          if (mesh.geometry.getAttribute("color")) mesh.geometry.deleteAttribute("color");
          mesh.material = [clayMaterial, clayFacets];
        }
      });
    }

    // The whole grid's clay with the tiles listed left out, or all of it.
    function corners(listed) {
      if (!clay || !shownSolid) return;
      const solid = listed && Array.isArray(shownSolid.starts)
        ? cornersWithout(shownSolid, listed)
        : { corners: shownSolid.corners, smooth: shownSolid.smooth ?? shownSolid.corners.length };
      const geometry = clay.geometry;
      geometry.setIndex(new THREE.BufferAttribute(solid.corners, 1));
      geometry.clearGroups();
      geometry.addGroup(0, solid.smooth, 0);
      if (solid.corners.length > solid.smooth) geometry.addGroup(solid.smooth, solid.corners.length - solid.smooth, 1);
    }

    // The part of the wall in view, one row to each printed layer
    // (requested 2026-12-09): its tiles drawn from it, in place of the whole
    // grid's. Null, or a part with no tile whole in it, puts the whole
    // grid's tiles back.
    function showPart(part) {
      if (closed) return;
      const usable = part && shownTiles && Array.isArray(part.tiles) && part.tiles.length > 0
        && Array.isArray(part.inside) && part.inside.length === part.tiles.length;
      if (!usable) {
        dropNear();
        drawSoon();
        return;
      }
      const solids = wallSolids(part);
      near = swap(near, geometryOf(solids.clay), [clayMaterial, clayFacets]);
      near.position.set(part.x_mm, part.y_mm, 0);
      nearSolid = solids.clay;
      nearTiles = part.tiles;
      corners(part.inside);
      paint();
      drawSoon();
    }

    function dropNear() {
      if (!near) return;
      near = swap(near, null);
      nearSolid = null;
      nearTiles = null;
      corners(null);
    }

    function tint(tiles, support = []) {
      if (closed) return;
      // Red for a print issue wins if a tile is also marked for its backing.
      tinted = support.map(({ row, column }) => ({ row, column, support: true }));
      if (Array.isArray(tiles)) tinted.push(...tiles.map(({ row, column }) => ({ row, column })));
      paint();
      drawSoon();
    }

    function select(tile) {
      if (closed || !finishFace) return;
      if (selection?.row === tile?.row && selection?.column === tile?.column) return;
      selection = tile ? { row: tile.row, column: tile.column } : null;
      paint();
      drawSoon();
    }

    function inspect(event) {
      if (closed || !shownTiles || !clay || typeof options?.pick !== "function") return;
      const rect = canvas.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const ray = new THREE.Raycaster();
      ray.setFromCamera({
        x: 2 * (event.clientX - rect.left) / rect.width - 1,
        y: 1 - 2 * (event.clientY - rect.top) / rect.height,
      }, camera);
      const hit = ray.intersectObjects([clay, near, wood].filter(Boolean), false)[0];
      if (!hit || hit.object === wood) return options.pick(null);
      // Use the vertex index, not the face number. The index buffer drops
      // whole tiles when a more detailed part is shown close to the camera.
      const detail = hit.object === near;
      const starts = (detail ? nearSolid : shownSolid)?.starts;
      const tiles = detail ? nearTiles : shownTiles;
      if (!starts || !tiles || starts.length !== tiles.length + 1) return;
      const v = hit.face.a;
      const i = starts.findIndex((start) => start > v) - 1;
      if (i >= 0) options.pick(tiles[i]);
    }

    // Turning, zooming and sliding. A drag turns the view round the middle of
    // the wall; a right-drag or a shift-drag slides it; the wheel zooms
    // toward the middle, never into the wall; a double-click puts the first
    // view back.
    let drag = null;

    const direction = (axis) => window.claylineNavigation?.sign(axis) ?? 1;

    function onDown(event) {
      if (closed) return;
      event.preventDefault();
      drag = {
        tap: event.button === 0 && !event.shiftKey && !!options?.pick,
        x: event.clientX,
        y: event.clientY,
        slide: event.button === 2 || event.button === 1 || event.shiftKey,
      };
      canvas.setPointerCapture?.(event.pointerId);
      canvas.classList.add("is-turning");
    }

    function onMove(event) {
      if (!drag || closed) return;
      const dx = event.clientX - drag.x;
      const dy = event.clientY - drag.y;
      if (drag.tap && Math.hypot(dx, dy) <= 4) return;
      drag.tap = false;
      drag.x = event.clientX;
      drag.y = event.clientY;
      if (!dx && !dy) return;
      untouched = false;
      if (drag.slide) {
        // One pixel slides the wall by one pixel's worth at its middle.
        const tall = host.clientHeight || 1;
        const away = camera.position.distanceTo(look.target);
        const step = direction("pan") * (2 * away * Math.tan((FIELD * Math.PI) / 360)) / tall;
        const right = new THREE.Vector3(1, 0, 0).applyQuaternion(camera.quaternion);
        const upward = new THREE.Vector3(0, 1, 0).applyQuaternion(camera.quaternion);
        look.target.addScaledVector(right, -dx * step);
        look.target.addScaledVector(upward, dy * step);
      } else {
        // All the way round, kept within one turn either way.
        look.turn -= dx * TURN_PER_PIXEL * direction("horizontal");
        look.turn = Math.atan2(Math.sin(look.turn), Math.cos(look.turn));
        look.tilt = Math.max(-MOST_TILT, Math.min(MOST_TILT, look.tilt + dy * TURN_PER_PIXEL * direction("vertical")));
      }
      place();
      drawSoon();
    }

    function onUp(event) {
      if (!drag) return;
      const tap = drag.tap && event.type === "pointerup"
        && Math.hypot(event.clientX - drag.x, event.clientY - drag.y) <= 4;
      drag = null;
      canvas.releasePointerCapture?.(event.pointerId);
      canvas.classList.remove("is-turning");
      if (tap) inspect(event);
    }

    function onWheel(event) {
      if (closed || !size) return;
      event.preventDefault();
      const reach = Math.max(size.width, size.height, 1);
      const scale = Math.exp(Math.max(-60, Math.min(60, event.deltaY)) * 0.004 * direction("scroll"));
      // From where the eye is now, and never into the wall.
      const least = nearest(towardEye());
      const now = Math.max(look.distance, least);
      look.distance = Math.max(least, Math.min(reach * 10, now * scale));
      untouched = false;
      place();
      drawSoon();
    }

    function onDouble(event) {
      event.preventDefault();
      if (!size) return;
      chosen = "first";
      frameWall();
      drawSoon();
    }

    // The 3D mouse (requested 2026-12-10) moves this view as it moves Mesh
    // Mode's, with the same smoothing, speed and factors (Refab's, read from
    // Mesh Mode's entry point): a twist turns the view round the wall, a tilt
    // forward or back tilts it, a slide or lift slides it, and a push or pull
    // zooms, never into the wall. A tilt to the side, which rolls Mesh Mode's
    // view, leaves this one upright, as the mouse does. Only the view moves.
    const smoothed = [0, 0, 0, 0, 0, 0];

    function showing() {
      if (closed || lost || !size || !host.isConnected) return false;
      if (document.visibilityState === "hidden") return false;
      if (!host.getClientRects().length) return false;
      return host.clientWidth > 0 && host.clientHeight > 0;
    }

    function spaceMouse(raw, reports) {
      const mouse = window.claylineSpaceMouse;
      const tuning = mouse && mouse.tuning;
      if (!tuning || typeof mouse.deltas !== "function" || !showing()) return false;
      const count = Math.max(1, Math.min(tuning.maxReportsPerCall, Math.floor(Number(reports)) || 1));
      const sample = raw.map((value) => Math.max(-tuning.axisLimit, Math.min(tuning.axisLimit, value)));
      const blend = Math.max(0.08, 1 - 0.9 * tuning.smoothing);
      const degree = Math.PI / 180;
      const reach = Math.max(size.width, size.height, 1);
      const middle = new THREE.Vector3(size.width / 2, size.height / 2, size.deep / 2);
      const radius = Math.max(1, Math.hypot(size.width, size.height, size.deep) / 2);
      const lens = Math.tan((FIELD * degree) / 2) / Math.tan((tuning.refabFovDegrees * degree) / 2);
      for (let report = 0; report < count; report += 1) {
        for (let axis = 0; axis < 6; axis += 1) smoothed[axis] += blend * (sample[axis] - smoothed[axis]);
        const step = mouse.deltas(...smoothed.map((value) => value * tuning.speed));
        if (step.orbitX) {
          look.turn += step.orbitX * tuning.degreesPerUnit * degree;
          look.turn = Math.atan2(Math.sin(look.turn), Math.cos(look.turn));
        }
        if (step.orbitY) {
          look.tilt = Math.max(-MOST_TILT, Math.min(MOST_TILT, look.tilt + step.orbitY * tuning.degreesPerUnit * degree));
        }
        if (step.panX || step.panY) {
          const toward = towardEye();
          const right = new THREE.Vector3(0, 1, 0).cross(toward).normalize();
          const upward = toward.clone().cross(right);
          const away = Math.max(look.distance, nearest(toward));
          const slide = tuning.panPerUnit * (away / tuning.refabDistancePerRadius) * lens;
          const next = look.target.clone()
            .addScaledVector(right, -step.panX * slide)
            .addScaledVector(upward, step.panY * slide);
          // As in Mesh Mode, it stops six of the wall's half-widths out; a
          // view already taken further is never pulled back.
          const bound = Math.max(Math.min(tuning.panLimit, radius * tuning.panLimitRadii), middle.distanceTo(look.target));
          const after = middle.distanceTo(next);
          if (after > bound) next.sub(middle).multiplyScalar(bound / after).add(middle);
          if ([next.x, next.y, next.z].every(Number.isFinite)) look.target.copy(next);
        }
        if (step.zoom) {
          const least = nearest(towardEye());
          const now = Math.max(look.distance, least);
          const scale = Math.exp(Math.max(-tuning.zoomLimit, Math.min(tuning.zoomLimit, step.zoom)) * tuning.zoomPerUnit);
          look.distance = Math.max(least, Math.min(reach * 10, now * scale));
        }
      }
      untouched = false;
      place();
      drawSoon();
      return true;
    }
    openViews.add(spaceMouse);

    const noMenu = (event) => event.preventDefault();
    // A lost context is waited out; the view draws again once it is back.
    const onLost = (event) => {
      event.preventDefault();
      lost = true;
    };
    const onRestored = () => {
      lost = false;
      drawSoon();
    };

    canvas.addEventListener("pointerdown", onDown);
    canvas.addEventListener("pointermove", onMove);
    canvas.addEventListener("pointerup", onUp);
    canvas.addEventListener("pointercancel", onUp);
    canvas.addEventListener("wheel", onWheel, { passive: false });
    canvas.addEventListener("dblclick", onDouble);
    canvas.addEventListener("contextmenu", noMenu);
    canvas.addEventListener("webglcontextlost", onLost);
    canvas.addEventListener("webglcontextrestored", onRestored);

    // The view follows its host's size.
    let watcher = null;
    if (typeof ResizeObserver === "function") {
      watcher = new ResizeObserver(() => fit());
      watcher.observe(host);
    } else {
      window.addEventListener("resize", fit);
    }

    function close() {
      if (closed) return;
      closed = true;
      openViews.delete(spaceMouse);
      if (frame) window.cancelAnimationFrame(frame);
      frame = 0;
      if (watcher) watcher.disconnect();
      else window.removeEventListener("resize", fit);
      window.removeEventListener("claylineappearance", repaint);
      canvas.removeEventListener("pointerdown", onDown);
      canvas.removeEventListener("pointermove", onMove);
      canvas.removeEventListener("pointerup", onUp);
      canvas.removeEventListener("pointercancel", onUp);
      canvas.removeEventListener("wheel", onWheel);
      canvas.removeEventListener("dblclick", onDouble);
      canvas.removeEventListener("contextmenu", noMenu);
      canvas.removeEventListener("webglcontextlost", onLost);
      canvas.removeEventListener("webglcontextrestored", onRestored);
      if (near) near.geometry.dispose();
      if (clay) clay.geometry.dispose();
      if (wood) wood.geometry.dispose();
      if (wall) wall.geometry.dispose();
      clayMaterial.dispose();
      clayFacets.dispose();
      tintedMaterial.dispose();
      tintedFacets.dispose();
      woodMaterial.dispose();
      wallMaterial.map?.dispose();
      wallMaterial.dispose();
      renderer.dispose();
      // The context is handed back at once: WKWebView keeps only a few.
      renderer.forceContextLoss();
      canvas.remove();
    }

    fit();
    return { show, view, close, tint, showPart, select };
  }

  window.claylineTessView3d = Object.freeze({
    open, wallGeometry, wallSolids, geometryOf, earClip, thinned, tileShades, sight, cornersWithout, spaceMouseMotion,
  });
})();
