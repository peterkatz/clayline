"""Where a cleat's or ledge's groove sits up the tile (requested 2026-12-08;
docs/plan-size-fields-and-outline-shapes.md, section 12).

Each row's rail goes where the most of its tiles and part tiles keep a groove:
lower in a row the wall's outline cuts from above, where it always was in a
row cut from below or not cut at all.  Up the tile moves every row's rail;
a height the tiles cannot hold, or one at which a tile would roll forward
off a cleat's hook, is said beside the box and the wall keeps auto's.

Every size here is read from the planner, never written in: another piece of
work may change a tile's depth or the hanger's bands.
"""

from __future__ import annotations

import copy
import math
from dataclasses import replace
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from test_tessellations_api import PLAN, loaded

from clayline import relief_tiles as rt
from clayline import wall_outlines as wo
from clayline.webui.app import create_app


def wall(aspect: float = 400 / 600, **job: Any) -> rt.WallPlan:
    values: dict[str, Any] = {"wall_width_mm": 600.0, "columns": 6, "rows": 3, "design": "cleat"}
    values.update(job)
    plan = rt.plan_wall(rt.blank_relief(aspect), rt.TileJob(**values))
    assert plan.ok, plan.problems
    return plan


def thin_rail(**job: Any) -> dict[str, Any]:
    """A thin, short rail under tiles that stand out from the wall as far as
    they are tall, read from the wall's own tiles."""

    plain = wall(**job)
    return {
        **job,
        "rail_thickness_mm": 12.5,
        "rail_height_mm": 12.5,
        "body_depth_mm": float(round(plain.fired(plain.tile_h))),
    }


def kept(plan: rt.WallPlan) -> list[rt.Tile]:
    return [tile for tile in rt.wall_tiles(plan) if wo.keeps_groove(plan, tile)]


def as_before(plan: rt.WallPlan) -> rt.WallPlan:
    """The same wall with every row's rail where the wall's is, as before."""

    return replace(plan, row_backs=(), row_seats=())


def cut_from(tile: rt.Tile) -> tuple[bool, bool]:
    """Whether the outline cut some of a piece's layers short from above, and
    from below."""

    from clayline.shaped_hangers import band

    whole = np.asarray(tile.cut_from)
    low, high = band(tile)
    return bool(high < whole[:, 1].max() - 1.0), bool(low > whole[:, 1].min() + 1.0)


def wavy(width: float = 600.0, height: float = 300.0) -> tuple:
    """A drawn round outline with five lobes, so it cuts rows slantwise."""

    points = []
    for k in range(40):
        turn = 2.0 * math.pi * k / 40
        reach = 1.0 + 0.12 * math.sin(5.0 * turn)
        points.append(
            (
                width / 2.0 * (1.0 + 0.92 * reach * math.cos(turn)),
                height / 2.0 * (1.0 + 0.92 * reach * math.sin(turn)),
            )
        )
    return tuple(points)


def runs_out(plan: rt.WallPlan, tile: rt.Tile) -> tuple[bool, bool]:
    """Whether some layer of a piece ends inside its groove: short of the lip,
    and short of the hook."""

    groove = wo.piece_groove(plan, tile)
    _across, low, high = wo._upright_layers(plan.job, tile.outline, tile.edge)
    lip, hook, _tip = wo._marks(groove)
    fold = rt._FOLD_MM
    return bool((low > lip - fold).any()), bool((high < hook + fold).any())


def print_file(plan: rt.WallPlan, tile: rt.Tile) -> tuple[bytes, int, Any]:
    """A piece's print file sliced as the save slices it, how many warnings
    Mesh Mode's final check left, and the supports check of its layers."""

    from test_tessellations_api import MESH_MODE_ASKS

    from clayline.support_analysis import analyze_mesh_support
    from clayline.webui import app as app_module

    mesh = rt.build_tile(plan, tile.row, tile.column)
    body = rt.obj_text(mesh, title=tile.name).encode("utf-8")
    asked = copy.deepcopy(MESH_MODE_ASKS)
    made, warnings = app_module.wall_tile_print_file(
        body,
        f"{tile.name}.obj",
        profile=plan.job.profile,
        coil_mm=plan.job.coil_mm,
        layer_mm=plan.job.layer_mm,
        asked=asked,
    )
    # The same slice the print file was made from (webui.app.wall_tile_print_file).
    coil, layer = plan.job.coil_mm, plan.job.layer_mm
    slice_asked = asked["slice"]
    request = {
        key: slice_asked[key] for key in app_module._WALL_TILE_SLICE_KEYS if key in slice_asked
    }
    if not (
        app_module._same_length(slice_asked.get("bead_width"), coil)
        and app_module._same_length(slice_asked.get("layer_height"), layer)
    ):
        request.pop("first_layer_height", None)
        request.pop("sample_spacing", None)
    request.update(bead_width=coil, layer_height=layer, layer_range=None)
    placed = {"filename": f"{tile.name}.obj", "profile": plan.job.profile}
    placed.update(app_module._WALL_TILE_PLACEMENT)
    shape, _ = app_module._load_weave_mesh_payload(body, placed)
    sliced, _answer = app_module._slice_weave_mesh_payload(shape, request)
    return made, warnings, analyze_mesh_support(sliced, threshold=0.2)


def rounded_box(top: float, bottom: float, width: float = 600.0) -> tuple:
    """A drawn outline across the whole width, from ``bottom`` up to ``top``,
    its corners well rounded (a power-four curve)."""

    middle, half = (top + bottom) / 2.0, (top - bottom) / 2.0
    points = []
    for k in range(24):
        turn = 2.0 * math.pi * k / 24
        c, s = math.cos(turn), math.sin(turn)
        points.append(
            (
                width / 2.0 * (1.0 + math.copysign(abs(c) ** 0.5, c)),
                middle + half * math.copysign(abs(s) ** 0.5, s),
            )
        )
    return tuple(points)


# ------------------------------------------------------------ each row's rail


@pytest.mark.parametrize(
    "more",
    [{}, {"stand_on": "right"}, {"design": "ledge"}, {"shape": "brick"}],
    ids=["cleat-left", "cleat-right", "ledge", "bricks"],
)
def test_a_row_the_oval_cuts_from_above_has_its_rail_lower_and_keeps_more_grooves(
    more: dict,
) -> None:
    plan = wall(outline="oval", **more)
    seats = plan.row_seats
    assert len(seats) == plan.job.rows
    # The bottom rows, cut from below, keep the wall's own rail; the top row,
    # cut from above, has its own, lower.
    assert seats[0] is None and seats[-1] is not None
    assert seats[-1] < plan.rail_seat
    top_row = [tile for tile in plan.tiles if tile.row == plan.job.rows - 1 and tile.part]
    assert top_row and all(cut_from(tile)[0] for tile in top_row)
    # More tiles keep a groove than with every rail where the wall's is.
    before, after = kept(as_before(plan)), kept(plan)
    assert len(after) > len(before)
    assert {tile.name for tile in before} <= {tile.name for tile in after}
    # The rail's top edge is inside the groove of every piece of the row that keeps it.
    rail = rt.wall_facts(plan)["rail"]
    for tile in after:
        if tile.cut_from is None:
            continue
        groove = wo.piece_groove(plan, tile)
        top = rail["top_edges_fired"][tile.row] * plan.grow
        assert groove[:, 0].min() < top < groove[:, 0].max(), tile.name
    # The facts say each row's height up its tiles, and the line of top edges follows.
    assert rail["rows_up_fired"][-1] == pytest.approx(plan.fired(seats[-1]))
    assert rail["rows_up_fired"][0] == pytest.approx(rail["up_fired"])
    assert rail["top_edges_fired"][-1] == pytest.approx(
        (plan.job.rows - 1) * plan.fired(plan.pitch_v) + plan.fired(seats[-1])
    )
    # Every tile of the lowered row builds, its groove where its row's rail is.
    for tile in (tile for tile in plan.tiles if tile.row == plan.job.rows - 1):
        mesh = rt.build_tile(plan, tile.row, tile.column)
        grooved = bool(np.isclose(mesh.vertices[:, 1], rt.back_for(plan, tile)[:, 1].max()).any())
        assert grooved is (tile in after), tile.name


def test_the_sheet_says_how_far_up_its_tiles_a_lowered_rail_sits() -> None:
    plan = wall(outline="oval")
    rail = rt.wall_facts(plan)["rail"]
    rows = rt._rail_rows(rail).split("</tr>")[:-1]
    assert len(rows) == plan.job.rows
    for row, line in enumerate(rows):
        lowered = plan.row_seats[row] is not None
        assert ("up its tiles" in line) is lowered, line
        if lowered:
            assert f"{rt._length(rail['rows_up_fired'][row])} up its tiles" in line
    # A wall with every rail alike says what it said.
    plain = rt.wall_facts(wall())["rail"]
    assert "up its tiles" not in rt._rail_rows(plain)


def test_a_row_cut_from_below_keeps_its_rail_as_high_as_before() -> None:
    # The box's bottom edge cuts the bottom row; its top is the wall's own.
    plan = wall(
        0.5,
        columns=12,
        outline="drawn",
        outline_points=rounded_box(300.0, 30.0),
        outline_smooth=True,
    )
    bottom_row = [tile for tile in plan.tiles if tile.row == 0 and tile.part]
    assert bottom_row and all(cut_from(tile)[1] for tile in bottom_row)
    assert plan.row_seats == () or plan.row_seats[0] is None


@pytest.mark.parametrize("edge", ["left", "right"])
def test_part_tiles_cut_from_above_and_below_print_every_layer_on_the_one_below(
    edge: str,
) -> None:
    # Print files, sliced as the save slices them: a part tile the oval cuts
    # from above, keeping the whole groove its lowered row's rail gives it on
    # every layer, and one cut from below, keeping it at the wall's own
    # height.  Every
    # point of every layer lies within what a coil holds of the clay below
    # it, and Mesh Mode's final check finds nothing to say.
    from test_tessellations_api import MESH_MODE_ASKS
    from test_tessellations_risk import furthest_from_the_coil_below

    from clayline import tile_sag
    from clayline.webui import app as app_module

    plan = wall(outline="oval", stand_on=edge)
    before = kept(as_before(plan))
    picked: dict[str, rt.Tile] = {}
    for tile in kept(plan):
        if tile.cut_from is None or any(runs_out(plan, tile)):
            continue
        above, below = cut_from(tile)
        if above and tile not in before:
            picked.setdefault("above", tile)
        elif below and not above:
            picked.setdefault("below", tile)
    assert set(picked) == {"above", "below"}
    limit = tile_sag.sag_limit(plan.job.coil_mm, None)
    for kind, tile in picked.items():
        assert wo.piece_groove(plan, tile) is not None
        mesh = rt.build_tile(plan, tile.row, tile.column)
        made, warnings = app_module.wall_tile_print_file(
            rt.obj_text(mesh, title=tile.name).encode("utf-8"),
            f"{tile.name}.obj",
            profile=plan.job.profile,
            coil_mm=plan.job.coil_mm,
            layer_mm=plan.job.layer_mm,
            asked=copy.deepcopy(MESH_MODE_ASKS),
        )
        assert warnings == 0, (kind, tile.name)
        assert furthest_from_the_coil_below(made) < limit, (kind, tile.name)


# ------------------------------------------------ a groove that runs out of a piece


def test_a_piece_hangs_when_its_first_layers_hold_the_hook_four_coils_under_its_weight() -> None:
    # Layers a millimetre apart across the wall, 40 mm in all, on a 5 mm coil:
    # the groove's lip ends 10 mm up, its hook reaches 50, and the clay under
    # the hook comes back to the wall at 40.
    job = wall().job
    across = np.linspace(0.0, 40.0, 41)
    low, high = np.zeros(41), np.full(41, 60.0)
    marks = (np.array([10.0]), np.array([50.0]), np.array([40.0]))

    def held(low: np.ndarray, high: np.ndarray, balance: float = 10.0) -> int:
        return int(wo._hanging(job, across, low, high, *marks, balance)[0])

    assert held(low, high) == 41
    # The hook stops 30 mm across: 31 layers hold it, past the balance point.
    short = high.copy()
    short[31:] = 45.0
    assert held(low, short) == 31
    # Short of four coils along the rail, or short of the balance point, it
    # does not hang.
    shorter = high.copy()
    shorter[16:] = 45.0
    assert held(low, shorter) == 0
    assert held(low, short, balance=35.0) == 0
    # The lip lost from 30 mm across, for a piece cut from below.
    raised = low.copy()
    raised[31:] = 12.0
    assert held(raised, high) == 31
    # A hook that comes back as the layers climb would be laid over nothing.
    back_again = short.copy()
    back_again[36:] = 60.0
    assert held(low, back_again) == 0
    # A layer starting above the clay under the hook would turn its end
    # through the rail.
    through = low.copy()
    through[40] = 41.0
    assert held(through, high) == 0


@pytest.mark.parametrize("edge", ["left", "right"])
def test_part_tiles_keep_the_groove_standing_on_either_upright_edge(edge: str) -> None:
    # Pieces of the oval's top row stand on whichever upright edge their
    # layers lose the hook from, the wall's own or the other, and each is
    # built with its groove.
    plan = wall(outline="oval", stand_on=edge)
    pieces = [tile for tile in kept(plan) if tile.cut_from is not None]
    assert {tile.edge for tile in pieces} == {"left", "right"}
    for tile in pieces:
        if tile.edge == edge:
            continue
        groove = wo.piece_groove(plan, tile)
        assert wo.short_hook(plan.job, tile, groove), tile.name
        mesh = rt.build_tile(plan, tile.row, tile.column)
        assert np.isclose(mesh.vertices[:, 1], groove[:, 1].max()).any(), tile.name


@pytest.mark.parametrize(
    ("outline", "edge"),
    [("oval", "left"), ("oval", "right"), ("wavy", "left"), ("wavy", "right")],
)
def test_part_tiles_whose_groove_runs_out_lay_every_coil_on_the_one_below(
    outline: str, edge: str
) -> None:
    # Print files, sliced as the save slices them, of part tiles some of
    # whose layers end inside the groove: cut from above, the oval's top row
    # loses the hook part way across; cut from below, the wavy outline's
    # bottom row loses the lip.  Each on both upright edges, the wall's own
    # and the other.  Every coil lies within what a coil holds of the clay
    # below it, and the supports check finds no layer stepping out past the
    # one below by a fifth of a coil.
    #
    # Mesh Mode's final check may name the one layer where the groove stops:
    # it compares each point of a layer with the point the same share of the
    # way round the layer below, and the hook's coil ending there slides the
    # rest along (clayline.tile_sag says the same of shaped pieces).
    from test_tessellations_risk import furthest_from_the_coil_below

    from clayline import tile_sag

    if outline == "oval":
        plan = wall(outline="oval", stand_on=edge)
        kind = "above"
    else:
        plan = wall(
            0.5,
            columns=12,
            outline="drawn",
            outline_points=wavy(),
            outline_smooth=True,
            stand_on=edge,
        )
        kind = "below"
    picked: dict[str, rt.Tile] = {}
    for tile in kept(plan):
        if tile.cut_from is None:
            continue
        lip_lost, hook_lost = runs_out(plan, tile)
        if (hook_lost and kind == "above") or (lip_lost and kind == "below"):
            picked.setdefault(tile.edge, tile)
    assert set(picked) == {"left", "right"}
    limit = tile_sag.sag_limit(plan.job.coil_mm, None)
    for tile in picked.values():
        groove = wo.piece_groove(plan, tile)
        assert groove is not None and wo.short_hook(plan.job, tile, groove), tile.name
        made, warnings, support = print_file(plan, tile)
        assert furthest_from_the_coil_below(made) < limit, tile.name
        assert support.max_unsupported_fraction < 0.2, tile.name
        # Mesh Mode's check measures from the nearest clay below since
        # 2026-12-08, so the layer that drops the hook is no longer named.
        assert warnings == 0, tile.name


def test_each_rows_rail_stops_short_of_the_outline_and_short_hooks_take_adhesive() -> None:
    import shapely

    plan = wall(outline="oval")
    rail = rt.wall_facts(plan)["rail"]
    runs = rail["runs_fired"]
    assert len(runs) == plan.job.rows
    tall = plan.job.rail_height_mm * plan.grow
    for row, (top, spans) in enumerate(zip(rail["top_edges_fired"], runs, strict=True)):
        assert (top is None) is (spans is None), row
        if top is None:
            continue
        # The rail, top edge to bottom edge, is behind the row's tiles and the
        # joints between them all along: it never shows past the outline.
        behind = shapely.union_all(
            [shapely.Polygon(tile.outline) for tile in plan.tiles if tile.row == row]
        ).buffer(plan.joint / 2.0 + 1e-6)
        for left, length in spans:
            across = np.linspace(left, left + length, 60) * plan.grow
            for up in (top * plan.grow, top * plan.grow - tall):
                assert shapely.contains_xy(behind, across, np.full_like(across, up)).all(), row
    # The top row's rail is shorter than the wall is wide: it stops where its
    # part tiles stop holding the hook.
    assert sum(length for _left, length in runs[-1]) < plan.fired(plan.wall_w) - 1.0
    shorts = rail["short_hooks"]
    assert shorts and shorts == [
        tile.name
        for tile in kept(plan)
        if tile.cut_from is not None and wo.short_hook(plan.job, tile, wo.piece_groove(plan, tile))
    ]
    look = rt.wall_look(plan)
    picture = rt.png_bytes(rt.shaded(look["surface"], look["cell"], look["lines"]))
    sheet = rt.tile_sheet_html(plan, look, picture)
    assert "stops short of the outline" in sheet
    for left, length in runs[-1]:
        assert f"{rt._length(left)} from the left, {rt._length(length)} long" in sheet
    adhesive = sheet[: sheet.index("dab of adhesive")].rsplit("<p>", 1)[1]
    assert all(name in adhesive for name in shorts)
    # A wall with no outline says what it said.
    plain = rt.wall_facts(wall())["rail"]
    assert "runs_fired" not in plain and "short_hooks" not in plain
    assert "from the left" not in rt._rail_rows(plain)


@pytest.mark.parametrize("shape", ["hexagon", "fish_scale"])
def test_shapes_hung_by_their_band_lay_the_groove_as_far_as_it_reaches(shape: str) -> None:
    # Hexagons and fish scales cut by an outline go through the same rule:
    # a piece hangs by as much of the groove as its layers reach, and a short
    # hook is named for adhesive.  Each row's rail stops short of the outline
    # too, so none runs behind a part tile with a flat back. At a corner
    # the lip, hook or both can run out. Check each type against the coil below.
    import shapely
    from test_tessellations_risk import furthest_from_the_coil_below

    from clayline import tile_sag

    plan = wall(shape=shape, outline="oval")
    rail = rt.wall_facts(plan)["rail"]
    tall = plan.job.rail_height_mm * plan.grow
    flat_backed = [
        shapely.Polygon(tile.outline)
        for tile in plan.tiles
        if tile.cut_from is not None and wo.piece_groove(plan, tile) is None
    ]
    # At this size the rail can now continue into every cut end. The
    # narrower six-row example below still has two pieces outside the wood.
    assert not flat_backed
    for row, (top, spans) in enumerate(
        zip(rail["top_edges_fired"], rail["runs_fired"], strict=True)
    ):
        assert (top is None) is (spans is None), row
        if top is None:
            continue
        behind = shapely.union_all(
            [shapely.Polygon(tile.outline) for tile in plan.tiles if tile.row == row]
        ).buffer(plan.joint / 2.0 + 1e-6)
        for left, length in spans:
            across = np.linspace(left, left + length, 60) * plan.grow
            for up in (top * plan.grow - 1e-3, top * plan.grow - tall + 1e-3):
                ups = np.full_like(across, up)
                assert shapely.contains_xy(behind, across, ups).all(), row
                for piece in flat_backed:
                    assert not shapely.contains_xy(piece.buffer(-1e-3), across, ups).any(), row
    shorts = [
        tile
        for tile in kept(plan)
        if tile.cut_from is not None and wo.short_hook(plan.job, tile, wo.piece_groove(plan, tile))
    ]
    assert shorts and rail["short_hooks"] == [tile.name for tile in shorts]
    look = rt.wall_look(plan)
    sheet = rt.tile_sheet_html(plan, look, b"")
    shortened = sheet.split("The outline shortens the grooves on ", 1)[1].split("</p>", 1)[0]
    assert all(tile.name in shortened for tile in shorts)
    limit = tile_sag.sag_limit(plan.job.coil_mm, None)
    by_cut = {runs_out(plan, tile): tile for tile in shorts}
    assert any(hook for _lip, hook in by_cut) and any(lip for lip, _hook in by_cut)
    for piece in by_cut.values():
        made, warnings, _support = print_file(plan, piece)
        assert furthest_from_the_coil_below(made) < limit, piece.name
        assert warnings == 0, piece.name


def test_oval_fish_scales_keep_clearance_past_the_last_full_hook() -> None:
    from test_tessellations_risk import furthest_from_the_coil_below

    from clayline import tile_sag

    plan = wall(
        2 / 3,
        wall_width_mm=914.4,
        rows=6,
        outline="oval",
        shape="fish_scale",
        coil_mm=4.125,
        layer_mm=1.2375,
    )
    rail = rt.wall_facts(plan)["rail"]
    assert len(plan.tiles) == 33 and len(kept(plan)) == 31
    assert rail["no_groove"] == ["r02c01", "r02c07"]
    assert rail["partial_support"] == ["r01c02", "r01c05", "r06c03", "r06c05"]
    assert all(len(spans) == 1 for spans in rail["runs_fired"])
    ((start, length),) = rail["runs_fired"][2]
    assert 0 < start < 10 and 895 < length < 898
    assert 2 * start + length == pytest.approx(plan.wall_w)
    for tile in plan.tiles:
        if tile.name not in ("r03c01", "r03c06"):
            continue
        assert tile.edge_channel and tile.edge_channel.supported
        assert tile.edge_channel.taper_at is not None
        made, warnings, _support = print_file(plan, tile)
        assert warnings == 0
        assert furthest_from_the_coil_below(made) < tile_sag.sag_limit(plan.job.coil_mm, None)
    sheet = rt.tile_sheet_html(plan, rt.wall_look(plan), b"")
    assert "Provide separate support for r01c02, r01c05, r06c03 and r06c05" in sheet


def test_joined_edge_pieces_keep_one_balanced_run_on_each_row() -> None:
    plan = wall(
        2 / 3,
        wall_width_mm=914.4,
        rows=7,
        outline="oval",
        shape="fish_scale",
        coil_mm=4.125,
        layer_mm=1.2375,
    )
    rail = rt.wall_facts(plan)["rail"]
    assert len(plan.tiles) == 35
    assert rail["no_groove"] == ["r01c02", "r01c05"]
    for spans in rail["runs_fired"]:
        ((start, length),) = spans
        assert 2 * start + length == pytest.approx(plan.wall_w, abs=1.0)
    bottom = {t.name: t.edge for t in plan.tiles if t.row == 0}
    assert bottom["r01c03"] == "right" and bottom["r01c04"] == "left"


def test_the_3d_view_draws_each_rows_rail_cut_short_of_the_outline() -> None:
    from test_tessellations_api import surface_of

    client = TestClient(create_app())
    relief = loaded(client)
    job = {"wall_width_mm": 600, "columns": 6, "rows": 3, "design": "cleat", "outline": "oval"}
    body = {"relief_id": relief["relief_id"], "job": job}
    facts = client.post(PLAN, json=body).json()["facts"]
    surface = surface_of(client, body)
    rail = facts["rail"]
    pieces = surface["rail"]["pieces"]
    drawn = [(piece["top_mm"], piece["left_mm"], piece["width_mm"]) for piece in pieces]
    wanted = [
        (top, left, length)
        for top, spans in zip(rail["top_edges_fired"], rail["runs_fired"], strict=True)
        if top is not None
        for left, length in spans
    ]
    assert drawn == pytest.approx(wanted)


# ------------------------------------------------------ what costs height


@pytest.mark.parametrize(
    "job",
    [
        {},
        {"design": "ledge"},
        {"tile_sizes": "steps", "grow_point": (0.5, 0.5, 0.3), "sizes": 2},
        {"shape": "hexagon"},
        {"shape": "fish_scale"},
    ],
    ids=["cleat", "ledge", "steps", "hexagon", "fish-scale"],
)
def test_the_tallest_rail_is_the_last_on_which_every_tile_keeps_its_hook(job: dict) -> None:
    plan = wall(**job)
    tallest = rt.wall_facts(plan)["rail"]["tallest"]
    assert tallest > plan.job.rail_height_mm
    hung = {tile.name for tile in kept(plan)}
    below = wall(**job, rail_height_mm=tallest - 0.5)
    assert hung <= {tile.name for tile in kept(below)}
    above = rt.plan_wall(
        rt.blank_relief(400 / 600),
        rt.TileJob(
            **{
                "wall_width_mm": 600.0,
                "columns": 6,
                "rows": 3,
                "design": "cleat",
                **job,
                "rail_height_mm": tallest + 0.5,
            }
        ),
    )
    assert not hung <= {tile.name for tile in kept(above)}


@pytest.mark.parametrize(
    "job",
    [
        {"outline": "oval"},
        {"outline": "oval", "design": "ledge"},
        {"outline": "drawn", "outline_points": wavy(), "outline_smooth": True, "columns": 12},
        {
            "outline": "drawn",
            "outline_points": rounded_box(280.0, 20.0),
            "outline_smooth": True,
            "columns": 12,
        },
        {
            "outline": "drawn",
            "outline_points": rounded_box(300.0, 30.0),
            "outline_smooth": True,
            "columns": 12,
        },
        {"outline": "oval", "shape": "hexagon"},
        {"outline": "oval", "shrinkage_percent": 12.0},
    ],
    ids=["oval", "oval-ledge", "wavy", "box-20-280", "box-30-300", "hexagon", "oval-shrinking"],
)
def test_on_the_tallest_rail_every_part_tile_that_hangs_still_does(job: dict) -> None:
    # Each row's rail is placed again on the taller rail, as auto places it,
    # so the figure is the last rail on which every tile that hangs now still
    # does: within half a millimetre, a taller one loses one (checked
    # 2026-12-08: holding the rows where they were named a rail 25 mm short
    # on the oval).
    aspect = 400 / 600 if job["outline"] == "oval" else 0.5
    plan = wall(aspect, **job)
    rail = rt.wall_facts(plan)["rail"]
    hung = {tile.name for tile in kept(plan)}
    assert any(tile.cut_from is not None for tile in kept(plan))
    tallest = rail["tallest"]
    assert tallest >= plan.job.rail_height_mm
    taller = wall(aspect, **job, rail_height_mm=tallest)
    assert hung <= {tile.name for tile in kept(taller)}
    values = {"wall_width_mm": 600.0, "columns": 6, "rows": 3, "design": "cleat", **job}
    beyond = rt.plan_wall(
        rt.blank_relief(aspect), rt.TileJob(**{**values, "rail_height_mm": tallest + 0.5})
    )
    assert not (beyond.ok and hung <= {tile.name for tile in kept(beyond)})
    # A wall with no outline names the whole tiles' tallest, and a flat wall
    # none; nor do fish scales cut by an outline, whose figure is not worked
    # out (plan section 12, checked after building).
    assert "tallest" not in (rt.wall_facts(wall(design="flat")).get("rail") or {})
    fish = wall(shape="fish_scale", outline="oval")
    assert "tallest" not in rt.wall_facts(fish)["rail"]


def test_the_tallest_rail_keeps_a_height_typed_in_up_the_tile() -> None:
    # Typed and taken, Up the tile stays taken on the tallest rail named,
    # whether or not the outline cuts a tile.
    for job in ({}, {"outline": "oval"}):
        whole = wall(**job)
        up = whole.fired(whole.rail_seat) * 0.6
        plan = wall(**job, rail_up_mm=up)
        assert plan.rail_up_note == ""
        tallest = rt.wall_facts(plan)["rail"]["tallest"]
        taller = wall(**job, rail_up_mm=up, rail_height_mm=tallest)
        assert taller.rail_up_note == "", job
        assert taller.fired(taller.rail_seat) == pytest.approx(up)


def test_a_rail_whose_room_to_move_is_within_rounding_still_plans() -> None:
    # Planned at 12% shrinkage on a rail a hair over 38 mm, a row's lowest
    # and highest rail heights met within the rounding of the heights tried,
    # and planning stopped with nothing to choose from (found 2026-12-08).
    plan = wall(outline="oval", shrinkage_percent=12.0, rail_height_mm=38.00000128)
    assert plan.ok


def test_the_page_names_the_tallest_rail_for_tiles_and_part_tiles() -> None:
    from test_tessellations_page import _run, tallest_words

    out = _run(
        r"""
  type("#tessWallWidth", 300);
  type("#tessColumns", 2);
  await choose("bump.obj", BUMP);
  type("#tessRows", 1);
  await settle(1000);
  const seen = () => ({
    line: shown("#tessHangerNeeds") ? words("#tessHangerNeeds") : null,
    title: $("#tessHangerNeeds").title,
    tallest: wall.state().plan?.facts?.rail?.tallest ?? null,
    parts: wall.state().plan?.facts?.parts ?? 0,
  });
  out.plain = seen();
  type("#tessColumns", 4);
  type("#tessRows", 2);
  click('input[name="tessOutline"][value="oval"]');
  await settle(1500);
  out.oval = seen();
"""
    )
    plain = out["plain"]
    assert plain["line"].endswith(tallest_words("cleat", plain["tallest"], 12.5).strip())
    assert "the tallest rail every tile that hangs keeps its hook on" in plain["title"]
    oval = out["oval"]
    assert oval["parts"] > 0 and oval["tallest"] is not None
    words = tallest_words("cleat", oval["tallest"], 12.5).strip()
    assert oval["line"].endswith(words.replace("Every tile that", "Every tile and part tile that"))


def test_the_rounded_box_wall_keeps_the_grooves_the_plan_measured() -> None:
    # The plan's own measured wall: 600 x 300, 12 x 3, the box from 20 to 280
    # mm up.  Its counts are in section 12 of the plan: 26 with each row's
    # rail where the most hold the whole groove, 28 with each layer laying it
    # as far as it reaches.
    plan = wall(
        0.5,
        columns=12,
        outline="drawn",
        outline_points=rounded_box(280.0, 20.0),
        outline_smooth=True,
    )
    assert len(plan.tiles) == 36
    assert len(kept(as_before(plan))) == 18
    assert len(kept(plan)) == 28


@pytest.mark.parametrize(
    "job",
    [
        {},
        {"stand_on": "right"},
        {"design": "ledge"},
        {"shape": "brick"},
        {"tile_sizes": "steps", "grow_point": (0.5, 0.5, 0.3), "sizes": 2},
        {"tile_sizes": "steps", "grow_point": (0.5, 0.5, 0.3), "sizes": 2, "outline": "oval"},
    ],
    ids=["plain", "right", "ledge", "bricks", "steps", "steps-oval"],
)
def test_a_wall_with_no_row_cut_or_tiles_on_their_own_rails_keeps_its_rails(job: dict) -> None:
    plan = wall(**job)
    assert plan.row_seats == () and plan.row_backs == ()
    hook_back, _why = rt._hanger(plan.job, plan.tile_h, plan.grow)
    assert plan.rail_seat == hook_back.seat
    assert "rows_up_fired" not in rt.wall_facts(plan)["rail"]


def test_a_low_rail_never_lets_a_whole_tile_roll_forward_off_the_hook() -> None:
    # A thin, short rail under deep tiles: no row's rail goes lower than a
    # whole tile holds on the hook.
    deep = wall(**thin_rail(outline="oval"))
    furthest = wo.deepest(deep)
    whole = next(tile for tile in deep.tiles if tile.cut_from is None)
    tipping = rt.tips_below(deep.job, deep.grow, rt.back_for(deep, whole), deep.tile_h, furthest)
    assert tipping > rt.seat_span(deep.job, deep.tile_h, deep.grow, lip_coils=2.0)[0]
    for row, seat in enumerate(deep.row_seats):
        if seat is not None:
            assert seat >= tipping - 1e-9, row
    # Tiles standing out so far that even the wall's own height would tip
    # leave every row's rail where it is.
    upright, _why = rt._hanger(deep.job, deep.tile_h, deep.grow)
    far = wo.rail_rows(deep.job, deep.tiles, deep.grow, upright, deep.tile_h, 10.0 * furthest)
    assert far == (None,) * deep.job.rows
    near = wo.rail_rows(deep.job, deep.tiles, deep.grow, upright, deep.tile_h, furthest)
    assert near == deep.row_seats


def test_the_balance_point_is_the_solid_tiles_and_a_square_hook_has_no_tipping_bound() -> None:
    plan = wall()
    back = rt.hung_back(plan)
    half = plan.job.coil_mm / 2.0
    furthest = wo.deepest(plan)
    out = rt.balance_out(back, plan.tile_h, furthest, half)
    # Solid clay to its furthest point, less the groove near the wall: a little
    # past half way out.
    assert furthest / 2.0 < out < furthest
    # Either way up it is the same.
    turned = back[::-1].copy()
    turned[:, 0] = plan.tile_h - turned[:, 0]
    assert rt.balance_out(turned, plan.tile_h, furthest, half) == pytest.approx(out)
    ledge = wall(design="ledge")
    far_out = 10.0 * wo.deepest(ledge)
    assert rt.tips_below(ledge.job, ledge.grow, ledge.back, ledge.tile_h, far_out) == 0.0


# --------------------------------------------------------------- Up the tile


def test_up_the_tile_typed_moves_every_rail() -> None:
    auto = wall()
    low, high = rt.seat_span(auto.job, auto.tile_h, auto.grow)
    typed = math.ceil(low + 5.0)
    assert typed < high
    plan = wall(rail_up_mm=float(typed))
    assert plan.rail_seat == pytest.approx(typed * plan.grow)
    rail = rt.wall_facts(plan)["rail"]
    assert rail["up_fired"] == pytest.approx(typed)
    assert "up_note" not in rail
    assert rail["top_edges_fired"][0] == pytest.approx(typed)
    tile = rt.build_tile(plan, 0, 0)
    assert tile.vertices[:, 1].max() > plan.back[:, 1].max()
    # On a wall cut by an outline, every row is at the height typed.
    oval = wall(outline="oval", rail_up_mm=float(typed))
    assert oval.row_seats == ()
    assert rt.wall_facts(oval)["rail"]["top_edges_fired"][-1] == pytest.approx(
        2 * oval.fired(oval.pitch_v) + typed
    )


@pytest.mark.parametrize("which", ["high", "low"])
def test_up_the_tile_the_tiles_cannot_hold_says_why_and_keeps_auto(which: str) -> None:
    auto = wall()
    low, high = rt.seat_span(auto.job, auto.tile_h, auto.grow)
    typed = high / auto.grow + 10.0 if which == "high" else max(1.0, low / auto.grow - 10.0)
    plan = wall(rail_up_mm=typed)
    assert plan.rail_seat == auto.rail_seat
    note = rt.wall_facts(plan)["rail"]["up_note"]
    if which == "high":
        assert f"at most {rt._short(high / plan.grow)} mm up" in note
        assert "above the hook" in note
    else:
        assert f"at least {rt._least(low / plan.grow)} mm up" in note
        assert "under the groove" in note
    assert "auto" in note


def test_up_the_tile_where_a_tile_would_roll_off_the_hook_says_so() -> None:
    job = thin_rail()
    auto = wall(**job)
    low, _high = rt.seat_span(auto.job, auto.tile_h, auto.grow)
    tipping = rt.tips_below(auto.job, auto.grow, rt.hung_back(auto), auto.tile_h, wo.deepest(auto))
    assert tipping > low
    typed = (low + tipping) / 2.0 / auto.grow
    plan = wall(rail_up_mm=typed, **job)
    note = rt.wall_facts(plan)["rail"]["up_note"]
    assert note.startswith(f"Lower than {rt._least(tipping / plan.grow)} mm up")
    assert "roll forward off the rail" in note and "thicker rail" in note
    assert plan.rail_seat == auto.rail_seat
    # Just above it is taken.
    held = wall(rail_up_mm=math.ceil(tipping / auto.grow + 1.0), **job)
    assert "up_note" not in rt.wall_facts(held)["rail"]


def test_up_the_tile_on_tiles_in_steps_moves_each_size_that_holds_it() -> None:
    steps = {"tile_sizes": "steps", "grow_point": (0.5, 0.5, 0.3), "sizes": 2}
    auto = wall(**steps)
    heights = rt.step_heights(auto.pitch_v, auto.joint, auto.tiles)
    small_low, small_high = rt.seat_span(auto.job, heights[1], auto.grow)
    big_low, big_high = rt.seat_span(auto.job, heights[0], auto.grow)
    # Held by both sizes, then only by the big one.
    both = math.ceil(max(small_low, big_low) / auto.grow + 1.0)
    plan = wall(rail_up_mm=float(both), **steps)
    assert plan.rail_seats[0] == pytest.approx(both * plan.grow)
    assert plan.rail_seats[1] == pytest.approx(both * plan.grow)
    assert not plan.rail_up_note
    only_big = math.floor(big_high / auto.grow - 1.0)
    assert only_big * auto.grow > small_high
    plan = wall(rail_up_mm=float(only_big), **steps)
    assert plan.rail_seats[0] == pytest.approx(only_big * plan.grow)
    assert plan.rail_seats[1] == auto.rail_seats[1]
    assert "smaller tiles" in plan.rail_up_note
    assert rt.wall_facts(plan)["rail"]["up_note"] == plan.rail_up_note


@pytest.mark.parametrize("shape", ["hexagon", "fish_scale"])
def test_tiles_hung_by_their_shared_band_keep_their_rail_typed_or_cut(shape: str) -> None:
    # Up the tile is greyed for these, and a height left in it from another
    # wall changes nothing; nor does an outline move their rows' rails.
    for outline in ("rectangle", "oval"):
        auto = wall(shape=shape, outline=outline)
        assert auto.row_seats == () and auto.row_backs == ()
        typed = wall(shape=shape, outline=outline, rail_up_mm=auto.fired(auto.rail_seat) / 2.0)
        assert typed.rail_seat == auto.rail_seat and typed.rail_up_note == ""
        assert np.array_equal(np.asarray(typed.back), np.asarray(auto.back))
        assert typed.row_seats == ()


# --------------------------------------------------------------- the server


def test_the_server_takes_up_the_tile_blank_or_a_length_and_drops_it_for_a_flat_tile() -> None:
    client = TestClient(create_app())
    relief = loaded(client)
    job = {"wall_width_mm": 300, "columns": 2, "rows": 1, "design": "cleat"}

    def plan(**more: Any) -> dict[str, Any]:
        sent = {"relief_id": relief["relief_id"], "job": {**job, **more}}
        return client.post(PLAN, json=sent).json()

    auto = plan(rail_up_mm=None)
    assert auto["ok"] is True, auto["problems"]
    up = auto["facts"]["rail"]["up_fired"]
    typed = plan(rail_up_mm=up - 5.0)
    assert typed["ok"] is True
    assert typed["facts"]["rail"]["up_fired"] == pytest.approx(up - 5.0)
    refused = plan(rail_up_mm=-1)
    assert refused["ok"] is False
    assert any("Up the tile" in words for words in refused["problems"])
    flat = plan(design="flat", rail_up_mm=-1)
    assert flat["ok"] is True and flat["problems"] == []


# ------------------------------------------------------------------ the page


def test_the_page_has_up_the_tile_beside_the_rail_with_the_reason_under_it() -> None:
    from test_tessellations_page import _run

    out = _run(
        r"""
  type("#tessWallWidth", 300);
  type("#tessColumns", 2);
  await choose("bump.obj", BUMP);
  type("#tessRows", 1);
  await settle(1000);
  const seen = () => ({
    shown: shown("#tessRailUpField"),
    usable: usable("#tessRailUp"),
    value: $("#tessRailUp").value,
    chip: words("#tessRailUpFollow"),
    note: shown("#tessRailUpNote") ? words("#tessRailUpNote") : null,
    title: $("#tessRailUpField").title,
    sent: jobs().at(-1).rail_up_mm,
    up: wall.state().plan?.facts?.rail?.up_fired ?? null,
  });
  out.auto = seen();
  type("#tessRailUp", 400);
  await settle(1000);
  out.high = seen();
  type("#tessRailUp", Math.floor(out.auto.up) - 5);
  await settle(1000);
  out.typed = seen();
  click("#tessRailUpFollow");
  await settle(1000);
  out.again = seen();
  click('input[name="tessShape"][value="hexagon"]');
  await settle(1000);
  out.hexagon = seen();
  click('input[name="tessShape"][value="rectangle"]');
  click('input[name="tessDesign"][value="flat"]');
  await settle(1000);
  out.flat = seen();
"""
    )
    auto = out["auto"]
    assert auto["shown"] and auto["usable"] and auto["chip"] == "auto"
    assert auto["sent"] is None and auto["note"] is None
    # While it follows, the box shows the whole tiles' height the plan gave.
    assert float(auto["value"]) == pytest.approx(auto["up"], abs=0.05)
    high = out["high"]
    assert high["chip"] == "custom" and high["sent"] == 400
    assert high["note"] is not None and "above the hook" in high["note"]
    assert high["up"] == pytest.approx(auto["up"])
    typed = out["typed"]
    assert typed["sent"] == math.floor(auto["up"]) - 5 and typed["note"] is None
    assert typed["up"] == pytest.approx(typed["sent"])
    again = out["again"]
    assert again["chip"] == "auto" and again["sent"] is None
    assert again["up"] == pytest.approx(auto["up"])
    hexagon = out["hexagon"]
    assert not hexagon["shown"] and not hexagon["usable"]
    assert not out["flat"]["shown"]
