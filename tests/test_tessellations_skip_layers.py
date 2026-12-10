"""Skip layers on a wall whose tiles print on different edges or to different
heights: each tile counts its own layers, so the potter is told they don't line
up from tile to tile (requested 2026-12-07; docs/plan-shaped-tiles.md, 5)."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_tessellations_api import PLAN
from test_tessellations_patterns import weave

from clayline.webui.app import create_app

WARNED = (
    "Skip layers counts each tile's own layers. These tiles print on different edges "
    "or to different heights, so the skipped layers don't line up from tile to tile."
)
TRIANGLES = {
    "blank": {"height_mm": 180},
    "job": {"wall_width_mm": 300, "columns": 3, "rows": 3, "design": "flat", "shape": "triangle"},
}
RECTANGLES = {
    "blank": {"height_mm": 180},
    "job": {"wall_width_mm": 300, "columns": 3, "rows": 3, "design": "flat"},
}


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app())


def test_skip_layers_on_triangles_says_the_layers_dont_line_up(client: TestClient) -> None:
    plan = client.post(PLAN, json={**TRIANGLES, "pattern": weave(layer_skip_enabled=True)}).json()
    assert plan["ok"] is True, plan["problems"]
    assert WARNED in plan["warnings"]
    assert plan["warning_kinds"][plan["warnings"].index(WARNED)] == "wall"
    assert WARNED in plan["facts"]["warnings"]


def test_no_word_without_skip_layers_or_on_a_plain_grid(client: TestClient) -> None:
    woven = client.post(PLAN, json={**TRIANGLES, "pattern": weave()}).json()
    assert woven["ok"] is True and WARNED not in woven["warnings"]
    plain = client.post(PLAN, json=TRIANGLES).json()
    assert plain["ok"] is True and WARNED not in plain["warnings"]
    # Every rectangle prints on one edge to one height: each counts alike.
    grid = client.post(PLAN, json={**RECTANGLES, "pattern": weave(layer_skip_enabled=True)}).json()
    assert grid["ok"] is True and WARNED not in grid["warnings"]
    # A Weave switched off skips nothing.
    off = client.post(
        PLAN, json={**TRIANGLES, "pattern": weave(layer_skip_enabled=True, wave_on=False)}
    ).json()
    assert off["ok"] is True and WARNED not in off["warnings"]


# ----------------------------------------------- counted along the wall
#
# Skip layers and fades counted along the wall (requested 2026-12-10): each
# layer of each tile numbered from the wall's edge the way its layers stack,
# so the bands run on from tile to tile.

ALONG_WARNED = (
    "Skip layers and fades run along the wall, but the pieces standing at their own "
    "angle count their own layers, so their bands don't line up with the rest."
)
# A wall like the one it was asked for: hexagons in steps in an oval.
HEXAGONS = {
    "blank": {"height_mm": 300},
    "job": {
        "wall_width_mm": 600,
        "columns": 6,
        "rows": 4,
        "shape": "hexagon",
        "outline": "oval",
        "tile_sizes": "steps",
        "grow_point": [0.5, 0.5, 0.33],
        "design": "flat",
        "coil_mm": 5,
        "layer_mm": 1.5,
    },
}
BOTTOMS = {
    "blank": {"height_mm": 180},
    "job": {"wall_width_mm": 300, "columns": 3, "rows": 3, "design": "flat", "stand_on": "bottom"},
}
BANDS = {
    "layer_skip_enabled": True,
    "layer_skip_start": 10,
    "layer_skip_on": 2,
    "layer_skip_off": 2,
    "layer_skip_end": 10,
}


def _bands(body: dict[str, Any]) -> tuple[Any, list[tuple[bool, bool, float, bool]]]:
    """Every layer of every tile the picture of the wall draws, as (whether
    the tile stands at its own angle, whether the layer runs up the wall, its
    place along the way the layers stack, whether Weave 1 is laid on it),
    from what the picture's own wall_field answered."""

    import numpy as np

    from clayline import relief_tiles as rt
    from clayline import shaped_tiles, wall_pattern
    from clayline.webui.tessellations_work import Tessellations

    calls: list[tuple[dict[str, Any], Any]] = []
    real = wall_pattern.wall_field

    def spy(pattern: Any, **asked: Any) -> Any:
        answer = real(pattern, **asked)
        calls.append((asked, answer))
        return answer

    wall_pattern.wall_field = spy
    try:
        _relief, plan, problems, pattern, _laid = Tessellations()._planned_laid(body)
        assert not problems, problems
        rt.wall_look(plan, max_cells=64, pattern=pattern)
    finally:
        wall_pattern.wall_field = real
    shaped = bool(plan.tiles) and plan.job.shape != "rectangle"
    batches = list(shaped_tiles._batches(plan.tiles, plan.row_seats)) if shaped else None
    if batches is not None:
        assert len(batches) == len(calls)
    found = []
    for at, (asked, answer) in enumerate(calls):
        for tile in range(answer.shape[1]):
            angled = batches is not None and batches[at][tile].angle is not None
            for layer in range(answer.shape[0]):
                on = bool(np.abs(answer[layer, tile]).max() > 1e-9)
                if asked["places"] is None:
                    place = float(asked["lefts"][tile] + asked["levels"][layer])
                    found.append((angled, True, place, on))
                    continue
                across = asked["places"][0][layer, tile]
                upward = asked["places"][1][layer, tile]
                upright = float(np.ptp(across)) < 1e-6
                place = float(np.mean(across if upright else upward))
                found.append((angled, upright, place, on))
    return plan, found


def wall_count_disagrees(
    plan: Any, found: list[tuple[bool, bool, float, bool]], settings: Any
) -> tuple[int, int, int]:
    """How many drawn layers disagree with the wall's own count, how many of
    the wall's layers are drawn both laid and plain, and how many were read,
    each layer counted from the wall's left edge or bottom the way it stacks.
    Pieces at their own angle keep their own count and are left out."""

    import math

    from clayline.wave import pattern_layer_is_active

    layer = plan.job.layer_mm
    seen: dict[tuple[bool, int], set[bool]] = {}
    wrong = 0
    for angled, upright, place, on in found:
        if angled:
            continue
        count = round((plan.wall_w if upright else plan.wall_h) / layer)
        number = min(max(math.floor(place / layer + 0.01), 0), count - 1)
        seen.setdefault((upright, number), set()).add(on)
        wrong += on != pattern_layer_is_active(settings, number, count)
    return wrong, sum(len(both) > 1 for both in seen.values()), len(seen)


@pytest.mark.parametrize(
    "wall", ["hexagons like the one asked for", "rectangles on their bottom edge"]
)
def test_skip_layers_counted_along_the_wall_run_on_from_tile_to_tile(wall: str) -> None:
    from clayline.weave_models import WeaveSettings

    body = copy.deepcopy(HEXAGONS if wall.startswith("hexagons") else BOTTOMS)
    body["pattern"] = weave(**BANDS)
    settings = WeaveSettings(**BANDS)
    for skips in (["tile"], ["wall"]):
        body["job"]["weave_skips"] = skips
        plan, found = _bands(body)
        wrong, split, layers = wall_count_disagrees(plan, found, settings)
        if skips == ["tile"]:
            # Each tile counts its own layers, from its own edge: not the
            # wall's count, and on hexagons in steps the bands break at the
            # joints.
            assert wrong > 0
            assert split > 0 or not wall.startswith("hexagons")
        else:
            # One count over the whole wall: every layer of the wall is laid
            # or plain on every tile it crosses, as the wall's count says.
            assert wrong == 0 and split == 0
            assert layers > 20


def test_skip_layers_along_the_wall_say_which_pieces_keep_their_own_count(
    client: TestClient,
) -> None:
    # Triangles print on different edges, but counted along the wall the
    # bands still run on: no word that they don't line up.
    along = copy.deepcopy(TRIANGLES)
    along["job"]["weave_skips"] = ["wall"]
    plan = client.post(PLAN, json={**along, "pattern": weave(layer_skip_enabled=True)}).json()
    assert plan["ok"] is True, plan["problems"]
    assert WARNED not in plan["warnings"]
    # Hexagons in steps leave some pieces standing at their own angle near
    # the oval: those keep their own count, and the potter is told.
    hexagons = copy.deepcopy(HEXAGONS)
    hexagons["job"]["weave_skips"] = ["wall"]
    plan = client.post(PLAN, json={**hexagons, "pattern": weave(**BANDS), "picture": False}).json()
    assert plan["ok"] is True, plan["problems"]
    assert ALONG_WARNED in plan["warnings"]
    assert plan["warning_kinds"][plan["warnings"].index(ALONG_WARNED)] == "wall"
    # Counted on each tile, as every wall before was: no word of it.
    hexagons["job"]["weave_skips"] = ["tile"]
    plan = client.post(PLAN, json={**hexagons, "pattern": weave(**BANDS), "picture": False}).json()
    assert ALONG_WARNED not in plan["warnings"]
    # A choice left over on a Weave without Skip layers counts nothing.
    hexagons["job"]["weave_skips"] = ["wall"]
    plan = client.post(PLAN, json={**hexagons, "pattern": weave(), "picture": False}).json()
    assert ALONG_WARNED not in plan["warnings"]
