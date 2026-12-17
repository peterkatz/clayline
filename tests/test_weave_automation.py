"""Live Mesh Mode automation against the actual page and slicer."""

from __future__ import annotations

import base64
from pathlib import Path

from weave_page_rig import run_page


def test_unsliced_job_keeps_parked_print_range_in_settings_and_project_copy() -> None:
    mesh = Path(__file__).parent / "fixtures" / "mesh" / "cylinder.obj"
    encoded = base64.b64encode(mesh.read_bytes()).decode("ascii")
    out = run_page(
        f'const model = "{encoded}";'
        + r"""
  weaveMode.importMesh({ name: "cylinder.obj", base64: model });
  await settle(1000);
  const slice = {range_enabled: true, range_from: 2, range_to: 5};
  await weaveMode.automation({action: "configure", patch: {slice}});
  const live = await weaveMode.automation({action: "settings"});
  out.parked = !live.sliced && !$("#weaveRangeEnabled").checked;
  const copy = await weaveMode.automation({action: "copy"});
  const saved = await codec.read(copy.blob);
  const range = ({slice}) => [slice.range_enabled, slice.range_from, slice.range_to];
  out.live = range(live.settings);
  out.saved = range(saved.settings);
""",
        studio_controls=True,
    )
    assert out["parked"]
    assert out["live"] == out["saved"] == [True, 2, 5]


def test_live_mesh_job_edits_and_exact_exports() -> None:
    mesh = Path(__file__).parent / "fixtures" / "mesh" / "cylinder.obj"
    encoded = base64.b64encode(mesh.read_bytes()).decode("ascii")
    out = run_page(
        f'const model = "{encoded}";'
        + r"""
  const run = (action, fields = {}) => weaveMode.automation({action, ...fields});
  async function rejected(action, fields) {
    try { await run(action, fields); return false; } catch { return true; }
  }
  weaveMode.importMesh({ name: "cylinder.obj", base64: model });
  await settle(1000);
  out.placed = await run("inspect");
  out.original = (await run("mesh")).base64 === model;
  out.slicing = await run("slice");
  await settle(3000);
  out.ready = await run("inspect");
  const initial = await run("settings");
  const history = () => weaveMode.historyState().index;
  const start = history();
  const exact = page.S.exactResult;
  out.invalid = [
    await rejected("configure", {patch: {placement: {scale: -1}}}),
    await rejected("configure", {patch: {slice: {layer_heigt: 1}}}),
    await rejected("configure", {patch: {pattern: {settings: {bottom_layers: -1}}}}),
  ];
  out.preserved = start === history() && page.S.exactResult === exact
    && JSON.stringify(await run("settings")) === JSON.stringify(initial);
  const patch = {export: {flow_multiplier: 1.08}, pattern: {settings: {bottom_layers: 2}}};
  out.edited = await run("configure", {patch});
  out.stale = await rejected("gcode") && await rejected("moves");
  await settle(3000);
  const changed = await run("settings");
  out.step = history() - start;
  out.fields = [changed.sliced, changed.settings.export.flow_multiplier,
    JSON.parse(changed.settings.pattern_json).settings.bottom_layers];
  const first = await run("moves", {floor_only: true, count: 2});
  const more = await run("moves", {floor_only: true, count: 2, start: first.next_start});
  const row = first.moves[0];
  const motion = row[first.columns.indexOf("motion")];
  out.pagination = first.moves.length === 2 && more.moves[0][0] === first.next_start
    && row[first.columns.indexOf("role")] === "floor"
    && JSON.stringify(row.slice(1, 4))
      === JSON.stringify(page.S.exactResult.trace.moves[motion - 1].slice(0, 3));
  const print = await run("gcode");
  out.gcode = print.name.endsWith(".gcode")
    && print.text.split("\n")[row[first.columns.indexOf("gcode_line")] - 1].length > 0;
  const copy = await run("copy");
  out.copy = copy.name.endsWith(".clayline") && copy.blob.size > 0;
  weaveMode.undo();
  await settle(3000);
  out.undo = (await run("settings")).settings.export.flow_multiplier
    === initial.settings.export.flow_multiplier;
  await run("configure", {patch: {placement: {scale_x: 1.1}}});
  await settle(3000);
  out.resized = await run("inspect");
  await run("configure", {patch: {export: {flow_multiplier: 1.1}}});
  await run("stop");
  await settle(3000);
  out.stopped = await run("inspect");
""",
        studio_controls=True,
    )
    assert out["placed"]["name"] == "cylinder.obj" and not out["placed"]["sliced"]
    assert out["original"] and out["slicing"]["busy"]
    assert out["ready"]["finalized"] and out["ready"]["exportable"]
    assert out["ready"]["move_count"] > 0 and out["ready"]["layer_count"] > 0
    assert all(out["invalid"]) and out["preserved"]
    assert out["edited"]["busy"] and not out["edited"]["exportable"] and out["stale"]
    assert out["step"] == 1 and out["fields"] == [True, 1.08, 2]
    assert out["pagination"] and out["gcode"] and out["copy"] and out["undo"]
    assert out["resized"]["exportable"]
    assert out["resized"]["dimensions_mm"]["width"] > out["placed"]["dimensions_mm"]["width"]
    assert out["stopped"]["sliced"] and not out["stopped"]["busy"]
    assert not out["stopped"]["exportable"]
