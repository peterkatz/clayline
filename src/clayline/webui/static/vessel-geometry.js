"use strict";

// Vessel coordinates are in mm, Z up. The editor, its live model and the OBJ
// on the bed share the same wall curve and footprint. The base and any open
// rim are capped for Mesh Mode. A pointed wall ends at one shared vertex.
((root, factory) => {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.ClaylineVesselGeometry = api;
})(typeof window !== "undefined" ? window : globalThis, () => {
  const TAU = 2 * Math.PI;
  const footprints = ["circle", "oval", "polygon", "star", "flower"];
  const maxOutlineNodes = 64;
  const inRange = (x, lo, hi) => Number.isFinite(x) && x >= lo && x <= hi;
  const minReach = .1, turnedMin = .02, maxReach = .85, autoReach = 1 / 3;
  // Two vertical reaches, followed by either one shared tangent or two
  // independent tangents (below, above). An omitted tangent stays automatic.
  const turned = arm => arm?.length > 2;
  const split = arm => arm?.length === 4;
  const widestDot = points => Math.max(...points.map(p => p[1]));
  function validHandles(arm) {
    return Array.isArray(arm) && inRange(arm.length, 2, 4)
      && arm.slice(0, 2).every(v => inRange(v, turned(arm) ? turnedMin : minReach, maxReach))
      && arm.slice(2).every(v => inRange(v, -1e5, 1e5));
  }
  function validOutline(o) {
    return o && footprints.includes(o.footprint)
      && Number.isInteger(o.count) && inRange(o.count, 3, 12)
      && inRange(o.depth, .05, .6) && inRange(o.roundness, 0, 1)
      && (o.custom === undefined || customRing(o.custom) !== null);
  }

  // Recipes can also come from an imported OBJ. Bound the work before
  // allocating arrays. Only the very last handle may meet the axis.
  function validate(spec) {
    if (!validOutline(spec)
        || !inRange(spec.height, 10, 600) || !inRange(spec.diameter, 10, 600)
        || !inRange(spec.twist, -180, 180)
        || (spec.coneRim !== undefined && !inRange(spec.coneRim, .04, 1))) return false;
    const { points, handles, rim, transition } = spec;
    if (rim !== undefined || transition !== undefined) {
      if (!validOutline(rim) || !Array.isArray(transition) || transition.length !== 2
          || !transition.every(t => inRange(t, 0, 1))
          || transition[1] - transition[0] < .1 - 1e-9) return false;
    }
    if (!Array.isArray(points) || !inRange(points.length, 2, 12)) return false;
    if (handles !== undefined && (!Array.isArray(handles) || handles.length !== points.length
        || !handles.every(validHandles))) return false;
    let widest = 0, narrowest = 1;
    for (let i = 0; i < points.length; i++) {
      const p = points[i];
      if (!Array.isArray(p) || p.length !== 2 || !inRange(p[0], 0, 1)
          || (!inRange(p[1], .04 - 1e-9, 1) && !(i === points.length - 1 && p[1] === 0))
          || (i && p[0] - points[i - 1][0] < 0.03 - 1e-9)) return false;
      widest = Math.max(widest, p[1]);
      if (p[1]) narrowest = Math.min(narrowest, p[1]);
    }
    return points[0][0] === 0 && points[points.length - 1][0] === 1
      && narrowest >= .08 * widest - 1e-9
      && Math.abs(peak(points, handles) - 1) <= 1e-9;
  }

  // Shape-preserving cubic Hermite tangents: both sides share one slope at
  // a handle. A local peak, valley or flat section has zero slope. The curve
  // never overshoots a narrow neck or bulges beyond the widest handle.
  function slope(points, i) {
    const [z, r] = points[i];
    const before = points[i - 1], after = points[i + 1];
    if (!before) return (after[1] - r) / (after[0] - z);
    if (!after) return (r - before[1]) / (z - before[0]);
    const a = z - before[0], b = after[0] - z;
    const left = (r - before[1]) / a, right = (after[1] - r) / b;
    if (left * right <= 0) return 0;
    return 3 * (a + b) / ((a + 2 * b) / left + (2 * a + b) / right);
  }

  // Keep height monotone so every slice sees a single wall. A hand-turned
  // handle may extend beyond the dots, even on a cylinder. Stop it before
  // the axis. Bound the shared angle once for both sides of a smooth point.
  function grip(points, handles, i, direction) {
    const [z, r] = points[i], next = points[i + direction];
    if (!next) return null;
    const arm = handles?.[i], index = direction > 0 ? 1 : 0, span = next[0] - z;
    const minimum = turned(arm) ? turnedMin : minReach;
    let gradient = slope(points, i), space = Math.abs(next[1] - r);
    if (turned(arm)) {
      gradient = arm[split(arm) ? 2 + index : 2];
      const widest = widestDot(points);
      const room = h => gradient * h > 0 ? 2 * widest - r : Math.max(0, r - .04 * widest);
      for (const side of split(arm) ? [direction] : [-1, 1]) {
        if (!points[i + side]) continue;
        const h = points[i + side][0] - z;
        const bound = room(h) / (Math.abs(h) * minimum);
        gradient = Math.sign(gradient) * Math.min(Math.abs(gradient), bound);
      }
      space = room(span);
    }
    const limit = gradient ? Math.max(minimum, Math.min(maxReach, space / Math.abs(span * gradient))) : maxReach;
    const reach = Math.min(limit, arm?.[index] ?? autoReach);
    const dz = reach * span;
    return { point: [z + dz, r + gradient * dz], reach, minimum, limit, gradient, span: Math.abs(span) };
  }

  function cubic(a, b, c, d, u) {
    const v = 1 - u;
    return v * v * (v * a + 3 * u * b) + u * u * (3 * v * c + u * d);
  }

  // A rotated tangent can put the widest part between dots. Solve the
  // quadratic derivative of each affected Bézier, in its own parameter.
  // Include the turning heights in the mesh as well as the size readout.
  function peak(points, handles, stops) {
    let widest = widestDot(points);
    if (!handles) return widest;
    for (let i = 0; i + 1 < points.length; i++) {
      if (!turned(handles[i]) && !turned(handles[i + 1])) continue;
      const [z, a] = points[i], [end, d] = points[i + 1];
      const [x, b] = grip(points, handles, i, 1).point;
      const [y, c] = grip(points, handles, i + 1, -1).point;
      const A = d - 3*c + 3*b - a, B = 2*(a - 2*b + c), C = b - a;
      const disc = B*B - 4*A*C;
      if (disc < 0) continue;
      const roots = Math.abs(A) < 1e-12 ? [-C / B]
        : [(-B + Math.sqrt(disc)) / (2*A), (-B - Math.sqrt(disc)) / (2*A)];
      for (const u of roots) {
        if (!(u > 0 && u < 1)) continue;
        widest = Math.max(widest, cubic(a, b, c, d, u));
        const t = cubic(z, x, y, end, u);
        if (stops && stops.every(value => Math.abs(value - t) > 1e-6)) stops.push(t);
      }
    }
    return widest;
  }

  function sample(points, t, handles) {
    if (t <= 0) return points[0][1];
    let i = 0;
    while (i + 1 < points.length && t >= points[i + 1][0]) i++;
    if (i === points.length - 1) return points[i][1];
    const [z, r] = points[i], [end, radius] = points[i + 1];
    const custom = turned(handles?.[i]) || turned(handles?.[i + 1]);
    if (t === z || (radius === r && !custom)) return r;
    const h = end - z, u = (t - z) / h;
    if (custom || (handles && (handles[i][1] !== autoReach || handles[i + 1][0] !== autoReach))) {
      // A lengthened handle changes height as well as width. Solve for the
      // height first so the drawing, inserted dots and sliced wall agree.
      const b = grip(points, handles, i, 1).point;
      const c = grip(points, handles, i + 1, -1).point;
      let lo = 0, hi = 1;
      for (let k = 0; k < 32; k++) {
        const mid = (lo + hi) / 2;
        if (cubic(z, b[0], c[0], end, mid) < t) lo = mid;
        else hi = mid;
      }
      return cubic(r, b[1], c[1], radius, (lo + hi) / 2);
    }
    return r + (radius - r) * u * u * (3 - 2 * u)
      + h * u * (1 - u) * ((1 - u) * slope(points, i) - u * slope(points, i + 1));
  }

  const polar = (angle, r) => [r * Math.cos(angle), r * Math.sin(angle)];
  const mix = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];

  // Trim the two edges at each corner and join them with a tangent quadratic.
  function cornerArcs({ footprint, count, depth, roundness }) {
    const n = footprint === "star" ? 2 * count : count;
    const vertices = Array.from({ length: n }, (_, i) =>
      polar(TAU * i / n, footprint === "star" && i % 2 ? 1 - depth : 1));
    const cut = roundness < 0.001 ? 0 : 0.46 * roundness;
    const arcs = vertices.map((p, i) => [
      mix(p, vertices[(i + n - 1) % n], cut), p, mix(p, vertices[(i + 1) % n], cut),
    ]);
    return { arcs, cut };
  }

  // Include the midpoint of each arc, so the true outer radius sets the diameter.
  function corners(spec) {
    const { arcs, cut } = cornerArcs(spec);
    const ring = [];
    let start = 0;
    for (let i = 0; i < arcs.length; i++) {
      const [a, p, b] = arcs[i];
      if (cut) {
        const bend = Math.hypot(a[0] + b[0] - 2 * p[0], a[1] + b[1] - 2 * p[1]);
        const steps = 2 * Math.max(1, Math.ceil(Math.sqrt(bend / 0.016)));
        if (!i) start = steps / 2;
        for (let j = 0; j < steps; j++) {
          const t = j / steps;
          ring.push(mix(mix(a, p, t), mix(p, b, t), t));
        }
      }
      const c = arcs[(i + 1) % arcs.length][0];
      const steps = Math.ceil(Math.hypot(c[0] - b[0], c[1] - b[1]) / 0.08);
      for (let j = 0; j < steps; j++) ring.push(mix(b, c, j / steps));
    }
    const radius = ring[start][0];
    return ring.slice(start).concat(ring.slice(0, start)).map(([x, y]) => [x / radius, y / radius]);
  }

  // Each anchor carries absolute incoming and outgoing cubic controls. Turn
  // the existing quadratic corners into exact cubics, and split each straight
  // polygon side so its middle can move without disturbing the two corners.
  function cornerNodes(spec) {
    const { arcs, cut } = cornerArcs(spec), n = arcs.length;
    const polygon = spec.footprint === "polygon", nodes = [];
    for (let i = 0; i < n; i++) {
      const [a, p, b] = arcs[i];
      const prev = arcs[(i + n - 1) % n][2], next = arcs[(i + 1) % n][0];
      const left = mix(a, prev, polygon ? 1 / 6 : 1 / 3);
      const right = mix(b, next, polygon ? 1 / 6 : 1 / 3);
      if (cut) {
        nodes.push([...a, ...left, ...mix(a, p, 2 / 3)], [...b, ...mix(b, p, 2 / 3), ...right]);
      } else nodes.push([...p, ...left, ...right]);
      if (polygon) nodes.push([...mix(b, next, .5), ...mix(b, next, 1 / 3), ...mix(b, next, 2 / 3)]);
    }
    const [a, p, b] = arcs[0], radius = (a[0] + 2 * p[0] + b[0]) / 4;
    return nodes.map(node => node.map(v => v / radius));
  }

  function outlineNodes(spec) {
    if (spec.custom) return spec.custom.map(node => node.slice());
    const { footprint, count, depth } = spec;
    if (footprint === "polygon" || footprint === "star") return cornerNodes(spec);
    // Anchor every flower tip, valley and the points halfway between. Its
    // polar formula expands into three circular motions at frequencies 1,
    // 1+count and 1-count. Blend standard cubic arc handles in the same
    // proportions so each segment agrees at its ends and its midpoint.
    const flower = footprint === "flower", n = flower ? 4 * count : 8;
    const yScale = footprint === "oval" ? .7 : 1;
    return Array.from({ length: n }, (_, i) => {
      const t = TAU * i / n;
      const handle = k => polar(t * k + Math.PI / 2, 4 / 3 * Math.tan(TAU * k / (4 * n)));
      const [x, y] = polar(t, flower ? 1 - depth * (1 - Math.cos(count * t)) / 2 : 1);
      const [dx, dy] = flower
        ? mix(handle(1), mix(handle(1 + count), handle(1 - count), .5), depth / 2) : handle(1);
      return [x, y * yScale, x - dx, (y - dy) * yScale, x + dx, (y + dy) * yScale];
    });
  }

  // Cap triangles and foot/rim alignment need a single, counter-clockwise
  // crossing of each ray. Never sort folded curves into a different shape.
  function customRing(nodes) {
    if (!Array.isArray(nodes) || !inRange(nodes.length, 3, maxOutlineNodes)) return null;
    let scale = 0;
    for (const node of nodes) {
      if (!Array.isArray(node) || node.length !== 6) return null;
      for (const v of node) if (!inRange(v, -3, 3)) return null;
      scale = Math.max(scale, Math.hypot(node[0], node[1]));
    }
    if (scale < 1e-6) return null;
    const points = [];
    const cross = (a, b) => a[0] * b[1] - a[1] * b[0];
    const ordered = (a, b) => cross(a, b) >= -1e-12 * scale * scale;
    const flat = (a, b, c) =>
      Math.hypot(a[0] - 2*b[0] + c[0], a[1] - 2*b[1] + c[1]) < .0015 * scale;
    // Split at least once to hit the middle of every rounded corner. Bound
    // the cubic's second derivative and require angularly ordered controls on
    // each piece, catching even folds that lie between its sampled endpoints.
    function trace(a, b, c, d, depth) {
      if (points.length >= 1024 || !ordered(a, b) || !ordered(c, d)) return false;
      if (depth && Math.hypot(d[0] - a[0], d[1] - a[1]) <= .08 * scale
          && flat(a, b, c) && flat(b, c, d) && ordered(b, c) && ordered(a, c) && ordered(b, d)) {
        if (cross(a, d) <= 0) return false;
        points.push(a);
        return true;
      }
      if (depth >= 12) return false;
      const ab = mix(a, b, .5), bc = mix(b, c, .5), cd = mix(c, d, .5);
      const left = mix(ab, bc, .5), right = mix(bc, cd, .5), mid = mix(left, right, .5);
      return trace(a, ab, left, mid, depth + 1) && trace(mid, right, cd, d, depth + 1);
    }
    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i], b = nodes[(i + 1) % nodes.length];
      if (!trace(a.slice(0, 2), a.slice(4), b.slice(2, 4), b.slice(0, 2), 0)) return null;
    }
    let seam = -1;
    const n = points.length;
    for (let i = 0; i < n; i++) {
      if (points[i][1] <= 0 && points[(i + 1) % n][1] > 0) {
        if (seam !== -1) return null; // More than one winding.
        seam = i;
      }
    }
    if (seam === -1) return null;
    // Put a single vertex on +X, even when the first anchor moved. Discard
    // neighboring rays closer than the tolerance used by sections().
    const a = points[seam], b = points[(seam + 1) % n];
    const ring = [[cross(a, b) / (b[1] - a[1]), 0]];
    let last = 0;
    for (let i = 1; i <= n; i++) {
      const [x, y] = points[(seam + i) % n];
      const theta = Math.atan2(y, x), angle = theta < 0 ? theta + TAU : theta;
      if (angle - last <= 1e-5 || TAU - angle <= 1e-5) continue;
      ring.push([x, y]);
      last = angle;
    }
    const radius = Math.max(...ring.map(([x, y]) => Math.hypot(x, y)));
    // Keep the entire sampled edge clear of the axis, including the nearest
    // point between samples at a narrow waist.
    for (let i = 0; i < ring.length; i++) {
      const [x, y] = ring[i], [u, v] = ring[(i + 1) % ring.length];
      const dx = u - x, dy = v - y;
      const t = Math.min(1, Math.max(0, -(x * dx + y * dy) / (dx * dx + dy * dy)));
      if (Math.hypot(x + t * dx, y + t * dy) < .08 * radius) return null;
    }
    return ring.map(([x, y]) => [x / radius, y / radius]);
  }

  // Always counter-clockwise from +X. No duplicate vertex at the seam.
  function outline(spec) {
    if (spec.custom) return customRing(spec.custom);
    const { footprint, count, depth } = spec;
    if (footprint === "polygon" || footprint === "star") return corners(spec);
    const n = footprint === "flower" ? Math.max(32, 4 * Math.ceil(40 / count)) * count : 160;
    return Array.from({ length: n }, (_, i) => {
      const angle = TAU * i / n;
      if (footprint === "oval") return [Math.cos(angle), 0.7 * Math.sin(angle)];
      return polar(angle, footprint === "flower" ? 1 - depth * (1 - Math.cos(count * angle)) / 2 : 1);
    });
  }

  // All the available outlines are star-shaped about the origin. A ray
  // through every corner of either outline lets us keep both original
  // perimeters, including straight sides, without pairing unrelated vertices.
  function sections(spec) {
    const foot = outline(spec);
    if (!spec.rim) return { foot };
    const rim = outline(spec.rim);
    if (foot.length === rim.length && foot.every(([x, y], i) =>
      x === rim[i][0] && y === rim[i][1])) return { foot };
    const angles = ring => ring.map(([x, y], i) => {
      // A rounded first corner may land a few ulps below the X axis.
      // Give the seam one ray, never one at both 0 and 2π.
      if (!i) return 0;
      const a = Math.atan2(y, x);
      return a < 0 ? a + TAU : a;
    });
    const a = angles(foot), b = angles(rim);
    const rays = [];
    for (const angle of a.concat(b).sort((x, y) => x - y)) {
      // Nearly coincident rays produce slivers when written as Float32.
      if (!rays.length || angle - rays.at(-1) > 1e-5) rays.push(angle);
    }
    function align(ring, turns) {
      let i = 0;
      return rays.map(angle => {
        while (i + 1 < turns.length && turns[i + 1] <= angle) i++;
        const [x, y] = ring[i], [u, v] = ring[(i + 1) % ring.length];
        const dx = Math.cos(angle), dy = Math.sin(angle);
        const r = (x * v - y * u) / (dx * (v - y) - dy * (u - x));
        return [dx * r, dy * r];
      });
    }
    return { foot: align(foot, a), rim: align(rim, b) };
  }

  function blend([start, end], t) {
    const u = Math.min(1, Math.max(0, (t - start) / (end - start)));
    return u * u * (3 - 2 * u);
  }

  // The two coefficients multiply unit-radius outlines. Refine until
  // linear interpolation tracks both, including the inflection of an S
  // curve where the midpoint alone would sit exactly on the chord.
  function shapedHeights(spec, morph) {
    const { points, handles, transition, height, twist } = spec;
    const stops = points.map(p => p[0]);
    const levels = [0];
    peak(points, handles, stops);
    if (morph) {
      for (const t of transition) {
        if (stops.every(z => Math.abs(t - z) > 1e-6)) stops.push(t);
      }
    }
    stops.sort((a, b) => a - b);
    function weights(t) {
      const r = sample(points, t, handles), b = morph ? r * blend(transition, t) : 0;
      return [r - b, b];
    }
    function split(a, b, start, end, depth) {
      const h = b - a, mid = a + h / 2;
      const error = u => {
        const [x, y] = weights(a + h * u), [p, q] = mix(start, end, u);
        return Math.abs(x - p) + Math.abs(y - q);
      };
      if (depth < 14 && (h * height > 6 || h * 16 > 1 || h * Math.abs(twist) > 2
          || error(.5) > .0008 || error(.25) > .0008 || error(.75) > .0008)) {
        const middle = weights(mid);
        split(a, mid, start, middle, depth + 1);
        split(mid, b, middle, end, depth + 1);
      } else levels.push(b);
    }
    for (let i = 1; i < stops.length; i++) {
      const a = stops[i - 1], b = stops[i];
      split(a, b, weights(a), weights(b), 0);
    }
    return levels;
  }

  // Start a ring exactly at every handle. Between them bound the linear
  // approximation error of a cubic by max |f''| / (8 * steps²), and keep
  // the twist between successive rings under two degrees even on a cylinder.
  function heights({ points, twist, height }) {
    const levels = [0];
    for (let i = 0; i + 1 < points.length; i++) {
      const [z, r] = points[i], [end, radius] = points[i + 1];
      const h = end - z, delta = radius - r;
      const a = h * slope(points, i), b = h * slope(points, i + 1);
      const curvature = Math.max(Math.abs(6 * delta - 4 * a - 2 * b),
        Math.abs(6 * delta - 2 * a - 4 * b));
      const steps = Math.ceil(Math.max(16 * h, height * h / 6,
        Math.abs(twist) * h / 2, Math.sqrt(curvature / 0.0064)));
      for (let j = 1; j < steps; j++) levels.push(z + h * j / steps);
      levels.push(end);
    }
    return levels;
  }

  function mesh(spec) {
    if (!validate(spec)) throw new RangeError("Invalid vessel dimensions or wall profile.");
    const { foot: ring, rim } = sections(spec);
    const levels = rim || spec.handles ? shapedHeights(spec, !!rim) : heights(spec);
    // A ring of coincident vertices would make half the last strip zero-area.
    // Reuse the top centre as the apex and join it to the last real ring.
    const pointed = spec.points.at(-1)[1] === 0;
    if (pointed) levels.pop();
    const n = ring.length, bottom = levels.length * n, top = bottom + 1;
    const positions = new Float32Array((bottom + 2) * 3);
    const indices = new Uint32Array(bottom * 6);
    let v = 0, f = 0;
    function triangle(a, b, c) {
      indices[f++] = a;
      indices[f++] = b;
      indices[f++] = c;
    }
    for (let row = 0; row < levels.length; row++) {
      const t = levels[row], radius = spec.diameter / 2 * sample(spec.points, t, spec.handles);
      const amount = rim ? blend(spec.transition, t) : 0;
      const angle = spec.twist * t * Math.PI / 180;
      const cos = radius * Math.cos(angle), sin = radius * Math.sin(angle);
      for (let i = 0; i < n; i++) {
        const [x, y] = rim ? mix(ring[i], rim[i], amount) : ring[i];
        positions[v++] = cos * x - sin * y;
        positions[v++] = sin * x + cos * y;
        positions[v++] = spec.height * t;
        if (row) {
          const a = (row - 1) * n + i, b = (row - 1) * n + (i + 1) % n;
          triangle(a, b, b + n);
          triangle(a, b + n, a + n);
        }
      }
    }
    const sideCount = f + (pointed ? n * 3 : 0);
    positions[3 * top + 2] = spec.height;
    if (!pointed) for (let i = 0; i < n; i++) triangle(bottom, (i + 1) % n, i);
    for (let i = 0; i < n; i++) triangle(top, bottom - n + i, bottom - n + (i + 1) % n);
    if (pointed) for (let i = 0; i < n; i++) triangle(bottom, (i + 1) % n, i);
    return { positions, indices, sideCount, ringSize: n, pointed };
  }

  function obj(spec) {
    const { positions, indices } = mesh(spec);
    // An older editor can slice these meshes, but must not unknowingly
    // discard a different rim or a hand-shaped curve when editing one.
    const version = spec.custom || spec.rim?.custom ? 3 : spec.rim || spec.handles ? 2 : 1;
    const lines = [`# Clayline vessel v${version} ` + JSON.stringify(spec)];
    for (let i = 0; i < positions.length; i += 3) {
      lines.push(`v ${positions[i]} ${positions[i + 1]} ${positions[i + 2]}`);
    }
    for (let i = 0; i < indices.length; i += 3) {
      lines.push(`f ${indices[i] + 1} ${indices[i + 1] + 1} ${indices[i + 2] + 1}`);
    }
    return lines.join("\n") + "\n";
  }

  return Object.freeze({ validate, sample, grip, minReach, turnedMin, maxReach, autoReach, split, turned,
    peak, widestDot, outline, outlineNodes, customRing, maxOutlineNodes, sections, blend, mesh, obj });
});
