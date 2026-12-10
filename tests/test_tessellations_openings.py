"""Openings in a wall, and tiles left out (requested 2026-12-08,
docs/plan-size-fields-and-outline-shapes.md, section 13.6).

An opening is a box, an oval or a polygon in fired millimetres that never
stretches, read with every outline and never changing its kind.  The wall is
its outline less its openings: tiles an opening does not touch are kept as
they were, a piece that would keep a hole or stands on no edge is split along
the opening's sides carried out to the tile's edges, and a strip too thin to
stand joins the tile beside it.  A tile left out keeps its name, leaves every
count, and the rail runs on behind it.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

import pytest
import shapely
from fastapi.testclient import TestClient
from test_tessellations_api import PLAN, loaded

from clayline import relief_tiles as rt
from clayline import wall_openings as wop
from clayline import wall_outlines as wo
from clayline.webui.app import create_app

WIDE, TALL = 600.0, 400.0
# Six across and four up: each tile 97.5 mm wide and 97.75 mm tall fired, the
# third tile of the second row from 201 to 298.5 across and 100.75 to 198.5 up.
LEFT, BOTTOM = 201.0, 100.75
TILE_W, TILE_H = 97.5, 97.75


def wall(*openings: dict[str, Any], **job: Any) -> rt.WallPlan:
    values: dict[str, Any] = {
        "wall_width_mm": WIDE,
        "columns": 6,
        "rows": 4,
        "design": "flat",
        "openings": tuple(openings) or None,
    }
    values.update(job)
    return rt.plan_wall(rt.blank_relief(TALL / WIDE), rt.TileJob(**values))


def box(left: float, bottom: float, width: float, height: float, **more: Any) -> dict[str, Any]:
    return {"kind": "box", "left": left, "bottom": bottom, "width": width, "height": height, **more}


def oval(left: float, bottom: float, width: float, height: float, **more: Any) -> dict[str, Any]:
    return {
        "kind": "oval",
        "left": left,
        "bottom": bottom,
        "width": width,
        "height": height,
        **more,
    }


# A box and a round opening 40 mm across in the middle of one tile.
MIDDLE = (LEFT + (TILE_W - 40.0) / 2.0, BOTTOM + (TILE_H - 40.0) / 2.0, 40.0, 40.0)


def opened_wall(plan: rt.WallPlan) -> Any:
    """The wall as it should be: its outline less its openings."""

    rings = plan.outline_parts or ((plan.outline,) if plan.outline is not None else ())
    whole = (
        shapely.union_all([shapely.Polygon(ring) for ring in rings])
        if rings
        else shapely.box(0.0, 0.0, plan.wall_w, plan.wall_h)
    )
    holes = [shapely.Polygon(wop.opening_points(o, plan.grow)) for o in plan.job.openings or ()]
    return whole.difference(shapely.union_all(holes)) if holes else whole


def said_left_out(plan: rt.WallPlan) -> float:
    """The most clay, in square millimetres, the wall's own words say is left
    out round its openings: each crumb named as too small to print (under
    four coils every way, two to a tile at most), each sliver said not to be
    printed by an opening (as wide as it names, along the longest side a
    piece has), each tip said not to be printed away from the openings (as
    long as it names, along the longest side a piece has), and
    the level top of each piece said to stand on a slanted side (up to the
    width it names, along the longest side a piece has)."""

    import re

    least = 4.0 * plan.job.coil_mm
    longest = max(max(tile.box[2], tile.box[3]) for tile in plan.tiles)
    allowed = 0.0
    for line in plan.warnings:
        if "too small to print" in line and (
            "beside the opening" in line or "near the opening" in line
        ):
            allowed += 2 * len(re.findall(r"r\d+c\d+", line)) * least * least
        sliver = re.search(
            r"too narrow for a coil and (?:is|are) not printed.* up to ([\d.]+) mm", line
        )
        if sliver:
            # Each sliver as wide as it names, along the longest side a piece has.
            named = line.split(" by the opening")[0]
            count = len(re.findall(r"r\d+c\d+", named))
            more = re.search(r"and (\d+) more", named)
            count += int(more.group(1)) if more else 0
            allowed += count * (float(sliver.group(1)) + 0.05) * plan.grow * longest
        tip = re.search(
            r"(?:A tip|Tips) of .* not printed, so the wall is bare there for up to ([\d.]+) mm",
            line,
        )
        if tip:
            # Each tip as long as it names, along the longest side a piece has.
            named = line.split(" too narrow")[0]
            count = len(re.findall(r"r\d+c\d+", named))
            more = re.search(r"and (\d+) more", named)
            count += int(more.group(1)) if more else 0
            allowed += count * (float(tip.group(1)) + 0.05) * plan.grow * longest
        slanted = re.search(
            r"([\d,]+) pieces? at the openings stands? on a slanted side.* up to ([\d.]+) mm",
            line,
        )
        if slanted:
            count = int(slanted.group(1).replace(",", ""))
            allowed += count * (float(slanted.group(2)) + 0.05) * plan.grow * longest
    return allowed


def is_the_wall_less_its_openings(plan: rt.WallPlan, before: rt.WallPlan | None = None) -> None:
    """Every piece inside the wall less its openings, none keeping a hole, none
    overlapping, and the pieces and the joints between them covering it all
    but what the wall's words say is left out (:func:`said_left_out`), tips
    thinner than half a coil that no coil could lay (no bigger than a coil's
    square each), and whatever the same
    wall without its openings leaves bare at its outline (``before``)."""

    assert plan.ok, plan.problems
    wanted = opened_wall(plan)
    shapes = [shapely.Polygon(tile.outline) for tile in plan.tiles]
    for tile, shape in zip(plan.tiles, shapes, strict=True):
        assert shape.is_valid and not shape.interiors, tile.name
        assert wanted.buffer(1e-6).contains(shape), tile.name
    union = shapely.union_all(shapes)
    assert union.area == pytest.approx(sum(shape.area for shape in shapes), rel=1e-9)
    names = [tile.name for tile in plan.tiles]
    assert len(set(names)) == len(names)
    grown = shapely.union_all(
        [shape.buffer(plan.joint / 2.0 + 1e-6, join_style="mitre") for shape in shapes]
    )
    if plan.holes:
        # A tile no opening cut keeps its whole joint where an opening's edge
        # falls within it, the tile that was across the joint gone into the
        # opening; a piece an opening cut reaches the opening's edge exactly.
        cut = wop.at_openings(plan)
        kept = [
            shape.buffer(plan.joint + 1e-6, join_style="mitre")
            for tile, shape in zip(plan.tiles, shapes, strict=True)
            if tile.name not in cut
        ]
        edges = shapely.union_all(
            [shapely.Polygon(ring).buffer(plan.joint / 2.0) for ring, _numbers in plan.holes]
        )
        grown = grown.union(shapely.union_all(kept).intersection(edges))
    allowed = said_left_out(plan)
    if before is not None:
        whole = opened_wall(before)
        cover = shapely.union_all(
            [
                shapely.Polygon(tile.outline).buffer(plan.joint / 2.0 + 1e-6, join_style="mitre")
                for tile in before.tiles
            ]
        )
        allowed += whole.area - cover.intersection(whole).area + 0.05
    bare = wanted.difference(grown)
    # A tip thinner than half a coil is no bigger than a coil's square.
    coil = plan.job.coil_mm
    unsaid = sum(
        part.area
        for part in getattr(bare, "geoms", [bare])
        if not part.is_empty
        and not (part.buffer(-coil / 4.0).is_empty and part.area <= coil * coil)
    )
    assert unsaid <= allowed + 1e-3, (unsaid, allowed)


def stands(plan: rt.WallPlan, tile: rt.Tile, hollow: bool) -> None:
    """A piece stands on the edge it was given with no layer's turn crossing a
    hollow tile, or at its own angle: no layer's end steps in further than a
    coil may sit from the clay below, which Mesh Mode's last check warns of."""

    from clayline import tile_sag

    if tile.angle is not None:
        return
    shape = shapely.Polygon(tile.outline)
    standing = wo.standing(wo._clean(shape, WIDE), tile.edge, plan.job, wo._bed(plan.job))
    assert standing is not None, tile.name
    assert not (hollow and standing.crossing), tile.name
    if hollow:
        assert standing.inward <= tile_sag.sag_limit(plan.job.coil_mm, None) + 1e-9, tile.name


# ------------------------------------------------------------ an opening


@pytest.mark.parametrize("make", [box, oval])
def test_an_opening_inside_one_tile_leaves_four_pieces_that_each_stand(make: Any) -> None:
    plan = wall(make(*MIDDLE))
    is_the_wall_less_its_openings(plan)
    plain = wall()
    pieces = [tile for tile in plan.tiles if tile.name.startswith("r02c03")]
    # Four pieces, none crossing the hollow, named as an outline names them.
    assert [tile.name for tile in pieces] == ["r02c03", "r02c03-2", "r02c03-3", "r02c03-4"]
    for tile in pieces:
        assert tile.part and tile.cut_from is not None
        stands(plan, tile, hollow=True)
    # Their clay is the tile less the opening.
    whole = shapely.box(LEFT, BOTTOM, LEFT + TILE_W, BOTTOM + TILE_H)
    hole = shapely.Polygon(wop.opening_points(make(*MIDDLE), plan.grow))
    area = sum(shapely.Polygon(tile.outline).area for tile in pieces)
    assert area == pytest.approx(whole.difference(hole).area, rel=1e-6)
    # Every other tile is kept exactly as it was, its column counted again in
    # its row, as the page picks a tile by its place there.
    kept = [
        dataclasses.replace(tile, column=0)
        for tile in plan.tiles
        if not tile.name.startswith("r02c03")
    ]
    assert kept == [
        dataclasses.replace(tile, column=0)
        for tile in rt.wall_tiles(plain)
        if tile.name != "r02c03"
    ]
    assert plan.warnings == ()


def test_a_tile_with_no_hollow_takes_the_fewest_pieces_that_print_clean() -> None:
    """Two coils deep, Ribs or Solid, nothing crosses a hollow; the pinwheel's
    two L pieces stand only with a layer's turn crossing the tile, which Mesh
    Mode's own last check warns of where they narrow (measured 2026-12-09), so
    the four pieces that print clean are taken."""

    plan = wall(box(*MIDDLE), interior="solid")
    is_the_wall_less_its_openings(plan)
    pieces = [tile for tile in plan.tiles if tile.name.startswith("r02c03")]
    assert len(pieces) == 4
    for tile in pieces:
        stands(plan, tile, hollow=True)


def test_openings_across_tiles_at_the_edge_and_overlapping_cut_the_wall_exactly() -> None:
    across = wall(box(150.0, 120.0, 220.0, 150.0))
    is_the_wall_less_its_openings(across)
    assert sum(1 for tile in across.tiles if tile.part) >= 6
    # One reaching past the right edge makes a notch there.
    notch = wall(box(560.0, 150.0, 80.0, 60.0))
    is_the_wall_less_its_openings(notch)
    assert notch.warnings == ()
    # Two that overlap join into one; the crumb of clay the round one leaves
    # in a tile's corner is too small to print and is said to be left out.
    both = wall(box(220.0, 120.0, 60.0, 60.0), oval(250.0, 150.0, 70.0, 50.0))
    is_the_wall_less_its_openings(both)
    assert [numbers for _ring, numbers in both.holes] == [(1, 2)]
    assert any("too small to print" in line for line in both.warnings)
    # A turned polygon is cut through its own corners.
    turned = wall(
        {"kind": "polygon", "left": 230.0, "bottom": 130.0, "width": 50.0, "height": 50.0}
        | {"sides": 6, "turn": 20.0}
    )
    is_the_wall_less_its_openings(turned)
    for tile in turned.tiles:
        stands(turned, tile, hollow=True)


def test_a_strip_beside_a_joint_joins_the_tile_across_it_with_words() -> None:
    near = wall(box(LEFT + 2.0, 130.0, 40.0, 40.0))
    is_the_wall_less_its_openings(near)
    assert near.warnings == ("The strip beside opening 1 joins tile r02c02.",)
    assert near.opening_joined == (("r02c03", "r02c02"),)
    # A round one there too: the tile that takes the strip prints all the
    # clay it is given, or says how much of a tip by the opening it leaves.
    for shift in (1.0, 2.0, 3.0):
        rounded = wall(oval(LEFT + shift, 130.0, 40.0, 40.0))
        is_the_wall_less_its_openings(rounded)
        assert any(" joins tile r02c02." in line for line in rounded.warnings), rounded.warnings
    # Fifteen millimetres in, the piece beside it stands on its own.
    far = wall(box(LEFT + 15.0, 130.0, 40.0, 40.0))
    is_the_wall_less_its_openings(far)
    assert far.warnings == () and far.opening_joined == ()
    pieces = [tile.name for tile in far.tiles if tile.name.startswith("r02c03")]
    assert len(pieces) == 4


def test_the_strip_words_say_how_far_to_move_an_opening_nothing_can_take() -> None:
    """A strip between an opening and the wall's own edge has no tile across
    the edge to join: the wall stops and says how far to move the opening."""

    plan = wall(box(2.0, 20.0, 60.0, 360.0))
    assert not plan.ok
    said = plan.problems[0]
    assert said.startswith("Opening 1 leaves a strip too thin to print between it and the edge:")
    assert said.endswith("mm in, or out to the edge to make a notch.")
    facts = rt.wall_facts(plan)
    assert facts["openings"]["listed"][0]["says"].startswith("This opening leaves a strip")
    # Moved that far in, it prints.
    move = int(said.split("move it ")[1].split(" mm")[0])
    assert wall(box(2.0 + move, 20.0, 60.0, 360.0)).ok
    # Out to the edge it makes a notch.
    assert wall(box(-10.0, 20.0, 72.0, 360.0)).ok


def test_a_sliver_says_how_far_the_openings_edge_moves_out() -> None:
    """The words for a sliver not printed say how much bigger the opening is
    there: the clay the pieces leave bare by the opening reaches that many
    millimetres from it (and half the joint beside the sliver, bare with
    it, no more), never fewer (found 2026-12-09: a round said 14.5 mm, the length
    of the thin wedge where its curve meets a joint, though its edge moved
    out 5.4 mm at most)."""

    import re

    for job in ({"design": "ledge"}, {"design": "flat"}):
        plan = wall(oval(150.0, 120.0, 150.0, 120.0), **job)
        assert plan.ok, plan.problems
        (line,) = [line for line in plan.warnings if "too narrow for a coil" in line]
        most = float(re.search(r"up to ([\d.]+) mm bigger there", line).group(1))
        hole = shapely.union_all([shapely.Polygon(ring) for ring, _numbers in plan.holes])
        cover = shapely.union_all(
            [
                shapely.Polygon(tile.outline).buffer(plan.joint / 2.0 + 1e-6, join_style="mitre")
                for tile in plan.tiles
            ]
        )
        bare = opened_wall(plan).difference(cover)
        far = [
            hole.distance(shapely.Point(point)) / plan.grow
            for part in getattr(bare, "geoms", [bare])
            if not part.is_empty and part.area > 0.5 and part.distance(hole) < 1e-3
            for point in part.exterior.coords
        ]
        assert most - 0.05 <= max(far) <= most + plan.joint / 2.0 / plan.grow + 0.05


def test_a_crumb_cut_off_away_from_the_opening_says_the_wall_is_bare_there() -> None:
    """A crumb too small to print that doesn't reach the opening, two
    hexagons' bottom points cut off a few millimetres below a round opening,
    leaves the wall bare there: the opening is not said to be bigger (found
    2026-12-09: it was)."""

    plan = wall(oval(292.25, 65.5, 115.92, 110.94, turn=88.29), shape="hexagon")
    is_the_wall_less_its_openings(plan)
    crumbs = [line for line in plan.warnings if "too small to print" in line]
    assert crumbs == [
        "A piece of tiles r02c04 and r02c05 near the opening is too small to print, even "
        "joined to a tile beside it, so each is left out and the wall is bare there."
    ]
    hole = shapely.union_all([shapely.Polygon(ring) for ring, _numbers in plan.holes])
    cover = shapely.union_all(
        [
            shapely.Polygon(tile.outline).buffer(plan.joint / 2.0 + 1e-6, join_style="mitre")
            for tile in plan.tiles
        ]
    )
    bare = opened_wall(plan).difference(cover)
    apart = [
        part
        for part in getattr(bare, "geoms", [bare])
        if part.area > plan.job.coil_mm**2 and part.distance(hole) > plan.job.coil_mm
    ]
    assert len(apart) == 2


def test_a_tip_lost_away_from_the_openings_is_said() -> None:
    """A line through an opening's corner can cut a tile into a narrow piece
    whose pointed end is too narrow for a coil, away from the opening: said,
    by how far the bare clay reaches from the printed piece, and only where
    such clay is bare (found 2026-12-09: a box 6 mm from a hexagon wall's
    left edge left 16.6 mm² bare at the wall's edge, unsaid)."""

    import re

    plan = wall(box(6.0, 150.0, 50.0, 50.0), shape="hexagon")
    is_the_wall_less_its_openings(plan)
    (line,) = [line for line in plan.warnings if line.startswith(("A tip", "Tips"))]
    assert re.fullmatch(
        r"A tip of tile r\d+c\d+(-\d+)? is too narrow for a coil and is not printed, so the "
        r"wall is bare there for up to [\d.]+ mm\.",
        line,
    )
    most = float(re.search(r"up to ([\d.]+) mm", line).group(1))
    hole = shapely.union_all([shapely.Polygon(ring) for ring, _numbers in plan.holes])
    cover = shapely.union_all(
        [
            shapely.Polygon(tile.outline).buffer(plan.joint / 2.0 + 1e-6, join_style="mitre")
            for tile in plan.tiles
        ]
    )
    coil = plan.job.coil_mm
    bare = [
        part
        for part in getattr(
            opened_wall(plan).difference(cover), "geoms", [opened_wall(plan).difference(cover)]
        )
        if not part.is_empty
        and part.distance(hole) > 1e-3
        and not (part.buffer(-coil / 4.0).is_empty and part.area <= coil * coil)
    ]
    assert bare, "the words speak of clay that is printed"
    # The bare clay reaches no further than said from the clay printed beside it.
    assert all(
        cover.distance(shapely.Point(point)) / plan.grow <= most + plan.joint / plan.grow
        for part in bare
        for point in part.exterior.coords
    )
    # The same opening on rectangles leaves no such tip, and says none.
    flat = wall(box(6.0, 150.0, 50.0, 50.0))
    assert not any(line.startswith(("A tip", "Tips")) for line in flat.warnings)


def test_a_round_opening_by_the_walls_edge_says_which_way_to_move_it() -> None:
    """A round opening a few millimetres from the wall's own edge leaves a
    curved strip there that no tile across the edge can take: the words say
    to move it further in, or out to the edge to make a notch, and both plan
    (found 2026-12-09: it was told only to move)."""

    # Inside r01c03 by the bottom edge, and inside r02c01 by the left edge:
    # 3 mm from it, 18 mm from it, and 10 mm over it.
    for place in ((230.0, "bottom"), (125.0, "left")):
        at = {
            gap: (place[0], gap) if place[1] == "bottom" else (gap, place[0])
            for gap in (3, -10, 18)
        }
        near, notch, further = (oval(*at[gap], 40.0, 40.0) for gap in (3, -10, 18))
        plan = wall(near)
        assert plan.problems == (
            "Opening 1 leaves a strip too thin to print between it and the edge: move it "
            "further in, or out to the edge to make a notch.",
        )
        assert rt.wall_facts(plan)["openings"]["listed"][0]["says"].startswith(
            "This opening leaves a strip too thin"
        )
        assert wall(further).ok and wall(notch).ok


def test_a_strip_away_from_the_walls_edge_never_says_to_move_it_so_far() -> None:
    """Where a strip by a joint can't join the tile beside it, moving the
    opening in by so much is not known to help (measured 2026-12-09: on a
    wall that changes size smoothly, none of these planned moved up to 20 mm
    any way), so whatever the wall says names no distance and no notch."""

    smooth = {"tile_sizes": "smooth", "grow_point": (0.3, 0.5, 0.3)}
    # At 340, 202 joining a strip to the tile beside it once stopped the wall
    # with an error (found 2026-12-09): it plans or says why.
    for left, bottom in ((340.0, 200.0), (340.0, 202.0), (100.0, 40.0), (420.0, 260.0)):
        plan = wall(box(left, bottom, 60.0, 60.0), **smooth)
        for said in plan.problems:
            assert "between it and the edge" not in said, (left, bottom, said)
            assert said.endswith(
                ("Move the opening.", "Move the opening, or choose In steps under Tile sizes.")
            ), (left, bottom, said)


def test_an_opening_that_leaves_no_wall_or_misses_it_says_so_in_place() -> None:
    none = wall(box(-10.0, -10.0, WIDE + 20.0, TALL + 20.0))
    assert none.problems == ("This opening leaves no wall. Make it smaller.",)
    past = wall(box(WIDE + 50.0, 100.0, 40.0, 40.0))
    assert past.ok
    assert past.warnings == (
        "Opening 1 is past the wall's right edge now. Move it, or widen the wall.",
    )
    assert rt.wall_facts(past)["openings"]["listed"][0]["says"] == past.warnings[0]
    # Past the right edge only once the wall is narrowed: retyped, it comes back.
    narrower = wall(box(500.0, 100.0, 40.0, 40.0), wall_width_mm=450.0)
    assert narrower.warnings[0].startswith("Opening 1 is past the wall's right edge now.")


def test_an_opening_past_the_walls_edge_leaves_the_wall_as_with_none() -> None:
    """An opening wholly past the wall's edge cuts nothing: the wall is as deep,
    hung and said as with none, and only the words beside the opening say
    where it is (found 2026-12-09: the rails were said to stop short of it,
    and a flat wall stood a coil deeper)."""

    for design in ("flat", "cleat"):
        plain = wall(design=design)
        past = wall(box(WIDE + 50.0, 100.0, 40.0, 40.0), design=design)
        assert past.ok and past.warnings == (
            "Opening 1 is past the wall's right edge now. Move it, or widen the wall.",
        )
        facts = rt.wall_facts(past)
        assert facts.pop("openings")["listed"][0]["says"] == past.warnings[0]
        facts["warnings"] = rt.wall_facts(plain)["warnings"]
        assert facts == rt.wall_facts(plain), design
        assert past.body == plain.body and past.holes == ()
        sheet = rt.tile_sheet_html(past, {"eased_share": 0.0, "eased": 0.0}, b"")
        assert "stops short" not in sheet


# Hexagons in steps and hexagons that change size smoothly, cut to an oval as
# they are laid (sizes inside outlines), hung on cleats.
CUT_AS_LAID = {
    "steps": {"tile_sizes": "steps"},
    "smoothly": {"tile_sizes": "smooth"},
}


@pytest.mark.parametrize("sizes", CUT_AS_LAID.values(), ids=CUT_AS_LAID.keys())
def test_tiles_cut_to_an_oval_as_laid_are_cut_again_only_by_an_opening_inside_it(
    sizes: dict[str, Any],
) -> None:
    """Tiles cut to their outline as they are laid: an opening in the wall's
    corner, outside the oval, leaves every tile and every line as with none
    but the words beside it; one inside the oval cuts the tiles round it, and
    the sheet names each piece it cut at the openings only."""

    asked = {
        "design": "cleat",
        "shape": "hexagon",
        "stand_on": "left",
        "outline": "oval",
        "grow_point": (0.4, 0.55, 0.3),
        **sizes,
    }
    plain = wall(**asked)
    assert plain.ok, plain.problems

    outside = wall(box(5.0, 5.0, 20.0, 20.0), **asked)
    assert outside.ok and outside.holes == ()
    kept = [(tile.name, tile.edge, tile.angle, tile.outline) for tile in plain.tiles]
    assert [(tile.name, tile.edge, tile.angle, tile.outline) for tile in outside.tiles] == kept
    words = "Opening 1 lies outside the outline, so it cuts nothing. Move it onto the wall."
    assert [line for line in outside.warnings if line != words] == list(plain.warnings)
    assert words in outside.warnings

    inside = wall(box(300.0, 180.0, 40.0, 40.0), **asked)
    assert inside.ok, inside.problems
    assert len(inside.holes) == 1
    hole = shapely.box(300.0, 180.0, 340.0, 220.0)
    assert all(
        shapely.Polygon(tile.outline).intersection(hole).area < 1e-6 for tile in inside.tiles
    )
    names = [tile.name for tile in inside.tiles]
    assert len(names) == len(set(names))
    pieces = wop.at_openings(inside)
    assert pieces
    sheet = rt.tile_sheet_html(inside, {"eased_share": 0.0, "eased": 0.0}, b"")
    for line in sheet.split("<li>")[1:]:
        if "cut to fit" in line or "at the outline" in line:
            assert not any(f"<b>{name}</b>" in line for name in pieces), line


def test_an_outline_walls_facts_keep_their_order() -> None:
    """With no opening, a wall cut by an outline says its facts in the order it
    did before openings, so its answer is byte for byte as it was."""

    keys = list(rt.wall_facts(wall(outline="oval")))
    at = [keys.index(key) for key in ("outline", "parts", "left_out", "joined")]
    assert at == sorted(at) and at[-1] - at[0] == 3


def test_a_place_inside_an_opening_says_so() -> None:
    places = (
        {"kind": "point", "x": 0.42, "y": 0.37, "reach": 0.2},
        {"kind": "point", "x": 0.85, "y": 0.5, "reach": 0.2},
    )
    plan = wall(
        box(*MIDDLE),
        tile_sizes="steps",
        grow_fields=places,
    )
    facts = rt.wall_facts(plan)
    assert facts["places"][0]["says"] == "This place is inside an opening."
    assert facts["places"][1]["says"] != "This place is inside an opening."


# ---------------------------------------------------- every kind of wall


@pytest.mark.parametrize(
    "outline",
    [
        {"outline": "rectangle"},
        {"outline": "oval"},
        {"outline": "relief"},
        {"outline": "drawn", "outline_points": ((50, 30), (560, 60), (500, 370), (80, 340))},
    ],
    ids=["rectangle", "oval", "relief", "drawn"],
)
def test_openings_cut_every_outline_and_never_change_its_kind(
    outline: dict[str, Any], tmp_path: Path
) -> None:
    relief = rt.blank_relief(TALL / WIDE)
    if outline["outline"] == "relief":
        from test_tessellations_outlines import oval_relief_obj

        path = tmp_path / "oval.obj"
        path.write_bytes(oval_relief_obj())
        relief = rt.relief_from_mesh(path)
    asked = {"wall_width_mm": WIDE, "columns": 6, "rows": 4, "design": "flat", **outline}
    before = rt.plan_wall(relief, rt.TileJob(**asked))
    hole = oval(250.0, 0.4 * before.wall_h, 80.0, 60.0)
    plan = rt.plan_wall(relief, rt.TileJob(**asked, openings=(hole,)))
    assert plan.job.outline == outline["outline"]
    if before.outline is None:
        assert plan.outline is None
    else:
        assert (plan.outline == before.outline).all()
    is_the_wall_less_its_openings(plan, before=before)
    assert rt.wall_facts(plan).get("outline") == rt.wall_facts(before).get("outline")


@pytest.mark.parametrize(
    "kind",
    [
        {"shape": "hexagon"},
        {"shape": "brick"},
        {"tile_sizes": "steps", "grow_point": (0.2, 0.5, 0.3)},
    ],
    ids=["hexagons", "bricks", "in steps"],
)
@pytest.mark.parametrize("opening", ["box", "oval", "polygon"])
def test_openings_cut_tiles_of_other_shapes_and_sizes(kind: dict[str, Any], opening: str) -> None:
    made = {
        "box": box(400.0, 150.0, 60.0, 60.0),
        "oval": oval(400.0, 150.0, 60.0, 50.0),
        "polygon": {"kind": "polygon", "left": 400.0, "bottom": 150.0, "width": 60.0}
        | {"height": 60.0, "sides": 6},
    }[opening]
    plan = wall(made, **kind)
    is_the_wall_less_its_openings(plan, before=wall(**kind))
    for tile in plan.tiles:
        if tile.part and tile.cut_from is not None:
            stands(plan, tile, hollow=True)


def test_a_sliver_whose_only_edge_narrows_to_a_thin_tip_stands_with_it_cut_back() -> None:
    """A sliver above or below a box opening on hexagons stands only on the
    edge along the opening, narrowing to a tip at the hexagon's corner that
    no coil could lay: no neighbour takes it whole, so it stands alone with a
    tip thinner than half a coil cut back, as a piece cut to fit where tile
    sizes meet does (measured 2026-12-09: 20 of 27 refused places on a 600 x
    400 mm wall of hexagons came back so)."""

    plain = wall(shape="hexagon")
    for left, bottom in ((20.0, 30.0), (100.0, 210.0), (180.0, 310.0)):
        plan = wall(box(left, bottom, 60.0, 60.0), shape="hexagon")
        assert plan.ok, plan.problems
        # Any clay by the opening too narrow to print is said, with how much.
        for line in plan.warnings:
            assert "too narrow for a coil and is not printed" in line, line
        for tile in plan.tiles:
            if tile.cut_from is not None:
                stands(plan, tile, hollow=True)
        # Whatever else the pieces leave bare, past half a joint round each,
        # is a tip thinner than half a coil, or lies on the wall's own edge as
        # on the same wall without the opening.
        is_the_wall_less_its_openings(plan, before=plain)


def test_an_opening_keeps_its_fired_place_and_size_when_the_wall_is_retyped() -> None:
    first = wall(box(230.0, 130.0, 40.0, 40.0), shrinkage_percent=10.0)
    wider = wall(box(230.0, 130.0, 40.0, 40.0), shrinkage_percent=10.0, wall_width_mm=750.0)
    for plan in (first, wider):
        ring, _numbers = plan.holes[0]
        fired = shapely.Polygon(ring / plan.grow)
        assert fired.symmetric_difference(shapely.box(230.0, 130.0, 270.0, 170.0)).area < 1e-6
    listed = [rt.wall_facts(plan)["openings"]["listed"] for plan in (first, wider)]
    assert listed[0] == listed[1]
    assert listed[0][0]["width_fired"] == pytest.approx(40.0)


# ------------------------------------------------------------- the rails


def test_rails_stop_short_at_an_opening_and_run_on_behind_a_gap() -> None:
    plan = wall(box(150.0, 50.0, 200.0, 60.0), gaps=((0.92, 0.37),), design="cleat")
    assert plan.ok, plan.problems
    facts = rt.wall_facts(plan)
    runs = facts["rail"]["runs_fired"]
    top = facts["rail"]["top_edges_fired"][0]
    assert 50.0 < top < 110.0
    # The bottom row's rail breaks at the opening ...
    assert len(runs[0]) == 2
    (first_left, first_long), (second_left, _second_long) = runs[0]
    assert first_left + first_long <= 150.0 + 1e-6 and second_left >= 350.0 - 1e-6
    # ... and the second row's runs on behind the tile left out.
    left_out = plan.gap_tiles[0]
    assert left_out.name == "r02c06"
    end = runs[1][-1][0] + runs[1][-1][1]
    assert end == pytest.approx(plan.fired(left_out.box[0] + left_out.box[2]))
    sheet = rt.tile_sheet_html(plan, {"eased_share": 0.0, "eased": 0.0}, b"")
    assert "The rail shows through the gap at r02c06: cut it there if the gap stays empty." in sheet
    assert "Each row&#x27;s rail stops short of the openings." in sheet or (
        "Each row's rail stops short of the openings." in sheet
    )


def test_pieces_too_short_for_the_groove_are_at_the_openings_never_at_the_outline() -> None:
    """On a wall with an outline and openings, the part tiles too short for
    the groove are named where each was cut: an opening's pieces "at the
    openings", the outline's "at the outline" (found 2026-12-09: on an oval
    wall every one was said to be at the outline)."""

    hole = box(250.0, 150.0, 60.0, 60.0)
    for shape in ("rectangle", "brick"):
        opened = wall(hole, shape=shape, rows=3, design="cleat")
        oval_wall = wall(shape=shape, rows=3, design="cleat", outline="oval")
        both = wall(hole, shape=shape, rows=3, design="cleat", outline="oval")
        assert opened.ok and oval_wall.ok and both.ok
        cut = wop.at_openings(both)
        short = [line for line in both.warnings if "too short for a cleat" in line]
        assert len(short) == 1, both.warnings
        words = short[0]
        assert words.startswith("The part tiles at the outline (")
        outline_part, openings_part = words.split(") and at the openings (")
        assert not any(name in outline_part for name in cut), words
        alone = next(line for line in opened.warnings if "too short for a cleat" in line)
        assert alone.startswith("The part tiles ") and " at the openings are too short" in alone
        named = alone.split("The part tiles ")[1].split(" at the openings")[0]
        assert openings_part.split(")")[0] == named
        # The outline's own pieces are named as on the same wall without it.
        before = next(line for line in oval_wall.warnings if "too short for a cleat" in line)
        assert outline_part.split("(")[1] == before.split("The part tiles ")[1].split(" at")[0]


def test_short_pieces_at_a_rectangle_walls_edges_and_its_openings_are_named_apart() -> None:
    """On a rectangle wall whose own part tiles at its edges are too short for
    the groove, the pieces an opening cut are named apart from them, in one
    sentence, with the rows that need no rail said once, last."""

    hole = box(250.0, 150.0, 60.0, 60.0)
    seen = 0
    for tall in (300.0, 330.0, 360.0):
        relief = rt.blank_relief(tall / WIDE)
        asked = {"wall_width_mm": WIDE, "columns": 6, "rows": 5, "design": "ledge"}
        asked |= {"shape": "fish_scale"}
        plain = rt.plan_wall(relief, rt.TileJob(**asked))
        opened = rt.plan_wall(relief, rt.TileJob(**asked, openings=(hole,)))
        before = [line for line in plain.warnings if "too short for a ledge" in line]
        short = [line for line in opened.warnings if "too short for a ledge" in line]
        if not (plain.ok and opened.ok and before and len(short) == 1):
            continue
        words = short[0]
        if not words.startswith("The part tiles at the wall's edges ("):
            continue
        seen += 1
        edges, openings = words.split(") and at the openings (")
        assert edges.split("(")[1] == before[0].split("The part tiles ")[1].split(" at")[0]
        cut = wop.at_openings(opened)
        named = openings.split(")")[0].replace(" and ", ", ").split(", ")
        assert named and all(name in cut for name in named if "more" not in name), words
        rails = before[0].split("adhesive.")[1]
        assert words.endswith("adhesive." + rails) and words.count("rail") == rails.count("rail")
    assert seen >= 1


def test_hexagons_keep_whole_rails_and_the_sheet_says_they_show_through() -> None:
    plan = wall(box(250.0, 150.0, 60.0, 60.0), shape="hexagon", design="cleat", rows=3)
    assert plan.ok, plan.problems
    facts = rt.wall_facts(plan)
    assert "runs_fired" not in facts.get("rail", {})
    assert "rail" in facts and "pieces" not in facts["rail"], facts.get("rail")
    sheet = rt.tile_sheet_html(plan, {"eased_share": 0.0, "eased": 0.0}, b"")
    assert "shows through the openings" in sheet


# --------------------------------------------------------- tiles left out


def test_a_tile_left_out_leaves_every_count_and_keeps_its_name() -> None:
    plain = wall()
    point = wop.gap_point(rt.wall_tiles(plain)[8], plain.wall_w, plain.wall_h)
    plan = wall(gaps=(point,))
    assert plan.ok
    assert [tile.name for tile in plan.gap_tiles] == ["r02c03"]
    names = [tile.name for tile in plan.tiles]
    assert "r02c03" not in names and len(names) == 23
    # No tile is named again; each row's columns are counted from the left.
    assert names == [tile.name for tile in rt.wall_tiles(plain) if tile.name != "r02c03"]
    assert [tile.column for tile in plan.tiles if tile.row == 1] == [0, 1, 2, 3, 4]
    facts = rt.wall_facts(plan)
    assert facts["tiles"] == 23
    assert facts["gaps"] == {"left_out": ["r02c03"], "gone": []}
    # Retyped wider, the same point leaves the same tile out.
    wider = wall(gaps=(point,), wall_width_mm=720.0)
    assert [tile.name for tile in wider.gap_tiles] == ["r02c03"]
    # The sheet lists it, and the map draws it dashed.
    sheet = rt.tile_sheet_html(plan, {"eased_share": 0.0, "eased": 0.0}, b"")
    assert "<h2>Tiles left out</h2>" in sheet and 'class="gap"' in sheet
    assert ": 23 wall tiles</h1>" in sheet


def test_a_tile_left_out_whose_place_an_opening_covers_is_gone() -> None:
    plain = wall()
    point = wop.gap_point(rt.wall_tiles(plain)[8], plain.wall_w, plain.wall_h)
    plan = wall(box(LEFT - 10.0, BOTTOM - 10.0, TILE_W + 20.0, TILE_H + 20.0), gaps=(point,))
    assert plan.gap_tiles == () and plan.gaps_gone == (0,)
    gaps = rt.wall_facts(plan)["gaps"]
    assert gaps["says"] == "A tile you left out is gone: the opening covers its place now."
    # A corner tile left out on the rectangle is gone with the oval, and the
    # words say the outline left it off, not an opening.
    corner = wop.gap_point(rt.wall_tiles(plain)[0], plain.wall_w, plain.wall_h)
    oval_wall = wall(gaps=(corner,), outline="oval")
    assert oval_wall.gaps_gone == (0,)
    assert rt.wall_facts(oval_wall)["gaps"]["says"] == (
        "A tile you left out is gone: the outline leaves its place off the wall now."
    )


def test_two_tiles_left_out_side_by_side_are_one_on_half_the_columns() -> None:
    """Two tiles left out side by side fall in one tile once the wall has half
    as many columns: that tile is left out holding both points, nothing is
    said to be gone, and both come back with as many columns again (found
    2026-12-09: the second point was dropped, said to be off the wall by the
    outline, on a rectangle)."""

    plain = wall()
    tiles = {tile.name: tile for tile in rt.wall_tiles(plain)}
    points = tuple(
        wop.gap_point(tiles[name], plain.wall_w, plain.wall_h) for name in ("r02c03", "r02c04")
    )
    halved = wall(gaps=points, columns=3)
    assert [tile.name for tile in halved.gap_tiles] == ["r02c02"]
    assert halved.gaps_gone == () and halved.gap_held == ((0, 1),)
    assert "says" not in rt.wall_facts(halved)["gaps"]
    again = wall(gaps=points)
    assert [tile.name for tile in again.gap_tiles] == ["r02c03", "r02c04"]
    assert again.gap_held == ((0,), (1,))


def test_a_tile_left_out_keeps_its_place_when_the_wall_is_retyped() -> None:
    plain = wall()
    point = wop.gap_point(rt.wall_tiles(plain)[8], plain.wall_w, plain.wall_h)
    name = rt.wall_tiles(plain)[8].name
    for width in (600.0, 720.0, 480.0):
        plan = wall(gaps=(point,), wall_width_mm=width)
        assert [tile.name for tile in plan.gap_tiles] == [name], width


def test_the_3d_surface_is_empty_in_an_opening_and_a_tile_left_out() -> None:
    plain = wall()
    # The opening in the middle of r02c03, and r03c05 left out.
    left_out = rt.wall_tiles(plain)[16]
    point = wop.gap_point(left_out, plain.wall_w, plain.wall_h)
    plan = wall(box(*MIDDLE), gaps=(point,))
    assert [tile.name for tile in plan.gap_tiles] == [left_out.name] == ["r03c05"]
    surface = rt.wall_surface(plan, max_cells=20_000)
    joint = surface["joint"]
    step_u, step_v = surface["step"]

    def empty(u: float, v: float) -> bool:
        return bool(joint[int(v / step_v), int(u / step_u)])

    across, up = MIDDLE[0] + MIDDLE[2] / 2.0, MIDDLE[1] + MIDDLE[3] / 2.0
    assert empty(across * plan.grow, up * plan.grow)
    assert empty(point[0] * plan.wall_w, point[1] * plan.wall_h)
    # A tile kept is clay there.
    kept = shapely.Polygon(rt.wall_tiles(plan)[0].outline).representative_point()
    assert not empty(kept.x, kept.y)
    from clayline.webui.tessellations_work import _tiles_fired

    assert left_out.name not in [tile["name"] for tile in _tiles_fired(plan)]


def test_a_save_leaves_out_the_tiles_left_out(tmp_path: Path) -> None:
    import time

    from test_wall_clay import asked_with, print_of, wall_payload

    from clayline.webui import tessellations_work as tw

    studio = tw.Tessellations()
    asked = asked_with(None)
    job = {"wall_width_mm": 300, "columns": 3, "rows": 2, "design": "flat", "gaps": [[0.5, 0.25]]}
    payload = wall_payload(job, None, height=200.0)
    planned = studio.plan({**payload, "print": print_of(asked)})
    assert planned["ok"] is True and planned["facts"]["tiles"] == 5
    assert [tile["name"] for tile in planned["gaps"]] == ["r01c02"]
    assert planned["names"][0] == ["r01c01", "r01c03"]
    folder = tmp_path / "gaps"
    status = studio.start_export({**payload, "folder": str(folder), "file_type": "obj"})
    while True:
        now = studio.export_status(status["export_id"])
        if now["state"] != "running":
            break
        time.sleep(0.2)
    assert now["state"] == "finished", now
    files = sorted(path.name for path in Path(now["folder"]).glob("*.obj"))
    assert len(files) == 5 and not any("r01c02" in name for name in files)


@pytest.mark.parametrize("cause", ["a tile left out", "an opening"])
def test_tiles_left_out_and_openings_leave_the_clay_figures(cause: str, tmp_path: Path) -> None:
    """The clay and printing time count only the tiles that print: a tile left
    out leaves the total, the heaviest tile and the sheet's list of tiles; an
    opening's pieces are each counted by their own name, and every tile it
    doesn't touch takes the clay it took on the whole wall.  (Four hollow
    pieces round an opening can take more clay than the tile they came from:
    each has its own sides, so no total is asked to fall.)"""

    from test_tessellations_tile_clay import counted, each_tile, rows_of

    small = {"wall_width_mm": 240.0, "columns": 3, "rows": 2, "design": "flat"}
    relief = rt.blank_relief(0.5)
    plain = rt.plan_wall(relief, rt.TileJob(**small))
    middle = rt.wall_tiles(plain)[1]
    if cause == "a tile left out":
        more: dict[str, Any] = {"gaps": (wop.gap_point(middle, plain.wall_w, plain.wall_h),)}
    else:
        left, bottom, width, height = middle.box
        side = 0.4 * min(width, height)
        hole = box(
            plain.fired(left + (width - side) / 2.0),
            plain.fired(bottom + (height - side) / 2.0),
            plain.fired(side),
            plain.fired(side),
        )
        more = {"openings": (hole,)}
    # A wall with openings starts two coils deeper, so the narrow tips of its
    # pieces have room: both walls are counted at that depth.
    depth = rt.wall_facts(rt.plan_wall(relief, rt.TileJob(**small, **more)))["tile_depth_fired"][0]
    plain = rt.plan_wall(relief, rt.TileJob(**small, body_depth_mm=depth))
    plan = rt.plan_wall(relief, rt.TileJob(**small, **more, body_depth_mm=depth))
    assert plain.ok and plan.ok, plan.problems
    names = [tile.name for tile in rt.wall_tiles(plan)]
    whole = counted(plain).totals()
    counter = counted(plan)
    totals = counter.totals()
    assert whole is not None and totals is not None
    assert list(totals["per_tile"]) == names
    assert totals["tiles"] == len(names)
    assert totals["volume_mm3"] == pytest.approx(
        sum(figures["volume_mm3"] for figures in totals["per_tile"].values())
    )
    pieces = [name for name in names if name.startswith(middle.name)]
    if cause == "a tile left out":
        assert pieces == [] and len(names) == 5
        assert totals["heaviest"]["name"] != middle.name
        assert totals["volume_mm3"] < whole["volume_mm3"]
    else:
        assert len(pieces) == 4
        assert all(totals["per_tile"][name]["volume_mm3"] > 0.0 for name in pieces)
    # Every tile that prints whole takes the clay it took on the whole wall.
    for name, figures in totals["per_tile"].items():
        if name not in pieces:
            assert figures["volume_mm3"] == pytest.approx(
                whole["per_tile"][name]["volume_mm3"], rel=1e-6
            ), name
    # The sheet's list of tiles is the tiles that print, in folder order.
    written = rt.export_tiles(plan, tmp_path, counter=counter)
    sheet = (tmp_path / written["sheet"]).read_text(encoding="utf-8")
    assert [row[0] for row in rows_of(each_tile(sheet))] == names
    clay = sheet.split("<h2>Clay and printing time</h2>", 1)[1]
    assert f"about {rt._weight(totals['wet_weight_g'])}" in clay
    assert f"<th>The heaviest tile</th><td>{totals['heaviest']['name']}: " in clay


# --------------------------------------------------------- real saves


@pytest.fixture(scope="module")
def saved_walls(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    from test_wall_clay import asked_with, print_of, saved, wall_payload

    from clayline.webui import tessellations_work as tw
    from clayline.webui.app import wall_tile_print_file

    asked = asked_with(None)
    studio = tw.Tessellations(print_file=wall_tile_print_file)
    # 300 by 200, three across and two up: the middle bottom tile from 101 to
    # 199 across and 0 to 98.5 up.
    walls = {
        "box": {"openings": [box(130.0, 29.0, 40.0, 40.0)]},
        "round": {"openings": [oval(130.0, 29.0, 40.0, 40.0)]},
        # A round one 2 mm inside the middle tile's left side: the strip
        # beside it joins the tile across the joint whole.
        "round by a joint": {"openings": [oval(103.0, 29.0, 40.0, 40.0)]},
        "hung across tiles": {"design": "cleat", "openings": [box(60.0, 50.0, 120.0, 80.0)]},
        # A turned polygon on hexagons, an oval across tiles in steps, and a
        # notch at the right edge of tiles that change size smoothly.
        "polygon on hexagons": {
            "shape": "hexagon",
            "openings": [
                {"kind": "polygon", "left": 120.0, "bottom": 70.0, "width": 50.0}
                | {"height": 50.0, "sides": 6, "turn": 20.0}
            ],
        },
        # A box on hexagons whose slivers above and below it stand only with
        # a tip thinner than half a coil cut back at the hexagon's corner.
        "box on hexagons": {"shape": "hexagon", "openings": [box(130.0, 60.0, 40.0, 40.0)]},
        "in steps": {
            "tile_sizes": "steps",
            "sizes": 2,
            "grow_point": [0.2, 0.5, 0.3],
            "openings": [box(150.0, 60.0, 60.0, 50.0)],
        },
        "smoothly": {
            "tile_sizes": "smooth",
            "grow_point": [0.3, 0.5, 0.3],
            "openings": [box(270.0, 80.0, 60.0, 50.0)],
        },
    }
    found = {}
    for name, more in walls.items():
        job = {"wall_width_mm": 300, "columns": 3, "rows": 2, "design": "flat", **more}
        payload = wall_payload(job, None, height=200.0)
        planned = studio.plan({**payload, "print": print_of(asked)})
        status = saved(studio, payload, asked, tmp_path_factory.mktemp(name.replace(" ", "-")))
        found[name] = {"planned": planned, "status": status}
    return found


@pytest.mark.parametrize("name", ["box", "round", "round by a joint", "hung across tiles"])
def test_a_real_save_round_an_opening_prints_every_piece_with_no_layer_over_air(
    saved_walls: dict[str, Any], name: str
) -> None:
    from test_tessellations_risk import furthest_from_the_coil_below

    from clayline import tile_sag

    planned, status = saved_walls[name]["planned"], saved_walls[name]["status"]
    assert planned["ok"] is True, planned["problems"]
    assert status["state"] == "finished", status
    made = status["print_files"]
    count = planned["facts"]["tiles"]
    assert made["made"] == count and made["without"] == [] and made["warned"] == []
    folder = Path(status["folder"])
    files = sorted(folder.glob("*.gcode"))
    assert len(files) == count
    limit = tile_sag.sag_limit(5.0, None)
    furthest = [furthest_from_the_coil_below(path.read_bytes()) for path in files]
    assert max(furthest) <= limit, furthest
    sheet = (folder / status["sheet"]).read_text(encoding="utf-8")
    assert "<h2>Openings</h2>" in sheet and "at the opening" in sheet
    assert "at the outline" not in sheet
    assert planned["holes"] and planned["facts"]["openings"]["listed"][0]["number"] == 1
    if name == "round by a joint":
        assert any(" joins tile r01c01." in line for line in planned["warnings"]), planned[
            "warnings"
        ]


@pytest.mark.parametrize("name", ["polygon on hexagons", "box on hexagons", "in steps", "smoothly"])
def test_a_real_save_of_other_tiles_round_an_opening_prints_with_no_layer_over_air(
    saved_walls: dict[str, Any], name: str
) -> None:
    """Hexagons, tiles in steps and tiles that change size smoothly, saved for
    real round an opening: every piece's print file is made, none warned, and
    no coil lies further from the clay below than a coil can reach."""

    from test_tessellations_risk import furthest_from_the_coil_below

    from clayline import tile_sag

    planned, status = saved_walls[name]["planned"], saved_walls[name]["status"]
    assert planned["ok"] is True, planned["problems"]
    assert status["state"] == "finished", status
    made = status["print_files"]
    count = planned["facts"]["tiles"]
    assert made["made"] == count and made["without"] == [] and made["warned"] == []
    files = sorted(Path(status["folder"]).glob("*.gcode"))
    assert len(files) == count
    limit = tile_sag.sag_limit(5.0, None)
    furthest = [furthest_from_the_coil_below(path.read_bytes()) for path in files]
    assert max(furthest) <= limit, furthest
    sheet = (Path(status["folder"]) / status["sheet"]).read_text(encoding="utf-8")
    assert "<h2>Openings</h2>" in sheet
    # No piece keeps a hole: every tile's outline is one ring.
    for tile in planned["tiles"]:
        assert shapely.Polygon(tile["outline_mm"]).is_valid, tile["name"]


# ------------------------------------------------------------ the server


def test_the_server_reads_openings_with_every_outline_and_answers_the_holes() -> None:
    client = TestClient(create_app())
    relief = loaded(client)
    job = {"wall_width_mm": 300, "columns": 3, "rows": 2, "design": "flat"}
    openings = [box(40.0, 30.0, 50.0, 40.0), {**oval(150.0, 60.0, 30.0, 30.0), "turn": 15}]
    for outline in ("rectangle", "oval"):
        asked = {**job, "outline": outline, "openings": openings}
        answer = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": asked}).json()
        assert answer["ok"] is True, answer["problems"]
        assert len(answer["holes"]) == 2
        assert [hole["numbers"] for hole in answer["holes"]] == [[1], [2]]
        if outline == "rectangle":
            assert "outline" not in answer
        assert answer["facts"]["openings"]["listed"][1]["kind"] == "oval"
    # Without openings the answer is as it was.
    plain = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": job}).json()
    empty = client.post(
        PLAN, json={"relief_id": relief["relief_id"], "job": {**job, "openings": [], "gaps": []}}
    ).json()
    assert plain == empty and "holes" not in plain and "openings" not in plain["facts"]
    for broken in (
        [{"kind": "star", "left": 1, "bottom": 1, "width": 2, "height": 2}],
        [box(1.0, 1.0, 0.0, 2.0)],
        [{**box(1.0, 1.0, 2.0, 2.0), "kind": "polygon", "sides": 13}],
        "a box",
    ):
        refused = client.post(
            PLAN, json={"relief_id": relief["relief_id"], "job": {**job, "openings": broken}}
        )
        assert refused.status_code == 400, broken
    for broken_gaps in ([[0.5]], "here", [[0.5, "x"]]):
        refused = client.post(
            PLAN, json={"relief_id": relief["relief_id"], "job": {**job, "gaps": broken_gaps}}
        )
        assert refused.status_code == 400, broken_gaps


def test_tilejob_keys_are_named_once_for_the_server_and_the_page() -> None:
    from clayline.webui import tessellations_work as tw

    defaults = tw.job_defaults()
    assert defaults["openings"] is None and defaults["gaps"] is None
    fields = {field.name for field in dataclasses.fields(rt.TileJob)}
    assert {"openings", "gaps"} <= fields
    page = (Path(tw.__file__).parent / "static" / "tessellations.js").read_text()
    assert "openings: null," in page and "gaps: null," in page


def test_pieces_an_opening_makes_never_take_a_name_the_outline_gave() -> None:
    """A drawn outline with a slot down the wall cuts a tile in two, naming the
    second piece -2; an opening through the first piece names its own pieces
    past every name already on the wall, so no print file overwrites another."""

    slot = ((0, 0), (600, 0), (600, 400), (255, 400), (255, 120), (245, 120), (245, 400), (0, 400))
    before = wall(outline="drawn", outline_points=slot)
    assert {"r03c03", "r03c03-2"} <= {tile.name for tile in before.tiles}
    plan = wall(box(212.0, 225.0, 20.0, 40.0), outline="drawn", outline_points=slot)
    assert plan.ok, plan.problems
    names = [tile.name for tile in plan.tiles]
    assert len(names) == len(set(names))
    assert sum(1 for name in names if name.startswith("r03c03")) > 2


def test_a_wall_with_every_tile_left_out_says_so() -> None:
    one = rt.plan_wall(
        rt.blank_relief(1.0),
        rt.TileJob(wall_width_mm=100.0, columns=1, rows=1, design="flat", gaps=((0.5, 0.5),)),
    )
    assert one.problems == ("Every tile is left out. Put one back to save the wall.",)


def test_the_answer_pairs_each_tile_left_out_with_its_gap() -> None:
    from test_wall_clay import asked_with, print_of, wall_payload

    from clayline.webui import tessellations_work as tw

    studio = tw.Tessellations()
    job = {
        "wall_width_mm": 300,
        "columns": 3,
        "rows": 2,
        "design": "flat",
        # The second point is held by no tile: an opening covers it.
        "gaps": [[0.83, 0.75], [0.5, 0.25], [0.17, 0.25]],
        "openings": [box(101.0, 0.0, 98.0, 98.5)],
    }
    planned = studio.plan(
        {**wall_payload(job, None, height=200.0), "print": print_of(asked_with(None))}
    )
    assert planned["ok"] is True, planned["problems"]
    assert [(tile["name"], tile["gap"]) for tile in planned["gaps"]] == [
        ("r02c03", 0),
        ("r01c01", 2),
    ]
    assert [tile["held"] for tile in planned["gaps"]] == [[0], [2]]
    assert planned["gaps_gone"] == [1]
    assert planned["facts"]["gaps"]["says"] == (
        "A tile you left out is gone: the opening covers its place now."
    )


# ------------------------------------------------------------------ the page


def test_the_page_leaves_a_tile_out_puts_it_back_and_undoes_each() -> None:
    from test_tessellations_page import _run

    out = _run(
        r"""
  await smallWall(4, 3);
  const seen = () => ({
    gaps: wall.state().job.gaps || null,
    left: (wall.state().plan.gaps || []).map((tile) => tile.name),
    names: wall.state().plan.tiles.map((tile) => tile.name),
    tiles: words("#tessGridReadout"),
    stat: words("#tessStatTiles"),
    edge: words("#tessTileEdge"),
    button: words("#tessLeaveTileButton"),
    open: usable("#tessOpenTileButton"),
    save: usable("#tessSaveTileButton"),
    dashed: Boolean($("#tessWallGrid .tess-tile-gap")),
    selected: wall.state().selected,
    history: wall.historyState(),
  });
  // The bottom left tile.
  point("click", 20, 140);
  const button = "#tessLeaveTileButton";
  out.picked = [wall.state().selected, words(button), usable(button)];
  click(button);
  await settle(1000);
  out.leftOut = seen();
  wall.undo();
  await settle(1000);
  out.undone = seen();
  wall.redo();
  await settle(1000);
  out.redone = seen();
  // Delete on another tile picked, the top right one, leaves it out too.
  point("click", 290, 10);
  const key = { key: "Delete", bubbles: true, cancelable: true };
  $("#tessWallGrid").dispatchEvent(new KeyboardEvent("keydown", key));
  await settle(1000);
  out.deleted = seen();
  // The first one, picked again where it was, and put back.
  point("click", 20, 140);
  out.repicked = wall.state().selected;
  click("#tessLeaveTileButton");
  await settle(1000);
  out.back = seen();
"""
    )
    assert out["picked"] == [
        {"row": 0, "column": 0, "name": "r01c01"},
        "Leave this tile out",
        True,
    ]
    left = out["leftOut"]
    assert left["left"] == ["r01c01"] and len(left["gaps"]) == 1
    # It keeps its name; nothing is renumbered.
    assert "r01c01" not in left["names"] and {"r01c02", "r03c04"} <= set(left["names"])
    assert left["tiles"].startswith("11 tiles (1 left out)")
    assert left["stat"] == "11 (1 left out)"
    assert left["edge"] == "Left out: no print file, no clay. Put it back to print it."
    assert left["button"] == "Put it back"
    assert left["open"] is False and left["save"] is False
    assert left["dashed"] is True
    assert left["selected"]["name"] == "r01c01" and left["selected"]["left"] is True
    assert left["history"]["canUndo"] is True
    # Undo puts it back; Redo leaves it out again.
    assert out["undone"]["gaps"] is None and out["undone"]["left"] == []
    assert out["undone"]["tiles"].startswith("12 tiles")
    assert out["redone"]["left"] == ["r01c01"]
    assert sorted(out["deleted"]["left"]) == ["r01c01", "r03c04"]
    assert out["deleted"]["tiles"].startswith("10 tiles (2 left out)")
    assert out["repicked"]["name"] == "r01c01" and out["repicked"]["left"] is True
    back = out["back"]
    assert back["left"] == ["r03c04"] and len(back["gaps"]) == 1
    assert back["selected"]["name"] == "r01c01" and not back["selected"].get("left")
    assert back["button"] == "Leave this tile out" and back["open"] is True


def test_the_outline_view_cuts_openings_that_never_stretch_and_undo_steps_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from test_tessellations_outline_shapes import _page

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    out = _page(
        r"""
  await smallWall(4, 2, 200);
  click("#tessOutlineTab");
  await settle(1000);
  const does = (value) => $(`input[name="tessOutlineCut"][value="${value}"]`);
  out.offered = [!does("adds").disabled, does("cuts").checked];
  // A box dragged on the rectangle: an opening 40 mm square, 60 mm in and
  // 30 mm up, the outline still the rectangle.
  click(tool("box"));
  await drag(px([60, 30]), px([100, 70]));
  const opening = () => outline().openings[0];
  const plan = () => wall.state().plan;
  out.made = {
    opening: opening(),
    kind: outline().kind,
    sent: jobs().at(-1).openings,
    ok: plan().ok,
    holes: plan().holes.length,
    hint: words("#tessOutlineHint"),
    drawn: Boolean($("#tessOutlineEdit .tess-outline-opening")),
  };
  // Typed in the tray: Left, then Turn, each a step.
  type(`${field("left")} input`, 70);
  await settle(1000);
  out.left = opening().left;
  type(`${field("turn")} input`, 30);
  await settle(1000);
  out.turned = opening().turn;
  wall.undo();
  await settle(1000);
  out.turnUndone = [opening().left, opening().turn];
  wall.undo();
  await settle(1000);
  out.leftUndone = opening().left;
  wall.redo();
  await settle(1000);
  out.leftRedone = opening().left;
  // The wall retyped wider: the opening keeps its place and size.
  click("#tessWallTab");
  await settle(1000);
  out.wallView = Boolean($("#tessWallGrid .tess-opening"));
  type("#tessWallWidth", 240);
  await settle(1000);
  out.wider = opening();
  // Oval, Start from an oval and Mirror with none chosen leave it where it is.
  click(radio("oval"));
  await settle(1000);
  out.oval = [outline().kind, outline().openings.length, jobs().at(-1).openings.length];
  click("#tessOutlineTab");
  await settle(1000);
  click("#tessOutlineStart");
  click("#tessOutlineOval");
  await settle(1000);
  out.started = [outline().kind, outline().openings.length, outline().does];
  // Nothing chosen: a press away from every shape with the Points tool.
  click(tool("points"));
  press("pointerdown", px([3, 3]));
  press("pointerup", px([3, 3]));
  await settle(1000);
  out.none = outline().shapePicked;
  click(action("mirror"));
  click('#tessOutlineShapes [data-tess-shape-mirror="across"]');
  await settle(1000);
  out.mirrored = [outline().openings.length, (outline().shapes || []).length];
"""
    )
    assert out["offered"] == [False, True]
    made = out["made"]
    assert made["kind"] == "rectangle" and made["ok"] is True and made["holes"] == 1
    box = made["opening"]
    assert box["kind"] == "box"
    assert [box["left"], box["bottom"], box["width"], box["height"]] == pytest.approx(
        [60, 30, 40, 40], abs=0.05
    )
    assert made["sent"] == [box]
    assert made["hint"] == "1 opening · shape it in the Outline view."
    assert made["drawn"] is True
    assert out["left"] == pytest.approx(70)
    assert out["turned"] == pytest.approx(30)
    assert out["turnUndone"] == [pytest.approx(70), 0]
    assert out["leftUndone"] == pytest.approx(60, abs=0.05)
    assert out["leftRedone"] == pytest.approx(70)
    assert out["wallView"] is True
    wider = out["wider"]
    assert [wider["left"], wider["bottom"], wider["width"], wider["height"]] == pytest.approx(
        [70, box["bottom"], box["width"], box["height"]]
    )
    assert out["oval"] == ["oval", 1, 1]
    assert out["started"] == ["drawn", 1, "adds"]
    assert out["none"] is None
    assert out["mirrored"][0] == 1


def test_a_tile_left_out_that_an_opening_covers_is_dropped_and_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from test_tessellations_outline_shapes import _page

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    out = _page(
        r"""
  await smallWall(4, 2, 200);
  // The top right tile, left out.
  const grid = $("#tessWallGrid");
  const at = { bubbles: true, clientX: 290, clientY: 10 };
  grid.firstElementChild.dispatchEvent(new MouseEvent("click", at));
  click("#tessLeaveTileButton");
  await settle(1000);
  out.leftOut = (wall.state().plan.gaps || []).map((tile) => tile.name);
  // An opening over the whole of its place.
  click("#tessOutlineTab");
  await settle(1000);
  click(tool("box"));
  const [wide, tall] = size();
  await drag(px([wide * 0.7, tall * 0.45]), px([wide, tall]));
  await settle(1000);
  const seen = () => ({
    gaps: jobs().at(-1).gaps || null,
    openings: (jobs().at(-1).openings || []).length,
    left: (wall.state().plan.gaps || []).map((tile) => tile.name),
    hint: words("#tessOutlineHint"),
    ok: wall.state().plan.ok,
  });
  out.after = seen();
  // Undo takes the opening back and the tile is left out again, and Redo
  // makes the opening again (one wall history since 2026-12-09).
  wall.undo();
  await settle(1000);
  out.undone = seen();
  wall.redo();
  await settle(1000);
  out.redone = seen();
"""
    )
    assert out["leftOut"] == ["r02c04"]
    gone = "A tile you left out is gone: the opening covers its place now."
    after = out["after"]
    assert after["ok"] is True and after["gaps"] is None and after["left"] == []
    assert after["hint"] == gone
    # Undone, the words no longer say the tile is gone: it is left out again.
    undone = out["undone"]
    assert undone["openings"] == 0 and undone["left"] == ["r02c04"]
    assert undone["hint"] != gone
    # Redone, the opening and the tile it covers are as they were, and the
    # line counts the openings: the tile went with the step undone.
    redone = out["redone"]
    assert redone["openings"] == 1 and redone["gaps"] is None and redone["left"] == []
    assert redone["hint"] == "1 opening · shape it in the Outline view."


def test_smoothly_cuts_round_an_opening_or_names_the_piece_that_cannot_stand() -> None:
    """Tiles that change size smoothly, cut round an opening in each tile's own
    frame: at each place the wall either plans, every piece inside the wall
    less its openings and standing, or names the piece that can't stand
    (measured 2026-12-09 at dcefbef: the notch at the right edge plans, the
    box at 380, 150 is refused and plans moved to 460, 150).  Asked as plans
    or true words, not place by place, so a later change to how Smoothly lays
    its tiles keeps the test true."""

    smooth = {"tile_sizes": "smooth", "grow_point": (0.3, 0.5, 0.3)}
    plain = wall(**smooth)
    planned = 0
    for place in (
        (560.0, 160.0, 80.0, 80.0),
        (380.0, 150.0, 60.0, 60.0),
        (460.0, 150.0, 60.0, 60.0),
    ):
        plan = wall(box(*place), **smooth)
        if plan.ok:
            planned += 1
            is_the_wall_less_its_openings(plan, before=plain)
            for tile in plan.tiles:
                if tile.cut_from is not None:
                    stands(plan, tile, hollow=True)
            # The sheet keeps the lines of tiles that change size smoothly.
            sheet = rt.tile_sheet_html(plan, {"eased_share": 0.0, "eased": 0.0}, b"")
            assert "<h2>Openings</h2>" in sheet
            continue
        # Where the opening's sides cross a tile at a slant to its own layers
        # and a piece can't stand on any edge, the wall says which and what
        # to do.
        assert len(plan.problems) == 1, place
        words = plan.problems[0]
        assert words.startswith("Opening 1 leaves a piece of tile r"), words
        assert "that can't stand to print on any edge, even joined to a tile beside it." in words
    assert planned >= 1


def test_smoothly_offers_in_steps_beside_an_opening_only_where_in_steps_plans() -> None:
    """Where tiles that change size smoothly leave a piece by an opening that
    can't stand, the words beside the opening and in the list offer In steps
    too, only once the same wall in steps is planned and stands (measured
    2026-12-09 at dcefbef: at every one of 74 such places on this wall)."""

    smooth = {"tile_sizes": "smooth", "grow_point": (0.3, 0.5, 0.3)}
    offered = "Move the opening, or choose In steps under Tile sizes."
    # Real places: wherever one refuses, the offer stands exactly where the
    # same wall in steps plans.
    for left, bottom in ((380.0, 150.0), (100.0, 40.0), (420.0, 260.0), (340.0, 200.0)):
        plan = wall(box(left, bottom, 60.0, 60.0), **smooth)
        if plan.ok:
            continue
        in_steps = wall(box(left, bottom, 60.0, 60.0), **{**smooth, "tile_sizes": "steps"})
        listed = rt.wall_facts(plan)["openings"]["listed"][0]["says"]
        ends = (wop.STUCK_END, wop.STEPS_END, wop.EDGE_END, wop.EDGE_STEPS_END)
        pieces = all(line.endswith(ends) for line in plan.problems)
        steps = "or choose In steps under Tile sizes."
        if in_steps.ok and pieces:
            assert all(line.endswith(steps) for line in plan.problems), plan.problems
            assert listed.startswith("This opening leaves") and listed.endswith(steps)
        else:
            assert not any(steps in line for line in plan.problems), plan.problems
    # A plan made by hand, so the rule holds whatever the tiles do: offered
    # only when every problem is a piece that can't stand and In steps plans.
    base = wall(**smooth)
    piece = "Opening 1 leaves a piece of tile r03c07 that can't stand to print on any edge, "
    beside = "This opening leaves a piece of tile r03c07 that can't stand to print on any edge, "
    stuck = dataclasses.replace(
        base,
        problems=(piece + wop.STUCK_END,),
        opening_says=((1, beside + wop.STUCK_END),),
    )
    steps = wop.with_steps_offered(stuck, lambda job: job.tile_sizes == "steps")
    assert steps.problems == (piece + wop.STEPS_END,)
    assert steps.opening_says == ((1, beside + wop.STEPS_END),)
    assert steps.problems[0].endswith(offered)
    assert wop.with_steps_offered(stuck, lambda job: False) == stuck
    other = "Opening 2 leaves a strip too thin to print between it and the edge: move it 3 mm in."
    mixed = dataclasses.replace(stuck, problems=(*stuck.problems, other))
    assert wop.with_steps_offered(mixed, lambda job: True) == mixed
    # A curved strip by the wall's edge is a piece that can't stand too.
    strip = "Opening 1 leaves a strip too thin to print between it and the edge: "
    edge = dataclasses.replace(stuck, problems=(strip + wop.EDGE_END,), opening_says=())
    offered_edge = wop.with_steps_offered(edge, lambda job: job.tile_sizes == "steps")
    assert offered_edge.problems == (strip + wop.EDGE_STEPS_END,)
    assert offered_edge.problems[0].endswith(
        "move it further in, or out to the edge to make a notch, or choose In steps under Tile "
        "sizes."
    )
    # Diamonds change size smoothly but never come in steps.
    diamonds = dataclasses.replace(stuck, job=dataclasses.replace(stuck.job, shape="diamond"))
    assert wop.with_steps_offered(diamonds, lambda job: True) == diamonds


def test_an_opening_that_leaves_no_wall_says_so_in_the_outline_view_and_undo_brings_it_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from test_tessellations_outline_shapes import _page

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    out = _page(
        r"""
  await smallWall(4, 2, 200);
  click("#tessOutlineTab");
  await settle(1000);
  click(tool("box"));
  const [wide, tall] = size();
  await drag(px([0, 0]), px([wide, tall]));
  await settle(1000);
  out.refused = [wall.state().plan.ok, outline().says, wall.state().plan.problems];
  wall.undo();
  await settle(1000);
  out.back = [wall.state().plan.ok, outline().openings.length];
"""
    )
    words = "This opening leaves no wall. Make it smaller."
    assert out["refused"][0] is False
    assert words in out["refused"][1] and words in out["refused"][2]
    assert out["back"] == [True, 0]


def test_the_page_adds_on_drawn_draws_a_turned_opening_where_it_cuts_and_puts_back_both(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On Drawn, Adds to the wall joins a shape to the outline and makes no
    opening; a polygon cut and turned by its Turn box is drawn in the Outline
    view where the wall's answer cuts it; and a tile left out that holds two
    points (two tiles side by side, on a wall of half as many columns) comes
    back whole with Put it back."""

    from test_tessellations_outline_shapes import _page

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    out = _page(
        r"""
  await smallWall(4, 2, 200);
  click(radio("drawn"));
  await settle(1000);
  click("#tessOutlineTab");
  await settle(1000);
  out.does = outline().does;
  click(tool("box"));
  await drag(px([20, 20]), px([60, 60]));
  out.added = [(outline().shapes || []).length, outline().openings.length,
    jobs().at(-1).openings || null];
  const cuts = $('input[name="tessOutlineCut"][value="cuts"]');
  cuts.checked = true;
  cuts.dispatchEvent(new Event("change", { bubbles: true }));
  click(tool("polygon"));
  await drag(px([160, 88]), px([174, 100]));
  type(`${field("turn")} input`, 20);
  await settle(1000);
  out.cut = [(outline().shapes || []).length, outline().openings];
  out.hole = wall.state().plan.holes.map((hole) => hole.points_mm);
  out.tall = size()[1];
  out.path = $("#tessOutlineEdit .tess-outline-opening").getAttribute("d");
  // The chosen opening taken away again with Delete.
  await key("Delete");
  out.deleted = outline().openings.length;
  // Back on the rectangle: the two bottom left tiles left out, then two
  // columns, where both fall in one tile, and that tile put back.
  click(radio("rectangle"));
  await settle(1000);
  click("#tessWallTab");
  await settle(1000);
  out.wallOk = wall.state().plan.ok;
  for (const x of [20, 95]) {
    point("click", x, 140);
    click("#tessLeaveTileButton");
    await settle(1000);
  }
  out.leftOut = (wall.state().plan.gaps || []).map((tile) => tile.name);
  type("#tessColumns", 2);
  await settle(1000);
  out.halved = [(wall.state().plan.gaps || []).map((tile) => [tile.name, tile.held]),
    (wall.state().job.gaps || []).length, words("#tessOutlineHint"),
    wall.state().plan.ok, wall.state().plan.problems, wall.state().plan.gapsGone];
  point("click", 40, 140);
  out.picked = [wall.state().selected, words("#tessLeaveTileButton")];
  click("#tessLeaveTileButton");
  await settle(1000);
  out.back = [wall.state().job.gaps || null, (wall.state().plan.gaps || []).length];
"""
    )
    assert out["does"] == "adds"
    assert out["added"] == [1, 0, None]
    shapes, openings = out["cut"]
    assert shapes == 1 and len(openings) == 1 and openings[0]["kind"] == "polygon"
    assert openings[0]["turn"] == pytest.approx(20)
    # The Outline view's opening is the hole the wall's answer cut.
    import re

    numbers = [float(value) for value in re.findall(r"-?\d+(?:\.\d+)?", out["path"])]
    drawn = shapely.Polygon(
        [(numbers[i], out["tall"] - numbers[i + 1]) for i in range(0, len(numbers), 2)]
    )
    (hole,) = out["hole"]
    cut = shapely.Polygon(hole)
    assert drawn.symmetric_difference(cut).area <= 0.002 * cut.area
    assert out["deleted"] == 0 and out["wallOk"] is True
    assert out["leftOut"] == ["r01c01", "r01c02"]
    held, kept, hint, ok, problems, gone = out["halved"]
    assert ok is True and problems == [] and gone == []
    assert held == [["r01c01", [0, 1]]] and kept == 2
    assert "gone" not in hint
    assert out["picked"][0]["name"] == "r01c01" and out["picked"][1] == "Put it back"
    assert out["back"] == [None, 0]
