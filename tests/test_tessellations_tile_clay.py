"""Clay and printing time for each tile (requested 2026-12-08).

Every tile's figures are kept by its name: in the plan's clay count, in a
finished save's status and on the sheet, whose one table lists every tile in
the order the files sort in the folder with a box to tick.  A picked tile's
card says its own figures.  Under Ribs, the Base and Roof layers that close a
tile's edges count as solid layers.  These tests plan small walls, write
their files into pytest's own folder, and work the card in the node page rig.
"""

from __future__ import annotations

import copy
import re
import time
from pathlib import Path
from typing import Any

import pytest
from test_tessellations_api import MESH_MODE_ASKS, bump_obj
from test_tessellations_page import _run

from clayline import relief_tiles as rt
from clayline import wall_clay
from clayline.webui import tessellations_work as tw
from clayline.webui.app import wall_tile_print_file


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The potter's home folder, a scratch one: the panel starts with a folder in it."""

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))


def wall(aspect: float = 0.5, **job: Any) -> rt.WallPlan:
    values: dict[str, Any] = {"wall_width_mm": 240.0, "columns": 3, "rows": 2, "design": "flat"}
    values.update(job)
    plan = rt.plan_wall(rt.blank_relief(aspect), rt.TileJob(**values))
    assert plan.ok, plan.problems
    return plan


def deep_wall(**job: Any) -> rt.WallPlan:
    """A wall two coils deeper than the least that prints, so a tile's inside
    has room for Ribs to be ribs: at the shallowest wall (2026-12-08) a flat
    tile with Ribs is a coil's gap between its face and its back, which ribs
    and closed edges fill alike."""

    least = wall(**job)
    depth = rt.wall_facts(least)["tile_depth_fired"][0] + 2.0 * least.job.coil_mm
    return wall(**job, body_depth_mm=depth)


def counted(plan: rt.WallPlan, settings: wall_clay.ClaySettings | None = None) -> Any:
    counter = wall_clay.ClayCounter(plan, None, settings or wall_clay.ClaySettings())
    rt.wall_numbers(plan, clay=counter)
    return counter


def each_tile(sheet: str) -> str:
    return sheet.split("<h2>Each tile</h2>", 1)[1].split("</table>", 1)[0]


def rows_of(table: str) -> list[list[str]]:
    """The sheet's table of tiles, row by row: the name, then each cell."""

    rows = []
    for row in re.findall(r"<tr><th>(.*?)</tr>", table):
        name, rest = row.split("</th>", 1)
        rows.append([name, *re.findall(r"<td>(.*?)</td>", rest)])
    return rows


# ------------------------------------------------------------- by name


def test_each_tiles_figures_are_found_by_its_name_on_an_oval_wall() -> None:
    # An oval cuts the tiles, and the places along a row are numbered again
    # as it does: the figures go by the tile's own name.
    plan = wall(outline="oval", wall_width_mm=600.0, columns=6, rows=3, aspect=400 / 600)
    tiles = rt.wall_tiles(plan)
    counter = counted(plan)
    totals = counter.totals()
    assert totals is not None
    assert list(totals["per_tile"]) == [tile.name for tile in tiles]
    for tile in tiles:
        assert totals["per_tile"][tile.name]["volume_mm3"] == pytest.approx(
            counter._tiles[(tile.row, tile.column)]["volume_mm3"]
        ), tile.name
    assert totals["tiles"] == len(tiles)
    assert totals["volume_mm3"] == pytest.approx(
        sum(figures["volume_mm3"] for figures in totals["per_tile"].values())
    )


def test_ribs_closed_edges_count_as_solid_layers() -> None:
    plan = deep_wall()
    sent = {"interior": "infill", "infill_spacing_beads": 3}
    ribs = counted(plan, wall_clay.ClaySettings.from_sent(sent)).totals()
    closed = counted(
        plan,
        wall_clay.ClaySettings.from_sent({**sent, "infill_base_layers": 2, "infill_cap_layers": 2}),
    ).totals()
    solid = counted(plan, wall_clay.ClaySettings.from_sent({"interior": "solid"})).totals()
    assert ribs is not None and closed is not None and solid is not None
    for name in ribs["per_tile"]:
        ribbed, edged, full = (
            figures["per_tile"][name]["volume_mm3"] for figures in (ribs, closed, solid)
        )
        assert ribbed < edged < full, name
    # Four of the tile's layers go from ribs to solid: the rest stay as they were.
    layers = rt.wall_facts(plan)["layers"]
    name = next(iter(ribs["per_tile"]))
    more = closed["per_tile"][name]["volume_mm3"] - ribs["per_tile"][name]["volume_mm3"]
    most = solid["per_tile"][name]["volume_mm3"] - ribs["per_tile"][name]["volume_mm3"]
    assert more == pytest.approx(most * 4 / layers, rel=0.25)
    # Read from the plan request as the page sends them; a bad one is none.
    assert wall_clay.ClaySettings.from_sent({"infill_base_layers": 3}).infill_base_layers == 3
    assert wall_clay.ClaySettings.from_sent({"infill_cap_layers": "2"}).infill_cap_layers == 0
    assert wall_clay.ClaySettings.from_sent({"infill_cap_layers": -1}).infill_cap_layers == 0
    # Nothing changes for a wall that has none.
    assert wall_clay.ClaySettings.from_sent(sent) == wall_clay.ClaySettings(
        interior="infill", infill_spacing_beads=3.0
    )


def _clay_asked(asked: dict[str, Any]) -> dict[str, Any]:
    """The plan request's clay settings, as the page reads them from Mesh Mode."""

    path = asked["path"]
    settings = path["pattern"]["settings"]
    return {
        "flow_multiplier": path.get("flow_multiplier", 1),
        "lead_in": path.get("lead_in"),
        "interior": settings.get("interior", "hollow"),
        "bottom_layers": settings.get("bottom_layers", 0),
        "overlap_fraction": settings.get("overlap_fraction", 0.2),
        "infill_spacing_beads": settings.get("infill_spacing_beads", 3.0),
        "infill_base_layers": settings.get("infill_base_layers", 0),
        "infill_cap_layers": settings.get("infill_cap_layers", 0),
        "supports": False,
    }


def test_under_ribs_with_closed_edges_each_tile_is_counted_close_to_its_print_file(
    tmp_path: Path,
) -> None:
    """Measured 2026-12-08 on this wall: tile by tile the count ran 2.4% to
    5.9% over the print files (the plan, section 13.4)."""

    studio = tw.Tessellations(print_file=wall_tile_print_file)
    relief = studio.read_relief(bump_obj(), {"filename": "bump.obj"})
    wall_asked = {
        "relief_id": relief["relief_id"],
        "job": {"wall_width_mm": 300, "columns": 3, "rows": 2, "design": "flat"},
    }
    # Two coils deeper than the least that prints, so the ribs are ribs
    # (deep_wall).
    least = studio.plan({**wall_asked, "print": _clay_asked(MESH_MODE_ASKS)})["facts"]
    wall_asked["job"]["body_depth_mm"] = least["tile_depth_fired"][0] + 2.0 * least["coil_mm"]
    asked = copy.deepcopy(MESH_MODE_ASKS)
    asked["path"]["pattern"]["settings"].update(
        {"interior": "infill", "infill_base_layers": 2, "infill_cap_layers": 2}
    )
    # The wall's own Inside goes in its job, as the page sends it (since
    # 2026-12-08), and Mesh Mode's controls hold the same while it shows.
    ribbed = {
        **wall_asked,
        "job": {**wall_asked["job"], "interior": "infill", "bottom_layers": 2, "roof_layers": 2},
    }
    planned = studio.plan({**ribbed, "print": _clay_asked(asked)})
    assert planned["ok"], planned.get("problems")
    started = studio.start_export(
        {
            **ribbed,
            "print": _clay_asked(asked),
            "folder": str(tmp_path),
            "file_type": "obj",
            "print_files": asked,
        }
    )
    while (status := studio.export_status(started["export_id"]))["state"] == "running":
        time.sleep(0.2)
    assert status["state"] == "finished", status
    theirs = status["print_files"]["clay"]["per_tile"]
    mine = planned["clay"]["per_tile"]
    assert list(mine) == list(theirs) and len(mine) == 6
    hollow = studio.plan({**wall_asked, "print": _clay_asked(MESH_MODE_ASKS)})["clay"]["per_tile"]
    for name, files in theirs.items():
        # The print files hold the ribs: far more clay than the walls alone.
        assert files["volume_mm3"] > 1.3 * hollow[name]["volume_mm3"], name
        for figure in ("volume_mm3", "print_seconds"):
            assert mine[name][figure] == pytest.approx(files[figure], rel=0.07), (name, figure)


# ------------------------------------------------------------- the sheet


def test_the_sheet_lists_every_tile_in_folder_order_with_a_box_to_tick(tmp_path: Path) -> None:
    plan = wall()
    counter = wall_clay.ClayCounter(plan, None, wall_clay.ClaySettings())
    written = rt.export_tiles(plan, tmp_path, counter=counter)
    sheet = (tmp_path / written["sheet"]).read_text(encoding="utf-8")
    assert sheet.count("<h2>Each tile</h2>") == 1
    table = each_tile(sheet)
    assert '<tr class="head"><th>Tile</th><th>Size, fired</th><th>Printing time</th>' in table
    rows = rows_of(table)
    names = [tile.name for tile in rt.wall_tiles(plan)]
    # Bottom row first, each row from the left: the order the files sort in.
    assert [row[0] for row in rows] == names
    files = sorted(path.name for path in tmp_path.iterdir() if path.suffix == ".obj")
    assert files == [f"{rt.file_stem(plan)}-{name}.obj" for name in names]
    assert (
        "Bottom row first, each row from the left: the order the files sort in the folder." in sheet
    )
    assert table.count('<span class="tick"></span>') == len(names)
    # With Print files off the save still counts each tile, said as about so much.
    totals = written["counted"]
    for row in rows:
        figures = totals["per_tile"][row[0]]
        assert row[2] == f"about {rt._hours(figures['print_seconds'])}"
        assert row[3] == f"about {rt._weight(figures['wet_weight_g'])}"
    assert "worked out from the wall, not read from a print file" in sheet
    clay = sheet.split("<h2>Clay and printing time</h2>", 1)[1]
    assert f"about {rt._weight(totals['wet_weight_g'])}" in clay
    # The heaviest tile's weight and time are both worked out, and both say so.
    heaviest = totals["heaviest"]
    assert (
        f"<th>The heaviest tile</th><td>{heaviest['name']}: "
        f"about {rt._weight(heaviest['wet_weight_g'])}, "
        f"about {rt._hours(heaviest['print_seconds'])}</td>"
    ) in clay
    assert "Worked out from the wall, with wet clay at 1.8 g per cm³" in clay
    # The list of tiles comes before the clay, as the sizes do.
    assert sheet.index("<h2>Each tile</h2>") < sheet.index("<h2>Clay and printing time</h2>")


def test_with_print_files_off_the_sheet_says_what_the_planner_says(tmp_path: Path) -> None:
    # A relief wall with a Weave, cut by an oval so the bricks along a row are
    # numbered again: the sheet a save writes with Print files off gives each
    # tile the figures the plan gave the page for it, by its name.
    from fastapi.testclient import TestClient
    from test_tessellations_api import EXPORT, PLAN, follow, loaded
    from test_tessellations_patterns import weave

    from clayline.webui.app import create_app

    client = TestClient(create_app())
    body = {
        "relief_id": loaded(client)["relief_id"],
        "job": {
            "wall_width_mm": 400,
            "columns": 4,
            "rows": 3,
            "design": "flat",
            "shape": "brick",
            "outline": "oval",
        },
        "pattern": weave(2.0),
        "print": _clay_asked(MESH_MODE_ASKS),
    }
    planned = client.post(PLAN, json={**body, "picture": True}).json()
    assert planned["ok"], planned["problems"]
    started = client.post(EXPORT, json={**body, "folder": str(tmp_path), "file_type": "obj"})
    status = follow(client, started.json()["export_id"])
    assert status["state"] == "finished", status
    assert status["print_files"] is None
    sheet = (Path(status["folder"]) / status["sheet"]).read_text(encoding="utf-8")
    rows = rows_of(each_tile(sheet))
    per_tile = planned["clay"]["per_tile"]
    assert [row[0] for row in rows] == list(per_tile)
    for name, _size, took, weighs, _tick in rows:
        assert took == f"about {rt._hours(per_tile[name]['print_seconds'])}", name
        assert weighs == f"about {rt._weight(per_tile[name]['wet_weight_g'])}", name


def test_with_print_files_the_list_gives_each_files_own_figures(tmp_path: Path) -> None:
    plan = wall()
    names = [tile.name for tile in rt.wall_tiles(plan)]
    given = {names[0]: (720000.0, 1334.0), names[1]: (360000.0, 61.0)}

    def print_file(tile: rt.TileMesh, name: str, content: bytes) -> tuple[bytes, int] | None:
        if tile.name not in given:
            return None
        volume, seconds = given[tile.name]
        return (
            f"; CLAYLINE_HEADER_START\n; stats.estimated_print_time_seconds={seconds:g}\n"
            f"; stats.body_volume_mm3={volume:g}\n; stats.wet_weight_g={volume * 0.0018:g}\n"
            "G1 X0\n"
        ).encode(), 0

    counter = wall_clay.ClayCounter(plan, None, wall_clay.ClaySettings())
    written = rt.export_tiles(plan, tmp_path, print_file=print_file, counter=counter)
    sheet = (tmp_path / written["sheet"]).read_text(encoding="utf-8")
    rows = {row[0]: row for row in rows_of(each_tile(sheet))}
    assert rows[names[0]][2:4] == ["22 minutes", "1.3 kg (2.9 lb)"]
    assert rows[names[1]][2:4] == ["1 minute", "648 g (22.9 oz)"]
    # A tile with no print file is counted from the wall.
    assert rows[names[2]][2].startswith("about ") and rows[names[2]][3].startswith("about ")
    # The totals are the print files' own, for the tiles that have one.
    assert "Wet clay, the 2 tiles that have a print file" in sheet


def test_a_wall_with_nothing_counted_lists_its_tiles_with_no_figures(tmp_path: Path) -> None:
    plan = wall()
    written = rt.export_tiles(plan, tmp_path)
    sheet = (tmp_path / written["sheet"]).read_text(encoding="utf-8")
    table = each_tile(sheet)
    assert '<tr class="head"><th>Tile</th><th>Size, fired</th><th>Printed</th></tr>' in table
    assert "Clay and printing time" not in sheet
    assert written["counted"] is None


def test_with_shrinkage_each_tiles_size_on_the_list_is_its_fired_size(tmp_path: Path) -> None:
    # The tiles are printed larger than they hang; the list gives the size on
    # the wall, as the sheet's sizes do.
    plan = wall(shrinkage_percent=12.0)
    written = rt.export_tiles(plan, tmp_path)
    sheet = (tmp_path / written["sheet"]).read_text(encoding="utf-8")
    wide, tall = rt.wall_facts(plan)["tile_fired"]
    printed = rt.wall_facts(plan)["tile_printed"]
    assert printed[0] > wide
    for row in rows_of(each_tile(sheet)):
        assert row[1] == f"{rt._length(wide)} wide by {rt._length(tall)} tall", row[0]


def test_a_smoothly_wall_has_one_table_of_its_tiles(tmp_path: Path) -> None:
    job = rt.TileJob(
        wall_width_mm=600.0,
        columns=6,
        rows=4,
        design="flat",
        tile_sizes="smooth",
        grow_point=(0.5, 0.5, 0.25),
    )
    plan = rt.plan_wall(rt.blank_relief(400 / 600), job)
    assert plan.ok, plan.problems
    counter = wall_clay.ClayCounter(plan, None, wall_clay.ClaySettings())
    written = rt.export_tiles(plan, tmp_path, counter=counter)
    sheet = (tmp_path / written["sheet"]).read_text(encoding="utf-8")
    assert sheet.count("<h2>Each tile</h2>") == 1
    table = each_tile(sheet)
    assert (
        '<tr class="head"><th>Tile</th><th>Size, fired</th><th>Stands</th>'
        "<th>Printing time</th><th>Wet clay</th><th>Printed</th></tr>"
    ) in table
    rows = rows_of(table)
    assert [row[0] for row in rows] == [tile.name for tile in rt.wall_tiles(plan)]
    for row in rows:
        assert " along its layers by " in row[1] and row[2].startswith("on the edge nearest its ")
        assert row[3].startswith("about ") and row[4].startswith("about ")


# ------------------------------------------------------------- the card

_CARD = r"""
  const tileClay = () => ({ shown: shown("#tessTileClay"), words: words("#tessTileClay") });
  // The figures the studio app gives for the plan asked for last.
  const planned = async () => {
    const body = bodies(PLAN).at(-1);
    const answer = await server(PLAN, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...body, picture: false }),
    });
    return (await answer.json()).clay;
  };
"""


def _figures(tile: dict[str, Any]) -> str:
    grams = tile["wet_weight_g"]
    weight = f"{grams / 1000:,.1f} kg" if grams >= 1000 else f"{round(grams):,} g"
    seconds = round(tile["print_seconds"])
    if seconds < 60:
        took = f"{seconds} s"
    elif seconds < 3600:
        took = f"{seconds // 60}m {seconds % 60}s"
    else:
        minutes = round(tile["print_seconds"] / 60)
        took = f"{minutes // 60:,}h {minutes % 60}m"
    return f"{weight} of wet clay · {took} to print"


def test_a_picked_tiles_card_says_its_own_clay_and_printing_time() -> None:
    out = _run(
        _CARD
        + r"""
  await smallWall(2, 1);
  out.none = tileClay();
  point("click", 50, 50);
  await settle(500);
  out.picked = { ...tileClay(), name: wall.state().selected.name, clay: await planned() };
  out.title = $("#tessClayReadout").title;
  // While the wall is worked out again the line is gone.
  type("#tessWallWidth", 170);
  out.working = tileClay();
  await settle(1000);
  // A solid inside, chosen under Inside each tile, where Mesh Mode's own
  // controls hold the wall's values while it shows (since 2026-12-08).
  click('input[name="weaveInterior"][value="solid"]');
  await settle(1000);
  out.solid = { ...tileClay(), clay: await planned() };
  click('input[name="weaveInterior"][value="hollow"]');
  await settle(1000);
  // Supports on, under Inside each tile: the count leaves them out, and the
  // line says so.
  click("#tessSupports");
  await settle(1000);
  out.supports = { ...tileClay(), clay: await planned(), print: bodies(PLAN).at(-1).print };
  click("#tessSupports");
  await settle(1000);
  // A save of this same wall: the tile's print file gives its own figures.
  const name = wall.state().selected.name;
  const done = {
    state: "finished", done: 2, total: 2, folder: FOLDER, sheet: SHEET, picture: "w.png",
    message: null,
    print_files: {
      made: 2, without: [], warned: [],
      clay: {
        tiles: 2, volume_mm3: 800000, wet_weight_g: 1440, print_seconds: 2668,
        heaviest: { name, volume_mm3: 400000, wet_weight_g: 720, print_seconds: 1334 },
        per_tile: { [name]: { volume_mm3: 400000, wet_weight_g: 720, print_seconds: 1334 } },
      },
    },
  };
  save = { start: [{ export_id: "export_1", folder: FOLDER, total: 2 }], statuses: [[done]] };
  click("#tessSaveAllButton");
  await settle(1500);
  out.saved = tileClay();
  out.savedAsked = posted.map((body) => Object.keys(body).sort());
  // Another wall: the print files no longer stand.
  type("#tessWallWidth", 180);
  await settle(1500);
  out.moved = { ...tileClay(), clay: await planned() };
"""
    )
    assert out["none"]["shown"] is False
    picked = out["picked"]
    name = picked["name"]
    assert picked["shown"] is True
    assert picked["words"] == f"About {_figures(picked['clay']['per_tile'][name])}"
    # The wall line's tooltip no longer names the picked tile.
    assert "The tile you picked" not in out["title"]
    assert out["working"] == {"shown": False, "words": ""}
    solid = out["solid"]
    assert solid["words"] == f"At least {_figures(solid['clay']['per_tile'][name])}"
    supports = out["supports"]
    assert supports["print"]["supports"] is True
    assert supports["words"] == (
        f"About {_figures(supports['clay']['per_tile'][name])}, without supports"
    )
    assert out["saved"] == {
        "shown": True,
        "words": "720 g of wet clay · 22m 14s to print, from its print file",
    }
    # The save kept the wall's clay settings, so it counts every tile.
    assert all("print" in keys for keys in out["savedAsked"])
    moved = out["moved"]
    assert moved["words"] == f"About {_figures(moved['clay']['per_tile'][name])}"
