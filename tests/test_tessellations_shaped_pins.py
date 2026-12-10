"""Walls of tiles in steps and of shaped tiles, pinned byte for byte.

Tile sizes Smoothly and bricks in steps were asked for on 2026-12-07 with the
same promise rectangles had: every wall that can be made today, with the new
controls at their starts, keeps saving exactly the files it saves now.  Every
digest here was taken at 2514774 (Clayline 0.23.0), before Smoothly was built.

Set CLAYLINE_PRINT_PINS=1 to print the digests instead of checking them.
"""

from __future__ import annotations

import hashlib
import json
import os
from typing import Any

import pytest
from test_tessellations_patterns import mesh_mode, weave
from test_tessellations_pins import _plain_gcode, leaning_relief

from clayline import relief_tiles as rt
from clayline import wall_clay
from clayline.webui import tessellations_work as tw

PRINTING = os.environ.get("CLAYLINE_PRINT_PINS") == "1"


def digest(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()[:20]


# Each wall: what it is asked as, on the leaning relief (0.6 as tall as wide).
WALLS: dict[str, dict[str, Any]] = {
    "steps-left-cleat": {
        "wall_width_mm": 600.0,
        "columns": 6,
        "rows": 3,
        "design": "cleat",
        "tile_sizes": "steps",
        "grow_point": (0.5, 0.5, 1.0 / 3.0),
    },
    "steps-bottom-flat": {
        "wall_width_mm": 500.0,
        "columns": 4,
        "rows": 3,
        "design": "flat",
        "stand_on": "bottom",
        "tile_sizes": "steps",
        "grow_point": (0.3, 0.6, 0.25),
    },
    "steps-right-line": {
        "wall_width_mm": 400.0,
        "columns": 3,
        "rows": 2,
        "design": "line",
        "stand_on": "right",
        "tile_sizes": "steps",
        "grow_point": (0.8, 0.2, 0.4),
        "sizes": 2,
    },
    "brick-left-flat": {
        "wall_width_mm": 300.0,
        "columns": 3,
        "rows": 3,
        "design": "flat",
        "shape": "brick",
    },
    "brick-right-cleat": {
        "wall_width_mm": 400.0,
        "columns": 2,
        "rows": 2,
        "design": "cleat",
        "stand_on": "right",
        "shape": "brick",
    },
    "leaning-bottom-flat": {
        "wall_width_mm": 400.0,
        "columns": 4,
        "rows": 3,
        "design": "flat",
        "stand_on": "bottom",
        "shape": "brick",
        "brick_kind": "leaning",
    },
    "hexagon-left-flat": {
        "wall_width_mm": 400.0,
        "columns": 4,
        "rows": 3,
        "design": "flat",
        "shape": "hexagon",
    },
    "triangle-flat": {
        "wall_width_mm": 400.0,
        "columns": 3,
        "rows": 2,
        "design": "flat",
        "shape": "triangle",
    },
    "diamond-flat": {
        "wall_width_mm": 400.0,
        "columns": 3,
        "rows": 3,
        "design": "flat",
        "shape": "diamond",
        "stand_on": "bottom",
    },
    "fish-scale-flat": {
        "wall_width_mm": 400.0,
        "columns": 4,
        "rows": 3,
        "design": "flat",
        "shape": "fish_scale",
    },
}
# The walls whose picture and clay are pinned with a Weave laid on them too.
WOVEN = ("steps-left-cleat", "brick-left-flat", "leaning-bottom-flat")


def wall(name: str) -> rt.WallPlan:
    plan = rt.plan_wall(leaning_relief(), rt.TileJob(**WALLS[name]))
    assert plan.ok, plan.problems
    return plan


def wall_digests(name: str) -> dict[str, str]:
    plan = wall(name)
    tiles = rt.wall_tiles(plan)
    found: dict[str, str] = {
        "facts": digest(json.dumps(rt.wall_facts(plan), sort_keys=True)),
        "outlines": digest(json.dumps([(t.name, t.outline, t.edge, t.part) for t in tiles])),
    }
    for tile in (tiles[0], tiles[len(tiles) // 2], tiles[-1]):
        mesh = rt.build_tile(plan, tile.row, tile.column)
        found[f"obj-{tile.name}"] = digest(rt.obj_text(mesh, title="pin"))
    look = rt.wall_look(plan, max_cells=120_000)
    picture = rt.png_bytes(rt.shaded(look["surface"], look["cell"], look["lines"]))
    found["picture"] = digest(picture)
    found["sheet"] = digest(rt.tile_sheet_html(plan, look, picture))
    surface = rt.wall_surface(plan, max_cells=20_000)
    found["surface"] = digest(
        surface["heights"].astype("<f8").tobytes() + surface["joint"].astype("u1").tobytes()
    )
    if name in WOVEN:
        pattern = tw._pattern(weave(2.0))
        counter = wall_clay.ClayCounter(plan, pattern, wall_clay.ClaySettings())
        woven = rt.wall_look(plan, max_cells=60_000, pattern=pattern, clay=counter)
        found["woven-picture"] = digest(
            rt.png_bytes(rt.shaded(woven["surface"], woven["cell"], woven["lines"]))
        )
        found["woven-clay"] = digest(json.dumps(counter.totals(), sort_keys=True))
    return found


# Re-taken 2026-12-08 for every wall but the one-line one: a tile left to
# follow is as deep as the least that prints (requested 2026-12-08: the
# shallowest wall covering possible).  Typed at the depth the old auto gave,
# every digest here gave its old bytes, woven picture and clay included.
# Every sheet but the one-line wall's re-taken again 2026-12-08: the sheet
# says each tile's inside as the wall has it, in place of "choose Infill,
# then Lines". With the old line put back, each gives its old bytes.
# The two hanger walls' facts were re-taken 2026-12-08: they say how far up
# the tile the rail's top edge sits (rail.up_fired, for Up the tile), and the
# tallest rail every tile keeps its hook on (rail.tallest, section 12, part
# 3).  Re-taken once more where the two met (claude/tess-merge, 2026-12-08):
# those facts with the shallower depth; every other byte is depth's.
# Every sheet re-taken 2026-12-08: its list of tiles is one table with each
# tile's size and a box to tick (section 13.4).  The three woven walls' clay
# re-taken the same day: each tile's figures are kept by its name, not in
# rows; the figures themselves are as pinned before.  Re-taken once more
# where Depth and the tile table met (claude/tess-merge, 2026-12-09).
# The three woven pictures re-taken 2026-12-10: a picture cell wider than
# half a layer now shows the face averaged over the layers it covers, so a
# Twist near the layer spacing is no longer drawn as false ridges.  Their
# cells are 0.95 to 1.90 mm with 1.5 mm layers, and each picture's surface
# moved by 0.14 mm at most against a pattern about 4 mm deep; the same walls
# without a pattern draw exactly as before.
PINS: dict[str, dict[str, str]] = {
    "brick-left-flat": {
        "facts": "892ec7879050c7d02beb",
        "obj-r01c01": "0a2a421c2eff52a4c0a6",
        "obj-r02c03": "f41deba94674c5f66609",
        "obj-r03c03": "9867ec33cf785147784e",
        "outlines": "6bed7433b6d27b719bdc",
        "picture": "1526620eb689d5f7a9ae",
        "sheet": "d833f2456040fa9dd2c6",
        "surface": "0086f79d8dcf70b947de",
        "woven-clay": "f3e3cde0cc756c21de90",
        "woven-picture": "8f7d538bab137bd0f61c",
    },
    "brick-right-cleat": {
        "facts": "f136e7fe281823a9cf5d",
        "obj-r01c01": "4990d45076f3fddb1c09",
        "obj-r02c01": "418e3e1075d3bfac07cf",
        "obj-r02c03": "833fa36985747240b353",
        "outlines": "fb0fd3557942fa96de59",
        "picture": "27f89975706fbafa843d",
        "sheet": "c566ad12a9d84e189fef",
        "surface": "c1f5e2ebaa52be659177",
    },
    "diamond-flat": {
        "facts": "f2eabfc13567a687b27a",
        "obj-r01c01": "933d887efb6ebfd575e4",
        "obj-r02c02": "fca9228b19f9941aecfd",
        "obj-r03c03": "e87e79038993bc2451ac",
        "outlines": "ca687220e3f2a91b5ef6",
        "picture": "d4f5653103155716567b",
        "sheet": "2a6bf37117705edcca75",
        "surface": "6ff5b1ac43b36a1f2a1b",
    },
    "fish-scale-flat": {
        "facts": "71f47d1cc5be2bbcd59f",
        "obj-r01c01": "f03c53710d5e7427b1b3",
        "obj-r02c03": "e8d089c43bae4fe4f227",
        "obj-r03c04": "eaebe18c77a0b04b5a55",
        "outlines": "f5ddafcf7f68b5f7f28f",
        "picture": "33c99eb5125d9d60f2d2",
        "sheet": "4510cfb8c25d8e780acc",
        "surface": "f53fdf5a582bfd6c142a",
    },
    "hexagon-left-flat": {
        "facts": "f793e846bd3090c5fc6b",
        "obj-r01c01": "5137516d1f715ff8583d",
        "obj-r02c03": "b396545ac9a6311e24ae",
        "obj-r03c04": "ecd517510c668959bf47",
        "outlines": "4b0803d91c4b38b92520",
        "picture": "d58d838ebf5cec59ecc2",
        "sheet": "c68cd0000de79aedda25",
        "surface": "2cfcdd3923193e4d3d4f",
    },
    "leaning-bottom-flat": {
        "facts": "6a31963d5b52816b8341",
        "obj-r01c01": "f9194afa8b214263fde4",
        "obj-r02c03": "65f98b1a70b17c3181bf",
        "obj-r03c04": "323b2ad94f5ac922e13c",
        "outlines": "8c56c406d2f2f921a562",
        "picture": "adf391b90c2fdc3fc9bc",
        "sheet": "0ad39f37ad92f1a0af0e",
        "surface": "3bff47533b30120769ba",
        "woven-clay": "52ed4deb3f6a1fe072ff",
        "woven-picture": "640db779aa455907249d",
    },
    "steps-bottom-flat": {
        "facts": "25b6aa7dd1cfe96f8b2c",
        "obj-r01c01-1-1": "b2a6c8c35b9690d0ccb5",
        "obj-r02c03-2-4": "fc0beb401177d5dbfd94",
        "obj-r03c04-4-4": "3e6fc4958a497ce26db6",
        "outlines": "7a03140b1a942bc481c8",
        "picture": "59ab0a3ee0a0b688a966",
        "sheet": "c5e1dd8740c96d453f12",
        "surface": "8127c1bd422ee4d99359",
    },
    "steps-left-cleat": {
        "facts": "cf9b35b0753505d542a3",
        "obj-r01c01-1-1": "1644b9f586059a5e0009",
        "obj-r02c04": "41aba24f93b36a7b5661",
        "obj-r03c06-4-4": "db350b2775e907dfe66e",
        "outlines": "0b4797559175d2d0375e",
        "picture": "ff3eb5ee07678224c1b7",
        "sheet": "050e3b83b238d5746587",
        "surface": "2f7db133b73d060e4baf",
        "woven-clay": "338c0a35fb5a08577f22",
        "woven-picture": "ea02db000c46bb752fd3",
    },
    "steps-right-line": {
        "facts": "c7c4d5ac6a49040d7544",
        "obj-r01c01-1": "3435ca43d262ef5aed58",
        "obj-r02c01-2": "b2a8c691fe144bcf5417",
        "obj-r02c03": "135ed68731fe39a236d5",
        "outlines": "1bb571fe0eaf2e01c1b7",
        "picture": "8daf5b6374cdc70275c4",
        "sheet": "e2513fb2453d0de0dbe3",
        "surface": "7bfd1737f2639bb5acd8",
    },
    "triangle-flat": {
        "facts": "84e19d3a2615d6da2ea2",
        "obj-r01c01": "55a5454e0134e0e86fa7",
        "obj-r02c01": "429feeb344c8292e0e13",
        "obj-r02c05": "591958363b524b6ebced",
        "outlines": "1c8ca88e77c98e4ba837",
        "picture": "36b3679ccfb5805aa244",
        "sheet": "98f8b93faec8581931f3",
        "surface": "91162bb5f01a48764c06",
    },
}


@pytest.mark.parametrize("name", sorted(WALLS))
def test_a_wall_of_shaped_tiles_or_tiles_in_steps_is_the_same_bytes(name: str) -> None:
    found = wall_digests(name)
    if PRINTING:
        print(f"PIN {name} {json.dumps(found, sort_keys=True)}")
        return
    assert found == PINS[name]


# One tile's print file with a Weave laid on it, for each way a note places a
# tile: a tile in steps on its left edge (the first note), and a leaning brick
# on its bottom edge (the second, every sample placed on its own).
PRINTED = {
    "steps-left-cleat": "r02c04",
    "leaning-bottom-flat": "r02c03",
}
# These tiles' Weave stays within each tile's own bounds, so since 5302e47
# they keep the bytes they had before 0c65b12 moved every wall tile on the bed.
# Re-taken 2026-12-08: the tiles are as deep as the least that prints, so
# their print files are too.
# The brick on its bottom edge re-taken 2026-12-10: each of its layers now
# reads the Weave at its coil's middle, as the picture of the wall does, not
# at the layer's top half a layer higher.  The tile on its left edge keeps
# its bytes.
PRINT_PINS: dict[str, str] = {
    "leaning-bottom-flat": "4027299b656e3e282838",
    "steps-left-cleat": "4f81d0d6a60d6068e8f3",
}


@pytest.mark.parametrize("name", sorted(PRINTED))
def test_a_tiles_print_file_with_a_weave_is_the_same_bytes(name: str) -> None:
    from clayline.webui.app import wall_tile_print_file

    plan = wall(name)
    tile = next(tile for tile in rt.wall_tiles(plan) if tile.name == PRINTED[name])
    mesh = rt.build_tile(plan, tile.row, tile.column)
    body = rt.obj_text(mesh, title="pin").encode("utf-8")
    gcode, _warnings = wall_tile_print_file(
        body,
        f"pin-{tile.name}.obj",
        profile=plan.job.profile,
        coil_mm=plan.job.coil_mm,
        layer_mm=plan.job.layer_mm,
        asked=mesh_mode(weave(2.0)),
    )
    found = digest(_plain_gcode(gcode))
    if PRINTING:
        print(f"PIN print {name} {found}")
        return
    assert found == PRINT_PINS[name]
