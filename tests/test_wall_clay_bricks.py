"""The clay and printing time of a brick wall (requested 2026-12-07).

A brick wall's running figure was never filled: its pieces are worked out on
their own path (clayline.shaped_tiles.shaped_look), which was not handed the
counter.  Each piece is now counted as a rectangle tile is, every layer on its
own chord.  Small brick walls are saved for real and the figure must come
within 5% of their print files, piece by piece; a whole brick must count as
the rectangle tile at its place; and counting must change nothing else.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from test_tessellations_patterns import weave
from test_tessellations_pins import leaning_relief
from test_wall_clay import asked_with, print_of, saved, wall_payload

from clayline import relief_tiles as rt
from clayline import wall_clay
from clayline.webui import tessellations_work as tw

BRICKS = {"wall_width_mm": 160, "columns": 2, "rows": 2, "shape": "brick"}

# Small brick walls saved for real: level bricks with a cleat in their backs;
# level bricks from the ring; leaning bricks with a Weave; one-line level
# bricks with brackets; and leaning bricks the other way, standing on their
# top edge, with two bottom layers.
REAL_WALLS = {
    "level bricks with a cleat": (
        {**BRICKS, "design": "cleat", "brick_kind": "level", "stand_on": "right"},
        None,
        asked_with(None),
    ),
    "level bricks": (
        {**BRICKS, "design": "flat", "brick_kind": "level", "stand_on": "bottom"},
        None,
        asked_with(None),
    ),
    "leaning bricks with a weave": (
        {**BRICKS, "design": "flat", "brick_kind": "leaning", "stand_on": "bottom"},
        weave(2.0),
        asked_with(weave(2.0)),
    ),
    "one-line level bricks with brackets": (
        {**BRICKS, "design": "line", "brackets": True, "brick_kind": "level", "stand_on": "left"},
        None,
        asked_with(None),
    ),
    "leaning bricks on their top edge, bottom 2": (
        {
            **BRICKS,
            "design": "flat",
            "brick_kind": "leaning",
            "brick_angle_deg": -25,
            "stand_on": "top",
        },
        None,
        asked_with(None, bottom_layers=2),
    ),
}


@pytest.fixture(scope="module", params=list(REAL_WALLS))
def real_bricks(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> dict[str, Any]:
    from clayline.webui.app import wall_tile_print_file

    job, pattern, asked = REAL_WALLS[request.param]
    studio = tw.Tessellations(print_file=wall_tile_print_file)
    payload = wall_payload(job, pattern, height=80.0)
    planned = studio.plan({**payload, "print": print_of(asked)})
    status = saved(studio, payload, asked, tmp_path_factory.mktemp("bricks"))
    return {"planned": planned, "status": status}


def test_a_brick_walls_figure_comes_within_5_percent_of_its_print_files(
    real_bricks: dict[str, Any],
) -> None:
    planned, status = real_bricks["planned"], real_bricks["status"]
    assert planned["ok"] is True, planned["problems"]
    assert status["state"] == "finished", status
    assert status["print_files"]["without"] == []
    exact = status["print_files"]["clay"]
    clay = planned["clay"]
    assert clay is not None
    # Five pieces: a row of two whole bricks, then one and a part brick each side.
    assert clay["tiles"] == exact["tiles"] == len(planned["tiles"]) == 5
    # Each tile's figures by its name, in the order its files are written.
    assert list(clay["per_tile"]) == [name for row in planned["names"] for name in row]
    for key in ("volume_mm3", "wet_weight_g", "print_seconds"):
        assert clay[key] == pytest.approx(exact[key], rel=0.05), key
    assert clay["heaviest"]["name"] in {name for row in planned["names"] for name in row}
    folder = Path(status["folder"])
    for name in (name for row in planned["names"] for name in row):
        (gcode,) = folder.glob(f"*-{name}.gcode")
        stats = rt.print_stats(gcode.read_bytes())
        assert stats is not None
        tile = clay["per_tile"][name]
        for key in ("volume_mm3", "print_seconds"):
            assert tile[key] == pytest.approx(stats[key], rel=0.05), (name, key)


def _counted(plan: rt.WallPlan, pattern: Any | None) -> dict[str, Any]:
    counter = wall_clay.ClayCounter(plan, pattern, wall_clay.ClaySettings())
    rt.wall_numbers(plan, pattern, clay=counter)
    totals = counter.totals()
    assert totals is not None
    return totals


# Each edge with each design level bricks can stand on it with.
EDGE_DESIGNS = [
    (edge, design)
    for edge in rt.EDGES
    for design in ("flat", "cleat", "line")
    if design != "cleat" or edge in rt.HANGER_EDGES
]


@pytest.mark.parametrize("woven", [False, True], ids=["plain", "weave"])
@pytest.mark.parametrize(("edge", "design"), EDGE_DESIGNS)
def test_a_whole_brick_counts_as_the_rectangle_tile_at_its_place(
    edge: str, design: str, woven: bool
) -> None:
    # The bottom row of level bricks is the rectangle wall's bottom row, so
    # each of its bricks takes the clay and time that rectangle tile does.
    pattern = tw._pattern(weave(2.0)) if woven else None
    figures = []
    for shape in ("rectangle", "brick"):
        plan = rt.plan_wall(
            leaning_relief(),
            rt.TileJob(
                wall_width_mm=300.0,
                columns=2,
                rows=2,
                design=design,
                brackets=design == "line",
                stand_on=edge,
                shape=shape,
            ),
        )
        assert plan.ok, plan.problems
        per_tile = _counted(plan, pattern)["per_tile"]
        figures.append([per_tile[tile.name] for tile in rt.wall_tiles(plan) if tile.row == 0])
    rectangles, bricks = figures
    for theirs, ours in zip(rectangles, bricks, strict=True):
        for key in ("volume_mm3", "print_seconds"):
            assert ours[key] == pytest.approx(theirs[key], rel=1e-9), key


def _bricks(kind: str, edge: str, design: str = "flat") -> rt.WallPlan:
    plan = rt.plan_wall(
        leaning_relief(),
        rt.TileJob(
            wall_width_mm=300.0,
            columns=3,
            rows=3,
            design=design,
            stand_on=edge,
            shape="brick",
            brick_kind=kind,
        ),
    )
    assert plan.ok, plan.problems
    return plan


@pytest.mark.parametrize(
    ("kind", "edge", "design"),
    [
        ("level", "left", "flat"),
        ("level", "top", "line"),
        ("leaning", "bottom", "flat"),
        ("leaning", "top", "flat"),
    ],
)
def test_counting_changes_neither_a_brick_walls_picture_nor_its_numbers(
    kind: str, edge: str, design: str
) -> None:
    plan = _bricks(kind, edge, design)
    pattern = tw._pattern(weave(2.0))
    counter = wall_clay.ClayCounter(plan, pattern, wall_clay.ClaySettings())
    plain = rt.wall_look(plan, max_cells=20_000, pattern=pattern)
    counted = rt.wall_look(plan, max_cells=20_000, pattern=pattern, clay=counter)
    shade = lambda look: rt.png_bytes(rt.shaded(look["surface"], look["cell"], look["lines"]))  # noqa: E731
    assert shade(plain) == shade(counted)
    for key in ("eased", "eased_share", "lean_overstep", "line_breaks"):
        assert plain[key] == counted[key], key
    totals = counter.totals()
    assert totals is not None and totals["tiles"] == len(plan.tiles)
    assert list(totals["per_tile"]) == [tile.name for tile in plan.tiles]
    numbers_counter = wall_clay.ClayCounter(plan, pattern, wall_clay.ClaySettings())
    assert rt.wall_numbers(plan, pattern) == rt.wall_numbers(plan, pattern, clay=numbers_counter)
    # The same figure, with the picture or without it.
    assert numbers_counter.totals() == totals


def test_a_brick_plan_gives_the_same_clay_with_its_picture_and_without() -> None:
    studio = tw.Tessellations()
    payload = wall_payload(
        {**BRICKS, "design": "flat", "brick_kind": "leaning", "stand_on": "bottom"},
        weave(2.0),
        height=80.0,
    )
    pictured = studio.plan({**payload, "picture": True})
    unpictured = studio.plan({**payload, "picture": False})
    assert pictured["picture"] and not unpictured["picture"]
    assert pictured["clay"] is not None and pictured["clay"]["tiles"] == 5
    assert pictured["clay"] == unpictured["clay"]


def test_a_filled_brick_takes_more_clay_and_a_solid_one_is_said() -> None:
    plan = _bricks("level", "bottom")
    figures = {}
    for interior in ("hollow", "infill", "solid"):
        counter = wall_clay.ClayCounter(plan, None, wall_clay.ClaySettings(interior=interior))
        rt.wall_numbers(plan, None, clay=counter)
        figures[interior] = counter.totals()
    floored = wall_clay.ClayCounter(plan, None, wall_clay.ClaySettings(bottom_layers=2))
    rt.wall_numbers(plan, None, clay=floored)
    hollow = figures["hollow"]
    assert hollow is not None and floored.totals() is not None
    assert figures["infill"]["volume_mm3"] > hollow["volume_mm3"]
    assert figures["solid"]["volume_mm3"] > figures["infill"]["volume_mm3"]
    assert floored.totals()["volume_mm3"] > hollow["volume_mm3"]
    assert figures["solid"]["solid_inside"] is True and hollow["solid_inside"] is False


def test_a_counting_fault_on_bricks_costs_the_figure_and_nothing_else(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("counting failed")

    monkeypatch.setattr(wall_clay.ClayCounter, "_count_pieces", broken)
    studio = tw.Tessellations()
    payload = wall_payload({**BRICKS, "design": "flat", "brick_kind": "level"}, height=80.0)
    answer = studio.plan({**payload, "picture": True})
    assert answer["ok"] is True and answer["picture"].startswith("data:image/png")
    assert answer["clay"] is None
    assert studio.plan({**payload, "picture": False})["clay"] is None
