"""Mesh placement through the page, real Three.js picking and the mesh engine."""

from __future__ import annotations

import base64
from typing import Any

import pytest
import trimesh
from weave_page_rig import run_page

_BOX = trimesh.creation.box(extents=(80, 60, 120)).export(file_type="obj")
_MODEL = base64.b64encode(_BOX.encode("utf-8")).decode("ascii")

_SETUP = r"""
  const host = $("#weaveToolpathHost");
  const view = window.claylineViewport3d;
  const visible = () => !host.querySelector(".mesh-turntable").hidden;
  const handle = name => host.querySelector('[data-turn-handle="' + name + '"]');
  const mode = axis => host.querySelector('[data-turn-axis="' + axis + '"]');
  const active = () => Array.from(
    host.querySelectorAll('[data-turn-axis][aria-pressed="true"]'), el => el.dataset.turnAxis,
  );
  const rotation = () => ["#weaveRotateX", "#weaveRotateY", "#weaveRotate"]
    .map(selector => Number($(selector).value));
  const placement = () => page.weaveSettingsSnapshot().placement;
  const uploads = () => requests.filter(r => r.url.startsWith("/api/weave/mesh")).length;
  const index = () => weaveMode.historyState().index;
  const escape = () => document.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape"}));
  const pointer = (target, type, dx = 0, dy = 0, shiftKey = false) =>
    target.dispatchEvent(new PointerEvent(type, {
      bubbles: true, button: 0, pointerId: 7, clientX: 400 + dx, clientY: 300 + dy, shiftKey,
    }));
  const down = target => pointer(target, "pointerdown");
  const move = (dx, dy, shift) => pointer(host, "pointermove", dx, dy, shift);
  const up = (dx = 0, dy = 0) => pointer(host, "pointerup", dx, dy);
  weaveMode.importMesh({ name: "box.obj", base64: model });
  await settle(1000);
  view.framePiece();
  await settle(32);
  const start = index();
  out.initial = visible();
  // Pressing the centre of the fitted box selects it without making an edit.
  down(view.getCanvas());
  up();
  await settle(32);
  out.selected = visible();
  out.mode = active();
  out.selectionSteps = index() - start;
"""


def _page(body: str) -> dict[str, Any]:
    result = run_page(
        f'const model = "{_MODEL}";' + _SETUP + body, viewport=True, studio_controls=True
    )
    assert not result["initial"] and result["selected"]
    assert result["mode"] == ["z"]
    assert result["selectionSteps"] == 0
    return result


def test_body_drag_moves_and_turntable_steps_aside_for_face_picking_and_slice() -> None:
    out = _page(
        r"""
  down(view.getCanvas());
  move(20, 0);
  up(20, 0);
  await settle(1000);
  out.moved = placement();
  out.steps = index() - start;
  out.shown = [visible()];
  click("#weaveLayFlat");
  await settle(100);
  out.shown.push(visible());
  escape();
  await settle(32);
  out.shown.push(visible());
  view.setTrace({ positions: new Float32Array([200,200,10,210,210,10]),
    kind: new Uint8Array(2), colors: new Float32Array(6), beadWidth: 5 });
  await settle(32);
  out.shown.push(visible());
  view.clearTrace();
  await settle(32);
  out.shown.push(visible());
  escape();
  await settle(32);
  out.shown.push(visible());
  out.finalSteps = index() - start;
"""
    )
    assert out["moved"]["offset_x"] != 0
    assert out["moved"]["rotation_deg"] == 0
    assert out["steps"] == out["finalSteps"] == 1
    assert out["shown"] == [True, False, True, False, True, False]


def test_return_to_turntable_preserves_the_print_until_a_placement_edit() -> None:
    out = _page(
        r"""
  escape(); // A form that was not selected when sliced.
  type("#weaveHeightEdit", 36);
  await settle(1000);
  const button = $("#weavePlacementButton");
  const slice = $("#weaveSettleButton");
  const scrub = window.claylineScrubber;
  const viewState = () => ({
    path: view.surfacePickState().pathShowing,
    handles: visible(),
    action: button.hidden ? "" : $("#weavePlacementLabel").textContent,
    scrub: !$("#scrubDock").hidden,
    export: !$("#weaveDownloadButton").disabled,
  });
  out.before = button.hidden && !slice.hidden;
  click(slice);
  await settle(3000);
  scrub.locate(50);
  await settle(32);
  const saved = page.S.exactResult;
  const step = index();
  const sent = requests.length;
  out.sliced = viewState();
  click(button);
  await settle(32);
  out.open = viewState();
  down(handle("height"));
  move(0, -40);
  escape();
  up();
  out.cancel = viewState();
  escape();
  out.escape = viewState();
  click(button);
  click(button);
  out.back = viewState();
  out.same = saved === page.S.exactResult && index() === step
    && requests.length === sent && scrub.getState().hi === 50;

  // Draw with an empty bed clears the shared renderer's path.
  window.claylineTilesMode = { restoreScrubber: () => view.clearTrace() };
  weaveMode.activateTiles();
  weaveMode.activate();
  await settle(32);
  out.returned = viewState();
  click(button);
  await settle(32);
  down(handle("angle"));
  move(48, 0, true);
  up(48, 0);
  // Even before the debounced model upload, the old path cannot be exported.
  out.changed = viewState();
  out.pending = slice.disabled && !slice.hidden && !page.S.slice && !page.S.exactResult;
  await settle(1000);
  out.ready = !slice.disabled && !slice.hidden && visible();
  out.steps = index() - step;
  out.rotation = rotation();
  weaveMode.undo();
  await settle(3000);
  out.undone = viewState();
"""
    )
    assert out["before"]
    assert out["sliced"] == {
        "path": True,
        "handles": False,
        "action": "Rotate & resize",
        "scrub": True,
        "export": True,
    }
    assert out["escape"] == out["back"] == out["returned"] == out["undone"] == out["sliced"]
    assert out["open"] == {
        "path": False,
        "handles": True,
        "action": "Back to print path",
        "scrub": False,
        "export": True,
    }
    assert out["cancel"] == out["open"]
    assert out["same"]
    assert out["changed"] == {
        "path": False,
        "handles": True,
        "action": "",
        "scrub": False,
        "export": False,
    }
    assert out["pending"] and out["ready"] and out["steps"] == 1
    assert out["rotation"][2] != 0


def test_turn_and_both_tilts_snap_on_shift_and_commit_once_each() -> None:
    out = _page(
        r"""
  for (const axis of ["z", "x", "y"]) {
    const before = uploads();
    click(mode(axis));
    await settle(32);
    const [dx, dy] = axis === "z" ? [48, 0] : [0, 48];
    down(handle("angle"));
    move(dx / 2, dy / 2);
    move(dx, dy, true);
    await settle(32);
    const preview = rotation();
    up(dx, dy);
    await settle(1000);
    out[axis] = { preview, rotation: rotation(), active: active(), visible: visible(),
      steps: index() - start, uploads: uploads() - before };
    weaveMode.undo();
    await settle(1000);
    out[axis].undone = rotation();
  }
"""
    )
    for i, axis in enumerate("xyz"):
        turn = out[axis]
        assert turn["visible"] and turn["active"] == [axis]
        assert turn["preview"] == turn["undone"] == [0, 0, 0]
        assert turn["steps"] == turn["uploads"] == 1
        assert turn["rotation"][i] != 0 and turn["rotation"][i] % 15 == 0
        assert all(v == 0 for j, v in enumerate(turn["rotation"]) if j != i)


def test_dragging_height_resizes_the_fitted_mesh_proportionally_and_is_undoable() -> None:
    out = _page(
        r"""
  type("#weaveHeightEdit", 60);
  await settle(1000);
  const before = index();
  down(handle("height"));
  move(0, -12);
  move(0, -24);
  up(0, -24);
  await settle(1000);
  out.steps = index() - before;
  out.placement = placement();
  const b = page.S.mesh.bounds_mm;
  out.xyz = [b.max_x - b.min_x, b.max_y - b.min_y, b.max_z - b.min_z];
  weaveMode.undo();
  await settle(1000);
  out.undone = placement();
"""
    )
    assert out["steps"] == 1
    height = out["placement"]["fit_height"]
    assert 60 < height < 120
    assert out["placement"]["scale"] is None
    assert out["xyz"] == pytest.approx([height * 2 / 3, height / 2, height], abs=0.001)
    assert out["undone"]["fit_height"] == 60


def test_escape_cancels_the_drag_before_dismissing_the_controls() -> None:
    out = _page(
        r"""
  const before = uploads();
  const startingLabel = handle("angle").textContent;
  down(handle("angle"));
  move(60, 0);
  await settle(32);
  out.preview = handle("angle").textContent !== startingLabel;
  escape();
  up(60, 0);
  await settle(1000);
  out.kept = visible();
  out.reverted = handle("angle").textContent === startingLabel;
  out.steps = index() - start;
  out.rotation = rotation();
  out.uploads = uploads() - before;
  escape();
  await settle(32);
  out.closed = !visible();
"""
    )
    assert out["preview"] and out["reverted"]
    assert out["kept"] and out["closed"]
    assert out["steps"] == out["uploads"] == 0
    assert out["rotation"] == [0, 0, 0]


def test_returning_from_draw_keeps_one_keyboard_handler_for_each_grip() -> None:
    out = _page(
        r"""
  // Draw borrows the renderer, without any controls for placing a mesh.
  const { vertices, faces } = page.S.lastMeshPreview;
  view.init($("#toolpathView"));
  await settle(32);
  out.away = visible();
  view.init(host);
  view.setMesh(vertices, faces);
  await settle(32);
  down(view.getCanvas());
  up();
  await settle(32);
  out.back = visible();
  const key = (name, key) =>
    handle(name).dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, key }));
  key("angle", "ArrowRight");
  await settle(1000);
  out.rotation = rotation();
  click('[data-unit-choice="in"]');
  await settle(100);
  out.inches = handle("height").textContent.trim();
  key("height", "ArrowUp");
  await settle(1000);
  out.nudged = handle("height").textContent.trim();
  click('[data-unit-choice="mm"]');
  await settle(100);
  out.height = page.S.mesh.bounds_mm.max_z;
  out.steps = index() - start;
"""
    )
    assert not out["away"] and out["back"]
    assert out["rotation"] == [0, 0, 1]
    assert (out["inches"], out["nudged"]) == ("4.72 in", "4.73 in")
    assert out["height"] == pytest.approx(120 + 0.01 * 25.4, abs=0.001)
    assert out["steps"] == 2
