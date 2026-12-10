"""Today's rectangle walls, pinned byte for byte (step 0 of docs/plan-shaped-tiles.md).

Shaped tiles were asked for on 2026-12-07 with a promise that a wall of
rectangles keeps saving exactly the files it saves now.  Every digest here was
taken from the code before shaped tiles were built.  The walls are well inside
the bed, so the inch kept clear of it (same plan, section 1) never touches them.

Set CLAYLINE_PRINT_PINS=1 to print the digests instead of checking them.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from test_tessellations_api import (
    EXPORT,
    MESH_MODE_ASKS,
    PLAN,
    SURFACE,
    follow,
    loaded,
    woven,
)

from clayline import relief_tiles as rt
from clayline.webui.app import create_app

PRINTING = os.environ.get("CLAYLINE_PRINT_PINS") == "1"


def digest(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()[:20]


def leaning_relief() -> rt.Relief:
    """A relief with no symmetry, so a tile turned or mirrored the wrong way shows."""

    rows, columns = 36, 60
    y, x = np.mgrid[0:rows, 0:columns]
    heights = 0.6 * x / columns + 0.3 * y / rows
    heights += 0.4 * np.exp(-(((x - 40) / 7.0) ** 2 + ((y - 12) / 5.0) ** 2))
    heights = (heights - heights.min()) / (heights.max() - heights.min())
    return rt.Relief(heights=heights, aspect=0.6, depth_per_width=0.03, source="pin", name="pin")


# Each edge with each design it can stand on.  A cleat or ledge stands on its
# left or right edge only.  The ledges' facts were re-taken 2026-12-07: a
# ledge takes any rail now, so the thinnest rail it names is 0; every byte of
# the tiles themselves is as pinned before.
COMBINATIONS = [
    (edge, design)
    for edge in rt.EDGES
    for design in rt.DESIGNS
    if design not in rt.HANGERS or edge in rt.HANGER_EDGES
]


def pinned_wall(edge: str, design: str) -> rt.WallPlan:
    # 300 mm wide and 180 tall in 2 x 2: tiles 148.5 by 88.5 mm, tall enough
    # for a cleat and far inside the bed.
    job = rt.TileJob(wall_width_mm=300.0, columns=2, rows=2, design=design, stand_on=edge)
    plan = rt.plan_wall(leaning_relief(), job)
    assert plan.ok, plan.problems
    return plan


def tile_digests(edge: str, design: str) -> dict[str, str]:
    plan = pinned_wall(edge, design)
    tile = rt.build_tile(plan, 1, 0)
    return {
        "obj": digest(rt.obj_text(tile, title="pin")),
        "stl": digest(rt.stl_bytes(tile, title="pin")),
        "facts": digest(json.dumps(rt.wall_facts(plan), sort_keys=True)),
    }


# Re-taken 2026-12-08 for every tile but the one-line ones: a tile left to
# follow is as deep as the least that prints (two coils flat, the groove and
# two coils with a hanger) where it was a coil or two deeper (requested
# 2026-12-08: the shallowest wall covering possible).  Typed at the depth the
# old auto gave, every tile, fact, picture, sheet and surface here gave its
# old bytes; the same goes for the woven wall and the saved files below.
# The cleats' and ledges' facts re-taken once more where that met Up the tile
# and the tallest rail (claude/tess-merge, 2026-12-08, notes below): their
# facts with the shallower depth; their tile files are depth's.
TILE_PINS: dict[str, dict[str, str]] = {
    "left-cleat": {
        "obj": "6c57fe91203fde716590",
        "stl": "0282796eb53811d40b93",
        "facts": "7650f551ecfb950e3049",
    },
    # The ledges' facts re-taken at 0c65b12 (Clayline 0.23.1), which names
    # the thinnest rail a ledge bears on; its tile files are unchanged.
    # Every cleat's and ledge's facts re-taken 2026-12-08: they say how far
    # up the tile the rail's top edge sits (rail.up_fired, for Up the tile);
    # the tile files are unchanged.  Re-taken again 2026-12-08 for the
    # tallest rail every tile keeps its hook on (rail.tallest, section 12,
    # part 3); the tile files are unchanged.
    "left-ledge": {
        "obj": "0052c9fd6bbdd28612eb",
        "stl": "0f880d4048c3e6aa6648",
        "facts": "888380bdfdc59ce570cb",
    },
    "left-flat": {
        "obj": "e9c0dd31550bc2cde5bb",
        "stl": "c1842e9c3432b3b4a70e",
        "facts": "1018c2527abc047a3d73",
    },
    "left-line": {
        "obj": "21a404096964041281d6",
        "stl": "53916e13f29950772b94",
        "facts": "6a60bd3e3aa23d82a03f",
    },
    "bottom-flat": {
        "obj": "f7b628fadfdb87f2619c",
        "stl": "08b2ccb1ada6c1631b49",
        "facts": "695caeea5640e1a71e9e",
    },
    "bottom-line": {
        "obj": "3b4d778ec31b4d4fbec2",
        "stl": "f438d157259bc8121d70",
        "facts": "3a92a484fffa67ca07a2",
    },
    "right-cleat": {
        "obj": "09752938b17fca20f7d7",
        "stl": "2095dc1a14ff4ed2ac3b",
        "facts": "9b9f2376b4d3a3f59b63",
    },
    "right-ledge": {
        "obj": "0a41d7da8573283234f8",
        "stl": "3986cdb5f2c36eeacd60",
        "facts": "e79297e1d2f7794e69a7",
    },
    "right-flat": {
        "obj": "db1968702bdb42d4d05b",
        "stl": "eb072861cad32d7c9c85",
        "facts": "29d8d69e8520afc9a6d2",
    },
    "right-line": {
        "obj": "c8ee3f05917919b7b040",
        "stl": "634929ce5c5632b19d5a",
        "facts": "1cb3d76a751459a45200",
    },
    "top-flat": {
        "obj": "d52ca407d1addb74b986",
        "stl": "4f5a99e8c47929b5f201",
        "facts": "9c7b357343cdcba15515",
    },
    "top-line": {
        "obj": "d0b8cfb4851909e4b823",
        "stl": "11a6125563df54532c78",
        "facts": "9914b5778e0303c7b0e0",
    },
}

# The left cleat and bottom flat sheets re-taken 2026-12-08: the sheet says
# each tile's inside as the wall has it, in place of "choose Infill, then
# Lines" (requested 2026-12-08). With the old line put back they give their
# old bytes; the one-line sheet has no such line and is unmoved.
# The three sheets re-taken 2026-12-08: each sheet's list of tiles is one
# table with each tile's size and a box to tick (section 13.4); every other
# byte of the sheet is as pinned before.
# Re-taken once more where Depth and the tile table met (claude/tess-merge,
# 2026-12-09): both changes, every other byte as pinned before.
LOOK_PINS: dict[str, str] = {
    "left-cleat-picture": "465284b571d8a966e264",
    "left-cleat-sheet": "f4e28c2b262f0dace610",
    "left-cleat-surface": "14e8a03f349d27d4159e",
    "bottom-flat-picture": "8e800954e2d8f74dac85",
    "bottom-flat-sheet": "8c68c1e1f8953f08cfa7",
    "bottom-flat-surface": "fc335a155f8db6aaa94d",
    "top-line-picture": "37cda4657b16b21d4c78",
    "top-line-sheet": "3856ad54fcb636f5d477",
    "top-line-surface": "abc07bb2979d05ee0785",
}

API_PINS: dict[str, str] = {
    "woven-facts": "b47c9b361f52a51e3e4c",
    "woven-names": "510cf09b3d401809562e",
    "woven-picture": "55cf28761a3e70d3b328",
    "woven-surface": "16619145b9bf1b35b8bb",
    "save-folder": "6a2bebeef6705e1c68f0",
    # Back to its old bytes at 5302e47: a plain tile that stays on its own
    # bounds is not moved on the bed.
    "save-bump-r01c01.gcode": "440d7d601e8b8212dc7a",
    "save-bump-r01c01.obj": "daf48737a9ff6d9b9388",
    # Re-taken 2026-12-07 when the clay branch met this one: the only change
    # is the sheet's new "Clay and printing time" table (asked for the same
    # day); every other byte of the sheet is as pinned before. Re-taken again
    # 2026-12-08 for the sheet's inside line, as the look sheets above, and
    # for the sheet's one table of tiles, which holds each tile's printing
    # time and wet clay read from its print file (section 13.4); re-taken
    # once more where the two met (claude/tess-merge, 2026-12-09).
    "save-bump-tile-sheet.html": "a16c6f43f72c5d24ce1b",
    "save-bump-wall.png": "cdc3f2bcfe87006fe406",
}


@pytest.mark.parametrize(("edge", "design"), COMBINATIONS)
def test_a_rectangle_tile_and_its_facts_are_the_same_bytes(edge: str, design: str) -> None:
    found = tile_digests(edge, design)
    if PRINTING:
        print(f"PIN tile {edge}-{design} {json.dumps(found)}")
        return
    assert found == TILE_PINS[f"{edge}-{design}"]


def look_digests() -> dict[str, str]:
    found = {}
    for edge, design in (("left", "cleat"), ("bottom", "flat"), ("top", "line")):
        plan = pinned_wall(edge, design)
        look = rt.wall_look(plan)
        picture = rt.png_bytes(rt.shaded(look["surface"], look["cell"], look["lines"]))
        found[f"{edge}-{design}-picture"] = digest(picture)
        found[f"{edge}-{design}-sheet"] = digest(rt.tile_sheet_html(plan, look, picture))
        surface = rt.wall_surface(plan)
        found[f"{edge}-{design}-surface"] = digest(
            surface["heights"].astype("<f8").tobytes() + surface["joint"].astype("u1").tobytes()
        )
    return found


def test_a_rectangle_walls_picture_sheet_and_surface_are_the_same_bytes() -> None:
    found = look_digests()
    if PRINTING:
        print(f"PIN look {json.dumps(found)}")
        return
    assert found == LOOK_PINS


def _plain_gcode(data: bytes) -> bytes:
    """A print file less any line that names the version or the time it was made."""

    kept = [
        line
        for line in data.decode("utf-8").splitlines()
        if not any(word in line.lower() for word in ("version", "generated", "date", "time"))
    ]
    return "\n".join(kept).encode("utf-8")


def api_digests(tmp_path: Path) -> dict[str, str]:
    client = TestClient(create_app())
    relief = loaded(client)
    found: dict[str, str] = {}
    # A woven wall on its bottom edge: its numbers, its picture and its 3D surface.
    body = {
        "relief_id": relief["relief_id"],
        "job": {
            "wall_width_mm": 160,
            "columns": 2,
            "rows": 2,
            "design": "flat",
            "stand_on": "bottom",
        },
        "pattern": woven(),
        "picture": True,
    }
    planned = client.post(PLAN, json=body).json()
    assert planned["ok"] is True, planned
    found["woven-facts"] = digest(json.dumps(planned["facts"], sort_keys=True))
    found["woven-names"] = digest(json.dumps(planned["names"]))
    found["woven-picture"] = digest(planned["picture"])
    surface = client.post(SURFACE, json={k: v for k, v in body.items() if k != "picture"}).json()
    assert surface["ok"] is True
    found["woven-surface"] = digest(surface["heights"] + surface["joint"])
    # A small flat wall saved with its print files, through the save itself.
    job = {"wall_width_mm": 60.0, "columns": 1, "rows": 1, "design": "flat"}
    started = client.post(
        EXPORT,
        json={
            "relief_id": relief["relief_id"],
            "job": job,
            "folder": str(tmp_path),
            "print_files": MESH_MODE_ASKS,
        },
    ).json()
    status = follow(client, started["export_id"])
    assert status["state"] == "finished", status
    folder = Path(started["folder"])
    found["save-folder"] = digest(folder.name)
    for path in sorted(folder.iterdir()):
        data = path.read_bytes()
        found[f"save-{path.name}"] = digest(_plain_gcode(data) if path.suffix == ".gcode" else data)
    # The sheet holds the picture as text too; both are pinned above.
    assert base64.b64encode((folder / status["picture"]).read_bytes()).decode("ascii")
    return found


def test_a_rectangle_walls_plan_surface_and_saved_files_are_the_same_bytes(
    tmp_path: Path,
) -> None:
    found = api_digests(tmp_path)
    if PRINTING:
        print(f"PIN api {json.dumps(found)}")
        return
    assert found == API_PINS


def test_every_pinned_wall_is_well_inside_the_bed() -> None:
    # An inch inside the Potterbot XL's 381 mm bed is 355.6 mm: these walls
    # are far from it, so the inch can never be what changes them.
    for edge, design in COMBINATIONS:
        plan = pinned_wall(edge, design)
        assert max(plan.print_size) < 200.0
        assert plan.body + plan.relief_depth < 200.0
