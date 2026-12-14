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
  const inRange = (x, lo, hi) => Number.isFinite(x) && x >= lo && x <= hi;

  // Recipes can also come from an imported OBJ. Bound the work before
  // allocating arrays. Only the very last handle may meet the axis.
  function validate(spec) {
    if (!spec || !footprints.includes(spec.footprint)
        || !Number.isInteger(spec.count) || !inRange(spec.count, 3, 12)
        || !inRange(spec.depth, 0.05, 0.6) || !inRange(spec.roundness, 0, 1)
        || !inRange(spec.height, 10, 600) || !inRange(spec.diameter, 10, 600)
        || !inRange(spec.twist, -180, 180)
        || (spec.coneRim !== undefined && !inRange(spec.coneRim, .08, 1))) return false;
    const points = spec.points;
    if (!Array.isArray(points) || !inRange(points.length, 2, 12)) return false;
    let widest = 0;
    for (let i = 0; i < points.length; i++) {
      const p = points[i];
      if (!Array.isArray(p) || p.length !== 2 || !inRange(p[0], 0, 1)
          || (!inRange(p[1], 0.08, 1) && !(i === points.length - 1 && p[1] === 0))
          || (i && p[0] - points[i - 1][0] < 0.03 - 1e-9)) return false;
      widest = Math.max(widest, p[1]);
    }
    return points[0][0] === 0 && points[points.length - 1][0] === 1 && widest >= 1 - 1e-9;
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

  function sample(points, t) {
    if (t <= 0) return points[0][1];
    let i = 0;
    while (i + 1 < points.length && t >= points[i + 1][0]) i++;
    if (i === points.length - 1) return points[i][1];
    const [z, r] = points[i], [end, radius] = points[i + 1];
    const h = end - z, u = (t - z) / h;
    return r + (radius - r) * u * u * (3 - 2 * u)
      + h * u * (1 - u) * ((1 - u) * slope(points, i) - u * slope(points, i + 1));
  }

  const polar = (angle, r) => [r * Math.cos(angle), r * Math.sin(angle)];
  const mix = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];

  // The polygon and the star keep genuinely straight sides. Trim the two
  // edges at each corner and join them with a tangent quadratic. Include the
  // midpoint of each arc, so the true outer radius sets the diameter.
  function corners({ footprint, count, depth, roundness }) {
    const n = footprint === "star" ? 2 * count : count;
    const vertices = Array.from({ length: n }, (_, i) =>
      polar(TAU * i / n, footprint === "star" && i % 2 ? 1 - depth : 1));
    const cut = roundness < 0.001 ? 0 : 0.46 * roundness;
    const ring = [];
    let start = 0;
    for (let i = 0; i < n; i++) {
      const p = vertices[i], q = vertices[(i + 1) % n];
      const a = mix(p, vertices[(i + n - 1) % n], cut), b = mix(p, q, cut);
      if (cut) {
        const bend = Math.hypot(a[0] + b[0] - 2 * p[0], a[1] + b[1] - 2 * p[1]);
        const steps = 2 * Math.max(1, Math.ceil(Math.sqrt(bend / 0.016)));
        if (!i) start = steps / 2;
        for (let j = 0; j < steps; j++) {
          const t = j / steps;
          ring.push(mix(mix(a, p, t), mix(p, b, t), t));
        }
      }
      const c = mix(q, p, cut);
      const steps = Math.ceil(Math.hypot(c[0] - b[0], c[1] - b[1]) / 0.08);
      for (let j = 0; j < steps; j++) ring.push(mix(b, c, j / steps));
    }
    const radius = ring[start][0];
    return ring.slice(start).concat(ring.slice(0, start)).map(([x, y]) => [x / radius, y / radius]);
  }

  // Always counter-clockwise from +X. No duplicate vertex at the seam.
  function outline(spec) {
    const { footprint, count, depth } = spec;
    if (footprint === "polygon" || footprint === "star") return corners(spec);
    const n = footprint === "flower" ? Math.max(32, 4 * Math.ceil(40 / count)) * count : 160;
    return Array.from({ length: n }, (_, i) => {
      const angle = TAU * i / n;
      if (footprint === "oval") return [Math.cos(angle), 0.7 * Math.sin(angle)];
      return polar(angle, footprint === "flower" ? 1 - depth * (1 - Math.cos(count * angle)) / 2 : 1);
    });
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
    const ring = outline(spec), levels = heights(spec);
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
      const t = levels[row], radius = spec.diameter / 2 * sample(spec.points, t);
      const angle = spec.twist * t * Math.PI / 180;
      const cos = radius * Math.cos(angle), sin = radius * Math.sin(angle);
      for (let i = 0; i < n; i++) {
        const [x, y] = ring[i];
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
    const lines = ["# Clayline vessel v1 " + JSON.stringify(spec)];
    for (let i = 0; i < positions.length; i += 3) {
      lines.push(`v ${positions[i]} ${positions[i + 1]} ${positions[i + 2]}`);
    }
    for (let i = 0; i < indices.length; i += 3) {
      lines.push(`f ${indices[i] + 1} ${indices[i + 1] + 1} ${indices[i + 2] + 1}`);
    }
    return lines.join("\n") + "\n";
  }

  return Object.freeze({ validate, sample, outline, mesh, obj });
});
