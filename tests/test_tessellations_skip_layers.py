"""Skip layers on a wall whose tiles print on different edges or to different
heights: each tile counts its own layers, so the potter is told they don't line
up from tile to tile (requested 2026-12-07; docs/plan-shaped-tiles.md, 5)."""

from __future__ import annotations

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
