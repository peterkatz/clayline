"""Grooved hexagons and fish scales, and one-line pieces of every shape, in the 3D tab.

Requested 2026-12-07: the 3D view drew a hexagon's or fish scale's cleat or
ledge on each piece's box, and a one-line piece of any outline but a
rectangle as a solid from the wall out to its face.  Now each grooved piece
carries its own back in the 3D route's answer and is drawn as its outline
with its own groove where its print file lays it; and a one-line piece of
any outline is one coil thick behind its face, as a rectangle's is.

Every wall here is asked of the 3D route as the page asks for it, and
tess-view3d.js draws it under node without a page, as
tests/test_tess_view3d_shapes.py does.  The groove is checked against each
piece's own print file: how near the wall the clay comes at each height up
the piece, read straight down through the drawing, against the print file's
coil round its back, half a coil each side of its middle.  Walls of
rectangles, bricks and shapes on a flat back are drawn point for point as
before (da85f09), and so are the rails.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shapely
from test_tessellations_api import woven
from test_tessellations_page import _THREE_D, _run
from weave_page_rig import STATIC

from clayline import relief_tiles as rt
from clayline import shaped_hangers as sh
from clayline.webui import tessellations_work as tw

# The drawing as it was before grooved shapes and shaped one-line pieces were
# drawn as themselves: the merged Tessellations branch, 2026-12-07.
BEFORE = "da85f09"

_GRID = r"""
const fs = require("node:fs");
const vm = require("node:vm");
globalThis.window = globalThis;

function load(path, name) {
  vm.runInThisContext(fs.readFileSync(path, "utf8"), { filename: name });
  return window.claylineTessView3d;
}

// The page's grid from an answer of the 3D route, decoded as the page does.
function gridOf(sent, tiles = sent.tiles) {
  const raw = Buffer.from(sent.heights, "base64");
  const heights = new Float32Array(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.length));
  return {
    columns: sent.columns, rows: sent.rows, width_mm: sent.width_mm, height_mm: sent.height_mm,
    depth_mm: sent.depth_mm, heights, joint: Uint8Array.from(Buffer.from(sent.joint, "base64")),
    tiles, design: sent.design, back: sent.back, coil_mm: sent.coil_mm, rail: sent.rail,
  };
}
"""

_DRAW = (
    _GRID
    + r"""
const view = load(process.argv[1], "tess-view3d.js");
const answers = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const probes = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));

// Closed (every edge run once each way), its volume, how many triangles are
// flat, and how many face triangles face away from the front.
function weigh({ positions, corners, smooth }) {
  const at = (index) => [positions[index * 3], positions[index * 3 + 1], positions[index * 3 + 2]];
  const key = (index) => at(index).join(",");
  const edges = new Map();
  let volume = 0;
  let faceArea = 0;
  let flat = 0;
  let backward = 0;
  // The least height of the smooth points (the face, and a one-line piece's
  // back), and of every point.
  let lowest = Infinity;
  let least = Infinity;
  for (let k = 2; k < positions.length; k += 3) least = Math.min(least, positions[k]);
  for (let k = 0; k < corners.length; k += 3) {
    const [a, b, c] = [corners[k], corners[k + 1], corners[k + 2]];
    const [p, q, r] = [at(a), at(b), at(c)];
    const u = [q[0] - p[0], q[1] - p[1], q[2] - p[2]];
    const v = [r[0] - p[0], r[1] - p[1], r[2] - p[2]];
    const n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
    if (Math.hypot(...n) < 1e-9) flat += 1;
    if (k < smooth && n[2] <= 0) backward += 1;
    if (k < smooth) faceArea += n[2] / 2;
    if (k < smooth) lowest = Math.min(lowest, p[2], q[2], r[2]);
    volume += (p[0] * (q[1] * r[2] - q[2] * r[1]) - p[1] * (q[0] * r[2] - q[2] * r[0])
      + p[2] * (q[0] * r[1] - q[1] * r[0])) / 6;
    for (const [from, to] of [[a, b], [b, c], [c, a]]) {
      const edge = key(from) + ">" + key(to);
      edges.set(edge, (edges.get(edge) || 0) + 1);
    }
  }
  let open = 0;
  for (const [edge, count] of edges) {
    const [from, to] = edge.split(">");
    if (count !== 1 || edges.get(to + ">" + from) !== 1) open += 1;
  }
  return {
    triangles: corners.length / 3, smooth, points: positions.length / 3, open, flat, volume,
    backward, lowest, least, faceArea,
  };
}

// Where a line straight out from the wall at (x, y) passes through the
// drawing: the heights it meets, nearest the wall first.
function through({ positions, corners }, x, y) {
  const met = [];
  for (let k = 0; k < corners.length; k += 3) {
    const [a, b, c] = [corners[k] * 3, corners[k + 1] * 3, corners[k + 2] * 3];
    const [ax, ay, az] = [positions[a], positions[a + 1], positions[a + 2]];
    const [bx, by, bz] = [positions[b], positions[b + 1], positions[b + 2]];
    const [cx, cy, cz] = [positions[c], positions[c + 1], positions[c + 2]];
    if (x < Math.min(ax, bx, cx) || x > Math.max(ax, bx, cx)) continue;
    if (y < Math.min(ay, by, cy) || y > Math.max(ay, by, cy)) continue;
    const whole = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax);
    if (Math.abs(whole) < 1e-12) continue;
    const s = ((x - ax) * (cy - ay) - (y - ay) * (cx - ax)) / whole;
    const t = ((bx - ax) * (y - ay) - (by - ay) * (x - ax)) / whole;
    if (s < -1e-9 || t < -1e-9 || s + t > 1 + 1e-9) continue;
    met.push(az + s * (bz - az) + t * (cz - az));
  }
  // A line through an edge or a corner meets the triangles there once.
  met.sort((p, q) => p - q);
  return met.filter((z, k) => k === 0 || z - met[k - 1] > 1e-6);
}

const seen = {};
for (const [name, sent] of Object.entries(answers)) {
  const grid = gridOf(sent);
  const whole = view.wallSolids(grid);
  const asked = probes[name] || {};
  seen[name] = {
    clay: weigh(whole.clay),
    samples: grid.columns * grid.rows,
    tiles: sent.tiles.map((tile, at) => {
      const solid = view.wallSolids({ ...grid, tiles: [tile], rail: null }).clay;
      const spots = asked[at] || [];
      return {
        ...weigh(solid),
        // Through the piece drawn alone, and through the whole wall where
        // asked (every few places: the whole wall is many triangles).
        alone: spots.map(([x, y]) => through(solid, x, y)),
        inWall: spots.map(([x, y, wall]) => (wall ? through(whole.clay, x, y) : null)),
      };
    }),
  };
}
process.stdout.write(JSON.stringify(seen));
"""
)

# The drawing before and now: whether each answer is drawn with the same
# points and triangles, clay and wood.
_SAME = (
    _GRID
    + r"""
const before = load(process.argv[1], "before.js");
const now = load(process.argv[2], "tess-view3d.js");
const answers = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
const same = (one, other) => (
  one.smooth === other.smooth
  && one.positions.length === other.positions.length
  && one.positions.every((value, at) => Object.is(value, other.positions[at]))
  && one.corners.length === other.corners.length
  && one.corners.every((value, at) => value === other.corners[at])
);
const seen = {};
for (const [name, sent] of Object.entries(answers)) {
  const old = before.wallSolids(gridOf(sent));
  const fresh = now.wallSolids(gridOf(sent));
  seen[name] = {
    clay: same(old.clay, fresh.clay),
    wood: same(old.wood, fresh.wood),
    points: fresh.clay.positions.length / 3,
    woodPoints: fresh.wood.positions.length / 3,
  };
}
process.stdout.write(JSON.stringify(seen));
"""
)


# How far the wood and the clay share each line straight out from the wall,
# through the whole wall as drawn: at each place asked, the length both hold.
_SHARED = (
    _GRID
    + r"""
const view = load(process.argv[1], "tess-view3d.js");
const answers = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const probes = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));

// Where a solid holds the line out from the wall at (x, y): [in, out] pairs.
function spans({ positions, corners }, x, y) {
  const met = [];
  for (let k = 0; k < corners.length; k += 3) {
    const [a, b, c] = [corners[k] * 3, corners[k + 1] * 3, corners[k + 2] * 3];
    const [ax, ay, az] = [positions[a], positions[a + 1], positions[a + 2]];
    const [bx, by, bz] = [positions[b], positions[b + 1], positions[b + 2]];
    const [cx, cy, cz] = [positions[c], positions[c + 1], positions[c + 2]];
    if (x < Math.min(ax, bx, cx) || x > Math.max(ax, bx, cx)) continue;
    if (y < Math.min(ay, by, cy) || y > Math.max(ay, by, cy)) continue;
    const whole = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax);
    if (Math.abs(whole) < 1e-12) continue;
    const s = ((x - ax) * (cy - ay) - (y - ay) * (cx - ax)) / whole;
    const t = ((bx - ax) * (y - ay) - (by - ay) * (x - ax)) / whole;
    if (s < -1e-9 || t < -1e-9 || s + t > 1 + 1e-9) continue;
    met.push(az + s * (bz - az) + t * (cz - az));
  }
  met.sort((p, q) => p - q);
  const kept = met.filter((z, k) => k === 0 || z - met[k - 1] > 1e-6);
  if (kept.length % 2) throw new Error(`a line through (${x}, ${y}) leaves a solid open`);
  const pairs = [];
  for (let k = 0; k + 1 < kept.length; k += 2) pairs.push([kept[k], kept[k + 1]]);
  return pairs;
}

const seen = {};
for (const [name, sent] of Object.entries(answers)) {
  const { clay, wood } = view.wallSolids(gridOf(sent));
  seen[name] = (probes[name] || []).map(([x, y]) => {
    let both = 0;
    const woodSpans = spans(wood, x, y);
    for (const [c0, c1] of spans(clay, x, y)) {
      for (const [w0, w1] of woodSpans) both += Math.max(0, Math.min(c1, w1) - Math.max(c0, w0));
    }
    return [both, woodSpans.length];
  });
}
process.stdout.write(JSON.stringify(seen));
"""
)


def _node(script: str, *args: str, timeout: int = 600) -> Any:
    done = subprocess.run(
        ["node", "-e", script, *args], capture_output=True, text=True, check=True, timeout=timeout
    )
    return json.loads(done.stdout)


def _area(points: list[list[float]]) -> float:
    """The signed area of an outline, more than 0 counter-clockwise."""

    twice = 0.0
    for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1], strict=True):
        twice += x0 * y1 - x1 * y0
    return twice / 2.0


# ---------------------------------------------------------------------------
# The walls, asked of the 3D route.

# Hexagons and fish scales hung on a rail, big enough that each wall has whole
# pieces and part pieces along every edge (tests/test_tessellations_shaped_hangers.py).
_HUNG_SIZES = {"hexagon": (2, 3, 300.0), "fish_scale": (2, 3, 390.0)}


def _hung(shape: str, design: str, edge: str, **more: Any) -> dict[str, Any]:
    columns, rows, height = _HUNG_SIZES[shape]
    height = more.pop("height", height)
    job = {
        "wall_width_mm": 300,
        "columns": columns,
        "rows": rows,
        "design": design,
        "shape": shape,
        "stand_on": edge,
        **more,
    }
    return {"blank": {"height_mm": height}, "job": job}


def _flat_part_rail() -> float:
    """A rail that leaves the fish scales' bottom row too short for a cleat
    and every row above it hung (as tests/test_tessellations_shaped_hangers.py
    finds it)."""

    columns, rows, height = _HUNG_SIZES["fish_scale"]
    plan = rt.plan_wall(
        rt.blank_relief(height / 300.0),
        rt.TileJob(
            wall_width_mm=300.0, columns=columns, rows=rows, shape="fish_scale", stand_on="left"
        ),
    )
    bands = {tile.name: np.subtract(*sh.band(tile)[::-1]) for tile in plan.tiles}
    bottom = max(bands["r01c01"], bands["r01c02"])
    whole = bands["r02c02"]
    hook = rt._hook(rt.TileJob(wall_width_mm=300.0, columns=2, rows=3, design="cleat"), 1.0)
    return float(38.0 + (bottom + whole) / 2.0 - hook.need)


_HUNG: dict[str, dict[str, Any]] = {
    f"{shape} {design} {edge}": _hung(shape, design, edge)
    for shape in ("hexagon", "fish_scale")
    for design in ("cleat", "ledge")
    for edge in ("left", "right")
}
# Shrunk in the kiln: the print file is larger than the wall as it hangs.
_HUNG["hexagon cleat left, shrinking"] = _hung("hexagon", "cleat", "left", shrinkage_percent=12.0)
# With a Weave across the face.
_HUNG["fish_scale ledge right, woven"] = {
    **_hung("fish_scale", "ledge", "right"),
    "pattern": woven(2.0),
}


def _hung_walls() -> dict[str, dict[str, Any]]:
    walls = dict(_HUNG)
    walls["fish_scale cleat left, bottom row flat"] = _hung(
        "fish_scale", "cleat", "left", rail_height_mm=_flat_part_rail()
    )
    return walls


# One-line walls of every shape, with a Weave so a face that rises and falls
# shows whether the back follows it one coil behind.
_LINE_SHAPES: dict[str, dict[str, Any]] = {
    "leaning bricks": {"shape": "brick", "brick_kind": "leaning", "stand_on": "bottom"},
    "triangles": {"shape": "triangle"},
    "hexagons": {"shape": "hexagon", "stand_on": "left"},
    "tall diamonds": {"shape": "diamond", "stand_on": "bottom"},
    "wide diamonds": {"shape": "diamond", "diamond_kind": "wide", "stand_on": "left"},
    "fish scales": {"shape": "fish_scale", "stand_on": "left"},
}


def _line(shape: str, *, brackets: bool = True, pattern: bool = True) -> dict[str, Any]:
    job = {
        "wall_width_mm": 300,
        "columns": 3,
        "rows": 3,
        "design": "line",
        "brackets": brackets,
        **_LINE_SHAPES[shape],
    }
    asked: dict[str, Any] = {"blank": {"height_mm": 180}, "job": job}
    if pattern:
        asked["pattern"] = woven(2.0)
    return asked


_LINES: dict[str, dict[str, Any]] = {name: _line(name) for name in _LINE_SHAPES}
_LINES["hexagons, no brackets"] = _line("hexagons", brackets=False)
_LINES["fish scales, plain"] = _line("fish scales", pattern=False)


def _asked(studio: tw.Tessellations, asks: dict[str, dict[str, Any]]) -> dict[str, Any]:
    answers = {}
    for name, body in asks.items():
        answer = studio.surface(body)
        assert answer["ok"] is True, (name, answer["problems"])
        answers[name] = answer
    return answers


@pytest.mark.parametrize("design", ["cleat", "ledge"])
def test_oval_trims_the_groove_and_face_at_the_same_edge(tmp_path: Path, design: str) -> None:
    """Four cuts run through the groove of this 18-tile wall, at both ends of both rows."""
    body = {
        "blank": {"height_mm": 300},
        "job": {
            "wall_width_mm": 600,
            "columns": 6,
            "rows": 3,
            "shrinkage_percent": 0,
            "outline": "oval",
            "design": design,
        },
    }
    answers = _asked(tw.Tessellations(), {"oval": body})
    tiles = answers["oval"]["tiles"]
    assert len(tiles) == 18
    probes = {}
    for at in (1, 4, 13, 16):
        tile = tiles[at]
        # The outside corner of the old full box, then a point well in
        # the groove and one on the lip, on the long side of the piece.
        x = tile["x_mm"]
        left = at in (1, 13)
        y = 14 if at < 6 else 286
        inside = x + (85 if left else 12)
        probes[at] = [
            [x + (5 if left else 92), y, True],
            [inside, 55 if at < 6 else 246, True],
            [inside, 92 if at < 6 else 210, True],
        ]
    (tmp_path / "answers.json").write_text(json.dumps(answers))
    (tmp_path / "probes.json").write_text(json.dumps({"oval": probes}))
    drawn = _node(
        _DRAW,
        str(STATIC / "tess-view3d.js"),
        str(tmp_path / "answers.json"),
        str(tmp_path / "probes.json"),
    )["oval"]
    for at, (tile, solid) in enumerate(zip(tiles, drawn["tiles"], strict=True)):
        assert solid["open"] == solid["flat"] == solid["backward"] == 0, tile["name"]
        assert solid["faceArea"] == pytest.approx(abs(_area(tile["outline_mm"])), abs=0.01)
        if at in probes:
            outside, groove, lip = solid["inWall"]
            assert outside == []
            assert groove[0] == pytest.approx(max(z for _, z in tile["back_mm"]))
            assert lip[0] == 0


@pytest.mark.parametrize(("shape", "rows"), [("fish_scale", 6), ("fish_scale", 7), ("hexagon", 5)])
def test_oval_edge_grooves_leave_the_rail_clear(tmp_path: Path, shape: str, rows: int) -> None:
    """Look through each cut end, including the hook that stops before the wood."""
    body = {
        "blank": {"height_mm": 609.6},
        "job": {
            "wall_width_mm": 914.4,
            "columns": 6,
            "rows": rows,
            "shape": shape,
            "coil_mm": 4.125,
            "layer_mm": 1.2375,
            "outline": "oval",
            "design": "cleat",
        },
    }
    answers = _asked(tw.Tessellations(), {"oval": body})
    answer = answers["oval"]
    pieces = answer["rail"]["pieces"]
    assert len(pieces) == rows
    assert pieces[rows // 2]["width_mm"] > 885
    assert all(2 * r["left_mm"] + r["width_mm"] == pytest.approx(914.4, abs=3) for r in pieces)
    probes = {}
    for at, tile in enumerate(answer["tiles"]):
        if "back_sections_mm" not in tile:
            continue
        rail = pieces[tile["row"]]
        left = max(rail["left_mm"], tile["x_mm"])
        right = min(rail["left_mm"] + rail["width_mm"], tile["x_mm"] + tile["w_mm"])
        probes[at] = [
            [x, rail["top_mm"] - below]
            for x in np.linspace(left + 0.25, right - 0.25, 5)
            for below in (4, 15, 29, 37.9)
        ]
    assert len(probes) >= 10
    (tmp_path / "answers.json").write_text(json.dumps(answers))
    (tmp_path / "probes.json").write_text(json.dumps({"oval": probes}))
    drawn = _node(
        _DRAW,
        str(STATIC / "tess-view3d.js"),
        str(tmp_path / "answers.json"),
        str(tmp_path / "probes.json"),
    )["oval"]
    for tile, solid in zip(answer["tiles"], drawn["tiles"], strict=True):
        assert solid["open"] == solid["flat"] == solid["backward"] == 0, tile["name"]
        assert solid["faceArea"] == pytest.approx(abs(_area(tile["outline_mm"])), abs=0.01)
        for hits in solid["alone"]:
            assert len(hits) >= 2 and hits[-2] >= 19 - 1e-4, (tile["name"], hits)


# ---------------------------------------------------------------------------
# Each grooved piece's print file.


def _print_back(
    plan: rt.WallPlan, tile: rt.Tile
) -> tuple[float, shapely.Geometry, float, float, bool]:
    """A level half way along a piece's print file: where it is across the wall,
    the coil round its back there as a shape (up the wall, out from it), and
    where the coil's middle starts and ends up the wall, all printed; and
    whether the print file was made.

    A piece whose band is only a little longer than its hanger needs has its
    print file refused today (the groove's lip is thinner than the layer's
    end allows, clayline.shaped_hangers.level_backs).  Its groove is then
    read where level_backs would lay it, on the piece's middle upright cut.
    """

    groove = sh.groove_on_wall(plan.job, tile, plan.grow)
    left, bottom, width, height = tile.box
    half = plan.job.coil_mm / 2.0
    try:
        mesh = rt.build_tile(plan, tile.row, tile.column)
    except ValueError:
        assert groove is not None
        x = left + width / 2.0
        cut = shapely.Polygon(tile.outline).intersection(
            shapely.LineString([(x, bottom - 1.0), (x, bottom + height + 1.0)])
        )
        ends = np.asarray(shapely.get_coordinates(cut))[:, 1]
        line = np.vstack(((ends.min() + half, half), groove, (ends.max() - half, half)))
        coil = shapely.LineString(line).buffer(half, quad_segs=32)
        return x, coil, float(line[0, 0]), float(line[-1, 0]), False
    levels = np.unique(mesh.vertices[:, 2])
    ring = mesh.vertices.reshape(len(levels), -1, 3)
    count = 2 if groove is None else len(groove) + 2
    level = len(levels) // 2
    back = ring[level, :count, :2]
    rise = levels[level]
    if tile.edge == "left":
        x = left + rise
        up = back[:, 0] + bottom
    else:
        x = left + width - rise
        up = bottom + height - back[:, 0]
    line = shapely.LineString(np.column_stack((up, back[:, 1])))
    coil = line.buffer(half, quad_segs=32)
    return float(x), coil, float(up.min()), float(up.max()), True


def _nearest_clay(coil: shapely.Geometry, up: float) -> float:
    """How near the wall the print file's back coil comes at a height up the wall."""

    cut = coil.intersection(shapely.LineString([(up, -1.0), (up, 1000.0)]))
    return float(np.asarray(shapely.get_coordinates(cut))[:, 1].min())


def _groove_spots(plan: rt.WallPlan) -> tuple[dict[int, list[list[float]]], dict[int, Any]]:
    """For each piece, places up it to look through the drawing, fired, and what
    its print file says the nearest clay to the wall is at each, fired."""

    half = plan.job.coil_mm / 2.0
    spots: dict[int, list[list[float]]] = {}
    wanted: dict[int, Any] = {}
    for at, tile in enumerate(plan.tiles):
        x, coil, low, high, made = _print_back(plan, tile)
        ups, nearest = [], []
        for up in np.linspace(low + half, high - half, 101):
            here = _nearest_clay(coil, up)
            # A height on an upright wall of the groove reads either side of it.
            if abs(_nearest_clay(coil, up - 0.02) - _nearest_clay(coil, up + 0.02)) > 0.05:
                continue
            ups.append(up)
            nearest.append(here)
        spots[at] = [[plan.fired(x), plan.fired(up), k % 4 == 0] for k, up in enumerate(ups)]
        wanted[at] = {
            "nearest": [out / plan.grow for out in nearest],
            "grooved": sh.groove_on_wall(plan.job, tile, plan.grow) is not None,
            "made": made,
        }
    return spots, wanted


@pytest.fixture(scope="module")
def hung(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    studio = tw.Tessellations()
    asks = _hung_walls()
    answers = _asked(studio, asks)
    probes, wanted, plans = {}, {}, {}
    for name, body in asks.items():
        plan, _pattern = studio._wall(body)
        plans[name] = plan
        probes[name], wanted[name] = _groove_spots(plan)
    folder: Path = tmp_path_factory.mktemp("hung3d")
    (folder / "answers.json").write_text(json.dumps(answers))
    (folder / "probes.json").write_text(json.dumps(probes))
    seen = _node(
        _DRAW,
        str(STATIC / "tess-view3d.js"),
        str(folder / "answers.json"),
        str(folder / "probes.json"),
    )
    return {"answers": answers, "seen": seen, "wanted": wanted, "plans": plans, "folder": folder}


@pytest.fixture(scope="module")
def lines(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    studio = tw.Tessellations()
    answers = _asked(studio, _LINES)
    probes: dict[str, dict[int, list[list[float]]]] = {}
    for name, answer in answers.items():
        probes[name] = {}
        for at, tile in enumerate(answer["tiles"]):
            outline = shapely.Polygon(tile["outline_mm"])
            inner = outline.buffer(-2.0)
            xs = np.linspace(tile["x_mm"], tile["x_mm"] + tile["w_mm"], 9)[1:-1]
            ys = np.linspace(tile["y_mm"], tile["y_mm"] + tile["h_mm"], 9)[1:-1]
            probes[name][at] = [
                [float(x), float(y)] for x in xs for y in ys if inner.contains(shapely.Point(x, y))
            ]
    folder: Path = tmp_path_factory.mktemp("lines3d")
    (folder / "answers.json").write_text(json.dumps(answers))
    (folder / "probes.json").write_text(json.dumps(probes))
    seen = _node(
        _DRAW,
        str(STATIC / "tess-view3d.js"),
        str(folder / "answers.json"),
        str(folder / "probes.json"),
    )
    return {"answers": answers, "seen": seen}


@pytest.fixture(scope="module")
def before(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("before3d")
    try:
        root = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=STATIC,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        shown = subprocess.run(
            ["git", "show", f"{BEFORE}:src/clayline/webui/static/tess-view3d.js"],
            cwd=root,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip(f"the drawing as committed at {BEFORE} is not in this copy")
    path = folder / "before.js"
    path.write_text(shown)
    return path


# ---------------------------------------------------------------------------
# Grooved hexagons and fish scales.


def _groove_area(back: list[list[float]]) -> float:
    """The room the groove takes out of a piece's back, across it: the back's
    outline from where it leaves the wall to where it meets it again, closed
    along the wall."""

    outs = [out for _up, out in back]
    first = next(k for k, out in enumerate(outs) if out > 1e-9) - 1
    last = len(outs) - next(k for k, out in enumerate(reversed(outs)) if out > 1e-9)
    groove = back[first : last + 1]
    # Up the wall as x and out as y, the clay lies to the left going up: the
    # groove is the room to the right, so its outline runs clockwise.
    return -_area([[up, out] for up, out in groove])


def test_hung_walls_carry_each_pieces_own_back(hung: dict[str, Any]) -> None:
    for name, answer in hung["answers"].items():
        plan = hung["plans"][name]
        assert answer["design"] == plan.job.design and plan.job.design in ("cleat", "ledge")
        tiles = answer["tiles"]
        assert any(tile["part"] for tile in tiles) and any(not tile["part"] for tile in tiles)
        assert {tile["edge"] for tile in tiles} == {plan.job.stand_on}
        for tile, planned in zip(tiles, plan.tiles, strict=True):
            back = tile["back_mm"]
            # From the piece's bottom edge to its top, flat on the wall at both.
            assert back[0] == pytest.approx([tile["y_mm"], 0.0], abs=1e-6), (name, tile["name"])
            assert back[-1] == pytest.approx([tile["y_mm"] + tile["h_mm"], 0.0], abs=1e-6)
            grooved = sh.groove_on_wall(plan.job, planned, plan.grow) is not None
            assert (max(out for _up, out in back) > 0.0) is grooved, (name, tile["name"])


@pytest.mark.parametrize("name", [*_HUNG, "fish_scale cleat left, bottom row flat"])
def test_every_hung_piece_is_its_outline_with_its_own_groove(
    hung: dict[str, Any], name: str
) -> None:
    answer, seen, wanted = hung["answers"][name], hung["seen"][name], hung["wanted"][name]
    plan = hung["plans"][name]
    job = plan.job
    depth = answer["depth_mm"]
    # The groove is the rail's thickness and the room round it deep, as the
    # wood is cut: a rail is never fired.
    groove_depth = job.rail_thickness_mm + job.rail_clearance_mm
    woven_face = "pattern" in _hung_walls()[name]
    grooved_pieces = 0
    for at, (tile, solid) in enumerate(zip(answer["tiles"], seen["tiles"], strict=True)):
        label = (name, tile["name"])
        # Closed, every face facing out of the clay, none drawn flat.
        assert solid["open"] == 0 and solid["flat"] == 0 and solid["backward"] == 0, label
        assert solid["volume"] > 0.0, label
        # Its own outline, less the groove carried across it: not its box.
        removed = _groove_area(tile["back_mm"]) * tile["w_mm"] if wanted[at]["grooved"] else 0.0
        if not woven_face:
            expected = _area(tile["outline_mm"]) * depth - removed
            assert solid["volume"] == pytest.approx(expected, rel=1e-4), label
        # How near the wall the clay comes at each height up the piece: as
        # its print file's coil round the back says, drawn alone and in the
        # whole wall alike.
        nearest = wanted[at]["nearest"]
        assert len(nearest) > 50, label
        near = [hits[0] for hits in solid["alone"]]
        assert near == pytest.approx(nearest, abs=0.03), label
        pairs = zip(solid["inWall"], nearest, strict=True)
        in_wall = [(hits[0], want) for hits, want in pairs if hits is not None]
        assert len(in_wall) > 10, label
        hit_in_wall = [hit for hit, _want in in_wall]
        assert hit_in_wall == pytest.approx([want for _hit, want in in_wall], abs=0.03), label
        if wanted[at]["grooved"]:
            grooved_pieces += 1
            # The groove itself is there, at its full depth.
            assert max(nearest) == pytest.approx(groove_depth, abs=1e-6), label
            assert max(hits[0] for hits in solid["alone"]) == pytest.approx(groove_depth, abs=0.01)
        else:
            assert max(hits[0] for hits in solid["alone"]) == pytest.approx(0.0, abs=1e-6), label
        # And the face: out at its depth all over, never down into a joint.
        assert min(hits[-1] for hits in solid["alone"]) > 0.5 * depth, label
        assert solid["lowest"] > 0.5 * depth, label
    # Every print file is made, but on the wall whose rail is chosen to leave
    # its bottom row flat: there the rows above have bands only just long
    # enough, whose print files are refused today.
    refused = [at for at, w in wanted.items() if not w["made"]]
    assert not refused or name.endswith("bottom row flat"), name
    assert all(wanted[at]["grooved"] for at in refused), name
    if name.endswith("bottom row flat"):
        tiles = answer["tiles"]
        flat = [tile["name"] for at, tile in enumerate(tiles) if not wanted[at]["grooved"]]
        assert flat == ["r01c01", "r01c02"]
    else:
        assert grooved_pieces == len(answer["tiles"])
    whole = seen["clay"]
    assert whole["open"] == 0 and whole["flat"] == 0
    assert whole["volume"] == pytest.approx(sum(t["volume"] for t in seen["tiles"]), rel=1e-6)
    # The faces carry the grid's samples; the backs and sides add little.
    assert whole["points"] < 2.2 * seen["samples"] + 4000


def test_a_cleat_hook_hangs_over_room_for_the_rail(hung: dict[str, Any]) -> None:
    """Under a cleat's hook the line out from the wall meets the hook, the room
    the rail drops into, and the clay above the groove."""

    seen = hung["seen"]["hexagon cleat left"]
    hooked = [len(hits) for tile in seen["tiles"] for hits in tile["alone"]]
    assert max(hooked) == 4 and min(hooked) == 2


def test_the_rails_are_drawn_as_before(hung: dict[str, Any], before: Path) -> None:
    folder: Path = hung["folder"]
    seen = _node(_SAME, str(before), str(STATIC / "tess-view3d.js"), str(folder / "answers.json"))
    for name, result in seen.items():
        assert result["wood"] is True and result["woodPoints"] > 0, name
        # The clay is new: each piece its own outline with its own groove.
        assert result["clay"] is False, name


def test_a_row_that_hangs_on_no_rail_has_none_drawn(hung: dict[str, Any]) -> None:
    """The plan says the fish scales' flat bottom row needs no rail, so the 3D
    view draws rails for the two rows above it only (requested 2026-12-07)."""

    name = "fish_scale cleat left, bottom row flat"
    plan = hung["plans"][name]
    assert plan.warnings[-1].endswith("Row 1 needs no rail.")
    every_row = rt.wall_facts(plan)["rail"]["top_edges_fired"]
    assert len(every_row) == 3
    assert hung["answers"][name]["rail"]["tops_mm"] == pytest.approx(every_row[1:])
    for other, answer in hung["answers"].items():
        if other != name:
            facts = rt.wall_facts(hung["plans"][other])["rail"]["top_edges_fired"]
            assert answer["rail"]["tops_mm"] == pytest.approx(facts), other


def test_no_rail_is_drawn_inside_the_clay(hung: dict[str, Any]) -> None:
    """Straight out from the wall through every piece, wherever a rail passes
    behind the wall's tiles, the wood and the clay never hold the same place:
    each rail lies in the grooves of its row, and no rail runs through a piece
    made flat."""

    probes: dict[str, list[list[float]]] = {}
    for name, answer in hung["answers"].items():
        rail = answer["rail"]
        tall = max(up for up, _out in rail["section"])
        spots = []
        for tile in answer["tiles"]:
            inner = shapely.Polygon(tile["outline_mm"]).buffer(-1.0)
            xs = np.linspace(tile["x_mm"], tile["x_mm"] + tile["w_mm"], 7)[1:-1]
            for every_top in rt.wall_facts(hung["plans"][name])["rail"]["top_edges_fired"]:
                if every_top is None:
                    # A row made flat all along hangs on no rail.
                    continue
                # Inside the rail's height: at its top edge a ledge's notch
                # rests on it, flat on flat.
                for y in np.linspace(every_top - tall, every_top, 27)[1:-1]:
                    spots += [
                        [float(x), float(y)] for x in xs if inner.contains(shapely.Point(x, y))
                    ]
        probes[name] = spots
    folder: Path = hung["folder"]
    (folder / "rail_probes.json").write_text(json.dumps(probes))
    seen = _node(
        _SHARED,
        str(STATIC / "tess-view3d.js"),
        str(folder / "answers.json"),
        str(folder / "rail_probes.json"),
    )
    for name, results in seen.items():
        assert len(results) > 100, name
        # Some of the places look through a rail, and none finds wood in clay:
        # where a cleat's hook rests on its rail they touch, a speck apart.
        assert any(through_wood for _both, through_wood in results), name
        assert max(both for both, _through_wood in results) < 1e-4, name


# ---------------------------------------------------------------------------
# One-line pieces of every shape.


@pytest.mark.parametrize("name", list(_LINES))
def test_every_one_line_piece_is_one_coil_thick_behind_its_face(
    lines: dict[str, Any], name: str
) -> None:
    answer, seen = lines["answers"][name], lines["seen"][name]
    assert answer["design"] == "line" and answer["back"] is None
    coil = answer["coil_mm"]
    for tile, solid in zip(answer["tiles"], seen["tiles"], strict=True):
        label = (name, tile["name"])
        # Closed and facing out of the clay, none drawn flat: every edge run
        # once each way round one solid, and its volume more than 0.
        assert solid["open"] == 0 and solid["flat"] == 0 and solid["volume"] > 0.0, label
        # Its face and, one coil behind it, its back, both smooth: as many
        # facing the wall as away from it.
        assert solid["backward"] * 2 == solid["smooth"] // 3, label
        # Never behind the wall anywhere: a face drawn down into a joint
        # would take its back a coil behind it.
        assert solid["least"] >= -1e-6, label
        # One coil thick all over its outline: its outline's area times a coil.
        assert solid["volume"] == pytest.approx(_area(tile["outline_mm"]) * coil, rel=1e-4), label
        # Straight out through it anywhere: in at its back, out at its face,
        # one coil apart, and never behind the wall.
        if not tile["part"]:
            assert solid["alone"], label
        for hits in solid["alone"]:
            assert len(hits) == 2 and hits[0] >= -1e-6, label
            assert hits[1] - hits[0] == pytest.approx(coil, abs=1e-4), label
    whole = seen["clay"]
    assert whole["open"] == 0 and whole["flat"] == 0
    assert whole["volume"] == pytest.approx(sum(t["volume"] for t in seen["tiles"]), rel=1e-6)
    assert whole["points"] < 2.6 * seen["samples"] + 4000


def test_a_woven_one_line_piece_is_not_drawn_from_the_wall(lines: dict[str, Any]) -> None:
    """With a Weave the face stands more than a coil out in places, so a piece
    drawn from the wall out would hold more clay than one coil behind it."""

    answer, seen = lines["answers"]["hexagons"], lines["seen"]["hexagons"]
    assert answer["depth_mm"] > answer["coil_mm"]
    backs = [hits[0] for solid in seen["tiles"] for hits in solid["alone"]]
    assert max(backs) > 0.5


# ---------------------------------------------------------------------------
# Everything else, point for point as before.

_AS_BEFORE: dict[str, dict[str, Any]] = {
    "rectangle flat": {"job": {"wall_width_mm": 300, "columns": 2, "rows": 2, "design": "flat"}},
    "rectangle cleat": {
        "job": {
            "wall_width_mm": 160,
            "columns": 2,
            "rows": 2,
            "design": "cleat",
            "stand_on": "right",
        },
        "pattern": woven(2.0),
    },
    "rectangle ledge": {
        "job": {"wall_width_mm": 160, "columns": 2, "rows": 2, "design": "ledge"},
    },
    "rectangle line": {
        "job": {"wall_width_mm": 160, "columns": 2, "rows": 1, "design": "line"},
        "pattern": woven(2.0),
    },
    "level bricks": {
        "job": {
            "wall_width_mm": 300,
            "columns": 2,
            "rows": 2,
            "design": "flat",
            "shape": "brick",
            "brick_kind": "level",
            "stand_on": "bottom",
        },
        "pattern": woven(2.0),
    },
    "level bricks line": {
        "job": {
            "wall_width_mm": 300,
            "columns": 2,
            "rows": 2,
            "design": "line",
            "shape": "brick",
            "brick_kind": "level",
            "stand_on": "bottom",
        },
    },
    "leaning bricks": {
        "job": {
            "wall_width_mm": 300,
            "columns": 3,
            "rows": 3,
            "design": "flat",
            "shape": "brick",
            "brick_kind": "leaning",
            "stand_on": "bottom",
        },
    },
    "hexagons flat": {
        "job": {
            "wall_width_mm": 300,
            "columns": 3,
            "rows": 3,
            "design": "flat",
            "shape": "hexagon",
            "stand_on": "left",
        },
        "pattern": woven(2.0),
    },
    "fish scales flat": {
        "job": {
            "wall_width_mm": 300,
            "columns": 3,
            "rows": 3,
            "design": "flat",
            "shape": "fish_scale",
            "stand_on": "right",
        },
    },
    "triangles flat": {
        "job": {
            "wall_width_mm": 300,
            "columns": 3,
            "rows": 2,
            "design": "flat",
            "shape": "triangle",
        },
    },
    "wide diamonds flat": {
        "job": {
            "wall_width_mm": 300,
            "columns": 3,
            "rows": 3,
            "design": "flat",
            "shape": "diamond",
            "diamond_kind": "wide",
            "stand_on": "right",
        },
    },
    # A cleat asked of hexagons too small for it: made flat, with a warning.
    "hexagons made flat": {
        "blank": {"height_mm": 150},
        "job": {
            "wall_width_mm": 300,
            "columns": 3,
            "rows": 2,
            "design": "cleat",
            "shape": "hexagon",
            "stand_on": "left",
        },
    },
}


def test_every_other_wall_answers_and_draws_exactly_as_before(before: Path, tmp_path: Path) -> None:
    studio = tw.Tessellations()
    answers = _asked(studio, {k: {"blank": {"height_mm": 180}, **v} for k, v in _AS_BEFORE.items()})
    assert answers["hexagons made flat"]["design"] == "flat"
    for name, answer in answers.items():
        # No piece of these walls carries a back of its own.
        assert all("back_mm" not in tile for tile in answer["tiles"]), name
    (tmp_path / "answers.json").write_text(json.dumps(answers))
    seen = _node(_SAME, str(before), str(STATIC / "tess-view3d.js"), str(tmp_path / "answers.json"))
    assert set(seen) == set(answers)
    for name, result in seen.items():
        assert result["clay"] is True and result["wood"] is True, name
        assert result["points"] > 0, name


# ---------------------------------------------------------------------------
# The page hands each piece's own back to the drawing.


def test_the_page_hands_each_pieces_own_back_to_the_3d_view(hung: dict[str, Any]) -> None:
    answer = hung["answers"]["hexagon ledge right"]
    out = _run(
        _THREE_D
        + r"""
  const told = { shown: [] };
  window.claylineTessView3d = {
    open() {
      return {
        show(grid) { told.shown.push(grid.tiles); },
        view() {},
        close() {},
      };
    },
  };
  await smallWall(2, 1);
  answerWith = [HUNG];
  click("#tess3dTab");
  await settle(1000);
  out.tiles = told.shown.at(-1) || null;
""",
        HUNG=answer,
    )
    tiles = out["tiles"]
    assert tiles is not None and len(tiles) == len(answer["tiles"])
    for kept, sent in zip(tiles, answer["tiles"], strict=True):
        assert kept["back_mm"] == sent["back_mm"]
        assert kept["outline_mm"] == sent["outline_mm"]
