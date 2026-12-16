"use strict";

// The graduated circle is real scene geometry, so the form hides the far
// edge. Only the grips and axis selector are in screen coordinates.
(() => {
  const segments = 144;
  const tau = Math.PI * 2;
  const clamp = (value, low, high) => Math.max(low, Math.min(value, high));
  const axes = { x: "Tilt X", y: "Tilt Y", z: "Turn" };

  function circle() {
    const points = [];
    const add = (t, r) => points.push(r * Math.cos(t), r * Math.sin(t), 0);
    for (let i = 0; i < segments; i++) {
      const t = i * tau / segments;
      add(t, 1);
      add((i + 1) * tau / segments, 1);
      if (i % 2 === 0) {
        add(t, 1);
        add(t, i % 12 === 0 ? 0.88 : 0.94);
      }
    }
    const geometry = new THREE.LineSegmentsGeometry();
    geometry.setPositions(points);
    const material = new THREE.LineMaterial({
      linewidth: 1.5, worldUnits: false, transparent: true, opacity: 0.9,
      depthTest: true, depthWrite: false,
    });
    return new THREE.LineSegments2(geometry, material);
  }

  function create(host, scene, requestRender, nudge) {
    const root = host.querySelector(".mesh-turntable");
    const gauge = root.querySelector(".turntable-gauge");
    const angle = root.querySelector('[data-turn-handle="angle"]');
    const height = root.querySelector('[data-turn-handle="height"]');
    const modes = root.querySelector(".turntable-modes");
    const angleLabel = angle.querySelector("span");
    const heightLabel = height.querySelector("span");
    const buttons = root.querySelectorAll("[data-turn-axis]");
    const compass = root.querySelectorAll("[data-printer-axis]");
    const dial = circle();
    dial.visible = false;
    scene.add(dial);
    let axis = "z";
    let projectedHeight = 0;
    const points = Array.from({ length: segments }, (_, i) =>
      new THREE.Vector3(Math.cos(i * tau / segments), Math.sin(i * tau / segments), 0));
    const screen = points.map(() => new THREE.Vector3());
    const projection = new THREE.Matrix4();
    const point = new THREE.Vector3();

    // Bound the visible silhouette instead of the corners of the bounding
    // box. Limit the work while orbiting even for very large imported scans.
    function silhouette(camera, mesh, w, h) {
      const vertices = mesh.geometry.getAttribute("position");
      projection.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse).multiply(mesh.matrixWorld);
      let top = Infinity, bottom = -Infinity, left = Infinity, right = -Infinity;
      const step = Math.max(1, Math.ceil(vertices.count / 4096));
      for (let i = 0; i < vertices.count; i += step) {
        point.fromBufferAttribute(vertices, i).applyMatrix4(projection);
        if (Math.abs(point.z) > 1) continue;
        const x = (1 + point.x) * w / 2, y = (1 - point.y) * h / 2;
        top = Math.min(top, y);
        bottom = Math.max(bottom, y);
        left = Math.min(left, x);
        right = Math.max(right, x);
      }
      return { top, bottom, left, right };
    }

    function select(next) {
      axis = next;
      buttons.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.turnAxis === axis)));
      root.classList.toggle("is-tilted", axis !== "z");
      angle.title = (axis === "z" ? "Drag left or right to turn." : "Drag up or down to tilt.")
        + " Use the arrow keys for one degree at a time.";
      requestRender();
    }

    function onClick(event) {
      const mode = event.target.closest("[data-turn-axis]");
      if (mode) select(mode.dataset.turnAxis);
    }

    function onKey(event) {
      const handle = event.target.dataset.turnHandle;
      if (!handle || !["ArrowUp", "ArrowRight", "ArrowDown", "ArrowLeft"].includes(event.key)) return;
      event.preventDefault();
      event.stopPropagation();
      const sign = ["ArrowUp", "ArrowRight"].includes(event.key) ? 1 : -1;
      nudge(handle, axis, sign, event.shiftKey);
    }

    root.addEventListener("click", onClick);
    root.addEventListener("keydown", onKey);
    select(axis);

    function setVisible(visible) {
      root.hidden = !visible;
      dial.visible = visible;
    }

    function highlight(key) {
      height.classList.toggle("is-active", key === "scale");
      angle.classList.toggle("is-active", key === axis);
      dial.material.linewidth = key === axis ? 2.1 : 1.45;
    }

    // Test the projected rim in CSS pixels, after testing the clay. A hidden
    // segment or a tiny model cannot swallow a drag on the body.
    function hits(x, y) {
      if (root.hidden) return false;
      for (let i = 0; i < segments; i++) {
        const a = screen[i], b = screen[(i + 1) % segments];
        if (Math.abs(a.z) > 1 || Math.abs(b.z) > 1) continue;
        const dx = b.x - a.x, dy = b.y - a.y;
        const t = clamp(((x - a.x) * dx + (y - a.y) * dy) / (dx * dx + dy * dy || 1), 0, 1);
        if (Math.hypot(x - a.x - t * dx, y - a.y - t * dy) < 7) return true;
      }
      return false;
    }

    function update(camera, bounds, mesh, degrees, heightText) {
      const w = host.clientWidth, h = host.clientHeight;
      if (!w || !h) return;
      const project = (v) => {
        v.project(camera);
        v.x = (v.x + 1) * w / 2;
        v.y = (1 - v.y) * h / 2;
        return v;
      };
      const half = bounds.max.map((max, i) => (max - bounds.min[i]) / 2);
      const center = new THREE.Vector3(...bounds.min.map((min, i) => min + half[i]));
      mesh.updateMatrixWorld();
      const silhouetteBox = silhouette(camera, mesh, w, h);
      const inView = silhouetteBox.bottom >= 0 && silhouetteBox.top <= h
        && silhouetteBox.right >= 0 && silhouetteBox.left <= w;
      root.hidden = !inView;
      dial.visible = inView;
      if (!inView) return;
      const pivot = project(center.clone());
      const turn = axis === "z";
      const radius = turn ? 1.42 * Math.max(half[0], half[1])
        : 1.16 * Math.max(half[2], axis === "x" ? half[1] : half[0]);
      const pxPerMm = h * camera.projectionMatrix.elements[5]
        / Math.max(0.001, -2 * center.clone().applyMatrix4(camera.matrixWorldInverse).z);
      dial.position.copy(center);
      if (turn) dial.position.z -= half[2] - 0.35;
      dial.rotation.set(axis === "y" ? -Math.PI / 2 : 0, axis === "x" ? Math.PI / 2 : 0, degrees * Math.PI / 180);
      dial.scale.setScalar(Math.max(53 / pxPerMm, radius));
      dial.material.resolution.set(w, h);
      dial.material.color.setHex(window.claylineAppearance?.dark ? 0xffab83 : 0xa94f32);
      dial.updateMatrixWorld();
      const near = new THREE.Vector3();
      const side = axis === "x" ? -1 : 1;
      let score = -Infinity;
      let right = -Infinity, left = Infinity;
      // Keep the angle grip at the front (upper flank for a tilt), even as
      // markings rotate beneath it. Sampling starts at a fixed world angle.
      const world = new THREE.Matrix4().makeRotationZ(-degrees * Math.PI / 180);
      world.premultiply(dial.matrixWorld);
      points.forEach((p, i) => {
        const v = screen[i].copy(p).applyMatrix4(world);
        const underBed = v.z < 0 && camera.position.z > 0;
        project(v);
        // The bed occludes this part of a vertical dial.
        if (underBed) v.z = Infinity;
        right = Math.max(right, v.x);
        left = Math.min(left, v.x);
        const rank = turn ? v.y : side * v.x - 0.43 * v.y;
        if (rank > score) { score = rank; near.copy(v); }
      });

      // A projected gauge stays readable even in a view straight down onto
      // the rim. Position it on the other side if the right margin is tight.
      const span = silhouetteBox.bottom - silhouetteBox.top;
      projectedHeight = Math.max(55, 2 * half[2] * pxPerMm);
      const floor = h - 88;
      const gaugeH = Math.min(Math.max(78, span), Math.max(78, floor - 8));
      const gaugeY = clamp((silhouetteBox.top + silhouetteBox.bottom - gaugeH) / 2, 8, floor - gaugeH);
      const wantRight = Math.max(right + (turn ? 16 : 50), silhouetteBox.right + 64);
      const wantLeft = Math.min(left - (turn ? 16 : 50), silhouetteBox.left - 64);
      const onLeft = wantRight > w - 53 && (wantLeft > 53 || pivot.x > w / 2);
      const gaugeX = clamp(onLeft ? wantLeft : wantRight, 53, w - 53);
      gauge.classList.toggle("on-left", onLeft);
      gauge.style.left = gaugeX + "px";
      gauge.style.top = gaugeY + "px";
      gauge.style.height = gaugeH + "px";
      const angleX = clamp(near.x, 52, w - 52);
      let angleY = clamp(near.y, 22, floor);
      if (Math.abs(angleX - gaugeX) < 106 && Math.abs(angleY - gaugeY - gaugeH / 2) < 45) {
        const mid = gaugeY + gaugeH / 2;
        angleY = mid - 48 >= 22 ? mid - 48 : Math.min(floor, mid + 48);
      }
      angle.style.left = angleX + "px";
      angle.style.top = angleY + "px";
      const value = Math.round(degrees * 10) / 10 + "°";
      if (angleLabel.textContent !== value) angleLabel.textContent = value;
      if (heightLabel.textContent !== heightText) heightLabel.textContent = heightText;
      angle.setAttribute("aria-label", axes[axis] + " " + value);
      height.setAttribute("aria-label", "Resize form, height " + heightText);
      modes.style.left = clamp(pivot.x, Math.min(w / 2, 128), Math.max(w / 2, w - 128)) + "px";
      compass.forEach((g) => {
        const v = new THREE.Vector3();
        v[g.dataset.printerAxis] = 1;
        v.transformDirection(camera.matrixWorldInverse);
        g.querySelector("path").setAttribute("d", "M0 0L" + v.x * 27 + " " + -v.y * 27);
        const text = g.querySelector("text");
        text.setAttribute("x", v.x * 36);
        text.setAttribute("y", -v.y * 36 + 4);
      });
    }

    function dispose() {
      setVisible(false);
      root.removeEventListener("click", onClick);
      root.removeEventListener("keydown", onKey);
      scene.remove(dial);
      dial.geometry.dispose();
      dial.material.dispose();
    }

    return { get axis() { return axis; }, get projectedHeight() { return projectedHeight; },
      update, hits, highlight, setVisible, dispose };
  }

  window.claylineTurntable = { create };
})();
