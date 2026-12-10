"""One part tile never stops a wall that changes size smoothly (requested
2026-12-08; docs/plan-size-fields-and-outline-shapes.md, section 5, as built
after the second wave).

A part tile still failing once every join is done gets another go: a piece
chosen because it stands whole but left level by a member is built whole,
and the joins are tried again on what still fails.  What that makes is kept
only if the whole wall keeps every rule; otherwise the wall is refused with
the words it had.
"""

from __future__ import annotations

import numpy as np
import pytest
from test_tessellations_smooth_shapes import START, keeps_every_rule

from clayline import relief_tiles as rt
from clayline import size_fields as sf
from clayline import smooth_tiles as sm


def _worked_wall_polygon() -> rt.WallPlan:
    # The worked wall, 600 x 400 in 6 x 4, a six-sided place, smallest 47 mm.
    # A polygon place's first corner now sits to the right of its centre (the
    # shape tools' own line, merged 2026-12-09); turned 30 degrees, its
    # corners fall where this wall had them when it was written.
    return rt.plan_wall(
        rt.blank_relief(400.0 / 600.0),
        rt.TileJob(
            wall_width_mm=600.0,
            columns=6,
            rows=4,
            design="flat",
            tile_sizes="smooth",
            grow_fields=(
                sf.GrowField("polygon", 0.55, 0.45, 0.3, w=0.25, h=0.4, sides=6, turn=30.0),
            ),
            smallest_mm=47.0,
        ),
    )


def _start_wall(point: tuple[float, float, float], **job: object) -> rt.WallPlan:
    asked = {**START, "design": "flat", "grow_point": point, "smallest_mm": 22.0, **job}
    return rt.plan_wall(rt.blank_relief(0.5), rt.TileJob(**asked))  # type: ignore[arg-type]


def test_a_piece_left_level_that_stands_whole_is_built_whole() -> None:
    # On the worked wall's polygon place two neighbours joined into a part
    # tile left level, because the piece stood whole; left level it failed,
    # and the corner sliver beside it had nothing to join.  Built whole, it
    # stands, and the sliver joins it.
    plan = _worked_wall_polygon()
    keeps_every_rule(plan)
    assert any(tile.part for tile in plan.tiles)


@pytest.mark.parametrize("edge", ["left", "bottom"])
def test_a_sliver_that_could_join_nothing_joins_once_its_neighbours_are_joined(
    edge: str,
) -> None:
    # The starting wall cut flat, the point in the middle, the Reach at half
    # the width and the smallest tile 22 mm: refused before for a part tile
    # at the wall's edge.
    plan = _start_wall((0.5, 0.5, 0.5), stand_on=edge)
    keeps_every_rule(plan)


def test_a_wall_the_second_go_would_bring_back_with_a_narrower_gap_stays_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # With the point at (0.3, 0.6), every part tile stands after the second
    # go, but two pieces joined before it come 2.78 mm apart where the gap is
    # 3 mm, at a corner of the grid where the line between them bends.  The
    # wall keeps its refusal and its words.
    plan = _start_wall((0.3, 0.6, 0.5))
    assert not plan.ok
    (words,) = plan.problems
    assert words.startswith("The part tile ") and words.endswith(
        " at the wall's edge can't print. Move the point, or make the smallest tile bigger."
    )
    # Without the check of the whole wall it would plan, and break the rule.
    monkeypatch.setattr(sm, "_sound", lambda grid: True)
    unchecked = _start_wall((0.3, 0.6, 0.5))
    assert unchecked.ok
    with pytest.raises(AssertionError):
        keeps_every_rule(unchecked)


def _triangle_wall_with_an_oval() -> rt.WallPlan:
    # 900 x 300 in 9 x 3 triangles standing on their left edge, one turned
    # oval low on the wall.
    return rt.plan_wall(
        rt.blank_relief(300.0 / 900.0),
        rt.TileJob(
            wall_width_mm=900.0,
            columns=9,
            rows=3,
            design="flat",
            tile_sizes="smooth",
            shape="triangle",
            stand_on="left",
            grow_fields=(sf.GrowField("oval", 0.486, 0.172, 0.462, w=0.108, h=0.364, turn=30),),
        ),
    )


def test_a_piece_the_second_go_grows_pinched_narrower_than_a_coil_is_not_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Grown into the slivers beside it along the wall's edge, the part tile
    # makes a tall thin piece that stands, but pinches to under 4 mm part way
    # up, narrower than the 5 mm coil: no coil can be laid there and the tile
    # can't be made (found checking the second go, 2026-12-09).  The second
    # go is not kept.  Going back to before the joins, the slivers moved onto
    # the wall's edge first, brings the wall back with every tile keeping
    # every rule (found 2026-12-10); without that the wall keeps its refusal
    # and its words.
    keeps_every_rule(_triangle_wall_with_an_oval())
    monkeypatch.setattr(sm, "rewind", lambda *args: None)
    plan = _triangle_wall_with_an_oval()
    assert not plan.ok
    (words,) = plan.problems
    assert words.startswith("The part tile ") and words.endswith(
        " at the wall's edge can't print. Move the places, or make the smallest tile bigger."
    )
    # Without the check it would plan, and one of its tiles could not be made.
    monkeypatch.setattr(sm, "_pinched", lambda printed, kept, coil: False)
    unchecked = _triangle_wall_with_an_oval()
    assert unchecked.ok
    with pytest.raises(ValueError, match="could not be drawn cleanly"):
        keeps_every_rule(unchecked)


def test_a_layer_no_wider_than_a_coil_is_pinched() -> None:
    coil = 5.0
    # As it prints: a waist half way up, 4 mm wide, then 6 mm.
    for waist, pinched in ((4.0, True), (6.0, False)):
        side = (30.0 - waist) / 2.0
        right = ((30.0, 0.0), (30.0 - side, 50.0), (30.0, 100.0))
        printed = np.array(((0.0, 0.0), *right, (0.0, 100.0), (side, 50.0)))
        assert sm._pinched(printed, 100.0, coil) is pinched
        # Only the layers kept count: a top left out below the waist.
        assert sm._pinched(printed, 40.0, coil) is False


GROWN = {
    # The starting wall cut flat, the point low on the right, half the width.
    "rectangles": (600.0, 300.0, 6, 3, (0.8, 0.3, 0.5), {}),
    "level bricks": (600.0, 300.0, 6, 3, (0.8, 0.3, 0.5), {"shape": "brick"}),
    "tall diamonds": (
        900.0,
        300.0,
        9,
        3,
        (0.8, 0.3, 0.3),
        {"shape": "diamond", "diamond_kind": "tall", "stand_on": "bottom"},
    ),
}


@pytest.mark.parametrize("kind", list(GROWN))
def test_a_part_tile_no_join_brings_back_grows_into_its_neighbours(kind: str) -> None:
    # Refused before for a part tile at the wall's edge that printed neither
    # alone, nor with one or two neighbours, nor left level: it joins the
    # neighbour it shares the longest side with until the piece prints.
    width, height, across, up, point, shape = GROWN[kind]
    plan = rt.plan_wall(
        rt.blank_relief(height / width),
        rt.TileJob(
            wall_width_mm=width,
            columns=across,
            rows=up,
            design="flat",
            tile_sizes="smooth",
            grow_point=point,
            **shape,  # type: ignore[arg-type]
        ),
    )
    keeps_every_rule(plan)


def test_a_piece_grows_no_bigger_than_the_biggest_tile_asked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Every piece growing makes covers no more of the wall than the biggest
    # tile asked, with its gap; the corner slivers of this brick wall would
    # need more, so growing leaves it refused.  Going back to before the
    # joins, the slivers moved onto the wall's edge first, brings it back
    # with every brick keeping every rule (found 2026-12-10), and nothing
    # grown then is bigger either; without that it keeps its words.
    grown: list[float] = []
    real = sm.grow

    def watch(grid, failing, fails, most):  # type: ignore[no-untyped-def]
        before = dict(grid.cells)
        real(grid, failing, fails, most)
        grown.extend(
            grid.area(key) / most for key, cells in grid.cells.items() if before.get(key) != cells
        )

    monkeypatch.setattr(sm, "grow", watch)
    keeps_every_rule(_start_wall((0.5, 0.5, 0.3), shape="brick"))
    assert grown and max(grown) <= 1.0 + 1e-9
    monkeypatch.setattr(sm, "rewind", lambda *args: None)
    plan = _start_wall((0.5, 0.5, 0.3), shape="brick")
    assert not plan.ok
    (words,) = plan.problems
    assert words.startswith("The part brick ") and words.endswith(
        " at the wall's edge can't print. Move the point, or make the smallest brick bigger."
    )
