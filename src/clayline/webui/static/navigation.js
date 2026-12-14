"use strict";

// The desktop shell sends only the axes to reverse. No camera setting is part
// of the pattern, the placement of the mesh, or the project's Undo history.
(() => {

  let reversed = new Set();
  const sign = (axis) => reversed.has(axis) ? -1 : 1;

  function createOrbit(canvas, draw) {
    const rotation = new THREE.Quaternion();
    const delta = new THREE.Quaternion();
    const angles = new THREE.Euler();
    const smoothed = new Float64Array(6);
    const pose = { rotation, zoom: 1, panX: 0, panY: 0 };
    let wall = false;
    let drag = null;

    function reset(onWall = wall) {
      wall = onWall;
      // The mesh is Z-up, the wall Y-up. Preserve the studio's starting
      // view, then turn the camera about its own screen axes at every angle.
      if (wall) rotation.identity();
      else rotation.setFromEuler(angles.set(Math.PI / 2 - 0.235, 0, 0.13, "ZXY"));
      pose.zoom = 1;
      pose.panX = pose.panY = 0;
      release();
    }

    function turn(yaw, pitch, roll = 0) {
      // Accumulate the orientation, never an elevation with a pole limit.
      delta.setFromEuler(angles.set(pitch, yaw, roll, "YXZ"));
      rotation.multiply(delta).normalize();
    }

    function pan(dx, dy) {
      const bound = 3 * Math.max(canvas.clientWidth, canvas.clientHeight);
      pose.panX = Math.max(-bound, Math.min(bound, pose.panX + dx));
      pose.panY = Math.max(-bound, Math.min(bound, pose.panY + dy));
    }

    function zoomBy(factor) {
      pose.zoom = Math.max(0.2, Math.min(8, pose.zoom * factor));
    }

    function release() {
      smoothed.fill(0);
      const id = drag?.id;
      drag = null;
      if (id != null && canvas.hasPointerCapture(id)) canvas.releasePointerCapture(id);
    }

    function action(name) {
      if (name === "home") reset();
      if (name === "in") zoomBy(1.2);
      if (name === "out") zoomBy(1 / 1.2);
      draw();
    }

    canvas.addEventListener("pointerdown", (event) => {
      if (drag || event.button < 0 || event.button > 2) return;
      event.preventDefault();
      canvas.focus({ preventScroll: true });
      drag = { id: event.pointerId, x: event.clientX, y: event.clientY, pan: event.shiftKey || event.button !== 0 };
      canvas.setPointerCapture(event.pointerId);
    });
    canvas.addEventListener("pointermove", (event) => {
      if (drag?.id !== event.pointerId) return;
      const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
      drag.x = event.clientX;
      drag.y = event.clientY;
      if (!dx && !dy) return;
      if (drag.pan) pan(dx * sign("pan"), dy * sign("pan"));
      else {
        const speed = Math.PI / Math.max(1, Math.min(canvas.clientWidth, canvas.clientHeight));
        turn(-dx * speed * sign("horizontal"), -dy * speed * sign("vertical"));
      }
      draw(true);
    });
    for (const event of ["pointerup", "pointercancel", "lostpointercapture"]) {
      canvas.addEventListener(event, (e) => {
        if (drag?.id !== e.pointerId) return;
        release();
        draw();
      });
    }
    canvas.addEventListener("contextmenu", (e) => e.preventDefault());
    canvas.addEventListener("dblclick", () => action("home"));
    canvas.addEventListener("wheel", (event) => {
      event.preventDefault();
      event.stopPropagation();
      const dy = event.deltaY * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? canvas.clientHeight : 1);
      zoomBy(Math.exp(-dy * 0.0015 * sign("scroll")));
      draw(true);
    }, { passive: false });
    canvas.addEventListener("keydown", (e) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const dx = Number(e.key === "ArrowRight") - Number(e.key === "ArrowLeft");
      const dy = Number(e.key === "ArrowDown") - Number(e.key === "ArrowUp");
      if (dx || dy) {
        if (e.shiftKey) pan(dx * 24, dy * 24);
        else turn(-dx * Math.PI / 12, -dy * Math.PI / 12);
        draw(e.repeat);
      } else if (e.key === "Home" || e.key === "0") action("home");
      else if (e.key === "+" || e.key === "=") action("in");
      else if (e.key === "-") action("out");
      else return;
      e.preventDefault();
      e.stopPropagation();
    });

    function spaceMouseMotion(tx, ty, tz, rx, ry, rz, reports) {
      if (canvas.hidden || !canvas.clientWidth || !canvas.clientHeight ||
          document.visibilityState === "hidden") return false;
      const raw = [tx, ty, tz, rx, ry, rz].map(Number);
      if (!raw.every(Number.isFinite)) return false;
      const mouse = window.claylineSpaceMouse, t = mouse.tuning;
      const count = Math.min(t.maxReportsPerCall, Math.max(1, Math.floor(Number(reports)) || 1));
      const sample = raw.map((value) => Math.max(-t.axisLimit, Math.min(t.axisLimit, value)));
      const blend = Math.max(0.08, 1 - 0.9 * t.smoothing);
      const rad = t.degreesPerUnit * Math.PI / 180;
      // The orthographic window has no camera distance. Match the fraction
      // of the screen covered at the same deflection in the main viewport.
      const slide = canvas.clientHeight * t.panPerUnit /
        (2 * t.refabDistancePerRadius * Math.tan(t.refabFovDegrees * Math.PI / 360));
      for (let i = 0; i < count; i++) {
        for (let j = 0; j < 6; j++) smoothed[j] += blend * (sample[j] - smoothed[j]);
        const d = mouse.deltas(...smoothed.map((value) => value * t.speed));
        turn(d.orbitX * rad, -d.orbitY * rad, -d.roll * rad);
        pan(d.panX * slide, d.panY * slide);
        zoomBy(Math.exp(-Math.max(-t.zoomLimit, Math.min(t.zoomLimit, d.zoom)) * t.zoomPerUnit));
      }
      draw(true);
      return true;
    }

    reset();
    return { pose, reset, release, action, spaceMouseMotion };
  }

  window.claylineNavigation = Object.freeze({
    configure(axes) { reversed = new Set(axes); },
    sign,
    createOrbit,
  });
})();
