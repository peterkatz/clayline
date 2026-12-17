"use strict";

// The studies and the unwrapped view are fast pattern swatches. The form
// uses the slicer's actual deposits once available and the wall uses the
// planner's sampled relief. None of these display geometries go to export.
(() => {
  const TAU = Math.PI * 2,
    { sin, cos, log, sqrt, floor, round, abs, max, min, PI } = Math;
  const clamp = (v, l, h) => min(h, max(l, v)),
    frac = (x) => x - floor(x),
    rad = (x) => (x * PI) / 180;
  const profiles = new Map();
  const phases = Array.from({ length: 512 }, (_, i) => i / 512);
  function table(w) {
    const id = w.shape + "|" + w.sharp + "|" + JSON.stringify(w.points);
    if (!profiles.has(id)) {
      if (profiles.size > 90) profiles.clear();
      profiles.set(id, window.claylineWeaveMode.surface.curve(w.points, w.sharp, phases));
    }
    return profiles.get(id);
  }
  function wave(w, t) {
    t = frac(t);
    if (w.lean) t += (w.lean * 0.9 * sin(TAU * t)) / TAU;
    const a = w.samples,
      q = t * 512,
      i = floor(q) & 511,
      f = frac(q);
    return a[i] * (1 - f) + a[(i + 1) & 511] * f;
  }

  function stretch(w, t) {
    let m = w.stretch,
      r = w.ratio;
    if (!m || r === 1) return t;
    let f = frac(t);
    if (m === 1) return floor(t) + (sqrt(1 + (r * r - 1) * f) - 1) / (r - 1);
    if (m === 2) return floor(t) + Math.log1p((r - 1) * f) / log(r);
    let k = TAU * w.wideN;
    return t - (((r - 1) / (r + 1)) * sin(k * t)) / k;
  }
  function swell(w, t) {
    if (!w.swell) return 1;
    t = clamp(t, 0, 1);
    if (w.swell !== 3 && w.flip) t = 1 - t;
    return (
      1 -
      w.fade *
        (w.swell === 1 ? t : w.swell === 2 ? Math.log10(1 + 9 * t) : (1 - cos(TAU * w.softN * t)) / 2)
    );
  }
  function bend(w, t) {
    if (!w.twirl) return 0;
    let k = TAU * w.bendN,
      g = 1 + 9 * t;
    return (
      w.curl *
      (w.twirl === 1
        ? (t * t) / 2
        : w.twirl === 2
          ? (g * log(g) - 9 * t) / (9 * log(10))
          : (1 - cos(k * t)) / k)
    );
  }
  function grain(x, y) {
    let hash = (x * 1907 + y * 7919) | 0;
    hash = Math.imul(hash ^ (hash >>> 13), 0x45d9f3b);
    hash = Math.imul(hash ^ (hash >>> 16), 0x45d9f3b);
    return ((hash ^ (hash >>> 16)) & 65535) / 65535;
  }
  function clay(d, i, l, g) {
    const z = g < 0.003 ? -24 : g > 0.997 ? 10 : (g - 0.5) * 9;
    d[i] = min(253, 65 + 170 * l + z);
    d[i + 1] = min(244, 29 + 141 * l + 19 * l * l + z);
    d[i + 2] = min(233, 18 + 109 * l + 25 * l * l + z);
    d[i + 3] = 255;
  }
  // Same band edges and layer-centre smoothstep as pattern_layer_is_active
  // and effect_fade_scale in wave.py. Only for the swatch and draft. The
  // settled form always uses the planner's actual moves, including vase rise.
  function layerStrength(r, layer, count) {
    if (!r) return 1;
    let start = 0, end = count;
    if (r.enabled) {
      if (layer < r.start || layer >= count - r.end) return 0;
      start = r.off ? layer - (layer - r.start) % (r.on + r.off) : r.start;
      end = r.off ? min(start + r.on, count - r.end) : count - r.end;
      if (layer >= end) return 0;
    }
    const ease = (d, length) => {
      if (!length || d >= length) return 1;
      const t = d / length;
      return t * t * (3 - 2 * t);
    };
    return ease(layer + 0.5 - start, r.fadeIn) * ease(end - layer - 0.5, r.fadeOut);
  }
  // Same centred coordinates and whole-repeat fitting as _DesignFrame in
  // wave.py. Fit only along a closed wrap. The vertical axis stays free.
  function turnedDesign(w, perimeter, height, rings, closed) {
    const c = cos(rad(w.turn)), s = sin(rad(w.turn)), aspect = perimeter / height;
    const fit = (n) => closed ? Math.sign(n) * round(abs(n)) : n;
    const waves = closed ? max(1, round(perimeter / w.space)) : perimeter / w.space;
    const mean = w.twirl === 1 || w.twirl === 2 ? bend(w, 1) : 0;
    const shift = rings * (w.shift + mean);
    const count = fit(waves * c - shift * s * aspect);
    const rise = waves * s / aspect + shift * c;
    const coordinate = (around, repeats) => {
      const along = fit((around ? c : -s * aspect) * repeats) / repeats;
      const up = around ? s / aspect : c;
      return (x, y) => 0.5 + x * along + y * up;
    };
    const spacing = coordinate(true, w.stretch === 3 ? w.wideN : 1);
    const curve = coordinate(false, w.twirl === 3 ? w.bendN : 1);
    const depth = coordinate(w.axis, w.swell === 3 ? w.softN : 0.5);
    // Like design_phase, count from the first active layer and keep the
    // same pitch through a taper. Depth variation still belongs to this weave.
    const start = w.rhythm?.enabled ? w.rhythm.start : 0;
    const span = max(1, rings - 1 - start - (w.rhythm?.enabled ? w.rhythm.end : 0));
    return (u, t) => {
      const x = u - 0.5, y = t - 0.5;
      let phase = 0.5 * (waves + shift) + x * count + y * rise;
      if (w.bandSpacing) {
        const distance = t * rings - start;
        const at = clamp(distance / span, 0, 1);
        phase = (distance + span * (stretch(w, at) - at)) * (height / rings / w.bandSpacing);
      } else {
        if (w.stretch) {
          const at = spacing(x, y);
          phase += waves * (stretch(w, at) - at);
        }
        if (w.twirl) {
          const at = frac(curve(x, y));
          phase += rings * (bend(w, at) - mean * at);
        }
      }
      let scale = 1;
      if (w.swell) {
        const at = depth(x, y);
        scale = swell(w, w.swell === 3 ? frac(at) : closed ? 1 - abs(2 * frac(at / 2) - 1) : at);
      }
      return scale * wave(w, phase);
    };
  }
  function pattern(w, perimeter, height, rings, closed = true) {
    const design = w.rotateDesign && w.turn && turnedDesign(w, perimeter, height, rings, closed);
    const projected = (perimeter * cos(rad(w.turn))) / w.space;
    // Match settings_wave_count: only a turned weave can round to zero
    // on a closed ring. An open contour never rounds its wave count.
    const count = !closed ? projected
      : w.turn ? Math.sign(projected) * round(abs(projected)) : max(1, round(projected));
    const rise = (height * sin(rad(w.turn))) / w.space;
    const r = w.rhythm;
    const banded = r && (r.enabled || r.fadeIn || r.fadeOut);
    let lastLayer = -1, strength = 1;
    return (u, t) => {
      if (banded) {
        const layer = clamp(floor(t * rings + 1e-8), 0, rings - 1);
        if (layer !== lastLayer) strength = layerStrength(r, layer, rings);
        lastLayer = layer;
      }
      if (design) return w.depth * strength * design(u, t);
      return w.depth * strength * swell(w, w.axis ? u : t) *
        wave(w, count * stretch(w, u) + rings * (w.shift * t + bend(w, t)) + t * rise);
    };
  }

  function swatch(canvas, weaves, dims = null, fast = false) {
    const thumb = !dims,
      { wide, tall, layers, layer } = dims || { wide: TAU * 60, tall: 150, layers: 100, layer: 1.5 };
    const density = thumb ? 1.8 : fast ? 0.65 : 1.45;
    const W = round(canvas.clientWidth * density),
      h = round(canvas.clientHeight * density);
    if (!W || !h) return;
    canvas.width = W;
    canvas.height = h;
    const ctx = canvas.getContext("2d"),
      img = ctx.createImageData(W, h),
      d = img.data;
    const effects = weaves.map((w) => pattern(w, wide, tall, layers));
    const cols = W + 2,
      grid = new Float32Array(cols * (h + 2)),
      dw = (thumb ? 68 : wide) / W,
      dh = (thumb ? 42 : tall) / h;
    for (let v = 0, i = 0; v < h + 2; v++) {
      const y = (h - v + 1) * dh;
      for (let u = 0; u < W + 2; u++, i++) {
        const x = (u - 1) * dw;
        for (const f of effects)
          grid[i] += f((thumb ? 0.35 : 0) + x / wide, (thumb ? 0.26 : 0) + y / tall);
      }
    }
    for (let v = 0, i = 0; v < h; v++) {
      const y = (h - v - 0.5) * dh;
      for (let u = 0; u < W; u++, i += 4) {
        const j = (v + 1) * cols + u + 1;
        let a = (grid[j + 1] - grid[j - 1]) / (2 * dw),
          b = (grid[j + cols] - grid[j - cols]) / (2 * dh);
        if (thumb) b *= 0.56;
        const lighting = (0.74 * a + 0.29 * b + 0.59) / sqrt(1 + a * a + b * b);
        let l = 0.36 + 0.57 * max(-0.23, lighting) + 0.022 * grid[j] + 0.044 * (1 - u / W);
        const fiber = frac(y / layer);
        l -= 0.058 * Math.pow(abs(fiber * 2 - 1), 4) + 0.022 * sin(TAU * fiber);
        clay(d, i, l, grain(u, v));
      }
    }
    ctx.putImageData(img, 0, 0);
  }

  // Light the exact wall grid. The joint mask also covers cut-outs, turned
  // tiles and irregular outlines. Never interpolate across a missing sample.
  function wall(canvas, grid, plain, layer) {
    const { columns: n, rows: m, heights: h, joint: g, width_mm, height_mm } = grid;
    const W = (canvas.width = round(canvas.clientWidth * 1.6)),
      H = (canvas.height = round(canvas.clientHeight * 1.6));
    if (!W || !H) return;
    const ctx = canvas.getContext("2d"),
      img = ctx.createImageData(W, H),
      d = img.data;
    const lit = new Float32Array(n * m);
    const dx = width_mm / n,
      dy = height_mm / m;
    let sum = 0,
      count = 0;
    for (let i = 0; i < h.length; i++)
      if (!g[i]) {
        sum += h[i];
        count++;
      }
    const mean = sum / max(1, count);
    for (let y = 0, i = 0; y < m; y++) {
      for (let x = 0; x < n; x++, i++) {
        if (g[i]) continue;
        const left = x > 0 && !g[i - 1],
          right = x + 1 < n && !g[i + 1],
          down = y > 0 && !g[i - n],
          up = y + 1 < m && !g[i + n];
        const a = plain
          ? 0
          : ((right ? h[i + 1] : h[i]) - (left ? h[i - 1] : h[i])) / (max(1, left + right) * dx);
        const b = plain
          ? 0
          : ((up ? h[i + n] : h[i]) - (down ? h[i - n] : h[i])) / (max(1, up + down) * dy);
        const light = (0.78 * a - 0.32 * b + 0.53) / sqrt(1 + a * a + b * b);
        lit[i] =
          0.38 +
          0.61 * max(-0.3, light) +
          (plain ? 0 : 0.027 * (h[i] - mean)) +
          0.055 * (1 - x / n) +
          (!left || !up ? 0.12 : 0) -
          (!right || !down ? 0.22 : 0);
      }
    }
    for (let v = 0, i = 0; v < H; v++) {
      const y = clamp((1 - (v + 0.5) / H) * m - 0.5, 0, m - 1),
        y0 = floor(y),
        ty = y - y0;
      for (let u = 0; u < W; u++, i += 4) {
        const x = clamp(((u + 0.5) / W) * n - 0.5, 0, n - 1),
          x0 = floor(x),
          tx = x - x0;
        const j = round(y) * n + round(x);
        if (g[j]) {
          d[i] = 106;
          d[i + 1] = 72;
          d[i + 2] = 55;
          d[i + 3] = 255;
          continue;
        }
        const p = y0 * n + x0,
          q = p + (x0 + 1 < n ? 1 : 0),
          r = p + (y0 + 1 < m ? n : 0),
          s = r + q - p;
        const v0 = (g[p] ? lit[j] : lit[p]) * (1 - tx) + (g[q] ? lit[j] : lit[q]) * tx;
        const v1 = (g[r] ? lit[j] : lit[r]) * (1 - tx) + (g[s] ? lit[j] : lit[s]) * tx;
        const fiber = frac((x * dx) / layer);
        const l =
          v0 * (1 - ty) + v1 * ty - 0.048 * Math.pow(abs(fiber * 2 - 1), 4) - 0.012 * sin(TAU * fiber);
        clay(d, i, l, grain(u, v));
      }
    }
    ctx.putImageData(img, 0, 0);
  }

  // A responsive draft follows the actual contours while a request is in
  // flight. The engine (including clay, images, seams and supports) replaces
  // it as soon as it answers. A form with no slice shows its imported mesh.
  function dimensions(slice, layer) {
    const rings = slice?.rings || [];
    let wide = 0,
      layers = 0;
    for (const { points, closed, layer: index } of rings) {
      let length = 0;
      for (let i = closed ? 0 : 1; i < points.length; i++) {
        const p = points[i],
          q = points[i ? i - 1 : points.length - 1];
        length += Math.hypot(p[0] - q[0], p[1] - q[1]);
      }
      wide = max(wide, length);
      layers = max(layers, index + 1);
    }
    return { wide: wide || TAU * 60, tall: layers ? layers * layer : 150, layers: layers || 100, layer };
  }
  function contours(slice, weaves, dims, quick) {
    const paths = [];
    // While dragging, sample fewer points along dense rings. Keep every
    // layer, both ends of an open path, and the original arc lengths.
    const count = quick ? slice.rings.reduce((n, r) => n + r.points.length, 0) : 0;
    const stride = max(1, Math.ceil(count / 30000));
    for (const ring of slice.rings) {
      const pts = ring.points,
        N = pts.length;
      if (N < 2) continue;
      const closed = ring.closed;
      const lengths = [0];
      let area = 0;
      for (let i = 0; i < (closed ? N : N - 1); i++) {
        const a = pts[i],
          b = pts[(i + 1) % N];
        lengths.push(lengths[i] + Math.hypot(b[0] - a[0], b[1] - a[1]));
        area += a[0] * b[1] - b[0] * a[1];
      }
      const l = lengths[lengths.length - 1];
      if (!(l > 0)) continue;
      const sign = (area < 0 ? -1 : 1) * (ring.hole ? -1 : 1);
      const effects = weaves.map((w) =>
        pattern(w, closed && w.hold ? dims.wide : l, dims.tall, dims.layers, closed),
      );
      const t = ring.layer / dims.layers,
        points = [];
      const step = min(stride, max(1, floor(N / 24)));
      for (let i = 0; i < N; i = i === N - 1 ? N : min(i + step, N - 1)) {
        const p = pts[i],
          a = pts[i === 0 ? (closed ? N - 1 : 0) : i - 1],
          b = pts[i + 1 < N ? i + 1 : closed ? 0 : i];
        let z = 0;
        for (const f of effects) z += f(lengths[i] / l, t);
        const dx = b[0] - a[0],
          dy = b[1] - a[1],
          k = (sign * z) / max(0.00001, sqrt(dx * dx + dy * dy));
        points.push([p[0] + dy * k, p[1] - dx * k, p[2]]);
      }
      if (closed) points.push(points[0]);
      paths.push(points);
    }
    return paths;
  }

  // Split at moves that carry no clay. The shader never bridges a travel or
  // a skipped layer. Keep support strokes and separate islands independent.
  function deposits(trace) {
    const paths = [];
    let current = null,
      prev = trace.meta?.start || trace.moves[0];
    for (const p of trace.moves) {
      // A sampled trace carries stroke IDs instead of travel moves. Begin
      // each ring at its own first point, including on multi-piece forms.
      if (trace.meta?.transient) {
        if (!current || current[0][5] !== p[5]) {
          current = [];
          paths.push(current);
        }
        current.push(p);
        continue;
      }
      // The lead-in is visible in Inspect path. It is not part of the form.
      if (p[3] === 1 && p[9] !== "lead_in") {
        if (!current) {
          current = [prev];
          paths.push(current);
        }
        current.push(p);
      } else current = null;
      prev = p;
    }
    return paths;
  }
  function meshGeometry(mesh) {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(mesh.vertices.flat(), 3));
    g.setIndex(mesh.faces.flat());
    g.computeVertexNormals();
    return g;
  }

  // Flat-sided, softly rounded clay coils. Each cross-section stays upright,
  // even when a bead climbs or follows a rim. Limit GPU work on large slices.
  function coilGeometry(paths, bead, layer, flowRange, quick) {
    const count = paths.reduce((n, path) => n + path.length, 0);
    if (!count) return null;
    const stride = max(1, Math.ceil(count / 155000));
    const sides = quick || count > 90000 ? 8 : 12;
    const kept = paths.map((p) =>
      stride === 1 ? p : p.filter((v, i) => i === 0 || i === p.length - 1 || i % stride === 0),
    );
    const size = kept.reduce((n, path) => n + path.length, 0);
    const xyz = new Float32Array(3 * size * sides),
      normals = new Float32Array(xyz.length);
    // Color uses the complete path's delivered flow, including other Weaves
    // and Images. Never infer it from the height of a ridge.
    const colors = flowRange ? new Uint8Array(size * sides) : null;
    const inds = new Uint32Array((size - kept.length) * sides * 6);
    const rim = Array.from({ length: sides }, (_, j) => {
      const alpha = (j * TAU) / sides,
        c = cos(alpha),
        s = sin(alpha);
      return [
        Math.sign(c) * Math.pow(abs(c), 0.63) * bead * 0.5,
        Math.sign(s) * Math.pow(abs(s), 0.74) * layer * 0.56,
        c,
        s,
      ];
    });
    let v = 0,
      index = 0;
    for (const path of kept) {
      const n = path.length,
        last = path[n - 1],
        first = path[0];
      const loop = n > 3 && Math.hypot(first[0] - last[0], first[1] - last[1]) < 0.8;
      let nx = 1,
        ny = 0;
      for (let i = 0; i < n; i++) {
        const p = path[i],
          a = path[i ? i - 1 : loop ? n - 2 : 0],
          b = path[i + 1 < n ? i + 1 : loop ? 1 : i];
        const dx = b[0] - a[0],
          dy = b[1] - a[1],
          len = sqrt(dx * dx + dy * dy);
        if (len > 0.00001) {
          nx = dy / len;
          ny = -dx / len;
        }
        if (colors) {
          // The first point starts the first deposit. It may be the end of a travel.
          const move = i === 0 ? path[1] : p;
          colors.fill(window.claylineFinish.flowTone(move[8], flowRange), v, v + sides);
        }
        for (let j = 0; j < sides; j++) {
          const [radial, height, c, s] = rim[j],
            id = (v + j) * 3;
          xyz[id] = p[0] + radial * nx;
          xyz[id + 1] = p[1] + radial * ny;
          xyz[id + 2] = p[2] + height;
          normals[id] = nx * c;
          normals[id + 1] = ny * c;
          normals[id + 2] = s;
          if (i) {
            const x = v + j,
              y = v + ((j + 1) % sides);
            inds[index++] = x - sides;
            inds[index++] = x;
            inds[index++] = y;
            inds[index++] = y;
            inds[index++] = y - sides;
            inds[index++] = x - sides;
          }
        }
        v += sides;
      }
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(xyz, 3));
    geo.setAttribute("normal", new THREE.BufferAttribute(normals, 3));
    if (colors) geo.setAttribute("flowTone", new THREE.BufferAttribute(colors, 1, true));
    geo.setIndex(new THREE.BufferAttribute(inds, 1));
    return geo;
  }

  function createViewer(canvas, shadow) {
    const renderer = new THREE.WebGLRenderer({
      canvas,
      alpha: true,
      antialias: true,
      powerPreference: "low-power",
    });
    renderer.setClearColor(0, 0);
    const scene = new THREE.Scene(),
      camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.01, 10000);
    const material = window.claylineFinish.coilMaterial();
    const faces = new THREE.MeshLambertMaterial({ color: 0xb86a4c });
    const facets = new THREE.MeshLambertMaterial({ color: 0xb86a4c, flatShading: true });
    const wood = new THREE.MeshLambertMaterial({ color: 0xd9b98b, flatShading: true });
    const coatFace = window.claylineFinish.coat(faces, true);
    const coatSide = window.claylineFinish.coat(facets, true);
    scene.add(new THREE.HemisphereLight(0xffffff, 0xe5d5ba, 0.85));
    const sun = new THREE.DirectionalLight(0xffffff, 0.5);
    scene.add(sun);
    let source = null, wasPlain = false, wasQuick = false, pitch = 0, object = null;
    const size = new THREE.Vector3(), center = new THREE.Vector3();
    const right = new THREE.Vector3(), up = new THREE.Vector3();

    function clear() {
      if (object) {
        scene.remove(object);
        object.traverse((child) => child.geometry?.dispose());
        object = null;
      }
      source = null;
      renderer.clear();
    }

    function buildWall(grid, plain, layer) {
      const tess = window.claylineTessView3d;
      // Only the blank relief offers Show plain. Substitute an even face on
      // this display copy, keeping every cut, joint, backing and rail.
      const layout = plain ? {
        ...grid,
        heights: new Float32Array(grid.heights.length).fill(grid.depth_mm),
      } : grid;
      const whole = !!layout.tiles?.length;
      const solids = whole ? tess.wallSolids(layout) : { clay: tess.wallGeometry(layout) };
      const geometry = tess.geometryOf(solids.clay);
      geometry.setAttribute("clayMark", new THREE.BufferAttribute(new Uint8Array(geometry.attributes.position.count), 1));
      coatFace(geometry, layer);
      coatSide(geometry, layer);
      const group = new THREE.Group();
      group.add(new THREE.Mesh(geometry, [faces, facets]));
      if (solids.wood?.corners.length) group.add(new THREE.Mesh(tess.geometryOf(solids.wood), wood));
      return group;
    }

    function buildForm({ model, trace, plain, weaves, dims }, quick) {
      let geometry;
      if (model.slice) {
        const paths = trace && !plain ? deposits(trace) : contours(model.slice, plain ? [] : weaves, dims, quick);
        geometry = coilGeometry(
          paths,
          trace?.meta?.bead_width || model.slice.meta?.bead_width || model.bead,
          trace?.meta?.layer_height || model.slice.meta?.layer_height || model.layer,
          trace && model.flowRange,
          quick,
        );
      } else if (model.mesh) geometry = meshGeometry(model.mesh);
      if (!geometry) return null;
      material.uniforms.solid.value = !model.slice;
      material.uniforms.openWork.value = !!model.open;
      return new THREE.Mesh(geometry, material);
    }

    function paint(view, cameraState, fast = false) {
      const { model, plain, key, grid } = view;
      const quick = !!(fast && model.slice && !grid && !plain && !view.trace);
      material.uniforms.showFlow.value = !!view.showFlow;
      if (key !== source || plain !== wasPlain || pitch !== model.layer || (!quick && wasQuick)) {
        clear();
        object = grid ? buildWall(grid, plain, model.layer) : buildForm(view, quick);
        if (!object) return;
        const box = new THREE.Box3().setFromObject(object);
        if (box.isEmpty()) { clear(); return; }
        box.getCenter(center);
        box.getSize(size);
        object.position.copy(center).multiplyScalar(-1);
        material.uniforms.middle.value.copy(center);
        material.uniforms.tall.value = max(size.z, 1);
        scene.add(object);
        source = key;
        wasQuick = quick;
        wasPlain = plain;
        pitch = model.layer;
      }
      const w = canvas.clientWidth, h = canvas.clientHeight;
      if (!object || !w || !h) return;
      const { rotation, zoom, panX, panY } = cameraState;
      const wide = max(size.x, size.y, 1), height = max(size.z, 1);
      const distance = max(wide, height) * 3;
      camera.quaternion.copy(rotation);
      camera.position.set(0, 0, distance).applyQuaternion(rotation);
      right.set(1, 0, 0).applyQuaternion(rotation);
      up.set(0, 1, 0).applyQuaternion(rotation);
      sun.position.set(-0.78, 0.32, 0.53).applyQuaternion(rotation);

      // Reserve room for the silhouette at the poles and for a rolled wall.
      // Pan is in screen pixels, so zooming does not magnify the offset.
      const span = (v) => grid
        ? abs(v.x) * size.x + abs(v.y) * size.y + abs(v.z) * size.z
        : Math.hypot(v.x, v.y) * wide + abs(v.z) * height;
      const home = grid
        ? min((w * 0.92) / max(size.x, 1), (h * 0.82) / max(size.y, 1))
        : min(w / (wide * 1.2), h / (height + 0.21 * wide));
      const scale = min(home, (w * 0.96) / max(span(right), 1), (h * 0.96) / max(span(up), 1)) * zoom;
      Object.assign(camera, {
        left: (-w / 2 - panX) / scale,
        right: (w / 2 - panX) / scale,
        bottom: (-h / 2 + panY) / scale,
        top: (h / 2 + panY) / scale,
        far: distance * 3,
      });
      camera.updateProjectionMatrix();
      if (!grid) {
        const ground = scale * height * 0.5;
        shadow.style.left = "calc(50% + " + (panX - ground * right.z) + "px)";
        shadow.style.setProperty("--size", scale * wide * 0.59 + "px");
        shadow.style.setProperty("--floor", "calc(50% + " + (panY + ground * up.z) + "px)");
        const above = camera.position.z / distance;
        shadow.style.opacity = String(clamp(above * 6, 0, 1) * clamp((up.z - 0.7) * 4, 0, 1));
      }
      const d = fast ? 1 : min(2, max(1.5, window.devicePixelRatio || 1));
      if (canvas.width !== round(w * d) || canvas.height !== round(h * d))
        renderer.setSize(round(w * d), round(h * d), false);
      renderer.render(scene, camera);
    }
    return {
      paint,
      clear,
      dispose() {
        clear();
        for (const m of [material, faces, facets, wood]) m.dispose();
        renderer.dispose();
      },
    };
  }
  window.claylineSurfaceDrawing = Object.freeze({ createViewer, dimensions, swatch, wall, wave, table, layerStrength, pattern });
})();
