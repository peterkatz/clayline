"""A wall borrows the editors. It owns its artwork and its tiles' local edits."""

from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_tessellations_api import MESH_MODE_ASKS
from test_tessellations_page import _run
from test_tessellations_same_pattern import (
    WALL_PAGE,
    mesh_mode_prints,
    moves,
    planned,
    saved,
    two_weaves,
    wall,
    with_image,
)
from weave_page_rig import run_page

from clayline import same_pattern
from clayline.webui.app import create_app
from clayline.webui.weave_payload import resolve_pattern

STUDIO = """
    window.claylineWallStudio = {};
    const api = window.claylineWeaveMode.surface;
    const switchMode = async (mode) => { click("#"+mode+"ModeButton"); await settle(1000); };
    const edit = async (fields) => { api.edit([{fields}]); await settle(1000); };
    const summary = () => {
      const p = page.patternObject();
      return [p.name, p.settings.amplitude, p.images?.length || 0, p.extra_weaves?.length || 0];
    };
    await switchMode("weave");
    await edit({shape:"sine", amplitude:2.75});
    await api.images.choose("01-slipstream",true);
    await settle(500);
    out.pot = summary();
    await switchMode("tessellations");
"""


def test_new_wall_and_form_keep_separate_artwork_and_history() -> None:
    result = _run(
        STUDIO
        + WALL_PAGE
        + """
          out.blank = summary();
          await edit({shape:"triangle", amplitude:0.8,
                      swell_mode:"linear", swell_axis:"round", swell_amount:0.55});
          await switchMode("weave");
          out.stillPot = summary();
          await switchMode("tessellations");
          out.stillWall = summary();
          const fade = page.patternObject().settings;
          out.wallFade = [fade.swell_mode, fade.swell_axis, fade.swell_amount];
          wall.newBlank();
          await settle(1000);
          out.fresh = summary();
          wall.undo();
          await settle(1000);
          out.undone = summary();
          await switchMode("weave");
          out.potAgain = summary();
        """,
        studio_controls=True,
    )
    assert result["pot"] == result["stillPot"] == result["potAgain"] == ["sine", 2.75, 1, 0]
    assert result["blank"] == result["fresh"] == ["flat", 1, 0, 0]
    assert result["stillWall"] == result["undone"] == ["triangle", 0.8, 0, 0]
    assert result["wallFade"] == ["linear", "round", 0.55]


def test_opening_a_wall_from_another_mode_keeps_placement_and_tile_changes() -> None:
    # Start a new page for Open. An existing wall may already have the same layers.
    saved_wall = _run(
        STUDIO
        + WALL_PAGE
        + """
          await api.images.choose("64-marigold-vine",true);
          await settle(1000);
          wall.surface.place("same", "images");
          await settle(1000);
          point("click", 25, 125);
          await settle(300);
          await openTile();
          api.images.edit({amplitude: 0.6, layer_skip_enabled: true, layer_skip_off: 0});
          await switchMode("tessellations");
          const blobs = [];
          URL.createObjectURL = (blob) => { blobs.push(blob); return "blob:wall"; };
          if (!wall.saveProject()) throw new Error("Save project kept nothing");
          for (let n = 0; n < 200 && !blobs.length; n++) await settle(100);
          out.file = Buffer.from(await blobs.at(-1).arrayBuffer()).toString("base64");
        """,
        studio_controls=True,
    )
    for mode in ("tiles", "weave"):
        result = run_page(
            f"const file = '{saved_wall['file']}', mode = '{mode}';"
            + """
              window.claylineWallStudio = {};
              const wall = window.claylineTessellations;
              click("#" + mode + "ModeButton");
              await settle(500);
              if (mode === "weave") {
                await weaveMode.surface.images.choose("01-slipstream", true);
                await settle(500);
              }
              const project = await codec.read(Buffer.from(file, "base64"));
              out.saved = project.settings.job.image_lays;
              await wall.openProject(project, "marigold.clayline");
              await settle(1000);
              const {job, plan} = wall.state();
              out.opened = [plan.ok, job.image_lays, page.patternObject().images[0].source_id];
              out.own = Object.values(job.tile_settings || {}).map(tile => tile.images[0]);
              click("#weaveModeButton");
              await settle(500);
              out.meshImages = (page.patternObject().images || []).map(row => row.source_id);
            """,
            tessellations=True,
            studio_controls=True,
        )
        assert result["saved"] == ["same"]
        assert result["opened"] == [True, ["same"], "64-marigold-vine"]
        (tile,) = result["own"]
        assert tile["amplitude"] == 0.6 and tile["layer_skip_off"] == 0
        assert result["meshImages"] == (["01-slipstream"] if mode == "weave" else [])


def test_wall_wins_for_the_fields_changed_after_the_tile_edit() -> None:
    result = _run(
        STUDIO
        + WALL_PAGE
        + """
          await edit({shape:"sine", amplitude:1.75});
          point("click", 25, 125);
          await settle(300);
          await openTile();
          out.asSeen = summary();
          await edit({amplitude:1.25,flow_lobes:1.12});
          await api.images.choose("01-slipstream",true);
          await settle(500);
          await switchMode("tessellations");
          out.wall = summary();
          out.own = wall.state().job.tile_settings;
          await edit({amplitude:2.5});
          out.override = wall.state().job.tile_settings;
          await switchMode("weave");
          out.reopened = summary();
          out.flow = page.patternObject().settings.flow_lobes;
          await switchMode("tessellations");
          out.after = summary();
          await edit({flow_lobes:1.33});
          await switchMode("weave");
          out.newFlow = page.patternObject().settings.flow_lobes;
        """,
        studio_controls=True,
    )
    assert result["asSeen"] == result["wall"] == ["sine", 1.75, 0, 0]
    assert len(result["own"]) == 1
    (key,) = result["own"]
    assert result["own"][key]["weaves"][0]["amplitude"] == 1.25
    assert result["own"][key]["images"][0]["local"] is True
    assert "amplitude" not in result["override"][key]["weaves"][0]
    assert result["reopened"] == ["sine", 2.5, 1, 0]
    assert result["after"] == ["sine", 2.5, 0, 0]
    assert result["flow"] == 1.12
    assert result["newFlow"] == 1.33


def test_previous_tile_stays_detached_when_a_new_wall_reuses_the_name() -> None:
    result = _run(
        STUDIO
        + WALL_PAGE
        + """
          point("click", 25, 125);
          await settle(300);
          await openTile();
          await edit({shape:"sine",amplitude:1.35});
          await switchMode("tessellations");
          wall.newBlank();
          await settle(1000);
          await edit({shape:"triangle",amplitude:0.85});
          await switchMode("weave");
          out.oldTile = summary();
          await edit({amplitude:1.45});
          await switchMode("tessellations");
          out.newWall = summary();
          out.own = wall.state().job.tile_settings ?? null;
          await switchMode("weave");
          out.edited = summary();
        """,
        studio_controls=True,
    )
    assert result["oldTile"] == ["sine", 1.35, 0, 0]
    assert result["newWall"] == ["triangle", 0.85, 0, 0]
    assert not result["own"]
    assert result["edited"] == ["sine", 1.45, 0, 0]


def test_only_decorated_tile_on_a_plain_wall_keeps_its_own_layers() -> None:
    result = _run(
        STUDIO
        + WALL_PAGE
        + """
          point("click", 25, 125);
          await settle(300);
          await openTile();
          out.held = meshRow().held;
          await edit({shape:"triangle", amplitude:1.25});
          await api.images.choose("01-slipstream",true);
          await settle(500);
          api.add();
          await edit({shape:"sine", amplitude:0.75});
          out.tile = summary();
          await switchMode("tessellations");
          out.wall = summary();
          out.own = wall.state().job.tile_settings;
          out.drawn = wall.state().plan.lay;
          await switchMode("weave");
          out.again = summary();
          await switchMode("tessellations");
          out.unchanged = wall.state().job.tile_settings;
        """,
        studio_controls=True,
    )
    assert result["held"]
    assert result["wall"] == ["flat", 1, 0, 0]
    assert result["tile"] == result["again"] == ["triangle", 1.25, 1, 1]
    assert len(result["own"]) == 1
    (key,) = result["own"]
    assert result["drawn"]["tiles"][key]["own"]
    assert result["own"] == result["unchanged"]


def test_single_tile_layers_print_without_changing_a_neighbor(tmp_path: Path) -> None:
    base = deepcopy(MESH_MODE_ASKS["path"]["pattern"])
    base["settings"]["wave_on"] = False
    pattern = two_weaves(amplitude=0.65)
    extra = pattern["extra_weaves"][0]
    own = {
        "weaves": [
            None,
            {
                **extra["settings"],
                **{k: extra[k] for k in same_pattern.WEAVE_PARTS},
                "local": True,
                "lay": "same",
            },
        ],
        "images": [
            {
                **with_image()["images"][0],
                "local": True,
                "lay": "same",
                "layer_skip_enabled": True,
                "layer_skip_off": 0,
            }
        ],
    }
    client = TestClient(create_app())
    asked = {**wall(140, 60, 2, 1), "pattern": base}
    first, neighbor = planned(client, asked)["names"][0]
    _, before = saved(client, tmp_path, asked)
    asked["job"]["tile_settings"] = {first: own}
    plan = planned(client, asked)
    lay = plan["lay"]["tiles"]
    assert lay[first]["own"] and not lay[neighbor]["own"]
    assert lay[first]["wall_lay"]["images"] == ["same"]
    status, folder = saved(client, tmp_path, asked)
    one = next(item for item in status["groups"] if first in item["tiles"])
    other = next(item for item in status["groups"] if neighbor in item["tiles"])
    expected = mesh_mode_prints(
        client,
        one["file"],
        (folder / one["file"]).read_bytes(),
        same_pattern.apply_own(base, own),
        wall_lay=lay[first]["wall_lay"],
    )
    assert expected == (folder / one["print_file"]).read_bytes()
    assert moves((folder / other["print_file"]).read_bytes()) == moves(
        next(before.glob(f"*-{neighbor}.gcode")).read_bytes()
    )
    assert moves(expected) != moves((folder / other["print_file"]).read_bytes())


def test_new_tile_flow_works_in_a_version_one_wall_and_rejects_bad_flags() -> None:
    base = deepcopy(MESH_MODE_ASKS["path"]["pattern"])
    own = {"weaves": [{"flow_lobes": 1.5, "wave_on": None}]}
    changed = same_pattern.apply_own(base, own)
    assert resolve_pattern({"pattern": changed}).settings.flow_lobes == 1.5
    assert base != changed and base == MESH_MODE_ASKS["path"]["pattern"]
    with pytest.raises(ValueError, match="local"):
        same_pattern.read_tile_settings({"tile": {"images": [{"local": "maybe"}]}})
