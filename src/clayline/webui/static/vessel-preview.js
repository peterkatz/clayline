"use strict";

// Only vessels with a mouth need an inner skin and a rounded lip here.
// The slicer gets the original closed volume and determines the actual
// wall and floor from the print settings.
(() => {
  const { sin, cos, PI, min, max } = Math;
  const views = { perspective: [0.42, 0.36], front: [0, 0], top: [0, PI / 2] };

  function surface(xyz, inside, faces) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.BufferAttribute(xyz, 3));
    geometry.setAttribute("inside", new THREE.BufferAttribute(inside, 1));
    geometry.setIndex(new THREE.BufferAttribute(faces, 1));
    geometry.computeVertexNormals();
    return geometry;
  }

  function shell({ positions, indices, sideCount, ringSize: n, pointed }, spec) {
    if (pointed) {
      return surface(positions, new Float32Array(positions.length / 3), indices.subarray(0, sideCount));
    }
    const size = positions.length / 3 - 2; // Omit both cap centres.
    const lip = 6;
    const floor = 2 * size + (lip - 1) * n;
    const xyz = new Float32Array(3 * (floor + n + 1));
    const inside = new Float32Array(xyz.length / 3);
    const faces = new Uint32Array(2 * sideCount + (lip * 6 + 3) * n);
    const mouth = spec.points.at(-1)[1] * spec.diameter / 2;
    const thickness = min(mouth * 0.13, spec.diameter * 0.023, spec.height * 0.04);
    const inner = 1 - thickness / mouth;

    xyz.set(positions.subarray(0, size * 3));
    inside.fill(1, size);
    faces.set(indices.subarray(0, sideCount));
    for (let i = 0; i < size * 3; i++) {
      xyz[3 * size + i] = positions[i] * (i % 3 === 2 ? 1 : inner);
    }
    for (let i = 0; i < sideCount; i++) faces[sideCount + i] = indices[sideCount - i - 1] + size;

    // Bridge the two skins at the rim. A radial inset keeps even a deep
    // star's coves in order. The floor has separate, level normals.
    let start = size - n, k = 2 * sideCount;
    for (let row = 1; row <= lip; row++) {
      const next = row === lip ? 2 * size - n : 2 * size + (row - 1) * n;
      const angle = (row * PI) / lip;
      const scale = 1 - (1 - inner) * (1 - cos(angle)) * 0.5;
      for (let i = 0; i < n; i++) {
        const j = (i + 1) % n;
        const p = 3 * (size - n + i);
        xyz[3 * (next + i)] = positions[p] * scale;
        xyz[3 * (next + i) + 1] = positions[p + 1] * scale;
        xyz[3 * (next + i) + 2] = spec.height + thickness * 0.38 * sin(angle);
        inside[next + i] = max(0, -cos(angle));
        faces.set([start + i, start + j, next + j, next + j, next + i, start + i], k);
        k += 6;
      }
      start = next;
    }
    xyz.set(xyz.subarray(3 * size, 3 * (size + n)), 3 * floor);
    for (let i = 0; i < n; i++, k += 3) {
      faces.set([floor + n, floor + i, floor + ((i + 1) % n)], k);
    }
    return surface(xyz, inside, faces);
  }

  function clay() {
    return new THREE.ShaderMaterial({
      uniforms: { height: { value: 1 } },
      vertexShader: `
        attribute float inside;
        varying float cavity;
        varying float level;
        varying vec3 face;
        uniform float height;
        void main() {
          face = normalMatrix * normal;
          cavity = inside;
          level = position.z / height;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.);
        }`,
      fragmentShader: `
        varying float cavity;
        varying float level;
        varying vec3 face;
        void main() {
          vec3 n = normalize(face);
          float key = dot(n, normalize(vec3(-.74,.61,.53)));
          float l = .37 + .58 * max(-.4, key) + .11 * (level - .5);
          l += .10 * pow(1. - abs(n.z), 2.);
          l -= .15 * exp(-level * 24.);
          l *= 1. - cavity * (.93 - .66 * exp(-max(0.,1.-level) * 5.));
          float grain = fract(52.982 * fract(dot(gl_FragCoord.xy, vec2(.06711,.005838))));
          vec3 color = vec3(.285,.125,.08) + vec3(.67,.444,.335) * l
                       + vec3(.015,.172,.196) * l*l;
          gl_FragColor = vec4(color + .038 * (grain - .5), 1.);
        }`,
    });
  }

  // Two penumbras, both cast by the actual footprint on the horizontal plane.
  function ground() {
    const mask = document.createElement("canvas");
    mask.width = mask.height = 384;
    const ctx = mask.getContext("2d");
    const map = new THREE.CanvasTexture(mask);
    const plane = new THREE.Mesh(
      new THREE.PlaneGeometry(1, 1),
      new THREE.MeshBasicMaterial({ map, transparent: true, depthWrite: false }),
    );
    plane.position.z = -0.01;
    return {
      plane,
      update({ positions, ringSize }, radius) {
        plane.scale.setScalar(4 * radius);
        ctx.clearRect(0, 0, 384, 384);
        ctx.beginPath();
        for (let i = 0; i < 3 * ringSize; i += 3) {
          ctx.lineTo(192 + (96 * positions[i]) / radius, 192 - (96 * positions[i + 1]) / radius);
        }
        ctx.closePath();
        ctx.fillStyle = "#543321";
        ctx.globalAlpha = 0.24;
        for (const blur of [10, 52]) {
          ctx.shadowColor = "#543321";
          ctx.shadowBlur = blur;
          ctx.fill();
        }
        map.needsUpdate = true;
      },
      dispose() {
        map.dispose();
        plane.material.dispose();
        plane.geometry.dispose();
      },
    };
  }

  function sceneView(canvas, context) {
    const renderer = new THREE.WebGLRenderer({ canvas, context, alpha: true, antialias: true });
    const scene = new THREE.Scene();
    const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.01, 5000);
    const model = new THREE.Mesh(new THREE.BufferGeometry(), clay());
    const shadow = ground();
    scene.add(model, shadow.plane);
    return {
      update(mesh, spec) {
        model.geometry.dispose();
        model.geometry = shell(mesh, spec);
        model.material.uniforms.height.value = spec.height;
        shadow.update(mesh, (spec.diameter / 2) * spec.points[0][1]);
      },
      draw({ width, height, scale, center, turn, tilt }) {
        if (canvas.width !== width || canvas.height !== height) renderer.setSize(width, height, false);
        camera.left = -width / (2 * scale);
        camera.right = -camera.left;
        camera.bottom = center - height / (2 * scale);
        camera.top = center + height / (2 * scale);
        camera.updateProjectionMatrix();
        camera.up.set(-sin(turn) * sin(tilt), cos(turn) * sin(tilt), cos(tilt));
        camera.position.set(sin(turn) * cos(tilt), -cos(turn) * cos(tilt), sin(tilt)).multiplyScalar(2000);
        camera.lookAt(0, 0, 0);
        renderer.render(scene, camera);
      },
      dispose() {
        model.geometry.dispose();
        model.material.dispose();
        shadow.dispose();
        renderer.dispose();
      },
    };
  }

  // A section drawing keeps every orbit and shape control usable on a
  // machine without WebGL. Project the mesh rings with the same camera.
  function drawingView(canvas) {
    const ctx = canvas.getContext("2d");
    return {
      draw({ width, height, scale, center, turn, tilt, radius }, { positions, ringSize: n, pointed }) {
        if (!ctx) return;
        if (canvas.width !== width || canvas.height !== height) {
          canvas.width = width;
          canvas.height = height;
        }
        ctx.resetTransform();
        ctx.clearRect(0, 0, width, height);
        ctx.setTransform(scale, 0, 0, -scale, width / 2, height / 2 + scale * center);
        const wash = ctx.createLinearGradient(-radius, 0, radius, 0);
        wash.addColorStop(0, "#dca587");
        wash.addColorStop(0.3, "#e8b69c");
        wash.addColorStop(1, "#8b432a");
        ctx.strokeStyle = "#8b432a90";
        ctx.lineWidth = 1.2 / scale;
        const count = (positions.length / 3 - 2) / n;
        const rows = min(count, 24);
        const a = cos(turn), b = sin(turn), c = cos(tilt), d = sin(tilt);
        function triangle([x, y], [u, v], [s, t]) {
          if ((u - x) * (t - y) <= (v - y) * (s - x)) return;
          ctx.moveTo(x, y);
          ctx.lineTo(u, v);
          ctx.lineTo(s, t);
          ctx.closePath();
        }
        let previous;
        for (let r = 0; r < rows; r++) {
          const first = Math.round(((count - 1) * r) / (rows - 1)) * n;
          const ring = new Path2D(), points = [];
          for (let i = first * 3; i < (first + n) * 3; i += 3) {
            const x = positions[i], y = positions[i + 1], z = positions[i + 2];
            const point = [x * a + y * b, (y * a - x * b) * d + z * c];
            points.push(point);
            ring.lineTo(...point);
          }
          ring.closePath();
          // At low angles adjacent rings can leave gaps between them.
          // Fill each band in one pass to avoid seams along shared edges.
          if (previous) {
            ctx.fillStyle = wash;
            ctx.beginPath();
            for (let j = 0; j < n; j++) {
              const next = (j + 1) % n;
              triangle(previous[j], previous[next], points[next]);
              triangle(previous[j], points[next], points[j]);
            }
            ctx.fill();
          }
          previous = points;
          const rim = !pointed && r === rows - 1;
          ctx.fillStyle = rim ? "#763b26" : wash;
          ctx.fill(ring);
          if (rim) {
            ctx.strokeStyle = "#efc4a7";
            ctx.lineWidth = max(1 / scale, radius * 0.024);
          }
          ctx.stroke(ring);
        }
        if (pointed) {
          const tip = [0, positions.at(-1) * c];
          ctx.beginPath();
          for (let i = 0; i < n; i++) triangle(previous[i], previous[(i + 1) % n], tip);
          ctx.fill();
        }
      },
    };
  }

  window.ClaylineVesselPreview = (canvas) => {
    const options = { antialias: true, alpha: true, powerPreference: "low-power" };
    const gl = window.THREE && (canvas.getContext("webgl2", options) || canvas.getContext("webgl", options));
    const viewer = gl ? sceneView(canvas, gl) : drawingView(canvas);
    let [turn, tilt] = views.perspective;
    let drag, mesh, pending, frame, radius;

    function schedule() {
      if (!frame) frame = requestAnimationFrame(draw);
    }
    function draw() {
      frame = null;
      const dpr = min(2, window.devicePixelRatio || 1);
      const width = Math.round(canvas.clientWidth * dpr), height = Math.round(canvas.clientHeight * dpr);
      if (!width || !height) return;
      if (pending) {
        mesh = window.ClaylineVesselGeometry.mesh(pending);
        radius = pending.diameter / 2;
        viewer.update?.(mesh, pending);
        pending = null;
      }
      if (!mesh) return;
      // Fit each ring's outer radius, not the diagonal of a box. No pumping
      // as the lobes rotate. The tilt and wall profile can still change.
      const { positions, ringSize } = mesh;
      let low = Infinity, high = positions.at(-1) * cos(tilt);
      for (let i = 0; i < positions.length - 6; i += 3 * ringSize) {
        const r = Math.hypot(positions[i], positions[i + 1]) * sin(tilt);
        const z = positions[i + 2] * cos(tilt);
        low = min(low, z - r);
        high = max(high, z + r);
      }
      const scale = 0.84 * min(width / (radius * 2), height / (high - low));
      const center = (high + low) / 2 - (high - low) * 0.015 * sin(tilt * 2);
      viewer.draw({ width, height, scale, center, turn, tilt, radius }, mesh);
    }
    function change(azimuth, elevation, name = "perspective") {
      turn = azimuth;
      tilt = max(0, min(PI / 2, elevation));
      canvas.dispatchEvent(new CustomEvent("vesselview", { detail: name }));
      schedule();
    }
    function view(name) {
      if (views[name]) change(...views[name], name);
    }
    const observer = new ResizeObserver(schedule);
    observer.observe(canvas);
    const listeners = new AbortController();
    const on = (event, handler) => canvas.addEventListener(event, handler, { signal: listeners.signal });
    on("webglcontextrestored", schedule);
    on("dblclick", () => view("perspective"));
    on("pointerdown", (e) => {
      if (e.button !== 0 || drag) return;
      canvas.setPointerCapture(e.pointerId);
      drag = { id: e.pointerId, x: e.clientX, y: e.clientY, turn, tilt };
    });
    on("pointermove", (e) => {
      if (drag?.id !== e.pointerId) return;
      change(drag.turn - (e.clientX - drag.x) * 0.01, drag.tilt + (e.clientY - drag.y) * 0.01);
    });
    on("lostpointercapture", () => { drag = null; });
    on("keydown", (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const dx = (e.key === "ArrowLeft") - (e.key === "ArrowRight");
      const dy = (e.key === "ArrowUp") - (e.key === "ArrowDown");
      if (!dx && !dy) return;
      e.preventDefault();
      change(turn + dx * 0.15, tilt + dy * 0.15);
    });
    return {
      view,
      update(spec) {
        pending = spec;
        schedule();
      },
      dispose() {
        cancelAnimationFrame(frame);
        listeners.abort();
        observer.disconnect();
        viewer.dispose?.();
      },
    };
  };
})();
