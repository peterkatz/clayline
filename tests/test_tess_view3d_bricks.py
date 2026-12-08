"""Bricks in the 3D tab, each drawn as its real outline (requested 2026-12-07).

A brick wall sends each tile's corners as outline_mm. Level bricks are
rectangles, drawn by their box as every rectangle tile is. Leaning bricks are
parallelograms, and the pieces at the wall's sides trapezoids: tess-view3d.js
draws each from its outline, its face from the samples inside it, its ends
slanting down to its flat back. Drawn from the 3D route's own answers and run
under node without a page, as tests/test_tessellations_page.py runs wallSolids.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_tessellations_api import SURFACE, woven
from weave_page_rig import STATIC

from clayline.webui.app import create_app

_DRAW = r"""
const fs = require("node:fs");
const vm = require("node:vm");
globalThis.window = globalThis;
vm.runInThisContext(fs.readFileSync(process.argv[1], "utf8"), { filename: "tess-view3d.js" });
const view = window.claylineTessView3d;
const answers = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));

// The page's grid from an answer of the 3D route, decoded as the page does.
function gridOf(sent, tiles) {
  const raw = Buffer.from(sent.heights, "base64");
  const heights = new Float32Array(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.length));
  return {
    columns: sent.columns, rows: sent.rows, width_mm: sent.width_mm, height_mm: sent.height_mm,
    depth_mm: sent.depth_mm, heights, joint: Uint8Array.from(Buffer.from(sent.joint, "base64")),
    tiles, design: sent.design, back: sent.back, coil_mm: sent.coil_mm, rail: sent.rail,
  };
}

// Whether a shape is closed, every edge shared by exactly two triangles that
// run it opposite ways, as one closed solid's outward faces do; its volume,
// more than 0 when they all face out; and its face: the least height of the
// face's points, and how many face triangles face away from the front.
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
    triangles: corners.length / 3, points: positions.length / 3, open, flat, volume,
    backward, lowest,
  };
}

// Where a solid's points reach across at its bottom and top edges.
function reach({ positions }, bottom, top) {
  const ends = { bottom: [Infinity, -Infinity], top: [Infinity, -Infinity] };
  for (let k = 0; k < positions.length; k += 3) {
    const [x, y] = [positions[k], positions[k + 1]];
    for (const [name, edge] of [["bottom", bottom], ["top", top]]) {
      if (Math.abs(y - edge) > 1e-3) continue;
      ends[name][0] = Math.min(ends[name][0], x);
      ends[name][1] = Math.max(ends[name][1], x);
    }
  }
  return ends;
}

// The tiles as the page sent them before outlines were read: their boxes.
const boxes = (tiles) => tiles.map(({ x_mm, y_mm, w_mm, h_mm }) => ({ x_mm, y_mm, w_mm, h_mm }));
const same = (one, other) => (
  one.smooth === other.smooth
  && one.positions.length === other.positions.length
  && one.positions.every((value, at) => value === other.positions[at])
  && one.corners.length === other.corners.length
  && one.corners.every((value, at) => value === other.corners[at])
);

const seen = {};
for (const [name, sent] of Object.entries(answers)) {
  const grid = gridOf(sent, sent.tiles);
  const whole = view.wallSolids(grid);
  const byBox = view.wallSolids(gridOf(sent, boxes(sent.tiles)));
  seen[name] = {
    clay: weigh(whole.clay),
    samples: grid.columns * grid.rows,
    // Drawn from the outlines, and drawn from the boxes alone.
    sameAsBoxes: same(whole.clay, byBox.clay) && same(whole.wood, byBox.wood),
    // Each tile on its own, so each is a closed solid of its own.
    tiles: sent.tiles.map((tile) => {
      const solid = view.wallSolids({ ...grid, tiles: [tile], rail: null }).clay;
      return { ...weigh(solid), reach: reach(solid, tile.y_mm, tile.y_mm + tile.h_mm) };
    }),
  };
}
process.stdout.write(JSON.stringify(seen));
"""


def _area(points: list[list[float]]) -> float:
    """The signed area of an outline, more than 0 counter-clockwise."""

    twice = 0.0
    for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1], strict=True):
        twice += x0 * y1 - x1 * y0
    return twice / 2.0


def _bricks(kind: str, **job: Any) -> dict[str, Any]:
    asked = {
        "wall_width_mm": 300,
        "columns": 3,
        "rows": 3,
        "design": "flat",
        "shape": "brick",
        "brick_kind": kind,
        "stand_on": "bottom",
    }
    asked.update(job)
    return asked


# Every wall a flat blank 180 mm tall, so a plain tile's face is flat at its
# depth; the woven ones carry a Weave across the joints.
_ASKS: dict[str, dict[str, Any]] = {
    "leaning": {"job": _bricks("leaning")},
    # Leaning left, standing on the top edge.
    "leaning_left": {"job": _bricks("leaning", stand_on="top", brick_angle_deg=-30)},
    "leaning_woven": {"job": _bricks("leaning", brick_angle_deg=20), "pattern": woven(2.0)},
    "level": {"job": _bricks("level", columns=2, rows=2)},
    "level_woven": {"job": _bricks("level", columns=2, rows=2), "pattern": woven(2.0)},
    "rectangle": {"job": {"wall_width_mm": 300, "columns": 2, "rows": 2, "design": "flat"}},
    "rectangle_cleat": {
        "job": {
            "wall_width_mm": 160,
            "columns": 2,
            "rows": 2,
            "design": "cleat",
            "stand_on": "right",
        },
        "pattern": woven(2.0),
    },
    "rectangle_line": {
        "job": {"wall_width_mm": 160, "columns": 2, "rows": 1, "design": "line"},
        "pattern": woven(2.0),
    },
}


@pytest.fixture(scope="module")
def drawn(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict[str, Any], dict[str, Any]]:
    client = TestClient(create_app())
    answers = {}
    for name, body in _ASKS.items():
        answer = client.post(SURFACE, json={"blank": {"height_mm": 180}, **body})
        assert answer.status_code == 200 and answer.json()["ok"] is True, (name, answer.text)
        answers[name] = answer.json()
    folder: Path = tmp_path_factory.mktemp("bricks3d")
    (folder / "answers.json").write_text(json.dumps(answers))
    done = subprocess.run(
        ["node", "-e", _DRAW, str(STATIC / "tess-view3d.js"), str(folder / "answers.json")],
        capture_output=True,
        text=True,
        check=True,
        timeout=180,
    )
    return answers, json.loads(done.stdout)


def _is_box(tile: dict[str, Any]) -> bool:
    left, bottom = tile["x_mm"], tile["y_mm"]
    right, top = left + tile["w_mm"], bottom + tile["h_mm"]
    corners = {(round(x, 6), round(y, 6)) for x, y in tile["outline_mm"]}
    return corners == {
        (round(left, 6), round(bottom, 6)),
        (round(right, 6), round(bottom, 6)),
        (round(right, 6), round(top, 6)),
        (round(left, 6), round(top, 6)),
    }


def test_every_leaning_brick_is_a_closed_solid_the_shape_of_its_outline(drawn: Any) -> None:
    answers, seen = drawn
    for name in ("leaning", "leaning_left"):
        answer = answers[name]
        assert answer["design"] == "flat"
        # A flat back: nothing taken out of it.
        assert all(out == 0.0 for _up, out in answer["back"])
        tiles = answer["tiles"]
        assert any(tile["part"] for tile in tiles) and not any(_is_box(tile) for tile in tiles)
        for tile, solid in zip(tiles, seen[name]["tiles"], strict=True):
            # Closed, every face facing out of the clay, none drawn flat.
            assert solid["open"] == 0 and solid["flat"] == 0, (name, tile["name"])
            assert solid["backward"] == 0, (name, tile["name"])
            # Its outline's area times the wall's depth: the slanted ends
            # are drawn where they are, not out to the box.
            assert solid["volume"] == pytest.approx(
                _area(tile["outline_mm"]) * answer["depth_mm"], rel=1e-4
            ), (name, tile["name"])
            assert solid["volume"] < 0.999 * tile["w_mm"] * tile["h_mm"] * answer["depth_mm"]
            # Its bottom and top edges run between the outline's own corners.
            outline = tile["outline_mm"]
            bottom = sorted(x for x, y in outline if y == pytest.approx(tile["y_mm"]))
            top = sorted(x for x, y in outline if y == pytest.approx(tile["y_mm"] + tile["h_mm"]))
            assert solid["reach"]["bottom"] == pytest.approx(bottom, abs=1e-3)
            assert solid["reach"]["top"] == pytest.approx(top, abs=1e-3)
        whole = seen[name]["clay"]
        assert whole["open"] == 0 and whole["flat"] == 0
        assert whole["volume"] == pytest.approx(sum(t["volume"] for t in seen[name]["tiles"]))
        # The faces carry the grid's samples; the backs and sides add little.
        assert whole["points"] < 2.2 * seen[name]["samples"] + 4000
        assert seen[name]["sameAsBoxes"] is False

    # Leaning right and leaning left: the top edge sits along from the bottom
    # one way, then the other.
    right = next(t for t in answers["leaning"]["tiles"] if not t["part"])["outline_mm"]
    left = next(t for t in answers["leaning_left"]["tiles"] if not t["part"])["outline_mm"]
    assert right[3][0] > right[0][0] and left[3][0] < left[0][0]


def test_a_woven_leaning_wall_is_closed_and_its_face_stays_on_the_clay(drawn: Any) -> None:
    answers, seen = drawn
    answer = answers["leaning_woven"]
    for tile, solid in zip(answer["tiles"], seen["leaning_woven"]["tiles"], strict=True):
        assert solid["open"] == 0 and solid["flat"] == 0 and solid["volume"] > 0.0, tile["name"]
        # No face point falls into a joint, where the wall's heights are 0.
        assert solid["lowest"] > 0.5 * answer["depth_mm"], tile["name"]
    whole = seen["leaning_woven"]["clay"]
    assert whole["open"] == 0 and whole["flat"] == 0
    assert whole["points"] < 2.2 * seen["leaning_woven"]["samples"] + 4000


def test_level_bricks_are_drawn_by_their_boxes_and_are_whole(drawn: Any) -> None:
    answers, seen = drawn
    for name in ("level", "level_woven"):
        answer = answers[name]
        assert all(_is_box(tile) for tile in answer["tiles"])
        assert any(tile["part"] for tile in answer["tiles"])
        # A rectangle's outline is its box, so it is drawn as before.
        assert seen[name]["sameAsBoxes"] is True
        for tile, solid in zip(answer["tiles"], seen[name]["tiles"], strict=True):
            assert solid["open"] == 0 and solid["flat"] == 0 and solid["volume"] > 0.0
            # Running bond leaves no column all joint: the face still keeps
            # to the clay at each brick's ends.
            assert solid["lowest"] > 0.5 * answer["depth_mm"], (name, tile["name"])
            if name == "level":
                box = tile["w_mm"] * tile["h_mm"] * answer["depth_mm"]
                assert solid["volume"] == pytest.approx(box, rel=1e-6), tile["name"]


@pytest.mark.parametrize("name", ["rectangle", "rectangle_cleat", "rectangle_line"])
def test_rectangle_walls_draw_exactly_as_before(drawn: Any, name: str) -> None:
    answers, seen = drawn
    assert all(_is_box(tile) for tile in answers[name]["tiles"])
    # The same points and triangles as from the tiles' boxes alone, as the
    # page sent them before the outlines were read.
    assert seen[name]["sameAsBoxes"] is True
    assert seen[name]["clay"]["open"] == 0 and seen[name]["clay"]["flat"] == 0
