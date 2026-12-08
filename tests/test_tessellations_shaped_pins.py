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


PINS: dict[str, dict[str, str]] = {
    "brick-left-flat": {
        "facts": "51423c83a7b9fa57d31e",
        "obj-r01c01": "b83f019bc09d7359bd68",
        "obj-r02c03": "1bfca887a669819a2aa9",
        "obj-r03c03": "ae18f1c50a95055ac2b8",
        "outlines": "6bed7433b6d27b719bdc",
        "picture": "3a489abe64ddcd3b1fa1",
        "sheet": "7e57074d58fce5af4b04",
        "surface": "7bb7eddf72c7f2b6f200",
        "woven-clay": "aead252f83f585bfd213",
        "woven-picture": "98fb78042ad54b4eed47",
    },
    "brick-right-cleat": {
        "facts": "d9e7e0bf9b4ff180e80f",
        "obj-r01c01": "38a6f8c50213a6c4dcd9",
        "obj-r02c01": "b8727f34d91c12d0ccb6",
        "obj-r02c03": "1c365393d226bda52819",
        "outlines": "fb0fd3557942fa96de59",
        "picture": "7552a30a69d47b71f43b",
        "sheet": "ec744536a0ca71c6624b",
        "surface": "a629d7cda85523c38824",
    },
    "diamond-flat": {
        "facts": "c217f67af20fef67a5b9",
        "obj-r01c01": "7c811644f2890b03e2ac",
        "obj-r02c02": "40bda693888c8e6b6de1",
        "obj-r03c03": "946aa80d05b0d13a8539",
        "outlines": "ca687220e3f2a91b5ef6",
        "picture": "163e35ae3302cc81c4ea",
        "sheet": "3e242b959bb401ca5904",
        "surface": "cc51f166f50c67aeaae0",
    },
    "fish-scale-flat": {
        "facts": "621b9dc56dbe5357fb46",
        "obj-r01c01": "fb642f1d3bac233c8078",
        "obj-r02c03": "579dc3777c8194347968",
        "obj-r03c04": "39aea45c38e06ff6ad4f",
        "outlines": "f5ddafcf7f68b5f7f28f",
        "picture": "5e523e073022a7d86ea6",
        "sheet": "9e8e6922dd15edfcaa4a",
        "surface": "dbba10748c3390745800",
    },
    "hexagon-left-flat": {
        "facts": "69ee9a1dc4288336cf19",
        "obj-r01c01": "e6b53462a9803b2b4ec8",
        "obj-r02c03": "3832301119a05394d8ea",
        "obj-r03c04": "5bd09db209e539a9748d",
        "outlines": "4b0803d91c4b38b92520",
        "picture": "332e87a02ce768ffd8e6",
        "sheet": "7e818f353dd48c739779",
        "surface": "17b5030eee51b1a0be5d",
    },
    "leaning-bottom-flat": {
        "facts": "bbda5f0d37f665a1db73",
        "obj-r01c01": "6a1157625390d412c960",
        "obj-r02c03": "aefbb454f525bbc79ab3",
        "obj-r03c04": "edaa300d1d32d74ce513",
        "outlines": "8c56c406d2f2f921a562",
        "picture": "75f74d730a7cc7b8b313",
        "sheet": "a30aebdb3fd67794e957",
        "surface": "ee382454a4edf86cddd2",
        "woven-clay": "a505680adc06b288758b",
        "woven-picture": "0ff82cc21baae009ab10",
    },
    "steps-bottom-flat": {
        "facts": "5be941520f0adda1123e",
        "obj-r01c01-1-1": "a239de322574da00712d",
        "obj-r02c03-2-4": "bca54283681b0a5eb1fd",
        "obj-r03c04-4-4": "3062bd7e3eb0f831750d",
        "outlines": "7a03140b1a942bc481c8",
        "picture": "cf829a7479e2e105e6e5",
        "sheet": "f4978ad80f05b2ddee66",
        "surface": "cee752aa45e1067d3199",
    },
    "steps-left-cleat": {
        "facts": "3b46efeb32ebbb849b08",
        "obj-r01c01-1-1": "87930cd6999375da29b2",
        "obj-r02c04": "8cd51c268ccad085792c",
        "obj-r03c06-4-4": "c519207cee4834bd4e19",
        "outlines": "0b4797559175d2d0375e",
        "picture": "cbebe8f7a36fe1d405e1",
        "sheet": "3d754ad533ffcc08770e",
        "surface": "f7a1fd19731eb03d564c",
        "woven-clay": "dfe80fae1c76602ef094",
        "woven-picture": "c1e223c9f0bbfe99e6fc",
    },
    "steps-right-line": {
        "facts": "c7c4d5ac6a49040d7544",
        "obj-r01c01-1": "3435ca43d262ef5aed58",
        "obj-r02c01-2": "b2a8c691fe144bcf5417",
        "obj-r02c03": "135ed68731fe39a236d5",
        "outlines": "1bb571fe0eaf2e01c1b7",
        "picture": "8daf5b6374cdc70275c4",
        "sheet": "29d2e432dc0111076fa5",
        "surface": "7bfd1737f2639bb5acd8",
    },
    "triangle-flat": {
        "facts": "ffa7ffb6398ad01f13f1",
        "obj-r01c01": "f3bc208ae55bbb71a7ec",
        "obj-r02c01": "99c06cb84308d2f41e1c",
        "obj-r02c05": "3aab07e2054d954cbdc5",
        "outlines": "1c8ca88e77c98e4ba837",
        "picture": "a6994066830f8000ce3f",
        "sheet": "bd95aeb4c5b023bff79d",
        "surface": "0244ca556eb86e66c24a",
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
PRINT_PINS: dict[str, str] = {
    "leaning-bottom-flat": "a49e8f4fd68ff210645a",
    "steps-left-cleat": "a544f81aee32a60d5a87",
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
