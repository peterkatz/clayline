"""Wide diamonds (requested 2026-12-07).

The blunt diamond turned a quarter: its flats are its left and right sides and
its points are at the top and bottom.  Its rows nest as hexagons' do, the
wall's left and right are cut straight through the points of the rows moved
half a tile along, and its bottom and top follow the tiles, because a piece
cut level with the outer rows' flats would tip.  Each stands on a side flat,
left or right, and takes a cleat or a ledge in that flat
(tests/test_tessellations_shaped_hangers.py).  Tall diamonds stay as they were.
"""

from __future__ import annotations

import itertools
import json
import math
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shapely
from fastapi.testclient import TestClient
from test_tess_view3d_bricks import _DRAW, _area
from test_tessellations_api import PLAN, SURFACE, loaded, woven
from test_tessellations_page import _run
from test_tessellations_patterns import weave
from test_wall_clay import asked_with, print_of, saved, wall_payload
from test_wall_pattern import at_the_cut, sliced_tile
from weave_page_rig import STATIC

from clayline import relief_tiles as rt
from clayline import shaped_tiles as st
from clayline.webui import tessellations_work as tw
from clayline.webui.app import UiRequestError, create_app
from clayline.wide_diamonds import row_climb


def wall(edge: str, columns: int, rows: int, width: float = 300.0, **job: Any) -> rt.WallPlan:
    """A flat wall of wide diamonds half as tall as it is wide, unless an aspect is given."""

    aspect = job.pop("aspect", 0.5)
    return rt.plan_wall(
        rt.blank_relief(aspect),
        rt.TileJob(
            wall_width_mm=width,
            columns=columns,
            rows=rows,
            design=job.pop("design", "flat"),
            stand_on=edge,
            shape="diamond",
            diamond_kind=job.pop("kind", "wide"),
            **job,
        ),
    )


def _rows(plan: rt.WallPlan) -> list[list[rt.Tile]]:
    return [[tile for tile in plan.tiles if tile.row == row] for row in range(plan.job.rows)]


def _ends(tile: rt.Tile) -> tuple[float, float, float]:
    """A piece's chord on the bed and at the top of its print, and its rise."""

    outline = st._outline_in_print(tile)
    rise = float(outline[:, 1].max())
    low, high = st.chords(outline, np.array([0.0, rise]))
    return float(high[0] - low[0]), float(high[1] - low[1]), rise


def _gaps_and_cover(plan: rt.WallPlan) -> shapely.Geometry:
    """Every two neighbours sit a gap apart, measured straight across their
    joint, and the tiles grown by half a gap leave no hole in the wall."""

    polygons = [shapely.Polygon(tile.outline) for tile in plan.tiles]
    for one, two in itertools.combinations(polygons, 2):
        apart = one.distance(two)
        if apart < 2.0 * plan.joint:
            assert apart == pytest.approx(plan.joint, abs=1e-6)
    grown = shapely.union_all(
        [polygon.buffer(plan.joint / 2.0 + 1e-6, join_style="mitre") for polygon in polygons]
    )
    covered = grown.intersection(shapely.box(0.0, 0.0, plan.wall_w, plan.wall_h))
    assert covered.geom_type == "Polygon" and len(covered.interiors) == 0
    return covered


# ---------------------------------------------------------------- the layout


def test_wide_diamonds_nest_with_half_diamonds_at_the_sides_and_zigzag_top_and_bottom() -> None:
    plan = wall("left", 3, 3)
    assert plan.ok, plan.problems
    rows = _rows(plan)
    assert [len(row) for row in rows] == [3, 4, 3]
    assert [tile.name for tile in rows[1]] == ["r02c01", "r02c02", "r02c03", "r02c04"]
    # Only the moved row's end tiles are cut, through their points: half diamonds.
    assert [tile.part for tile in rows[1]] == [True, False, False, True]
    assert not any(tile.part for tile in rows[0] + rows[2])
    assert len(rows[1][0].outline) == 4 and len(rows[1][1].outline) == 6
    w, h = plan.whole
    # The start: wider than tall, with flats of four coils at the sides.
    assert w > h and plan.whole == (pytest.approx(98.0), pytest.approx(62.38, abs=0.01))
    flat = 20.0
    for tile in (t for t in plan.tiles if not t.part):
        _left, bottom, width, height = tile.box
        assert (width, height) == (pytest.approx(w), pytest.approx(h))
        ys = sorted({round(v - bottom, 6) for _u, v in tile.outline})
        assert ys == pytest.approx([0.0, (h - flat) / 2.0, (h + flat) / 2.0, h])
    # Each row climbs half the tile and its flat and, across the slanted joint,
    # g(1/cos a - tan(a)/2): the hexagon's rule with the flat as the upright side.
    climb = rows[1][1].box[1] - rows[0][0].box[1]
    angle = math.atan((h - flat) / w)
    assert climb == pytest.approx(
        (h + flat) / 2.0 + plan.joint * (1.0 / math.cos(angle) - 0.5 * math.tan(angle))
    )
    assert climb == pytest.approx(row_climb(w, h, flat, plan.joint))
    covered = _gaps_and_cover(plan)
    # The bottom and top follow the tiles, so the wall is their box with notches;
    # the left and right are straight, the half diamonds reaching both.
    assert covered.area < plan.wall_w * plan.wall_h - 100.0
    assert min(t.box[1] for t in rows[0]) == 0.0
    assert max(t.box[1] + t.box[3] for t in rows[2]) == pytest.approx(plan.wall_h)
    assert rows[1][0].box[0] == 0.0
    assert rows[1][-1].box[0] + rows[1][-1].box[2] == pytest.approx(plan.wall_w)
    assert rows[0][0].box[0] == 0.0
    # Every flat a piece stands on or finishes on is at least four coils.
    assert min(min(_ends(tile)[:2]) for tile in plan.tiles) >= 20.0 - 1e-9
    assert all(tile.edge == "left" for tile in plan.tiles)
    facts = rt.wall_facts(plan)
    assert facts["tiles"] == 10 and facts["parts"] == 2
    assert facts["shape"] == "diamond" and facts["diamond_kind"] == "wide"
    assert facts["tile_printed"] == [pytest.approx(w), pytest.approx(h)]
    assert rt._layout_words(plan).startswith(
        "3 rows of wide diamonds, with 2 part tiles cut at the wall's edges."
    )


def test_a_bottom_cut_level_with_the_flats_would_tip_but_the_half_diamonds_stand() -> None:
    plan = wall("left", 3, 3)
    w, h = plan.whole
    flat = 20.0
    # Cut as a hexagon wall's bottom is, level with the lower ends of the flats,
    # each bottom piece would stand on one flat with most of its clay to one side.
    corners = ((0.0, 0.0), (w, 0.0), (w, flat), (w / 2, (h + flat) / 2), (0.0, flat))
    cut = rt.Tile("cut", 0, 0, corners, "left", True)
    assert not st._balanced(st._outline_in_print(cut), plan.job.coil_mm)
    # The half diamonds at the straight sides stand either way up.
    for tile in (t for t in plan.tiles if t.part):
        for edge in ("left", "right"):
            turned = rt.Tile(tile.name, tile.row, tile.column, tile.outline, edge, True)
            assert st._balanced(st._outline_in_print(turned), plan.job.coil_mm)
            bed, top, rise = _ends(turned)
            assert min(bed, top) >= 20.0 - 1e-9 and rise > 4.0 * plan.job.layer_mm


def test_wide_diamonds_stand_on_a_side_and_right_works_as_left() -> None:
    left, right = wall("left", 2, 4), wall("right", 2, 4)
    assert left.ok and right.ok, (left.problems, right.problems)
    assert [len(row) for row in _rows(right)] == [2, 3, 2, 3]
    assert all(tile.edge == "right" for tile in right.tiles)
    assert [t.outline for t in left.tiles] == [t.outline for t in right.tiles]
    assert min(min(_ends(tile)[:2]) for tile in right.tiles) >= 20.0 - 1e-9
    # One row is a wall too: whole diamonds, nothing cut.
    single = wall("left", 3, 1, aspect=0.25)
    assert single.ok and len(single.tiles) == 3 and not any(t.part for t in single.tiles)


def test_wide_diamonds_are_refused_where_they_would_not_stand() -> None:
    assert wall("bottom", 3, 3).problems[0] == (
        "Wide diamonds print standing on a flat. Stand them on their left or right edge."
    )
    # A narrow flat is the potter's to choose: clay rounds it (requested 2026-12-07).
    assert wall("left", 3, 3, point_flat_mm=15.0).ok
    # Three rows on this wall leave no room for the flat a cleat on the
    # standard rail needs: made flat, saying why
    # (tests/test_tessellations_shaped_hangers.py).
    cleat = wall("left", 3, 3, design="cleat")
    assert cleat.ok and cleat.job.design == "flat" and cleat.design_asked == "cleat"
    assert "more than these diamonds have room for, so they are flat for now" in cleat.warnings[0]
    # Taller than wide: softened, then refused, by how far a side steps each layer.
    assert wall("left", 3, 3).warnings == ()
    warned = wall("left", 3, 2, aspect=0.6)
    assert warned.ok and warned.whole[1] > warned.whole[0]
    # A blank wall has no relief to soften, so nothing is said (requested
    # 2026-12-09: no false warnings; the line on a steep relief is tested in
    # tests/test_tessellations_in_outlines.py).
    assert warned.warnings == ()
    assert wall("left", 6, 2).problems == (
        "These diamonds are too tall for their sides to stand. "
        "Use more rows, or fewer tiles across.",
    )
    assert wall("left", 3, 12).problems == (
        "These diamonds are too short for the flat at their points. "
        "Use fewer rows, or make Flat at the points smaller.",
    )
    with pytest.raises(ValueError, match="unknown kind of diamond"):
        wall("left", 3, 3, kind="sideways")


def test_tall_diamonds_are_the_start_and_unchanged() -> None:
    tall = wall("bottom", 3, 4, kind="tall")
    start = rt.TileJob(
        wall_width_mm=300.0, columns=3, rows=4, design="flat", stand_on="bottom", shape="diamond"
    )
    plain = rt.plan_wall(rt.blank_relief(0.5), start)
    assert rt.TileJob(wall_width_mm=1.0, columns=1, rows=1).diamond_kind == "tall"
    assert [t.outline for t in tall.tiles] == [t.outline for t in plain.tiles]
    assert [len(row) for row in _rows(tall)] == [3, 2, 3, 2]
    assert rt.wall_facts(tall)["diamond_kind"] == "tall"
    hexagons = rt.plan_wall(
        rt.blank_relief(0.5),
        rt.TileJob(wall_width_mm=300.0, columns=3, rows=3, design="flat", shape="hexagon"),
    )
    assert "diamond_kind" not in rt.wall_facts(hexagons)


# ------------------------------------------------------------- the pieces


@pytest.mark.parametrize(("edge", "columns", "rows"), [("left", 3, 3), ("right", 2, 4)])
def test_every_piece_steps_its_ends_within_the_lean_each_layer(
    edge: str, columns: int, rows: int
) -> None:
    plan = wall(edge, columns, rows)
    assert plan.ok, plan.problems
    free = 0.75 * st.lean_reach(plan.job)
    for tile in plan.tiles:
        mesh = rt.build_tile(plan, tile.row, tile.column)
        levels = len(np.unique(mesh.vertices[:, 2]))
        points = mesh.vertices.reshape(levels, -1, 3)
        z = points[:, 0, 2]
        for ends in (points[:, :, 0].min(axis=1), points[:, :, 0].max(axis=1)):
            per_layer = np.abs(np.diff(ends) / np.diff(z)) * plan.job.layer_mm
            assert per_layer.max() <= free + 1e-9, tile.name
        # The mesh is the piece's box: the coil's middle runs half a coil in.
        length, rise = st.print_size(tile.edge, tile.box)
        span = mesh.vertices.max(axis=0) - mesh.vertices.min(axis=0)
        assert span[0] + plan.job.coil_mm == pytest.approx(length, abs=1e-6)
        assert span[2] == pytest.approx(rise, abs=1e-6)


def _faces(plan: rt.WallPlan, row: int, column: int) -> list[Any]:
    faces = []
    for layer in sliced_tile(plan, row, column).layers:
        for ring in layer.rings:
            assert ring.wall is not None
            faces.append(ring.wall)
    return faces


def test_ends_land_on_the_outline_when_sliced() -> None:
    # A missed corner at a flat's end would put a ring's ends off its outline,
    # and its Weave out of line with its neighbours'.
    plan = wall("left", 2, 2, width=160.0)
    assert plan.ok, plan.problems
    half = plan.job.coil_mm / 2.0
    for row, column in ((1, 0), (1, 1), (0, 0)):
        tile = plan.tile_at(row, column)
        outline = shapely.Polygon(tile.outline).exterior
        left, bottom, width, height = tile.box
        checked = 0
        for face in _faces(plan, row, column):
            upright = face.across_each_mm is not None
            across = face.across_each_mm if upright else np.full_like(face.along_mm, face.across_mm)
            us, vs = at_the_cut(tile, plan.job.layer_mm, across, face.along_mm)
            if upright:
                inside = bottom <= float(vs.mean()) <= bottom + height
            else:
                inside = left <= float(us[0]) <= left + width
            if not inside:
                # The slicer lays the last layer up to one layer past the top.
                continue
            order = us if upright else vs
            for end in (int(np.argmin(order)), int(np.argmax(order))):
                u, v = float(us[end]), float(vs[end])
                ends = ((u - half, v), (u + half, v)) if upright else ((u, v - half), (u, v + half))
                near = min(outline.distance(shapely.Point(*point)) for point in ends)
                assert near < 0.05, (tile.name, u, v, near)
                checked += 1
        assert checked > 20, tile.name


def test_a_weave_runs_on_across_the_joints_from_a_half_diamond_to_its_neighbours() -> None:
    # Standing on their left edges, each ring's layer counted from the wall's
    # left edge runs on from the half diamond at the wall's side into the
    # whole one beside it, and on into the half diamond at the other side.
    plan = wall("left", 2, 2, width=160.0)
    seen = []
    for column in (0, 1, 2):
        for index, layer in enumerate(sliced_tile(plan, 1, column).layers):
            for ring in layer.rings:
                face = ring.wall
                seen.append(face.across_mm / plan.job.layer_mm - face.layer_offset - index)
    assert max(seen) - min(seen) < 1e-6


def test_every_wide_diamond_keeps_an_inch_clear_of_the_bed() -> None:
    # Standing on a side flat, a wide diamond's longest layer is its height.
    tall = wall("left", 1, 1, width=500.0, aspect=0.75)
    assert any("375 mm long on the bed" in problem for problem in tall.problems), tall.problems
    assert wall("left", 1, 1, width=500.0, aspect=0.7).ok


# --------------------------------------------------------- saved for real


@pytest.fixture(scope="module")
def real_wall(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    from clayline.webui.app import wall_tile_print_file

    job = {
        "wall_width_mm": 160,
        "columns": 2,
        "rows": 2,
        "design": "flat",
        "shape": "diamond",
        "diamond_kind": "wide",
        "stand_on": "left",
    }
    pattern = weave(2.0)
    asked = asked_with(pattern)
    studio = tw.Tessellations(print_file=wall_tile_print_file)
    payload = wall_payload(job, pattern, height=80.0)
    planned = studio.plan({**payload, "print": print_of(asked)})
    status = saved(studio, payload, asked, tmp_path_factory.mktemp("wide"))
    return {"planned": planned, "status": status}


def test_a_wall_saves_a_print_file_for_every_piece_and_its_clay_is_close(
    real_wall: dict[str, Any],
) -> None:
    planned, status = real_wall["planned"], real_wall["status"]
    assert planned["ok"] is True, planned["problems"]
    assert status["state"] == "finished", status
    assert planned["folder_name"] == "wall-wide-diamonds-5-flat"
    assert planned["facts"]["diamond_kind"] == "wide"
    names = [name for row in planned["names"] for name in row]
    assert [len(row) for row in planned["names"]] == [2, 3]
    assert len(names) == len(planned["tiles"]) == 5
    assert status["print_files"]["made"] == 5 and status["print_files"]["without"] == []
    folder = Path(status["folder"])
    assert folder.name == "wall-wide-diamonds-5-flat"
    assert len(list(folder.glob("*.gcode"))) == 5 and len(list(folder.glob("*.obj"))) == 5
    sheet = (folder / status["sheet"]).read_text(encoding="utf-8")
    assert all(name in sheet for name in names)
    assert "2 rows of wide diamonds, with 2 part tiles" in sheet
    clay, exact = planned["clay"], status["print_files"]["clay"]
    assert clay is not None and clay["tiles"] == exact["tiles"] == 5
    for key in ("volume_mm3", "wet_weight_g", "print_seconds"):
        assert clay[key] == pytest.approx(exact[key], rel=0.05), key
    for name in (name for row in planned["names"] for name in row):
        (gcode,) = folder.glob(f"*-{name}.gcode")
        stats = rt.print_stats(gcode.read_bytes())
        assert stats is not None
        tile = clay["per_tile"][name]
        for key in ("volume_mm3", "print_seconds"):
            assert tile[key] == pytest.approx(stats[key], rel=0.05), (name, key)


# --------------------------------------------------------------- the server


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


def test_the_server_takes_the_kind_of_diamond_and_lists_each_pieces_outline(
    client: TestClient,
) -> None:
    assert tw.defaults()["diamond_kinds"] == ["tall", "wide"]
    assert tw.defaults()["job"]["diamond_kind"] == "tall"
    relief = loaded(client)
    job = {
        "wall_width_mm": 160,
        "columns": 2,
        "rows": 2,
        "design": "flat",
        "shape": "diamond",
        "diamond_kind": "wide",
        "stand_on": "right",
    }
    surface = client.post(SURFACE, json={"relief_id": relief["relief_id"], "job": job}).json()
    assert surface["ok"] is True, surface
    assert len(surface["tiles"]) == 5
    for tile in surface["tiles"]:
        outline = tile["outline_mm"]
        assert shapely.Polygon(outline).exterior.is_ccw
        assert tile["x_mm"] == pytest.approx(min(point[0] for point in outline))
        assert tile["y_mm"] == pytest.approx(min(point[1] for point in outline))
    planned = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": job}).json()
    assert planned["ok"] is True and planned["facts"]["diamond_kind"] == "wide"
    # Standing on a bottom flat is for tall diamonds only.
    bottom = {**job, "stand_on": "bottom"}
    refused = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": bottom}).json()
    assert refused["problems"][0].startswith("Wide diamonds print standing on a flat.")
    # Another shape puts the kind back to tall; a kind Clayline has not is refused.
    hexagons, problems = tw._job({"shape": "hexagon", "diamond_kind": "wide"})
    assert hexagons is not None and hexagons.diamond_kind == "tall" and not problems
    with pytest.raises(UiRequestError):
        tw._job({"shape": "diamond", "diamond_kind": "sideways"})
    # Wide diamonds' moved rows have a half diamond more, as hexagons' do.
    many = {"shape": "diamond", "columns": 100, "rows": 100}
    _job, problems = tw._job({**many, "diamond_kind": "wide"})
    assert problems == ["A wall can have at most 10,000 tiles. This one has 10,050."]
    _job, problems = tw._job(many)
    assert problems == []


def test_the_3d_tab_draws_each_wide_diamond_as_its_outline(
    client: TestClient, tmp_path: Path
) -> None:
    answers = {}
    for name, extra in (("plain", {}), ("woven", {"pattern": woven(2.0)})):
        job = {
            "wall_width_mm": 300,
            "columns": 3,
            "rows": 3,
            "design": "flat",
            "shape": "diamond",
            "diamond_kind": "wide",
            "stand_on": "left",
        }
        answer = client.post(SURFACE, json={"blank": {"height_mm": 150}, "job": job, **extra})
        assert answer.status_code == 200 and answer.json()["ok"] is True, answer.text
        answers[name] = answer.json()
    (tmp_path / "answers.json").write_text(json.dumps(answers))
    done = subprocess.run(
        ["node", "-e", _DRAW, str(STATIC / "tess-view3d.js"), str(tmp_path / "answers.json")],
        capture_output=True,
        text=True,
        check=True,
        timeout=180,
    )
    seen = json.loads(done.stdout)
    plain = answers["plain"]
    assert {len(tile["outline_mm"]) for tile in plain["tiles"]} == {4, 6}
    for name, answer in answers.items():
        for tile, solid in zip(answer["tiles"], seen[name]["tiles"], strict=True):
            # Closed, every face facing out of the clay, none drawn flat.
            assert solid["open"] == 0 and solid["flat"] == 0, (name, tile["name"])
            assert solid["backward"] == 0, (name, tile["name"])
            # No face point falls into a joint, where the wall's heights are 0.
            assert solid["lowest"] > 0.5 * answer["depth_mm"], (name, tile["name"])
            if name == "plain":
                # Its outline's area times the wall's depth: the shape, not its box.
                assert solid["volume"] == pytest.approx(
                    _area(tile["outline_mm"]) * answer["depth_mm"], rel=1e-3
                ), tile["name"]
                assert solid["volume"] < 0.9 * tile["w_mm"] * tile["h_mm"] * answer["depth_mm"]
        whole = seen[name]["clay"]
        assert whole["open"] == 0 and whole["flat"] == 0
        assert seen[name]["sameAsBoxes"] is False


# ----------------------------------------------------------------- the page


def test_the_page_offers_tall_and_wide_diamonds() -> None:
    out = _run(
        r"""
  await smallWall(2, 2);
  click('input[name="tessShape"][value="diamond"]');
  await settle(1000);
  const kinds = () => $$('input[name="tessDiamondKind"]').map((one) => [one.value, one.checked]);
  const edges = () => $$('input[name="tessStandOn"]').map((radio) => [radio.value, radio.disabled]);
  out.tall = { group: shown("#tessDiamondsGroup"), asked: jobs().at(-1), kinds: kinds() };
  click('input[name="tessDiamondKind"][value="wide"]');
  await settle(1000);
  out.wide = {
    asked: jobs().at(-1),
    kinds: kinds(),
    rows: $("#tessRows").value,
    edges: edges(),
    edgeTitle: $('input[name="tessStandOn"][value="bottom"]').closest("label").title,
    flat: shown("#tessPointFlatGroup"),
    designs: $$('input[name="tessDesign"]').map((radio) => [radio.value, radio.disabled]),
    outlines: $$("#tessWallGrid .tess-tile-name").map((name) => name.textContent),
    facts: wall.state().plan.facts,
    tileWidth: $("#tessTileWidth").value,
    tileHeight: $("#tessTileHeight").value,
  };
  click('input[name="tessStandOn"][value="right"]');
  await settle(1000);
  out.right = jobs().at(-1).stand_on;
  // The tile card for the half diamond at the wall's left, picked at its name.
  const label = $$("#tessWallGrid .tess-tile-name").find((name) => name.textContent === "r02c01");
  const box = $("#tessWallGrid").firstElementChild.getAttribute("viewBox").split(" ").map(Number);
  point("click", (Number(label.getAttribute("x")) / box[2]) * 300,
    (Number(label.getAttribute("y")) / box[3]) * 150);
  out.card = { name: $("#tessTileName").textContent, place: $("#tessTilePlace").textContent,
    edge: $("#tessTileEdge").textContent };
  click('input[name="tessDiamondKind"][value="tall"]');
  await settle(1000);
  out.back = { asked: jobs().at(-1), edges: edges() };
  click('input[name="tessShape"][value="hexagon"]');
  await settle(1000);
  out.hexagon = { group: shown("#tessDiamondsGroup"), asked: jobs().at(-1) };
"""
    )
    tall = out["tall"]
    assert tall["group"] is True and tall["kinds"] == [["tall", True], ["wide", False]]
    assert tall["asked"]["diamond_kind"] == "tall" and tall["asked"]["stand_on"] == "bottom"
    wide = out["wide"]
    asked = wide["asked"]
    # Wide moves the bottom edge to the left one and picks rows for the new shape.
    assert asked["shape"] == "diamond" and asked["diamond_kind"] == "wide"
    assert asked["stand_on"] == "left" and asked["design"] == "flat"
    assert wide["kinds"] == [["tall", False], ["wide", True]]
    assert wide["edges"] == [["left", False], ["bottom", True], ["right", False], ["top", True]]
    assert wide["edgeTitle"] == "Wide diamonds print standing on a flat: their left or right edge."
    assert wide["flat"] is True
    # Wide diamonds take a cleat or a ledge (requested 2026-12-07).
    assert [disabled for _design, disabled in wide["designs"]] == [False, False, False, False]
    facts = wide["facts"]
    assert facts["diamond_kind"] == "wide"
    # The rows re-picked start them about 1.4 times as wide as tall.
    assert asked["rows"] == int(wide["rows"]) and asked["rows"] != tall["asked"]["rows"]
    across, up = facts["tile_fired"]
    assert 1.1 < across / up < 1.8
    assert len(wide["outlines"]) == facts["tiles"]
    assert float(wide["tileWidth"]) == pytest.approx(across, abs=0.6)
    assert float(wide["tileHeight"]) == pytest.approx(up, abs=0.6)
    assert out["right"] == "right"
    card = out["card"]
    assert card["name"] == "Tile r02c01" and card["place"].endswith("· part tile"), card
    assert card["edge"] == "It prints standing on its right edge.", card
    # Tall moves the left or right edge to the bottom one.
    back = out["back"]
    assert back["asked"]["diamond_kind"] == "tall" and back["asked"]["stand_on"] == "bottom"
    assert back["edges"] == [["left", True], ["bottom", False], ["right", True], ["top", False]]
    hexagon = out["hexagon"]
    assert hexagon["group"] is False and hexagon["asked"]["shape"] == "hexagon"
