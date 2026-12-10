"""Tiles of every outline drawn in the 3D tab as their real shapes (requested 2026-12-07).

Hexagons, blunt diamonds, triangles (trapezoids pointing up and down) and fish
scales, with the pieces of each that a wall's straight edges leave, all on a
flat back. Each wall here is made by hand as the 3D route would send it: a flat
blank, a gap mask from the tiles' outlines, and the flat back a flat-design
wall is sent with (from a real answer: [[0, 0], [2.5, 0], [h - 2.5, 0],
[h, 0]], every point 0 out). tess-view3d.js draws each tile from its outline
under node without a page, as tests/test_tess_view3d_bricks.py does for bricks.

Rectangles and bricks are checked against the drawing as committed before
this change (2b18bae), point for point.

Pieces that dip in from their top or bottom, two hexagons' or two fish
scales' tops joined where an oval cuts them among them, are drawn as their
outlines too (requested 2026-12-10: Clayline 0.25.2 drew them by their boxes,
flat slabs reaching past the wall's outline): cut level across at each dip,
the parts drawn as one closed solid. Every other tile is checked against the
drawing as released in 0.25.2 (aa0165b), point for point.
"""

from __future__ import annotations

import base64
import json
import math
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from weave_page_rig import STATIC

DEPTH = 20.0
# The drawing as it was before tiles of other outlines were drawn as
# themselves: Clayline 0.21.0.
BEFORE = "2b18bae"
# The drawing as it was before pieces that dip were drawn as themselves:
# Clayline 0.25.2.
BEFORE_DIPS = "aa0165b"

_DRAW = r"""
const fs = require("node:fs");
const vm = require("node:vm");
globalThis.window = globalThis;
vm.runInThisContext(fs.readFileSync(process.argv[1], "utf8"), { filename: "tess-view3d.js" });
const view = window.claylineTessView3d;
const answers = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));

function gridOf(sent, tiles) {
  const raw = Buffer.from(sent.heights, "base64");
  const heights = new Float32Array(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.length));
  return {
    columns: sent.columns, rows: sent.rows, width_mm: sent.width_mm, height_mm: sent.height_mm,
    depth_mm: sent.depth_mm, heights, joint: Uint8Array.from(Buffer.from(sent.joint, "base64")),
    tiles, design: sent.design, back: sent.back, coil_mm: sent.coil_mm, rail: sent.rail,
  };
}

// Closed (every edge run once each way), its volume, how many triangles are
// flat, and of the face (the smooth triangles) how many face away from the
// front and the least height of its points.
function weigh({ positions, corners, smooth }) {
  const at = (index) => [positions[index * 3], positions[index * 3 + 1], positions[index * 3 + 2]];
  const key = (index) => at(index).join(",");
  const edges = new Map();
  let volume = 0;
  let flat = 0;
  let backward = 0;
  let lowest = Infinity;
  for (let k = 0; k < corners.length; k += 3) {
    const [a, b, c] = [corners[k], corners[k + 1], corners[k + 2]];
    const [p, q, r] = [at(a), at(b), at(c)];
    const u = [q[0] - p[0], q[1] - p[1], q[2] - p[2]];
    const v = [r[0] - p[0], r[1] - p[1], r[2] - p[2]];
    const n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
    if (Math.hypot(...n) < 1e-9) flat += 1;
    if (k < smooth) {
      if (n[2] <= 0) backward += 1;
      lowest = Math.min(lowest, p[2], q[2], r[2]);
    }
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
    triangles: corners.length / 3, points: positions.length / 3, open, flat, volume, backward,
    lowest,
  };
}

// How far each of a tile's corners is from the nearest point of its solid on
// the back (0 out) and on the face (the blank's depth out), across the wall.
function cornersMissed({ positions }, outline, depth) {
  return outline.map(([x, y]) => {
    let back = Infinity;
    let face = Infinity;
    for (let k = 0; k < positions.length; k += 3) {
      const off = Math.hypot(positions[k] - x, positions[k + 1] - y);
      if (Math.abs(positions[k + 2]) < 1e-6) back = Math.min(back, off);
      if (Math.abs(positions[k + 2] - depth) < 1e-3) face = Math.min(face, off);
    }
    return Math.max(back, face);
  });
}

const seen = {};
for (const [name, sent] of Object.entries(answers)) {
  const grid = gridOf(sent, sent.tiles);
  const started = Date.now();
  const whole = view.wallSolids(grid);
  const took = Date.now() - started;
  seen[name] = {
    clay: weigh(whole.clay),
    took,
    samples: grid.columns * grid.rows,
    tiles: sent.tiles.map((tile) => {
      const solid = view.wallSolids({ ...grid, tiles: [tile], rail: null }).clay;
      return { ...weigh(solid), missed: cornersMissed(solid, tile.outline_mm, sent.depth_mm) };
    }),
  };
}
process.stdout.write(JSON.stringify(seen));
"""

# Two drawings of the same answers, the one before and the one now: whether
# each draws every answer with the same points and triangles.
_SAME = r"""
const fs = require("node:fs");
const vm = require("node:vm");
globalThis.window = globalThis;
vm.runInThisContext(fs.readFileSync(process.argv[1], "utf8"), { filename: "before.js" });
const before = window.claylineTessView3d;
vm.runInThisContext(fs.readFileSync(process.argv[2], "utf8"), { filename: "tess-view3d.js" });
const now = window.claylineTessView3d;
const answers = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
function gridOf(sent) {
  const raw = Buffer.from(sent.heights, "base64");
  const heights = new Float32Array(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.length));
  return {
    columns: sent.columns, rows: sent.rows, width_mm: sent.width_mm, height_mm: sent.height_mm,
    depth_mm: sent.depth_mm, heights, joint: Uint8Array.from(Buffer.from(sent.joint, "base64")),
    tiles: sent.tiles, design: sent.design, back: sent.back, coil_mm: sent.coil_mm, rail: sent.rail,
  };
}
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
  };
}
process.stdout.write(JSON.stringify(seen));
"""


# Each tile of each answer drawn alone, the one before and the one now: whether
# both draw it with the same points and triangles, and how far past its
# outline across the wall the one before reached.
_SAME_TILES = r"""
const fs = require("node:fs");
const vm = require("node:vm");
globalThis.window = globalThis;
vm.runInThisContext(fs.readFileSync(process.argv[1], "utf8"), { filename: "before.js" });
const before = window.claylineTessView3d;
vm.runInThisContext(fs.readFileSync(process.argv[2], "utf8"), { filename: "tess-view3d.js" });
const now = window.claylineTessView3d;
const answers = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
function gridOf(sent, tiles) {
  const raw = Buffer.from(sent.heights, "base64");
  const heights = new Float32Array(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.length));
  return {
    columns: sent.columns, rows: sent.rows, width_mm: sent.width_mm, height_mm: sent.height_mm,
    depth_mm: sent.depth_mm, heights, joint: Uint8Array.from(Buffer.from(sent.joint, "base64")),
    tiles, design: sent.design, back: sent.back, coil_mm: sent.coil_mm, rail: null,
  };
}
const same = (one, other) => (
  one.smooth === other.smooth
  && one.positions.length === other.positions.length
  && one.positions.every((value, at) => Object.is(value, other.positions[at]))
  && one.corners.length === other.corners.length
  && one.corners.every((value, at) => value === other.corners[at])
);
function past(outline, x, y) {
  let inside = false;
  let nearest = Infinity;
  for (let k = 0; k < outline.length; k += 1) {
    const [ax, ay] = outline[k];
    const [bx, by] = outline[(k + 1) % outline.length];
    if ((ay > y) !== (by > y) && x < ax + ((y - ay) * (bx - ax)) / (by - ay)) inside = !inside;
    const dx = bx - ax;
    const dy = by - ay;
    const t = Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy || 1)));
    nearest = Math.min(nearest, Math.hypot(ax + t * dx - x, ay + t * dy - y));
  }
  return inside ? 0 : nearest;
}
const seen = {};
for (const [name, sent] of Object.entries(answers)) {
  seen[name] = sent.tiles.map((tile) => {
    const old = before.wallSolids(gridOf(sent, [tile])).clay;
    const fresh = now.wallSolids(gridOf(sent, [tile])).clay;
    let reach = 0;
    for (let k = 0; k < old.positions.length; k += 3) {
      reach = Math.max(reach, past(tile.outline_mm, old.positions[k], old.positions[k + 1]));
    }
    return { name: tile.name, same: same(old, fresh), reach };
  });
}
process.stdout.write(JSON.stringify(seen));
"""


# ---------------------------------------------------------------------------
# Walls made by hand.


def _area(points: list[list[float]]) -> float:
    """The signed area of an outline, more than 0 counter-clockwise."""

    twice = 0.0
    for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1], strict=True):
        twice += x0 * y1 - x1 * y0
    return twice / 2.0


def _middle(points: list[list[float]]) -> tuple[float, float]:
    """An outline's centre of area."""

    twice = 0.0
    cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1], strict=True):
        cross = x0 * y1 - x1 * y0
        twice += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    return cx / (3.0 * twice), cy / (3.0 * twice)


def _shrunk(points: list[list[float]], keep: float = 0.94) -> list[list[float]]:
    """The outline drawn in toward its centre, which leaves a gap all round."""

    mx, my = _middle(points)
    return [[mx + keep * (x - mx), my + keep * (y - my)] for x, y in points]


def _clipped(points: list[list[float]], width: float, height: float) -> list[list[float]]:
    """The part of an outline on the wall, cut along the wall's straight edges."""

    sides = (
        (
            lambda p: p[0] >= 0.0,
            lambda a, b: a[1] + (0.0 - a[0]) * (b[1] - a[1]) / (b[0] - a[0]),
            0,
        ),
        (
            lambda p: p[0] <= width,
            lambda a, b: a[1] + (width - a[0]) * (b[1] - a[1]) / (b[0] - a[0]),
            0,
        ),
        (
            lambda p: p[1] >= 0.0,
            lambda a, b: a[0] + (0.0 - a[1]) * (b[0] - a[0]) / (b[1] - a[1]),
            1,
        ),
        (
            lambda p: p[1] <= height,
            lambda a, b: a[0] + (height - a[1]) * (b[0] - a[0]) / (b[1] - a[1]),
            1,
        ),
    )
    edges = (0.0, width, 0.0, height)
    for (keep, cross, axis), edge in zip(sides, edges, strict=True):
        if not points:
            return []
        out: list[list[float]] = []
        for k, here in enumerate(points):
            before = points[k - 1]
            if keep(here):
                if not keep(before):
                    other = cross(before, here)
                    out.append([edge, other] if axis == 0 else [other, edge])
                out.append(here)
            elif keep(before):
                other = cross(before, here)
                out.append([edge, other] if axis == 0 else [other, edge])
        points = out
    tidy: list[list[float]] = []
    for point in points:
        if tidy and math.dist(tidy[-1], point) < 1e-9:
            continue
        tidy.append(point)
    while len(tidy) > 1 and math.dist(tidy[0], tidy[-1]) < 1e-9:
        tidy.pop()
    return tidy


def _pieces(cells: list[list[list[float]]], width: float, height: float) -> list[list[list[float]]]:
    """Each cell drawn in, cut to the wall; slivers left off."""

    whole = max(_area(cell) for cell in cells)
    kept = []
    for cell in cells:
        piece = _clipped(_shrunk(cell), width, height)
        if len(piece) >= 3 and _area(piece) > 0.05 * whole:
            kept.append(piece)
    return kept


def _inside(outline: list[list[float]], xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """Which samples of the grid lie inside an outline."""

    points = np.asarray(outline, dtype=float)
    (x0, y0), (x1, y1) = points.min(axis=0), points.max(axis=0)
    columns = np.nonzero((xs >= x0) & (xs <= x1))[0]
    rows = np.nonzero((ys >= y0) & (ys <= y1))[0]
    full = np.zeros((len(ys), len(xs)), dtype=bool)
    if not len(columns) or not len(rows):
        return full
    grid_x, grid_y = np.meshgrid(xs[columns], ys[rows])
    hit = np.zeros(grid_x.shape, dtype=bool)
    for k in range(len(points)):
        (ax, ay), (bx, by) = points[k], points[(k + 1) % len(points)]
        crosses = (ay > grid_y) != (by > grid_y)
        with np.errstate(divide="ignore", invalid="ignore"):
            meet = ax + (grid_y - ay) * (bx - ax) / (by - ay)
        hit ^= crosses & (grid_x < meet)
    full[np.ix_(rows, columns)] = hit
    return full


def _answer(
    width: float, height: float, cell: float, outlines: list[list[list[float]]], ripple: float = 0.0
) -> dict[str, Any]:
    """A flat blank wall of these tiles as the 3D route sends it; with a ripple,
    its face rises and falls by that much, as a Weave's does."""

    columns, rows = round(width / cell), round(height / cell)
    xs = (np.arange(columns) + 0.5) * width / columns
    ys = (np.arange(rows) + 0.5) * height / rows
    clay = np.zeros((rows, columns), dtype=bool)
    for outline in outlines:
        clay |= _inside(outline, xs, ys)
    grid_x, grid_y = np.meshgrid(xs, ys)
    face = DEPTH + ripple * np.sin(grid_x / 7.0) * np.cos(grid_y / 5.0)
    tiles = []
    for k, outline in enumerate(outlines):
        across = [x for x, _y in outline]
        up = [y for _x, y in outline]
        tiles.append(
            {
                "name": f"t{k:03d}",
                "x_mm": min(across),
                "y_mm": min(up),
                "w_mm": max(across) - min(across),
                "h_mm": max(up) - min(up),
                "outline_mm": outline,
                "part": False,
            }
        )
    tall = max(tile["h_mm"] for tile in tiles)
    return {
        "columns": columns,
        "rows": rows,
        "width_mm": width,
        "height_mm": height,
        "depth_mm": DEPTH,
        "heights": base64.b64encode(np.where(clay, face, 0.0).astype("<f4").tobytes()).decode(),
        "joint": base64.b64encode((~clay).astype("u1").tobytes()).decode(),
        "tiles": tiles,
        "design": "flat",
        "coil_mm": 5.0,
        # The flat back a flat-design wall is sent with.
        "back": [[0.0, 0.0], [2.5, 0.0], [tall - 2.5, 0.0], [tall, 0.0]],
        "rail": None,
    }


def _hexagons(on_middles: bool = False) -> dict[str, Any]:
    """Pointy-top hexagons, the wall cut level with the upright sides' ends at
    the bottom and top and through the offset rows' points at the sides, so its
    pieces are half hexagons and five-sided pieces with a flat edge."""

    w, h, rows, across = 50.0, 57.735, 4, 5
    climb = 0.75 * h
    width, height = across * w, (rows - 1) * climb + h / 2
    shape = [
        [0, -h / 2],
        [w / 2, -h / 4],
        [w / 2, h / 4],
        [0, h / 2],
        [-w / 2, h / 4],
        [-w / 2, -h / 4],
    ]
    cells = []
    for row in range(rows):
        for column in range(-1, across + 2):
            cx, cy = column * w + (row % 2) * w / 2, h / 4 + row * climb
            cells.append([[cx + x, cy + y] for x, y in shape])
    pieces = _pieces(cells, width, height)
    if on_middles:
        # Every corner on a sample's middle, the grid's cells 1 mm.
        snapped = []
        for piece in pieces:
            moved: list[list[float]] = []
            for x, y in piece:
                point = [math.floor(x) + 0.5, math.floor(y) + 0.5]
                if not moved or moved[-1] != point:
                    moved.append(point)
            if moved[0] == moved[-1]:
                moved.pop()
            snapped.append(moved)
        pieces = snapped
    return _answer(width, height, 1.0, pieces)


def _trapezoids() -> dict[str, Any]:
    """Triangles with their tips cut flat: trapezoids pointing up and down in
    turn, each row half a step along from the one below, cut at the wall's
    sides into squared ends and odd pieces."""

    w, f, h, rows = 50.0, 20.0, 40.0, 4
    width, height = 4 * (w + f), rows * h
    cells = []
    for row in range(rows):
        start = -10.0 - (row % 2) * (w + f) / 2
        for k in range(-1, 7):
            x0 = start + k * (w + f)
            y0 = row * h
            up = [[x0, y0], [x0 + w, y0], [x0 + (w + f) / 2, y0 + h], [x0 + (w - f) / 2, y0 + h]]
            down = [
                [x0 + w, y0],
                [x0 + w + f, y0],
                [x0 + w + f + (w - f) / 2, y0 + h],
                [x0 + (w + f) / 2, y0 + h],
            ]
            cells += [up, down]
    return _answer(width, height, 1.1, _pieces(cells, width, height))


def _diamonds() -> dict[str, Any]:
    """Tall diamonds with their points cut flat, six-sided; the wall's left and
    right follow the tiles, its bottom and top cut through the outer bands'
    side points into trapezoids."""

    w, f, h, bands, across = 50.0, 20.0, 70.0, 4, 4
    pitch = w + f
    shape = [
        [w / 2, 0],
        [f / 2, h / 2],
        [-f / 2, h / 2],
        [-w / 2, 0],
        [-f / 2, -h / 2],
        [f / 2, -h / 2],
    ]
    width, height = (across - 1) * pitch + w, bands * h / 2
    cells = []
    for band in range(bands + 1):
        for column in range(across - band % 2):
            cx, cy = w / 2 + column * pitch + (band % 2) * pitch / 2, band * h / 2
            cells.append([[cx + x, cy + y] for x, y in shape])
    return _answer(width, height, 0.9, _pieces(cells, width, height))


def _scale(a: float, length: float, round_steps: int) -> list[list[float]]:
    """One fish scale about the middle of its round bottom: the round from
    (-a, 0) down through (0, -s) to (a, 0), straight sides up to `length`, and
    a pointed top of two rounds, each a copy of the bottom of a scale above."""

    theta = math.radians(38.7)
    s = a * math.tan(theta / 2)
    radius = (a * a + s * s) / (2 * s)
    reach = math.asin(a / radius)

    def bottom(turn: float) -> tuple[float, float]:
        return radius * math.sin(turn), radius - s - radius * math.cos(turn)

    half = round_steps // 2
    points = [list(bottom(-reach + 2 * reach * k / round_steps)) for k in range(round_steps + 1)]
    for k in range(half + 1):
        x, y = bottom(-reach * k / half)
        points.append([a + x, length + s + y])
    for k in range(1, half + 1):
        x, y = bottom(reach * (1 - k / half))
        points.append([-a + x, length + s + y])
    return points


def _fish_scales(
    a: float = 25.0,
    rows: int = 4,
    across: int = 5,
    cell: float = 1.0,
    steps: int = 24,
    ripple: float = 0.0,
) -> dict[str, Any]:
    """Fish scales, the wall cut level with the straight sides' lower ends at
    the bottom and upper ends at the top, and through the middles of the
    offset rows' scales at the sides."""

    length = 0.8 * a
    s = a * math.tan(math.radians(38.7) / 2)
    width, height = across * 2 * a, (rows - 1) * (length + s) + length
    shape = _scale(a, length, steps)
    cells = []
    for row in range(rows):
        for column in range(-1, across + 2):
            cx, cy = 2 * a * column + (1 - row % 2) * a, row * (length + s)
            cells.append([[cx + x, cy + y] for x, y in shape])
    return _answer(width, height, cell, _pieces(cells, width, height), ripple)


def _dips(ripple: float = 0.0) -> dict[str, Any]:
    """Pieces that dip in from their top or bottom (requested 2026-12-10), each
    something a wall leaves: two hexagons' tops joined, with a dip between
    them level with the piece's upper corners; the same upside down; a piece
    with a narrow slot down from its top as deep as the lowest point of its
    right-hand bottom, which is no dip and is not cut there; a dip with a
    level bottom; a dip from the top and one from the bottom together; a
    dent in a side; and a piece an oval left of a hexagon, whose dip at its
    left end is too small to reach a row of samples."""

    outlines = [
        [[10, 20], [110, 5], [110, 50], [85, 64], [60, 50], [35, 64], [10, 50]],
        [[130, 40], [155, 26], [180, 40], [205, 26], [230, 40], [230, 80], [130, 65]],
        [
            [255, 8],
            [300, 60],
            [340, 30],
            [390, 55],
            [390, 140],
            [270, 140],
            [262, 30],
            [256, 140],
            [250, 140],
            [250, 20],
        ],
        [[10, 100], [120, 100], [120, 170], [80, 170], [80, 140], [50, 140], [50, 170], [10, 170]],
        [
            [140, 110],
            [165, 96],
            [190, 110],
            [215, 96],
            [240, 110],
            [240, 150],
            [215, 164],
            [190, 150],
            [165, 164],
            [140, 150],
        ],
        [[260, 160], [300, 160], [300, 190], [280, 180], [300, 200], [300, 230], [260, 230]],
        [
            [24.31, 209.15],
            [18.67, 202.10],
            [18.61, 202.00],
            [19.83, 202.75],
            [62.13, 177.74],
            [105.39, 203.55],
            [106.65, 253.86],
            [95.73, 259.81],
            [93.31, 258.72],
            [82.56, 253.35],
            [72.37, 247.71],
            [62.77, 241.82],
            [53.77, 235.69],
            [45.41, 229.34],
            [37.70, 222.80],
            [30.66, 216.06],
        ],
    ]
    return _answer(
        420.0, 300.0, 1.0, [[[float(x), float(y)] for x, y in o] for o in outlines], ripple
    )


def _corners(tile: dict[str, Any]) -> int:
    """How many corners a tile's outline has, points on a straight run left out."""

    points = tile["outline_mm"]
    count = 0
    for k, (x, y) in enumerate(points):
        (ax, ay), (bx, by) = points[k - 1], points[(k + 1) % len(points)]
        if abs((x - ax) * (by - ay) - (y - ay) * (bx - ax)) > 1e-9:
            count += 1
    return count


def _four_level(tile: dict[str, Any]) -> bool:
    """Four corners, two on the bottom edge and two on the top."""

    points = tile["outline_mm"]
    bottom, top = tile["y_mm"], tile["y_mm"] + tile["h_mm"]
    return (
        len(points) == 4
        and sorted(abs(y - bottom) < 1e-6 or abs(y - top) < 1e-6 for _x, y in points) == [True] * 4
    )


def _node(script: str, *args: str, timeout: int = 300) -> Any:
    done = subprocess.run(
        ["node", "-e", script, *args], capture_output=True, text=True, check=True, timeout=timeout
    )
    return json.loads(done.stdout)


_WALLS = {
    "hexagons": _hexagons,
    "hexagons_on_middles": lambda: _hexagons(on_middles=True),
    "trapezoids": _trapezoids,
    "diamonds": _diamonds,
    "fish_scales": _fish_scales,
    "rippled_fish_scales": lambda: _fish_scales(ripple=3.0),
    # Outlines no wall makes, on a coarse grid: a sliver leaning so far that
    # its corners between two rows reach past the lower row's end, and a
    # triangle with a single corner at the top.
    "odd_outlines": lambda: _answer(
        200.0,
        60.0,
        10.0,
        [
            [
                [5.3 + x, 5.7 + y]
                for x, y in ((0, 0), (10, 0), (80, 3), (90, 10), (70, 10), (50, 4))
            ],
            [[100.0, 10.2], [140.0, 10.2], [120.0, 50.2]],
            # Flat along its bottom and top, with a corner partway along each.
            [
                [150.3, 5.4],
                [165.001, 5.4],
                [181.7, 5.4],
                [195.2, 30.0],
                [181.7, 54.6],
                [171.1, 54.6],
                [150.3, 54.6],
                [146.0, 30.0],
            ],
        ],
    ),
    # Many small scales of about 60 corners each on about 60,000 samples.
    "small_fish_scales": lambda: _fish_scales(a=12.0, rows=14, across=13, cell=1.0, steps=30),
    "dips": _dips,
    "rippled_dips": lambda: _dips(ripple=3.0),
}

# Walls as the engine sends them whose oval, or whose tiles changing size,
# leave pieces that dip: each drawn by its box in Clayline 0.25.2.
_DIPPING = {
    "hexagons_in_an_oval": {"shape": "hexagon"},
    "hexagons_in_steps_in_an_oval": {
        "shape": "hexagon",
        "tile_sizes": "steps",
        "grow_point": [0.5, 0.5, 0.6],
    },
    "hexagons_changing_size_in_an_oval": {
        "shape": "hexagon",
        "tile_sizes": "smooth",
        "grow_point": [0.5, 0.5, 0.6],
    },
    "hexagons_changing_size": {
        "shape": "hexagon",
        "outline": "rectangle",
        "tile_sizes": "smooth",
        "grow_point": [0.5, 0.5, 0.6],
    },
    "fish_scales_in_an_oval": {"shape": "fish_scale"},
}


@pytest.fixture(scope="module")
def drawn(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict[str, Any], dict[str, Any]]:
    answers = {name: make() for name, make in _WALLS.items()}
    folder: Path = tmp_path_factory.mktemp("shapes3d")
    (folder / "answers.json").write_text(json.dumps(answers))
    seen = _node(_DRAW, str(STATIC / "tess-view3d.js"), str(folder / "answers.json"), timeout=600)
    return answers, seen


def _check_wall(answers: dict[str, Any], seen: dict[str, Any], name: str) -> None:
    answer, drawing = answers[name], seen[name]
    depth = answer["depth_mm"]
    for tile, solid in zip(answer["tiles"], drawing["tiles"], strict=True):
        label = (name, tile["name"], len(tile["outline_mm"]))
        # Closed, every face facing out of the clay, none drawn flat.
        assert solid["open"] == 0 and solid["flat"] == 0, label
        assert solid["backward"] == 0, label
        # Its outline's area times the depth: the shape itself, not its box.
        assert solid["volume"] == pytest.approx(abs(_area(tile["outline_mm"])) * depth, rel=1e-3), (
            label
        )
        # The face keeps to the clay, never down into a gap.
        assert solid["lowest"] > 0.5 * depth, label
        # A point on the face and on the back at every corner of the outline.
        assert max(solid["missed"]) < 3e-3, label
    whole = drawing["clay"]
    assert whole["open"] == 0 and whole["flat"] == 0
    assert whole["volume"] == pytest.approx(sum(t["volume"] for t in drawing["tiles"]), rel=1e-6)
    # The faces carry the grid's samples; the backs and sides add little.
    assert whole["points"] < 2.2 * drawing["samples"] + 4000


@pytest.mark.parametrize("name", ["hexagons", "hexagons_on_middles"])
def test_hexagons_and_their_pieces_are_drawn_as_their_outlines(drawn: Any, name: str) -> None:
    answers, seen = drawn
    tiles = answers[name]["tiles"]
    # Whole hexagons, half hexagons at the sides, five-sided pieces with a flat
    # edge along the bottom and the top.
    assert {_corners(tile) for tile in tiles} >= {5, 6}
    _check_wall(answers, seen, name)
    for tile, solid in zip(tiles, seen[name]["tiles"], strict=True):
        assert solid["volume"] < 0.95 * tile["w_mm"] * tile["h_mm"] * DEPTH, tile["name"]


def test_trapezoids_pointing_up_and_down_are_drawn_as_their_outlines(drawn: Any) -> None:
    answers, seen = drawn
    tiles = answers["trapezoids"]["tiles"]
    # Trapezoids drawn by their slanted ends, and the odd pieces the wall's
    # sides cut, drawn by their outlines.
    assert any(_four_level(tile) for tile in tiles)
    assert any(not _four_level(tile) for tile in tiles)
    # Some point up, wider at the bottom, and some down, wider at the top.
    pointing = set()
    for tile in filter(_four_level, tiles):
        bottom = [x for x, y in tile["outline_mm"] if abs(y - tile["y_mm"]) < 1e-6]
        top = [x for x, y in tile["outline_mm"] if abs(y - tile["y_mm"]) >= 1e-6]
        pointing.add(max(bottom) - min(bottom) > max(top) - min(top))
    assert pointing == {True, False}
    _check_wall(answers, seen, "trapezoids")


def test_blunt_diamonds_with_zigzag_sides_are_drawn_as_their_outlines(drawn: Any) -> None:
    answers, seen = drawn
    tiles = answers["diamonds"]["tiles"]
    # Six-sided diamonds, and trapezoids along the bottom and the top.
    assert sum(_corners(tile) == 6 for tile in tiles) >= 6
    assert any(_four_level(tile) for tile in tiles)
    # The wall's left and right follow the tiles: no tile is cut there.
    assert min(tile["x_mm"] for tile in tiles) > 0.0
    _check_wall(answers, seen, "diamonds")


def test_fish_scales_and_half_scales_are_drawn_as_their_outlines(drawn: Any) -> None:
    answers, seen = drawn
    tiles = answers["fish_scales"]["tiles"]
    # Whole scales with a round bottom of many short pieces and a pointed top.
    assert max(len(tile["outline_mm"]) for tile in tiles) >= 35
    _check_wall(answers, seen, "fish_scales")


def test_many_small_fish_scales_keep_to_the_drawings_points(drawn: Any) -> None:
    answers, seen = drawn
    tiles = answers["small_fish_scales"]["tiles"]
    assert len(tiles) >= 150 and max(len(tile["outline_mm"]) for tile in tiles) >= 55
    assert seen["small_fish_scales"]["samples"] >= 55_000
    _check_wall(answers, seen, "small_fish_scales")
    # Drawn in a moment, not a wait.
    assert seen["small_fish_scales"]["took"] < 10_000


# ---------------------------------------------------------------------------
# Rectangles and bricks, point for point as before.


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


def test_rectangles_and_bricks_draw_exactly_as_before(before: Path, tmp_path: Path) -> None:
    from fastapi.testclient import TestClient
    from test_tess_view3d_bricks import _ASKS
    from test_tessellations_api import SURFACE

    from clayline.webui.app import create_app

    client = TestClient(create_app())
    answers = {}
    for name, body in _ASKS.items():
        answer = client.post(SURFACE, json={"blank": {"height_mm": 180}, **body})
        assert answer.status_code == 200 and answer.json()["ok"] is True, (name, answer.text)
        answers[name] = answer.json()
    (tmp_path / "answers.json").write_text(json.dumps(answers))
    seen = _node(_SAME, str(before), str(STATIC / "tess-view3d.js"), str(tmp_path / "answers.json"))
    assert set(seen) == set(_ASKS)
    for name, result in seen.items():
        assert result["clay"] is True and result["wood"] is True, name
        assert result["points"] > 0, name


def test_outlines_no_wall_makes_are_still_whole(drawn: Any) -> None:
    answers, seen = drawn
    assert [_corners(tile) for tile in answers["odd_outlines"]["tiles"]] == [6, 3, 6]
    assert len(answers["odd_outlines"]["tiles"][2]["outline_mm"]) == 8
    _check_wall(answers, seen, "odd_outlines")


def test_a_rippled_face_is_whole_and_keeps_to_the_clay(drawn: Any) -> None:
    answers, seen = drawn
    for tile, solid in zip(
        answers["rippled_fish_scales"]["tiles"], seen["rippled_fish_scales"]["tiles"], strict=True
    ):
        assert solid["open"] == 0 and solid["flat"] == 0 and solid["backward"] == 0, tile["name"]
        assert solid["volume"] > 0.0 and solid["lowest"] > 0.5 * DEPTH, tile["name"]
    whole = seen["rippled_fish_scales"]["clay"]
    assert whole["open"] == 0 and whole["flat"] == 0


def test_shapes_on_a_back_that_is_not_flat_draw_as_before(before: Path, tmp_path: Path) -> None:
    """A wall of these shapes on a back that is not flat, whose pieces carry no
    back of their own, is drawn by the tiles' boxes, as it was.  The 3D route
    sends each grooved hexagon's and fish scale's own back, and those are
    drawn as their outlines with their own grooves since 2026-12-07
    (tests/test_tess_view3d_shaped_backs.py)."""

    flat = _hexagons()
    tall = max(tile["h_mm"] for tile in flat["tiles"])
    answers = {
        "grooved": {
            **flat,
            "design": "cleat",
            "back": [[0.0, 0.0], [10.0, 0.0], [10.0, 6.0], [20.0, 6.0], [20.0, 0.0], [tall, 0.0]],
        },
    }
    (tmp_path / "answers.json").write_text(json.dumps(answers))
    seen = _node(_SAME, str(before), str(STATIC / "tess-view3d.js"), str(tmp_path / "answers.json"))
    for name, result in seen.items():
        assert result["clay"] is True and result["wood"] is True, name


# ---------------------------------------------------------------------------
# Pieces that dip (requested 2026-12-10).


def test_pieces_that_dip_are_drawn_as_their_outlines(drawn: Any) -> None:
    answers, seen = drawn
    _check_wall(answers, seen, "dips")
    for tile, solid in zip(answers["dips"]["tiles"], seen["dips"]["tiles"], strict=True):
        # Less than its box, which 0.25.2 drew; the dent in a side is the
        # least of them, a twenty-eighth of its box.
        assert solid["volume"] < 0.97 * tile["w_mm"] * tile["h_mm"] * DEPTH, tile["name"]


def test_a_rippled_face_meets_itself_where_a_piece_is_cut(drawn: Any) -> None:
    answers, seen = drawn
    for tile, solid in zip(
        answers["rippled_dips"]["tiles"], seen["rippled_dips"]["tiles"], strict=True
    ):
        # The parts share every point along each cut: no crack, no step.
        assert solid["open"] == 0 and solid["flat"] == 0 and solid["backward"] == 0, tile["name"]
        assert solid["volume"] > 0.0 and solid["lowest"] > 0.5 * DEPTH, tile["name"]
    whole = seen["rippled_dips"]["clay"]
    assert whole["open"] == 0 and whole["flat"] == 0


@pytest.fixture(scope="module")
def dipping(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict[str, Any], Path]:
    from fastapi.testclient import TestClient
    from test_tessellations_api import SURFACE

    from clayline.webui.app import create_app

    client = TestClient(create_app())
    answers = {}
    for name, job in _DIPPING.items():
        body = {
            "blank": {"height_mm": 300},
            "job": {
                "wall_width_mm": 600,
                "columns": 6,
                "rows": 4,
                "design": "flat",
                "outline": "oval",
                **job,
            },
        }
        answer = client.post(SURFACE, json=body)
        assert answer.status_code == 200 and answer.json()["ok"] is True, (name, answer.text)
        answers[name] = answer.json()
    folder: Path = tmp_path_factory.mktemp("dipping3d")
    path = folder / "answers.json"
    path.write_text(json.dumps(answers))
    return answers, path


def test_the_pieces_an_oval_leaves_are_drawn_as_their_outlines(dipping: Any) -> None:
    answers, path = dipping
    seen = _node(_DRAW, str(STATIC / "tess-view3d.js"), str(path), timeout=600)
    for name in _DIPPING:
        _check_wall(answers, seen, name)


@pytest.fixture(scope="module")
def before_dips(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("before_dips3d")
    try:
        root = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=STATIC,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        shown = subprocess.run(
            ["git", "show", f"{BEFORE_DIPS}:src/clayline/webui/static/tess-view3d.js"],
            cwd=root,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip(f"the drawing as committed at {BEFORE_DIPS} is not in this copy")
    path = folder / "before.js"
    path.write_text(shown)
    return path


def test_only_pieces_drawn_by_their_box_before_are_drawn_anew(
    before_dips: Path, dipping: Any, tmp_path: Path
) -> None:
    answers, _path = dipping
    every = {**answers, **{name: make() for name, make in _WALLS.items()}}
    (tmp_path / "answers.json").write_text(json.dumps(every))
    seen = _node(
        _SAME_TILES,
        str(before_dips),
        str(STATIC / "tess-view3d.js"),
        str(tmp_path / "answers.json"),
        timeout=600,
    )
    anew = 0
    for name, tiles in seen.items():
        for tile in tiles:
            # 0.25.2 drew a piece that dips by its box, reaching well past its
            # outline; every other tile is drawn point for point as it was.
            assert tile["same"] == (tile["reach"] < 0.5), (name, tile)
            anew += not tile["same"]
    # The pieces that dip in the engine's walls, and the hand-made ones.
    assert anew >= 15 + 7 + 7


# The face's points along one level line of each answer's tiles: [x, z] for
# every point of the face (the smooth triangles) at height y.
_FACE_ALONG = r"""
const fs = require("node:fs");
const vm = require("node:vm");
globalThis.window = globalThis;
vm.runInThisContext(fs.readFileSync(process.argv[1], "utf8"), { filename: "tess-view3d.js" });
const view = window.claylineTessView3d;
const sent = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const raw = Buffer.from(sent.heights, "base64");
const grid = {
  columns: sent.columns, rows: sent.rows, width_mm: sent.width_mm, height_mm: sent.height_mm,
  depth_mm: sent.depth_mm,
  heights: new Float32Array(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.length)),
  joint: Uint8Array.from(Buffer.from(sent.joint, "base64")), tiles: sent.tiles, design: sent.design,
  back: sent.back, coil_mm: sent.coil_mm, rail: null,
};
const { positions, corners, smooth } = view.wallSolids(grid).clay;
const seen = {};
for (const y of sent.lines) {
  const level = Math.fround(y);
  const points = new Map();
  for (let k = 0; k < smooth; k += 1) {
    const at = corners[k];
    if (positions[at * 3 + 1] === level) points.set(at, [positions[at * 3], positions[at * 3 + 2]]);
  }
  seen[y] = [...points.values()];
}
process.stdout.write(JSON.stringify(seen));
"""


def test_a_level_edge_beside_a_cut_keeps_its_own_heights(tmp_path: Path) -> None:
    """Where a part's run along a cut goes on along the outline's own level
    edge, with air past it, that edge's face follows its own clay: the bottom
    of a dip a little off the grid's rows, and the underside of a step with a
    dip from the top at its height (found 2026-12-10)."""

    ripple = 3.0
    dip = [
        [10, 10.3],
        [120, 10.3],
        [120, 80.3],
        [80, 80.3],
        [80, 50.3],
        [50, 50.3],
        [50, 80.3],
        [10, 80.3],
    ]
    step = [
        [x + 130, y]
        for x, y in [
            [10, 10],
            [60, 10],
            [60, 60],
            [110, 60],
            [110, 110],
            [50, 110],
            [40, 60],
            [30, 110],
            [10, 110],
        ]
    ]
    answer = _answer(
        260.0, 130.0, 1.0, [[[float(x), float(y)] for x, y in o] for o in (dip, step)], ripple
    )
    # Each edge, its ends across the wall, and the row of samples on its clay's side.
    edges = {50.3: (50.0, 80.0, 49.5), 60.0: (190.0, 240.0, 60.5)}
    answer["lines"] = list(edges)
    (tmp_path / "answer.json").write_text(json.dumps(answer))
    seen = _node(_FACE_ALONG, str(STATIC / "tess-view3d.js"), str(tmp_path / "answer.json"))
    seen = {float(y): points for y, points in seen.items()}
    for y, (start, end, row) in edges.items():
        along = [(x, z) for x, z in seen[y] if start < x < end]
        # A point at each sample along it, each as high as its own clay.
        assert len(along) >= end - start - 2, y
        for x, z in along:
            assert z == pytest.approx(
                DEPTH + ripple * math.sin(x / 7.0) * math.cos(row / 5.0), abs=1e-3
            ), (y, x)
