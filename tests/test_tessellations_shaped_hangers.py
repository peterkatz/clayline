"""Cleats and ledges on hexagons, fish scales and wide diamonds (requested 2026-12-07).

Step 6 of docs/plan-shaped-tiles.md, section 8: the groove of a cleat or a
ledge laid in the band every layer of a hexagon, fish scale or wide diamond
shares, its upright side, set from the band's top so one rail passes behind
each row.  Walls too small for it are made flat with a warning, as rectangles
are.  A wide diamond's band is its flat at the points, so that flat is what
has to be long enough.  Tall diamonds keep flat backs.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from test_tessellations_page import _run
from test_wall_clay import asked_with, print_of, saved, wall_payload
from test_wall_pattern import sliced_tile

from clayline import relief_tiles as rt
from clayline import shaped_hangers as sh
from clayline import shaped_tiles as st
from clayline.webui import tessellations_work as tw


def wall(shape: str, edge: str, columns: int, rows: int, width: float = 300.0, **job: Any):
    """A flat wall half as tall as it is wide, unless an aspect is given.  The
    shape "wide_diamond" is a diamond of the wide kind."""

    aspect = job.pop("aspect", 0.5)
    if shape == "wide_diamond":
        shape, job["diamond_kind"] = "diamond", "wide"
    return rt.plan_wall(
        rt.blank_relief(aspect),
        rt.TileJob(
            wall_width_mm=width,
            columns=columns,
            rows=rows,
            design=job.pop("design", "flat"),
            stand_on=edge,
            shape=shape,
            **job,
        ),
    )


# Walls big enough: hexagons 147.4 mm tall (a cleat on the standard rail
# needs 122), fish scales three rows up, and wide diamonds with an 80 mm flat
# at the points (a cleat on the standard rail needs 61.5), so each wall has
# whole tiles and part tiles along its edges, with the full bands of clay
# above and below the groove.
WALLS: dict[str, tuple[int, int, float, dict[str, Any]]] = {
    "hexagon": (2, 3, 1.0, {}),
    "fish_scale": (2, 3, 1.3, {}),
    "wide_diamond": (2, 3, 1.0, {"point_flat_mm": 80.0}),
}


def shaped(name: str, edge: str, **job: Any) -> rt.WallPlan:
    columns, rows, aspect, more = WALLS[name]
    return wall(name, edge, columns, rows, aspect=aspect, **{**more, **job})


def _levels(mesh: rt.TileMesh) -> np.ndarray:
    levels = len(np.unique(mesh.vertices[:, 2]))
    return mesh.vertices.reshape(levels, -1, 3)


@pytest.mark.parametrize("edge", ["left", "right"])
@pytest.mark.parametrize("design", ["cleat", "ledge"])
@pytest.mark.parametrize("shape", ["hexagon", "fish_scale", "wide_diamond"])
def test_the_groove_sits_inside_every_layer_at_one_height_along_each_row(
    shape: str, design: str, edge: str
) -> None:
    rows = WALLS[shape][1]
    plan = shaped(shape, edge, design=design)
    assert plan.ok, plan.problems
    assert plan.job.design == design and plan.warnings == ()
    job = plan.job
    coil, half = job.coil_mm, job.coil_mm / 2.0
    groove = job.rail_thickness_mm + job.rail_clearance_mm
    tops = rt.wall_facts(plan)["rail"]["top_edges_fired"]
    assert len(tops) == rows and all(np.diff(tops) > 0.0)
    seats: dict[int, list[float]] = {}
    for tile in plan.tiles:
        inner = sh.groove_on_wall(job, tile, plan.grow)
        assert inner is not None, tile.name
        back_count = len(inner) + 2
        ring = _levels(rt.build_tile(plan, tile.row, tile.column))
        back = ring[:, :back_count, :]
        # The groove's depth is the rail's thickness and its clearance.
        assert back[:, :, 1].max() == pytest.approx(groove + half, abs=1e-9)
        outline = st._outline_in_print(tile)
        low, high = st.chords(outline, ring[:, 0, 2])
        for level in range(len(ring)):
            off = back[level, 1:-1]
            off = off[off[:, 1] > half + 1e-6]
            # The coil round the groove stays at least a coil inside this layer.
            assert off[:, 0].min() - half - low[level] >= coil - 1e-6, (tile.name, level)
            assert high[level] - (off[:, 0].max() + half) >= coil - 1e-6, (tile.name, level)
            # The back runs flat from the layer's ends to the groove.
            assert back[level, 0, 0] == pytest.approx(low[level] + half, abs=1e-9)
            assert back[level, -1, 0] == pytest.approx(high[level] - half, abs=1e-9)
        # Where the rail's top edge sits on this tile, read off its file: the
        # groove's deepest points are its bottom and the hook's top.
        deepest = back[0, np.abs(back[0, :, 1] - (groove + half)) < 1e-9, 0]
        _left, bottom, _width, height = tile.box
        on_wall = deepest + bottom if edge == "left" else bottom + height - deepest
        hook = float(on_wall.max())
        seat = hook - job.rail_clearance_mm if design == "cleat" else hook
        seats.setdefault(tile.row, []).append(seat)
    for row, found in seats.items():
        # One rail behind every tile and part tile of a row, where the sheet says.
        assert max(found) - min(found) < 1e-6, row
        assert found[0] == pytest.approx(tops[row], abs=1e-6)
    assert any(tile.part for tile in plan.tiles) and any(not tile.part for tile in plan.tiles)


@pytest.mark.parametrize(
    ("shape", "design", "need"),
    [("hexagon", "cleat", 122.0), ("hexagon", "ledge", 100.0)],
)
def test_the_page_line_names_a_whole_hexagons_height(shape: str, design: str, need: float) -> None:
    needs = rt.wall_facts(shaped(shape, "left", design=design))["hanger_needs"]
    assert needs["tile_height_fired"] == pytest.approx(need)
    assert "point_flat_fired" not in needs


def test_walls_too_small_for_the_hanger_are_made_flat_with_a_warning() -> None:
    hexagons = wall("hexagon", "left", 3, 2, aspect=0.5, design="cleat")
    assert hexagons.ok and hexagons.job.design == "flat" and hexagons.design_asked == "cleat"
    assert hexagons.warnings == (
        "A cleat on this rail needs hexagons at least 122 mm tall, and these are 117.5 mm, "
        "so they are flat for now. Fewer rows or a shorter rail brings the cleat back.",
    )
    assert rt.wall_facts(hexagons)["hanger_needs"]["tile_height_fired"] == pytest.approx(122.0)
    # The same hexagons hold a ledge, which needs less height.
    assert wall("hexagon", "left", 3, 2, aspect=0.5, design="ledge").job.design == "ledge"
    scales = wall("fish_scale", "right", 3, 4, aspect=0.6, design="ledge")
    assert scales.ok and scales.job.design == "flat" and scales.design_asked == "ledge"
    assert scales.warnings[0].startswith("A ledge on this rail needs fish scales at least ")
    assert "so they are flat for now" in scales.warnings[0]
    tall = rt.wall_facts(scales)["hanger_needs"]["tile_height_fired"]
    assert tall > scales.whole[1]
    # Flat, every piece has a flat back and the sheet lists no rails.
    assert "rail" not in rt.wall_facts(scales)
    ring = _levels(rt.build_tile(scales, 0, 0))
    assert np.allclose(ring[:, :2, 1], scales.job.coil_mm / 2.0)


def _bare_bottom_row() -> tuple[rt.WallPlan, float]:
    """Fish scales whose bottom row is too short for the cleat, and the rail."""

    # The fish scales' bottom row is cut level with the foot of their straight
    # sides, so its band is a little shorter than a whole scale's.  A rail
    # that needs a length between the two leaves the bottom row flat.
    columns, rows, aspect, _more = WALLS["fish_scale"]
    plan = wall("fish_scale", "left", columns, rows, aspect=aspect)
    bands = {tile.name: np.subtract(*sh.band(tile)[::-1]) for tile in plan.tiles}
    bottom = max(bands["r01c01"], bands["r01c02"])
    whole = bands["r02c02"]
    assert bottom < whole - 0.5
    hook = rt._hook(rt.TileJob(wall_width_mm=300.0, columns=2, rows=3, design="cleat"), 1.0)
    rail = 38.0 + (bottom + whole) / 2.0 - hook.need
    plan = wall(
        "fish_scale", "left", columns, rows, aspect=aspect, design="cleat", rail_height_mm=rail
    )
    return plan, rail


def test_a_part_tile_too_short_for_the_groove_is_made_flat_on_its_own() -> None:
    plan, _rail = _bare_bottom_row()
    assert plan.ok and plan.job.design == "cleat"
    assert plan.warnings == (
        "The part tiles r01c01 and r01c02 at the wall's edges are too short for a cleat, so "
        "they hang without one: fix them to the wall with adhesive. Row 1 needs no rail.",
    )
    half = plan.job.coil_mm / 2.0
    for tile in plan.tiles:
        ring = _levels(rt.build_tile(plan, tile.row, tile.column))
        grooved = sh.groove_on_wall(plan.job, tile, plan.grow) is not None
        assert grooved is (tile.row > 0), tile.name
        if not grooved:
            assert np.allclose(ring[:, :2, 1], half)
            assert ring[:, 2, 1].min() > half


def test_a_row_made_flat_all_along_is_left_off_every_rail_list() -> None:
    # The warning says Row 1 needs no rail; the sheet, the facts, the 3D
    # view's rails and the page's Rails list say so too, never a height
    # (requested 2026-12-07).
    plan, rail = _bare_bottom_row()
    assert plan.warnings[0].endswith("Row 1 needs no rail.")
    tops = rt.wall_facts(plan)["rail"]["top_edges_fired"]
    assert tops[0] is None and all(isinstance(top, float) for top in tops[1:])
    assert tops[1:] == pytest.approx([plan.fired(top) for top in sh.rail_tops(plan)[1:]])
    look = rt.wall_look(plan)
    sheet = rt.tile_sheet_html(plan, look, rt.png_bytes(rt.shaded(look["surface"], look["cell"])))
    assert "<tr><th>Row 1</th><td>Needs no rail</td></tr>" in sheet
    assert "<tr><th>Row 2</th><td>" in sheet and "<tr><th>Row 3</th><td>" in sheet
    job = {
        "wall_width_mm": 300,
        "columns": 2,
        "rows": 3,
        "design": "cleat",
        "shape": "fish_scale",
        "stand_on": "left",
        "rail_height_mm": rail,
    }
    surface = tw.Tessellations().surface(wall_payload(job, None, height=390.0))
    assert surface["ok"] is True and surface["design"] == "cleat"
    assert surface["rail"]["tops_mm"] == pytest.approx(tops[1:])


def test_the_page_lists_a_row_made_flat_all_along_as_needing_no_rail() -> None:
    # The bump's wall 300 mm wide, fish scales two across and three up: the
    # bottom row's band is 40.3 mm and the others' 41.1, and a cleat on a
    # rail 17.5 mm tall needs 40.5.
    out = _run(
        r"""
  await smallWall(2, 3, 300);
  click('input[name="tessShape"][value="fish_scale"]');
  await settle(1000);
  type("#tessRows", 3);
  click('input[name="tessDesign"][value="cleat"]');
  type("#tessRailHeight", 17.5);
  await settle(1000);
  out.asked = jobs().at(-1);
  out.rails = $$("#tessRailList li").map((item) => item.textContent);
  out.facts = wall.state().plan.facts;
  out.warnings = wall.state().plan.warnings;
"""
    )
    asked = out["asked"]
    assert asked["shape"] == "fish_scale" and asked["rows"] == 3
    assert asked["rail_height_mm"] == 17.5
    assert out["facts"]["design"] == "cleat", out["warnings"]
    assert out["warnings"][0].endswith("Row 1 needs no rail.")
    tops = out["facts"]["rail"]["top_edges_fired"]
    assert tops[0] is None and 0.0 < tops[1] < tops[2]
    assert out["rails"] == [
        "Row 1: needs no rail",
        *(f"Row {row}: {math.floor(top + 0.5)} mm" for row, top in enumerate(tops[1:], 2)),
    ]


def test_diamonds_triangles_and_leaning_bricks_keep_flat_backs() -> None:
    # Tall diamonds say the clay's reason, and where a hanger is to be had
    # (requested 2026-12-07).
    for design in ("cleat", "ledge"):
        diamonds = wall("diamond", "bottom", 2, 3, design=design)
        assert diamonds.problems == (
            "Tall diamonds print in layers that run across the wall, so a groove along the "
            "back would have no clay under it. Wide diamonds can hang on a rail; choose Wide "
            f"for a {design}, or the flat tile.",
        )
    triangles = wall("triangle", "bottom", 3, 2, design="ledge")
    assert any("flat backs" in problem for problem in triangles.problems)
    leaning = wall("brick", "bottom", 3, 3, design="cleat", brick_kind="leaning")
    assert any("flat backs" in problem for problem in leaning.problems)
    # Hexagons and fish scales standing on a bottom or top edge are still refused.
    assert not wall("hexagon", "bottom", 2, 3, aspect=1.0, design="cleat").ok


# ------------------------------------------------------------ wide diamonds


def _groove_clay(plan: rt.WallPlan, tile: rt.Tile) -> tuple[np.ndarray, np.ndarray]:
    """The clay below and above the groove on every layer of a piece, read off its
    file at the groove's own lowest and highest places: from the layer's end to
    the groove's face, at the lip and at the hook's top."""

    half = plan.job.coil_mm / 2.0
    inner = sh.groove_on_wall(plan.job, tile, plan.grow)
    assert inner is not None, tile.name
    ring = _levels(rt.build_tile(plan, tile.row, tile.column))
    back = ring[:, : len(inner) + 2, :]
    low, high = st.chords(st._outline_in_print(tile), ring[:, 0, 2])
    lips, tops = [], []
    for level in range(len(ring)):
        off = back[level, 1:-1]
        off = off[off[:, 1] > half + 1e-6]
        # The coil's middle runs half a coil in from the groove's face.
        lips.append(off[:, 0].min() + half - low[level])
        tops.append(high[level] - (off[:, 0].max() - half))
    return np.array(lips), np.array(tops)


@pytest.mark.parametrize("edge", ["left", "right"])
@pytest.mark.parametrize("design", ["cleat", "ledge"])
def test_wide_diamonds_hang_on_the_least_flat_the_page_names(design: str, edge: str) -> None:
    # The flat named is the one typed: a wall at exactly that flat keeps its
    # hanger, every piece is drawn, and on every layer the lip and the band
    # above the groove are at least a coil of clay.
    short = wall("wide_diamond", edge, 2, 3, aspect=1.0, design=design, point_flat_mm=20.0)
    assert short.ok and short.job.design == "flat"
    least = rt.wall_facts(short)["hanger_needs"]["point_flat_fired"]
    assert least == pytest.approx({"cleat": 61.5, "ledge": 50.5}[design])
    plan = wall("wide_diamond", edge, 2, 3, aspect=1.0, design=design, point_flat_mm=least)
    assert plan.ok and plan.job.design == design and plan.warnings == (), plan.warnings
    coil = plan.job.coil_mm
    for tile in plan.tiles:
        assert np.subtract(*sh.band(tile)[::-1]) == pytest.approx(least)
        lips, tops = _groove_clay(plan, tile)
        assert lips.min() >= coil - 1e-6 and tops.min() >= coil - 1e-6, tile.name
    # Half a millimetre less, and it is flat for now, with the clay's reason.
    under = wall("wide_diamond", edge, 2, 3, aspect=1.0, design=design, point_flat_mm=least - 0.5)
    assert under.job.design == "flat" and under.design_asked == design
    assert f"needs that flat at least {least:g} mm long" in under.warnings[0]
    # One rail a row, at the seat of every piece in it.
    tops = rt.wall_facts(plan)["rail"]["top_edges_fired"]
    assert len(tops) == 3 and all(np.diff(tops) > 0.0)
    for tile in plan.tiles:
        back = sh._groove(plan.job, tile, plan.grow)
        assert back is not None and back.seat is not None
        assert sh.band(tile)[0] + back.seat == pytest.approx(tops[tile.row], abs=1e-9)
    # Mesh Mode slices a whole diamond and a half diamond as one loop a layer.
    for row, column in ((0, 0), (1, 0)):
        layers = sliced_tile(plan, row, column).layers
        assert len(layers) > 20
        assert all(len(layer.rings) == 1 for layer in layers), (row, column)


@pytest.mark.parametrize("edge", ["left", "right"])
def test_the_groove_check_reads_the_hooks_real_top_not_its_tip(edge: str) -> None:
    # A cleat's hook reaches higher up the wall than the groove's last point,
    # its tip.  Layers that end between the two leave the hook outside the
    # clay, and the check says so.
    plan = shaped("wide_diamond", edge, design="cleat")
    coil = plan.job.coil_mm
    tile = next(tile for tile in plan.tiles if not tile.part)
    groove = sh.groove_on_wall(plan.job, tile, plan.grow)
    assert groove is not None
    _left, bottom, _width, height = tile.box
    # The groove in the print frame, from the edge the piece stands on, as
    # level_backs reads it: from its first point to its last.
    inner = groove[:, 0] - bottom if edge == "left" else bottom + height - groove[::-1, 0]
    # The hook's top lies more than a coil past the tip.
    tip, hook = (inner[-1], inner.max()) if edge == "left" else (inner[0], inner.min())
    assert abs(float(hook) - float(tip)) > coil + 1.0
    if edge == "left":
        low = np.array([float(inner[0]) - 2.0 * coil])
        high = np.array([float(inner.max()) - 1.0])
    else:
        low = np.array([float(inner.min()) + 1.0])
        high = np.array([float(inner[-1]) + 2.0 * coil])
    # Read only at its first and last points, the groove would sit a coil
    # inside this layer at both ends: only the hook's real top is outside it.
    assert float(inner[0]) - low[0] >= coil and high[0] - float(inner[-1]) >= coil
    with pytest.raises(ValueError, match="runs out of its layers"):
        sh.level_backs(plan, tile, low, high)


@pytest.mark.parametrize("edge", ["left", "right"])
def test_hexagons_a_little_over_the_need_keep_the_hanger_and_every_piece_draws(
    edge: str,
) -> None:
    # A band between the hanger's need and its full bands of clay keeps the
    # groove with thinner bands, down to a coil each, as a rectangle does;
    # every piece is drawn, and slices as one loop a layer.
    need = rt._hook(rt.TileJob(wall_width_mm=300.0, columns=2, rows=3, design="cleat"), 1.0).need
    low, high = 0.5, 1.5
    for _ in range(50):
        aspect = (low + high) / 2.0
        tile = wall("hexagon", edge, 2, 3, aspect=aspect).tiles[0]
        if np.subtract(*sh.band(tile)[::-1]) < need + 0.5:
            low = aspect
        else:
            high = aspect
    plan = wall("hexagon", edge, 2, 3, aspect=high, design="cleat")
    assert plan.ok and plan.job.design == "cleat" and plan.warnings == ()
    coil = plan.job.coil_mm
    for tile in plan.tiles:
        assert np.subtract(*sh.band(tile)[::-1]) == pytest.approx(need + 0.5, abs=1e-3)
        lips, tops = _groove_clay(plan, tile)
        assert lips.min() >= coil - 1e-6 and tops.min() >= coil - 1e-6, tile.name
        assert min(lips.min(), tops.min()) < 2.0 * coil, tile.name
    layers = sliced_tile(plan, 0, 0).layers
    assert len(layers) > 20 and all(len(layer.rings) == 1 for layer in layers)


def _rail_for_band(plan: rt.WallPlan, length: float) -> float:
    """The rail height, fired, whose hanger needs a band exactly ``length`` long, printed."""

    hook = rt._hook(plan.job, plan.grow)
    return (length - (hook.need - hook.opening)) / plan.grow - plan.job.rail_clearance_mm


@pytest.mark.parametrize("edge", ["left", "right"])
@pytest.mark.parametrize("design", ["cleat", "ledge"])
@pytest.mark.parametrize("shape", ["hexagon", "fish_scale"])
def test_a_band_exactly_the_hangers_need_draws_every_piece(
    shape: str, design: str, edge: str
) -> None:
    # A band exactly as long as the hanger needs planned with its hanger and
    # then could not be drawn: the lip and the band above the groove were a
    # coil each, so the coil's run down to the wall and its run back out into
    # the groove lay on one line (requested 2026-12-07).  They are laid a hair
    # over a coil now, the hair taken from the room round the rail.
    first = shaped(shape, edge, design=design)
    whole = [tile for tile in first.tiles if not tile.part]
    shortest = min(whole, key=lambda tile: np.subtract(*sh.band(tile)[::-1]))
    length = float(np.subtract(*sh.band(shortest)[::-1]))
    plan = shaped(shape, edge, design=design, rail_height_mm=_rail_for_band(first, length))
    assert plan.ok and plan.job.design == design, plan.problems
    assert rt._hook(plan.job, plan.grow).need == pytest.approx(length, abs=1e-9)
    coil = plan.job.coil_mm
    hung = [tile for tile in plan.tiles if sh.groove_on_wall(plan.job, tile, plan.grow) is not None]
    assert shortest.name in {tile.name for tile in hung}
    for tile in plan.tiles:
        st.build_piece(plan, tile)
    lips, tops = _groove_clay(plan, shortest)
    assert lips.min() >= coil and tops.min() >= coil
    assert min(lips.min(), tops.min()) < coil + rt._FOLD_MM
    # The piece slices as one loop on every layer.
    layers = sliced_tile(plan, shortest.row, shortest.column).layers
    assert len(layers) > 20 and all(len(layer.rings) == 1 for layer in layers)


@pytest.mark.parametrize("design", ["cleat", "ledge"])
def test_a_rectangle_exactly_as_tall_as_its_hanger_needs_draws(design: str) -> None:
    # The same hair for rectangles, which shared the fault.  A rectangle more
    # than a hair over its need is drawn as it always was: the pinned walls
    # (test_tessellations_pins.py) hold that.
    def plain(**job: Any) -> rt.WallPlan:
        return rt.plan_wall(
            rt.blank_relief(0.5),
            rt.TileJob(wall_width_mm=300.0, columns=2, rows=2, design=design, **job),
        )

    first = plain()
    plan = plain(rail_height_mm=_rail_for_band(first, first.tile_h))
    assert plan.ok and plan.job.design == design and plan.warnings == ()
    hook = rt._hook(plan.job, plan.grow)
    assert hook.need == pytest.approx(plan.tile_h, abs=1e-9)
    mesh = rt.build_tile(plan, 0, 0)
    assert len(mesh.faces) > 0
    half = plan.job.coil_mm / 2.0
    back = plan.back
    # The lip, from the tile's edge to the groove's face, is a hair over a coil.
    lip = float(back[back[:, 1] > half + 1e-6][:, 0].min()) + half
    assert plan.job.coil_mm < lip < plan.job.coil_mm + rt._FOLD_MM


def test_wide_diamonds_too_small_for_the_hanger_are_flat_for_now() -> None:
    # Four coils typed at the points holds no cleat on the standard rail: the
    # warning names the flat it needs.
    plan = wall("wide_diamond", "left", 2, 3, aspect=1.0, design="cleat", point_flat_mm=20.0)
    assert plan.ok and plan.job.design == "flat" and plan.design_asked == "cleat"
    assert plan.warnings == (
        "A cleat's groove runs along the flat at each diamond's side, and on this rail it "
        "needs that flat at least 61.5 mm long. These diamonds' flats are 20 mm, so they are "
        "flat for now. A longer Flat at the points or a shorter rail brings the cleat back.",
    )
    needs = rt.wall_facts(plan)["hanger_needs"]
    assert needs["point_flat_fired"] == pytest.approx(61.5)
    assert needs["tile_height_fired"] == pytest.approx(61.5)
    # Flat, every piece has a flat back and the sheet lists no rails.
    assert "rail" not in rt.wall_facts(plan)
    ring = _levels(rt.build_tile(plan, 0, 0))
    assert np.allclose(ring[:, :2, 1], plan.job.coil_mm / 2.0)
    # Shrinkage grows the flat typed and the groove for the rail alike: the
    # notch is grown to fit the rail once fired, its coils of clay are not.
    shrunk = wall(
        "wide_diamond",
        "right",
        2,
        3,
        aspect=1.0,
        design="ledge",
        shrinkage_percent=10,
        point_flat_mm=20.0,
    )
    fired = rt.wall_facts(shrunk)["hanger_needs"]["point_flat_fired"]
    assert fired == pytest.approx((10.0 + (38.0 + 2.0) / 0.9 + 0.5) * 0.9)
    assert "needs that flat at least 49.5 mm long" in shrunk.warnings[0]
    kept = wall(
        "wide_diamond",
        "right",
        2,
        3,
        aspect=1.0,
        design="ledge",
        shrinkage_percent=10,
        point_flat_mm=49.5,
    )
    assert kept.job.design == "ledge" and kept.warnings == ()
    # A rail too thin for the sloped hook keeps the cleat, its hook square
    # (requested 2026-12-07), with the flat its notch needs.
    thin = wall("wide_diamond", "left", 2, 3, aspect=1.0, design="cleat", rail_thickness_mm=8)
    assert thin.job.design == "cleat" and thin.warnings == ()


@pytest.mark.parametrize("edge", ["left", "right"])
@pytest.mark.parametrize("design", ["cleat", "ledge"])
def test_wide_diamonds_left_to_clayline_get_the_flat_their_hanger_needs(
    design: str, edge: str
) -> None:
    # A cleat or a ledge chosen is the one built: the flat at the points, left
    # to Clayline, is made as long as the groove needs (requested 2026-12-07).
    # Flat chosen, it is the four coils it always was.
    least = {"cleat": 61.5, "ledge": 50.5}[design]
    plan = wall("wide_diamond", edge, 2, 3, aspect=1.0, design=design)
    assert plan.ok and plan.job.design == design and plan.warnings == (), plan.warnings
    facts = rt.wall_facts(plan)
    assert facts["point_flat_fired"] == pytest.approx(least)
    assert facts["hanger_needs"]["point_flat_fired"] == pytest.approx(least)
    flat = wall("wide_diamond", edge, 2, 3, aspect=1.0)
    assert rt.wall_facts(flat)["point_flat_fired"] == pytest.approx(20.0)
    coil = plan.job.coil_mm
    tops = facts["rail"]["top_edges_fired"]
    assert len(tops) == 3 and all(np.diff(tops) > 0.0)
    for tile in plan.tiles:
        assert np.subtract(*sh.band(tile)[::-1]) == pytest.approx(least)
        back = sh._groove(plan.job, tile, plan.grow)
        assert back is not None and back.seat is not None
        assert sh.band(tile)[0] + back.seat == pytest.approx(tops[tile.row], abs=1e-9)
        lips, top_clay = _groove_clay(plan, tile)
        assert lips.min() >= coil - 1e-6 and top_clay.min() >= coil - 1e-6, tile.name
    # Shrinkage grows the flat with the groove.  The flat is the number the
    # line under the rail's boxes names, rounded up to the half millimetre.
    shrunk = wall("wide_diamond", edge, 2, 3, aspect=1.0, design=design, shrinkage_percent=12)
    assert shrunk.ok and shrunk.job.design == design
    needs = rt.wall_facts(shrunk)["hanger_needs"]["point_flat_fired"]
    assert needs == pytest.approx({"cleat": 61.44, "ledge": 49.24}[design])
    assert rt.wall_facts(shrunk)["point_flat_fired"] == pytest.approx(
        {"cleat": 61.5, "ledge": 49.5}[design]
    )


def test_wide_diamonds_with_no_room_for_the_flat_are_the_flat_tiles_saying_why() -> None:
    # Three rows of wide diamonds on a wall 150 mm tall leave no room for a
    # 61.5 mm flat: the tiles are the ones the flat tile has, and the warning
    # says what brings the cleat back.  One row fewer does.
    plan = wall("wide_diamond", "left", 3, 3, design="cleat")
    flat = wall("wide_diamond", "left", 3, 3)
    assert plan.ok and plan.job.design == "flat" and plan.design_asked == "cleat"
    assert [tile.outline for tile in plan.tiles] == [tile.outline for tile in flat.tiles]
    assert rt.wall_facts(plan)["point_flat_fired"] == pytest.approx(20.0)
    assert plan.warnings == (
        "A cleat's groove runs along the flat at each diamond's side, and on this rail it "
        "needs that flat at least 61.5 mm long, more than these diamonds have room for, so "
        "they are flat for now. Fewer rows or a shorter rail brings the cleat back.",
    )
    fewer = wall("wide_diamond", "left", 3, 2, design="cleat")
    assert fewer.ok and fewer.job.design == "cleat" and fewer.warnings == ()
    # One row already: only a shorter rail is named.
    single = wall("wide_diamond", "left", 3, 1, aspect=0.15, design="ledge")
    assert single.ok and single.job.design == "flat"
    assert single.warnings[0].endswith(
        "more than these diamonds have room for, so they are flat for now. "
        "A shorter rail brings the ledge back."
    )
    # A hanger left off for its own reason says that reason, on the flat
    # tile's tiles: a tile too shallow.
    for more, words in (({"body_depth_mm": 20.0}, "A cleat needs a tile depth of at least 31 mm"),):
        left_off = wall("wide_diamond", "left", 2, 3, aspect=1.0, design="cleat", **more)
        same = wall("wide_diamond", "left", 2, 3, aspect=1.0, **more)
        assert left_off.ok and left_off.job.design == "flat"
        assert words in left_off.warnings[0]
        assert len(left_off.warnings) == 1, left_off.warnings
        assert [t.outline for t in left_off.tiles] == [t.outline for t in same.tiles]


# ------------------------------------------------------------ saved for real

# Small walls on small rails, so they save quickly: a cleat on a rail 13 mm
# thick and 10 mm tall needs a band of 39.5 mm, a ledge on 6 by 10 one of 34.5.
REAL_WALLS = {
    "hexagons cleat": (
        {
            "wall_width_mm": 160,
            "columns": 2,
            "rows": 2,
            "design": "cleat",
            "shape": "hexagon",
            "stand_on": "left",
            "rail_thickness_mm": 13,
            "rail_height_mm": 10,
        },
        116.0,
    ),
    "fish scales ledge": (
        {
            "wall_width_mm": 160,
            "columns": 2,
            "rows": 2,
            "design": "ledge",
            "shape": "fish_scale",
            "stand_on": "right",
            "rail_thickness_mm": 6,
            "rail_height_mm": 10,
        },
        120.0,
    ),
    # A 40 mm flat at the points holds the cleat's full bands.
    "wide diamonds cleat": (
        {
            "wall_width_mm": 160,
            "columns": 2,
            "rows": 2,
            "design": "cleat",
            "shape": "diamond",
            "diamond_kind": "wide",
            "point_flat_mm": 40,
            "stand_on": "right",
            "rail_thickness_mm": 13,
            "rail_height_mm": 10,
        },
        120.0,
    ),
    # The flat left to Clayline: as long as the ledge needs and no longer,
    # 22.5 mm, so the bands above and below the notch are their thinnest.
    "wide diamonds ledge, flat left to Clayline": (
        {
            "wall_width_mm": 160,
            "columns": 2,
            "rows": 2,
            "design": "ledge",
            "shape": "diamond",
            "diamond_kind": "wide",
            "stand_on": "left",
            "rail_thickness_mm": 6,
            "rail_height_mm": 10,
        },
        120.0,
    ),
}


@pytest.fixture(scope="module", params=list(REAL_WALLS))
def real_wall(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory):
    from clayline.webui.app import wall_tile_print_file

    job, height = REAL_WALLS[request.param]
    asked = asked_with(None)
    studio = tw.Tessellations(print_file=wall_tile_print_file)
    payload = wall_payload(job, None, height=height)
    planned = studio.plan({**payload, "print": print_of(asked)})
    status = saved(studio, payload, asked, tmp_path_factory.mktemp("hung"))
    return {"job": job, "height": height, "planned": planned, "status": status}


def test_a_hung_wall_saves_a_print_file_for_every_piece_counting_the_groove(
    real_wall: dict[str, Any],
) -> None:
    planned, status, job = real_wall["planned"], real_wall["status"], real_wall["job"]
    assert planned["ok"] is True, planned["problems"]
    assert planned["facts"]["design"] == job["design"] and planned["warnings"] == []
    assert status["state"] == "finished", status
    count = len(planned["tiles"])
    assert count == 5
    # Mesh Mode sliced every piece as one loop a layer: none was left without.
    assert status["print_files"]["made"] == count and status["print_files"]["without"] == []
    folder = Path(status["folder"])
    assert len(list(folder.glob("*.gcode"))) == count
    sheet = (folder / status["sheet"]).read_text(encoding="utf-8")
    # The sheet says where each row's rail or strip goes.
    assert "Where the top edge of each" in sheet and "Row 2" in sheet
    clay, exact = planned["clay"], status["print_files"]["clay"]
    assert clay is not None and clay["tiles"] == exact["tiles"] == count
    for key in ("volume_mm3", "print_seconds"):
        assert clay[key] == pytest.approx(exact[key], rel=0.05), key
    # The clay line counts the groove: the same wall made flat takes less clay.
    # Diamonds keep the flat at the points the hanger was given.
    same = {**job, "design": "flat"}
    if "point_flat_fired" in planned["facts"]:
        same["point_flat_mm"] = planned["facts"]["point_flat_fired"]
    flat = tw.Tessellations().plan(
        {
            **wall_payload(same, None, height=real_wall["height"]),
            "print": print_of(asked_with(None)),
        }
    )
    assert flat["clay"]["volume_mm3"] < clay["volume_mm3"]


@pytest.mark.parametrize("name", list(REAL_WALLS))
def test_a_grooved_piece_slices_as_one_loop_on_every_layer(name: str) -> None:
    job, height = REAL_WALLS[name]
    plan = rt.plan_wall(
        rt.blank_relief(height / 160.0),
        rt.TileJob(**{key: value for key, value in job.items()}),  # type: ignore[arg-type]
    )
    assert plan.ok and plan.job.design == job["design"], (plan.problems, plan.warnings)
    for row, column in ((0, 0), (1, 1)):
        layers = sliced_tile(plan, row, column).layers
        assert len(layers) > 20
        assert all(len(layer.rings) == 1 for layer in layers), (row, column)


# ----------------------------------------------------------------- the page


def test_the_page_offers_cleat_and_ledge_for_hexagons_and_fish_scales() -> None:
    out = _run(
        r"""
  await smallWall(2, 2);
  click('input[name="tessDesign"][value="cleat"]');
  await settle(1000);
  for (const shape of ["hexagon", "fish_scale", "diamond"]) {
    click(`input[name="tessShape"][value="${shape}"]`);
    await settle(1000);
    out[shape] = {
      asked: jobs().at(-1),
      designs: $$('input[name="tessDesign"]').map((radio) => [radio.value, radio.disabled]),
      lineWhy: $('input[name="tessDesign"][value="line"]').closest("label").getAttribute("title"),
      rails: shown("#tessRailFields"),
      needs: shown("#tessHangerNeeds") ? $("#tessHangerNeeds").textContent : null,
      madeFlat: shown("#tessDesignMadeFlat"),
    };
    if (shape === "fish_scale") {
      click('input[name="tessDesign"][value="cleat"]');
      await settle(1000);
    }
  }
"""
    )
    for shape in ("hexagon", "fish_scale"):
        seen = out[shape]
        # The cleat chosen before stays, and nothing is greyed: the one-line
        # tile takes every shape too (requested 2026-12-07), with its own title.
        assert seen["asked"]["design"] == "cleat" and seen["asked"]["shape"] == shape
        assert seen["designs"] == [
            ["cleat", False],
            ["ledge", False],
            ["flat", False],
            ["line", False],
        ]
        assert seen["lineWhy"].startswith("An experiment")
        assert seen["rails"] is True
        # The bump's small wall is too small for the cleat: made flat, with
        # the line saying how tall the tiles must be.
        assert seen["madeFlat"] is True
        assert seen["needs"].startswith("This cleat needs tiles at least ")
    assert out["hexagon"]["needs"].startswith("This cleat needs tiles at least 122 mm tall")
    # Tall diamonds keep flat backs: the cleat goes to the flat tile.
    assert out["diamond"]["asked"]["design"] == "flat"
    greyed = [disabled for _design, disabled in out["diamond"]["designs"]]
    assert greyed == [True, True, False, False]


TALL_TITLE = (
    "Tall diamonds print in layers that run across the wall, so a groove along the back "
    "would have no clay under it. Wide diamonds can hang on a rail."
)


def test_the_page_offers_cleat_and_ledge_for_wide_diamonds_only() -> None:
    # The bump's wall 300 mm wide is 180 tall: two rows of wide diamonds have
    # room for a cleat's 61.5 mm flat, three do not.
    out = _run(
        r"""
  await smallWall(2, 2, 300);
  click('input[name="tessShape"][value="diamond"]');
  await settle(1000);
  const seen = () => ({
    asked: jobs().at(-1),
    designs: $$('input[name="tessDesign"]').map((radio) => [radio.value, radio.disabled]),
    cleatWhy: $('input[name="tessDesign"][value="cleat"]').closest("label").getAttribute("title"),
    rails: shown("#tessRailFields"),
    needs: shown("#tessHangerNeeds") ? $("#tessHangerNeeds").textContent : null,
    madeFlat: shown("#tessDesignMadeFlat") ? $("#tessDesignMadeFlat").textContent : null,
    flat: $("#tessPointFlat").value,
    follows: $("#tessPointFlatFollow").getAttribute("aria-pressed"),
    facts: wall.state().plan && wall.state().plan.facts,
    railList: $$("#tessRailList li").map((item) => item.textContent),
  });
  out.tall = seen();
  click('input[name="tessDiamondKind"][value="wide"]');
  await settle(1000);
  type("#tessRows", 2);
  click('input[name="tessDesign"][value="cleat"]');
  await settle(1000);
  out.wide = seen();
  type("#tessPointFlat", 30);
  await settle(1000);
  out.typed = seen();
  click("#tessPointFlatFollow");
  await settle(1000);
  type("#tessRows", 3);
  await settle(1000);
  out.crowded = seen();
  click('input[name="tessDiamondKind"][value="tall"]');
  await settle(1000);
  out.back = seen();
"""
    )
    tall = out["tall"]
    assert [disabled for _design, disabled in tall["designs"]] == [True, True, False, False]
    assert tall["cleatWhy"] == TALL_TITLE
    wide = out["wide"]
    # Wide diamonds take either hanger, and every design can be chosen.  The
    # cleat chosen is the one built: the flat left to Clayline is made as long
    # as its groove needs (requested 2026-12-07).
    asked = wide["asked"]
    assert asked["diamond_kind"] == "wide" and asked["design"] == "cleat"
    assert asked["stand_on"] == "left" and asked["rows"] == 2
    assert asked["point_flat_mm"] is None
    assert [disabled for _design, disabled in wide["designs"]] == [False, False, False, False]
    assert wide["cleatWhy"] != TALL_TITLE
    assert wide["rails"] is True and wide["madeFlat"] is None
    assert wide["facts"]["design"] == "cleat"
    assert float(wide["flat"]) == pytest.approx(61.5) and wide["follows"] == "true"
    assert wide["needs"].startswith("This cleat needs a flat at the points at least 61.5 mm long")
    assert len(wide["railList"]) == 2
    assert all(line.startswith(f"Row {row}: ") for row, line in enumerate(wide["railList"], 1))
    # A shorter flat typed: made flat, saying why, under the choice.
    typed = out["typed"]
    assert typed["asked"]["point_flat_mm"] == 30 and typed["follows"] == "false"
    assert typed["facts"]["design"] == "flat"
    assert typed["madeFlat"] == (
        "A cleat's groove runs along the flat at each diamond's side, and on this rail it "
        "needs that flat at least 61.5 mm long. These diamonds' flats are 30 mm, so they are "
        "flat for now. A longer Flat at the points or a shorter rail brings the cleat back."
    )
    assert typed["railList"] == []
    # Left to Clayline again, three rows have no room for the flat: the flat
    # tile's diamonds, and what brings the cleat back.
    crowded = out["crowded"]
    assert crowded["asked"]["point_flat_mm"] is None and crowded["asked"]["rows"] == 3
    assert crowded["facts"]["design"] == "flat" and crowded["follows"] == "true"
    assert float(crowded["flat"]) == pytest.approx(20.0)
    assert crowded["madeFlat"].endswith(
        "more than these diamonds have room for, so they are flat for now. "
        "Fewer rows or a shorter rail brings the cleat back."
    )
    # Tall again: the hangers are greyed with the clay's reason, and the
    # cleat goes to the flat tile.
    back = out["back"]
    assert back["asked"]["diamond_kind"] == "tall" and back["asked"]["design"] == "flat"
    assert [disabled for _design, disabled in back["designs"]] == [True, True, False, False]
    assert back["cleatWhy"] == TALL_TITLE
    assert back["rails"] is False
