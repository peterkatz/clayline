"""Draw in Clay's shapes in the Outline view (requested 2026-12-08,
docs/plan-size-fields-and-outline-shapes.md, sections 8 and 11).

A drawn outline is its line of points, when it has one, and any rings, boxes
and polygons, joined where they overlap.  Shapes that don't touch leave the
wall in parts: tiles are cut by each part, and the sheet says where each part
sits.  Every outline drawn without shapes is built exactly as before.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shapely
from fastapi.testclient import TestClient
from test_tessellations_api import PLAN, loaded

from clayline import relief_tiles as rt
from clayline import shaped_tiles as st
from clayline import wall_outlines as wo
from clayline.webui.app import create_app

WIDE, TALL = 600.0, 400.0


def wall(*shapes: dict[str, Any], **job: Any) -> rt.WallPlan:
    values: dict[str, Any] = {
        "wall_width_mm": WIDE,
        "columns": 6,
        "rows": 4,
        "design": "flat",
        "outline": "drawn",
        "outline_shapes": tuple(shapes),
    }
    values.update(job)
    return rt.plan_wall(rt.blank_relief(TALL / WIDE), rt.TileJob(**values))


def outline_shape(plan: rt.WallPlan) -> Any:
    rings = plan.outline_parts or (plan.outline,)
    return shapely.union_all([shapely.Polygon(ring) for ring in rings])


def covered(plan: rt.WallPlan) -> tuple[float, float]:
    """The outline's area, and how much of it the tiles and the joints between
    them cover: each tile grown by half a gap, a hair more so neighbours meet."""

    outline = outline_shape(plan)
    grown = shapely.union_all(
        [
            shapely.Polygon(tile.outline).buffer(plan.joint / 2.0 + 1e-6, join_style="mitre")
            for tile in plan.tiles
        ]
    )
    return outline.area, grown.intersection(outline).area


def covered_exactly(plan: rt.WallPlan) -> None:
    """Every tile inside the outline and apart from the others, and the tiles
    and joints covering the outline within a joint's width all round."""

    assert plan.ok, plan.problems
    outline = outline_shape(plan)
    grown = outline.buffer(1e-6)
    shapes = [shapely.Polygon(tile.outline) for tile in plan.tiles]
    for tile, shape in zip(plan.tiles, shapes, strict=True):
        assert shape.is_valid and grown.contains(shape), tile.name
    union = shapely.union_all(shapes)
    assert union.area == pytest.approx(sum(shape.area for shape in shapes), rel=1e-9)
    names = [tile.name for tile in plan.tiles]
    assert len(set(names)) == len(names)
    area, cover = covered(plan)
    assert area - cover <= plan.joint * outline.length
    if not plan.left_out:
        assert area - cover <= 0.01 * area


def builds_every_piece(plan: rt.WallPlan) -> None:
    for tile in plan.tiles:
        mesh = rt.build_tile(plan, tile.row, tile.column)
        _length, rise = st.print_size(tile.edge, tile.box)
        span = mesh.vertices.max(axis=0) - mesh.vertices.min(axis=0)
        assert span[2] == pytest.approx(rise, abs=1e-6), tile.name


RING = {"kind": "oval", "x": 0.5, "y": 0.5, "w": 0.7, "h": 0.8, "turn": 25.0}
ROUND_BOX = {"kind": "box", "x": 0.5, "y": 0.5, "w": 0.75, "h": 0.8, "turn": 10.0, "round": 0.6}
HEXAGON = {
    "kind": "polygon",
    "x": 0.5,
    "y": 0.5,
    "w": 360.0 / WIDE,
    "h": 360.0 / TALL,
    "turn": 15.0,
    "sides": 6,
    "round": 0.0,
}


# ------------------------------------------------------------- one shape


def test_a_ring_is_a_true_oval_and_its_tiles_cover_it_exactly() -> None:
    plan = wall(RING, shrinkage_percent=10.0)
    covered_exactly(plan)
    assert plan.outline_parts == ()
    # Shares of the wall as it prints, which is the fired wall grown by the
    # shrinkage: the oval's axes are 70% and 80% of the printed wall.
    across, up = RING["w"] * plan.wall_w / 2.0, RING["h"] * plan.wall_h / 2.0
    turn = math.radians(RING["turn"])
    u = plan.outline[:, 0] - plan.wall_w / 2.0
    v = plan.outline[:, 1] - plan.wall_h / 2.0
    own_u = u * math.cos(turn) + v * math.sin(turn)
    own_v = -u * math.sin(turn) + v * math.cos(turn)
    # Every corner of the line on the oval, and the straight pieces between
    # them within a tenth of a millimetre of it: a true oval, not a coarse one.
    assert np.allclose((own_u / across) ** 2 + (own_v / up) ** 2, 1.0, atol=1e-9)
    steps = np.linspace(0.0, 2.0 * math.pi, 20000, endpoint=False)
    true = np.column_stack(
        (
            plan.wall_w / 2.0
            + across * np.cos(steps) * math.cos(turn)
            - up * np.sin(steps) * math.sin(turn),
            plan.wall_h / 2.0
            + across * np.cos(steps) * math.sin(turn)
            + up * np.sin(steps) * math.cos(turn),
        )
    )
    away = shapely.LinearRing(true).hausdorff_distance(shapely.LinearRing(plan.outline))
    assert away <= wo._CHORD_ERROR_MM + 1e-3
    assert outline_shape(plan).area == pytest.approx(math.pi * across * up, rel=2e-3)
    facts = rt.wall_facts(plan)
    assert facts["outline"] == "drawn" and "outline_parts" not in facts
    builds_every_piece(plan)


def test_a_box_with_rounded_corners_is_cut_exactly() -> None:
    plan = wall(ROUND_BOX)
    covered_exactly(plan)
    across, up = ROUND_BOX["w"] * WIDE, ROUND_BOX["h"] * TALL
    radius = ROUND_BOX["round"] * min(across, up) / 2.0
    # The wall clips the turned box's corners, so the outline is the rounded
    # box cut to the wall.
    made = shapely.Polygon(wo.shape_points(ROUND_BOX, WIDE, TALL))
    assert made.area == pytest.approx(across * up - (4.0 - math.pi) * radius**2, rel=1e-3)
    clipped = made.intersection(shapely.box(0.0, 0.0, WIDE, TALL))
    assert outline_shape(plan).symmetric_difference(clipped).area < 1e-6 * clipped.area
    # Rounded all the way, a square box is a circle.
    square = {"kind": "box", "x": 0.5, "y": 0.5, "w": 200.0 / WIDE, "h": 200.0 / TALL}
    circle = shapely.Polygon(wo.shape_points({**square, "round": 1.0}, WIDE, TALL))
    assert circle.area == pytest.approx(math.pi * 100.0**2, rel=2e-3)
    builds_every_piece(plan)


def test_a_polygon_is_even_sided_and_cut_exactly() -> None:
    plan = wall(HEXAGON)
    covered_exactly(plan)
    corners = wo.shape_points(HEXAGON, WIDE, TALL)
    assert len(corners) == 6
    sides = np.hypot(*(np.roll(corners, -1, axis=0) - corners).T)
    assert np.allclose(sides, 180.0)
    assert outline_shape(plan).area == pytest.approx(3.0 * math.sqrt(3.0) / 2.0 * 180.0**2)
    # The first corner sits to the right of the middle before it is turned.
    first = corners[0] - (WIDE / 2.0, TALL / 2.0)
    assert math.degrees(math.atan2(first[1], first[0])) == pytest.approx(HEXAGON["turn"])
    # Rounded all the way, it is the circle through its sides' middles.
    rounded = shapely.Polygon(wo.shape_points({**HEXAGON, "round": 1.0}, WIDE, TALL))
    apothem = 180.0 * math.cos(math.pi / 6.0)
    assert rounded.area == pytest.approx(math.pi * apothem**2, rel=2e-3)


# ------------------------------------------------------------- several shapes


def test_two_overlapping_shapes_and_the_line_join_into_one_outline() -> None:
    left = {"kind": "oval", "x": 0.35, "y": 0.5, "w": 0.5, "h": 0.7}
    right = {"kind": "box", "x": 0.65, "y": 0.45, "w": 0.4, "h": 0.5, "turn": -20.0, "round": 0.3}
    plan = wall(left, right)
    covered_exactly(plan)
    assert plan.outline_parts == ()
    joined = shapely.union_all(
        [shapely.Polygon(wo.shape_points(shape, WIDE, TALL)) for shape in (left, right)]
    )
    assert outline_shape(plan).symmetric_difference(joined).area < 1e-6 * joined.area
    # A line of points joins in too, fired millimetres as the line always is.
    line = ((20.0, 20.0), (140.0, 20.0), (140.0, 120.0), (20.0, 120.0))
    with_line = wall(left, right, outline_points=line)
    assert with_line.ok, with_line.problems
    assert outline_shape(with_line).area == pytest.approx(
        joined.union(shapely.Polygon(line)).area, rel=1e-9
    )
    # A frame of four boxes leaves no opening: an outline has none.
    frame = [
        {"kind": "box", "x": 0.5, "y": 0.1, "w": 0.8, "h": 0.1},
        {"kind": "box", "x": 0.5, "y": 0.9, "w": 0.8, "h": 0.1},
        {"kind": "box", "x": 0.15, "y": 0.5, "w": 0.1, "h": 0.9},
        {"kind": "box", "x": 0.85, "y": 0.5, "w": 0.1, "h": 0.9},
    ]
    framed = wall(*frame)
    assert framed.ok, framed.problems
    assert outline_shape(framed).area == pytest.approx(0.8 * WIDE * 0.9 * TALL, rel=1e-9)


def mirrored(shape: dict[str, Any], way: str) -> dict[str, Any]:
    """The mirror the page lays: left to right about the wall's upright middle,
    or up and down about its level middle (tess-shapes.js, mirrorShape)."""

    turn = shape.get("turn", 0.0)
    if way == "across":
        # An oval, a box and an even-sided polygon only turn the other way, so
        # the turn grip stays above them; an odd-sided polygon from a half turn.
        odd = shape["kind"] == "polygon" and shape.get("sides", 6) % 2 == 1
        half = 360.0 if odd else 180.0
        return {**shape, "x": 1.0 - shape["x"], "turn": (half - turn) % 360.0 - 180.0}
    return {**shape, "y": 1.0 - shape["y"], "turn": (180.0 - turn) % 360.0 - 180.0}


@pytest.mark.parametrize("way", ["across", "up"])
def test_a_mirrored_shape_is_the_reflection_of_the_shape(way: str) -> None:
    triangle = {
        "kind": "polygon",
        "x": 0.25,
        "y": 0.3,
        "w": 0.3,
        "h": 0.35,
        "turn": 17.0,
        "sides": 3,
        "round": 0.25,
    }
    box = {"kind": "box", "x": 0.2, "y": 0.7, "w": 0.2, "h": 0.15, "turn": 33.0, "round": 0.4}
    hexagon = {**HEXAGON, "x": 0.3, "y": 0.6, "w": 0.2, "h": 0.3, "turn": 21.0, "round": 0.3}
    for shape in (triangle, box, hexagon, {**RING, "x": 0.3, "w": 0.3, "h": 0.4}):
        points = wo.shape_points(shape, WIDE, TALL)
        flipped = (
            np.column_stack((WIDE - points[:, 0], points[:, 1]))
            if way == "across"
            else np.column_stack((points[:, 0], TALL - points[:, 1]))
        )
        made = shapely.Polygon(wo.shape_points(mirrored(shape, way), WIDE, TALL))
        reflected = shapely.Polygon(flipped[::-1])
        assert made.symmetric_difference(reflected).area < 1e-6 * made.area, shape["kind"]
    # The triangle and its mirror image are an outline of two parts.
    plan = wall(triangle, mirrored(triangle, way))
    covered_exactly(plan)
    assert len(plan.outline_parts) == 2


def test_shapes_that_dont_touch_make_a_wall_in_parts_and_the_sheet_says_where() -> None:
    low = {"kind": "box", "x": 0.25, "y": 0.3, "w": 0.4, "h": 0.5}
    high = {"kind": "oval", "x": 0.75, "y": 0.65, "w": 0.4, "h": 0.6}
    plan = wall(high, low, shrinkage_percent=10.0)
    covered_exactly(plan)
    assert len(plan.outline_parts) == 2
    assert plan.outline is plan.outline_parts[0]
    # Bottom first: the box sits lower than the oval.
    box_left, box_bottom = 0.05 * plan.wall_w, 0.05 * plan.wall_h
    oval_left, oval_bottom = 0.55 * plan.wall_w, 0.35 * plan.wall_h
    assert plan.outline_parts[0][:, 0].min() == pytest.approx(box_left)
    assert plan.outline_parts[0][:, 1].min() == pytest.approx(box_bottom)
    assert plan.outline_parts[1][:, 0].min() == pytest.approx(oval_left, abs=1e-6)
    assert plan.outline_parts[1][:, 1].min() == pytest.approx(oval_bottom, abs=1e-6)
    # Every tile lies in one part, and the pieces are cut by each part.
    parts = [shapely.Polygon(ring).buffer(1e-6) for ring in plan.outline_parts]
    homes = [
        [index for index, part in enumerate(parts) if part.contains(shapely.Polygon(tile.outline))]
        for tile in plan.tiles
    ]
    assert all(len(home) == 1 for home in homes)
    counts = [sum(1 for home in homes if home == [index]) for index in range(2)]
    assert all(count > 0 for count in counts)
    facts = rt.wall_facts(plan)
    assert facts["outline_parts"] == [
        {
            "across_fired": pytest.approx(plan.fired(box_left)),
            "up_fired": pytest.approx(plan.fired(box_bottom)),
            "tiles": counts[0],
        },
        {
            "across_fired": pytest.approx(plan.fired(oval_left)),
            "up_fired": pytest.approx(plan.fired(oval_bottom)),
            "tiles": counts[1],
        },
    ]
    # The fired wall is the wall as typed: the box starts 5% of it from the left.
    assert facts["outline_parts"][0]["across_fired"] == pytest.approx(0.05 * WIDE)
    look = rt.wall_look(plan)
    picture = rt.png_bytes(rt.shaded(look["surface"], look["cell"], look["lines"]))
    sheet = rt.tile_sheet_html(plan, look, picture)
    assert "cut to a drawn outline in 2 parts" in sheet
    assert "The outline is in 2 parts" in sheet
    assert sheet.count("<polygon points=") == 2
    assert f"Part 1: {rt._length(0.05 * WIDE)} across and {rt._length(0.05 * TALL)} up." in sheet
    assert f"Part 2: {rt._length(0.55 * WIDE)} across and {rt._length(0.35 * TALL)} up." in sheet
    assert "move" not in sheet.split("<h2>Parts</h2>")[1].split("<h2>")[0].lower()
    builds_every_piece(plan)


def test_a_part_that_holds_no_piece_says_so_in_place() -> None:
    big = {"kind": "box", "x": 0.3, "y": 0.5, "w": 0.5, "h": 0.8}
    speck = {"kind": "oval", "x": 0.9, "y": 0.5, "w": 0.01, "h": 0.01}
    plan = wall(big, speck)
    assert plan.ok, plan.problems
    assert len(plan.outline_parts) == 2
    assert any(
        warning.startswith("Part 2 of the outline,")
        and "Make it bigger or the tiles smaller." in warning
        for warning in plan.warnings
    )
    # The sheet lists it too, with no tiles, in words rather than a bare "0".
    look = rt.wall_look(plan)
    picture = rt.png_bytes(rt.shaded(look["surface"], look["cell"], look["lines"]))
    parts = rt.tile_sheet_html(plan, look, picture).split("<h2>Parts</h2>")[1].split("<h2>")[0]
    second = parts.split("<li>Part 2:")[1].split("</li>")[0]
    assert "It holds no piece that prints, so it has no tiles." in second
    assert "0 tiles" not in parts


def test_a_shape_inside_a_filled_hole_is_inside_the_outline_not_a_part_of_its_own() -> None:
    frame = [
        {"kind": "box", "x": 0.5, "y": 0.1, "w": 0.8, "h": 0.1},
        {"kind": "box", "x": 0.5, "y": 0.9, "w": 0.8, "h": 0.1},
        {"kind": "box", "x": 0.15, "y": 0.5, "w": 0.1, "h": 0.9},
        {"kind": "box", "x": 0.85, "y": 0.5, "w": 0.1, "h": 0.9},
    ]
    alone = wall(*frame)
    inside = wall(*frame, {"kind": "oval", "x": 0.5, "y": 0.5, "w": 0.2, "h": 0.2})
    assert inside.outline_parts == () and alone.outline_parts == ()
    assert shapely.Polygon(inside.outline).equals(shapely.Polygon(alone.outline))
    covered_exactly(inside)
    assert "outline_parts" not in rt.wall_facts(inside)


def test_an_outline_drawn_without_shapes_is_built_exactly_as_before() -> None:
    line = ((30.0, 20.0), (560.0, 40.0), (520.0, 380.0), (60.0, 350.0))
    before = wall(outline_points=line, outline_shapes=None)
    empty = wall(outline_points=line, outline_shapes=())
    assert before.ok and empty.ok
    assert before.outline_parts == empty.outline_parts == ()
    assert np.array_equal(before.outline, empty.outline)
    assert before.tiles == empty.tiles
    facts = rt.wall_facts(before)
    assert json.dumps(facts, sort_keys=True) == json.dumps(rt.wall_facts(empty), sort_keys=True)
    assert "outline_parts" not in facts


# ------------------------------------------------------------- the server


def test_the_server_reads_shapes_for_a_drawn_outline_only_and_answers_every_part() -> None:
    client = TestClient(create_app())
    relief = loaded(client)
    job = {"wall_width_mm": 300, "columns": 4, "rows": 2, "design": "flat"}
    shapes = [
        {"kind": "box", "x": 0.2, "y": 0.5, "w": 0.3, "h": 0.8, "round": 0.2, "reach": 0.5},
        {"kind": "polygon", "x": 0.75, "y": 0.5, "w": 0.35, "h": 0.35 * 300 / 180, "sides": 5},
    ]
    drawn = {**job, "outline": "drawn", "outline_shapes": shapes}
    answer = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": drawn}).json()
    assert answer["ok"] is True, answer["problems"]
    parts = answer["outline"]["parts_mm"]
    assert len(parts) == 2 and answer["outline"]["points_mm"] == parts[0]
    # The 3D view draws the answer's tiles by their outlines: both parts are there.
    for part in parts:
        assert any(
            shapely.Polygon(part).buffer(1e-6).contains(shapely.Polygon(tile["outline_mm"]))
            for tile in answer["tiles"]
        )
    assert [part["tiles"] for part in answer["facts"]["outline_parts"]] == [
        sum(
            1
            for tile in answer["tiles"]
            if shapely.Polygon(part).buffer(1e-6).contains(shapely.Polygon(tile["outline_mm"]))
        )
        for part in parts
    ]
    # On any other outline the shapes are put away, as a drawn line's points are.
    plain = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": job}).json()
    oval = client.post(
        PLAN,
        json={
            "relief_id": relief["relief_id"],
            "job": {**job, "outline": "rectangle", "outline_shapes": shapes},
        },
    ).json()
    assert oval["facts"] == plain["facts"] and "outline" not in oval
    # A shape Clayline can't read refuses the job.
    for broken in (
        [{"kind": "star", "x": 0.5, "y": 0.5, "w": 0.2, "h": 0.2}],
        [{"kind": "box", "x": 0.5, "y": 0.5, "w": 0.0, "h": 0.2}],
        [{"kind": "polygon", "x": 0.5, "y": 0.5, "w": 0.2, "h": 0.2, "sides": 13}],
        "a box",
    ):
        refused = client.post(
            PLAN,
            json={"relief_id": relief["relief_id"], "job": {**drawn, "outline_shapes": broken}},
        )
        assert refused.status_code == 400, broken


def test_a_wall_in_two_parts_saves_a_print_file_for_every_piece(tmp_path: Path) -> None:
    from test_wall_clay import asked_with, print_of, saved, wall_payload

    from clayline.webui import tessellations_work as tw
    from clayline.webui.app import wall_tile_print_file

    studio = tw.Tessellations(print_file=wall_tile_print_file)
    asked = asked_with(None)
    job = {
        "wall_width_mm": 300,
        "columns": 4,
        "rows": 3,
        "design": "flat",
        "outline": "drawn",
        "outline_shapes": [
            {"kind": "oval", "x": 0.27, "y": 0.5, "w": 0.45, "h": 0.8},
            {"kind": "box", "x": 0.78, "y": 0.4, "w": 0.36, "h": 0.6, "turn": 8, "round": 0.5},
        ],
    }
    payload = wall_payload(job, None, height=200.0)
    planned = studio.plan({**payload, "print": print_of(asked)})
    assert planned["ok"] is True, planned["problems"]
    assert len(planned["outline"]["parts_mm"]) == 2
    status = saved(studio, payload, asked, tmp_path / "parts")
    assert status["state"] == "finished", status
    assert status["print_files"]["made"] == len(planned["tiles"])
    assert status["print_files"]["without"] == []
    sheets = list((tmp_path / "parts").rglob("*tile-sheet.html"))
    assert len(sheets) == 1 and "The outline is in 2 parts" in sheets[0].read_text()


def test_a_weave_runs_on_across_the_bare_wall_between_parts(tmp_path: Path) -> None:
    """Every whole tile of a wall in two parts prints byte for byte as the same
    tile of the plain wall with the same Weave: the pattern is laid across the
    whole wall, gap and all, and each part takes its own share of it."""

    from test_tessellations_patterns import weave
    from test_wall_clay import asked_with, print_of, saved, wall_payload

    from clayline.webui import tessellations_work as tw
    from clayline.webui.app import wall_tile_print_file

    studio = tw.Tessellations(print_file=wall_tile_print_file)
    pattern = weave(2.0, wavelength=37)
    asked = asked_with(pattern)
    plain = {"wall_width_mm": 200, "columns": 8, "rows": 4, "design": "flat"}
    parted = {
        **plain,
        "outline": "drawn",
        "outline_shapes": [
            {"kind": "oval", "x": 0.22, "y": 0.5, "w": 0.4, "h": 0.9},
            {"kind": "box", "x": 0.75, "y": 0.5, "w": 0.42, "h": 0.84},
        ],
    }
    # Both walls at one tile depth, two coils deeper than the parted wall's
    # own least, read from the planner: a wall cut to an outline keeps room
    # for a ring of clay at its tips, and its face clear of that ring (the
    # shallowest wall, 2026-12-08), so at its least its face sits where a
    # plain wall's need not.  Deeper, neither wall's face meets that floor.
    asked_parted = studio.plan(
        {**wall_payload(parted, pattern, height=100.0), "print": print_of(asked)}
    )
    facts = asked_parted["facts"]
    depth = facts["tile_depth_fired"][0] + 2.0 * float(facts["coil_mm"])
    plain["body_depth_mm"] = parted["body_depth_mm"] = depth
    files: dict[str, dict[str, bytes]] = {}
    whole: list[str] = []
    for name, job in (("plain", plain), ("parted", parted)):
        payload = wall_payload(job, pattern, height=100.0)
        planned = studio.plan({**payload, "print": print_of(asked)})
        assert planned["ok"] is True, planned["problems"]
        if name == "parted":
            assert len(planned["outline"]["parts_mm"]) == 2
            whole = [tile["name"] for tile in planned["tiles"] if not tile.get("part")]
        status = saved(studio, payload, asked, tmp_path / name)
        assert status["state"] == "finished", status
        files[name] = {
            path.stem.rsplit("-", 1)[-1]: path.read_bytes()
            for path in (tmp_path / name).rglob("*.gcode")
        }
    # Whole tiles in both parts, each the plain wall's own print file.
    parts = [
        shapely.Polygon(part) for part in planned["outline"]["parts_mm"]
    ]  # fired, as the tiles' outlines are
    homes = {
        tile["name"]: next(
            index
            for index, part in enumerate(parts)
            if part.buffer(1e-6).contains(shapely.Polygon(tile["outline_mm"]))
        )
        for tile in planned["tiles"]
        if tile["name"] in whole
    }
    assert set(homes.values()) == {0, 1}

    # Compared as printed: every move and setting, less the lines naming the
    # tile file it was made from (its fingerprint and the restore record that
    # carries it), which a wall cut to an outline makes apart from the plain
    # wall's since the shallowest wall (2026-12-08) while laying the same clay.
    def printed(data: bytes) -> list[bytes]:
        named = (b"; job_id=", b"; parameter.restore_capsule", b"; parameter.source_mesh_sha256=")
        return [line for line in data.splitlines() if not line.startswith(named)]

    for name in whole:
        assert printed(files["parted"][name]) == printed(files["plain"][name]), name


# ------------------------------------------------------------- the page's copy

STATIC = Path(__file__).resolve().parents[1] / "src" / "clayline" / "webui" / "static"

_SHAPES_JS = r"""
const fs = require("node:fs");
const vm = require("node:vm");
globalThis.window = globalThis;
vm.runInThisContext(fs.readFileSync(process.argv[1], "utf8"), { filename: "draw-core.js" });
vm.runInThisContext(fs.readFileSync(process.argv[2], "utf8"), { filename: "tess-shapes.js" });
const tools = globalThis.ClaylineTessShapes;
const asked = JSON.parse(fs.readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify({
  points: asked.shapes.map((shape) => tools.shapePoints(shape, asked.wall)),
  mirrored: asked.shapes.map((one) => ["across", "up"].map((way) => tools.mirrorShape(one, way))),
  most: asked.shapes.map((shape) => tools.cornerMost(shape, asked.wall)),
}));
"""


def test_the_page_draws_each_shape_point_for_point_as_the_tile_maker_cuts_it() -> None:
    import subprocess

    shapes = [
        RING,
        ROUND_BOX,
        HEXAGON,
        {**HEXAGON, "round": 0.7, "sides": 5, "turn": -40.0},
        {"kind": "box", "x": 0.1, "y": 0.9, "w": 0.3, "h": 0.05, "turn": 0.0, "round": 1.0},
        {"kind": "oval", "x": 0.4, "y": 0.2, "w": 0.01, "h": 0.6, "turn": 90.0},
    ]
    run = subprocess.run(
        ["node", "-e", _SHAPES_JS, str(STATIC / "draw-core.js"), str(STATIC / "tess-shapes.js")],
        input=json.dumps({"shapes": shapes, "wall": [WIDE, TALL]}),
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    seen = json.loads(run.stdout)
    for shape, points in zip(shapes, seen["points"], strict=True):
        assert np.allclose(np.asarray(points), wo.shape_points(shape, WIDE, TALL), atol=1e-6), shape
    for shape, (across, up) in zip(shapes, seen["mirrored"], strict=True):
        assert across == pytest.approx(mirrored(shape, "across"))
        assert up == pytest.approx(mirrored(shape, "up"))
    # The roundest corners each box or polygon takes, in millimetres: half its
    # shorter side for a box, the distance to a side's middle for a polygon.
    assert seen["most"][1:] == pytest.approx(
        [160.0, 180.0 * math.cos(math.pi / 6.0), 180.0 * math.cos(math.pi / 5.0), 10.0, 0.0]
    )


# ------------------------------------------------------------- the page


@pytest.fixture
def scratch_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The potter's home folder, a scratch one: the panel starts with a folder
    inside it, and nothing is saved into it here."""

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    return home


def _page(body: str) -> dict[str, Any]:
    from test_tessellations_outlines import _OUTLINE_PAGE
    from test_tessellations_page import _run

    return _run(_OUTLINE_PAGE + _SHAPES_PAGE + body)


# The strip's tools, the tray's boxes, Space held and let go, and a drag that
# can hold Shift.
_SHAPES_PAGE = r"""
  const tool = (name) => $(`#tessOutlineShapes [data-tess-shape-tool="${name}"]`);
  const field = (name) => `#tessOutlineShapes [data-tess-shape-field="${name}"]`;
  const action = (name) => `#tessOutlineShapes [data-tess-shape-action="${name}"]`;
  const space = (down) => edit().dispatchEvent(
    new KeyboardEvent(down ? "keydown" : "keyup", { bubbles: true, key: " ", code: "Space" }),
  );
  const shiftDrag = async (from, to) => {
    press("pointerdown", from, { shiftKey: true });
    press("pointermove", to, { shiftKey: true });
    press("pointerup", to, { shiftKey: true });
    await settle(1000);
  };
  const shapes = () => outline().shapes || [];
  const sentShapes = () => jobs().at(-1).outline_shapes || null;
  // A shape made on the rectangle cuts an opening (requested 2026-12-08), so
  // an outline of shapes alone is Drawn, its shapes added, then its line of
  // points taken away.
  const lineAway = async () => {
    click(tool("points"));
    for (let turn = 0; outline().points && turn < 20; turn += 1) {
      const [x, y] = outline().points[0];
      await drag(px([x, y]));
      await key("Delete");
    }
  };
"""


def test_the_outline_view_makes_moves_resizes_turns_rounds_mirrors_and_deletes_shapes(
    scratch_home: Path,
) -> None:
    out = _page(
        r"""
  await smallWall(4, 2, 200);
  click(radio("drawn"));
  await settle(1000);
  out.wall = size();
  // Mesh Mode's saved settings before any shape is made, and how many
  // requests have gone out (requested 2026-12-08: nothing the wall sets
  // reaches Mesh Mode or a pot's job).
  localStorage.setItem("clayline-ui-state.v1", JSON.stringify({
    schema: "clayline.ui-state.v1",
    modes: { tiles: { beadWidth: 6, layerHeight: 2.5, interior: "solid", bottomLayers: 3 } },
  }));
  const meshModeSaved = localStorage.getItem("clayline-ui-state.v1");
  const askedBefore = requests.length;
  out.strip = $$("#tessOutlineShapes [data-tess-shape-tool]")
    .map((button) => [button.textContent, button.getAttribute("aria-pressed")]);
  out.start = [words("#tessOutlineStart"), shown("#tessOutlineStartMenu")];
  out.firstSent = "outline_shapes" in jobs().at(-1);
  out.firstSays = outline().says;

  // A ring dragged from the middle out: an oval as wide and tall as the drag.
  click(tool("ring"));
  out.ringTool = [outline().tool, outline().says, tool("ring").getAttribute("aria-pressed")];
  await drag(px([100, 60]), px([140, 90]));
  out.ring = {
    shapes: shapes(),
    sent: sentShapes(),
    picked: outline().shapePicked,
    steps: outline().steps,
    ok: wall.state().plan.ok,
    drawn: $$("#tessOutlineEdit .tess-shape").length,
    masked: Boolean($("#tessOutlineEdit mask")),
    planned: Boolean($("#tessOutlineEdit .tess-outline-line.is-planned")),
    says: outline().says,
  };

  // Space over it puts a frame round it, at once when the pointer already
  // rests on it, as in Draw in Clay; dragging inside moves it.
  click(tool("points"));
  press("pointermove", px([100, 60]));
  space(true);
  out.frameAtOnce = $$("#tessOutlineEdit .tess-shape-frame").length;
  press("pointermove", px([100, 60]));
  out.frame = [
    $$("#tessOutlineEdit .tess-shape-frame").length,
    $$("#tessOutlineEdit .tess-shape-grip").length,
    $$("#tessOutlineEdit .tess-shape-turn").length,
  ];
  await drag(px([100, 60]), px([120, 70]));
  out.moved = { ...shapes()[0] };
  // A corner resizes it about the opposite corner, the turn grip turns it.
  await drag(px([160, 100]), px([180, 110]));
  out.resized = { ...shapes()[0] };
  const lift = 22 / (300 / 200);
  await shiftDrag(px([130, 110 + lift]), px([80, 75]));
  out.turned = { ...shapes()[0] };
  space(false);
  press("pointermove", px([100, 60]));
  out.frameGone = $$("#tessOutlineEdit .tess-shape-frame").length;
  out.afterTurn = sentShapes();

  // A box: rounded all the way, then to the corner typed, then past what fits.
  click(tool("box"));
  await drag(px([20, 20]), px([60, 50]));
  out.box = { ...shapes()[1] };
  out.tray = {
    corner: shown(field("corner")),
    round: usable(action("round")),
    sides: shown(field("sides")),
    roundWords: words(action("round")),
    cornerEmpty: $(`${field("corner")} input`).getAttribute("placeholder"),
  };
  click(action("round"));
  await settle(1000);
  out.rounded = [shapes()[1].round, $(`${field("corner")} input`).value];
  type(`${field("corner")} input`, 5);
  await settle(1000);
  out.cornered = shapes()[1].round;
  type(`${field("corner")} input`, 50);
  await settle(1000);
  out.tooRound = [shapes()[1].round, outline().says];
  // Sharp at 0; empty is the widest, as Draw in Clay's Corner box reads it.
  type(`${field("corner")} input`, 0);
  await settle(1000);
  out.sharp = shapes()[1].round;
  type(`${field("corner")} input`, "");
  await settle(1000);
  out.widest = [shapes()[1].round, $(`${field("corner")} input`).value];

  // Mirror's menu closes on a click elsewhere.
  click(action("mirror"));
  out.mirrorMenuOpen = shown('#tessOutlineShapes [role="menu"]');
  click("#tessOutlineSays");
  out.mirrorMenuClosed = shown('#tessOutlineShapes [role="menu"]');
  // Mirror lays the chosen box's mirror image across the wall's middle.
  click(action("mirror"));
  out.mirrorMenu = shown('#tessOutlineShapes [role="menu"]');
  click('#tessOutlineShapes [data-tess-shape-mirror="across"]');
  await settle(1000);
  out.mirrored = {
    count: shapes().length, made: { ...shapes()[2] }, picked: outline().shapePicked,
  };
  // Its turn grip stands above it, as the box's own does.
  const copy = shapes()[2];
  press("pointermove", px([copy.x * 200, copy.y * 120]));
  space(true);
  press("pointermove", px([copy.x * 200, copy.y * 120]));
  const grip = $("#tessOutlineEdit .tess-shape-turn");
  const top = (copy.y + copy.h / 2) * 120;
  out.mirrorGripAbove = grip ? 120 - Number(grip.getAttribute("cy")) > top : null;
  space(false);

  // A polygon of five sides, aimed where it is dragged.
  click(tool("polygon"));
  out.polygonTray = shown(field("sides"));
  type(`${field("sides")} input`, 5);
  await drag(px([100, 30]), px([100, 45]));
  out.polygon = { ...shapes()[3] };
  out.polygonRound = words(action("round"));

  // Delete takes the chosen shape away; Undo brings it back, Redo again.
  await key("Delete");
  out.deleted = shapes().length;
  wall.undo();
  await settle(1000);
  out.undone = [shapes().length, shapes()[3] && shapes()[3].sides];
  wall.redo();
  await settle(1000);
  out.redone = shapes().length;
  // Undo steps back through every change to the shapes, the first ring last.
  const counted = [];
  while (wall.historyState().canUndo) {
    wall.undo();
    await settle(1000);
    counted.push(shapes().length);
  }
  out.allTheWayBack = counted;
  while (wall.historyState().canRedo) {
    wall.redo();
    await settle(1000);
  }
  out.allTheWayForward = shapes().length;
  out.final = { sent: sentShapes(), ok: wall.state().plan.ok };
  out.meshModeSaved = [meshModeSaved, localStorage.getItem("clayline-ui-state.v1")];
  const asked = requests.slice(askedBefore).map((request) => request.url.split("?")[0]);
  out.askedOf = [...new Set(asked)];
"""
    )
    wide, tall = out["wall"]
    assert [wide, tall] == [200, 120]
    assert out["strip"] == [
        ["Points", "true"],
        ["Ring", "false"],
        ["Box", "false"],
        ["Polygon", "false"],
    ]
    assert out["start"] == ["Start from▾", False]
    assert out["firstSent"] is False
    assert out["firstSays"].startswith("Click the line to add a point")
    assert out["ringTool"][0] == "ring" and out["ringTool"][2] == "true"
    assert out["ringTool"][1].startswith("Drag from the middle out for an oval")

    ring = out["ring"]
    assert ring["shapes"] == [
        {
            "kind": "oval",
            "x": pytest.approx(0.5),
            "y": pytest.approx(0.5),
            "w": pytest.approx(0.4),
            "h": pytest.approx(0.5),
            "turn": 0,
        }
    ]
    assert ring["sent"] == ring["shapes"]
    assert ring["picked"] == 0 and ring["steps"][0] >= 1 and ring["ok"] is True
    # At rest, the outline the tiles were cut by; the page's own joining
    # only while a shape is dragged.
    assert ring["drawn"] == 1 and ring["masked"] is False and ring["planned"] is True
    assert ring["says"].startswith("Delete takes the chosen shape away")

    assert out["frameAtOnce"] == 1
    assert out["frame"] == [1, 4, 1]
    assert out["moved"]["x"] == pytest.approx(0.6)
    assert out["moved"]["y"] == pytest.approx(70 / 120)
    resized = out["resized"]
    assert resized["w"] == pytest.approx(0.5) and resized["h"] == pytest.approx(70 / 120)
    assert resized["x"] == pytest.approx(0.65) and resized["y"] == pytest.approx(75 / 120)
    assert out["turned"]["turn"] == pytest.approx(90.0)
    assert out["turned"]["w"] == pytest.approx(0.5)
    assert out["frameGone"] == 0
    assert out["afterTurn"] == [out["turned"]]

    assert out["box"] == {
        "kind": "box",
        "round": 0,
        "x": pytest.approx(0.2),
        "y": pytest.approx(35 / 120),
        "w": pytest.approx(0.2),
        "h": pytest.approx(0.25),
        "turn": 0,
    }
    assert out["tray"] == {
        "corner": True,
        "round": True,
        "sides": False,
        "roundWords": "Round these 4 corners",
        "cornerEmpty": "Widest",
    }
    assert out["rounded"] == [1, "15"]
    assert out["cornered"] == pytest.approx(5 / 15, abs=1e-6)
    assert out["tooRound"][0] == 1
    assert out["tooRound"][1] == (
        "These corners can be 15 mm round at most, as far as the sides allow."
    )
    assert out["sharp"] == 0
    assert out["widest"] == [1, "15"]

    assert out["mirrorMenuOpen"] is True and out["mirrorMenuClosed"] is False
    assert out["mirrorMenu"] is True
    assert out["mirrorGripAbove"] is True
    mirrored = out["mirrored"]
    assert mirrored["count"] == 3 and mirrored["picked"] == 2
    assert mirrored["made"]["x"] == pytest.approx(0.8)
    # A box's mirror image is only turned the other way, so its turn grip
    # stays above it.
    assert mirrored["made"]["round"] == 1 and mirrored["made"]["turn"] == 0

    assert out["polygonTray"] is True
    polygon = out["polygon"]
    assert polygon["kind"] == "polygon" and polygon["sides"] == 5
    assert polygon["turn"] == pytest.approx(90.0)
    # Even-sided on the wall: as many millimetres across as up.
    assert polygon["w"] * wide == pytest.approx(polygon["h"] * tall)
    assert polygon["w"] * wide == pytest.approx(30.0)
    assert out["polygonRound"] == "Round these 5 corners"

    assert out["deleted"] == 3
    assert out["undone"] == [4, 5]
    assert out["redone"] == 3
    assert out["allTheWayForward"] == 3
    assert len(out["final"]["sent"]) == 3 and out["final"]["ok"] is True
    # Mesh Mode's saved settings are untouched, and only the wall was asked.
    # The wall keeps its own shrinkage record (tessellations_clay) in the
    # same store since the test bar arrived; that record is the wall's, so
    # it is set aside and everything Mesh Mode saved must be as it was.
    saved_before, saved_after = out["meshModeSaved"]
    assert json.loads(saved_before)["modes"]["tiles"]["bottomLayers"] == 3
    after = json.loads(saved_after)
    after["modes"].pop("tessellations_clay", None)
    assert after == json.loads(saved_before)
    assert all(url.startswith("/api/tessellations/") for url in out["askedOf"]), out["askedOf"]
    # Every change was one step: the delete, the polygon, the mirror, five
    # corners, the box, the turn, the resize, the move and the ring, then
    # choosing Drawn. Since 0.25.0 Undo covers everything on the wall
    # (requested 2026-12-09), so it goes on back through two of the wall's
    # own setup steps made before any shape.
    assert out["allTheWayBack"] == [4, 3, 2, 2, 2, 2, 2, 2, 1, 1, 1, 1, 0, 0, 0, 0]


def test_sides_typed_past_either_end_are_taken_to_that_end_and_the_line_says_so(
    scratch_home: Path,
) -> None:
    out = _page(
        r"""
  await smallWall(4, 2, 200);
  click(radio("drawn"));
  await settle(1000);
  click(tool("polygon"));
  await drag(px([100, 60]), px([100, 115]));
  out.planned = [wall.state().plan.ok, wall.state().plan.problems];
  const typed = [];
  for (const sides of [15, 2, 7]) {
    type(`${field("sides")} input`, sides);
    await settle(1000);
    typed.push([shapes()[0].sides, $(`${field("sides")} input`).value, outline().says]);
  }
  out.typed = typed;
"""
    )
    ends = "A polygon has three to twelve sides, as in Draw in Clay."
    assert out["typed"][0] == [12, "12", ends]
    assert out["typed"][1] == [3, "3", ends]
    assert out["typed"][2][:2] == [7, "7"] and out["typed"][2][2] != ends


def test_shapes_apart_make_a_wall_in_parts_and_start_from_starts_it_again(
    scratch_home: Path,
) -> None:
    out = _page(
        r"""
  await smallWall(4, 2, 200);
  // The point tiles grow around, placed in the Wall view, shows faintly in
  // the Outline view.
  click('input[name="tessTileSizes"][value="steps"]');
  await settle(1000);
  const grid = $("#tessWallGrid");
  const tap = (kind, x, y) => grid.dispatchEvent(
    new PointerEvent(kind, { bubbles: true, clientX: x, clientY: y, pointerId: 1, button: 0 }),
  );
  tap("pointerdown", 150, 75);
  tap("pointerup", 150, 75);
  grid.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: 150, clientY: 75 }));
  await settle(1000);
  out.point = jobs().at(-1).grow_point;
  click("#tessOutlineTab");
  await settle(1000);
  out.faintPlace = [
    $$("#tessOutlineEdit .tess-place-dot").length,
    $$("#tessOutlineEdit .tess-place-reach").length,
  ];

  // A shape made on the rectangle's outline cuts an opening there, and the
  // outline stays the rectangle (requested 2026-12-08); Undo takes it away.
  click(tool("box"));
  out.cutsOnly = [
    usable('input[name="tessOutlineCut"][value="adds"]'),
    $('input[name="tessOutlineCut"][value="cuts"]').checked,
  ];
  await drag(px([10, 10]), px([90, 110]));
  out.opening = {
    kind: outline().kind,
    openings: outline().openings.length,
    sent: (jobs().at(-1).openings || []).length,
    rectangle: $(radio("rectangle")).checked,
    hint: words("#tessOutlineHint"),
  };
  wall.undo();
  await settle(1000);
  out.openingUndone = [outline().openings.length, "openings" in jobs().at(-1)];
  // Drawn, a box added to it and its line taken away: the outline is the
  // box alone.
  click(radio("drawn"));
  await settle(1000);
  out.addsOnDrawn = [
    usable('input[name="tessOutlineCut"][value="adds"]'),
    $('input[name="tessOutlineCut"][value="adds"]').checked,
  ];
  click(tool("box"));
  await drag(px([10, 10]), px([90, 110]));
  await lineAway();
  out.first = {
    kind: outline().kind,
    points: outline().points,
    shapes: shapes().length,
    drawnChosen: $(radio("drawn")).checked,
    sent: [jobs().at(-1).outline, jobs().at(-1).outline_points],
    ok: wall.state().plan.ok,
    sizes: jobs().at(-1).tile_sizes,
  };
  // A ring apart from it: the wall is in two parts.
  click(tool("ring"));
  await drag(px([150, 60]), px([185, 100]));
  const plan = wall.state().plan;
  out.parts = {
    cut: outline().cut.parts.length,
    facts: plan.facts.outline_parts,
    ok: plan.ok,
    tiles: plan.facts.tiles,
  };
  // The Wall view draws both parts, and the shapes faintly.
  click("#tessWallTab");
  await settle(1000);
  out.wallView = {
    parts: $("#tessWallGrid .tess-outline-line").getAttribute("d").split("Z")
      .filter(Boolean).length,
    faint: $$("#tessWallGrid .tess-shape.is-faint").length,
  };

  // Start from an oval starts the whole outline again, its shapes too.
  click("#tessOutlineTab");
  await settle(1000);
  click("#tessOutlineStart");
  out.menu = [shown("#tessOutlineStartMenu"), $("#tessOutlineStart").getAttribute("aria-expanded")];
  out.thisOutline = usable("#tessOutlineCurrent");
  click("#tessOutlineOval");
  await settle(1000);
  out.started = {
    menu: shown("#tessOutlineStartMenu"),
    points: outline().points.length,
    shapes: outline().shapes,
    parts: outline().cut.parts.length,
    sent: "outline_shapes" in jobs().at(-1),
  };
  wall.undo();
  await settle(1000);
  out.undone = [outline().points, shapes().length];
  wall.redo();
  await settle(1000);

  // With a shape, the line of points can go whole.
  click(tool("ring"));
  await drag(px([100, 60]), px([130, 80]));
  click(tool("points"));
  const removed = [];
  while (outline().points) {
    const [x, y] = outline().points[0];
    await drag(px([x, y]));
    await key("Delete");
    removed.push(outline().points ? outline().points.length : 0);
    if (removed.length > 20) break;
  }
  out.lineGone = {
    removed,
    says: outline().says,
    sent: [jobs().at(-1).outline_points, (jobs().at(-1).outline_shapes || []).length],
    ok: wall.state().plan.ok,
  };
  // The last shape stays: an outline needs a line or a shape.
  await drag(px([100, 60]));
  out.lastPicked = outline().shapePicked;
  await key("Delete");
  out.lastStays = [shapes().length, outline().says];
  // Without a line, the words say how to bring one back.
  click(tool("ring"));
  click(tool("points"));
  out.shapesOnly = outline().says;
"""
    )
    assert out["point"] is not None
    assert out["faintPlace"] == [1, 1]
    assert out["cutsOnly"] == [False, True]
    assert out["opening"] == {
        "kind": "rectangle",
        "openings": 1,
        "sent": 1,
        "rectangle": True,
        "hint": "1 opening · shape it in the Outline view.",
    }
    assert out["openingUndone"] == [0, False]
    assert out["addsOnDrawn"] == [True, True]
    first = out["first"]
    assert first["kind"] == "drawn" and first["points"] is None and first["shapes"] == 1
    assert first["drawnChosen"] is True
    assert first["sent"] == ["drawn", []]
    assert first["ok"] is True and first["sizes"] == "steps"
    parts = out["parts"]
    assert parts["cut"] == 2 and parts["ok"] is True
    assert [part["across_fired"] for part in parts["facts"]] == [
        pytest.approx(10.0),
        pytest.approx(115.0, abs=0.05),
    ]
    assert sum(part["tiles"] for part in parts["facts"]) == parts["tiles"]
    assert out["wallView"] == {"parts": 2, "faint": 2}

    assert out["menu"] == [True, "true"]
    assert out["thisOutline"] is False
    started = out["started"]
    assert started["menu"] is False
    assert started["points"] == 12 and started["shapes"] is None
    assert started["parts"] == 1 and started["sent"] is False
    assert out["undone"] == [None, 2]

    line_gone = out["lineGone"]
    assert line_gone["removed"] == [11, 10, 9, 8, 7, 6, 5, 4, 3, 0]
    assert line_gone["says"] == (
        "The line of points is taken away, so the shapes make the outline. Undo brings it back."
    )
    assert line_gone["sent"] == [[], 1] and line_gone["ok"] is True
    assert out["lastPicked"] == 0
    assert out["lastStays"] == [
        1,
        "An outline needs a line of points or a shape, so this one stays.",
    ]
    assert out["shapesOnly"] == (
        "The shapes make the outline. Start from brings back a line of points to shape by hand."
    )


def test_a_hole_inside_a_ring_of_shapes_is_filled_as_the_tiles_fill_it(
    scratch_home: Path,
) -> None:
    out = _page(
        r"""
  await smallWall(4, 2, 200);
  click(radio("drawn"));
  await settle(1000);
  // Four boxes round a hole in the middle of the wall.
  click(tool("box"));
  await drag(px([20, 15]), px([180, 35]));
  await drag(px([20, 85]), px([180, 105]));
  await drag(px([20, 15]), px([45, 105]));
  await drag(px([155, 15]), px([180, 105]));
  await lineAway();
  const outside = () => $("#tessOutlineEdit .tess-outline-outside").getAttribute("d");
  const rings = (d) => d.split("Z").filter(Boolean).length;
  out.rest = {
    shapes: shapes().length,
    cut: outline().cut.parts.length,
    ok: wall.state().plan.ok,
    outside: rings(outside()),
    masked: Boolean($("#tessOutlineEdit mask")),
  };
  // While a shape is dragged, the page joins them itself.
  space(true);
  press("pointerdown", px([100, 25]));
  press("pointermove", px([100, 27]));
  press("pointermove", px([100, 29]));
  out.dragging = {
    masked: Boolean($("#tessOutlineEdit mask")),
    planned: Boolean($("#tessOutlineEdit .tess-outline-line.is-planned")),
  };
  press("pointerup", px([100, 29]));
  space(false);
  await settle(1000);
  out.after = {
    masked: Boolean($("#tessOutlineEdit mask")),
    outside: rings(outside()),
    ok: wall.state().plan.ok,
  };
"""
    )
    # One part, its hole filled: the greyed wall is the wall less one ring.
    assert out["rest"] == {"shapes": 4, "cut": 1, "ok": True, "outside": 2, "masked": False}
    assert out["dragging"] == {"masked": True, "planned": False}
    assert out["after"] == {"masked": False, "outside": 2, "ok": True}
