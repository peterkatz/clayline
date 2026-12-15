"""Automatic tile counts for walls whose wet tiles exceed the printer's travel."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_tessellations_api import PLAN, TILE, loaded, refusal

from clayline.webui.app import create_app


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


def wall(width: float, height: float, **settings: Any) -> dict[str, Any]:
    return {
        "blank": {"height_mm": height},
        "job": {"wall_width_mm": width, "columns": 1, "rows": 1, "design": "flat", **settings},
    }


def fit(client: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    response = client.post(PLAN, json={**body, "fit_grid": True})
    assert response.status_code == 200, response.text
    return response.json()


def test_shrinkage_adds_one_row_and_keeps_the_finished_wall(client: TestClient) -> None:
    width, height = 67.873 * 25.4, 23 * 25.4
    body = wall(width, height, columns=6, rows=2, design="cleat", shrinkage_percent=20)
    original = client.post(PLAN, json=body).json()
    assert not original["ok"] and "fit_grid" not in original
    assert original["facts"]["tiles"] == 12
    assert original["facts"]["tile_printed"][1] == pytest.approx(363.25)

    # Only the preview asks for a replacement. Until the editor applies it,
    # both the numbers and the refusal to print describe the original grid.
    answer = fit(client, body)
    grid = answer.pop("fit_grid")
    assert grid == {"columns": 6, "rows": 3}
    assert answer == original
    tile = client.post(TILE, json={**body, "fit_grid": True, "row": 0, "column": 0})
    assert refusal(tile, 400, "tessellations_wall_blocked") == original["problems"][0]

    body["job"].update(grid)
    fitted = fit(client, body)
    assert fitted["ok"] and not fitted.get("fit_grid")
    facts = fitted["facts"]
    assert facts["tiles"] == 18
    assert facts["wall_fired"] == pytest.approx([width, height])
    assert facts["shrinkage_percent"] == 20
    assert facts["tile_printed"][1] == pytest.approx((height - 6) / 3 / 0.8)


def test_a_joint_and_shrinkage_at_the_exact_limits_need_no_extra_tiles(client: TestClient) -> None:
    # Left edge down: 710 mm standing, 355.6 mm along the bed, one fired joint each way.
    width, height = 2 * 710 * 0.8 + 5, 2 * 355.6 * 0.8 + 5
    body = wall(width, height, columns=2, rows=2, joint_mm=5, shrinkage_percent=20)
    exact = fit(client, body)
    assert exact["ok"] and not exact.get("fit_grid")
    body["blank"]["height_mm"] += 0.01
    assert fit(client, body)["fit_grid"] == {"columns": 2, "rows": 3}


@pytest.mark.parametrize(
    ("edge", "across", "up"), [("left", 4, 4), ("right", 4, 4), ("bottom", 7, 3), ("top", 7, 3)]
)
def test_both_axes_follow_the_print_edge_and_profile(
    client: TestClient, edge: str, across: int, up: int
) -> None:
    # The model gives 820 by 492 mm. This printer has 124.6 mm usable bed and 240 mm Z.
    job = {
        "wall_width_mm": 820,
        "columns": 1,
        "rows": 1,
        "joint_mm": 5,
        "design": "flat",
        "stand_on": edge,
        "profile": "eazao-zero",
    }
    answer = fit(client, {"relief_id": loaded(client)["relief_id"], "job": job})
    assert answer["fit_grid"] == {"columns": across, "rows": up}


def test_fitting_checks_the_tiles_created_by_the_new_grid(client: TestClient) -> None:
    # The second row introduces a turned tile whose width now runs along the bed.
    alternating = fit(client, wall(400, 400, alternate="rows"))
    assert alternating["fit_grid"] == {"columns": 2, "rows": 2}
    # The curved edge puts a two-row scale at 362 mm despite a nominal 348.5 mm height.
    scales = fit(client, wall(300, 700, columns=2, shape="fish_scale"))
    assert scales["fit_grid"] == {"columns": 2, "rows": 3}
    # Three rows of nested diamonds still stand nearly the full wall height.
    # The fourth brings them inside the printer height without needing a fifth.
    diamonds = wall(700, 1000, columns=2, rows=2, shape="diamond", stand_on="bottom")
    assert fit(client, diamonds)["fit_grid"] == {"columns": 2, "rows": 4}
    # Narrowing the bricks also requires shorter rows to keep them balanced.
    bricks = wall(
        700, 1800, columns=2, rows=2, shape="brick", brick_kind="leaning", stand_on="bottom"
    )
    assert fit(client, bricks)["fit_grid"] == {"columns": 4, "rows": 7}


@pytest.mark.parametrize(
    "body",
    [
        wall(150, 150, body_depth_mm=400),  # Adding tiles cannot fix the depth.
        wall(150, 400, body_depth_mm=400),  # Both too long and too deep.
        wall(150, 400, shrinkage_percent=50),  # Invalid input.
        wall(80, 73_000),  # More than 200 rows.
        wall(2_000, 60_000, columns=60),  # Under 200 rows but over 10,000 tiles.
    ],
)
def test_unfixable_walls_keep_their_problems(client: TestClient, body: dict[str, Any]) -> None:
    answer = fit(client, body)
    assert not answer["ok"] and answer["problems"] and not answer.get("fit_grid")
