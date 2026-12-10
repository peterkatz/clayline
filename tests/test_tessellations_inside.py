"""A wall keeps its own Bottom, Interior, Supports and Vase mode.

Requested 2026-12-08: a tile's print file had a three-layer bottom because Mesh
Mode's Bottom layers was left at 3 from a pot.  Tiles now print no bottom
unless the wall asks for one, and a wall's Inside is its own: a pot's settings
in Mesh Mode never go into the tiles (docs/plan-size-fields-and-outline-shapes.md,
sections 7b and 11).

Every wall here is one or two small tiles of a blank relief.
"""

from __future__ import annotations

import copy
import json
import re
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_tessellations_api import EXPORT, MESH_MODE_ASKS, PLAN, follow, woven

from clayline import relief_tiles
from clayline.webui import tessellations_work
from clayline.webui.app import create_app

# A blank wall of one flat tile, and one tall enough for a cleat.
FLAT = {"wall_width_mm": 60.0, "columns": 1, "rows": 1, "design": "flat"}
CLEAT = {"wall_width_mm": 135.0, "columns": 1, "rows": 1, "design": "cleat"}
BLANK = {"height_mm": 80.0}


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


@pytest.fixture(autouse=True)
def every_save_is_over() -> Iterator[None]:
    """No test leaves tiles still being written behind it."""

    yield
    for thread in threading.enumerate():
        if thread.name == "clayline-tessellations-save":
            thread.join(60.0)
            assert not thread.is_alive()


def a_pots_settings() -> dict[str, Any]:
    """Mesh Mode as a pot left it: three bottom layers, ribs inside, supports
    and Vase mode on, ribs set to their own spacing."""

    asked = copy.deepcopy(MESH_MODE_ASKS)
    asked["slice"].update({"z_blend": True, "supports_enabled": True})
    asked["path"]["support_settings"] = {"enabled": True, "foot": {"enabled": True}}
    asked["path"]["pattern"]["settings"].update(
        {
            "bottom_layers": 3,
            "z_blend": True,
            "interior": "infill",
            "infill_spacing_beads": 4.5,
            "infill_cap_layers": 2,
            "infill_base_layers": 1,
        }
    )
    return asked


def requests_for(job: dict[str, Any], asked: dict[str, Any], tmp_path: Path) -> list[dict]:
    """What a save asks Mesh Mode for each tile of a wall of ``job``."""

    seen: list[dict[str, Any]] = []

    def print_file(content: bytes, name: str, **kwargs: Any) -> tuple[bytes, int]:
        seen.append(copy.deepcopy(kwargs["asked"]))
        return b"; made\n", 0

    work = tessellations_work.Tessellations(print_file=print_file)
    started = work.start_export(
        {
            "blank": BLANK,
            "job": job,
            "folder": str(tmp_path),
            "file_type": "obj",
            "print_files": asked,
        }
    )
    for thread in threading.enumerate():
        if thread.name == "clayline-tessellations-save":
            thread.join(60.0)
    status = work.export_status(started["export_id"])
    assert status["state"] == "finished", status
    assert seen
    return seen


def test_a_wall_starts_with_no_bottom_hollow_and_no_supports_or_vase_mode() -> None:
    job = tessellations_work.defaults()["job"]
    assert (
        job["bottom_layers"],
        job["interior"],
        job["roof_layers"],
        job["supports"],
        job["vase"],
    ) == (0, "hollow", 0, False, False)


def test_a_pots_bottom_infill_supports_and_vase_mode_never_reach_a_walls_print_files(
    tmp_path: Path,
) -> None:
    asked = a_pots_settings()
    kept = json.dumps(asked, sort_keys=True)
    (sent,) = requests_for(FLAT, asked, tmp_path)
    # Mesh Mode's own request is left as it was.
    assert json.dumps(asked, sort_keys=True) == kept
    settings = sent["path"]["pattern"]["settings"]
    assert settings["bottom_layers"] == 0
    assert not any(key.startswith("infill_") or key == "interior" for key in settings)
    assert settings["z_blend"] is False and sent["slice"]["z_blend"] is False
    assert sent["slice"]["supports_enabled"] is False
    assert sent["path"]["support_settings"] == {"enabled": False, "foot": {"enabled": True}}


def test_the_walls_own_bottom_reaches_its_print_files_and_leaves_mesh_modes(
    tmp_path: Path,
) -> None:
    asked = a_pots_settings()
    (sent,) = requests_for({**FLAT, "bottom_layers": 2}, asked, tmp_path)
    assert sent["path"]["pattern"]["settings"]["bottom_layers"] == 2
    assert asked["path"]["pattern"]["settings"]["bottom_layers"] == 3


def test_ribs_close_the_edge_a_tile_stands_on_and_its_last_edge_with_mesh_modes_spacing(
    tmp_path: Path,
) -> None:
    asked = a_pots_settings()
    (sent,) = requests_for(
        {**FLAT, "interior": "infill", "bottom_layers": 2, "roof_layers": 3}, asked, tmp_path
    )
    settings = sent["path"]["pattern"]["settings"]
    assert settings["interior"] == "infill"
    # Under ribs the edge a tile stands on is closed by Mesh Mode's Base layers.
    assert (settings["infill_base_layers"], settings["infill_cap_layers"]) == (2, 3)
    assert settings["bottom_layers"] == 0 and settings["z_blend"] is False
    # What the wall does not choose stays as Mesh Mode has it.
    assert settings["infill_spacing_beads"] == 4.5


def test_vase_mode_and_supports_set_on_the_wall_reach_its_print_files(tmp_path: Path) -> None:
    asked = copy.deepcopy(MESH_MODE_ASKS)
    asked["path"]["pattern"]["settings"]["seam"] = "scatter"
    (vase,) = requests_for({**FLAT, "vase": True}, asked, tmp_path)
    assert vase["slice"]["z_blend"] is True
    assert vase["path"]["pattern"]["settings"]["z_blend"] is True
    # As Mesh Mode's own switch does, Vase mode chains the seam.
    assert vase["path"]["pattern"]["settings"]["seam"] == "chained"
    (held,) = requests_for({**FLAT, "supports": True}, asked, tmp_path)
    assert held["slice"]["supports_enabled"] is True
    assert held["path"]["support_settings"] == {"enabled": True}


def test_a_patterned_walls_own_supports_stop_its_save_with_where_to_turn_them_off(
    tmp_path: Path,
) -> None:
    pattern = woven()
    asked = copy.deepcopy(MESH_MODE_ASKS)
    asked["path"]["pattern"] = pattern
    work = tessellations_work.Tessellations(print_file=lambda *a, **k: (b"", 0))
    payload = {
        "blank": BLANK,
        "job": {**FLAT, "supports": True},
        "pattern": pattern,
        "folder": str(tmp_path),
        "print_files": asked,
    }
    with pytest.raises(tessellations_work.UiRequestError) as refused:
        work.start_export(payload)
    assert "Turn Supports off under Inside each tile" in str(refused.value)
    # Mesh Mode's own supports, left on from a pot, no longer stop it.
    asked["slice"]["supports_enabled"] = True
    asked["path"]["support_settings"] = {"enabled": True}
    started = work.start_export({**payload, "job": FLAT})
    assert started["total"] == 1


def test_a_one_line_tile_keeps_no_bottom_hollow_and_no_supports_or_vase_mode(
    tmp_path: Path,
) -> None:
    job = {
        **FLAT,
        "design": "line",
        "bottom_layers": 4,
        "interior": "solid",
        "supports": True,
        "vase": True,
    }
    made, problems = tessellations_work._job(job)
    assert problems == [] and made is not None
    assert (made.bottom_layers, made.interior, made.supports, made.vase) == (
        0,
        "hollow",
        False,
        False,
    )
    (sent,) = requests_for(job, a_pots_settings(), tmp_path)
    settings = sent["path"]["pattern"]["settings"]
    assert (settings["bottom_layers"], settings["interior"], settings["z_blend"]) == (
        0,
        "hollow",
        False,
    )
    assert sent["slice"]["supports_enabled"] is False


def test_what_an_inside_does_not_read_goes_back_to_its_start_and_bad_ones_are_refused() -> None:
    solid, _ = tessellations_work._job(
        {**FLAT, "interior": "solid", "bottom_layers": 3, "vase": True}
    )
    assert solid is not None and (solid.bottom_layers, solid.vase) == (0, False)
    hollow, _ = tessellations_work._job({**FLAT, "roof_layers": 3, "bottom_layers": 2})
    assert hollow is not None and (hollow.roof_layers, hollow.bottom_layers) == (0, 2)
    ribs, _ = tessellations_work._job({**FLAT, "interior": "infill", "roof_layers": 3})
    assert ribs is not None and ribs.roof_layers == 3
    _, problems = tessellations_work._job({**FLAT, "bottom_layers": -1})
    assert problems == ["Close the edge it stands on must be a whole number, 0 or more."]
    _, problems = tessellations_work._job({**FLAT, "interior": "infill", "roof_layers": 1.5})
    assert problems == ["Close the last edge must be a whole number, 0 or more."]
    for bad in ({"interior": "lattice"}, {"supports": "yes"}, {"vase": 1}):
        with pytest.raises(tessellations_work.UiRequestError):
            tessellations_work._job({**FLAT, **bad})


def test_the_clay_count_takes_the_walls_inside_not_mesh_modes(client: TestClient) -> None:
    pots = {"interior": "solid", "bottom_layers": 3}
    asked = {"blank": BLANK, "job": FLAT, "print": pots}
    plain = client.post(PLAN, json={"blank": BLANK, "job": FLAT}).json()
    with_pot = client.post(PLAN, json=asked).json()
    assert with_pot["clay"] == plain["clay"] and plain["clay"]["solid_inside"] is False
    solid = client.post(PLAN, json={**asked, "job": {**FLAT, "interior": "solid"}}).json()
    assert solid["clay"]["solid_inside"] is True
    assert solid["clay"]["volume_mm3"] > plain["clay"]["volume_mm3"]


_PARAMETER = re.compile(r"^; parameter\.(\w+)=(.*)$", re.MULTILINE)


def test_a_walls_real_print_file_has_no_bottom_while_mesh_mode_has_three(
    client: TestClient, tmp_path: Path
) -> None:
    asked = a_pots_settings()
    asked["slice"]["supports_enabled"] = False
    asked["path"]["support_settings"] = {"enabled": False}
    started = client.post(
        EXPORT,
        json={"blank": BLANK, "job": CLEAT, "folder": str(tmp_path), "print_files": asked},
    )
    assert started.status_code == 200, started.text
    status = follow(client, started.json()["export_id"])
    assert status["state"] == "finished", status
    assert status["print_files"]["made"] == 1 and status["print_files"]["without"] == []
    (gcode,) = Path(started.json()["folder"]).glob("*.gcode")
    parameters = dict(_PARAMETER.findall(gcode.read_text(encoding="utf-8")))
    assert parameters["bottom_layers"] == "0"
    assert parameters["z_blend"] == "false"
    assert parameters.get("interior", "hollow") == "hollow"


def test_the_tile_maker_never_reads_the_walls_inside() -> None:
    relief = relief_tiles.blank_relief(80.0 / 135.0)
    plain = relief_tiles.plan_wall(relief, relief_tiles.TileJob(**{**CLEAT}))
    inside = relief_tiles.plan_wall(
        relief, relief_tiles.TileJob(**CLEAT, bottom_layers=3, interior="infill", roof_layers=2)
    )
    built = relief_tiles.obj_text(relief_tiles.build_tile(plain, 0, 0), title="t")
    assert built == relief_tiles.obj_text(relief_tiles.build_tile(inside, 0, 0), title="t")
    assert relief_tiles.wall_facts(plain) == relief_tiles.wall_facts(inside)


def _tile_print_file(
    job: relief_tiles.TileJob, height: float, asked: dict[str, Any]
) -> tuple[bytes, int]:
    from clayline.webui.app import wall_tile_print_file

    plan = relief_tiles.plan_wall(relief_tiles.blank_relief(height / job.wall_width_mm), job)
    assert plan.ok, plan.problems
    request = tessellations_work._inside_request(
        tessellations_work._print_request(asked, None), plan.job
    )
    if plan.one_line:
        request = tessellations_work._one_line_request(request)
    tile = relief_tiles.build_tile(plan, 0, 0)
    return wall_tile_print_file(
        relief_tiles.obj_text(tile, title="t").encode("utf-8"),
        f"t-{plan.tile_name(0, 0)}.obj",
        profile=job.profile,
        coil_mm=job.coil_mm,
        layer_mm=job.layer_mm,
        asked=request,
    )


@pytest.mark.parametrize(
    ("design", "edge", "width"),
    [("cleat", "left", 135.0), ("flat", "bottom", 120.0), ("line", "left", 60.0)],
)
def test_with_no_bottom_the_lead_in_ring_runs_into_each_wall_tile(
    design: str, edge: str, width: float
) -> None:
    job = relief_tiles.TileJob(wall_width_mm=width, columns=1, rows=1, design=design, stand_on=edge)
    gcode, warnings = _tile_print_file(job, 90.0, copy.deepcopy(MESH_MODE_ASKS))
    assert "lead-in ring" in gcode.decode("utf-8") and warnings == 0


@pytest.mark.parametrize(("bottom", "interior"), [(1, "hollow"), (0, "infill"), (0, "solid")])
def test_a_wall_tile_the_ring_cannot_run_into_is_the_plain_pile_job_with_no_warning(
    bottom: int, interior: str
) -> None:
    job = relief_tiles.TileJob(
        wall_width_mm=120.0,
        columns=1,
        rows=1,
        design="flat",
        bottom_layers=bottom,
        interior=interior,
    )
    ring = copy.deepcopy(MESH_MODE_ASKS)
    pile = copy.deepcopy(MESH_MODE_ASKS)
    del pile["path"]["lead_in"]
    with_ring, warned = _tile_print_file(job, 80.0, ring)
    assert warned == 0
    assert with_ring == _tile_print_file(job, 80.0, pile)[0]


# ------------------------------------------------------------- on the page
#
# Mesh Mode's own Inside, Vase mode and Supports controls are lent to the
# wall's rail, holding the wall's values (requested 2026-12-08). Mesh Mode's
# settings are saved under "clayline-ui-state.v1", which the Mac app keeps
# across launches, so these runs prove that the wall's values (no bottom,
# hollow, and anything typed on the wall or on a wall tile) never land there
# or in a pot's job: on the wall's rail, with a wall tile open in Mesh Mode,
# and with a pot loaded again.

_INSIDE_PAGE = r"""
  const STORE = "clayline-ui-state.v1";
  const stored = () => JSON.parse(localStorage.getItem(STORE) || "null")?.modes?.weave || null;
  const flush = async () => {
    await settle(1000);
    weaveMode.commitPending();
  };
  // What a pot's job would carry of its Inside, Vase mode and Supports.
  const INSIDE = [
    "bottom_layers", "z_blend", "seam", "overlap_fraction", "bottom_alternate", "interior",
    "solid_pattern", "infill_pattern", "infill_spacing_beads", "infill_angle_deg",
    "infill_base_layers", "infill_cap_layers", "infill_ramp_layers",
  ];
  const insideOf = (snapshot) => {
    if (!snapshot) return null;
    const settings = JSON.parse(snapshot.pattern_json).settings;
    return {
      settings: Object.fromEntries(INSIDE.map((key) => [key, settings[key] ?? null])),
      supports: snapshot.support_settings || null,
    };
  };
  // The whole saved job, with only Clay flow left out: it is shared with
  // the wall, and a change to it there is how a save on the rail is seen.
  const withoutFlow = (snapshot) => {
    if (!snapshot) return null;
    const { flow_multiplier: _flow, ...rest } = snapshot.export;
    return JSON.stringify({ ...snapshot, export: rest });
  };
  // The same, with Weave 1's switch left out too: a wall tile opened in Mesh
  // Mode turns Weave 1 off, as it did before, and that is not its Inside.
  const withoutWeaveOne = (snapshot) => {
    if (!snapshot) return null;
    const pattern = JSON.parse(snapshot.pattern_json);
    delete pattern.settings.wave_on;
    return withoutFlow({ ...snapshot, pattern_json: JSON.stringify(pattern) });
  };
  const shows = () => ({
    bottom: $("#weaveBottomLayers").value,
    interior: $$('input[name="weaveInterior"]').find((input) => input.checked)?.value,
    vase: $("#weaveZBlend").checked,
    supports: page.S.supports.enabled,
  });
  const KEYS = ["bottom_layers", "interior", "roof_layers", "supports", "vase"];
  const pick = (job) => Object.fromEntries(KEYS.map((key) => [key, job[key]]));
  const potStage = async () => {
    await flush();
    return {
      saved: insideOf(stored()), whole: withoutFlow(stored()),
      wholeButWeaveOne: withoutWeaveOne(stored()),
      job: insideOf(page.weaveSettingsSnapshot()), flow: stored()?.export?.flow_multiplier,
    };
  };

  // The pot, set in Mesh Mode first.
  click("#weaveModeButton");
  await settle(1000);
  await setThePot();
  out.pot = await potStage();
  out.potShows = shows();

  // The wall's rail: its own values in Mesh Mode's controls.
  click("#tessellationsModeButton");
  await smallWall(2, 1);
  out.railShows = shows();
  out.railJob = pick(wall.state().job);
  // Typed on the wall's rail: the wall's, and only the wall's.
  type("#weaveBottomLayers", 2);
  await settle(1000);
  // Clay flow is shared with Mesh Mode: changed on the rail it is saved, so a
  // save on the rail is seen to happen.
  type("#weaveFlow", 1.2);
  out.rail = await potStage();
  out.railTyped = { shows: shows(), job: pick(wall.state().job), sent: pick(jobs().at(-1)) };

  // A wall tile opened in Mesh Mode takes the wall's values with it.
  point("click", 50, 50);
  click("#tessOpenTileButton");
  await settle(4000);
  out.tileShows = shows();
  out.banner = {
    shown: !$("#weaveWallTileBanner").hidden, words: words("#weaveWallTileBannerText"),
  };
  out.tileJob = insideOf({
    pattern_json: JSON.stringify(page.patternObject()), support_settings: page.S.supports,
  });
  // Changed on the tile: for this tile only.
  type("#weaveBottomLayers", 5);
  out.tile = await potStage();
  out.tileTyped = shows();
  // Back to the wall: the wall kept its own.
  click("#weaveBackToWall");
  await settle(1000);
  out.wallAgain = {
    mode: document.body.dataset.claylineMode, shows: shows(), job: pick(wall.state().job),
  };
  click("#weaveModeButton");
  await settle(1000);
  out.tileAgain = shows();

  // A pot loaded again has its own back.
  const input = $("#weaveFileInput");
  input.files = [new File([Buffer.from(BUMP, "base64")], "pot.obj")];
  input.dispatchEvent(new Event("change", { bubbles: true }));
  await settle(4000);
  out.potAgainShows = shows();
  out.bannerAgain = !$("#weaveWallTileBanner").hidden;
  out.potAgain = await potStage();
  // One Undo goes back to the tile, with the tile's values; still only the
  // pot's are saved. Redo brings the pot back.
  weaveMode.undo();
  await settle(4000);
  out.undoneShows = shows();
  out.undone = await potStage();
  weaveMode.redo();
  await settle(4000);
  out.redoneShows = shows();
  out.redone = await potStage();
"""


def _inside_run(set_the_pot: str) -> dict[str, Any]:
    from test_tessellations_page import _run

    return _run(
        "const setThePot = async () => {\n" + set_the_pot + "\n};\n" + _INSIDE_PAGE,
        studio_controls=True,
    )


@pytest.fixture
def home(tmp_path: Path) -> Iterator[Path]:
    """The potter's home folder, a scratch one: the panel starts with a folder in it."""

    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("HOME", str(tmp_path))
        yield tmp_path


def _the_pots_own_throughout(out: dict[str, Any], *, whole_after_tile: bool = True) -> None:
    pot = out["pot"]
    assert pot["saved"] == pot["job"]
    # On the rail, with a wall tile open, and with a pot loaded again, the
    # saved job is the pot's, whole, and so is what a pot's job carries.
    for stage in ("rail", "tile", "potAgain", "undone", "redone"):
        assert out[stage]["saved"] == pot["saved"], stage
        if whole_after_tile or stage == "rail":
            assert out[stage]["wholeButWeaveOne"] == pot["wholeButWeaveOne"], stage
    # Weave 1's switch too, on the rail; a wall tile turns Weave 1 off and a
    # pot loaded after it finds it off, as before.
    assert out["rail"]["whole"] == pot["whole"]
    assert out["potAgain"]["job"] == pot["job"]
    assert out["redone"]["job"] == pot["job"]
    # Each of those really saved: Clay flow, changed on the rail, is there.
    assert pot["flow"] == 1
    assert out["rail"]["flow"] == pytest.approx(1.2)


def test_a_walls_inside_never_reaches_a_pots_saved_settings_or_its_job(home: Path) -> None:
    out = _inside_run(
        r"""
  type("#weaveBottomLayers", 3);
  toggle("#weaveZBlend", true);
  toggle("#weaveSupportFoot", true);
  type("#weaveBottomOverlap", 0.35);
  toggle("#weaveBottomAlternate", true);
"""
    )
    pot_shows = {"bottom": "3", "interior": "hollow", "vase": True, "supports": True}
    wall_starts = {"bottom": "0", "interior": "hollow", "vase": False, "supports": False}
    assert out["potShows"] == pot_shows
    assert out["pot"]["saved"]["settings"]["bottom_layers"] == 3
    assert out["pot"]["saved"]["settings"]["z_blend"] is True
    assert out["pot"]["saved"]["supports"]["enabled"] is True
    # The wall starts with no bottom, hollow, no vase mode and no supports.
    assert out["railShows"] == wall_starts
    assert out["railJob"] == {
        "bottom_layers": 0,
        "interior": "hollow",
        "roof_layers": 0,
        "supports": False,
        "vase": False,
    }
    # Typed on the rail, it is the wall's, and the plan is asked for it.
    assert out["railTyped"]["shows"]["bottom"] == "2"
    assert out["railTyped"]["job"]["bottom_layers"] == 2
    assert out["railTyped"]["sent"]["bottom_layers"] == 2
    # The tile takes the wall's, and says so at the top of the rail.
    assert out["tileShows"] == {**wall_starts, "bottom": "2"}
    assert out["tileJob"]["settings"]["bottom_layers"] == 2
    assert out["tileJob"]["settings"]["z_blend"] is False
    assert out["banner"] == {
        "shown": True,
        "words": "Tile r01c01 from your wall, with the wall's settings. "
        "Changes here are for this tile only.",
    }
    # A change on the tile is the tile's alone: the wall keeps its 2.
    assert out["tileTyped"]["bottom"] == "5"
    assert out["wallAgain"]["mode"] == "tessellations"
    assert out["wallAgain"]["shows"]["bottom"] == "2"
    assert out["wallAgain"]["job"]["bottom_layers"] == 2
    # Back in Mesh Mode the tile has the wall's values.
    assert out["tileAgain"]["bottom"] == "2"
    # A pot loaded again has its own back; the line about the tile goes.
    assert out["potAgainShows"] == pot_shows
    assert out["bannerAgain"] is False
    # Undo goes back to the tile with the tile's values; Redo, the pot's.
    assert out["undoneShows"]["bottom"] == "2"
    assert out["redoneShows"] == pot_shows
    _the_pots_own_throughout(out)


def test_a_pots_ribs_and_a_vase_fitted_texture_survive_the_wall(home: Path) -> None:
    out = _inside_run(
        r"""
  click('[data-texture-preset="dripper-weave"]');
  await settle(1000);
  type("#weaveInfillSpacing", 4.5);
  type("#weaveInfillCapLayers", 2);
  toggle("#weaveSupportFoot", true);
  out.texture = page.S.texturePreset;
"""
    )
    assert out["texture"] == "dripper-weave"
    assert out["potShows"]["vase"] is True
    assert out["pot"]["saved"]["settings"]["z_blend"] is True
    assert out["railShows"]["vase"] is False
    # Its whole job after a wall tile is not compared: the tile turns Weave 1
    # off, and that lets go of the chosen texture, as it did before.
    _the_pots_own_throughout(out, whole_after_tile=False)


def test_shared_controls_changed_on_the_wall_or_a_tile_and_a_project_opened_over_it(
    home: Path,
) -> None:
    # Layer height changed on the wall's rail and Clay flow on a wall tile
    # with Ribs chosen on it are saved, each with the pot's own Inside; a
    # project opened over the tile brings its own settings, and the line
    # about the tile goes.
    from test_tessellations_page import _run

    out = _run(
        r"""
  const STORE = "clayline-ui-state.v1";
  const stored = () => JSON.parse(localStorage.getItem(STORE) || "null")?.modes?.weave || null;
  const flush = async () => { await settle(1000); weaveMode.commitPending(); };
  const insideOf = (snapshot) => {
    const settings = JSON.parse(snapshot.pattern_json).settings;
    return {
      bottom: settings.bottom_layers ?? null, vase: settings.z_blend ?? null,
      interior: settings.interior ?? "hollow", supports: snapshot.support_settings.enabled,
    };
  };
  click("#weaveModeButton");
  await settle(1000);
  type("#weaveBottomLayers", 3);
  toggle("#weaveZBlend", true);
  toggle("#weaveSupportFoot", true);
  await flush();
  out.pot = insideOf(stored());
  const potSnapshot = stored();

  click("#tessellationsModeButton");
  await smallWall(2, 1);
  type("#weaveBottomLayers", 2);
  await settle(1000);
  type("#weaveLayerHeight", 2);
  await flush();
  out.rail = { inside: insideOf(stored()), layer: stored().slice.layer_height };

  point("click", 50, 50);
  click("#tessOpenTileButton");
  await settle(4000);
  const ribs = $('input[name="weaveInterior"][value="infill"]');
  ribs.checked = true;
  ribs.dispatchEvent(new Event("change", { bubbles: true }));
  await settle(500);
  type("#weaveFlow", 1.3);
  await flush();
  out.tile = { inside: insideOf(stored()), flow: stored().export.flow_multiplier };

  out.opened = await weaveMode.openProject({
    sources: [{ name: "pot2.obj", bytes: Buffer.from(BUMP, "base64") }],
    settings: potSnapshot,
    state: { sliced: false },
  }, "pot2.clayline");
  await settle(4000);
  out.banner = !$("#weaveWallTileBanner").hidden;
  out.project = insideOf(stored());
  click("#tessellationsModeButton");
  await settle(1000);
  out.wall = wall.state().job.bottom_layers;
""",
        studio_controls=True,
    )
    pot = {"bottom": 3, "vase": True, "interior": "hollow", "supports": True}
    assert out["pot"] == pot
    assert out["rail"] == {"inside": pot, "layer": 2}
    assert out["tile"] == {"inside": pot, "flow": pytest.approx(1.3)}
    assert out["opened"] is True
    assert out["banner"] is False
    assert out["project"] == pot
    assert out["wall"] == 2


def test_inside_each_tile_speaks_of_a_tiles_edges_and_says_whose_each_panel_is() -> None:
    from test_tessellations_page import _run

    out = _run(
        r"""
  const label = (selector) => $(selector).closest("label").querySelector("span").textContent;
  const tag = (section) => $(`section[data-${section}] .tess-whose`)?.textContent ?? null;
  const summary = (section) => $(`section[data-${section}] .palette-summary`).textContent;
  const seen = () => ({
    bottom: label("#weaveBottomLayers"),
    base: label("#weaveInfillBaseLayers"),
    cap: label("#weaveInfillCapLayers"),
    interior: $$('input[name="weaveInterior"]')
      .map((input) => input.closest("label").querySelector("span").textContent),
    vase: $("#weaveZBlendRow strong").textContent,
    tags: {
      printer: tag('weave-section="printer"'),
      pattern: tag('weave-section="pattern"'),
      images: tag('weave-section="images"'),
      inside: tag('weave-section="inside"'),
      supports: tag('weave-section="supports"'),
      section: tag('section="inside"'),
    },
    summary: summary('section="inside"'),
    supports: {
      word: words("#tessSupportsWord"),
      open: !$("#tessSupportsHost").hidden,
      summary: summary('weave-section="supports"'),
    },
    greyed: $("#tessInsideHost").classList.contains("is-greyed"),
    oneLine: !$("#tessInsideOneLine").hidden,
  });
  await smallWall(2, 1);
  out.wall = seen();
  type("#weaveBottomLayers", 2);
  await settle(1000);
  out.bottom = seen().summary;
  click('input[name="weaveInterior"][value="infill"]');
  await settle(1000);
  type("#weaveInfillCapLayers", 1);
  await settle(1000);
  // Ribs have their own layers for the edge the tile stands on.
  out.ribsTop = seen().summary;
  type("#weaveInfillBaseLayers", 2);
  await settle(1000);
  out.ribs = seen().summary;
  // Back to Hollow the Bottom layers box is 0, as Mesh Mode leaves it after
  // ribs took the base over.
  click('input[name="weaveInterior"][value="hollow"]');
  await settle(1000);
  out.hollowAgain = seen().summary;
  type("#weaveBottomLayers", 2);
  toggle("#weaveZBlend", true);
  await settle(1000);
  out.vase = seen().summary;
  toggle("#weaveZBlend", false);
  toggle("#tessSupports", true);
  await settle(1000);
  out.supportsOn = seen();
  toggle("#tessSupports", false);
  await settle(1000);
  click('input[name="tessDesign"][value="line"]');
  await settle(1000);
  out.line = seen();
  click('input[name="tessDesign"][value="flat"]');
  await settle(1000);
  click("#weaveModeButton");
  await settle(500);
  out.meshMode = seen();
""",
        studio_controls=True,
    )
    wall = out["wall"]
    assert wall["bottom"] == wall["base"] == "Close the edge it stands on (layers)"
    assert wall["cap"] == "Close the last edge (layers)"
    # In the order Mesh Mode has them.
    assert wall["interior"] == ["Hollow", "Solid", "Ribs"]
    assert wall["vase"] == "One unbroken line up each tile"
    shared, own = "shared with Mesh Mode", "this wall's own"
    assert wall["tags"] == {
        "printer": shared,
        "pattern": shared,
        "images": shared,
        "inside": own,
        "supports": own,
        "section": own,
    }
    # The closed heading says what each tile has inside it.
    assert wall["summary"] == "Hollow · open edges"
    assert out["bottom"] == "Hollow · edge it stands on closed 2 layers"
    assert out["ribsTop"] == "Ribs · last edge closed 1 layer"
    assert out["ribs"] == "Ribs · edges closed 2 layers and 1 layer"
    assert out["hollowAgain"] == "Hollow · open edges"
    assert out["vase"] == "Hollow · edge it stands on closed 2 layers · one unbroken line"
    # Supports are one closed row until they are turned on.
    assert wall["supports"] == {
        "word": "Supports · off",
        "open": False,
        "summary": "Supports · off",
    }
    assert out["supportsOn"]["supports"] == {
        "word": "Supports · on",
        "open": True,
        "summary": "Supports · on",
    }
    assert out["supportsOn"]["summary"].endswith(" · supports")
    # A one-line tile has nothing inside to set: greyed, with the reason beside it.
    line = out["line"]
    assert line["summary"] == "One open line · nothing inside"
    assert line["greyed"] is True and line["oneLine"] is True
    assert wall["greyed"] is False and wall["oneLine"] is False
    # Back in Mesh Mode the panels say what they said, with no tags.
    mesh_mode = out["meshMode"]
    assert mesh_mode["bottom"] != wall["bottom"] and mesh_mode["vase"] != wall["vase"]
    assert "Ribs" not in mesh_mode["interior"]
    assert {key: mesh_mode["tags"][key] for key in ("printer", "pattern", "images", "inside")} == {
        "printer": None,
        "pattern": None,
        "images": None,
        "inside": None,
    }


def test_layer_heights_and_the_walls_boxes_read_to_three_places_in_inches() -> None:
    from test_tessellations_page import _run

    out = _run(
        r"""
  await smallWall(2, 1);
  const seen = () => ({
    layer: $("#weaveLayerHeight").value,
    first: $("#weaveFirstLayer").value,
    // The label keeps its word and unit together with a no-break space.
    label: $("#weaveLayerHeight").closest("label").querySelector(".field-word")
      .textContent.replace(/\s+/g, " "),
    asked: page.weaveSettingsSnapshot().slice,
    width: $("#tessWallWidth").value,
    depth: $("#tessBodyDepth").value,
  });
  out.mm = seen();
  click('[data-unit-choice="in"]');
  await settle(1000);
  out.inches = seen();
  click('[data-unit-choice="mm"]');
  await settle(1000);
  out.back = seen();
  // Typed in inches, the box's own number is taken.
  click('[data-unit-choice="in"]');
  await settle(1000);
  click("#weaveModeButton");
  type("#weaveLayerHeight", 0.05);
  await settle(1000);
  out.typed = seen();
""",
        studio_controls=True,
    )
    mm, inches, back, typed = out["mm"], out["inches"], out["back"], out["typed"]
    assert mm["label"] == "Layer height (mm)"
    layer = mm["asked"]["layer_height"]
    first = mm["asked"]["first_layer_height"]
    assert inches["label"] == "Layer height (in)"
    for box in ("layer", "first", "width", "depth"):
        shown = inches[box]
        assert len(shown.partition(".")[2]) <= 3, (box, shown)
    assert inches["layer"] == f"{round(layer / 25.4, 3):g}"
    assert inches["first"] == f"{round(first / 25.4, 3):g}"
    # The exact layer height is still what is asked for, and comes back whole.
    assert inches["asked"]["layer_height"] == layer
    assert inches["asked"]["first_layer_height"] == first
    assert back["layer"] == mm["layer"] and back["first"] == mm["first"]
    assert back["asked"]["layer_height"] == layer and back["label"] == "Layer height (mm)"
    assert typed["asked"]["layer_height"] == pytest.approx(0.05 * 25.4)
    # First layer follows the layer height in millimetres, whichever unit shows.
    assert typed["asked"]["first_layer_height"] == pytest.approx(0.05 * 25.4)


def _sheet(**inside: Any) -> tuple[str, relief_tiles.TileJob]:
    """The sheet saved with a blank two-tile wall, with the inside given."""

    plan = relief_tiles.plan_wall(
        relief_tiles.blank_relief(0.5, name="blank"),
        relief_tiles.TileJob(wall_width_mm=200.0, columns=2, rows=1, design="flat", **inside),
    )
    look = relief_tiles.wall_look(plan)
    picture = relief_tiles.png_bytes(relief_tiles.shaded(look["surface"], look["cell"]))
    return relief_tiles.tile_sheet_html(plan, look, picture), plan.job


def test_the_sheet_says_each_tiles_inside_as_the_wall_has_it_and_how_to_match_it() -> None:
    # Nothing chosen: hollow and open, as a wall starts (requested 2026-12-08).
    text, job = _sheet()
    assert "Each tile is hollow, open at both edges, as Inside each tile is set on the wall." in (
        text
    )
    assert f"set Interior to Hollow and Bottom layers to {job.bottom_layers}." in text
    # The old line from before a wall had an inside of its own is gone.
    assert "choose Infill, then Lines" not in text
    # A bottom, Vase mode and Supports are each said, and how to set them by hand.
    text, job = _sheet(bottom_layers=2, vase=True, supports=True)
    assert f"hollow, {job.bottom_layers} layers closing the edge it stands on" in text
    assert "It prints as one unbroken line up the tile. Supports are built round it." in text
    assert (
        f"Interior to Hollow and Bottom layers to {job.bottom_layers}, with Vase mode on, "
        "with Supports on." in text
    )
    # Ribs close the edge the tile stands on and its last edge.
    text, job = _sheet(interior="infill", bottom_layers=1, roof_layers=3)
    assert (
        f"laid with ribs inside, {job.bottom_layers} layer closing the edge it stands on and "
        f"{job.roof_layers} layers its last edge" in text
    )
    assert (
        f"Interior to Infill, Base layers to {job.bottom_layers} and Roof layers to "
        f"{job.roof_layers}." in text
    )
    text, _ = _sheet(interior="solid")
    assert "Each tile is solid clay all through" in text and "set Interior to Solid." in text
