"use strict";

// A temporary plan view inside Shape Maker. Only Apply changes the parent
// draft. Each point stores [x, y, incoming x/y, outgoing x/y] in model space.
(() => {
  const geometry = window.ClaylineVesselGeometry;
  const clone = nodes => nodes.map(node => node.slice());
  const mix = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
  const turn = (x, y, a) => [x * Math.cos(a) - y * Math.sin(a), x * Math.sin(a) + y * Math.cos(a)];
  const TAU = 2 * Math.PI;

  // Split the cubic exactly so adding a point never bends the outline.
  function divide(a, b, t) {
    const p = a.slice(4), q = b.slice(2, 4);
    const left = mix(a, p, t), middle = mix(p, q, t), right = mix(q, b, t);
    const incoming = mix(left, middle, t), outgoing = mix(middle, right, t);
    return { left, right, node: [...mix(incoming, outgoing, t), ...incoming, ...outgoing] };
  }

  function nearest(a, b, x, y) {
    const distance = t => {
      const { node } = divide(a, b, t);
      return Math.hypot(node[0] - x, node[1] - y);
    };
    let best = 0;
    for (let i = 1; i <= 24; i++) if (distance(i / 24) < distance(best)) best = i / 24;
    let lo = Math.max(0, best - 1/24), hi = Math.min(1, best + 1/24);
    for (let i = 0; i < 16; i++) {
      const a = (2 * lo + hi) / 3, b = (lo + 2 * hi) / 3;
      if (distance(a) < distance(b)) hi = b;
      else lo = a;
    }
    return (lo + hi) / 2;
  }

  function symmetric(nodes, count) {
    if (count < 2 || nodes.length % count) return false;
    const stride = nodes.length / count;
    return nodes.every((node, i) => {
      const next = nodes[(i + stride) % nodes.length];
      for (let j = 0; j < 6; j += 2) {
        const [x, y] = turn(node[j], node[j+1], TAU / count);
        if (Math.hypot(x - next[j], y - next[j+1]) > 1e-7) return false;
      }
      return true;
    });
  }

  function smooth([x,y,a,b,c,d]) {
    return (a-x)*(c-x) + (b-y)*(d-y) < 0 && Math.abs((a-x)*(d-y) - (b-y)*(c-x)) < 1e-9;
  }

  function align(node, offset) {
    const [x, y] = node, other = 6 - offset;
    const dx = node[offset] - x, dy = node[offset+1] - y;
    const length = Math.hypot(dx, dy);
    if (!length) return;
    const scale = Math.hypot(node[other] - x, node[other+1] - y) / length;
    node[other] = x - scale * dx;
    node[other+1] = y - scale * dy;
  }

  window.ClaylineOutlineEditor = ({ parent, end, rim, name, matched, twist, update, finish }) => {
    const modal = document.createElement("dialog");
    modal.className = "sm-outline-editor";
    const title = rim ? "Customize rim" : "Customize foot";
    modal.setAttribute("aria-label", title);
    const polygon = end.footprint === "polygon";
    const count = polygon || ["flower", "star"].includes(end.footprint) ? end.count : 1;
    const unit = polygon ? "sides" : end.footprint === "star" ? "points" : "petals";
    const modifier = parent.classList.contains("sm-sheet") ? "Option" : "Alt";
    modal.innerHTML = `<header>
      <h1>${title}</h1>
      <div class="sm-actions">
        <button data-edit="undo" title="Undo" aria-label="Undo outline change">${parent.querySelector('[data-action="undo"]').innerHTML}</button>
        <button data-edit="redo" title="Redo" aria-label="Redo outline change">${parent.querySelector('[data-action="redo"]').innerHTML}</button>
        <button data-edit="cancel">Cancel</button><button data-edit="apply">Apply</button>
      </div>
    </header>
    <div class="sm-outline-body">
      <section class="sm-outline-tools">
        <div class="sm-heading">
          <h2>${name}</h2>
          <button data-edit="reset" title="Restore the original ${name.toLowerCase()} outline">Reset to ${name.toLowerCase()}</button>
        </div>
        <div class="sm-plot sm-plan" role="group" aria-label="Outline from above">
          <svg aria-hidden="true">
            <path class="sm-axis"/><path class="sm-fill"/><g class="sm-segments"/><path class="sm-arms"/>
          </svg>
          <button class="sm-grip" data-arm="in" aria-label="Incoming curve handle"></button>
          <button class="sm-grip" data-arm="out" aria-label="Outgoing curve handle"></button>
        </div>
        <div class="sm-heading sm-outline-buttons">
          <button data-edit="link" aria-pressed="true" title="Keep both handles in line">Linked handles</button>
          <button data-edit="add">+ Point</button><button data-edit="remove">Remove point</button>
        </div>
        <label class="sm-repeat"><input type="checkbox"> Repeat on all ${count} ${unit}</label>
        <p class="sm-outline-hint" role="status"></p>
        ${matched ? `<p>${rim ? "Changing the rim turns off Match foot." : "The rim will follow the foot."}</p>` : ""}
      </section>
    </div>`;
    const $ = selector => modal.querySelector(selector);
    const button = key => $(`[data-edit="${key}"]`);
    const plot = $(".sm-plan"), repeat = $(".sm-repeat input");
    const stage = parent.querySelector(".sm-stage"), after = stage.nextElementSibling;
    const background = Array.from(parent.children);
    // Move the live view with its current camera instead of creating a second
    // WebGL renderer. The existing view buttons and orbit keep working.
    $(".sm-outline-body").append(stage);
    background.forEach(el => { el.inert = true; });
    parent.append(modal);
    modal.showModal();

    const seed = geometry.outlineNodes({ ...end, custom: undefined });
    const first = polygon ? (end.roundness < .001 ? 1 : 2) : 0;
    let custom = end.custom, selected = Math.min(first, (custom || seed).length - 1);
    let linked = smooth((custom || seed)[selected]), drag, scale;
    const nodes = () => custom || seed;
    const changed = () => JSON.stringify(custom) !== JSON.stringify(end.custom);
    const snapshot = () => ({ custom, selected });
    const history = window.ClaylineStudioState.createHistory({
      onChange: ({ canUndo, canRedo }) => {
        button("undo").disabled = !canUndo;
        button("redo").disabled = !canRedo;
      },
    });
    history.seed(snapshot());
    repeat.checked = polygon && symmetric(nodes(), count);
    const repeats = () => repeat.checked && !repeat.disabled ? count : 1;
    const active = () => $(`[data-node="${selected}"]`);
    const focus = () => active()?.focus({ preventScroll: true });
    const hint = (message = "") => {
      $(".sm-outline-hint").textContent = message ||
        `Drag dots to shape the outline or squares to bend it. Click the line to add a point. ${modifier}-drag a square to move it alone.`;
    };
    // Match Top, including the final rotation of an asymmetric rim.
    const angle = rim ? twist * Math.PI / 180 : 0;
    const delta = (dx, dy) => turn(dx / scale, -dy / scale, -angle);
    function draw() {
      const list = nodes(), n = list.length;
      const w = plot.clientWidth, h = plot.clientHeight;
      if (!w || !h) return;
      const extent = Math.max(1.12, ...list.map(p => Math.max(...[0,2,4].map(j => Math.hypot(p[j], p[j+1])))));
      if (!drag) scale = Math.max(1, (Math.min(w, h) / 2 - 15) / extent);
      const pos = (node, k = 0) => {
        const [x,y] = turn(node[k], node[k+1], angle);
        return [w / 2 + scale * x, h / 2 - scale * y];
      };
      const place = (el, [x, y]) => {
        el.style.left = x + "px";
        el.style.top = y + "px";
      };
      const segments = list.map((p,i) => {
        const q = list[(i+1) % n];
        return `C${pos(p,4)} ${pos(q,2)} ${pos(q)}`;
      });
      $(".sm-axis").setAttribute("d", `M0 ${h/2}H${w}M${w/2} 0V${h}`);
      $(".sm-fill").setAttribute("d", "M" + pos(list[0]) + segments.join("") + "Z");
      $(".sm-segments").innerHTML = segments.map((d,i) =>
        `<path data-edge="${i}" d="M${pos(list[i])}${d}"/>`).join("");
      const p = list[selected];
      $(".sm-arms").setAttribute("d", `M${pos(p,2)}L${pos(p)}L${pos(p,4)}`);
      place($('[data-arm="in"]'), pos(p,2));
      place($('[data-arm="out"]'), pos(p,4));
      if (plot.querySelectorAll("[data-node]").length !== n) {
        plot.querySelectorAll("[data-node]").forEach(el => el.remove());
        list.forEach((_,i) => {
          const dot = document.createElement("button");
          dot.className = "sm-point";
          dot.dataset.node = i;
          dot.setAttribute("aria-label", "Outline point " + (i+1));
          dot.title = "Drag or use arrow keys to move · Delete to remove";
          plot.append(dot);
        });
      }
      repeat.disabled = !symmetric(list, count);
      $(".sm-repeat").hidden = count === 1;
      plot.querySelectorAll("[data-node]").forEach((dot, i) => {
        place(dot, pos(list[i]));
        dot.setAttribute("aria-pressed", i === selected);
        dot.classList.toggle("sm-paired", i !== selected && (i - selected) % (n / repeats()) === 0);
      });
      button("link").setAttribute("aria-pressed", linked);
      button("link").textContent = linked ? "Linked handles" : "Split handles";
      button("remove").disabled = n - repeats() < 3;
      button("add").disabled = n + repeats() > geometry.maxOutlineNodes;
      button("reset").disabled = !custom;
    }

    function select(i) {
      if (selected !== i) {
        selected = i;
        linked = smooth(nodes()[i]);
        history.amend(entry => ({ ...entry, selected }));
      }
      hint();
      draw();
    }
    function restore(state) {
      ({ custom, selected } = state);
      linked = smooth(nodes()[selected]);
      hint();
      draw();
      update(custom);
    }
    function step(direction) {
      if (!drag) {
        const state = history[direction]();
        if (state) restore(state);
      }
      return true;
    }
    function accept(list, index = selected) {
      // The loft and both caps need one continuous circuit around the centre.
      if (!geometry.customRing(list)) {
        hint("Keep the outline around the center without folding it back on itself.");
        return false;
      }
      custom = list;
      selected = index;
      hint();
      draw();
      update(custom);
      return true;
    }

    // Repeat a gesture by rotating it into the other sectors of the outline.
    function move(start, offset, dx, dy, together) {
      const list = clone(start), copies = repeats();
      for (let i = 0; i < copies; i++) {
        const p = list[(selected + i * list.length / copies) % list.length];
        const [x,y] = turn(dx, dy, TAU * i / copies);
        for (let k = offset; k < (offset ? offset + 2 : 6); k += 2) {
          p[k] += x;
          p[k+1] += y;
        }
        if (offset && together) align(p, offset);
      }
      return accept(list);
    }

    function insert(index, t) {
      if (button("add").disabled) {
        hint("Remove a point before adding another.");
        return false;
      }
      const list = clone(nodes()), stride = list.length / repeats();
      const result = [];
      let at;
      list.forEach((p,i) => {
        result.push(p);
        if ((i - index) % stride) return;
        const q = list[(i+1) % list.length];
        const { left, right, node } = divide(p, q, t);
        p.splice(4, 2, ...left);
        q.splice(2, 2, ...right);
        if (index === i) at = result.length;
        result.push(node);
      });
      if (!accept(result, at)) return false;
      linked = true;
      return true;
    }
    function remove() {
      if (button("remove").disabled) return;
      const stride = nodes().length / repeats();
      const list = nodes().filter((p,i) => (i - selected) % stride !== 0);
      const at = Math.min(list.length - 1, selected - Math.floor(selected / stride));
      if (accept(list, at)) {
        linked = smooth(list[at]);
        history.push(snapshot());
        draw();
        focus();
      }
    }

    plot.addEventListener("pointerdown", e => {
      if (drag || e.button !== 0) return;
      let target = e.target.closest("[data-node],[data-arm],[data-edge]");
      if (!target) return;
      e.preventDefault();
      // Hit areas can overlap around a tight corner. Grab the nearest dot
      // or handle, independent of which button happens to paint on top.
      const rect = plot.getBoundingClientRect();
      const x = e.clientX - rect.left - plot.clientLeft, y = e.clientY - rect.top - plot.clientTop;
      let distance = 12;
      for (const item of plot.querySelectorAll("button")) {
        const d = Math.hypot(x - parseFloat(item.style.left), y - parseFloat(item.style.top));
        if (d < distance) { target = item; distance = d; }
      }
      const { node, arm, edge } = target.dataset;
      if (node !== undefined) select(Number(node));
      const before = snapshot();
      if (edge !== undefined) {
        const i = Number(edge), list = nodes();
        const t = nearest(list[i], list[(i+1) % list.length],
          ...delta(x - plot.clientWidth / 2, y - plot.clientHeight / 2));
        if (!insert(i, t)) return;
      }
      (arm ? target : active()).focus({ preventScroll: true });
      plot.setPointerCapture(e.pointerId);
      drag = { id: e.pointerId, x: e.clientX, y: e.clientY, before, start: nodes(),
        offset: arm === "in" ? 2 : arm ? 4 : 0, linked, separate: e.altKey };
    });
    plot.addEventListener("pointermove", e => {
      if (e.pointerId !== drag?.id) return;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (!drag.moved && Math.hypot(dx,dy) < 1.5) return;
      drag.moved = true;
      if (drag.offset) linked = drag.linked && !drag.separate && !e.altKey;
      move(drag.start, drag.offset, ...delta(dx,dy), linked);
    });
    function release(e) {
      if (e.pointerId !== drag?.id) return;
      const { before } = drag;
      drag = null;
      if (e.type === "pointercancel") return restore(before);
      history.push(snapshot());
      draw();
    }
    for (const event of ["pointerup", "pointercancel", "lostpointercapture"]) plot.addEventListener(event, release);

    plot.addEventListener("keydown", e => {
      if (drag || e.metaKey || e.ctrlKey) return;
      const { node, arm } = e.target.dataset;
      if (node === undefined && !arm) return;
      if (node !== undefined) select(Number(node));
      if (["Delete", "Backspace"].includes(e.key)) {
        e.preventDefault();
        if (!e.repeat) remove();
        return;
      }
      if (!e.key.startsWith("Arrow")) return;
      e.preventDefault();
      const step = e.shiftKey ? 5 : 1;
      const dx = ((e.key === "ArrowRight") - (e.key === "ArrowLeft")) * step;
      const dy = ((e.key === "ArrowDown") - (e.key === "ArrowUp")) * step;
      if (arm && e.altKey) linked = false;
      if (move(nodes(), arm === "in" ? 2 : arm ? 4 : 0, ...delta(dx,dy), linked)) history.push(snapshot());
    });

    const observer = new ResizeObserver(draw);
    observer.observe(plot);
    function close(value) {
      observer.disconnect();
      after.before(stage);
      background.forEach(el => { el.inert = false; });
      modal.close();
      modal.remove();
      finish(value);
    }
    const cancel = () => close(end.custom);
    modal.addEventListener("cancel", e => {
      e.preventDefault();
      e.stopPropagation();
      cancel();
    });
    repeat.addEventListener("change", draw);
    modal.addEventListener("click", e => {
      const target = e.target.closest("button");
      if (!target || target.dataset.view) return;
      e.stopPropagation();
      if (drag) return;
      const { node, edit } = target.dataset;
      if (node !== undefined) return select(Number(node));
      if (edit === "cancel") return cancel();
      if (edit === "apply") return close(custom);
      if (edit === "undo" || edit === "redo") return step(edit);
      if (edit === "remove") return remove();
      if (edit === "add" && !insert(selected, .5)) return;
      if (edit === "reset") restore({ custom: undefined, selected: first });
      if (edit === "link") {
        if (!linked && !smooth(nodes()[selected]) && !move(nodes(), 4, 0, 0, true)) return;
        linked = !linked;
      }
      if (edit) {
        history.push(snapshot());
        draw();
        if (edit === "add") focus();
      }
    });
    hint();
    draw();
    focus();
    return { step, cancel, changed };
  };
})();
