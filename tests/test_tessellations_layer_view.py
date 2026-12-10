"""Skip layers, and every setting that changes layer by layer, seen up close
on a big wall (requested 2026-12-09).

A wall four feet wide skipped the layers asked for in its print files, but
neither view showed it: the 3D view's whole grid is held to SURFACE_CELLS
heights, cells about 2.9 mm across there, wider than a layer, and the flat
picture is shrunk to the stage and could not be enlarged. Up close each view
now asks the surface route for the part of the wall in view, one row to each
printed layer, each row where its tile's print file lays that layer.

These tests save real print files of small walls, with Skip layers and
without, and check that the part shows a change on the layers the print
files change, for a Weave and an Image, on rectangles and on hexagons. They
hold a part of a four-foot wall to its budget, pin the whole wall's answers
to what they were before, and run the page's two views up close in the node
page rig: each asks for the part in view as it comes near, and lets it go
further off, and a click on the enlarged wall picks the tile under it.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import math
import re
import struct
import subprocess
import time
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shapely
from fastapi.testclient import TestClient
from shapely.geometry import LineString
from test_tessellations_api import MESH_MODE_ASKS, PLAN, SURFACE, woven
from test_tessellations_page import _THREE_D, _WEAVE, _run, home  # noqa: F401 (its scratch home)
from test_tessellations_risk import once
from test_wall_clay import saved
from weave_page_rig import STATIC

from clayline import relief_tiles as rt
from clayline.shaped_tiles import _inside, printed_rise, tile_to_print
from clayline.webui import tessellations_work as tw
from clayline.webui.app import create_app, wall_tile_print_file

# Two layers laid with the pattern, then two plain, after the first three plain.
SKIP = {"layer_skip_enabled": True, "layer_skip_on": 2, "layer_skip_off": 2, "layer_skip_start": 3}
# A layer is told apart from its plain self when it moves this far.
MOVED_MM = 0.5
LAYER_NOTE = re.compile(r"layer=(\d+)")
# A tile's name at the end of its print file's, a smaller tile's with its pieces.
TILE_NAME = re.compile(r"r\d+c\d+(?:-\d+)*$")


def _woven(amplitude: float, **more: Any) -> dict[str, Any]:
    pattern = woven(amplitude)
    pattern["settings"].update(more)
    return pattern


# Each wall with the pattern it is laid with, with or without Skip layers.
WALLS = {
    "rectangles, a Weave": (
        {"height_mm": 60.0},
        {"wall_width_mm": 120, "columns": 2, "rows": 1, "design": "flat"},
        lambda **more: _woven(6.0, **more),
    ),
    "rectangles on their bottom edge, a Weave": (
        {"height_mm": 60.0},
        {"wall_width_mm": 120, "columns": 2, "rows": 1, "design": "flat", "stand_on": "bottom"},
        lambda **more: _woven(6.0, **more),
    ),
    "rectangles on their right edge, a Weave": (
        {"height_mm": 60.0},
        {"wall_width_mm": 120, "columns": 2, "rows": 1, "design": "flat", "stand_on": "right"},
        lambda **more: _woven(6.0, **more),
    ),
    "rectangles on their top edge, a Weave": (
        {"height_mm": 60.0},
        {"wall_width_mm": 120, "columns": 2, "rows": 1, "design": "flat", "stand_on": "top"},
        lambda **more: _woven(6.0, **more),
    ),
    "rectangles in steps of size, a Weave": (
        {"height_mm": 120.0},
        {
            "wall_width_mm": 360,
            "columns": 4,
            "rows": 2,
            "design": "flat",
            "tile_sizes": "steps",
            "grow_point": [0.5, 0.5, 0.25],
        },
        lambda **more: _woven(6.0, **more),
    ),
    # Three tiles a joint apart, each with a last layer laid over two thirds
    # of a layer of tile: their layers are out of step, so one sample to a
    # layer would leave some tile's last layer between two samples.
    "rectangles out of step with a thin last layer, a Weave": (
        {"height_mm": 60.0},
        {"wall_width_mm": 153, "columns": 3, "rows": 1, "design": "flat"},
        lambda **more: _woven(6.0, **more),
    ),
    # The same tiles, every other one standing on the edge a quarter turn on,
    # so their layers run both ways on the wall.
    "rectangles alternating, out of step, a Weave": (
        {"height_mm": 60.0},
        {"wall_width_mm": 153, "columns": 3, "rows": 1, "design": "flat", "alternate": "tiles"},
        lambda **more: _woven(6.0, **more),
    ),
    "rectangles, an Image": (
        {"height_mm": 60.0},
        {"wall_width_mm": 120, "columns": 2, "rows": 1, "design": "flat"},
        lambda **more: once(120.0, 60.0, 4.0, **more),
    ),
    "hexagons, a Weave": (
        {"height_mm": 120.0},
        {"wall_width_mm": 240, "columns": 3, "rows": 2, "design": "flat", "shape": "hexagon"},
        lambda **more: _woven(6.0, **more),
    ),
    "hexagons, an Image": (
        {"height_mm": 120.0},
        {"wall_width_mm": 240, "columns": 3, "rows": 2, "design": "flat", "shape": "hexagon"},
        lambda **more: once(240.0, 120.0, 4.0, **more),
    ),
    # An opening through the bottom middle tile and the top right tile left
    # out (requested 2026-12-08, section 13.6): the pieces round the opening
    # stand on edges of their own, and the tile left out has no print file.
    "rectangles with an opening and a tile left out, a Weave": (
        {"height_mm": 120.0},
        {
            "wall_width_mm": 240,
            "columns": 3,
            "rows": 2,
            "design": "flat",
            "openings": [
                {"kind": "box", "left": 100.0, "bottom": 15.0, "width": 30.0, "height": 25.0}
            ],
            "gaps": [[0.83, 0.75]],
        },
        lambda **more: _woven(6.0, **more),
    ),
}


def _laid(gcode: bytes) -> dict[int, list[tuple[float, float]]]:
    """Every printed point of a print file, by its layer, the lead-in left out."""

    x = y = 0.0
    laid: dict[int, list[tuple[float, float]]] = {}
    for line in gcode.decode().splitlines():
        if not line.startswith(("G0", "G1")):
            continue
        move, _, note = line.partition(";")
        words = {word[0]: float(word[1:]) for word in move.split()[1:] if word[0] in "XY"}
        to_x, to_y = words.get("X", x), words.get("Y", y)
        layer = LAYER_NOTE.search(note)
        if "kind=print" in note and layer and "role=lead_in" not in note:
            points = laid.setdefault(int(layer.group(1)), [])
            if not points or points[-1] != (x, y):
                points.append((x, y))
            points.append((to_x, to_y))
        x, y = to_x, to_y
    return laid


def _files_moved_mm(plain: bytes, skipped: bytes) -> list[float]:
    """Each layer of a tile's print file: how far Skip layers moved it."""

    before, after = _laid(plain), _laid(skipped)
    assert sorted(before) == sorted(after) == list(range(len(after)))
    # A tile whose pattern reaches out less on its first or last layers is
    # set elsewhere on the bed as a whole: the two files are laid over each
    # other first, by the corner of all they lay, where most of every layer
    # (the back and the ends) then sits on the other's.
    every = {
        name: np.concatenate([np.array(layer) for layer in laid.values()])
        for name, laid in (("before", before), ("after", after))
    }
    shift = every["before"].min(axis=0) - every["after"].min(axis=0)

    def spread(by: np.ndarray) -> float:
        return float(
            np.median(
                [
                    np.median(
                        shapely.distance(
                            shapely.points(np.array(after[k]) + by), LineString(before[k])
                        )
                    )
                    for k in before
                ]
            )
        )

    if spread(shift) < spread(np.zeros(2)):
        after = {k: [(x + shift[0], y + shift[1]) for x, y in layer] for k, layer in after.items()}

    def apart(one: list[tuple[float, float]], other: list[tuple[float, float]]) -> float:
        return float(shapely.distance(shapely.points(np.array(one)), LineString(other)).max())

    # Measured both ways: a short stretch moved between two that are not is
    # nearer the other line's unmoved ends than it moved.
    return [max(apart(after[k], before[k]), apart(before[k], after[k])) for k in range(len(after))]


def _files_moved(plain: bytes, skipped: bytes) -> list[bool]:
    """Each layer of a tile's print file: whether Skip layers moved it."""

    return [moved > MOVED_MM for moved in _files_moved_mm(plain, skipped)]


def _part_of(answer: dict[str, Any]) -> dict[str, Any]:
    part = answer["part"]
    shape = (part["rows"], part["columns"])
    heights = np.frombuffer(base64.b64decode(part["heights"]), "<f4").reshape(shape)
    joint = np.frombuffer(base64.b64decode(part["joint"]), "u1").reshape(shape).astype(bool)
    return {**part, "heights": heights, "joint": joint}


def _parts_moved(
    plan: rt.WallPlan,
    plain: dict[str, Any],
    skipped: dict[str, Any],
    counts: dict[str, int] | None = None,
) -> dict[str, list[bool]]:
    """Each layer of each tile the part holds: whether Skip layers moved it.
    ``counts`` are how many layers each tile's print file has: a sliver of a
    tile above its last layer shows that layer."""

    across = (plain["x_mm"] + (np.arange(plain["columns"]) + 0.5) * plain["cell_mm"][0]) * plan.grow
    up = (plain["y_mm"] + (np.arange(plain["rows"]) + 0.5) * plain["cell_mm"][1]) * plan.grow
    u, v = np.meshgrid(across, up)
    moved = np.abs(skipped["heights"] - plain["heights"])
    tiles = rt.wall_tiles(plan)
    found = {}
    for index in plain["inside"]:
        tile = tiles[index]
        on = _inside(tile, u, v) & ~plain["joint"]
        _along, rise = tile_to_print(tile, u[on], v[on])
        layer = np.floor(rise / plan.job.layer_mm).astype(int)
        if counts is not None:
            layer = np.minimum(layer, counts[tile.name] - 1)
        found[tile.name] = [
            bool((moved[on][layer == k] > MOVED_MM).any()) for k in range(int(layer.max()) + 1)
        ]
    return found


def _rise(tile: rt.Tile) -> float:
    """How far a tile rises as it prints, read off its corners."""

    left, bottom, width, height = tile.box
    _along, rise = tile_to_print(
        tile,
        np.array([left, left + width, left, left + width]),
        np.array([bottom, bottom, bottom + height, bottom + height]),
    )
    return float(np.max(rise))


def _read(moves: list[bool]) -> str:
    return "".join("s" if each else "=" for each in moves)


@pytest.mark.parametrize("wall", list(WALLS))
def test_a_part_shows_skip_layers_on_the_layers_each_print_file_skips(
    wall: str, tmp_path: Path
) -> None:
    blank, job, laid_with = WALLS[wall]
    bodies = {
        name: {"blank": blank, "job": job, "pattern": laid_with(**more)}
        for name, more in (("plain", {}), ("skipped", SKIP))
    }
    studio = tw.Tessellations(print_file=wall_tile_print_file)
    files: dict[str, dict[str, bytes]] = {}
    for name, body in bodies.items():
        asked = copy.deepcopy(MESH_MODE_ASKS)
        asked["path"]["pattern"] = copy.deepcopy(body["pattern"])
        folder = tmp_path / name
        status = saved(studio, body, asked, folder)
        assert status["state"] == "finished", status
        files[name] = {
            TILE_NAME.search(path.stem).group(0): path.read_bytes()
            for path in folder.rglob("*.gcode")
        }
    _relief, plan, problems, _pattern = studio._planned(bodies["plain"])
    assert not problems
    whole = {
        "x_mm": 0.0,
        "y_mm": 0.0,
        "w_mm": plan.fired(plan.wall_w),
        "h_mm": plan.fired(plan.wall_h),
    }
    parts = {
        name: _part_of(studio.surface({**body, "picture": True, "part": whole}))
        for name, body in bodies.items()
    }
    # One row to each printed layer, the wall's layer fired, whichever way
    # its layers run; two where a tile's last layer would fall between rows.
    layer = plan.fired(plan.job.layer_mm)
    stack = rt.part_stack(plan)
    cells = parts["plain"]["cell_mm"]
    for way in {"u": [0], "v": [1], None: [0, 1]}[stack]:
        assert min(abs(cells[way] - layer), abs(cells[way] - layer / 2)) < 1e-6
    across = cells[0 if stack == "u" else 1]
    printed = {
        name: _files_moved(files["plain"][name], files["skipped"][name]) for name in files["plain"]
    }
    counts = {name: len(moves) for name, moves in printed.items()}
    shown = _parts_moved(plan, parts["plain"], parts["skipped"], counts)
    assert sorted(shown) == sorted(printed)
    # Every layer of every tile shows, its last one too, as its print file lays it.
    for name, moves in printed.items():
        assert _read(shown[name]) == _read(moves), name
    if wall.startswith("rectangles out of step"):
        tiles = rt.wall_tiles(plan)
        assert all(_rise(tile) < counts[tile.name] * plan.job.layer_mm for tile in tiles), (
            "each tile's last layer is laid over less than a layer of it"
        )
        assert abs(across - layer / 2) < 1e-6


@pytest.mark.parametrize(
    "wall",
    [
        "rectangles on their right edge, a Weave",
        "rectangles on their bottom edge, a Weave",
        "hexagons, a Weave",
        "hexagons, an Image",
    ],
)
def test_a_part_shows_skip_layers_counted_along_the_wall_where_each_print_file_lays_them(
    wall: str, tmp_path: Path
) -> None:
    """Skip layers counted along the wall (requested 2026-12-10): each tile's
    print file skips the wall's layers it crosses, not its own, and the
    zoomed view shows every layer of every tile as its print file lays it."""

    blank, job, laid_with = WALLS[wall]
    if "bottom edge" in wall:
        # Two rows, so the top row stands above the wall's bottom and counts
        # on from the row below it.
        blank, job = {"height_mm": 120.0}, {**job, "rows": 2}
    key = "image_skips" if wall.endswith("an Image") else "weave_skips"
    bodies = {
        name: {"blank": blank, "job": {**job, **skips}, "pattern": laid_with(**more)}
        for name, more, skips in (
            ("plain", {}, {}),
            ("own", SKIP, {}),
            ("skipped", SKIP, {key: ["wall"]}),
        )
    }
    studio = tw.Tessellations(print_file=wall_tile_print_file)
    files: dict[str, dict[str, bytes]] = {}
    for name, body in bodies.items():
        asked = copy.deepcopy(MESH_MODE_ASKS)
        asked["path"]["pattern"] = copy.deepcopy(body["pattern"])
        folder = tmp_path / name
        status = saved(studio, body, asked, folder)
        assert status["state"] == "finished", status
        files[name] = {
            TILE_NAME.search(path.stem).group(0): path.read_bytes()
            for path in folder.rglob("*.gcode")
        }
    _relief, plan, problems, _pattern = studio._planned(bodies["plain"])
    assert not problems
    whole = {
        "x_mm": 0.0,
        "y_mm": 0.0,
        "w_mm": plan.fired(plan.wall_w),
        "h_mm": plan.fired(plan.wall_h),
    }
    parts = {
        name: _part_of(studio.surface({**body, "picture": True, "part": whole}))
        for name, body in bodies.items()
        if name != "own"
    }
    printed = {
        name: _files_moved(files["plain"][name], files["skipped"][name]) for name in files["plain"]
    }
    own = {name: _files_moved(files["plain"][name], files["own"][name]) for name in files["plain"]}
    counts = {name: len(moves) for name, moves in printed.items()}
    shown = _parts_moved(plan, parts["plain"], parts["skipped"], counts)
    assert sorted(shown) == sorted(printed)
    for name, moves in printed.items():
        assert _read(shown[name]) == _read(moves), name
    # Counted along the wall, some tile skips other layers than its own count.
    assert any(_read(printed[name]) != _read(own[name]) for name in printed)


# Tiles in steps of size standing on their top edge, and a few of them in
# view: the part grows to hold the tiles the view touches whole, and so holds
# smaller tiles the view never touched, whose layers start elsewhere. Each
# share is of the wall's width or height.
IN_VIEW = {
    "blank": {"height_mm": 150.0},
    "job": {
        "wall_width_mm": 300,
        "columns": 3,
        "rows": 2,
        "design": "flat",
        "stand_on": "top",
        "tile_sizes": "steps",
        "grow_point": [0.6, 0.4, 0.3],
    },
    "boxes": [(0.555, 0.037, 0.315, 0.179), (0.484, 0.308, 0.327, 0.070)],
}


def test_a_part_of_a_few_tiles_shows_every_layer_of_every_tile_it_holds(tmp_path: Path) -> None:
    bodies = {
        name: {"blank": IN_VIEW["blank"], "job": IN_VIEW["job"], "pattern": _woven(6.0, **more)}
        for name, more in (("plain", {}), ("skipped", SKIP))
    }
    studio = tw.Tessellations(print_file=wall_tile_print_file)
    files: dict[str, dict[str, bytes]] = {}
    for name, body in bodies.items():
        asked = copy.deepcopy(MESH_MODE_ASKS)
        asked["path"]["pattern"] = copy.deepcopy(body["pattern"])
        folder = tmp_path / name
        status = saved(studio, body, asked, folder)
        assert status["state"] == "finished", status
        files[name] = {
            TILE_NAME.search(path.stem).group(0): path.read_bytes()
            for path in folder.rglob("*.gcode")
        }
    _relief, plan, problems, _pattern = studio._planned(bodies["plain"])
    assert not problems
    tiles = rt.wall_tiles(plan)
    wide, tall = plan.fired(plan.wall_w), plan.fired(plan.wall_h)
    printed = {
        name: _files_moved_mm(files["plain"][name], files["skipped"][name])
        for name in files["plain"]
    }
    counts = {name: len(moves) for name, moves in printed.items()}
    for share in IN_VIEW["boxes"]:
        box = [share[0] * wide, share[1] * tall, share[2] * wide, share[3] * tall]
        asked_for = dict(zip(("x_mm", "y_mm", "w_mm", "h_mm"), box, strict=True))
        parts = {
            name: _part_of(studio.surface({**body, "part": asked_for}))
            for name, body in bodies.items()
        }
        # The part holds tiles the box never touched.
        left, bottom, right, top = (
            side * plan.grow for side in (*box[:2], *np.add(box[:2], box[2:]))
        )
        touched = {
            index
            for index, tile in enumerate(tiles)
            if tile.box[0] < right
            and tile.box[0] + tile.box[2] > left
            and tile.box[1] < top
            and tile.box[1] + tile.box[3] > bottom
        }
        assert set(parts["plain"]["inside"]) - touched, share
        # Every layer of every tile it holds has a sample, its first and its
        # last too, and shows Skip layers as the tile's print file lays them.
        # A layer its print file moves by about the line drawn between moved
        # and still is left out: the print file's coil and the part's samples
        # are measured at places of their own.
        part = parts["plain"]
        across = (
            part["x_mm"] + (np.arange(part["columns"]) + 0.5) * part["cell_mm"][0]
        ) * plan.grow
        up = (part["y_mm"] + (np.arange(part["rows"]) + 0.5) * part["cell_mm"][1]) * plan.grow
        u, v = np.meshgrid(across, up)
        moved = np.abs(parts["skipped"]["heights"] - part["heights"])
        for index in part["inside"]:
            tile = tiles[index]
            on = _inside(tile, u, v) & ~part["joint"]
            _along, rise = tile_to_print(tile, u[on], v[on])
            last = counts[tile.name] - 1
            layer = np.minimum(np.floor(rise / plan.job.layer_mm), last).astype(int)
            assert set(layer.tolist()) == set(range(last + 1)), (share, tile.name)
            for k, by in enumerate(printed[tile.name]):
                shown = float(moved[on][layer == k].max())
                if by > 2 * MOVED_MM:
                    assert shown > MOVED_MM, (share, tile.name, k, by, shown)
                elif by < MOVED_MM / 5:
                    assert shown < MOVED_MM / 5, (share, tile.name, k, by, shown)


# Walls whose Weaves and Images are laid tile by tile (requested 2026-12-09:
# each Weave and Image across the wall or the same on every tile, and a tile
# with settings of its own): each with the one tile given Skip layers of its
# own, and the parts of it asked for, as shares of the wall's width and
# height. An Image 30 mm square laid once is the same on every tile, so it
# lies on tiles it would miss laid across the wall; the tile with its own
# Skip layers is one of those, and not the first of its row.
PER_TILE = {
    "rectangles, an Image the same on every tile": (
        {"height_mm": 60.0},
        {"wall_width_mm": 180, "columns": 3, "rows": 1, "design": "flat", "image_lays": ["same"]},
        lambda: once(30.0, 30.0, 4.0),
        ("r01c03", "images"),
        [(0.0, 0.0, 1.0, 1.0), (0.45, 0.2, 0.4, 0.5)],
    ),
    "rectangles on their bottom edge, an Image the same on every tile": (
        {"height_mm": 60.0},
        {
            "wall_width_mm": 180,
            "columns": 3,
            "rows": 1,
            "design": "flat",
            "stand_on": "bottom",
            "image_lays": ["same"],
        },
        lambda: once(30.0, 30.0, 4.0),
        ("r01c03", "images"),
        [(0.0, 0.0, 1.0, 1.0), (0.45, 0.2, 0.4, 0.5)],
    ),
    "rectangles on their right edge, an Image the same on every tile": (
        {"height_mm": 60.0},
        {
            "wall_width_mm": 180,
            "columns": 3,
            "rows": 1,
            "design": "flat",
            "stand_on": "right",
            "image_lays": ["same"],
        },
        lambda: once(30.0, 30.0, 4.0),
        ("r01c02", "images"),
        [(0.0, 0.0, 1.0, 1.0), (0.3, 0.2, 0.4, 0.5)],
    ),
    "rectangles on their top edge, an Image the same on every tile": (
        {"height_mm": 60.0},
        {
            "wall_width_mm": 180,
            "columns": 3,
            "rows": 1,
            "design": "flat",
            "stand_on": "top",
            "image_lays": ["same"],
        },
        lambda: once(30.0, 30.0, 4.0),
        ("r01c03", "images"),
        [(0.0, 0.0, 1.0, 1.0), (0.45, 0.2, 0.4, 0.5)],
    ),
    # The wall's Image the same on every tile and the tile with Skip layers
    # of its own laying it across the wall for itself alone, in both walls.
    "rectangles, an Image the same on every tile but across on one": (
        {"height_mm": 60.0},
        {
            "wall_width_mm": 180,
            "columns": 3,
            "rows": 1,
            "design": "flat",
            "image_lays": ["same"],
            "tile_settings": {"r01c02": {"images": [{"lay": "across"}]}},
        },
        lambda: once(30.0, 30.0, 4.0),
        ("r01c02", "images"),
        [(0.0, 0.0, 1.0, 1.0), (0.3, 0.2, 0.4, 0.5)],
    ),
    "hexagons, a Weave the same on every tile": (
        {"height_mm": 120.0},
        {
            "wall_width_mm": 240,
            "columns": 3,
            "rows": 2,
            "design": "flat",
            "shape": "hexagon",
            "weave_lays": ["same"],
        },
        lambda: _woven(6.0),
        ("r02c03", "weaves"),
        [(0.0, 0.0, 1.0, 1.0)],
    ),
    "rectangles with an opening and a tile left out, an Image the same on every tile": (
        {"height_mm": 120.0},
        {
            "wall_width_mm": 240,
            "columns": 3,
            "rows": 2,
            "design": "flat",
            "image_lays": ["same"],
            "openings": [{"kind": "box", "left": 95, "bottom": 70, "width": 30, "height": 30}],
            "gaps": [[0.85, 0.25]],
        },
        lambda: once(30.0, 30.0, 4.0),
        ("r02c03", "images"),
        [(0.0, 0.0, 1.0, 1.0), (0.6, 0.6, 0.3, 0.3)],
    ),
}


def _saved_by_tile(
    studio: tw.Tessellations, body: dict[str, Any], folder: Path
) -> dict[str, bytes]:
    """Each tile's print file, by its name, from a save of the wall: tiles
    that print the same share one file."""

    asked = copy.deepcopy(MESH_MODE_ASKS)
    asked["path"]["pattern"] = copy.deepcopy(body["pattern"])
    started = studio.start_export(
        {**body, "folder": str(folder), "file_type": "obj", "print_files": asked}
    )
    status = once_done(studio, started["export_id"])
    assert status["state"] == "finished", status
    written = Path(started["folder"])
    found: dict[str, bytes] = {}
    for group in status.get("groups") or []:
        content = (written / group["print_file"]).read_bytes()
        found.update(dict.fromkeys(group["tiles"], content))
    if not found:
        found = {
            TILE_NAME.search(path.stem).group(0): path.read_bytes()
            for path in written.rglob("*.gcode")
        }
    return found


def once_done(studio: tw.Tessellations, export_id: str) -> dict[str, Any]:
    while True:
        status = studio.export_status(export_id)
        if status["state"] != "running":
            return status
        time.sleep(0.2)


@pytest.mark.parametrize("wall", list(PER_TILE))
def test_a_part_of_a_wall_laid_tile_by_tile_shows_each_tile_as_its_print_file(
    wall: str, tmp_path: Path
) -> None:
    """Up close each tile shows its own Weaves and Images, laid as its print
    file lays them: one the same on every tile in its pattern cell, and a
    tile's own settings on it alone (requested 2026-12-09).  Before
    2026-12-09 the part laid every tile with the wall's own pattern across
    the wall, so a tile's own Skip layers never showed up close, nor an Image
    the same on every tile on the tiles it misses laid across."""

    blank, job, laid_with, (own_tile, kind), boxes = PER_TILE[wall]
    plain = {"blank": blank, "job": job, "pattern": laid_with()}
    skipped = copy.deepcopy(plain)
    own = skipped["job"].setdefault("tile_settings", {}).setdefault(own_tile, {})
    own[kind] = [{**(own.get(kind) or [{}])[0], **SKIP}]
    bodies = {"plain": plain, "skipped": skipped}
    studio = tw.Tessellations(print_file=wall_tile_print_file)
    files = {name: _saved_by_tile(studio, body, tmp_path / name) for name, body in bodies.items()}
    _relief, plan, problems, _pattern = studio._planned(skipped)
    assert not problems and plan.laying is not None
    tiles = rt.wall_tiles(plan)
    assert sorted(files["plain"]) == sorted(files["skipped"]) == sorted(t.name for t in tiles)
    printed = {
        name: _files_moved_mm(files["plain"][name], files["skipped"][name])
        for name in files["plain"]
    }
    counts = {name: len(moves) for name, moves in printed.items()}
    # Only the tile with Skip layers of its own prints differently, and it
    # does on some of its layers.
    moved_tiles = sorted(name for name, by in printed.items() if max(by) > 2 * MOVED_MM)
    assert moved_tiles == [own_tile]
    wide, tall = plan.fired(plan.wall_w), plan.fired(plan.wall_h)
    for share in boxes:
        box = [share[0] * wide, share[1] * tall, share[2] * wide, share[3] * tall]
        asked_for = dict(zip(("x_mm", "y_mm", "w_mm", "h_mm"), box, strict=True))
        parts = {
            name: _part_of(studio.surface({**body, "part": asked_for}))
            for name, body in bodies.items()
        }
        part = parts["plain"]
        held = {tiles[index].name for index in part["inside"]}
        assert own_tile in held, share
        across = (
            part["x_mm"] + (np.arange(part["columns"]) + 0.5) * part["cell_mm"][0]
        ) * plan.grow
        up = (part["y_mm"] + (np.arange(part["rows"]) + 0.5) * part["cell_mm"][1]) * plan.grow
        u, v = np.meshgrid(across, up)
        moved = np.abs(parts["skipped"]["heights"] - part["heights"])
        for index in part["inside"]:
            tile = tiles[index]
            on = _inside(tile, u, v) & ~part["joint"]
            _along, rise = tile_to_print(tile, u[on], v[on])
            last = counts[tile.name] - 1
            layer = np.minimum(np.floor(rise / plan.job.layer_mm), last).astype(int)
            for k, by in enumerate(printed[tile.name]):
                if not (layer == k).any():
                    continue
                shown = float(moved[on][layer == k].max())
                if by > 2 * MOVED_MM:
                    assert shown > MOVED_MM, (share, tile.name, k, by, shown)
                elif by < MOVED_MM / 5:
                    assert shown < MOVED_MM / 5, (share, tile.name, k, by, shown)


FOUR_FOOT = {
    "blank": {"height_mm": 406.4},
    "job": {"wall_width_mm": 1219.2, "columns": 14, "rows": 5, "design": "flat"},
    "pattern": _woven(4.0, **SKIP),
}


def _png_size(data_url: str) -> tuple[int, int]:
    png = base64.b64decode(data_url.split(",", 1)[1])
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", png[16:24])


def test_a_part_of_a_four_foot_wall_keeps_to_the_budget() -> None:
    studio = tw.Tessellations()
    _relief, plan, problems, _pattern = studio._planned(FOUR_FOOT)
    assert not problems
    wide, tall = plan.fired(plan.wall_w), plan.fired(plan.wall_h)
    layer = plan.fired(plan.job.layer_mm)
    coil = plan.fired(plan.job.coil_mm)
    tiles = rt.wall_tiles(plan)

    def asked(box: tuple[float, float, float, float], **more: Any) -> dict[str, Any]:
        x, y, w, h = box
        answer = studio.surface(
            {**FOUR_FOOT, "part": {"x_mm": x, "y_mm": y, "w_mm": w, "h_mm": h, **more}}
        )
        assert answer["ok"] is True and not answer["problems"]
        return answer["part"]

    # The whole wall at one row to a layer is more than the 3D view's
    # budget: it is cut down about the place asked for.
    focus = [0.8 * wide, 0.3 * tall]
    part = asked((0.0, 0.0, wide, tall), focus_mm=focus)
    assert part["columns"] * part["rows"] <= tw.SURFACE_CELLS
    assert part["width_mm"] < wide
    assert part["x_mm"] <= focus[0] <= part["x_mm"] + part["width_mm"]
    assert part["y_mm"] <= focus[1] <= part["y_mm"] + part["height_mm"]
    # A layer to a row, a coil or finer along the layers.
    cells = sorted(part["cell_mm"])
    assert abs(part["layer_mm"] - layer) < 1e-9
    assert abs(max(cells) - layer) < 1e-6 or abs(min(cells) - layer) < 1e-6
    assert max(cells) <= max(layer, coil) + 1e-6

    # A few tiles in view: each tile the part holds is whole in it, and every
    # tile the box touches is held.
    box = (0.30 * wide, 0.30 * tall, 0.12 * wide, 0.25 * tall)
    part = asked(box)
    assert part["columns"] * part["rows"] <= tw.SURFACE_CELLS
    assert part["inside"]
    for index in part["inside"]:
        left, bottom, w, h = (plan.fired(side) for side in tiles[index].box)
        assert part["x_mm"] - 1e-6 <= left and left + w <= part["x_mm"] + part["width_mm"] + 1e-6
        assert (
            part["y_mm"] - 1e-6 <= bottom and bottom + h <= part["y_mm"] + part["height_mm"] + 1e-6
        )
    assert part["heights"] is not None and part["picture"] is None

    # The flat view's picture of the whole wall up close holds to the
    # picture's own budget, its pixels the part's samples.
    part = asked((0.0, 0.0, wide, tall), picture=True)
    assert part["heights"] is None and part["joint"] is None
    assert part["columns"] * part["rows"] <= tw.PICTURE_CELLS
    assert part["picture_size"] == [part["columns"], part["rows"]]
    assert _png_size(part["picture"]) == (part["columns"], part["rows"])


# Walls big enough to be cut down to the budget, whose tiles each end in a
# last layer laid over half a layer or more of tile, a joint apart, so their
# layers are out of step: every tile standing one way, and every other tile
# a quarter turn on, so the layers run both ways.
THIN_TOPPED = {
    "one way": {
        "blank": {"height_mm": 350.0},
        "job": {"wall_width_mm": 700, "columns": 8, "rows": 4, "design": "flat"},
        "pattern": _woven(4.0, **SKIP),
    },
    "both ways": {
        "blank": {"height_mm": 350.0},
        "job": {
            "wall_width_mm": 700,
            "columns": 8,
            "rows": 4,
            "design": "flat",
            "alternate": "tiles",
        },
        "pattern": _woven(4.0, **SKIP),
    },
}


@pytest.mark.parametrize("ways", list(THIN_TOPPED))
def test_a_part_of_a_big_wall_shows_every_last_layer_within_the_budget(ways: str) -> None:
    body = THIN_TOPPED[ways]
    studio = tw.Tessellations()
    _relief, plan, problems, _pattern = studio._planned(body)
    assert not problems
    layer = plan.job.layer_mm
    tiles = rt.wall_tiles(plan)
    wide, tall = plan.fired(plan.wall_w), plan.fired(plan.wall_h)
    rises = {tile.name: printed_rise(plan, tile) for tile in tiles}
    layers = {name: rt.print_layers(rise, layer) for name, rise in rises.items()}
    # Every tile prints a last layer over less than a whole layer of it.
    assert all(layers[name] * layer > rise + 1e-6 for name, rise in rises.items())
    for picture, budget in ((False, tw.SURFACE_CELLS), (True, tw.PICTURE_CELLS)):
        answer = studio.surface(
            {
                **body,
                "part": {
                    "x_mm": 0.0,
                    "y_mm": 0.0,
                    "w_mm": wide,
                    "h_mm": tall,
                    "focus_mm": [0.4 * wide, 0.5 * tall],
                    "picture": picture,
                },
            }
        )
        assert answer["ok"] is True and not answer["problems"]
        part = answer["part"]
        assert part["columns"] * part["rows"] <= budget
        if ways == "one way":
            # Half a layer apart across the layers.
            assert part["cell_mm"][0] == pytest.approx(plan.fired(layer) / 2)
        assert part["inside"]
        step_u, step_v = part["cell_mm"]
        across = (part["x_mm"] + (np.arange(part["columns"]) + 0.5) * step_u) * plan.grow
        up = (part["y_mm"] + (np.arange(part["rows"]) + 0.5) * step_v) * plan.grow
        u, v = np.meshgrid(across, up)
        for index in part["inside"]:
            tile = tiles[index]
            on = _inside(tile, u, v)
            _along, rise = tile_to_print(tile, u[on], v[on])
            last = layers[tile.name] - 1
            seen = set(np.minimum(np.floor(rise / layer), last).astype(int).tolist())
            assert seen == set(range(layers[tile.name])), tile.name
        if not picture:
            # The 3D view's part is cut down about the place asked for.
            assert part["width_mm"] < wide
            assert part["x_mm"] <= 0.4 * wide <= part["x_mm"] + part["width_mm"]


def test_a_part_of_a_wall_of_big_tiles_holds_the_tile_looked_at_whole() -> None:
    # Two tiles, each as many samples as nearly half the 3D view's budget:
    # the part is cut down to the whole tile looked at, never across both.
    body = {
        "blank": {"height_mm": 350.0},
        "job": {"wall_width_mm": 1303, "columns": 2, "rows": 1, "design": "flat"},
        "pattern": _woven(4.0, **SKIP),
    }
    studio = tw.Tessellations()
    _relief, plan, problems, _pattern = studio._planned(body)
    assert not problems
    wide, tall = plan.fired(plan.wall_w), plan.fired(plan.wall_h)
    for share, tile in ((0.25, 0), (0.75, 1)):
        answer = studio.surface(
            {
                **body,
                "part": {
                    "x_mm": 0.0,
                    "y_mm": 0.0,
                    "w_mm": wide,
                    "h_mm": tall,
                    "focus_mm": [share * wide, 0.5 * tall],
                },
            }
        )
        part = answer["part"]
        assert part["columns"] * part["rows"] <= tw.SURFACE_CELLS
        assert part["inside"] == [tile]


def _on_tile(part: dict[str, Any], tile: rt.Tile) -> np.ndarray:
    """Which samples of a part, as :func:`rt.wall_part` gives it, lie on ``tile``."""

    (left, bottom), (step_u, step_v) = part["origin"], part["step"]
    rows, columns = part["heights"].shape
    u, v = np.meshgrid(
        left + (np.arange(columns) + 0.5) * step_u, bottom + (np.arange(rows) + 0.5) * step_v
    )
    return _inside(tile, u, v) & ~part["joint"]


@pytest.mark.parametrize(
    ("shape", "edge"), [("rectangle", "left"), ("rectangle", "bottom"), ("hexagon", "left")]
)
def test_a_part_lays_the_weaves_and_images_tile_by_tile_as_the_wall_does(
    shape: str, edge: str
) -> None:
    """Up close, a wall laid the same on every tile (requested 2026-12-08), or
    with a tile of its own (requested 2026-12-09), shows each tile as its
    print file lays it, as the whole wall's picture does: a tile with its
    Weaves switched off is plain, and an Image laid once on each tile shows
    alike on every tile that shares one print file.  The part had laid the
    pattern across the wall, as on a wall laid across."""

    from test_tessellations_same_pattern import two_weaves, wall, with_image

    studio = tw.Tessellations()
    off = "r02c04"
    asked = wall(360, 150, 6, 3, shape=shape, stand_on=edge)
    asked["job"]["tile_settings"] = {off: {"weaves": [{"wave_on": False}, {"wave_on": False}]}}
    _relief, plan, problems, pattern = studio._planned({**asked, "pattern": two_weaves(3.0)})
    assert not problems, problems
    tiles = {tile.name: tile for tile in rt.wall_tiles(plan)}
    for name, woven_here in ((off, False), ("r01c01", True)):
        tile = tiles[name]
        left, bottom, width, height = tile.box
        box = (left + 2.0, bottom + 2.0, left + width - 2.0, bottom + height - 2.0)
        shown = rt.wall_part(plan, box, max_cells=tw.SURFACE_CELLS, pattern=pattern)
        plain = rt.wall_part(plan, box, max_cells=tw.SURFACE_CELLS, pattern=None)
        on = _on_tile(shown, tile)
        assert on.sum() > 100, name
        moved = float(np.abs(shown["heights"] - plain["heights"])[on].max())
        assert (moved > 1.0) is woven_here, (name, moved)

    from clayline.same_pattern import predicted_groups

    asked = wall(360, 150, 6, 3, shape=shape, stand_on=edge)
    image = with_image(placement="once", width_mm=30.0, height_mm=30.0)
    _relief, plan, problems, pattern = studio._planned({**asked, "pattern": image})
    assert not problems, problems
    tiles = {tile.name: tile for tile in rt.wall_tiles(plan)}
    group = next(group for group in predicted_groups(plan) if "r02c03" in group)
    assert len(group) > 1
    seen = []
    for name in group:
        tile = tiles[name]
        left, bottom, width, height = tile.box
        box = (left + 2.0, bottom + 2.0, left + width - 2.0, bottom + height - 2.0)
        shown = rt.wall_part(plan, box, max_cells=tw.SURFACE_CELLS, pattern=pattern)
        seen.append(np.sort(shown["heights"][_on_tile(shown, tile)]))
    for name, heights in zip(group, seen, strict=True):
        # The Image stands out of every tile, and the same on each.  A part
        # of one rectangle holds it alone, sampled at the same places in it;
        # a hexagon's holds its neighbours too, sampled where they fall.
        assert float(np.ptp(heights)) > 0.5, name
        assert heights[[0, -1]] == pytest.approx(seen[0][[0, -1]], abs=1e-6), name
        if shape == "rectangle":
            assert heights.shape == seen[0].shape, name
            assert float(np.abs(heights - seen[0]).max()) < 1e-6, name


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]


def _skipped_weave(amplitude: float) -> dict[str, Any]:
    return _woven(amplitude, layer_skip_enabled=True, layer_skip_on=2, layer_skip_off=2)


# Each wall's 3D answer and flat picture, taken from the code before parts
# were added (71cc8c2): a wall's own answers never change.  The four-foot
# wall's two were taken again on 2026-12-10, when a picture coarser than half
# a layer began to show each sample's layers averaged; read between two
# layers alone, as before, it gives the old two exactly.
PINNED = {
    "four-foot weave": (
        {"height_mm": 406.4},
        {"wall_width_mm": 1219.2, "columns": 14, "rows": 5, "design": "flat"},
        lambda: _skipped_weave(4.0),
        ("b0a8008ab8b6bbf45bb6", "55a035496cad16a4c68b"),
    ),
    "hexagon weave": (
        {"height_mm": 120.0},
        {"wall_width_mm": 240, "columns": 3, "rows": 2, "design": "flat", "shape": "hexagon"},
        lambda: _skipped_weave(6.0),
        ("43b97af30b5d5f0308fc", "8b6068d06363a08e3051"),
    ),
    "rectangle image": (
        {"height_mm": 60.0},
        {"wall_width_mm": 120, "columns": 2, "rows": 1, "design": "flat"},
        lambda: once(120.0, 60.0, 4.0, layer_skip_enabled=True, layer_skip_on=2, layer_skip_off=2),
        ("aa67d8360e2fe7571e2c", "61d59e0019c3fbcb20b1"),
    ),
}


@pytest.mark.parametrize("wall", list(PINNED))
def test_the_whole_walls_answers_are_as_they_were(wall: str) -> None:
    blank, job, pattern, (surface_pin, picture_pin) = PINNED[wall]
    client = TestClient(create_app())
    body = {"blank": blank, "job": job, "pattern": pattern(), "picture": True}
    surface = client.post(SURFACE, json=body).json()
    assert surface["ok"], surface["problems"]
    assert "part" not in surface
    plan = client.post(PLAN, json=body).json()
    assert plan["ok"], plan["problems"]
    assert (_digest(json.dumps(surface, sort_keys=True)), _digest(plan["picture"])) == (
        surface_pin,
        picture_pin,
    )


def test_the_route_answers_a_part_and_refuses_one_it_cannot_read() -> None:
    client = TestClient(create_app())
    body = {
        "blank": {"height_mm": 60.0},
        "job": {"wall_width_mm": 120, "columns": 2, "rows": 1, "design": "flat"},
        "pattern": _woven(6.0, **SKIP),
    }
    answer = client.post(
        SURFACE, json={**body, "part": {"x_mm": 10, "y_mm": 5, "w_mm": 30, "h_mm": 20}}
    )
    assert answer.status_code == 200, answer.text
    part = answer.json()["part"]
    # The tile the box touches is held whole: the left one, from the wall's
    # bottom left, all its height.
    assert part["inside"] == [0]
    assert part["x_mm"] == pytest.approx(0.0, abs=1e-6) and part["y_mm"] == pytest.approx(
        0.0, abs=1e-6
    )
    for broken in (
        {"x_mm": 10, "y_mm": 5, "w_mm": 0, "h_mm": 20},
        {"x_mm": "left", "y_mm": 5, "w_mm": 30, "h_mm": 20},
        {"x_mm": 10, "y_mm": 5, "w_mm": 30, "h_mm": 20, "focus_mm": [1]},
        {"x_mm": 10, "y_mm": 5, "w_mm": 30, "h_mm": 20, "picture": "yes"},
        "the middle",
    ):
        refused = client.post(SURFACE, json={**body, "part": broken})
        assert refused.status_code == 400, broken
        assert refused.json()["detail"]["code"] == tw.PART_UNREADABLE


# The 3D view stands in here: it keeps the page's `looked` and what it is
# handed. A layer of the small wall is about 1.3 mm fired, so a look of a
# tenth of a millimetre a pixel draws it some 13 pixels tall: up close.
_NEAR = r"""
  const told = { shown: 0, parts: [] };
  window.claylineTessView3d = {
    open(host, options) {
      told.looked = options && options.looked;
      return {
        show(grid) { told.shown += 1; told.grid = grid; },
        showPart(part) {
          told.parts.push(part === null ? null : {
            x: part.x_mm, y: part.y_mm, columns: part.columns, rows: part.rows,
            samples: part.heights.length, gaps: part.joint.length,
            width: part.width_mm, height: part.height_mm, inside: part.inside,
            // Each tile placed back on the wall lands on the whole grid's own.
            placed: part.tiles.every((tile, k) => {
              const whole = told.grid.tiles[part.inside[k]];
              return Math.abs(tile.x_mm + part.x_mm - whole.x_mm) < 1e-9
                && Math.abs(tile.y_mm + part.y_mm - whole.y_mm) < 1e-9 && tile.w_mm === whole.w_mm;
            }),
          });
        },
        close() {},
      };
    },
  };
  const near = (box, mmPerPx = 0.1, facing = true) => told.looked({
    facing, box, focus: [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2], mmPerPx,
  });
  const partAsks = () => asks.filter((ask) => ask.part).map((ask) => ask.part);
"""


def test_the_3d_view_asks_for_the_part_in_view_up_close_and_lets_it_go_further_off() -> None:
    out = _run(
        _THREE_D
        + _NEAR
        + r"""
  await smallWall(2, 1);
  click("#tess3dTab");
  await settle(1000);
  out.opened = typeof told.looked === "function";
  // A look up close asks after a pause.
  near([10, 5, 60, 40]);
  await settle(100);
  out.early = partAsks().length;
  await settle(1000);
  out.asked = partAsks();
  out.parts = told.parts.slice();
  // The same look, or one inside the part shown, asks nothing more.
  near([12, 6, 58, 39]);
  await settle(1000);
  out.held = partAsks().length;
  // Looking from further off gives the whole grid's tiles back.
  near([0, 0, 160, 50], 2);
  await settle(1000);
  out.further = told.parts.slice(-1);
  // Looking along the wall asks for nothing.
  near([10, 5, 60, 40], 0.1, false);
  await settle(1000);
  out.along = partAsks().length;
  // Up close again, then a new wall: the part goes with the old grid and is
  // asked for again once the view looks at the new one.
  near([10, 5, 60, 40]);
  await settle(1000);
  const before = partAsks().length;
  type("#tessColumns", 3);
  await settle(1000);
  out.reshown = told.shown;
  near([10, 5, 60, 40]);
  await settle(1000);
  out.again = partAsks().length - before;
"""
    )
    assert out["opened"] is True
    assert out["early"] == 0
    (asked,) = out["asked"]
    assert [asked["x_mm"], asked["y_mm"], asked["w_mm"], asked["h_mm"]] == [10, 5, 50, 35]
    assert asked["focus_mm"] == [35, 22.5]
    (part,) = out["parts"]
    assert part["samples"] == part["gaps"] == part["columns"] * part["rows"]
    assert part["placed"] is True and part["inside"]
    # The part holds the box looked at.
    assert part["x"] <= 10 and part["y"] <= 5
    assert part["x"] + part["width"] >= 60 and part["y"] + part["height"] >= 40
    assert out["held"] == 1
    assert out["further"] == [None]
    assert out["along"] == 1
    assert out["reshown"] >= 2
    assert out["again"] == 1


# The wall's view stands in a box 300 wide and 150 tall here. Enlarged, its
# sheet, and the tiles' grid on it, is laid where the style puts it, as a
# browser would lay it.
_ENLARGED = r"""
  // How wide the view is laid, for the one check that wants it narrower.
  let viewWide = 300;
  const proto = Object.getPrototypeOf($("#tessWallGrid"));
  const plain = proto.getBoundingClientRect;
  const laid = () => {
    const style = $("#tessWallSheet").getAttribute("style") || "";
    const side = (name, otherwise) => {
      const found = style.match(new RegExp(`${name}: (-?[0-9.]+)%`));
      return found ? Number(found[1]) / 100 : otherwise;
    };
    const left = side("left", 0) * 300;
    const top = side("top", 0) * 150;
    const width = side("width", 1) * 300;
    const height = side("height", 1) * 150;
    return { left, top, width, height, right: left + width, bottom: top + height, x: left, y: top };
  };
  proto.getBoundingClientRect = function () {
    if (this.id === "tessWallGrid" || this.id === "tessWallSheet") return laid();
    if (this.id === "tessWallView") {
      return { left: 0, top: 0, width: viewWide, height: 150, right: viewWide, bottom: 150 };
    }
    return plain.call(this);
  };
  const wheel = (x, y, deltaY, times = 1) => {
    for (let k = 0; k < times; k += 1) {
      $("#tessWallGrid").firstElementChild.dispatchEvent(
        new Event("wheel", { bubbles: true, clientX: x, clientY: y, deltaY, deltaMode: 0 }),
      );
    }
  };
  const partAsked = () => requests
    .filter((request) => request.url.split("?")[0] === "/api/tessellations/surface")
    .map((request) => JSON.parse(request.body).part)
    .filter(Boolean);
  const sheet = () => ({
    style: $("#tessWallSheet").getAttribute("style"),
    enlarged: $("#tessWallView").classList.contains("is-enlarged"),
    part: shown("#tessWallPart"),
    src: ($("#tessWallPart").getAttribute("src") || "").slice(0, 22),
    placed: $("#tessWallPart").getAttribute("style"),
  });
"""


def test_the_wall_enlarges_round_the_pointer_and_a_click_picks_the_tile_under_it() -> None:
    out = _run(
        _ENLARGED
        + r"""
  await smallWall(2, 2);
  out.whole = sheet();
  // Whole, a click near the bottom left picks the bottom left tile.
  point("click", 10, 140);
  out.wholePick = card().name;
  // A little enlarged, not past the picture's own pixels: nothing is asked.
  // The view is laid half as wide as the picture for this, so a step of the
  // wheel stays inside them.
  const planned = await (await server(PLAN, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(bodies(PLAN).at(-1)),
  })).json();
  viewWide = planned.picture_size[0] / 2;
  wheel(300, 0, -60);
  await settle(1000);
  out.little = { sheet: sheet(), asked: partAsked().length };
  viewWide = 300;
  // Enlarged round the top right corner, which stays put.
  wheel(300, 0, -60, 6);
  out.enlarged = sheet();
  await settle(1000);
  out.asked = partAsked();
  out.shown = sheet();
  // The same place on the screen is now on the top right tile.
  point("click", 10, 140);
  out.enlargedPick = card().name;
  // A drag slides the wall, and the click that ends it picks nothing.
  point("pointerdown", 150, 75);
  point("pointermove", 250, 75);
  point("pointerup", 250, 75);
  point("click", 250, 75);
  out.slid = { sheet: sheet(), pick: card().name };
  // A double-click shows the wall whole again, and its part goes.
  $("#tessWallGrid").firstElementChild.dispatchEvent(new Event("dblclick", { bubbles: true }));
  await settle(1000);
  out.fitted = sheet();
  // Enlarged again, its part is asked for again; the wheel back out to the
  // whole wall lets it go.
  wheel(150, 75, -60, 6);
  await settle(1000);
  out.again = { asked: partAsked().length, sheet: sheet() };
  wheel(150, 75, 60, 40);
  await settle(1000);
  out.zoomedOut = { asked: partAsked().length, sheet: sheet() };
  proto.getBoundingClientRect = plain;
"""
    )
    whole = out["whole"]
    # Whole, the sheet is the wall's own box, as before.
    assert whole["style"] is None and whole["enlarged"] is False and whole["part"] is False
    assert out["wholePick"] == "Tile r01c01"
    little = out["little"]
    assert little["sheet"]["enlarged"] is True and little["asked"] == 0
    enlarged = out["enlarged"]
    sides = dict(
        (name, float(value))
        for name, value in re.findall(r"(left|top|width|height): (-?[0-9.]+)%", enlarged["style"])
    )
    # Round the top right corner: the sheet's right edge and top stay on the view's.
    assert sides["width"] == sides["height"] > 400
    assert sides["left"] + sides["width"] == pytest.approx(100, abs=0.01)
    assert sides["top"] == pytest.approx(0, abs=0.01)
    (asked,) = out["asked"]
    assert asked["picture"] is True
    # The part in view, fired, from the wall's bottom left: its top right.
    assert asked["x_mm"] + asked["w_mm"] == pytest.approx(160, abs=0.01)
    shown = out["shown"]
    assert shown["part"] is True and shown["src"] == "data:image/png;base64,"
    placed = dict(
        (name, float(value))
        for name, value in re.findall(r"(left|top|width|height): (-?[0-9.]+)%", shown["placed"])
    )
    # The part holds all of the wall in view, to the wall's top right corner.
    in_view = 100 * -sides["left"] / sides["width"]
    assert placed["left"] <= in_view + 1e-6
    # Its samples step whole layers, so it may end a little past the wall.
    assert placed["left"] + placed["width"] >= 100 - 1e-6
    assert placed["top"] <= 1e-6
    assert placed["top"] + placed["height"] >= 100 * 100 / sides["height"] - 1e-6
    assert out["enlargedPick"] == "Tile r02c02"
    slid = out["slid"]
    assert slid["sheet"]["style"] != enlarged["style"] and slid["pick"] == "Tile r02c02"
    fitted = out["fitted"]
    assert fitted["style"] is None and fitted["enlarged"] is False and fitted["part"] is False
    again = out["again"]
    assert again["asked"] == 2 and again["sheet"]["part"] is True
    zoomed_out = out["zoomedOut"]
    assert zoomed_out["asked"] == 2
    assert zoomed_out["sheet"]["style"] is None and zoomed_out["sheet"]["enlarged"] is False
    assert zoomed_out["sheet"]["part"] is False


# Where a spot of the wall, in its own millimetres from its bottom left, is
# on the screen, and the other way, as the enlarged sheet is laid; and which
# of a wall's shaped tiles holds a spot, by its outline.
_SPOTS = r"""
  const wallSize = () => wall.state().plan.facts.wall_fired;
  const onScreen = ([x, y]) => {
    const [wide, tall] = wallSize();
    const box = laid();
    return [box.left + (x / wide) * box.width, box.top + (1 - y / tall) * box.height];
  };
  const onWall = ([sx, sy]) => {
    const [wide, tall] = wallSize();
    const box = laid();
    return [((sx - box.left) / box.width) * wide, (1 - (sy - box.top) / box.height) * tall];
  };
  const tileHolding = ([x, y]) => wall.state().plan.tiles.find((tile) => {
    let inside = false;
    tile.outline_mm.forEach(([x1, y1], k) => {
      const [x2, y2] = tile.outline_mm[(k + 1) % tile.outline_mm.length];
      if ((y1 > y) !== (y2 > y) && x < ((x2 - x1) * (y - y1)) / (y2 - y1) + x1) inside = !inside;
    });
    return inside;
  });
  // Clicks over the view, each on a spot well inside a tile: which tile the
  // spot is on, and which the click picked.
  const picks = () => {
    const found = [];
    for (let sx = 15; sx < 300; sx += 30) {
      for (let sy = 12; sy < 150; sy += 25) {
        const spot = onWall([sx, sy]);
        const tile = tileHolding(spot);
        // Within a few pixels of an edge either tile may be meant.
        const reach = (3 * wallSize()[0]) / laid().width;
        const same = (other) => other && other.row === tile.row && other.column === tile.column;
        const near = (dx, dy) => !same(tileHolding([spot[0] + dx, spot[1] + dy]));
        if (!tile || near(reach, 0) || near(-reach, 0) || near(0, reach) || near(0, -reach)) {
          continue;
        }
        point("click", sx, sy);
        const chosen = wall.state().selected || {};
        found.push([tile.row, tile.column, chosen.row ?? null, chosen.column ?? null]);
      }
    }
    return found;
  };
"""


def test_a_pinch_enlarges_the_wall_round_the_fingers() -> None:
    out = _run(
        _ENLARGED
        + r"""
  await smallWall(2, 2);
  const grid = $("#tessWallGrid").firstElementChild;
  const gesture = (type, scale) => grid.dispatchEvent(
    new Event(type, { bubbles: true, cancelable: true, clientX: 225, clientY: 112.5, scale }),
  );
  const sides = () => Object.fromEntries(
    [...(sheet().style || "").matchAll(/(left|top|width|height): (-?[0-9.]+)%/g)]
      .map(([, name, value]) => [name, Number(value)]),
  );
  // A pinch as Safari sends it, three quarters across and down the view.
  gesture("gesturestart", 1);
  gesture("gesturechange", 2);
  out.twice = sides();
  gesture("gesturechange", 3);
  out.thrice = sides();
  // The wheel Safari sends beside it is left alone while the pinch lasts.
  const pinchWheel = () => grid.dispatchEvent(new Event("wheel", {
    bubbles: true, cancelable: true, clientX: 225, clientY: 112.5, deltaY: -40, ctrlKey: true,
  }));
  pinchWheel();
  out.during = sides();
  gesture("gestureend", 3);
  // A pinch that comes as the wheel with Control held, as other browsers send it.
  pinchWheel();
  out.after = sides();
  proto.getBoundingClientRect = plain;
"""
    )
    # The place under the fingers stays put: three quarters across and down.
    for name, scale in (("twice", 2), ("thrice", 3)):
        sides = out[name]
        assert sides["width"] == pytest.approx(100 * scale) == pytest.approx(sides["height"])
        assert sides["left"] == pytest.approx(75 - 75 * scale, abs=0.01)
        assert sides["top"] == pytest.approx(75 - 75 * scale, abs=0.01)
    assert out["during"] == out["thrice"]
    # Drawn to a thousandth of a percent.
    assert out["after"]["width"] == pytest.approx(300 * math.exp(0.4), abs=0.01)
    assert out["after"]["left"] == pytest.approx(75 - 0.75 * out["after"]["width"], abs=0.01)


def test_a_click_on_an_enlarged_wall_of_hexagons_picks_the_tile_under_it() -> None:
    out = _run(
        _ENLARGED
        + _SPOTS
        + r"""
  await smallWall(3, 2);
  click('input[name="tessShape"][value="hexagon"]');
  const shaped = () => wall.state().plan && wall.state().plan.tiles.length;
  for (let wait = 0; wait < 10 && !shaped(); wait += 1) await settle(1000);
  out.tiles = wall.state().plan.tiles.length;
  out.levels = [{ style: sheet().style, picks: picks() }];
  // Enlarged round three places, the last as far as the wall goes.
  for (const [x, y, times] of [[200, 40, 2], [80, 110, 2], [150, 75, 60]]) {
    wheel(x, y, -60, times);
    await settle(1000);
    out.levels.push({ style: sheet().style, picks: picks() });
  }
  // Slid, at the most it is enlarged.
  point("pointerdown", 150, 75);
  point("pointermove", 60, 30);
  point("pointerup", 60, 30);
  point("click", 60, 30);
  out.levels.push({ style: sheet().style, picks: picks() });
  proto.getBoundingClientRect = plain;
"""
    )
    assert out["tiles"] > 6
    styles = [level["style"] for level in out["levels"]]
    # Whole, then larger each time, then slid at the same size.
    assert styles[0] is None and len(set(styles)) == len(styles)
    for level in out["levels"]:
        assert level["picks"], level["style"]
        for row, column, picked_row, picked_column in level["picks"]:
            assert (picked_row, picked_column) == (row, column), level["style"]


def test_an_enlarged_wall_puts_a_dot_under_the_pointer_and_slides_off_it() -> None:
    out = _run(
        _ENLARGED
        + _SPOTS
        + r"""
  await smallWall(4, 2, 600);
  click('input[name="tessTileSizes"][value="steps"]');
  await settle(1000);
  const press = (kind, [x, y]) => $("#tessWallGrid").dispatchEvent(new PointerEvent(
    kind, { bubbles: true, clientX: x, clientY: y, pointerId: 1, button: 0 },
  ));
  const tap = async (at) => {
    press("pointerdown", at);
    press("pointerup", at);
    point("click", ...at);
    await settle(1000);
  };
  const drag = async (from, to) => {
    press("pointerdown", from);
    press("pointermove", to);
    press("pointerup", to);
    point("click", ...to);
    await settle(1000);
  };
  wheel(150, 75, -60, 5);
  await settle(1000);
  // Dot puts a dot where the pointer is on the enlarged wall.
  click('#tessWallShapes [data-tess-shape-tool="dot"]');
  const before = wall.places().length;
  const spot = onWall([100, 60]);
  await tap([100, 60]);
  const put = wall.places();
  out.dot = { added: put.length - before, place: put.at(-1), spot, size: wallSize() };
  // With Tiles, a drag that starts off every place slides the wall and
  // leaves the places where they are.
  click('#tessWallShapes [data-tess-shape-tool="tiles"]');
  let style = sheet().style;
  await drag([250, 130], [200, 100]);
  out.slid = {
    moved: sheet().style !== style,
    same: JSON.stringify(wall.places()) === JSON.stringify(put),
  };
  // A drag that starts on the dot moves the dot, and leaves the wall where it is.
  style = sheet().style;
  const [x, y] = onScreen([put.at(-1).x * wallSize()[0], put.at(-1).y * wallSize()[1]]);
  await drag([x, y], [x + 20, y + 10]);
  const moved = wall.places().at(-1);
  out.held = {
    still: sheet().style === style,
    from: [put.at(-1).x, put.at(-1).y],
    to: [moved.x, moved.y],
    expected: onWall([x + 20, y + 10]),
  };
  proto.getBoundingClientRect = plain;
"""
    )
    dot = out["dot"]
    wide, tall = dot["size"]
    assert dot["added"] == 1 and dot["place"]["kind"] == "point"
    assert dot["place"]["x"] * wide == pytest.approx(dot["spot"][0], abs=1e-3)
    assert dot["place"]["y"] * tall == pytest.approx(dot["spot"][1], abs=1e-3)
    assert out["slid"] == {"moved": True, "same": True}
    held = out["held"]
    assert held["still"] is True and held["to"] != held["from"]
    assert held["to"][0] * wide == pytest.approx(held["expected"][0], abs=1e-3)
    assert held["to"][1] * tall == pytest.approx(held["expected"][1], abs=1e-3)


def test_a_wall_too_small_on_screen_for_its_layers_says_to_zoom_in() -> None:
    out = _run(
        _ENLARGED
        + _WEAVE
        + r"""
  const says = () => (shown("#tessWallSays") ? words("#tessWallSays") : "");
  // A wall four feet wide, its layers well under a pixel each in the view.
  await smallWall(14, 5, 1219.2);
  await weave(4);
  toggle("#tessPattern", true);
  await settle(1000);
  out.weave = says();
  toggle("#weaveLayerSkipEnabled", true);
  await settle(1000);
  out.skipped = says();
  // A weave switched off lays nothing, so nothing changes layer by layer.
  toggle("#weaveUseWeave", false);
  await settle(1000);
  out.unused = says();
  toggle("#weaveUseWeave", true);
  await settle(1000);
  out.used = says();
  // Enlarged until its part, a row to each layer, is shown: the line goes.
  wheel(150, 75, -60, 8);
  await settle(1000);
  out.near = { says: says(), part: sheet().part };
  // Whole again, it comes back.
  $("#tessWallGrid").firstElementChild.dispatchEvent(new Event("dblclick", { bubbles: true }));
  await settle(1000);
  out.whole = says();
  // In steps, the line is the place tools' own.
  click('input[name="tessTileSizes"][value="steps"]');
  await settle(1000);
  out.steps = says();
  proto.getBoundingClientRect = plain;
"""
    )
    hint = "Scroll or pinch to zoom in and see each layer as it prints."
    assert out["weave"] == ""
    assert out["skipped"] == hint
    assert out["unused"] == ""
    assert out["used"] == hint
    assert out["near"] == {"says": "", "part": True}
    assert out["whole"] == hint
    assert out["steps"] not in ("", hint)


# The 3D view's own code, under node without a page: the part's tiles are
# built whole from the part, as the page hands it over, and stand where the
# whole grid's tiles stand.
_BUILD = r"""
const fs = require("node:fs");
const vm = require("node:vm");
globalThis.window = globalThis;
vm.runInThisContext(fs.readFileSync(process.argv[1], "utf8"), { filename: "tess-view3d.js" });
const view = window.claylineTessView3d;
const { whole, part } = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const decoded = (sent) => {
  const raw = Buffer.from(sent.heights, "base64");
  return {
    heights: new Float32Array(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.length)),
    joint: Uint8Array.from(Buffer.from(sent.joint, "base64")),
  };
};
const tiles = whole.tiles;
const grid = {
  columns: whole.columns, rows: whole.rows, width_mm: whole.width_mm, height_mm: whole.height_mm,
  depth_mm: whole.depth_mm, ...decoded(whole), tiles, design: whole.design, back: whole.back,
  coil_mm: whole.coil_mm, rail: whole.rail,
};
// As the page moves a tile from the wall's bottom left to the part's.
const moved = (tile) => {
  const out = { ...tile, x_mm: tile.x_mm - part.x_mm, y_mm: tile.y_mm - part.y_mm };
  if (tile.outline_mm) {
    out.outline_mm = tile.outline_mm.map(([u, v]) => [u - part.x_mm, v - part.y_mm]);
  }
  if (tile.back_mm) out.back_mm = tile.back_mm.map(([up, out_]) => [up - part.y_mm, out_]);
  return out;
};
const near = {
  columns: part.columns, rows: part.rows, width_mm: part.width_mm, height_mm: part.height_mm,
  depth_mm: whole.depth_mm, ...decoded(part), tiles: part.inside.map((k) => moved(tiles[k])),
  design: whole.design, back: whole.back, coil_mm: whole.coil_mm, rail: null,
};
const solid = view.wallSolids(near).clay;
const wholeSolid = view.wallSolids(grid).clay;
// Every edge of each tile of the part's clay is shared by two of that tile's
// triangles, run opposite ways: each tile is a closed solid. Pieces of one
// tile cut round an opening meet with no joint, so their sides lie on one
// another: an edge is told apart by its tile too.
const owner = new Int32Array(solid.positions.length / 3);
for (let tile = 0; tile + 1 < solid.starts.length; tile += 1) {
  owner.fill(tile, solid.starts[tile], solid.starts[tile + 1]);
}
const key = (k) => [0, 1, 2].map((d) => solid.positions[k * 3 + d].toFixed(4)).join(",");
const edges = new Map();
for (let k = 0; k < solid.corners.length; k += 3) {
  const [a, b, c] = [solid.corners[k], solid.corners[k + 1], solid.corners[k + 2]];
  for (const [from, to] of [[a, b], [b, c], [c, a]]) {
    const edge = `${owner[a]}:${key(from)}>${owner[a]}:${key(to)}`;
    edges.set(edge, (edges.get(edge) || 0) + 1);
  }
}
let open = 0;
for (const [edge, count] of edges) {
  const [from, to] = edge.split(">");
  if (count !== 1 || edges.get(`${to}>${from}`) !== 1) open += 1;
}
// Each tile's points, placed back at the part's corner, inside its own box.
const placed = part.inside.map((k, index) => {
  const tile = tiles[k];
  let worst = 0;
  for (let at = solid.starts[index]; at < solid.starts[index + 1]; at += 1) {
    const x = solid.positions[at * 3] + part.x_mm;
    const y = solid.positions[at * 3 + 1] + part.y_mm;
    worst = Math.max(
      worst, tile.x_mm - x, x - tile.x_mm - tile.w_mm, tile.y_mm - y, y - tile.y_mm - tile.h_mm,
    );
  }
  return worst;
});
// The whole grid's clay without the part's tiles keeps every other tile's triangles.
const kept = view.cornersWithout(wholeSolid, part.inside);
const owned = (corners) => {
  const count = new Array(tiles.length).fill(0);
  for (let k = 0; k < corners.length; k += 3) {
    const point = corners[k];
    const starts = wholeSolid.starts;
    count[starts.findIndex((start, t) => point >= start && point < starts[t + 1])] += 1;
  }
  return count;
};
// A tile of the part tinted red, as the whole grid's tile of the same row
// and column is, reddens that tile's points of the part alone.
const last = near.tiles.length - 1;
const shades = view.tileShades(
  solid, near.tiles, [{ row: near.tiles[last].row, column: near.tiles[last].column }],
  [0, 0, 0], [1, 1, 1],
);
const red = [];
for (let at = 0; at < solid.positions.length / 3; at += 1) if (shades[at * 3] === 1) red.push(at);
const tinted = red.length === solid.starts[last + 1] - solid.starts[last]
  && red.every((at) => at >= solid.starts[last] && at < solid.starts[last + 1]);
process.stdout.write(JSON.stringify({
  tiles: solid.starts.length - 1, open, placed,
  before: owned(wholeSolid.corners), after: owned(kept.corners), tinted,
}));
"""


# The pieces round an opening meet with no joint between them: up close each
# is still a closed solid, with no joint's line drawn over the piece beside it
# (found 2026-12-09, in the check after the openings join).
@pytest.mark.parametrize(
    "wall",
    [
        "rectangles, a Weave",
        "hexagons, an Image",
        "rectangles with an opening and a tile left out, a Weave",
    ],
)
def test_the_3d_view_builds_the_tiles_of_a_part_whole_where_the_wall_has_them(
    wall: str, tmp_path: Path
) -> None:
    blank, job, laid_with = WALLS[wall]
    body = {"blank": blank, "job": job, "pattern": laid_with(**SKIP)}
    studio = tw.Tessellations()
    whole = studio.surface({**body, "picture": True})
    assert whole["ok"] is True
    width, height = whole["width_mm"], whole["height_mm"]
    box = {"x_mm": 0.3 * width, "y_mm": 0.2 * height, "w_mm": 0.3 * width, "h_mm": 0.5 * height}
    part = studio.surface({**body, "part": box})["part"]
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({"whole": whole, "part": part}))
    run = subprocess.run(
        ["node", "-e", _BUILD, str(STATIC / "tess-view3d.js"), str(answers)],
        capture_output=True,
        text=True,
        check=True,
    )
    built = json.loads(run.stdout)
    assert built["tiles"] == len(part["inside"]) >= 1
    assert built["open"] == 0
    # A coil's width at most past a tile's box: its rounded edge.
    assert max(built["placed"]) <= whole["coil_mm"] + 1e-3
    for index, (before, after) in enumerate(zip(built["before"], built["after"], strict=True)):
        assert after == (0 if index in part["inside"] else before), index
    # The red sag tint lands on the part's own tile up close.
    assert built["tinted"] is True
