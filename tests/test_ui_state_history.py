from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "clayline" / "webui" / "static"
MODULE = STATIC / "studio-state.js"
WEAVE = (STATIC / "weave.js").read_text(encoding="utf-8")


def _run_node(script: str) -> dict[str, object]:
    completed = subprocess.run(
        ["node", "-e", script],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(completed.stdout)


def test_versioned_mode_storage_round_trips_and_self_heals() -> None:
    result = _run_node(
        f"""
        const assert = require("node:assert/strict");
        const ui = require({json.dumps(str(MODULE))});
        class Storage {{
          constructor() {{ this.values = new Map(); this.removed = []; }}
          getItem(key) {{ return this.values.has(key) ? this.values.get(key) : null; }}
          setItem(key, value) {{ this.values.set(key, value); }}
          removeItem(key) {{ this.removed.push(key); this.values.delete(key); }}
        }}
        const storage = new Storage();
        const draw = {{schema: "draw.v1", payload: {{layers: 3}}}};
        const weave = {{schema: "weave.v1", pattern_json: "{{}}"}};
        assert.equal(ui.saveMode(storage, "draw", draw), true);
        assert.equal(ui.saveMode(storage, "weave", weave), true);
        const loaded = ui.loadMode(storage, "draw", row => row.schema === "draw.v1");
        assert.deepEqual(loaded, draw);
        loaded.payload.layers = 99;
        assert.equal(ui.loadMode(storage, "draw").payload.layers, 3);
        ui.clearMode(storage, "draw");
        assert.equal(ui.loadMode(storage, "draw"), null);
        assert.deepEqual(ui.loadMode(storage, "weave"), weave);

        // A bad mode heals locally and leaves the other mode intact.
        ui.saveMode(storage, "draw", {{schema: "old"}});
        assert.equal(ui.loadMode(storage, "draw", row => row.schema === "draw.v1"), null);
        assert.deepEqual(ui.loadMode(storage, "weave"), weave);

        // Corrupt JSON and an old outer schema both fall back and remove the key.
        storage.setItem(ui.STORAGE_KEY, "{{not-json");
        assert.equal(ui.loadMode(storage, "draw"), null);
        assert.equal(storage.getItem(ui.STORAGE_KEY), null);
        storage.setItem(
          ui.STORAGE_KEY,
          JSON.stringify({{schema: "clayline.ui-state.v0", modes: {{}}}}),
        );
        assert.equal(ui.loadMode(storage, "draw"), null);
        assert.equal(storage.getItem(ui.STORAGE_KEY), null);

        console.log(JSON.stringify({{
          key: ui.STORAGE_KEY,
          schema: ui.ENVELOPE_SCHEMA,
          removals: storage.removed.length,
        }}));
        """
    )
    assert result == {
        "key": "clayline-ui-state.v1",
        "schema": "clayline.ui-state.v1",
        "removals": 2,
    }


def test_settings_storage_prefers_native_bridge_and_falls_back_to_browser() -> None:
    result = _run_node(
        f"""
        const assert = require("node:assert/strict");
        const ui = require({json.dumps(str(MODULE))});
        const native = {{kind: "native"}};
        const browser = {{kind: "browser"}};
        assert.equal(
          ui.settingsStorage({{claylineSettingsStorage: native, localStorage: browser}}),
          native,
        );
        assert.equal(ui.settingsStorage({{localStorage: browser}}), browser);
        assert.equal(ui.settingsStorage({{}}), null);
        console.log(JSON.stringify({{preferred: ui.settingsStorage({{
          claylineSettingsStorage: native, localStorage: browser,
        }}).kind}}));
        """
    )
    assert result == {"preferred": "native"}


def test_settled_writer_coalesces_suspends_and_clears() -> None:
    result = _run_node(
        f"""
        const assert = require("node:assert/strict");
        const ui = require({json.dumps(str(MODULE))});
        const values = new Map();
        const storage = {{
          getItem: key => values.has(key) ? values.get(key) : null,
          setItem: (key, value) => values.set(key, value),
          removeItem: key => values.delete(key),
        }};
        let callbacks = new Map();
        let nextTimer = 0;
        let captureCount = 0;
        let value = 0;
        const settled = [];
        const writer = ui.createSettledWriter({{
          storage,
          mode: "draw",
          capture: () => ({{value, capture: ++captureCount}}),
          setTimer: callback => {{
            const id = ++nextTimer;
            callbacks.set(id, callback);
            return id;
          }},
          clearTimer: id => callbacks.delete(id),
          onSettled: (snapshot, saved) => settled.push({{snapshot, saved}}),
        }});
        writer.schedule();
        value = 1;
        writer.schedule();
        value = 2;
        assert.equal(callbacks.size, 1);
        [...callbacks.values()][0]();
        callbacks.clear();
        assert.deepEqual(ui.loadMode(storage, "draw"), {{value: 2, capture: 1}});

        writer.suspend(() => {{ value = 3; writer.schedule(); writer.flush(); }});
        assert.equal(captureCount, 1);
        assert.deepEqual(ui.loadMode(storage, "draw"), {{value: 2, capture: 1}});
        value = 4;
        writer.flush();
        assert.deepEqual(ui.loadMode(storage, "draw"), {{value: 4, capture: 2}});
        writer.clear();
        assert.equal(ui.loadMode(storage, "draw"), null);
        assert.deepEqual(settled, [
          {{snapshot: {{value: 2, capture: 1}}, saved: true}},
          {{snapshot: {{value: 4, capture: 2}}, saved: true}},
        ]);
        console.log(JSON.stringify({{
          captureCount, timers: callbacks.size, settled: settled.length,
        }}));
        """
    )
    assert result == {"captureCount": 2, "timers": 0, "settled": 2}


def test_snapshot_history_runs_long_chains_caps_and_truncates_redo() -> None:
    result = _run_node(
        f"""
        const assert = require("node:assert/strict");
        const ui = require({json.dumps(str(MODULE))});
        const history = ui.createHistory({{limit: 100}});
        history.seed({{value: 0, nested: {{keep: true}}}});
        for (let value = 1; value <= 20; value += 1) history.push({{value}});
        for (let value = 19; value >= 0; value -= 1) {{
          assert.equal(history.undo().value, value);
        }}
        assert.equal(history.undo(), null);
        for (let value = 1; value <= 20; value += 1) {{
          assert.equal(history.redo().value, value);
        }}
        assert.equal(history.redo(), null);

        assert.equal(history.undo().value, 19);
        assert.equal(history.undo().value, 18);
        history.push({{value: 99}});
        assert.equal(history.redo(), null);
        assert.deepEqual(history.current(), {{value: 99}});
        const copy = history.current();
        copy.value = -1;
        assert.equal(history.current().value, 99);

        const capped = ui.createHistory({{limit: 100}});
        capped.seed({{value: 0}});
        for (let value = 1; value <= 150; value += 1) capped.push({{value}});
        assert.equal(capped.state().length, 100);
        for (let count = 0; count < 99; count += 1) capped.undo();
        assert.deepEqual(capped.current(), {{value: 51}});
        assert.equal(capped.state().canUndo, false);
        const reset = ui.createHistory();
        reset.seed({{value: "factory"}});
        reset.push({{value: "edited"}});
        reset.seed({{value: "factory"}});
        assert.deepEqual(reset.state(), {{
          canUndo: false, canRedo: false, length: 1, index: 0,
        }});
        console.log(JSON.stringify({{
          chain: history.state(),
          capped: capped.state(),
        }}));
        """
    )
    assert result == {
        "chain": {"canUndo": True, "canRedo": False, "length": 20, "index": 19},
        "capped": {"canUndo": False, "canRedo": True, "length": 100, "index": 0},
    }


def test_long_pointer_gesture_persists_mid_drag_but_records_one_step() -> None:
    result = _run_node(
        f"""
        const assert = require("node:assert/strict");
        const ui = require({json.dumps(str(MODULE))});
        const values = new Map();
        const storage = {{
          getItem: key => values.has(key) ? values.get(key) : null,
          setItem: (key, value) => values.set(key, value),
          removeItem: key => values.delete(key),
        }};
        let callback = null;
        let gestureActive = false;
        let value = 0;
        const history = ui.createHistory();
        history.seed({{value}});
        const writer = ui.createSettledWriter({{
          storage,
          mode: "weave",
          capture: () => ({{value}}),
          setTimer: next => {{ callback = next; return 1; }},
          clearTimer: () => {{ callback = null; }},
          onSettled: snapshot => {{ if (!gestureActive) history.push(snapshot); }},
        }});
        gestureActive = true;
        value = 4;
        writer.schedule();
        callback(); // Artist pauses longer than the persistence debounce.
        assert.equal(ui.loadMode(storage, "weave").value, 4);
        assert.equal(history.state().length, 1);
        value = 9;
        writer.schedule();
        callback(); // A second long pause still must not add an undo step.
        assert.equal(history.state().length, 1);
        gestureActive = false;
        writer.flush(); // Pointer release records exactly the final state.
        assert.deepEqual(history.state(), {{
          canUndo: true, canRedo: false, length: 2, index: 1,
        }});
        assert.deepEqual(history.undo(), {{value: 0}});
        console.log(JSON.stringify(history.state()));
        """
    )
    assert result == {"canUndo": False, "canRedo": True, "length": 2, "index": 0}


def test_weave_restore_action_chooses_existing_application_path() -> None:
    result = _run_node(
        f"""
        const assert = require("node:assert/strict");
        const ui = require({json.dumps(str(MODULE))});
        const base = {{
          placement: {{up_axis: "z", scale: 1, offset_x: 0}},
          slice: {{
            profile: "potterbot-xl", nozzle: 5, layer_height: 1.5,
            first_layer_height: 1.5, sample_spacing: 1, bead_width: 5,
          }},
          pattern_json: "flat",
          export: {{flow_multiplier: 1}},
        }};
        function next(patch) {{
          return {{
            ...base,
            ...patch,
            placement: {{...base.placement, ...(patch.placement || {{}})}},
            slice: {{...base.slice, ...(patch.slice || {{}})}},
            export: {{...base.export, ...(patch.export || {{}})}},
          }};
        }}
        const actions = [
          ui.weaveRestoreAction(base, next({{placement: {{offset_x: 8}}}}), {{
            hasFile: true, hasSlice: true,
          }}),
          ui.weaveRestoreAction(base, next({{slice: {{profile: "other"}}}}), {{
            hasFile: true, hasSlice: true,
          }}),
          ui.weaveRestoreAction(base, next({{slice: {{layer_height: 2}}}}), {{
            hasFile: true, hasSlice: true,
          }}),
          ui.weaveRestoreAction(base, next({{pattern_json: "sine"}}), {{
            hasFile: true, hasSlice: true,
          }}),
          ui.weaveRestoreAction(base, next({{export: {{flow_multiplier: 1.2}}}}), {{
            hasFile: false, hasSlice: false,
          }}),
        ];
        assert.deepEqual(actions, ["mesh", "mesh", "slice", "settle", "invalidate"]);
        console.log(JSON.stringify(actions));
        """
    )
    assert result == ["mesh", "mesh", "slice", "settle", "invalidate"]


def test_weave_restore_action_slices_again_when_only_the_top_layer_rule_differs() -> None:
    # A print file 0.5.1 saved slices with only the layers under the top ("below");
    # every other job leaves the key out.  Opened over the same model at the same
    # numbers, settling would print the slice on the table, one layer taller than the
    # file's, while the status line said the model matched.
    result = _run_node(
        f"""
        const ui = require({json.dumps(str(MODULE))});
        const base = {{
          placement: {{up_axis: "z", scale: 1, offset_x: 0}},
          slice: {{
            profile: "potterbot-xl", nozzle: 5, layer_height: 1.5,
            first_layer_height: 1.5, sample_spacing: 1, bead_width: 5,
          }},
          pattern_json: "flat",
          export: {{flow_multiplier: 1}},
        }};
        const withTop = (snapshot, top) => ({{
          ...snapshot, slice: {{...snapshot.slice, top_layer: top}},
        }});
        const open = {{hasFile: true, hasSlice: true}};
        console.log(JSON.stringify([
          ui.weaveRestoreAction(base, withTop(base, "below"), open),
          ui.weaveRestoreAction(withTop(base, "below"), base, open),
          ui.weaveRestoreAction(withTop(base, "below"), withTop(base, "nearest"), open),
          ui.weaveRestoreAction(base, withTop(base, "nearest"), open),
          ui.weaveRestoreAction(withTop(base, "below"), withTop(base, "below"), open),
          ui.weaveRestoreAction(base, withTop(base, "below"), {{hasFile: false, hasSlice: false}}),
        ]));
        """
    )
    assert result == ["slice", "slice", "slice", "settle", "settle", "slice"]


def test_weave_restore_action_slices_again_when_only_ignore_hollows_differs() -> None:
    # Ignoring hollows changes the rings, so a saved job that differs from the one on
    # the table only in that switch has to slice again, not settle on the old rings.
    # Every save that says nothing about it kept the hollows.
    result = _run_node(
        f"""
        const ui = require({json.dumps(str(MODULE))});
        const base = {{
          placement: {{up_axis: "z", scale: 1, offset_x: 0}},
          slice: {{
            profile: "potterbot-xl", nozzle: 5, layer_height: 1.5,
            first_layer_height: 1.5, sample_spacing: 1, bead_width: 5,
          }},
          pattern_json: "flat",
          export: {{flow_multiplier: 1}},
        }};
        const withHollows = (snapshot, value) => ({{
          ...snapshot, slice: {{...snapshot.slice, hollows: value}},
        }});
        const open = {{hasFile: true, hasSlice: true}};
        console.log(JSON.stringify([
          ui.weaveRestoreAction(base, withHollows(base, "ignore"), open),
          ui.weaveRestoreAction(withHollows(base, "ignore"), base, open),
          ui.weaveRestoreAction(withHollows(base, "ignore"), withHollows(base, "keep"), open),
          ui.weaveRestoreAction(base, withHollows(base, "keep"), open),
          ui.weaveRestoreAction(withHollows(base, "ignore"), withHollows(base, "ignore"), open),
          ui.weaveRestoreAction(
            base, withHollows(base, "ignore"), {{hasFile: false, hasSlice: false}},
          ),
          ui.weaveRestoreAction(base, withHollows(base, "nonsense"), open),
        ]));
        """
    )
    assert result == ["slice", "slice", "slice", "settle", "settle", "slice", "settle"]


def _weave_snippet(start: str, end: str) -> str:
    begin = WEAVE.index(start)
    return WEAVE[begin : WEAVE.index(end, begin)]


def test_ignore_hollows_goes_into_the_request_and_the_saved_job_only_when_it_is_on() -> None:
    # The page's own lines run under node: the setter, the request line, the line
    # that writes the saved job, the one a saved job is read back with, and the
    # one a print file's settings are read with.
    setter = _weave_snippet("function setHollows", "\n  }\n") + "\n  }"
    request_line = 'if (S.hollows === "ignore") request.hollows = "ignore";'
    save_line = '...(S.hollows === "ignore" ? { hollows: "ignore" } : {}),'
    read_line = "setHollows(slice.hollows);"
    restore_line = 'hollows: saved.hollows === "ignore" ? "ignore" : "keep",'
    for line in (request_line, save_line, read_line, restore_line):
        assert WEAVE.count(line) == 1
    result = _run_node(
        f"""
        const control = {{checked: false}};
        const $ = () => control;
        const S = {{hollows: "keep"}};
        {setter}
        const request = () => {{ const request = {{nozzle: 3.5}}; {request_line} return request; }};
        const saved = () => ({{nozzle: 3.5, {save_line} }});
        const readSaved = (slice) => {{ {read_line} }};
        const readPrintFile = (saved) => ({{ {restore_line} }});
        const state = () => [S.hollows, control.checked];
        const out = {{}};

        out.fresh = [state(), request(), saved()];
        setHollows("ignore");
        out.on = [state(), request(), saved()];
        // Saved on, then the page is cleared and the saved slice is read back.
        const snapshot = JSON.parse(JSON.stringify(saved()));
        setHollows("keep");
        out.cleared = state();
        readSaved(snapshot);
        out.reopened = [state(), request()];
        // A save from before the switch existed carries no key and reopens as "keep".
        readSaved({{nozzle: 3.5}});
        out.older = [state(), request()];
        // Garbage never switches it on, and the switch follows the state.
        setHollows("ignore");
        setHollows("yes");
        out.garbage = state();
        // A print file that ignored hollows says so; one that says nothing kept them.
        out.printFile = [
          readPrintFile({{hollows: "ignore"}}),
          readPrintFile({{}}),
          readPrintFile({{hollows: "keep"}}),
          readPrintFile({{hollows: "nonsense"}}),
        ];
        console.log(JSON.stringify(out));
        """
    )
    assert result == {
        "fresh": [["keep", False], {"nozzle": 3.5}, {"nozzle": 3.5}],
        "on": [
            ["ignore", True],
            {"nozzle": 3.5, "hollows": "ignore"},
            {"nozzle": 3.5, "hollows": "ignore"},
        ],
        "cleared": ["keep", False],
        "reopened": [["ignore", True], {"nozzle": 3.5, "hollows": "ignore"}],
        "older": [["keep", False], {"nozzle": 3.5}],
        "garbage": ["keep", False],
        "printFile": [
            {"hollows": "ignore"},
            {"hollows": "keep"},
            {"hollows": "keep"},
            {"hollows": "keep"},
        ],
    }


def test_item_7_wiring_uses_full_mode_snapshots_without_weave_cache_identity() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    weave = (STATIC / "weave.js").read_text(encoding="utf-8")

    assert html.index("/static/studio-state.js") < html.index("/static/app.js")
    assert 'const DRAW_SETTINGS_SCHEMA = "clayline.draw-settings.v2";' in app
    snapshot_block = app.split("function drawSettingsSnapshot()", 1)[1].split(
        "function sameKeys", 1
    )[0]
    assert "passes: state.files.map" in snapshot_block
    assert "job: {" in snapshot_block
    for forbidden in ("scale_factor", "page_mode", "split_pages", "payload:"):
        assert forbidden not in snapshot_block
    # A row's Passes number is part of the job, so undo carries it (2026-12-06).
    assert "copies: rowPasses(file)" in snapshot_block
    assert '"draw",\n    validDrawSettings' not in app
    assert "drawStateWriter?.clear();" in app
    assert "`· ${zMode} · ${totalPasses} ${passWord}`" in app
    assert app.count("ClaylineStudioState.settingsStorage(window)") == 2

    assert "pattern_json: JSON.stringify(patternObject())" in weave
    assert '"weave",\n      validWeaveSettings' not in weave
    assert "applyCanonicalPattern(snapshot.pattern_json);" in weave
    assert "weaveStateWriter?.clear();" in weave
    assert weave.count("ClaylineStudioState.settingsStorage(window)") == 2
    snapshot_block = weave.split("function weaveSettingsSnapshot()", 1)[1].split(
        "function validWeaveSettings", 1
    )[0]
    for forbidden in ("mesh_id", "slice_id", "prepared_id", "result_id", "restoreRecipeId"):
        assert forbidden not in snapshot_block


def test_draw_calibration_defaults_use_schema_specific_auto_width() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")

    assert 'name="zMode" value="calibrated" checked' in html
    assert 'name="zMode" value="drape" checked' not in html
    assert 'name="beadWidthMode" value="auto" checked' in html
    assert 'name="beadWidthMode" value="measured"' in html
    assert 'id="beadWidthFollowChip"' not in html
    assert 'id="layerHeightFollowChip" aria-pressed="true"' in html
    assert "Starts at 30% of the nozzle (5 mm → 1.5 mm)" in html

    assert "const DRAW_LAYER_HEIGHT_RATIO = 0.30;" in app
    assert "Math.round(nozzle * DRAW_LAYER_HEIGHT_RATIO * 100) / 100" in app
    defaults_block = app.split("function applyDefaults(d)", 1)[1].split(
        "function updateProfileFacts", 1
    )[0]
    assert "input[name='beadWidthMode'][value='auto']" in defaults_block
    assert "state.layerHeightFollows = true;" in defaults_block
    assert 'setMmField("#beadWidth", nozzleMm);' in defaults_block
    assert 'setMmField("#layerHeight", startingLayerMm);' in defaults_block
    assert "input[name='zMode'][value='calibrated']" in defaults_block

    snapshot_block = app.split("function drawSettingsSnapshot()", 1)[1].split(
        "function validDrawSettings", 1
    )[0]
    assert "bead_width_mode: selectedBeadWidthMode()" in snapshot_block
    assert "bead_width_mm: effectiveBeadWidth()" in snapshot_block
    assert "layer_height_follows_nozzle: state.layerHeightFollows" in snapshot_block
    apply_block = app.split("function applyDrawSettings(", 1)[1].split(
        "function restoreDrawSettings", 1
    )[0]
    assert "input[name='beadWidthMode'][value='${job.bead_width_mode}']" in apply_block
    assert "job.layer_height_follows_nozzle !== false" in apply_block

    restore_block = app.split("function restoreDrawSettings()", 1)[1].split(
        "function syncHistoryButtons", 1
    )[0]
    assert ".removeItem?.(" in restore_block
    assert "validDrawSettings" not in restore_block
    assert "applyDrawSettings" not in restore_block


def test_item_1_wires_per_mode_history_to_settled_restore_paths() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    weave = (STATIC / "weave.js").read_text(encoding="utf-8")

    assert 'id="undoButton"' in html
    assert 'id="redoButton"' in html
    assert "limit: 100" in app
    assert "limit: 100" in weave
    assert "onSettled: (snapshot) => {" in app
    assert "onSettled: (snapshot) => {" in weave
    assert "drawStateWriter?.suspend(() => applyDrawSettings(snapshot, historyIds))" in app
    assert "applyWeaveSettings(snapshot, { settle: true, modelChanged, land })" in weave
    assert "applyCanonicalPattern(snapshot.pattern_json);" in weave
    assert (
        "uploadMesh();"
        in weave.split("function applyWeaveSettings", 1)[1].split(
            "function restoreWeaveSettings", 1
        )[0]
    )
    assert "entries = entries.slice(0, index + 1);" in MODULE.read_text(encoding="utf-8")
    assert "nativeEditingTarget(event.target)" in app
    assert 'event.key.toLowerCase() !== "z"' in app
    assert "drawHistory?.seed(drawHistoryEntry())" in app
    assert "weaveHistory?.seed(weaveHistoryEntry(weaveSettingsSnapshot()))" in weave
    assert "if (!drawHistoryGestureActive)" in app
    assert "if (!weaveHistoryGestureActive)" in weave


def test_browser_reload_restores_one_tab_with_undo_and_protects_large_drawings() -> None:
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'addEventListener("beforeunload", preserveDrawingOnReload)' in app
    assert "const back = resumeReloadedDrawing();" in app
    assert "seedDrawHistory(back);" in app
    reload_code = app[app.index("const DRAW_RELOAD_KEY") : app.index("// A pass recorded while")]
    keys = app[app.index("const DRAW_SETTINGS_SCHEMA") : app.index("function drawSettingsSnapshot")]
    validation = app[
        app.index("function sameKeys") : app.index("function saveDrawSettingsSnapshot")
    ]
    entry = app[
        app.index("function drawHistoryEntry") : app.index("function applyDrawHistorySnapshot")
    ]
    result = _run_node(
        f"""
        const assert = require("node:assert/strict");
        const ui = require({json.dumps(str(MODULE))});
        {keys}
        {validation}
        {entry}
        {reload_code}
        """
        + """
        const MAX_PASSES = 100;
        const job = Object.fromEntries(DRAW_JOB_KEYS.map(key=>[key,0]));
        const page = svg => ({name:"same.svg",svg,size_mm:240,size_pinned:true,nudge_x:8,
          nudge_y:2,rotation_deg:90,reference:null,copies:3});
        let snapshot = {schema:DRAW_SETTINGS_SCHEMA,passes:[page("one"),page("two")],job};
        const state = {files:[{historyId:9},{historyId:4}],
          selectedFile:1, drawSettingsRestored:true};
        let nextPassHistoryId = 1, editor = {index:1,tool:"move",reviewing:false};
        let navigation = "reload", warned = 0, quota = "ok";
        const event = {preventDefault(){warned++}};
        const storage = new Map();
        globalThis.window = {
          sessionStorage: {
            setItem(k,v){
              if (quota==="none" || (quota==="drawing" && JSON.parse(v).back)) throw Error();
              storage.set(k,v);
            },
            getItem:k=>storage.get(k),removeItem:k=>storage.delete(k),
          },
          performance:{getEntriesByType:()=>[{type:navigation}]},
          claylineDraw:{editorState:()=>editor, resumeEditor:e=>{editor=e;}},
        };
        const drawSettingsSnapshot = () => snapshot;
        const applyDrawSettings = (s,ids) => {
          snapshot=s;
          state.files=ids.map(historyId=>({historyId}));
        };
        const selectFile = i => {state.selectedFile=i;};
        const drawStateWriter = ui.createSettledWriter({capture:drawSettingsSnapshot});
        let drawHistory = ui.createHistory();
        seedDrawHistory();
        snapshot = {...snapshot,passes:[page("one"),page("edited")]};
        drawHistory.push(drawHistoryEntry());
        preserveDrawingOnReload(event);
        state.files=[]; state.selectedFile=null; snapshot=null; editor=null;
        drawHistory=ui.createHistory();
        seedDrawHistory(resumeReloadedDrawing());
        assert.equal(storage.size,0);
        assert.deepEqual(snapshot.passes,[page("one"),page("edited")]);
        assert.equal(editor.tool,"move");
        assert.equal(state.selectedFile,1);
        assert.equal(nextPassHistoryId,10);
        assert.deepEqual(drawHistory.undo().passes,[page("one"),page("two")]);
        assert.deepEqual(drawHistory.redo().historyIds,[9,4]);
        // Storage pressure can drop older steps, never the current drawing.
        quota="drawing";
        preserveDrawingOnReload(event);
        state.files=[]; snapshot=null;
        assert.deepEqual(resumeReloadedDrawing(),[]);
        assert.equal(snapshot.passes[1].svg,"edited");
        assert.equal(warned,0);
        quota="none";
        preserveDrawingOnReload(event);
        assert.equal(event.returnValue,true);
        assert.equal(warned,1);
        // A new navigation or a genuine relaunch must start clean.
        quota="ok"; navigation="navigate";
        preserveDrawingOnReload(event);
        state.files=[]; snapshot=null;
        resumeReloadedDrawing();
        assert.equal(storage.size,0);
        assert.equal(snapshot,null);
        console.log(JSON.stringify({warned}));
        """
    )
    assert result == {"warned": 1}


def test_startup_preserves_display_preference_without_restoring_job_settings() -> None:
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    startup = (
        "function restoreDrawSettings()"
        + app.split("function restoreDrawSettings()", 1)[1].split("function syncHistoryButtons", 1)[
            0
        ]
    )
    result = _run_node(
        f"""
        const assert = require("node:assert/strict");
        const ui = require({json.dumps(str(MODULE))});
        const values = new Map();
        const storage = {{
          getItem: key => values.get(key) ?? null,
          setItem: (key, value) => values.set(key, value),
          removeItem: key => values.delete(key),
        }};
        globalThis.window = {{ClaylineStudioState: ui, claylineSettingsStorage: storage}};
        const state = {{}};
        {startup}
        const results = [];
        for (const visible of [false, true]) {{
          const display = {{schema: "clayline.weave-display.v1", show_span_warnings: visible}};
          ui.saveMode(storage, "weave_display", display);
          for (let launch = 0; launch < 2; launch += 1) {{
            // Opening a project writes its job next to the display preference.
            ui.saveMode(storage, "weave", {{schema: "weave.v3", pattern_json: "saved job"}});
            ui.saveMode(storage, "draw", {{schema: "draw.v2", passes: ["saved drawing"]}});
            ui.saveMode(storage, "unexpected_job", {{stale: true}});
            assert.equal(restoreDrawSettings(), false);
            assert.equal(state.drawSettingsRestored, true);
            assert.deepEqual(ui.loadMode(storage, "weave_display"), display);
            assert.equal(ui.loadMode(storage, "weave"), null);
            assert.equal(ui.loadMode(storage, "draw"), null);
            assert.deepEqual(Object.keys(JSON.parse(storage.getItem(ui.STORAGE_KEY)).modes),
              ["weave_display"]);
          }}
          results.push(ui.loadMode(storage, "weave_display").show_span_warnings);
        }}
        ui.saveMode(storage, "weave_display", {{schema: "clayline.weave-display.v1",
          show_span_warnings: "false"}});
        restoreDrawSettings();
        assert.equal(ui.loadMode(storage, "weave_display"), null);
        console.log(JSON.stringify({{preserved: results, invalidRemoved: true}}));
        """
    )
    assert result == {"preserved": [False, True], "invalidRemoved": True}
