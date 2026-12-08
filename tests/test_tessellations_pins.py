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


TILE_PINS: dict[str, dict[str, str]] = {
    "left-cleat": {
        "obj": "adac38be7f87d61cb08e",
        "stl": "23f881d6efe6f11e81f2",
        "facts": "4a9fe6b0675f432a448e",
    },
    # The ledges' facts re-taken at 0c65b12 (Clayline 0.23.1), which names
    # the thinnest rail a ledge bears on; its tile files are unchanged.
    "left-ledge": {
        "obj": "578ab1c0f3fb647987b6",
        "stl": "3a8c9f43ee63929aaa25",
        "facts": "1d750098506b665c569c",
    },
    "left-flat": {
        "obj": "8018a45069a86e7c64d6",
        "stl": "4e2e57f3a2cec81a0652",
        "facts": "a1bf563f246d24f6b8e5",
    },
    "left-line": {
        "obj": "21a404096964041281d6",
        "stl": "53916e13f29950772b94",
        "facts": "6a60bd3e3aa23d82a03f",
    },
    "bottom-flat": {
        "obj": "3ca9203dd03661813374",
        "stl": "ee805d92364562617f02",
        "facts": "37eddff71a6ba267310c",
    },
    "bottom-line": {
        "obj": "3b4d778ec31b4d4fbec2",
        "stl": "f438d157259bc8121d70",
        "facts": "3a92a484fffa67ca07a2",
    },
    "right-cleat": {
        "obj": "cb10e3bdcb439af11aab",
        "stl": "8d6d47893e0bf4afe6d3",
        "facts": "8763fbb286ad15482857",
    },
    "right-ledge": {
        "obj": "1197c49ed23e9a7e1cc2",
        "stl": "081eecbf7aaa02e567ea",
        "facts": "9db6f0e349304cf852b0",
    },
    "right-flat": {
        "obj": "7b7a7e067c22d0aec4ca",
        "stl": "f5e50fadc925a38db3a7",
        "facts": "34d5b636e52595e17ed1",
    },
    "right-line": {
        "obj": "c8ee3f05917919b7b040",
        "stl": "634929ce5c5632b19d5a",
        "facts": "1cb3d76a751459a45200",
    },
    "top-flat": {
        "obj": "dfb2be6034dadf5632bc",
        "stl": "8f671d8f9044a773cd8b",
        "facts": "0a90018f1ae257bef92b",
    },
    "top-line": {
        "obj": "d0b8cfb4851909e4b823",
        "stl": "11a6125563df54532c78",
        "facts": "9914b5778e0303c7b0e0",
    },
}

LOOK_PINS: dict[str, str] = {
    "left-cleat-picture": "2fe9db75f24dac3342f3",
    "left-cleat-sheet": "15b4d39dbea8808cf2cf",
    "left-cleat-surface": "16ccc38b12d3086b0551",
    "bottom-flat-picture": "f38388280a6bc4592525",
    "bottom-flat-sheet": "c5d2d2bd252ab0147870",
    "bottom-flat-surface": "cbbdb0c6eb844cb7b604",
    "top-line-picture": "37cda4657b16b21d4c78",
    "top-line-sheet": "99a1335298d949d72f64",
    "top-line-surface": "abc07bb2979d05ee0785",
}

API_PINS: dict[str, str] = {
    "woven-facts": "6f0df76eb1684a99492c",
    "woven-names": "510cf09b3d401809562e",
    "woven-picture": "eb709a4b14b69ee67082",
    "woven-surface": "da19d56c2b3664660e8e",
    "save-folder": "6a2bebeef6705e1c68f0",
    # Back to its old bytes at 5302e47: a plain tile that stays on its own
    # bounds is not moved on the bed.
    "save-bump-r01c01.gcode": "ee611e38ad32644f7121",
    "save-bump-r01c01.obj": "8388973d79301059e9b2",
    # Re-taken 2026-12-07 when the clay branch met this one: the only change
    # is the sheet's new "Clay and printing time" table (asked for the same
    # day); every other byte of the sheet is as pinned before.
    "save-bump-tile-sheet.html": "b5ac1401daa64ac60f2b",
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
