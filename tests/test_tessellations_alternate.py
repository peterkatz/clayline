"""Alternate the edge tiles stand on (requested 2026-12-08).

docs/plan-size-fields-and-outline-shapes.md, section 13.2: every other tile,
or every other row, stands on the edge a quarter turn from the one chosen, so
its coil lines run the other way on the wall.  The invariant, which is the
test: every tile of an alternating wall prints byte for byte as the same tile
of that wall stood wholly on that tile's edge.  With Alternate off every wall
is built exactly as before.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from test_tessellations_pins import leaning_relief

from clayline import relief_tiles as rt


def job(**chosen: Any) -> rt.TileJob:
    values: dict[str, Any] = {
        "wall_width_mm": 300.0,
        "columns": 3,
        "rows": 3,
        "design": "flat",
        "stand_on": "left",
    }
    values.update(chosen)
    return rt.TileJob(**values)


def planned(**chosen: Any) -> rt.WallPlan:
    plan = rt.plan_wall(leaning_relief(), job(**chosen))
    assert plan.ok, plan.problems
    return plan


def stood_wholly(plan: rt.WallPlan, edge: str, **more: Any) -> rt.WallPlan:
    """The same wall with every tile standing on ``edge`` and Alternate off."""

    whole = rt.plan_wall(
        leaning_relief(), replace(plan.job, stand_on=edge, alternate="off", **more)
    )
    assert whole.ok, whole.problems
    return whole


def file_of(mesh: rt.TileMesh) -> tuple[str, bytes, str, str]:
    return rt.obj_text(mesh, title="t"), rt.stl_bytes(mesh, title="t"), mesh.note, mesh.edge


def sheet_of(plan: rt.WallPlan) -> str:
    """The wall's tile sheet, from a small picture of it."""

    look = rt.wall_look(plan, max_cells=20_000)
    picture = rt.png_bytes(rt.shaded(look["surface"], look["cell"], look["lines"]))
    return rt.tile_sheet_html(plan, look, picture)


def same_as_stood_wholly(plan: rt.WallPlan, **more: Any) -> dict[str, str]:
    """Check every tile against the wall stood wholly on its edge; the edges."""

    walls = {edge: stood_wholly(plan, edge, **more) for edge in {t.edge for t in plan.tiles}}
    edges = {}
    for tile in plan.tiles:
        whole = walls[tile.edge]
        twin = next(t for t in rt.wall_tiles(whole) if t.name == tile.name)
        assert twin.outline == tile.outline
        assert (twin.row, twin.column) == (tile.row, tile.column)
        mine = rt.build_tile(plan, tile.row, tile.column)
        theirs = rt.build_tile(whole, twin.row, twin.column)
        assert file_of(mine) == file_of(theirs), tile.name
        assert mine.facts == theirs.facts, tile.name
        edges[tile.name] = tile.edge
    return edges


@pytest.mark.parametrize("design", ["flat", "line"])
@pytest.mark.parametrize("stand_on", ["left", "bottom"])
def test_every_other_tile_prints_as_the_wall_stood_wholly_on_its_edge(
    design: str, stand_on: str
) -> None:
    plan = planned(design=design, stand_on=stand_on, alternate="tiles")
    edges = same_as_stood_wholly(plan)
    turned = rt.TURNED_EDGE[stand_on]
    for tile in plan.tiles:
        want = turned if (tile.row + tile.column) % 2 else stand_on
        assert edges[tile.name] == want


@pytest.mark.parametrize("design", ["flat", "line"])
def test_every_other_row_prints_as_the_wall_stood_wholly_on_its_edge(design: str) -> None:
    plan = planned(design=design, alternate="rows")
    edges = same_as_stood_wholly(plan)
    for tile in plan.tiles:
        assert edges[tile.name] == ("bottom" if tile.row % 2 else "left")


@pytest.mark.parametrize("design", ["flat", "line"])
@pytest.mark.parametrize("alternate", ["tiles", "rows"])
def test_level_bricks_alternate_by_their_place_along_the_row(design: str, alternate: str) -> None:
    plan = planned(design=design, shape="brick", alternate=alternate, columns=3, rows=4)
    edges = same_as_stood_wholly(plan)
    for tile in plan.tiles:
        turned = (tile.row + tile.column) % 2 if alternate == "tiles" else tile.row % 2
        if not tile.part:
            assert edges[tile.name] == ("bottom" if turned else "left")
    assert {"left", "bottom"} <= set(edges.values())


@pytest.mark.parametrize("design", ["flat", "line"])
@pytest.mark.parametrize("shape", ["rectangle", "brick"])
@pytest.mark.parametrize("alternate", ["tiles", "rows"])
def test_tiles_in_steps_alternate_by_their_cell_on_the_finest_grid(
    shape: str, alternate: str, design: str
) -> None:
    chosen = {
        "design": design,
        "shape": shape,
        "alternate": alternate,
        "tile_sizes": "steps",
        "grow_point": (0.3, 0.4, 0.35),
        "wall_width_mm": 600.0,
        "columns": 3,
        "rows": 3,
    }
    plan = planned(**chosen)
    sizes = 1 + max(tile.size for tile in plan.tiles)
    assert sizes > 1
    # The wall stood wholly on the other edge is split the same way.
    edges = same_as_stood_wholly(plan, sizes=sizes)
    assert {"left", "bottom"} <= set(edges.values())
    turned = [tile for tile in plan.tiles if tile.edge == "bottom"]
    if shape == "rectangle":
        # A bigger tile always starts on an even cell of the finest grid, so
        # only the smallest tiles turn (measured 2026-12-08, left to the
        # owner in the plan's As built note).
        assert {tile.size for tile in turned} == {sizes - 1}
    # The sheet counts them rather than saying every other tile.
    sheet = sheet_of(plan)
    assert (
        f"{len(turned):,} of the {len(plan.tiles):,} tiles stand on their bottom edge, so their "
        "coil lines run across the wall; the rest stand on their left edge."
    ) in sheet
    assert "Every other" not in sheet


def test_with_alternate_off_every_wall_is_built_as_before() -> None:
    for chosen in (
        {},
        {"design": "line"},
        {"shape": "brick"},
        {"stand_on": "bottom"},
    ):
        off = rt.plan_wall(leaning_relief(), job(**chosen))
        before = rt.plan_wall(leaning_relief(), job(alternate="off", **chosen))
        assert off.tiles == before.tiles
        assert not off.edge_plans and not off.kept
        if not off.tiles:
            assert all(tile.edge == off.job.stand_on for tile in rt.wall_tiles(off))


# ------------------------------------------------------- judged on its own edge


def test_nothing_is_laid_over_air_on_either_edge() -> None:
    from clayline import tile_sag

    for chosen in ({"alternate": "tiles"}, {"alternate": "rows", "shape": "brick", "rows": 4}):
        plan = planned(**chosen)
        limit = tile_sag.sag_limit(plan.job.coil_mm, None)
        numbers = rt.wall_numbers(plan, None, sag=limit)
        assert numbers["sag"], "every tile measured"
        assert not [key for key, sag in numbers["sag"].items() if sag.risky]


def test_a_tile_left_out_turns_no_other() -> None:
    """The oval leaves the corner tiles off the wall; every tile it keeps whole
    stands on the edge its place gives it, as on the uncut wall, and every
    piece it cuts is the piece the oval wall stood wholly on that place's edge
    cuts: the piece rules try the place's edge first."""

    plain = planned(alternate="tiles", columns=8, rows=6)
    oval = planned(alternate="tiles", columns=8, rows=6, outline="oval")
    plain_edges = {tile.name: tile.edge for tile in plain.tiles}
    kept = {tile.name.split("-")[0] for tile in oval.tiles}
    assert set(plain_edges) - kept, "the oval leaves some tiles off the wall"
    whole = [tile for tile in oval.tiles if tile.cut_from is None]
    assert whole and any(tile.cut_from is not None for tile in oval.tiles)
    for tile in whole:
        assert tile.edge == plain_edges[tile.name], tile.name
    walls = {edge: stood_wholly(oval, edge) for edge in set(plain_edges.values())}
    for tile in oval.tiles:
        place = plain_edges[tile.name.split("-")[0]]
        twin = next(t for t in rt.wall_tiles(walls[place]) if t.name == tile.name)
        assert (twin.edge, twin.outline) == (tile.edge, tile.outline), tile.name
        mine = rt.build_tile(oval, tile.row, tile.column)
        theirs = rt.build_tile(walls[place], twin.row, twin.column)
        assert file_of(mine) == file_of(theirs), tile.name


def test_whole_tiles_too_small_on_the_turned_edge_stay_on_the_chosen_edge_and_are_named() -> None:
    # Tiles under four coils wide: on their left edge they stand 4 coils
    # long; on their bottom edge they would be too short along each layer.
    relief = rt.blank_relief(0.5)
    plan = rt.plan_wall(relief, job(alternate="tiles", columns=17, rows=3, wall_width_mm=300.0))
    assert plan.ok, plan.problems
    width = plan.fired(plan.tile_w)
    assert width < 4 * plan.job.coil_mm
    assert all(tile.edge == "left" for tile in plan.tiles)
    turned = [t.name for t in plan.tiles if (t.row + t.column) % 2]
    assert list(plan.kept) == turned
    assert plan.kept_says == (
        f"{len(turned)} tiles stand on their left edge too: on their bottom edge they are "
        f"{rt._short(width)} mm wide, too small to print with a {plan.job.coil_mm:g} mm coil."
    )
    facts = rt.wall_facts(plan)["alternate"]
    assert facts["kept"] == turned and facts["turned"] == []
    sheet = sheet_of(plan)
    assert "Every tile stands on its left edge, so its coil lines run up the wall." in sheet
    assert "Every other" not in sheet
    assert plan.kept_says in sheet and f"<b>{turned[0]}</b>" in sheet


def test_only_tiles_the_outline_keeps_whole_are_named_as_kept_on_the_chosen_edge() -> None:
    """The oval cuts some of the narrow tiles and leaves others off: those are
    pieces, standing where the piece rules put them, or gone, and only the
    whole tiles still on the wall are counted and named."""

    relief = rt.blank_relief(0.5)
    asked = job(alternate="tiles", columns=17, rows=3, wall_width_mm=300.0)
    plain = rt.plan_wall(relief, asked)
    oval = rt.plan_wall(relief, replace(asked, outline="oval"))
    assert plain.ok and oval.ok, (plain.problems, oval.problems)
    whole = {tile.name for tile in oval.tiles if tile.cut_from is None}
    assert set(oval.kept) < set(plain.kept), "the oval cuts or leaves out some kept tiles"
    assert oval.kept and set(oval.kept) <= whole
    assert oval.kept_says.startswith(f"{len(oval.kept)} tiles stand on their left edge too: ")
    assert all(oval.tiles[[t.name for t in oval.tiles].index(n)].edge == "left" for n in oval.kept)


def test_a_size_that_fits_the_bed_on_one_edge_only_is_refused_naming_that_edge() -> None:
    from clayline.profiles import load_profile

    bounds = load_profile("potterbot-xl").work_bounds
    bed = bounds.max_x - bounds.min_x - rt.BED_MARGIN_MM
    tall = bounds.max_z
    # A tile between the printer's height and its bed's length: standing on
    # its left edge it lies along the bed, on its bottom edge it stands up,
    # so it fits on one of the two only.
    low, high = sorted((bed, tall))
    size = (low + high) / 2.0
    assert high - low > 10.0
    narrow = 60.0
    edge = "left" if bed > tall else "bottom"
    other = rt.TURNED_EDGE[edge]
    # One column of tiles ``size`` tall, two rows.
    relief = rt.blank_relief((2 * size + 3.0) / narrow)
    alone = rt.plan_wall(relief, job(wall_width_mm=narrow, columns=1, rows=2, stand_on=edge))
    assert alone.ok, alone.problems
    alternating = rt.plan_wall(
        relief,
        job(wall_width_mm=narrow, columns=1, rows=2, stand_on=edge, alternate="tiles"),
    )
    assert not alternating.ok
    assert len(alternating.problems) == 1
    words = alternating.problems[0]
    assert words.startswith(f"On their {other} edge the tiles ")
    # Turned only for Alternate, the tiles fit with it off, and the words say
    # so (found on review, 2026-12-09).
    assert words.endswith("Use more rows, or turn Alternate off.")


# ---------------------------------------------------------------- at the joints


def level_ridges(aspect: float = 0.6) -> rt.Relief:
    """Ridges that run level along the wall, steep enough to ease on a tile
    whose layers climb across them."""

    rows, columns = 120, 40
    y = np.arange(rows)[:, None] * np.ones((1, columns))
    heights = (np.floor(y / 12) % 2).astype(np.float64)
    return rt.Relief(
        heights=heights, aspect=aspect, depth_per_width=0.04, source="ridges", name="ridges"
    )


def test_level_ridges_are_eased_on_the_tiles_standing_on_their_bottom_edge_only() -> None:
    from clayline.webui import tessellations_work as tw

    plan = rt.plan_wall(level_ridges(), job(stand_on="bottom", alternate="tiles"))
    assert plan.ok, plan.problems
    eased = {}
    for tile in plan.tiles:
        eased[tile.name] = (tile.edge, rt.build_tile(plan, tile.row, tile.column).facts["eased_mm"])
    assert all(mm > 0.5 for edge, mm in eased.values() if edge == "bottom")
    assert all(mm < 1e-6 for edge, mm in eased.values() if edge == "left")
    studio = tw.Tessellations()
    studio._reliefs["ridges"] = level_ridges()
    answer = studio.plan({"relief_id": "ridges", "job": {**job_sent(plan.job)}, "picture": False})
    assert answer["ok"], answer["problems"]
    assert answer["eased"]["most_mm"] > 0.5
    assert tw._EASED_EACH_EDGE in answer["alternate"]["lines"]


@pytest.mark.parametrize(("shape", "stand_on"), [("brick", "left"), ("rectangle", "bottom")])
def test_the_3d_view_shows_each_tile_as_the_wall_stood_wholly_on_its_edge(
    shape: str, stand_on: str
) -> None:
    """Level ridges ease differently on each edge: inside every tile's box the
    3D view's face is the face of the wall stood wholly on that tile's edge."""

    plan = rt.plan_wall(
        level_ridges(), job(shape=shape, rows=4, stand_on=stand_on, alternate="tiles")
    )
    assert plan.ok, plan.problems
    walls = {
        edge: rt.plan_wall(level_ridges(), replace(plan.job, stand_on=edge, alternate="off"))
        for edge in {tile.edge for tile in plan.tiles}
    }
    assert len(walls) == 2
    mine = rt.wall_surface(plan, max_cells=20_000)
    theirs = {edge: rt.wall_surface(wall, max_cells=20_000) for edge, wall in walls.items()}
    step_u, step_v = mine["step"]
    differ = False
    for tile in plan.tiles:
        left, bottom, width, height = tile.box
        cells = (
            slice(int(np.ceil(bottom / step_v)), int(np.floor((bottom + height) / step_v))),
            slice(int(np.ceil(left / step_u)), int(np.floor((left + width) / step_u))),
        )
        face = mine["heights"][cells]
        assert face.size
        np.testing.assert_allclose(face, theirs[tile.edge]["heights"][cells], atol=1e-6)
        other = theirs[rt.TURNED_EDGE[tile.edge]]["heights"][cells]
        differ = differ or float(np.max(np.abs(face - other))) > 0.05
    assert differ, "the two edges ease the ridges differently"


def job_sent(chosen: rt.TileJob) -> dict[str, Any]:
    """A job as the page sends it."""

    return {
        "wall_width_mm": chosen.wall_width_mm,
        "columns": chosen.columns,
        "rows": chosen.rows,
        "design": chosen.design,
        "stand_on": chosen.stand_on,
        "alternate": chosen.alternate,
        "shape": chosen.shape,
    }


def test_a_weave_that_oversteps_on_one_edge_only_names_those_tiles_and_alternate_off() -> None:
    from test_tessellations_risk import level
    from test_wall_clay import asked_with, print_of, wall_payload

    from clayline.webui import tessellations_work as tw

    studio = tw.Tessellations()
    # A Weave whose ridges run level along the wall, deep and close together
    # (as test_tessellations_risk finds): it steps the face from one layer to
    # the next on a tile standing on its bottom edge, and runs along each
    # layer on one standing on its left edge.
    pattern = level(12.0, 20.0)
    sent = {"wall_width_mm": 240, "columns": 2, "rows": 2, "design": "flat", "alternate": "tiles"}
    answer = studio.plan(
        {**wall_payload(sent, pattern, height=240.0), "print": print_of(asked_with(pattern))}
    )
    assert answer["ok"], answer["problems"]
    sagging = answer["sag"]
    assert sagging and {item["edge"] for item in sagging} == {"bottom"}
    assert {item["name"] for item in sagging} == {"r01c02", "r02c01"}
    for item in sagging:
        assert "Alternate off" in item["says"]
        assert "Left or Right edge" not in item["says"]
    line = next(line for line in answer["alternate"]["lines"] if line.startswith("Only tiles"))
    assert line.startswith("Only tiles on their bottom edge may sag: 2 tiles, shown in red. ")
    assert "Alternate off" in line and "Left or Right edge" not in line
    warning = answer["warnings"][answer["warning_kinds"].index("sag")]
    assert "Alternate off" in warning and "Left or Right edge" not in warning
    # The same wall with Alternate off stands every tile on its left edge,
    # and none of them sags.
    off = studio.plan(
        {
            **wall_payload({**sent, "alternate": "off"}, pattern, height=240.0),
            "print": print_of(asked_with(pattern)),
        }
    )
    assert off["ok"] and off["sag"] == []


def test_skip_layers_on_makes_a_basket_weave_and_says_so() -> None:
    from test_tessellations_patterns import weave
    from test_wall_clay import asked_with, print_of, wall_payload

    from clayline.webui import tessellations_work as tw

    studio = tw.Tessellations()
    pattern = weave(1.0, wavelength=60, layer_skip_enabled=True, fade_in_layers=3)
    sent = {"wall_width_mm": 160, "columns": 2, "rows": 2, "design": "flat"}
    for alternate in ("off", "rows"):
        answer = studio.plan(
            {
                **wall_payload({**sent, "alternate": alternate}, pattern, height=100.0),
                "print": print_of(asked_with(pattern)),
            }
        )
        assert answer["ok"], answer["problems"]
        if alternate == "off":
            assert "alternate" not in answer
            assert "alternate" not in answer["facts"]
            continue
        assert tw._SKIP_LAYERS_MIXED not in answer["warnings"]
        assert tw._SKIP_BASKET in answer["alternate"]["lines"]
        assert tw._FADES_TURN in answer["alternate"]["lines"]
        assert tw._FADES_ALONG_TURN not in answer["alternate"]["lines"]
    # Counted along the wall (requested 2026-12-10), the fades start from the
    # wall's edge, so the line says that instead.
    along = {**sent, "alternate": "rows", "weave_skips": ["wall"]}
    answer = studio.plan(
        {
            **wall_payload(along, pattern, height=100.0),
            "print": print_of(asked_with(pattern)),
        }
    )
    assert answer["ok"], answer["problems"]
    assert tw._FADES_ALONG_TURN in answer["alternate"]["lines"]
    assert tw._FADES_TURN not in answer["alternate"]["lines"]


@pytest.mark.parametrize(
    "chosen",
    [
        {"shape": "brick", "rows": 4},
        {"wall_width_mm": 600, "tile_sizes": "steps", "grow_point": [0.3, 0.4, 0.35]},
    ],
)
def test_skip_layers_still_warns_where_tiles_on_one_edge_print_to_different_heights(
    chosen: dict[str, Any],
) -> None:
    """Part bricks and smaller tiles print fewer layers than the tiles beside
    them on the same edge, so their skipped layers don't line up with Alternate
    on any more than off: the wall's warning stays, beside the basket weave."""

    from test_tessellations_patterns import weave
    from test_wall_clay import asked_with, print_of, wall_payload

    from clayline.webui import tessellations_work as tw

    studio = tw.Tessellations()
    pattern = weave(1.0, wavelength=60, layer_skip_enabled=True)
    sent = {"wall_width_mm": 300, "columns": 3, "rows": 3, "design": "flat", **chosen}
    for alternate in ("off", "tiles"):
        answer = studio.plan(
            {
                **wall_payload({**sent, "alternate": alternate}, pattern, height=200.0),
                "print": print_of(asked_with(pattern)),
            }
        )
        assert answer["ok"], answer["problems"]
        assert tw._SKIP_LAYERS_MIXED in answer["warnings"], alternate
        if alternate != "off":
            assert tw._SKIP_BASKET in answer["alternate"]["lines"]


def test_skip_layers_counted_along_the_wall_line_up_on_each_edge_of_a_basket_weave() -> None:
    """Counted along the wall (requested 2026-12-10), the tiles on each edge
    count from the wall's own edge the way their layers stack: upright bands
    on the tiles on their left edge, level bands on the turned ones, each
    running on from tile to tile, smaller tiles in steps too, so nothing is
    said of bands that don't line up and the basket weave is still said."""

    from test_tessellations_patterns import weave
    from test_tessellations_skip_layers import _bands, wall_count_disagrees
    from test_wall_clay import asked_with, print_of, wall_payload

    from clayline.weave_models import WeaveSettings
    from clayline.webui import tessellations_work as tw

    skipping = {"layer_skip_enabled": True, "layer_skip_start": 4, "layer_skip_on": 3}
    pattern = weave(1.0, wavelength=60, **skipping)
    sent = {
        "wall_width_mm": 600,
        "columns": 3,
        "rows": 3,
        "design": "flat",
        "tile_sizes": "steps",
        "grow_point": [0.3, 0.4, 0.35],
        "alternate": "tiles",
        "weave_skips": ["wall"],
    }
    body = wall_payload(sent, pattern, height=200.0)
    answer = tw.Tessellations().plan({**body, "print": print_of(asked_with(pattern))})
    assert answer["ok"], answer["problems"]
    assert tw._SKIP_LAYERS_MIXED not in answer["warnings"]
    assert tw._SKIP_BASKET in answer["alternate"]["lines"]
    plan, found = _bands(body)
    assert {upright for _angled, upright, _place, _on in found} == {True, False}
    wrong, split, layers = wall_count_disagrees(plan, found, WeaveSettings(**skipping))
    assert wrong == 0 and split == 0 and layers > 20


# ------------------------------------------------------------ where it's offered


@pytest.mark.parametrize(
    ("chosen", "reason"),
    [
        ({"design": "cleat"}, "hanger"),
        ({"design": "ledge"}, "hanger"),
        ({"shape": "hexagon"}, "hexagon"),
        ({"shape": "triangle"}, "triangle"),
        ({"shape": "diamond"}, "diamond"),
        ({"shape": "diamond", "diamond_kind": "wide"}, "wide_diamond"),
        ({"shape": "brick", "brick_kind": "leaning", "stand_on": "bottom"}, "leaning"),
        ({"shape": "fish_scale"}, "fish_scale"),
        ({"tile_sizes": "smooth", "grow_point": (0.5, 0.5, 0.3)}, "smooth"),
    ],
)
def test_greyed_where_a_quarter_turn_cannot_print_with_the_reason(
    chosen: dict[str, Any], reason: str
) -> None:
    from clayline.webui import tessellations_work as tw

    asked = job(alternate="tiles", wall_width_mm=600.0, columns=4, rows=3, **chosen)
    assert rt.alternate_refusal(asked) == rt.ALTERNATE_GREYED[reason]
    assert not rt.alternates(asked)
    plan = rt.plan_wall(leaning_relief(), asked)
    assert plan.job.alternate == "off"
    assert not plan.edge_plans and not plan.kept
    assert "alternate" not in rt.wall_facts(plan)
    # The server reads it as off too.
    sent = {key: getattr(asked, key) for key in ("wall_width_mm", "columns", "rows", "design")}
    sent.update({key: value for key, value in chosen.items() if key != "grow_point"})
    if "grow_point" in chosen:
        sent["grow_point"] = list(chosen["grow_point"])
    read, problems = tw._job({**sent, "alternate": "tiles"})
    assert not problems and read is not None and read.alternate == "off"


def test_every_shape_kind_and_design_is_offered_or_greyed_with_a_reason() -> None:
    """Every shape, kind of brick or diamond, tile size and design either takes
    Alternate (rectangles and level bricks, Flat and One-line, not Smoothly)
    or has its reason, and the page carries the same words."""

    import re

    for shape in rt.SHAPES:
        for brick_kind in rt.BRICK_KINDS:
            for diamond_kind in rt.DIAMOND_KINDS:
                for tile_sizes in rt.TILE_SIZES:
                    for design in rt.DESIGNS:
                        asked = job(
                            alternate="tiles",
                            shape=shape,
                            brick_kind=brick_kind,
                            diamond_kind=diamond_kind,
                            tile_sizes=tile_sizes,
                            grow_point=(0.5, 0.5, 0.3),
                            design=design,
                        )
                        offered = (
                            (shape == "rectangle" or (shape == "brick" and brick_kind == "level"))
                            and design in ("flat", "line")
                            and not rt.is_smooth(asked)
                        )
                        why = rt.alternate_refusal(asked)
                        assert (why is None) == offered, asked
                        assert why is None or why in rt.ALTERNATE_GREYED.values()
                        assert rt.alternates(asked) == offered
    page = (Path(rt.__file__).parent / "webui" / "static" / "tessellations.js").read_text(
        encoding="utf-8"
    )
    joined = re.sub(r'"\s*\+\s*"', "", re.sub(r'"\s*\n\s*\+\s*"', "", page))
    for words in rt.ALTERNATE_GREYED.values():
        assert f'"{words}"' in joined, words


def test_a_wall_of_rectangles_and_level_bricks_takes_it() -> None:
    for chosen in (
        {},
        {"design": "line"},
        {"shape": "brick"},
        {"tile_sizes": "steps", "grow_point": (0.5, 0.5, 0.3)},
        {"outline": "oval"},
    ):
        assert rt.alternate_refusal(job(alternate="rows", **chosen)) is None


# ------------------------------------------------------------ saved for real


def top_layer(print_file: Path) -> float:
    """The height of the highest layer a print file lays clay along."""

    z = None
    highest = 0.0
    for line in print_file.read_text(encoding="utf-8").splitlines():
        if not line.startswith(("G0 ", "G1 ")):
            continue
        words = {word[0]: word[1:] for word in line.split(";")[0].split()[1:]}
        if "Z" in words:
            z = float(words["Z"])
        # Clay laid along a layer moves X or Y; the end's lift and pressure
        # relief moves neither.
        moves = "X" in words or "Y" in words
        if line.startswith("G1 ") and "E" in words and moves and z is not None:
            highest = max(highest, z)
    return highest


def test_a_real_save_prints_each_tile_as_the_wall_stood_wholly_on_its_edge(
    tmp_path: Path,
) -> None:
    """Saved with print files and a Weave that skips layers: every tile's print
    file is the one the wall stood wholly on that tile's edge prints, the
    sheet marks each edge, and the joint figure is the print files' own."""

    from test_tessellations_patterns import weave
    from test_wall_clay import asked_with, print_of, saved, wall_payload

    from clayline.webui import tessellations_work as tw
    from clayline.webui.app import wall_tile_print_file

    studio = tw.Tessellations(print_file=wall_tile_print_file)
    pattern = weave(1.0, wavelength=60, layer_skip_enabled=True)
    asked = asked_with(pattern)
    # Tiles 78.5 by 48.5 mm: neither is whole 1.5 mm layers.
    sent = {"wall_width_mm": 160, "columns": 2, "rows": 2, "design": "flat"}
    walls = {
        "alternating": {**sent, "alternate": "tiles"},
        "left": sent,
        "bottom": {**sent, "stand_on": "bottom"},
    }
    files: dict[str, dict[str, Path]] = {}
    meshes: dict[str, dict[str, Path]] = {}
    answers: dict[str, dict[str, Any]] = {}
    # Every wall at the plain wall's own depth, read from the planner.
    first = studio.plan({**wall_payload(sent, pattern, height=100.0), "print": print_of(asked)})
    depth = first["facts"]["tile_depth_fired"][0]
    for name, chosen in walls.items():
        payload = wall_payload({**chosen, "body_depth_mm": depth}, pattern, height=100.0)
        answers[name] = studio.plan({**payload, "print": print_of(asked)})
        assert answers[name]["ok"], answers[name]["problems"]
        status = saved(studio, payload, asked, tmp_path / name)
        assert status["state"] == "finished", status
        assert status["print_files"]["without"] == []
        files[name] = {
            path.stem.rsplit("-", 1)[-1]: path for path in (tmp_path / name).rglob("*.gcode")
        }
        meshes[name] = {
            path.stem.rsplit("-", 1)[-1]: path
            for path in (tmp_path / name).rglob("*")
            if path.suffix in (".obj", ".stl")
        }
    alternating = answers["alternating"]
    edges = {tile["name"]: tile["edge"] for tile in alternating["tiles"]}
    assert edges == {"r01c01": "left", "r01c02": "bottom", "r02c01": "bottom", "r02c02": "left"}
    assert set(files["alternating"]) == set(edges)
    assert set(meshes["alternating"]) == set(edges)
    for name, edge in edges.items():
        assert files["alternating"][name].read_bytes() == files[edge][name].read_bytes(), name
        assert meshes["alternating"][name].read_bytes() == meshes[edge][name].read_bytes(), name

    # The clay count and the sag check follow each tile's own edge: each
    # tile's figures are the wall's stood wholly on its edge.
    # Each tile's figures are kept by its name (13.4).
    for name in edges:
        mine = alternating["clay"]["per_tile"][name]
        theirs = answers[edges[name]]["clay"]["per_tile"][name]
        for key in ("volume_mm3", "print_seconds"):
            assert mine[key] == pytest.approx(theirs[key], rel=1e-9), (name, key)
    sagging = {item["name"] for item in alternating["sag"]}
    assert sagging == {
        item["name"]
        for edge in ("left", "bottom")
        for item in answers[edge]["sag"]
        if edges[item["name"]] == edge
    }

    # The joint figure, against the print files' own heights.
    facts = alternating["facts"]
    tile_w, tile_h = facts["tile_printed"]
    printed_wide = top_layer(files["alternating"]["r01c01"])
    printed_tall = top_layer(files["alternating"]["r01c02"])
    joints = facts["alternate"]["joints"]
    assert joints["wider_fired"] == pytest.approx(tile_w - printed_wide, abs=1e-6)
    assert joints["taller_fired"] == pytest.approx(printed_tall - tile_h, abs=1e-6)
    assert abs(joints["wider_fired"]) > 0.05 and abs(joints["taller_fired"]) > 0.05
    low, high = joints["joints_fired"]
    # Each tile prints from the edge on the bed: the joints beside the turned
    # tiles are the gap less what the tile before them grew by.
    gaps = [tile_w + 3.0 - printed_wide, 3.0, 3.0, tile_h + 3.0 - printed_tall]
    assert (low, high) == (pytest.approx(min(gaps)), pytest.approx(max(gaps)))
    assert facts["alternate"]["joint_says"] in alternating["alternate"]["lines"]
    assert facts["alternate"]["joint_says"] == (
        f"The turned tiles come out {abs(joints['taller_fired']):.1f} mm "
        f"{'taller' if joints['taller_fired'] > 0 else 'shorter'} and "
        f"{abs(joints['wider_fired']):.1f} mm "
        f"{'wider' if joints['wider_fired'] > 0 else 'narrower'}, so the joints beside them "
        f"are {low:.1f} to {high:.1f} mm."
    )

    # The sheet marks each tile's edge on its map and says it in the steps.
    sheet = next((tmp_path / "alternating").rglob("*tile-sheet.html")).read_text()
    assert '<svg class="edges"' in sheet and sheet.count("<line ") == 4
    assert (
        "Every other tile stands on its bottom edge, so its coil lines run across the wall; "
        "the rest stand on their left edge. The map marks each"
    ) in sheet
    assert alternating["folder_name"].endswith("-2x2-flat")


def test_a_real_save_of_bricks_on_their_right_edge_rounding_up_a_layer(tmp_path: Path) -> None:
    """Level bricks on their right edge, every other one on its top edge, with a
    twisted and turned Weave, saved with print files: each print file is the
    one the wall stood wholly on that brick's edge prints, part bricks
    included, and at sizes where more than half a layer is left over (79 and
    48.9 mm at 1.5 mm layers) the turned bricks' figure is the print files'."""

    from test_tessellations_patterns import weave
    from test_wall_clay import asked_with, print_of, saved, wall_payload

    from clayline.webui import tessellations_work as tw
    from clayline.webui.app import wall_tile_print_file

    studio = tw.Tessellations(print_file=wall_tile_print_file)
    pattern = weave(1.0, wavelength=40, twist=0.1, rotate_deg=30.0)
    asked = asked_with(pattern)
    sent = {"wall_width_mm": 161, "columns": 2, "rows": 2, "design": "flat", "shape": "brick"}
    walls = {
        "alternating": {**sent, "stand_on": "right", "alternate": "tiles"},
        "right": {**sent, "stand_on": "right"},
        "top": {**sent, "stand_on": "top"},
    }
    files: dict[str, dict[str, Path]] = {}
    answers: dict[str, dict[str, Any]] = {}
    for name, chosen in walls.items():
        payload = wall_payload(chosen, pattern, height=100.8)
        answers[name] = studio.plan({**payload, "print": print_of(asked)})
        assert answers[name]["ok"], answers[name]["problems"]
        status = saved(studio, payload, asked, tmp_path / name)
        assert status["state"] == "finished", status
        assert status["print_files"]["without"] == []
        files[name] = {
            path.stem.rsplit("-", 1)[-1]: path for path in (tmp_path / name).rglob("*.gcode")
        }
    alternating = answers["alternating"]
    tiles = alternating["tiles"]
    edges = {tile["name"]: tile["edge"] for tile in tiles}
    assert set(edges.values()) == {"right", "top"}
    assert any(tile["part"] and tile["edge"] == "top" for tile in tiles)
    for name, edge in edges.items():
        assert files["alternating"][name].read_bytes() == files[edge][name].read_bytes(), name
    tile_w, tile_h = alternating["facts"]["tile_printed"]
    whole = [tile for tile in tiles if not tile["part"]]
    on_right = next(tile["name"] for tile in whole if tile["edge"] == "right")
    on_top = next(tile["name"] for tile in whole if tile["edge"] == "top")
    # Each prints a layer more than its size in whole layers.
    assert top_layer(files["alternating"][on_right]) > tile_w
    assert top_layer(files["alternating"][on_top]) > tile_h
    joints = alternating["facts"]["alternate"]["joints"]
    taller = top_layer(files["alternating"][on_top]) - tile_h
    wider = tile_w - top_layer(files["alternating"][on_right])
    assert joints["taller_fired"] == pytest.approx(taller, abs=1e-6)
    assert joints["wider_fired"] == pytest.approx(wider, abs=1e-6)
    assert taller > 0.05 and wider < -0.05
    assert alternating["facts"]["alternate"]["joint_says"].startswith(
        f"The turned tiles come out {taller:.1f} mm taller and {-wider:.1f} mm narrower, "
    )


# ------------------------------------------------------------------ the page


def test_the_page_offers_alternate_beside_the_edge_and_shows_the_coil_lines() -> None:
    from test_tessellations_page import _run

    out = _run(
        r"""
  await smallWall(2, 2);
  const seen = () => ({
    radios: $$('input[name="tessAlternate"]')
      .map((radio) => [radio.value, radio.checked, radio.disabled]),
    title: $("#tessAlternateControl").getAttribute("title"),
    sent: "alternate" in jobs().at(-1) ? jobs().at(-1).alternate : null,
    hint: shown("#tessAlternateHint"),
    lines: shown("#tessAlternateLines")
      ? $$("#tessAlternateLines p").map((line) => line.textContent) : [],
    coil: Boolean($("#tessWallGrid .tess-coil-lines")),
  });
  out.label = words("#tessAlternateLabel");
  out.off = seen();
  click('input[name="tessAlternate"][value="tiles"]');
  await settle(1000);
  out.tiles = seen();
  point("click", 225, 110);
  await settle(300);
  out.card = words("#tessTileEdge");
  // Level bricks have part tiles at the wall's sides: the hint says how they
  // stand.
  click('input[name="tessShape"][value="brick"]');
  await settle(1000);
  out.brick = seen();
  click('input[name="tessShape"][value="rectangle"]');
  await settle(1000);
  click('input[name="tessDesign"][value="cleat"]');
  await settle(1000);
  out.cleat = seen();
  click('input[name="tessDesign"][value="flat"]');
  await settle(1000);
  out.back = seen();
  click('input[name="tessShape"][value="hexagon"]');
  await settle(1000);
  out.hexagon = seen();
  click('input[name="tessShape"][value="rectangle"]');
  await settle(1000);
  click('input[name="tessAlternate"][value="off"]');
  await settle(1000);
  out.again = seen();
  // The lent Bottom switch says what it does on a wall's rail, and its own
  // words come back in Mesh Mode.
  // Its tooltip, kept while the switch is greyed for a Bottom layers of 0,
  // and the title shown now.
  const bottom = () => {
    const row = $("#weaveBottomAlternateRow");
    const strong = row.querySelector("strong").textContent;
    return [strong, row.dataset.enabledTitle ?? row.title, row.title];
  };
  out.bottom = bottom();
  click("#weaveModeButton");
  out.home = bottom();
""",
        studio_controls=True,
    )
    assert out["label"] == "Alternate the edge it stands on"
    off = out["off"]
    assert off["radios"] == [["off", True, False], ["tiles", False, False], ["rows", False, False]]
    assert off["sent"] is None and not off["coil"] and not off["lines"]
    assert "coil lines run the other way" in off["title"]
    tiles = out["tiles"]
    assert tiles["sent"] == "tiles" and tiles["coil"]
    assert tiles["radios"][1] == ["tiles", True, False]
    assert out["card"] == "Stands on its bottom edge: coil lines across the wall."
    # Under the choice, what it does to this wall, each line one the server
    # says; no part tiles on a grid of rectangles, so no hint.
    from clayline.webui import tessellations_work as tw

    known = (tw._EASED_EACH_EDGE, tw._SKIP_BASKET, tw._FADES_TURN, tw._FADES_ALONG_TURN)
    assert tiles["lines"] and not tiles["hint"]
    for line in tiles["lines"]:
        assert line in known or line.startswith(("The turned tiles come out ", "Only tiles on ")), (
            line
        )
    assert out["brick"]["hint"] and out["brick"]["sent"] == "tiles"
    # A cleat greys it with the clay's reason, shows Off, and asks for no
    # alternate; Flat brings the choice back.
    cleat = out["cleat"]
    assert cleat["title"] == rt.ALTERNATE_GREYED["hanger"]
    assert [radio[2] for radio in cleat["radios"]] == [True] * 3
    assert cleat["radios"][0][1] is True and cleat["sent"] is None and not cleat["coil"]
    back = out["back"]
    assert back["sent"] == "tiles" and back["title"] == off["title"]
    assert out["hexagon"]["title"] == rt.ALTERNATE_GREYED["hexagon"]
    assert out["again"]["sent"] is None and not out["again"]["coil"]
    tooltip = "Each closing layer crosses the one below, which bonds the edge stronger."
    assert out["bottom"][:2] == ["Cross the closing layers", tooltip]
    # Greyed while the wall's own Close the edge it stands on is 0 (a wall
    # starts with none, since 2026-12-08), the switch says why in place of it,
    # in the wall's words (2026-12-09).
    assert out["bottom"][2] == tooltip or out["bottom"][2].endswith(
        "takes effect only when Close the edge it stands on is above 0."
    )
    assert out["home"][0] == "Alternate bottom direction"
    assert out["home"][1].startswith("On, every bottom layer above the first")
    assert tooltip not in out["home"]


def test_the_wall_s_words_for_the_bottom_switch_never_stay_in_mesh_mode() -> None:
    """With a bottom in Mesh Mode the switch is not greyed, and Mesh Mode gives
    the switch itself the row's tooltip whenever a lent panel changes: back in
    Mesh Mode the switch, its row and its label say Mesh Mode's own words, and
    the settings Mesh Mode keeps carry nothing of the wall's Alternate."""

    from test_tessellations_page import _run

    out = _run(
        r"""
  const said = () => ({
    row: $("#weaveBottomAlternateRow").getAttribute("title"),
    input: $("#weaveBottomAlternate").getAttribute("title"),
    label: $("#weaveBottomAlternateRow strong").textContent,
    hint: $("#weaveBottomAlternateHint").textContent,
  });
  click("#weaveModeButton");
  type("#weaveBottomLayers", 3);
  await settle(300);
  out.home = said();
  click("#tessellationsModeButton");
  await smallWall(2, 2);
  click('input[name="tessAlternate"][value="tiles"]');
  await settle(1000);
  // The wall's own edge closed, so the switch is not greyed for it.
  type("#weaveBottomLayers", 2);
  await settle(1000);
  // A change in the lent Weave panel runs Mesh Mode's greying of its controls.
  type("#weaveAmplitude", 3);
  await settle(1000);
  out.wall = said();
  click("#weaveModeButton");
  await settle(300);
  out.back = said();
  weaveMode.commitPending?.();
  // Where Mesh Mode keeps its settings (studio-state.js reads the same).
  const storage = window.claylineSettingsStorage || window.localStorage;
  out.kept = storage?.getItem("clayline-ui-state.v1") ?? "";
""",
        studio_controls=True,
    )
    tooltip = "Each closing layer crosses the one below, which bonds the edge stronger."
    hint = out["wall"].pop("hint")
    assert out["wall"] == {"row": tooltip, "input": tooltip, "label": "Cross the closing layers"}
    # The small hint under the switch speaks of the tile's edge on the wall,
    # never of a pot's base (found on review, 2026-12-09).
    assert hint == tooltip, hint
    assert out["home"]["hint"] == "Crossing passes bond the base stronger."
    assert out["home"]["input"] == out["home"]["row"] != tooltip
    assert out["back"] == out["home"]
    assert "clayline.ui-state.v1" in out["kept"]
    assert '"alternate"' not in out["kept"]
