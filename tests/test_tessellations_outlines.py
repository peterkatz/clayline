"""Walls of any outline: an oval, the sculpture's own footprint, or one drawn
(requested 2026-12-07, docs/plan-wall-outlines.md).

Every tile is laid as on a wall of the rectangle's outline and then cut by the
outline: whole tiles stay whole, cut ones stand on a straight side of their
own, and slivers are joined to a neighbour or left out and named.  A wall of
the rectangle's outline is built exactly as before.
"""

from __future__ import annotations

import base64
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shapely
from fastapi.testclient import TestClient
from test_tessellations_api import PLAN, RAW, RELIEF, loaded
from test_wall_pattern import sliced_tile

from clayline import relief_tiles as rt
from clayline import shaped_tiles as st
from clayline import wall_outlines as wo
from clayline.webui.app import create_app


def wall(aspect: float = 400 / 600, **job: Any) -> rt.WallPlan:
    values: dict[str, Any] = {"wall_width_mm": 600.0, "columns": 6, "rows": 3, "design": "flat"}
    values.update(job)
    return rt.plan_wall(rt.blank_relief(aspect), rt.TileJob(**values))


def polygons(plan: rt.WallPlan) -> list[shapely.Polygon]:
    return [shapely.Polygon(tile.outline) for tile in plan.tiles]


def covered(plan: rt.WallPlan) -> tuple[float, float]:
    """The outline's area, and how much of it the tiles and the joints between
    them cover: each tile grown by half a gap, a hair more so neighbours meet."""

    outline = shapely.Polygon(plan.outline)
    grown = shapely.union_all(
        [shape.buffer(plan.joint / 2.0 + 1e-6, join_style="mitre") for shape in polygons(plan)]
    )
    return outline.area, grown.intersection(outline).area


def builds_every_piece(plan: rt.WallPlan) -> None:
    for tile in plan.tiles:
        mesh = rt.build_tile(plan, tile.row, tile.column)
        _length, rise = st.print_size(tile.edge, tile.box)
        span = mesh.vertices.max(axis=0) - mesh.vertices.min(axis=0)
        assert span[2] == pytest.approx(rise, abs=1e-6), tile.name


def inside_and_apart(plan: rt.WallPlan) -> None:
    outline = shapely.Polygon(plan.outline).buffer(1e-6)
    shapes = polygons(plan)
    for tile, shape in zip(plan.tiles, shapes, strict=True):
        assert shape.is_valid and outline.contains(shape), tile.name
    union = shapely.union_all(shapes)
    assert union.area == pytest.approx(sum(shape.area for shape in shapes), rel=1e-9)
    keys = [(tile.row, tile.column) for tile in plan.tiles]
    assert len(set(keys)) == len(keys)
    names = [tile.name for tile in plan.tiles]
    assert len(set(names)) == len(names)


# ------------------------------------------------------------- the rectangle


@pytest.mark.parametrize("design", ["cleat", "flat", "line"])
def test_the_rectangle_outline_builds_the_wall_exactly_as_before(design: str) -> None:
    before = wall(design=design)
    chosen = wall(design=design, outline="rectangle", outline_points=((0, 0), (5, 0), (5, 5)))
    assert before.tiles == chosen.tiles == ()
    assert chosen.outline is None
    facts = rt.wall_facts(chosen)
    assert json.dumps(facts, sort_keys=True) == json.dumps(rt.wall_facts(before), sort_keys=True)
    assert "outline" not in facts and "parts" not in facts
    one, two = rt.build_tile(before, 1, 2), rt.build_tile(chosen, 1, 2)
    assert rt.obj_text(one, title="t") == rt.obj_text(two, title="t")
    assert rt.file_stem(chosen) == rt.file_stem(before)


def test_a_job_sent_without_an_outline_is_a_rectangle_and_points_are_read_for_drawn_only() -> None:
    client = TestClient(create_app())
    relief = loaded(client)
    job = {"wall_width_mm": 160, "columns": 2, "rows": 2, "design": "flat"}
    plain = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": job}).json()
    sent = {**job, "outline": "rectangle", "outline_points": "anything", "outline_smooth": 3}
    same = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": sent}).json()
    assert plain["ok"] is same["ok"] is True
    assert "outline" not in plain and "outline" not in same
    assert plain["facts"] == same["facts"] and plain["tiles"] == same["tiles"]
    unknown = client.post(
        PLAN, json={"relief_id": relief["relief_id"], "job": {**job, "outline": "star"}}
    )
    assert unknown.status_code == 400
    broken = client.post(
        PLAN,
        json={
            "relief_id": relief["relief_id"],
            "job": {**job, "outline": "drawn", "outline_points": [[0, 0], [1]]},
        },
    )
    assert broken.status_code == 400


# --------------------------------------------------------------- ovals


@pytest.mark.parametrize(
    ("aspect", "width", "columns", "rows"),
    [(400 / 600, 600.0, 6, 3), (1.0, 450.0, 3, 3), (1.0, 300.0, 4, 4)],
    ids=["oval", "circle", "small-circle"],
)
def test_an_oval_or_circle_is_covered_exactly_by_its_tiles_and_joints(
    aspect: float, width: float, columns: int, rows: int
) -> None:
    plan = wall(aspect, wall_width_mm=width, columns=columns, rows=rows, outline="oval")
    assert plan.ok, plan.problems
    assert plan.left_out == ()
    inside_and_apart(plan)
    area, cover = covered(plan)
    perimeter = shapely.Polygon(plan.outline).length
    # Within a joint's width all round; in fact only each cut tip's last
    # coil-wide sliver is left bare.
    assert area - cover <= plan.joint * perimeter
    assert area - cover <= 0.001 * area
    # Ovals fill the wall: the outline touches all four edges.
    xs, ys = plan.outline[:, 0], plan.outline[:, 1]
    assert xs.min() == pytest.approx(0.0, abs=1e-9) and xs.max() == pytest.approx(plan.wall_w)
    assert ys.min() == pytest.approx(0.0, abs=1e-9) and ys.max() == pytest.approx(plan.wall_h)
    if aspect == 1.0:
        assert plan.wall_w == pytest.approx(plan.wall_h)
    for tile in plan.tiles:
        assert tile.part is (tile.cut_from is not None)
    facts = rt.wall_facts(plan)
    assert facts["outline"] == "oval"
    assert facts["parts"] == sum(tile.part for tile in plan.tiles) > 0
    assert facts["tiles"] == len(plan.tiles)


def test_every_piece_of_an_oval_wall_builds_and_slices_one_ring_a_layer() -> None:
    plan = wall(outline="oval")
    assert plan.ok, plan.problems
    builds_every_piece(plan)
    cut = [tile for tile in plan.tiles if tile.part]
    # Two pieces standing on different edges, sliced as Mesh Mode slices them.
    picked = {tile.edge: tile for tile in cut}
    for tile in list(picked.values())[:2]:
        layers = sliced_tile(plan, tile.row, tile.column).layers
        assert len(layers) > 4, tile.name
        assert all(len(layer.rings) == 1 for layer in layers), tile.name


def test_every_cut_piece_steps_out_within_the_lean_and_stands_on_a_flat() -> None:
    plan = wall(1.0, wall_width_mm=450.0, columns=3, rows=3, outline="oval")
    reach = st.lean_reach(plan.job)
    for tile in plan.tiles:
        found = wo.standing(tile.outline, tile.edge, plan.job, (1e9, 1e9))
        assert found is not None, tile.name
        assert found.outline == tile.outline
        points = np.asarray(tile.outline)
        along, rise = st.to_print(tile.edge, tile.box, points[:, 0], points[:, 1])
        levels = np.unique(np.concatenate((rise, np.arange(0.0, rise.max(), 0.5))))
        low, high = st.chords(np.column_stack((along, rise)), levels)
        steps = np.diff(levels)
        out = np.maximum(-np.diff(low), np.diff(high)) * plan.job.layer_mm / steps
        assert out.max() <= reach + 1e-9, tile.name
        # The last layer of a cut tip is still a short loop, never under a coil.
        assert (high - low).min() >= plan.job.coil_mm - 1e-6, tile.name


# ------------------------------------------------------- joined and left out


def test_a_sliver_is_joined_to_the_tile_beside_it_and_named() -> None:
    # 4 mm of the third column is inside the outline: too low to stand on any
    # edge, so it joins the second column's tile across the gap.
    height = 100.0
    pitch = (300.0 + 3.0) / 3
    reach = 2 * pitch + 4.0
    points = ((0.0, 0.0), (reach, 0.0), (reach, height), (0.0, height))
    plan = wall(
        height / 300.0,
        wall_width_mm=300.0,
        columns=3,
        rows=1,
        outline="drawn",
        outline_points=points,
    )
    assert plan.ok, plan.problems
    assert plan.joined == ("r01c03",)
    names = [tile.name for tile in plan.tiles]
    assert names == ["r01c01", "r01c02"]
    second = plan.tile_at(0, 1)
    assert second.part and second.box[2] == pytest.approx(plan.tile_w + plan.joint + 4.0)
    assert any(
        "r01c03 at the outline could not stand to print alone, so it is joined to the tile "
        "beside it." in words
        for words in plan.warnings
    )
    assert rt.wall_facts(plan)["joined"] == ["r01c03"]
    builds_every_piece(plan)


def test_a_piece_no_join_rescues_is_left_out_and_named() -> None:
    job = rt.TileJob(wall_width_mm=300.0, columns=3, rows=1, design="flat")
    tiles = (
        rt.Tile("r01c01", 0, 0, ((0, 0), (100, 0), (100, 100), (0, 100)), "left"),
        rt.Tile("r01c03", 0, 2, ((200, 0), (300, 0), (300, 100), (200, 100)), "left"),
    )
    # The first tile whole, and a corner of the far one too small to stand,
    # reached by a strip above the tiles that runs through none of them.
    outline = np.array(
        [(-1, -1), (101, -1), (101, 103), (285, 103), (300, 88), (305, 88), (305, 106), (-1, 106)],
        dtype=float,
    )
    cut = wo.cut_wall(job, tiles, outline, joint=3.0, grow=1.0, bed=(330.0, 710.0))
    assert [tile.name for tile in cut.tiles] == ["r01c01"]
    assert not cut.tiles[0].part
    assert cut.left_out == ("r01c03",)
    assert (
        "The piece r01c03 at the outline is too small to print, even joined to a tile beside "
        "it, so it is left out." in cut.warnings
    )


def test_an_outline_that_leaves_no_tile_says_so() -> None:
    plan = wall(
        1.0,
        wall_width_mm=100.0,
        columns=1,
        rows=1,
        outline="drawn",
        outline_points=((2, 2), (12, 2), (2, 12)),
    )
    assert not plan.ok
    assert plan.problems == (
        "No piece inside the outline is big enough to print. Make the outline bigger.",
    )
    assert plan.tiles == () and plan.left_out == ("r01c01",)
    # A big circle in one tile is no small piece: it has no straight side to
    # stand on, and more tiles, not a bigger outline, bring it back.
    circle = wall(1.0, wall_width_mm=300.0, columns=1, rows=1, outline="oval")
    assert circle.problems == (
        "No piece inside the outline has a side it can stand on to print. More tiles "
        "across and up give the pieces straight sides to stand on.",
    )
    assert circle.warnings == (
        "The piece r01c01 at the outline has no side it can stand on to print, even joined "
        "to a tile beside it, so it is left out.",
    )
    assert wall(1.0, wall_width_mm=300.0, columns=2, rows=2, outline="oval").ok


# ------------------------------------------------------------- drawn outlines


def star(count: int, outer: float, inner: float, middle: tuple[float, float]) -> tuple:
    points = []
    for index in range(2 * count):
        radius = outer if index % 2 == 0 else inner
        angle = math.pi / 2 + index * math.pi / count
        points.append((middle[0] + radius * math.cos(angle), middle[1] + radius * math.sin(angle)))
    return tuple(points)


def test_a_drawn_star_is_cut_into_pieces_that_all_print() -> None:
    points = star(5, 290.0, 150.0, (300.0, 300.0))
    plan = wall(1.0, columns=4, rows=4, outline="drawn", outline_points=points)
    assert plan.ok, plan.problems
    inside_and_apart(plan)
    builds_every_piece(plan)
    area, cover = covered(plan)
    # What is not covered is named: pieces left out, and each tip's last coil.
    left_out = len(plan.left_out)
    assert area - cover <= 0.02 * area or left_out > 0
    every = {tile.name for tile in plan.tiles} | set(plan.left_out) | set(plan.joined)
    assert {name.split("-")[0] for name in every} <= {
        f"r{row:02d}c{column:02d}" for row in range(1, 5) for column in range(1, 5)
    }


def test_a_smooth_drawn_outline_passes_through_its_points() -> None:
    points = np.array([(100.0, 100.0), (500.0, 80.0), (520.0, 330.0), (90.0, 300.0)])
    curve = wo.smooth_points(points)
    for point in points:
        assert np.min(np.hypot(*(curve - point).T)) < 1e-9
    plan = wall(outline="drawn", outline_points=tuple(map(tuple, points)), outline_smooth=True)
    assert plan.ok, plan.problems
    assert len(plan.outline) > 4 * len(points)
    builds_every_piece(plan)


def test_a_drawn_outline_that_crosses_itself_is_a_problem_in_plain_words() -> None:
    plan = wall(outline="drawn", outline_points=((0, 0), (600, 400), (600, 0), (0, 400)))
    assert not plan.ok
    assert plan.problems == (
        "The drawn outline crosses itself. Move a point so the line goes round once.",
    )


# ------------------------------------------------------------ the relief's own


def oval_relief_obj(width: float = 120.0, height: float = 80.0) -> bytes:
    """A flat-backed oval slab, domed on its face: its footprint is an oval."""

    rings, around = 6, 48
    lines = ["v 0 0 0"]  # the back's middle
    for k in range(1, rings + 1):
        share = k / rings
        for i in range(around):
            turn = 2.0 * math.pi * i / around
            lines.append(
                f"v {width / 2 * share * math.cos(turn):.5f} "
                f"{height / 2 * share * math.sin(turn):.5f} 0"
            )
    face = len(lines) + 1
    lines.append("v 0 0 9")  # the face's middle
    for k in range(1, rings + 1):
        share = k / rings
        for i in range(around):
            turn = 2.0 * math.pi * i / around
            z = 3.0 + 6.0 * (1.0 - share * share)
            lines.append(
                f"v {width / 2 * share * math.cos(turn):.5f} "
                f"{height / 2 * share * math.sin(turn):.5f} {z:.5f}"
            )

    def ring(start: int, k: int, i: int) -> int:
        return start + 1 + (k - 1) * around + (i % around)

    faces = []
    for start, up in ((1, False), (face, True)):
        for i in range(around):
            a, b = ring(start, 1, i), ring(start, 1, i + 1)
            faces.append((start, a, b) if up else (start, b, a))
            for k in range(1, rings):
                a, b = ring(start, k, i), ring(start, k, i + 1)
                c, d = ring(start, k + 1, i + 1), ring(start, k + 1, i)
                faces += [(a, b, c), (a, c, d)] if up else [(a, c, b), (a, d, c)]
    for i in range(around):
        a, b = ring(1, rings, i), ring(1, rings, i + 1)
        c, d = ring(face, rings, i + 1), ring(face, rings, i)
        faces += [(a, b, c), (a, c, d)]
    lines += [f"f {a} {b} {c}" for a, b, c in faces]
    return ("\n".join(lines) + "\n").encode("ascii")


def test_follow_the_relief_cuts_the_wall_to_the_models_own_oval(tmp_path: Path) -> None:
    path = tmp_path / "oval.obj"
    path.write_bytes(oval_relief_obj())
    relief = rt.relief_from_mesh(path)
    assert relief.facts["flat_back"] is True
    shares = np.asarray(relief.facts["footprint"])
    assert shares.min() >= 0.0 and shares.max() <= 1.0
    footprint = shapely.Polygon(shares)
    # An oval covers a quarter turn of its box: pi / 4.
    assert footprint.area == pytest.approx(math.pi / 4.0, abs=0.03)
    job = rt.TileJob(wall_width_mm=480.0, columns=4, rows=3, design="flat", outline="relief")
    plan = rt.plan_wall(relief, job)
    assert plan.ok, plan.problems
    assert shapely.Polygon(plan.outline).area == pytest.approx(
        math.pi / 4.0 * plan.wall_w * plan.wall_h, rel=0.04
    )
    inside_and_apart(plan)
    builds_every_piece(plan)


def test_follow_the_relief_is_offered_only_for_a_footprint_that_is_not_its_box(
    tmp_path: Path,
) -> None:
    client = TestClient(create_app())
    boxed = loaded(client)
    assert boxed["footprint"] is None
    oval = client.post(
        RELIEF, params={"filename": "oval.obj"}, content=oval_relief_obj(), headers=RAW
    ).json()
    assert len(oval["footprint"]) >= 8
    job = {"wall_width_mm": 480, "columns": 4, "rows": 3, "design": "flat", "outline": "relief"}
    planned = client.post(PLAN, json={"relief_id": oval["relief_id"], "job": job}).json()
    assert planned["ok"] is True, planned["problems"]
    assert planned["outline"]["kind"] == "relief"
    assert planned["folder_name"].startswith("oval-rectangles-")
    refused = client.post(PLAN, json={"relief_id": boxed["relief_id"], "job": job}).json()
    assert refused["ok"] is False
    assert refused["problems"] == [
        "Follow the relief follows a 3D model whose back is not a rectangle. "
        "Choose another outline for this relief."
    ]
    picture = rt.blank_relief(1.0)
    assert picture.facts.get("footprint") is None


# --------------------------------------------------- hangers, lines, steps, shapes


@pytest.mark.parametrize(
    "more",
    [{}, {"stand_on": "right"}, {"design": "ledge"}],
    ids=["cleat-left", "cleat-right", "ledge"],
)
def test_an_oval_hanger_wall_keeps_the_groove_where_a_piece_holds_it(more: dict) -> None:
    plan = wall(**{"outline": "oval", "design": "cleat", **more})
    assert plan.ok, plan.problems
    design = plan.job.design
    assert design == more.get("design", "cleat")
    kept = [tile for tile in plan.tiles if tile.part and wo.piece_groove(plan, tile) is not None]
    bare = [tile for tile in plan.tiles if tile.part and wo.piece_groove(plan, tile) is None]
    assert kept and bare
    note = [words for words in plan.warnings if f"too short for a {design}" in words]
    assert len(note) == 1 and "at the outline" in note[0]
    for tile in bare[:4]:
        assert tile.name in note[0]
    tops = rt.wall_facts(plan)["rail"]["top_edges_fired"]
    for tile in kept:
        # The groove is laid round the rail behind its row: the rail's top
        # edge is inside the groove, as on the row's whole tiles.
        groove = wo.piece_groove(plan, tile)
        top = tops[tile.row] * plan.grow
        assert groove[:, 0].min() < top < groove[:, 0].max(), tile.name
    whole = next(tile for tile in plan.tiles if not tile.part)
    deepest = float(plan.back[:, 1].max())
    for tile in (whole, *kept, *bare):
        mesh = rt.build_tile(plan, tile.row, tile.column)
        # Only a back round a groove reaches the groove's depth; the face
        # stands further out than that.
        grooved = bool(np.isclose(mesh.vertices[:, 1], deepest).any())
        assert grooved is (tile is whole or tile in kept), tile.name


def test_tiles_in_steps_with_a_cleat_inside_an_oval_hang_on_rails_of_their_own() -> None:
    plan = wall(
        outline="oval", design="cleat", tile_sizes="steps", grow_point=(0.5, 0.5, 0.3), sizes=2
    )
    assert plan.ok, plan.problems
    builds_every_piece(plan)
    pieces = rt.wall_facts(plan)["rail"]["pieces"]
    listed = {piece["tile"] for piece in pieces}
    for tile in plan.tiles:
        if tile.cut_from is not None and wo.piece_groove(plan, tile) is None:
            assert tile.name not in listed
    assert listed


def test_tiles_in_steps_too_short_for_a_cleat_are_counted_as_the_outline_cut_them() -> None:
    plan = wall(
        rows=4, outline="oval", design="cleat", tile_sizes="steps", grow_point=(0.2, 0.5, 0.3)
    )
    assert plan.ok, plan.problems
    flat = [words for words in plan.warnings if "are flat for now" in words]
    assert len(flat) == 1, plan.warnings
    short = {size for size, back in enumerate(plan.backs) if back is None}
    count = sum(1 for tile in plan.tiles if tile.size in short)
    # The wall's own tiles, cut by the oval, never the grid it was laid on.
    assert 0 < count < len(plan.tiles)
    assert f"the {count:,} smaller tiles" in flat[0]


def slab_obj(edge: list[tuple[float, float]]) -> str:
    """A flat-backed slab over a convex footprint, 10 deep with a low dome."""

    count = len(edge)
    middle = (sum(x for x, _ in edge) / count, sum(y for _, y in edge) / count)
    lines = [f"v {middle[0]} {middle[1]} 0", *(f"v {x} {y} 0" for x, y in edge)]
    lines += [f"v {middle[0]} {middle[1]} 13", *(f"v {x} {y} 10" for x, y in edge)]
    for i in range(count):
        a, b = 2 + i, 2 + (i + 1) % count
        fa, fb = count + 3 + i, count + 3 + (i + 1) % count
        lines += [f"f 1 {b} {a}", f"f {count + 2} {fa} {fb}", f"f {a} {b} {fb}", f"f {a} {fb} {fa}"]
    return "\n".join(lines) + "\n"


def test_the_sculptures_outline_is_eased_whichever_way_it_faces(tmp_path: Path) -> None:
    # A right-angled slab, its right angle at the bottom left as it is drawn.
    corners = [(0.0, 0.0), (120.0, 0.0), (0.0, 80.0)]
    edge = [
        (a[0] + (b[0] - a[0]) * k / 12, a[1] + (b[1] - a[1]) * k / 12)
        for a, b in zip(corners, corners[1:] + corners[:1], strict=True)
        for k in range(12)
    ]
    path = tmp_path / "corner.obj"
    path.write_text(slab_obj(edge))
    # Which corners of its box the slab covers, as each way of facing it shows it.
    corners_seen = {
        (False, 0): {"bottom left", "bottom right", "top left"},
        (True, 0): {"bottom left", "bottom right", "top right"},
        (False, 1): {"bottom left", "bottom right", "top right"},
    }
    # Each well clear of the slab's long slanted side, whichever way it faces.
    places = {
        "bottom left": (0.15, 0.05),
        "bottom right": (0.85, 0.05),
        "top left": (0.05, 0.85),
        "top right": (0.9, 0.8),
    }
    for (flip, turns), covering in corners_seen.items():
        relief = rt.relief_from_mesh(path, flip=flip, turns=turns)
        shares = np.asarray(relief.facts["footprint"])
        # Eased to its three corners, give or take one, never left in steps.
        assert 3 <= len(shares) <= 5, (flip, turns, len(shares))
        # It reaches its box's edges.
        assert shares.min(axis=0) == pytest.approx([0.0, 0.0], abs=0.01)
        assert shares.max(axis=0) == pytest.approx([1.0, 1.0], abs=0.01)
        footprint = shapely.Polygon(shares)
        for name, (u, v) in places.items():
            inside = footprint.contains(shapely.Point(u, v))
            assert inside is (name in covering), (flip, turns, name)
        # And the relief stands where the outline is.
        heights = np.asarray(relief.heights)
        rows, columns = heights.shape
        for name, (u, v) in places.items():
            raised = bool(heights[int(rows * v), int(columns * u)] > 0.0)
            assert raised is (name in covering), (flip, turns, name)


def test_a_plaque_with_rounded_corners_is_offered_its_own_outline(tmp_path: Path) -> None:
    def rounded(radius: float) -> list[tuple[float, float]]:
        edge = []
        for (cx, cy), start in (
            ((120.0 - radius, radius), -90.0),
            ((120.0 - radius, 80.0 - radius), 0.0),
            ((radius, 80.0 - radius), 90.0),
            ((radius, radius), 180.0),
        ):
            for k in range(9):
                turn = math.radians(start + 90.0 * k / 8)
                edge.append((cx + radius * math.cos(turn), cy + radius * math.sin(turn)))
        return edge

    path = tmp_path / "plaque.obj"
    # Corners rounded by 6 mm on a plaque 120 by 80: not its rectangle.
    path.write_text(slab_obj(rounded(6.0)))
    shares = rt.relief_from_mesh(path).facts["footprint"]
    assert shares is not None and len(shares) > 4
    footprint = shapely.Polygon(shares)
    assert not footprint.contains(shapely.Point(0.005, 0.005))
    assert footprint.contains(shapely.Point(0.5, 0.005))
    # Square corners: its rectangle, and Follow the relief is not offered.
    path.write_text(slab_obj([(0.0, 0.0), (120.0, 0.0), (120.0, 80.0), (0.0, 80.0)]))
    assert rt.relief_from_mesh(path).facts["footprint"] is None


def test_hexagons_with_a_cleat_inside_an_oval_list_each_rows_rail() -> None:
    plan = wall(1.0, outline="oval", design="cleat", shape="hexagon", columns=6, rows=6)
    assert plan.ok, plan.problems
    assert plan.job.design == "cleat"
    tops = rt.wall_facts(plan)["rail"]["top_edges_fired"]
    for tile in plan.tiles:
        if tile.cut_from is not None and wo.piece_groove(plan, tile) is not None:
            groove = wo.piece_groove(plan, tile)
            top = tops[tile.row] * plan.grow
            assert groove[:, 0].min() < top < groove[:, 0].max(), tile.name
    builds_every_piece(plan)


def test_an_oval_wall_with_a_weave_plans_its_picture_and_clay() -> None:
    from test_tessellations_api import woven

    client = TestClient(create_app())
    body = {
        "blank": {"height_mm": 400},
        "job": {"wall_width_mm": 600, "columns": 6, "rows": 3, "design": "flat", "outline": "oval"},
        "pattern": woven(),
        "picture": True,
    }
    planned = client.post(PLAN, json=body).json()
    assert planned["ok"] is True, planned["problems"]
    assert planned["picture"] and planned["clay"] is not None
    assert planned["clay"]["tiles"] == len(planned["tiles"]) == planned["facts"]["tiles"]
    assert planned["outline"]["kind"] == "oval"
    # Fired, filling the wall's 600 by 400.
    points = np.asarray(planned["outline"]["points_mm"])
    assert points.min(axis=0) == pytest.approx([0.0, 0.0], abs=1e-6)
    assert points.max(axis=0) == pytest.approx([600.0, 400.0])


def test_an_oval_and_a_hexagon_circle_save_a_print_file_for_every_piece(tmp_path: Path) -> None:
    from test_wall_clay import asked_with, print_of, saved, wall_payload

    from clayline.webui import tessellations_work as tw
    from clayline.webui.app import wall_tile_print_file

    studio = tw.Tessellations(print_file=wall_tile_print_file)
    asked = asked_with(None)
    for number, job in enumerate(
        (
            {"wall_width_mm": 300, "columns": 3, "rows": 3, "design": "flat", "outline": "oval"},
            {
                "wall_width_mm": 300,
                "columns": 4,
                "rows": 4,
                "design": "flat",
                "outline": "oval",
                "shape": "hexagon",
            },
        )
    ):
        payload = wall_payload(job, None, height=300.0)
        planned = studio.plan({**payload, "print": print_of(asked)})
        assert planned["ok"] is True, planned["problems"]
        status = saved(studio, payload, asked, tmp_path / str(number))
        assert status["state"] == "finished", status
        assert status["print_files"]["made"] == len(planned["tiles"])
        assert status["print_files"]["without"] == []


def test_an_oval_one_line_wall_builds_every_piece() -> None:
    plan = wall(outline="oval", design="line")
    assert plan.ok, plan.problems
    builds_every_piece(plan)


def test_tiles_in_steps_inside_an_oval_keep_their_sizes_and_all_print() -> None:
    plan = wall(
        outline="oval",
        tile_sizes="steps",
        grow_point=(0.5, 0.5, 0.3),
        sizes=2,
    )
    assert plan.ok, plan.problems
    assert {tile.size for tile in plan.tiles} == {0, 1}
    assert any(tile.part for tile in plan.tiles)
    inside_and_apart(plan)
    builds_every_piece(plan)
    assert rt.wall_facts(plan)["outline"] == "oval"


@pytest.mark.parametrize(
    "shape",
    [
        {"shape": "brick"},
        {"shape": "triangle", "stand_on": "bottom"},
        {"shape": "hexagon", "columns": 6, "rows": 6},
        {"shape": "diamond", "stand_on": "bottom", "columns": 5, "rows": 4},
        {"shape": "diamond", "diamond_kind": "wide", "columns": 4, "rows": 6},
        {"shape": "fish_scale", "columns": 5, "rows": 5},
    ],
    ids=["bricks", "triangles", "hexagons", "diamonds", "wide-diamonds", "fish-scales"],
)
def test_every_shape_works_inside_an_oval(shape: dict[str, Any]) -> None:
    plan = wall(1.0, **{"outline": "oval", **shape})
    assert plan.ok, plan.problems
    inside_and_apart(plan)
    builds_every_piece(plan)
    area, cover = covered(plan)
    assert area - cover <= 0.01 * area or plan.left_out


def test_the_sheet_names_the_outline_draws_it_and_says_where_pieces_stand() -> None:
    plan = wall(outline="oval")
    look = rt.wall_look(plan)
    picture = rt.png_bytes(rt.shaded(look["surface"], look["cell"], look["lines"]))
    sheet = rt.tile_sheet_html(plan, look, picture)
    assert "cut to an oval, with 14 part tiles at the outline" in sheet
    # Names are the whole wall's, so a row the oval cuts short starts past c01.
    assert "Each tile keeps the name of its place on the whole wall" in sheet
    bricks = wall(0.75, wall_width_mm=400.0, columns=4, rows=4, shape="brick", outline="oval")
    assert any(tile.name == "r04c02" and tile.column == 0 for tile in bricks.tiles)
    assert '<svg class="outline"' in sheet and "<polygon points=" in sheet
    assert "part bricks" not in sheet
    for tile in plan.tiles:
        if tile.edge != plan.job.stand_on:
            assert f"<b>{tile.name}</b>" in sheet
    assert f"so <b>{plan.tiles[0].name}</b> is the bottom left tile" in sheet


# ------------------------------------------------------------- the page


@pytest.fixture
def scratch_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The potter's home folder, a scratch one: the panel starts with a folder
    inside it, and nothing is saved into it here."""

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    return home


def _page(body: str, **constants: Any) -> dict[str, Any]:
    from test_tessellations_page import _run

    return _run(_OUTLINE_PAGE + body, **constants)


# Where a wall's place lands on the Outline view, which stands in a box 300
# wide and 150 tall in the page rig whatever the wall's own shape.
_OUTLINE_PAGE = r"""
  const edit = () => $("#tessOutlineEdit");
  const size = () => wall.state().plan.facts.wall_fired;
  const px = ([x, y]) => {
    const [wide, tall] = size();
    return [(x / wide) * 300, (1 - y / tall) * 150];
  };
  const press = (kind, [x, y], more = {}) => edit().dispatchEvent(
    new MouseEvent(kind, { bubbles: true, clientX: x, clientY: y, ...more }),
  );
  const drag = async (from, to) => {
    press("pointerdown", from);
    if (to) press("pointermove", to);
    press("pointerup", to || from);
    await settle(1000);
  };
  const key = async (name) => {
    edit().dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, key: name }));
    await settle(1000);
  };
  const outline = () => wall.state().outline;
  const radio = (kind) => `input[name="tessOutline"][value="${kind}"]`;
"""


def test_the_outline_view_adds_moves_and_takes_away_points_and_undo_steps_back(
    scratch_home: Path,
) -> None:
    out = _page(
        r"""
  await smallWall(4, 2, 200);
  out.follow = [usable(radio("relief")), $(radio("relief")).closest("label").getAttribute("title")];
  out.rectangle = Object.keys(jobs().at(-1)).filter((name) => name.startsWith("outline"));
  out.rectangleHint = shown("#tessOutlineHint");

  click(radio("oval"));
  await settle(1000);
  out.oval = {
    sent: jobs().at(-1).outline,
    points: "outline_points" in jobs().at(-1),
    ok: wall.state().plan.ok,
    cut: outline().cut.kind,
    hint: words("#tessOutlineHint"),
    greyed: Boolean($("#tessWallGrid .tess-outline-outside")),
    line: Boolean($("#tessWallGrid .tess-outline-line")),
  };

  // Drawn starts from the oval the wall had, and opens the Outline view.
  click(radio("drawn"));
  await settle(1000);
  out.drawn = {
    look: wall.state().look,
    shown: shown("#tessOutlineState"),
    tab: $("#tessOutlineTab").getAttribute("aria-selected"),
    points: outline().points.length,
    smooth: outline().smooth,
    sent: ["outline", "outline_points", "outline_smooth"].map((name) => jobs().at(-1)[name])
      .map((value) => (Array.isArray(value) ? value.length : value)),
    ok: wall.state().plan.ok,
    handles: $$("#tessOutlineEdit .tess-outline-point").length,
    says: outline().says,
    steps: outline().steps,
    canUndo: wall.historyState().canUndo,
  };

  // Straight lines, so a press halfway between two points is on the line.
  toggle("#tessOutlineSmooth", false);
  await settle(1000);
  out.straight = [outline().smooth, jobs().at(-1).outline_smooth, outline().steps];

  // A press on the line adds a point there, and dragging it moves it: one step.
  let points = outline().points;
  const half = [(points[0][0] + points[1][0]) / 2, (points[0][1] + points[1][1]) / 2];
  await drag(px(half), [250, 40]);
  out.added = {
    count: outline().points.length,
    point: outline().points[1],
    picked: outline().picked,
    steps: outline().steps,
    sent: jobs().at(-1).outline_points[1],
  };

  // A press away from the line and every point does nothing.
  const asked = jobs().length;
  await drag([150, 75]);
  out.missed = [outline().points.length, jobs().length - asked, outline().picked];

  // Double-click takes a point away.
  points = outline().points;
  press("dblclick", px(points[5]));
  await settle(1000);
  out.doubled = [outline().points.length, outline().steps];

  // Delete takes the picked point away.
  points = outline().points;
  await drag(px(points[2]));
  out.picked = [outline().picked, outline().steps];
  await key("Delete");
  out.deleted = [outline().points.length, outline().steps, jobs().at(-1).outline_points.length];

  // Undo steps back through each change, and Redo forward again.
  out.undone = [];
  for (let step = 0; step < 3; step += 1) {
    wall.undo();
    await settle(1000);
    const sent = jobs().at(-1).outline_points.length;
    out.undone.push([outline().points.length, outline().smooth, sent]);
  }
  wall.redo();
  await settle(1000);
  out.redone = [outline().points.length, outline().steps];

  // A line that crosses itself is said where it is drawn, which stays.
  points = outline().points;
  await drag(px(points[0]), [1, 12.5]);
  out.crossed = {
    ok: wall.state().plan.ok,
    problems: wall.state().plan.problems,
    says: outline().says,
    shown: shown("#tessOutlineState"),
  };
  wall.undo();
  await settle(1000);
  out.fixed = [wall.state().plan.ok, outline().says];

  // Undo reaches the outline from the Wall view too: everything on the wall
  // is one history (requested 2026-12-09).
  click("#tessWallTab");
  await settle(1000);
  out.away = [wall.historyState().canUndo, wall.undo(), outline().points.length];

  // Back to the rectangle, and a drawn outline started from its corners.
  click("#tessOutlineTab");
  await settle(1000);
  click(radio("rectangle"));
  await settle(1000);
  out.rectangleAgain = Object.keys(jobs().at(-1)).filter((name) => name.startsWith("outline"));
  click("#tessOutlineCurrent");
  await settle(1000);
  out.corners = [outline().kind, outline().points, outline().smooth];

  // Three points stay at least.
  await drag(px(outline().points[0]));
  await key("Delete");
  points = outline().points;
  await drag(px(points[0]));
  await key("Delete");
  out.fewest = [outline().points.length, outline().says];
"""
    )
    assert out["follow"] == [
        False,
        "This model's back fills its whole rectangle, so its outline is the Rectangle's. "
        "A model whose back is another shape can follow it.",
    ]
    # A wall of the rectangle's outline is asked for as before outlines came.
    assert out["rectangle"] == []
    assert out["rectangleHint"] is False
    assert out["oval"] == {
        "sent": "oval",
        "points": False,
        "ok": True,
        "cut": "oval",
        "hint": "The tiles the oval cuts print as part tiles, each standing on a straight side.",
        "greyed": True,
        "line": True,
    }
    drawn = out["drawn"]
    assert drawn["look"] == "outline" and drawn["shown"] is True and drawn["tab"] == "true"
    assert drawn["points"] == 12 and drawn["smooth"] is True
    assert drawn["sent"] == ["drawn", 12, True]
    assert drawn["ok"] is True
    assert drawn["handles"] == 12
    assert drawn["says"].startswith("Click the line to add a point")
    # Oval, then Drawn: two steps.
    assert drawn["steps"] == [2, 0] and drawn["canUndo"] is True
    assert out["straight"] == [False, False, [3, 0]]
    added = out["added"]
    assert added["count"] == 13 and added["picked"] == 1
    assert added["point"] == pytest.approx([250 / 300 * 200, (1 - 40 / 150) * 120])
    assert added["sent"] == pytest.approx(added["point"])
    assert added["steps"] == [4, 0]
    assert out["missed"] == [13, 0, None]
    assert out["doubled"] == [12, [5, 0]]
    assert out["picked"] == [2, [5, 0]]
    assert out["deleted"] == [11, [6, 0], 11]
    assert out["undone"] == [[12, False, 12], [13, False, 13], [12, False, 12]]
    assert out["redone"] == [13, [4, 2]]
    crossed = out["crossed"]
    assert crossed["ok"] is False and crossed["shown"] is True
    crossing = "The drawn outline crosses itself. Move a point so the line goes round once."
    assert crossing in crossed["problems"]
    assert crossing in crossed["says"]
    assert out["fixed"][0] is True and out["fixed"][1].startswith("Click the line")
    assert out["away"] == [True, True, 12]
    assert out["rectangleAgain"] == []
    kind, corners, smooth = out["corners"]
    assert kind == "drawn" and smooth is False
    assert np.allclose(corners, [[0, 0], [200, 0], [200, 120], [0, 120]])
    assert out["fewest"] == [3, "An outline needs three points at least, so this one stays."]


# A filled L with no line round it, on a white page: wide at the bottom once
# the SVG's downward y is turned up the wall.
_SVG_PAGE = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="50mm" viewBox="0 0 100 50">'
)
_L_SVG = (
    _SVG_PAGE
    + """
  <rect x="0" y="0" width="100" height="50" fill="#ffffff"/>
  <polygon points="10,5 60,5 60,30 90,30 90,45 10,45" fill="#000"/>
</svg>"""
)
_OPEN_SVG = (
    _SVG_PAGE
    + """
  <polyline points="0,0 50,40 90,10" stroke="#000" fill="none"/>
</svg>"""
)


def test_an_svg_shape_becomes_the_drawn_outline_scaled_to_the_wall(scratch_home: Path) -> None:
    out = _page(
        r"""
  await smallWall(4, 2, 200);
  click("#tessOutlineTab");
  await settle(1000);
  const input = $("#tessOutlineSvgInput");
  const load = async (text, name) => {
    click("#tessOutlineSvgButton");
    out.marker = document.body.dataset.claylineFileRequest;
    input.files = [new File([text], name)];
    input.dispatchEvent(new Event("change", { bubbles: true }));
    await settle(1000);
  };
  await load(L_SVG, "shape.svg");
  out.shape = {
    kind: outline().kind,
    points: outline().points,
    smooth: outline().smooth,
    sent: jobs().at(-1).outline_points,
    ok: wall.state().plan.ok,
    steps: outline().steps,
  };
  await load(OPEN_SVG, "line.svg");
  out.open = [outline().says, outline().points.length, outline().steps];
  await load(CIRCLE_SVG, "round.svg");
  out.circle = { points: outline().points, ok: wall.state().plan.ok, says: outline().says };
""",
        L_SVG=_L_SVG,
        OPEN_SVG=_OPEN_SVG,
        CIRCLE_SVG=_SVG_PAGE + '<circle cx="50" cy="25" r="20" fill="#000"/></svg>',
    )
    # The Mac app's picker offers SVG files for it.
    assert out["marker"] == "outline"
    shape = out["shape"]
    assert shape["kind"] == "drawn" and shape["smooth"] is False and shape["ok"] is True
    # 80 by 40 scaled to a 200 by 120 wall fills its width, centred up it.
    expected = [[0, 10], [200, 10], [200, 47.5], [125, 47.5], [125, 110], [0, 110]]
    assert np.allclose(sorted(shape["points"]), sorted(expected))
    assert np.allclose(sorted(shape["sent"]), sorted(expected))
    assert shape["steps"] == [1, 0]
    # A drawing with no closed shape changes nothing, and says why where it is loaded.
    assert out["open"] == [
        "That SVG has no closed shape in it. Choose one whose shape's line goes all the way round.",
        6,
        [1, 0],
    ]
    # A round shape keeps every point within a millimetre of its curve: a
    # circle 120 across on the 200 by 120 wall, centred.
    circle = np.asarray(out["circle"]["points"])
    assert out["circle"]["ok"] is True
    assert len(circle) >= 12
    away = np.hypot(circle[:, 0] - 100.0, circle[:, 1] - 60.0)
    assert away.max() <= 60.0 + 1e-6 and away.min() >= 60.0 - 1.0


def test_follow_the_relief_on_the_page_for_a_model_with_an_oval_back(
    scratch_home: Path,
) -> None:
    out = _page(
        r"""
  type("#tessWallWidth", 240);
  type("#tessColumns", 4);
  click('input[name="tessDesign"][value="flat"]');
  await choose("oval.obj", OVAL);
  type("#tessRows", 3);
  await settle(1000);
  const title = $(radio("relief")).closest("label").getAttribute("title");
  out.offered = [usable(radio("relief")), title];
  click(radio("relief"));
  await settle(1000);
  const facts = wall.state().plan.facts;
  out.follow = {
    sent: jobs().at(-1).outline,
    ok: wall.state().plan.ok,
    cut: outline().cut.kind,
    outline: facts.outline,
    parts: facts.parts > 0,
    tiles: $$("#tessWallGrid .tess-tile-name").length === facts.tiles,
    greyed: Boolean($("#tessWallGrid .tess-outline-outside")),
  };
  out.words = [words("#tessPreviewTitle"), words("#tessGridReadout")];
  // A cut piece is picked by its own outline: the bottom left one, at its name.
  const piece = $$("#tessWallGrid .tess-tile-name")[0];
  const [wide, tall] = facts.wall_fired;
  const at = [
    (Number(piece.getAttribute("x")) / wide) * 300,
    (Number(piece.getAttribute("y")) / tall) * 150,
  ];
  $("#tessWallGrid").firstElementChild.dispatchEvent(
    new MouseEvent("click", { bubbles: true, clientX: at[0], clientY: at[1] }),
  );
  await settle(0);
  const chosen = wall.state().selected;
  out.picked = [piece.textContent, chosen && chosen.name, words("#tessTilePlace")];
  // Save this tile asks for that piece by its own row and column.
  click("#tessSaveTileButton");
  await settle(1000);
  const asked = bodies(TILE).at(-1);
  out.tile = [asked.row === chosen.row, asked.column === chosen.column, words("#tessTileStatus")];
  click("#tessOutlineTab");
  await settle(1000);
  out.view = {
    handles: $$("#tessOutlineEdit .tess-outline-point").length,
    line: Boolean($("#tessOutlineEdit .tess-outline-line")),
    current: usable("#tessOutlineCurrent"),
    smooth: usable("#tessOutlineSmooth"),
  };
  click("#tessOutlineCurrent");
  await settle(1000);
  out.started = [outline().kind, outline().points.length, outline().smooth, wall.state().plan.ok];
  click(radio("relief"));
  await settle(1000);
  // The 3D view is asked for the cut pieces.
  click("#tess3dTab");
  await settle(1000);
  out.solid = [wall.state().grid && wall.state().grid.tiles, wall.state().plan.facts.tiles];
  // A model whose back is its whole rectangle leaves Follow the relief for the Rectangle.
  await choose("bump.obj", BUMP);
  out.boxed = [
    outline().kind,
    usable(radio("relief")),
    Object.keys(jobs().at(-1)).filter((name) => name.startsWith("outline")),
  ];
""",
        OVAL=base64.b64encode(oval_relief_obj()).decode("ascii"),
    )
    assert out["offered"] == [True, None]
    follow = out["follow"]
    assert follow == {
        "sent": "relief",
        "ok": True,
        "cut": "relief",
        "outline": "relief",
        "parts": True,
        "tiles": True,
        "greyed": True,
    }
    title, readout = out["words"]
    assert title.startswith("oval · ") and title.endswith(" in the sculpture's outline")
    assert ", " in readout and " of them part tiles · whole ones " in readout
    name, picked, place = out["picked"]
    assert name and picked == name
    assert place.endswith(" · part tile")
    assert out["tile"] == [True, True, ""]
    assert out["view"] == {"handles": 0, "line": True, "current": True, "smooth": False}
    kind, count, smooth, ok = out["started"]
    assert kind == "drawn" and smooth is False and ok is True
    # The sculpture's outline, eased to the points that shape it.
    assert count >= 8
    tiles, planned = out["solid"]
    assert tiles == planned
    assert out["boxed"] == ["rectangle", False, []]


def test_the_outline_view_draws_the_smooth_curve_the_tiles_are_cut_by(
    scratch_home: Path,
) -> None:
    """The smooth line on the page lies on ``smooth_points`` all the way round."""

    out = _page(
        r"""
  await smallWall(4, 2, 200);
  click(radio("drawn"));
  await settle(1000);
  out.smooth = outline().smooth;
  out.points = outline().points;
  out.tall = size()[1];
  out.d = $("#tessOutlineEdit .tess-outline-line").getAttribute("d");
"""
    )
    assert out["smooth"] is True
    points = np.asarray(out["points"], dtype=np.float64)
    tall = float(out["tall"])
    numbers = [
        float(n) for n in out["d"].replace("M", " ").replace("C", " ").replace("Z", " ").split()
    ]
    start, pieces = numbers[:2], np.asarray(numbers[2:], dtype=np.float64).reshape(-1, 6)
    assert len(pieces) == len(points)

    curve = wo.smooth_points(points)
    offset = 0
    here = np.asarray(start)
    for index, piece in enumerate(pieces):
        first, second, end = piece[:2], piece[2:4], piece[4:]
        steps = max(
            8,
            math.ceil(float(np.hypot(*(points[(index + 1) % len(points)] - points[index]))) / 2.0),
        )
        for k in (1, steps // 2, steps - 1):
            t = k / steps
            drawn = (
                (1 - t) ** 3 * here
                + 3 * (1 - t) ** 2 * t * first
                + 3 * (1 - t) * t**2 * second
                + t**3 * end
            )
            cut = curve[offset + k]
            assert np.allclose([drawn[0], tall - drawn[1]], cut, atol=0.01)
        here = end
        offset += steps
    assert offset == len(curve)


def test_a_drawn_outline_stretches_with_the_wall_and_steps_back_through_reset(
    scratch_home: Path,
) -> None:
    out = _page(
        r"""
  await smallWall(4, 2, 200);
  click(radio("drawn"));
  await settle(1000);
  toggle("#tessOutlineSmooth", false);
  await settle(1000);
  // The plan asked while the Outline view shows still asks for the picture
  // drawn behind the line.
  out.picture = bodies(PLAN).at(-1).picture;
  out.before = { points: outline().points, size: size(), steps: outline().steps };

  // A wider wall stretches the drawn points with it, in the width's own step.
  type("#tessWallWidth", 400);
  await settle(1000);
  out.wider = {
    points: outline().points,
    sent: jobs().at(-1).outline_points,
    size: size(),
    steps: outline().steps,
  };
  // Undo steps back the width, the points with it, and then the Smooth switch.
  wall.undo();
  await settle(1000);
  out.narrower = { points: outline().points, smooth: outline().smooth, size: size() };
  wall.undo();
  await settle(1000);
  out.undone = { points: outline().points, smooth: outline().smooth, size: size() };
  wall.redo();
  await settle(1000);
  wall.redo();
  await settle(1000);

  // A drag let go of with Escape puts the point back, and is no step and no plan.
  const asked = jobs().length;
  const steps = outline().steps;
  const first = outline().points[0];
  press("pointerdown", px(first));
  press("pointermove", [150, 75]);
  await key("Escape");
  press("pointerup", [150, 75]);
  await settle(1000);
  out.escaped = {
    point: outline().points[0],
    first,
    steps: [steps, outline().steps],
    asked: jobs().length - asked,
  };

  // Reset is one step, back to the Rectangle, asked for as before outlines came.
  click("#tessResetButton");
  await settle(1000);
  out.reset = {
    kind: outline().kind,
    keys: Object.keys(jobs().at(-1)).filter((name) => name.startsWith("outline")),
    steps: outline().steps,
    width: size()[0],
  };
  // Undo brings the drawn outline back, and the wall it was drawn on.
  wall.undo();
  await settle(1000);
  out.back = {
    kind: outline().kind,
    count: outline().points.length,
    sent: jobs().at(-1).outline,
    size: size(),
    points: outline().points,
    ok: wall.state().plan.ok,
  };
"""
    )
    assert out["picture"] is True
    before, wider = out["before"], out["wider"]
    assert wider["size"] == pytest.approx([2 * value for value in before["size"]])
    assert np.allclose(wider["points"], np.asarray(before["points"]) * 2.0)
    assert np.allclose(wider["sent"], wider["points"])
    assert wider["steps"] == [before["steps"][0] + 1, 0]
    narrower = out["narrower"]
    assert narrower["smooth"] is False and narrower["size"] == pytest.approx(before["size"])
    assert np.allclose(narrower["points"], before["points"])
    undone = out["undone"]
    assert undone["smooth"] is True and undone["size"] == pytest.approx(before["size"])
    assert np.allclose(undone["points"], before["points"])
    escaped = out["escaped"]
    assert escaped["point"] == pytest.approx(escaped["first"])
    assert escaped["steps"][0] == escaped["steps"][1]
    assert escaped["asked"] == 0
    reset = out["reset"]
    assert reset["kind"] == "rectangle" and reset["keys"] == []
    assert reset["steps"][0] == escaped["steps"][1][0] + 1
    back = out["back"]
    assert back["kind"] == "drawn" and back["count"] == 12 and back["sent"] == "drawn"
    assert back["ok"] is True
    assert back["size"] == pytest.approx(wider["size"])
    assert np.allclose(back["points"], wider["points"])


def test_smooth_tiles_inside_an_outline_change_size_cut_as_they_are_laid() -> None:
    # Sizes inside outlines (requested 2026-12-08; plan, section 6): tiles
    # that change size smoothly are cut by the outline as they are laid,
    # each inside it at its own angle, and the sheet says so.
    point = (0.5, 0.5, 0.3)
    smooth = wall(outline="oval", tile_sizes="smooth", grow_point=point)
    assert smooth.ok, smooth.problems
    assert rt.is_smooth(smooth.job)
    oval = shapely.Polygon(smooth.outline).buffer(1e-6)
    assert all(oval.contains(shape) for shape in polygons(smooth))
    assert all(tile.angle is not None for tile in smooth.tiles)
    areas = sorted(
        shape.area
        for shape, tile in zip(polygons(smooth), smooth.tiles, strict=True)
        if not tile.part
    )
    assert areas[-1] > 1.5 * areas[0]
    assert "that change size smoothly" in rt._layout_words(smooth)
    assert "cut to an oval" in rt._layout_words(smooth)


def test_level_bricks_in_steps_inside_an_outline_split_first_and_are_cut_after() -> None:
    # Sizes inside outlines (requested 2026-12-08; plan, section 6): level
    # bricks split as on the whole wall, and the outline cuts them after, as
    # it cuts rectangles in steps.
    point = (0.5, 0.5, 0.3)
    bricks = dict(shape="brick", brick_kind="level", tile_sizes="steps", grow_point=point)
    cut = wall(outline="oval", **bricks)
    assert cut.ok, cut.problems
    assert rt.is_graded(cut.job)
    whole = wall(**bricks)
    assert {tile.size for tile in cut.tiles} == {tile.size for tile in whole.tiles}
    assert len({tile.size for tile in cut.tiles}) >= 2
    by_name = {tile.name: tile for tile in whole.tiles}
    for tile in cut.tiles:
        stem = tile.name if tile.name in by_name else tile.name.rsplit("-", 1)[0]
        assert tile.size == by_name[stem].size, tile.name
        if tile.cut_from is None:
            assert tile.outline == by_name[tile.name].outline, tile.name
    words = rt._layout_words(cut)
    assert "split into two courses of smaller bricks" in words and "cut to an oval" in words


def test_a_cut_pieces_rail_is_measured_from_its_whole_tiles_bottom() -> None:
    # A cut piece keeps its whole tile's groove where the whole tile had it,
    # so its short rail is placed from the whole tile's bottom, not the
    # piece's own (found 2026-12-08).
    plan = wall(
        1.0,
        columns=3,
        rows=2,
        outline="oval",
        design="cleat",
        tile_sizes="steps",
        grow_point=(0.5, 0.5, 0.3),
        sizes=2,
    )
    assert plan.ok, plan.problems
    pieces = {piece["tile"]: piece for piece in rt.wall_facts(plan)["rail"]["pieces"]}
    trimmed = 0
    for tile in plan.tiles:
        if tile.name not in pieces:
            continue
        bottom = tile.box[1] if tile.cut_from is None else min(v for _u, v in tile.cut_from)
        seat = plan.rail_seats[tile.size]
        assert pieces[tile.name]["top_edge_fired"] == pytest.approx(plan.fired(bottom + seat))
        trimmed += tile.cut_from is not None and tile.box[1] > bottom + 1.0
    assert trimmed, "no piece the oval trims from below keeps its groove"


def test_an_outline_keeps_smoothly_and_in_steps_for_bricks(scratch_home: Path) -> None:
    # Sizes come inside an outline too (requested 2026-12-08; plan, section
    # 6): every way an outline comes to cut the wall keeps Smoothly and its
    # point, and level bricks keep In steps, with no tip greying either.
    out = _page(
        r"""
  await smallWall(4, 2, 600);
  click('input[name="tessTileSizes"][value="smooth"]');
  await settle(1000);
  type("#tessPointAcross", 300);
  await settle(3000);
  out.placed = { sizes: jobs().at(-1).tile_sizes, point: jobs().at(-1).grow_point };
  click("#tessOutlineTab");
  await settle(1000);
  click("#tessOutlineOval");
  await settle(3000);
  const job = jobs().at(-1);
  const smooth = $('input[name="tessTileSizes"][value="smooth"]');
  out.cut = {
    outline: job.outline,
    sizes: job.tile_sizes,
    point: job.grow_point,
    disabled: smooth.disabled,
    why: smooth.closest("label").getAttribute("title") || "",
    ok: wall.state().plan.ok,
  };
  click('input[name="tessShape"][value="brick"]');
  await settle(1000);
  click('input[name="tessTileSizes"][value="steps"]');
  await settle(3000);
  const steps = $('input[name="tessTileSizes"][value="steps"]');
  out.bricks = {
    disabled: steps.disabled,
    why: steps.closest("label").getAttribute("title") || "",
    sizes: jobs().at(-1).tile_sizes,
    outline: jobs().at(-1).outline,
  };
"""
    )
    assert out["placed"]["sizes"] == "smooth" and out["placed"]["point"] is not None
    cut = out["cut"]
    assert cut["outline"] == "drawn" and cut["ok"] is True
    assert cut["sizes"] == "smooth" and cut["point"] == out["placed"]["point"]
    assert cut["disabled"] is False and "outline" not in cut["why"]
    bricks = out["bricks"]
    assert bricks["disabled"] is False and "outline" not in bricks["why"]
    assert bricks["sizes"] == "steps" and bricks["outline"] == "drawn"
