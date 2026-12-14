"""W16: the preview payloads carry the exact per-point flow multiplier."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from weave_page_rig import STATIC, run_page

import clayline as cl
from clayline.models import JobSettings
from clayline.webui.weave_payload import drag_trace_payload, resolve_pattern

MESH = Path(__file__).parent / "fixtures" / "mesh"


def _pattern(extrusion: str):
    return resolve_pattern(
        {
            "pattern": {
                "schema": "clayline.weave-pattern",
                "version": 1,
                "name": "sine",
                "seed": None,
                "interpolation": "monotone_cubic_periodic",
                "wave": [
                    {"u": 0.0, "value": 0.0},
                    {"u": 0.25, "value": 1.0},
                    {"u": 0.5, "value": 0.0},
                    {"u": 0.75, "value": -1.0},
                ],
                "extrusion": (
                    [
                        {"u": 0.0, "value": 1.4},
                        {"u": 0.25, "value": 1.1},
                        {"u": 0.5, "value": 1.0},
                        {"u": 0.75, "value": 1.1},
                    ]
                    if extrusion == "ridge"
                    else [{"u": 0.0, "value": 1.0}, {"u": 0.5, "value": 1.0}]
                ),
                "settings": {
                    "amplitude": 2.0,
                    "wavelength": 18.0,
                    "twist": 0.0,
                    "extrusion_phase_offset": 0.0,
                    "z_blend": False,
                    "level_rim": False,
                    "bottom_layers": 1,
                    "seam": "chained",
                    "pinned_seam_angle": 0.0,
                    "overlap_fraction": 0.2,
                },
            }
        }
    )


def _sliced():
    return cl.load_mesh(MESH / "cylinder.obj").slice(layer_height=2.0, sample_spacing=1.0)


def test_drag_trace_rows_carry_flow_as_column_eight() -> None:
    payload = drag_trace_payload(_sliced(), _pattern("ridge"))
    flows = [row[8] for row in payload["moves"]]
    assert all(isinstance(value, float) for value in flows)
    assert min(flows) >= 0.9  # ridge preset floor is 1.0; bottoms are exactly 1.0
    assert max(flows) > 1.3  # the 1.4x crest is visible in the transient view


def test_flat_extrusion_drag_rows_are_uniform_flow() -> None:
    payload = drag_trace_payload(_sliced(), _pattern("flat"))
    flows = {row[8] for row in payload["moves"]}
    assert flows == {1.0}


def test_flat_second_weave_uses_clay_without_losing_the_flow_color_choice() -> None:
    """An automatic first-layer boost alone must not color the entire form."""
    out = run_page(
        f"const model = {json.dumps((MESH / 'cylinder.obj').read_text())};"
        + r"""
  weaveMode.activate();
  const api = weaveMode.surface;
  const status = () => {
    const trace = api.model().trace;
    const samples = trace.moves.filter(m => m[3] === 1).map(m => m[8]);
    return {
      range: api.traceFlowRange(trace),
      delivered: {min: Math.min(...samples), max: Math.max(...samples)},
      hidden: $("#weaveFlowLegend").hidden,
      enabled: $("#weaveFlowColorButton").getAttribute("aria-pressed") === "true",
    };
  };
  await api.flowPreset("ridge-boost");
  api.add();
  api.edit([{index: 0, fields: {wave_on: false}},
            {index: 1, fields: {shape: "sine", wavelength: 18, amplitude: 1.5}}]);
  await settle(1000);
  $("#weaveFileInput").files = [new File([model], "cylinder.obj")];
  $("#weaveFileInput").dispatchEvent(new Event("change", {bubbles: true}));
  await settle(1000);
  click("#weaveSettleButton");
  await settle(1000);
  out.flat = status();
  await api.flowPreset("ridge-boost");
  await settle(1000);
  out.ridge = status();
  api.select(0);
  await settle(1000);
  out.other = status();
  api.select(1);
  await api.flowPreset("flat");
  await settle(1000);
  out.reset = status();
"""
    )
    assert out["reset"] == out["flat"]
    assert out["flat"] == {
        "range": None,
        "delivered": {"min": 1, "max": JobSettings().first_layer_flow_factor},
        "hidden": True,
        "enabled": True,
    }
    ridge = out["ridge"]
    assert out["other"] == ridge
    assert ridge["range"] == ridge["delivered"]
    assert ridge["range"]["max"] > 1.3 and ridge["enabled"] and not ridge["hidden"]


def test_shading_preserves_first_layer_design_and_unboosted_drag_samples() -> None:
    out = run_page(
        r"""
  const range = (transient, first, later) => weaveMode.surface.traceFlowRange({
    meta: {transient},
    moves: [[0,0,0,0,0,0,0,"",2], [1,0,0,1,0,0,0,"",first], [2,0,0,1,0,0,0,"",1.1],
            [3,0,0,1,1,0,0,"",later], [4,0,0,2,1,0,0,"",0.2]],
  });
  out.flat = range(false, 1.1, 1);
  out.firstOnly = range(false, 1.2, 1);
  out.sameNumbersDuringDrag = range(true, 1.1, 1);
  out.flatDrag = range(true, 1.1, 1.1);
"""
    )
    assert out["flat"] is out["flatDrag"] is None
    assert out["firstOnly"] == {"min": 1, "max": 1.2}
    assert out["sameNumbersDuringDrag"] == {"min": 1, "max": 1.1}


def test_vase_rise_keeps_delivered_flow_but_only_shades_a_varying_design() -> None:
    from clayline.webui.app import _weave_trace_payload

    sliced = _sliced()
    traces = {}
    for track in ("flat", "ridge"):
        pattern = _pattern(track)
        settings = replace(pattern.settings, z_blend=True, bottom_layers=3)
        pattern = replace(pattern, settings=settings)
        result = sliced.modulate(pattern, reproducible=True, keep_clay_flowing=True)
        trace = traces[track] = _weave_trace_payload(result)
        assert all(len(row) == 9 for row in trace["moves"])
        ((start, stop, low, high),) = trace["meta"]["vase_rise_flow"]
        assert trace["moves"][start][8] < 0.05
        assert trace["moves"][stop - 1][8] > 0.9
        if track == "flat":
            assert low == high == 1
        else:
            assert high > low
        drag = drag_trace_payload(sliced, pattern, max_points=500, surface_only=True)
        assert drag["meta"]["display_decimated"]
        assert drag["meta"]["vase_rise_flow"]
        traces[f"{track}_drag"] = drag

    out = run_page(
        f"const traces = {json.dumps(traces)};"
        + """
        for (const [name, trace] of Object.entries(traces)) {
          out[name] = weaveMode.surface.traceFlowRange(trace);
        }
        """
    )
    assert out["flat"] is out["flat_drag"] is None
    for name in ("ridge", "ridge_drag"):
        delivered = [row[8] for row in traces[name]["moves"] if row[3] == 1]
        assert out[name] == {"min": min(delivered), "max": max(delivered)}


def test_design_changes_within_a_vase_rise_are_visible_even_in_a_drag() -> None:
    out = run_page(
        (STATIC / "scrubber.js").read_text(encoding="utf-8")
        + """
        const trace = {
          meta: {transient: true, vase_rise_flow: [[0, 2, 1, 1]]},
          moves: [[0,0,0,1,0,0,0,"",0], [1,0,0,1,0,0,0,"",0.75], [2,0,0,1,1,0,0,"",1]],
        };
        out.path = Array.from(window.claylineNormalizeTraceMoves(trace).FLOW);
        const range = weaveMode.surface.traceFlowRange;
        out.flat = range(trace);
        trace.meta.vase_rise_flow = [[0, 2, 1, 1.25]];
        out.riseOnly = range(trace);
        trace.meta.vase_rise_flow = [[0, 2, 1, 1]];
        trace.moves[2][8] = 1.3;
        out.later = range(trace);
        """
    )
    assert out["path"] == [0, 0.75, 1]
    assert out["flat"] is None
    assert out["riseOnly"] == {"min": 0, "max": 1}
    assert out["later"] == {"min": 0, "max": 1.3}


def test_flowing_crossings_match_the_boosted_first_layer_of_a_flat_form() -> None:
    from clayline.emit import EmissionMotion, is_flowing_crossing
    from clayline.webui.app import _weave_trace_payload

    sliced = cl.load_mesh(MESH / "hollow-cylinder.obj").slice(layer_height=2, sample_spacing=1)
    result = sliced.modulate("flat", keep_clay_flowing=True, flow=1.2)
    rows = _weave_trace_payload(result)["moves"]
    events = (e for e in result.emission.prepared.events if isinstance(e, EmissionMotion))
    crossings = [row for row, event in zip(rows, events, strict=True) if is_flowing_crossing(event)]
    assert {row[8] for row in crossings if row[4] == 0} == {JobSettings().first_layer_flow_factor}
    assert {row[8] for row in crossings if row[4] > 0} == {1.0}


def test_settled_trace_rows_carry_the_emission_flow() -> None:
    result = _sliced().modulate(
        _pattern("ridge"), reproducible=True, prime_mm=0.0, end_early_mm=0.0
    )
    from clayline.webui.app import _weave_trace_payload

    payload = _weave_trace_payload(result)
    assert "vase_rise_flow" not in payload["meta"]
    rows = payload["moves"]
    assert all(len(row) == 9 for row in rows)
    clay_flows = [row[8] for row in rows if row[3] == 1]
    assert max(clay_flows) > 1.3
    # First bottom layer carries the structural first-layer boost, never the track.
    bottom_rows = [row for row in rows if row[3] == 1 and row[4] == 0]
    assert bottom_rows, "expected bottom-layer clay rows"


def test_ridge_boost_flow_crests_align_with_wave_crests() -> None:
    """The numeric form of the crest-aligned eyeball gate (phase offset 0)."""

    import numpy as np

    from clayline.wave import extrusion_preset, load_pattern, modulate_ring

    sliced = _sliced()
    ring = sliced.layers[len(sliced.layers) // 2].rings[0]
    shipped = extrusion_preset("ridge-boost", base=load_pattern("sine"))
    shipped = replace(shipped, settings=replace(shipped.settings, amplitude=2.0, wavelength=18.0))
    modulated = modulate_ring(ring, shipped, layer_coordinate=0)
    wave_peak = int(np.argmax(modulated.wave_values))
    flow_peak = int(np.argmax(modulated.extrusion_multiplier))
    count = len(modulated.wave_values)
    cycle = count / modulated.wave_count
    offset = (wave_peak - flow_peak) % cycle
    distance = min(offset, cycle - offset)
    assert distance <= max(2.0, cycle / 8), (wave_peak, flow_peak, cycle)
