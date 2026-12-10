"""The shrinkage test bar beside Clay shrinkage (requested 2026-12-08).

Save test bar writes the print file of a plain bar, 120 mm long, two coils
deep, standing on its long edge, sliced the way Save all tiles slices a tile
with Mesh Mode's printer, coil, layer and Start and no pattern.  Measured as
it comes off the printer and again after its last firing, it sets Clay
shrinkage.  These tests slice the bar for real, read its print file, and work
the page's boxes in the node page rig the panel's tests use.
"""

from __future__ import annotations

import copy
import json
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_tessellations_api import MESH_MODE_ASKS, PLAN
from test_tessellations_page import _PAGE, _b64
from test_tessellations_patterns import weave
from weave_page_rig import STATIC, run_page

from clayline import relief_tiles as rt
from clayline.webui import tessellations_work as tw
from clayline.webui.app import create_app, wall_tile_print_file

BAR = "/api/tessellations/test-bar"
PRINTER = {"profile": "potterbot-xl", "coil_mm": 5, "layer_mm": 1.5}
# The words the page says about figures that can't be right.
LONGER = (
    "After firing the bar can't be longer than when it came off the printer. "
    "Measure it again end to end."
)
TALLER = (
    "After firing the bar can't be taller than when it came off the printer. "
    "Measure it again top to bottom."
)
MEASURE = "Measure it when it comes off the printer, and again after its last firing."


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as studio:
        yield studio


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The potter's home folder, a scratch one: the panel starts with a folder in it."""

    monkeypatch.setenv("HOME", str(tmp_path))


def asked(pattern: dict[str, Any] | None = None) -> dict[str, Any]:
    sent = copy.deepcopy(MESH_MODE_ASKS)
    if pattern is not None:
        sent["path"]["pattern"] = pattern
    return sent


def everything_on() -> dict[str, Any]:
    """Mesh Mode with a Bottom, Ribs closed at both ends, and Supports on."""

    sent = asked()
    sent["slice"]["supports_enabled"] = True
    sent["path"]["support_settings"] = {"enabled": True}
    sent["path"]["pattern"]["settings"].update(
        {"bottom_layers": 3, "interior": "infill", "infill_base_layers": 2, "infill_cap_layers": 2}
    )
    return sent


def layers_of(gcode: bytes) -> dict[float, list[tuple[float, float]]]:
    """Each layer's coil, as the print file lays it: every point clay is
    pushed to, by the height it is laid at.  The printer's own start and end
    lines, which prime the nozzle high above the bed, are left out."""

    height = None
    layers: dict[float, list[tuple[float, float]]] = {}
    x = y = None
    printers_own = False
    for line in gcode.decode("utf-8").splitlines():
        if "CLAYLINE_PROFILE_" in line:
            printers_own = line.rstrip().endswith("_BEGIN")
            continue
        if printers_own:
            continue
        words = line.split(";", 1)[0].split()
        if not words or words[0] not in ("G0", "G1"):
            continue
        said = {word[0]: float(word[1:]) for word in words[1:] if len(word) > 1}
        if "Z" in said:
            height = said["Z"]
        x = said.get("X", x)
        y = said.get("Y", y)
        if words[0] == "G1" and said.get("E", 0.0) > 0.0 and height is not None and x is not None:
            layers.setdefault(height, []).append((x, y))
    return layers


@pytest.fixture(scope="module")
def bars(client: TestClient) -> dict[str, Any]:
    """The bar asked for with the wall at 0% and 12%, with a Weave on, and
    with Mesh Mode's Bottom, Ribs and Supports on."""

    made = {}
    for label, body in {
        "plain": {"printer": PRINTER, "print_files": asked()},
        "twelve": {
            "printer": PRINTER,
            "print_files": asked(),
            "job": {"shrinkage_percent": 12},
        },
        "weave": {"printer": PRINTER, "print_files": asked(weave(2.0))},
        "everything": {"printer": PRINTER, "print_files": everything_on()},
    }.items():
        response = client.post(BAR, json=body)
        assert response.status_code == 200, response.text
        made[label] = response
    return made


def test_the_bar_is_the_same_print_file_whatever_the_wall_is(bars: dict[str, Any]) -> None:
    plain = bars["plain"]
    assert plain.headers["content-disposition"].endswith('filename="shrinkage-test-bar.gcode"')
    # Built at shrinkage 0 whatever Clay shrinkage says, and with no pattern
    # whatever the wall's Weaves and Images are: the print file records Mesh
    # Mode's settings as they were, Weave switched off, and lays the same clay.
    assert bars["twelve"].content == plain.content

    def moves(response: Any) -> list[str]:
        return [line for line in response.text.splitlines() if not line.startswith(";")]

    assert moves(bars["weave"]) == moves(plain)
    # A plain loop has no bottom, no inside and nothing to hold up.
    assert moves(bars["everything"]) == moves(plain)


def test_the_bar_is_120_long_two_coils_deep_and_a_whole_number_of_layers_tall(
    bars: dict[str, Any],
) -> None:
    response = bars["plain"]
    length, height = (float(word) for word in response.headers["x-clayline-bar-size"].split())
    coil, layer = PRINTER["coil_mm"], PRINTER["layer_mm"]
    layers = layers_of(response.content)
    heights = sorted(layers)
    assert len(heights) == round(height / layer)
    assert height == pytest.approx(int(tw.TEST_BAR_MM[1] / layer) * layer)
    assert length == tw.TEST_BAR_MM[0] == 120
    # Above the first layer, which the ring may run round, the coil's middle
    # runs from one end to the other: its outer edges are 120 mm apart within
    # the print file's spacing of points; the two coils of the loop lie one
    # coil apart, so the bar is two coils deep.
    spacing = MESH_MODE_ASKS["slice"]["sample_spacing"]
    for at in heights[1:]:
        xs = [x for x, _y in layers[at]]
        ys = [y for _x, y in layers[at] if y is not None]
        assert max(xs) - min(xs) + coil == pytest.approx(length, abs=spacing), at
        assert max(ys) - min(ys) + coil == pytest.approx(2 * coil, abs=spacing), at
    assert rt.print_stats(response.content) is not None


def test_nothing_of_the_bar_is_over_air_and_mesh_modes_final_check_is_silent() -> None:
    told: list[int] = []

    def sliced(body: bytes, filename: str, **wall: Any) -> tuple[bytes, int]:
        made, warnings = wall_tile_print_file(body, filename, **wall)
        told.append(warnings)
        return made, warnings

    studio = tw.Tessellations(print_file=sliced)
    made, _named, size = studio.test_bar({"printer": PRINTER, "print_files": asked()})
    assert told == [0]
    assert size == (120.0, pytest.approx(49.5))
    assert made.startswith(b";") or b"G1" in made


def test_the_bar_works_with_no_relief_loaded_and_refuses_in_words(client: TestClient) -> None:
    # Nothing is loaded in this studio: the bar needs no relief.
    fresh = TestClient(create_app())
    assert fresh.post(BAR, json={"printer": PRINTER, "print_files": asked()}).status_code == 200
    # Without Mesh Mode's settings there is nothing to slice it with.
    refused = client.post(BAR, json={"printer": PRINTER})
    assert refused.status_code == 400
    # The bar has no Print files switch, so the refusal doesn't offer one.
    assert refused.json()["detail"]["message"] == (
        "Clayline couldn't read how Mesh Mode is set, so it can't make the test bar. Try again."
    )
    unknown = client.post(
        BAR, json={"printer": {**PRINTER, "profile": "x"}, "print_files": asked()}
    )
    assert unknown.status_code == 400
    assert "not in Clayline's list" in unknown.json()["detail"]["message"]


def test_the_bars_bed_check_says_what_brings_it_back() -> None:
    from clayline.profiles import available_profiles, load_profile

    studio = tw.Tessellations(print_file=lambda *a, **k: (b"; made\n", 0))
    for profile in available_profiles():
        bounds = load_profile(profile).work_bounds
        body = {"printer": {**PRINTER, "profile": profile}, "print_files": asked()}
        long_enough = bounds.max_x - bounds.min_x - rt.BED_MARGIN_MM >= 120
        tall_enough = bounds.max_z >= 49.5
        if long_enough and tall_enough:
            assert studio.test_bar(body)[0] == b"; made\n", profile
            continue
        with pytest.raises(tw.UiRequestError) as refused:
            studio.test_bar(body)
        assert refused.value.detail["message"].endswith("under Printer."), profile


def test_clay_shrinkage_takes_what_the_planner_takes(client: TestClient) -> None:
    wall = {
        "blank": {"height_mm": 60},
        "job": {"wall_width_mm": 160, "columns": 2, "rows": 1, "design": "flat"},
    }
    for shrinkage in (0, 12.5, 45, 49.9):
        answer = client.post(
            PLAN, json={**wall, "job": {**wall["job"], "shrinkage_percent": shrinkage}}
        ).json()
        assert answer["ok"], (shrinkage, answer["problems"])
    for shrinkage in (50, 60, -1):
        answer = client.post(
            PLAN, json={**wall, "job": {**wall["job"], "shrinkage_percent": shrinkage}}
        ).json()
        assert answer["problems"] == ["Clay shrinkage must be from 0 to under 50%."]
    box = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'id="tessShrinkage" type="number" value="0" min="0" max="49.9" step="0.1"' in box


# --------------------------------------------------------------- the page


def _bar_page(
    body: str, *, kept: dict[str, Any] | None = None, studio_controls: bool = False
) -> dict[str, Any]:
    """The panel in the page rig, with ``kept`` as the studio's record of the
    last test bar, as a quit would have left it."""

    head = "".join(
        f"const {name} = {json.dumps(value)};\n"
        for name, value in {"BUMP": _b64(b""), "FOLDER": "/walls", "SHEET": "s.html"}.items()
    )
    weave_source = (STATIC / "weave.js").read_text(encoding="utf-8")
    if kept is not None:
        envelope = {"schema": "clayline.ui-state.v1", "modes": {"tessellations_clay": kept}}
        weave_source = (
            f"localStorage.setItem('clayline-ui-state.v1', {json.dumps(json.dumps(envelope))});\n"
            + weave_source
        )
    return run_page(
        head + _PAGE + body,
        weave_source=weave_source,
        tessellations=True,
        studio_controls=studio_controls,
    )


_BLANK = r"""
  const blankWall = async () => {
    type("#tessWallWidth", 160);
    type("#tessColumns", 2);
    click('input[name="tessDesign"][value="flat"]');
    wall.newBlank();
    await settle(1000);
    type("#tessRows", 1);
    await settle(1000);
  };
  const shrinkage = () => ({
    box: $("#tessShrinkage").value,
    job: wall.state().job.shrinkage_percent,
    hint: words("#tessShrinkageHint"),
    bar: words("#tessBarHint"),
    asked: bodies(PLAN).at(-1).job.shrinkage_percent,
    boxes: ["PrintedLength", "PrintedHeight", "FiredLength", "FiredHeight"]
      .map((name) => $(`#tessBar${name}`).value),
  });
"""


def test_a_bar_measured_120_then_105_6_sets_clay_shrinkage_to_12() -> None:
    out = _bar_page(
        _BLANK
        + r"""
  await settle(1000);
  // The wall as it starts, which Reset puts back.
  out.startColumns = wall.state().job.columns;
  await blankWall();
  out.before = shrinkage();
  type("#tessBarFiredLength", 105.6);
  await settle(1000);
  out.length = shrinkage();
  // Both ways: up the layers it shrank 13%, so the smaller sets it, and the
  // hint says how much smaller each tile comes out across its layers.
  type("#tessBarFiredHeight", 43.5);
  await settle(1000);
  out.both = { ...shrinkage(), facts: wall.state().plan.facts, standOn: wall.state().job.stand_on };
  // The other way round.
  type("#tessBarFiredHeight", 44.5);
  type("#tessBarFiredLength", 104.4);
  await settle(1000);
  out.along = { ...shrinkage(), facts: wall.state().plan.facts };
  // Reset puts the wall back; the shrinkage is the clay's and stays.
  type("#tessColumns", 3);
  await settle(1000);
  click("#tessResetButton");
  await settle(1000);
  out.reset = { ...shrinkage(), columns: wall.state().job.columns };
  // Typed by hand, the hint names the last bar.
  type("#tessShrinkage", 10);
  await settle(1000);
  out.byHand = shrinkage();
  out.kept = JSON.parse(localStorage.getItem("clayline-ui-state.v1")).modes.tessellations_clay;
"""
    )
    before = out["before"]
    assert before["box"] == "0" and before["job"] == 0
    assert before["boxes"] == ["120", "50", "", ""]
    assert before["bar"] == MEASURE
    assert before["hint"].startswith("Clay shrinks as it dries and fires.")
    length = out["length"]
    assert length["job"] == 12 and length["box"] == "12" and length["asked"] == 12
    assert length["hint"] == "Set from your test bar: 12%."
    assert length["bar"] == MEASURE
    both = out["both"]
    assert both["job"] == 12 and both["asked"] == 12
    wide, tall = both["facts"]["tile_fired"]
    across = wide if both["standOn"] in ("left", "right") else tall
    smaller = across * (13 - 12) / (100 - 12)
    assert both["hint"] == (
        f"Set from your test bar: 12%. Up the layers it shrank 13%, so each tile comes out "
        f"about {smaller:.1f} mm smaller across its layers, and the joints that much wider."
    )
    along = out["along"]
    # 1 - 44.5 / 50 is 11%, 1 - 104.4 / 120 is 13%: the height sets it.
    assert along["job"] == 11 and along["asked"] == 11
    wide, tall = along["facts"]["tile_fired"]
    run = tall if both["standOn"] in ("left", "right") else wide
    assert along["hint"] == (
        f"Set from your test bar: 11%. Along the coil it shrank 13%, so each tile comes out "
        f"about {run * 2 / 89:.1f} mm smaller along its layers, and the joints that much wider."
    )
    reset = out["reset"]
    assert reset["columns"] == out["startColumns"] != 3
    assert reset["job"] == 11 and reset["asked"] == 11
    assert out["byHand"]["job"] == 10
    assert out["byHand"]["hint"] == "Your last test bar measured 11%."
    kept = out["kept"]
    assert kept["schema"] == "clayline.tessellations-clay.v1"
    assert kept["shrinkage_percent"] == 11
    assert kept["fired"] == [104.4, 44.5] and kept["printed"] == [None, None]


def test_figures_that_cant_be_right_are_refused_in_words_and_change_nothing() -> None:
    out = _bar_page(
        _BLANK
        + r"""
  await blankWall();
  type("#tessShrinkage", 7);
  await settle(1000);
  const plans = bodies(PLAN).length;
  type("#tessBarFiredLength", 121);
  await settle(1000);
  out.longer = { ...shrinkage(), plans: bodies(PLAN).length - plans };
  type("#tessBarFiredLength", "");
  type("#tessBarFiredHeight", 51);
  await settle(1000);
  out.taller = shrinkage();
  type("#tessBarFiredHeight", "");
  type("#tessBarFiredLength", 55.2);
  await settle(1000);
  out.tooMuch = { ...shrinkage(), plans: bodies(PLAN).length - plans };
  out.kept = localStorage.getItem("clayline-ui-state.v1");
"""
    )
    for seen, words in ((out["longer"], LONGER), (out["taller"], TALLER)):
        assert seen["bar"] == words
        assert seen["job"] == 7 and seen["box"] == "7"
        assert seen["hint"].startswith("Clay shrinks as it dries and fires.")
    too_much = out["tooMuch"]
    assert too_much["bar"] == (
        "That would be 54% shrinkage, more than Clay shrinkage takes (under 50%). "
        "Measure it again end to end."
    )
    assert too_much["job"] == 7 and too_much["plans"] == 0 and out["longer"]["plans"] == 0
    # The figures are kept as typed, and set nothing.
    kept = json.loads(out["kept"])["modes"]["tessellations_clay"]
    assert kept["shrinkage_percent"] is None
    assert kept["fired"] == [55.2, None]


def _launches(kept: dict[str, Any], launches: int) -> dict[str, Any]:
    """The studio's settings as ``launches`` relaunches in a row leave them, with
    nothing typed between: each launch starts the jobs afresh (app.js's
    restoreDrawSettings, run as it is written), keeping only what belongs to
    the potter rather than to a job."""

    app = (STATIC / "app.js").read_text(encoding="utf-8")
    startup = (
        "function restoreDrawSettings()"
        + app.split("function restoreDrawSettings()", 1)[1].split("// Tessellations keeps", 1)[0]
    )
    script = f"""
        const ui = require({json.dumps(str(STATIC / "studio-state.js"))});
        const values = new Map();
        const storage = {{
          getItem: (key) => values.get(key) ?? null,
          setItem: (key, value) => values.set(key, value),
          removeItem: (key) => values.delete(key),
        }};
        globalThis.window = {{ ClaylineStudioState: ui, claylineSettingsStorage: storage }};
        ui.saveMode(storage, "weave", {{ schema: "weave.v3", pattern_json: "a pot's job" }});
        ui.saveMode(storage, "draw", {{ schema: "draw.v2", passes: ["a drawing"] }});
        ui.saveMode(storage, "tessellations_clay", {json.dumps(kept)});
        const state = {{}};
        {startup}
        for (let launch = 0; launch < {launches}; launch += 1) restoreDrawSettings();
        console.log(storage.getItem(ui.STORAGE_KEY));
    """
    done = subprocess.run(
        ["node", "-e", script], check=True, capture_output=True, text=True, timeout=60
    )
    left = json.loads(done.stdout)
    return {} if left is None else left["modes"]


def test_a_bar_that_agrees_with_a_typed_shrinkage_still_sets_where_reset_starts() -> None:
    out = _bar_page(
        _BLANK
        + r"""
  await blankWall();
  type("#tessShrinkage", 12);
  await settle(1000);
  // The bar agrees with what was typed: the wall doesn't change, but the
  // shrinkage is now the clay's, so Reset keeps it.
  type("#tessBarFiredLength", 105.6);
  await settle(1000);
  out.set = shrinkage();
  type("#tessColumns", 3);
  await settle(1000);
  click("#tessResetButton");
  await settle(1000);
  out.reset = shrinkage();
"""
    )
    assert out["set"]["job"] == 12
    assert out["set"]["hint"] == "Set from your test bar: 12%."
    assert out["reset"]["job"] == 12 and out["reset"]["asked"] == 12


def test_a_figure_half_typed_sets_nothing_and_a_wrong_one_leaves_shrinkage_as_it_was() -> None:
    out = _bar_page(
        _BLANK
        + r"""
  await blankWall();
  type("#tessShrinkage", 7);
  await settle(1000);
  // Typed key by key: 105 on the way to 1056 is a figure that would set
  // 12.5%, but the box isn't left until 1056, which can't be right.
  const key = (selector, value) => {
    $(selector).value = String(value);
    $(selector).dispatchEvent(new Event("input", { bubbles: true }));
  };
  for (const value of ["1", "10", "105"]) {
    key("#tessBarFiredLength", value);
    await settle(50);
  }
  out.typing = shrinkage();
  key("#tessBarFiredLength", "1056");
  $("#tessBarFiredLength").dispatchEvent(new Event("change", { bubbles: true }));
  await settle(1000);
  out.left = shrinkage();
  out.kept = JSON.parse(localStorage.getItem("clayline-ui-state.v1")).modes.tessellations_clay;
  click("#tessResetButton");
  await settle(1000);
  out.reset = shrinkage();
  // Typed key by key to 105.6 and left: that sets it.
  for (const value of ["1", "10", "105", "105.", "105.6"]) key("#tessBarFiredLength", value);
  $("#tessBarFiredLength").dispatchEvent(new Event("change", { bubbles: true }));
  await settle(1000);
  out.right = shrinkage();
"""
    )
    assert out["typing"]["job"] == 7 and out["typing"]["asked"] == 7
    left = out["left"]
    assert left["bar"] == LONGER
    assert left["job"] == 7 and left["asked"] == 7
    assert left["hint"].startswith("Clay shrinks as it dries and fires.")
    assert out["kept"]["shrinkage_percent"] is None and out["kept"]["fired"] == [1056, None]
    # Reset starts from the wall's own start, not from the half-typed figure.
    assert out["reset"]["job"] == 0
    assert out["right"]["job"] == 12 and out["right"]["hint"] == "Set from your test bar: 12%."


def test_a_way_past_the_range_is_refused_even_when_the_other_way_would_set_it() -> None:
    out = _bar_page(
        _BLANK
        + r"""
  await blankWall();
  type("#tessShrinkage", 7);
  await settle(1000);
  const plans = bodies(PLAN).length;
  // End to end 12%, but top to bottom 60%: the height was measured wrong.
  type("#tessBarFiredLength", 105.6);
  type("#tessBarFiredHeight", 20);
  await settle(1000);
  out.both = { ...shrinkage(), plans: bodies(PLAN).length - plans };
"""
    )
    both = out["both"]
    assert both["bar"] == (
        "That would be 60% shrinkage, more than Clay shrinkage takes (under 50%). "
        "Measure it again top to bottom."
    )
    # The length alone set 12% as it was typed; the height then can't be right,
    # so the hint doesn't tell of a 60% shrinkage up the layers.
    assert "60%" not in both["hint"]


def test_nothing_the_bar_does_reaches_mesh_modes_or_draws_saved_settings() -> None:
    out = _bar_page(
        _BLANK
        + r"""
  await settle(1000);
  // Weave 1 on in Mesh Mode, and its settings written as Mesh Mode writes them.
  toggle("#weaveUseWeave", true);
  await settle(1500);
  const modes = () => JSON.parse(localStorage.getItem("clayline-ui-state.v1") || "{}").modes || {};
  const others = () => JSON.stringify(Object.fromEntries(
    Object.entries(modes()).filter(([mode]) => mode !== "tessellations_clay")));
  out.before = others();
  await blankWall();
  // Mesh Mode's and Draw's own records as a session leaves them, written the
  // way they write them; the rig's Mesh Mode writes none of its own.
  const studio = window.ClaylineStudioState;
  const storage = studio.settingsStorage(window);
  const pot = { schema: "weave.v3", pattern_json: "a pot" };
  if (!modes().weave) studio.saveMode(storage, "weave", pot);
  if (!modes().draw) studio.saveMode(storage, "draw", { schema: "draw.v2", passes: ["a drawing"] });
  out.beforeWall = others();
  click("#tessTestBarButton");
  await settle(3000);
  type("#tessBarPrintedLength", 119.5);
  type("#tessBarFiredLength", 105.2);
  type("#tessBarFiredHeight", 43.3);
  await settle(1500);
  out.after = others();
  // Reset puts the Weaves and Images back to where Mesh Mode starts them
  // (requested 2026-12-09), so Mesh Mode saves them as it does; Draw's
  // record is still as the wall found it.
  click("#tessResetButton");
  await settle(1500);
  out.draw = [JSON.stringify(modes().draw), JSON.stringify(JSON.parse(out.beforeWall).draw)];
  out.reset = modes().weave?.schema ?? null;
  out.modes = Object.keys(modes()).sort();
"""
    )
    # Mesh Mode's and Draw's own records are as the wall found them: the bar
    # keeps a record of its own and writes nothing in theirs.
    assert out["after"] == out["beforeWall"]
    assert out["draw"][0] == out["draw"][1]
    assert out["reset"] == "clayline.weave-settings.v1"
    assert {"weave", "draw", "tessellations_clay"} <= set(out["modes"])


def test_the_bars_record_outlasts_two_relaunches_in_a_row() -> None:
    # Each launch starts Mesh Mode and Draw afresh. The bar's figures belong to
    # the clay, so they are still there after two launches with nothing typed
    # between, and the wall starts from them.
    kept = {
        "schema": "clayline.tessellations-clay.v1",
        "shrinkage_percent": 12,
        "ways": {"along": 12, "up": 12},
        "planned": [120, 49.5],
        "printed": [None, None],
        "fired": [105.6, 43.6],
    }
    modes = _launches(kept, 2)
    assert sorted(modes) == ["tessellations_clay"]
    assert modes["tessellations_clay"] == kept
    out = _bar_page(
        r"""
  await settle(1000);
  out.started = { box: $("#tessShrinkage").value, job: wall.state().job.shrinkage_percent };
""",
        kept=modes["tessellations_clay"],
    )
    assert out["started"] == {"box": "12", "job": 12}
    # A record that isn't the bar's is not kept.
    assert _launches({**kept, "schema": "something else"}, 1) == {}


def test_the_bar_and_its_shrinkage_are_kept_over_a_quit() -> None:
    kept = {
        "schema": "clayline.tessellations-clay.v1",
        "shrinkage_percent": 12,
        "ways": {"along": 12, "up": 12.5},
        "planned": [120, 49.5],
        "printed": [None, None],
        "fired": [105.6, 43.3],
    }
    out = _bar_page(
        _BLANK
        + r"""
  await settle(1000);
  out.started = { box: $("#tessShrinkage").value, job: wall.state().job.shrinkage_percent };
  await blankWall();
  out.wall = shrinkage();
  click("#tessResetButton");
  await settle(1000);
  out.reset = shrinkage();
""",
        kept=kept,
    )
    assert out["started"] == {"box": "12", "job": 12}
    assert out["wall"]["boxes"] == ["120", "49.5", "105.6", "43.3"]
    assert out["wall"]["asked"] == 12
    assert out["wall"]["hint"].startswith("Set from your test bar: 12%. Up the layers it shrank")
    assert out["reset"]["job"] == 12


def test_figures_measured_off_the_printer_wait_over_a_quit_for_the_firing() -> None:
    first = _bar_page(
        _BLANK
        + r"""
  await blankWall();
  click("#tessTestBarButton");
  await settle(3000);
  type("#tessBarPrintedLength", 119.2);
  type("#tessBarPrintedHeight", 49);
  await settle(1000);
  out.printed = shrinkage();
  out.kept = JSON.parse(localStorage.getItem("clayline-ui-state.v1")).modes.tessellations_clay;
"""
    )
    printed = first["printed"]
    assert printed["boxes"] == ["119.2", "49", "", ""]
    assert printed["job"] == 0
    assert printed["hint"].startswith("Clay shrinks as it dries and fires.")
    kept = first["kept"]
    assert kept["shrinkage_percent"] is None
    assert kept["planned"] == [120, 49.5]
    assert kept["printed"] == [119.2, 49] and kept["fired"] == [None, None]
    # Days later, after the firing: the figures are there, and the fired
    # length sets Clay shrinkage from them. 1 - 104.9 / 119.2 is 12%.
    later = _bar_page(
        _BLANK
        + r"""
  await settle(1000);
  await blankWall();
  out.back = shrinkage();
  type("#tessBarFiredLength", 104.9);
  await settle(1000);
  out.fired = shrinkage();
""",
        kept=kept,
    )
    back = later["back"]
    assert back["boxes"] == ["119.2", "49", "", ""]
    assert back["job"] == 0
    assert back["hint"].startswith("Clay shrinks as it dries and fires.")
    assert later["fired"]["job"] == 12
    assert later["fired"]["hint"] == "Set from your test bar: 12%."


def test_in_inches_the_bars_boxes_and_words_are_inches_and_it_is_kept_in_millimetres() -> None:
    out = _bar_page(
        _BLANK
        + r"""
  await blankWall();
  click('[data-unit-choice="in"]');
  await settle(1000);
  out.start = { ...shrinkage(), units: [...$$(".tess-bar-unit")].map((unit) => unit.textContent) };
  type("#tessBarFiredLength", 4.157);
  type("#tessBarFiredHeight", 1.713);
  await settle(1000);
  out.fired = { ...shrinkage(), facts: wall.state().plan.facts,
    standOn: wall.state().job.stand_on };
  out.kept = JSON.parse(localStorage.getItem("clayline-ui-state.v1")).modes.tessellations_clay;
  click('[data-unit-choice="mm"]');
  await settle(1000);
  out.back = { ...shrinkage(), units: [...$$(".tess-bar-unit")].map((unit) => unit.textContent) };
""",
        studio_controls=True,
    )
    start = out["start"]
    assert start["boxes"] == [f"{120 / 25.4:.3f}", f"{50 / 25.4:.3f}", "", ""]
    assert start["units"] == ["in", "in"]
    # 4.157 in after firing is 105.59 mm of the bar's 120: 12%. Up the
    # layers 1.713 in of its 50 mm is 13%.
    fired = out["fired"]
    assert fired["job"] == 12
    wide, tall = fired["facts"]["tile_fired"]
    across = wide if fired["standOn"] in ("left", "right") else tall
    smaller = across * (13 - 12) / (100 - 12)
    assert fired["hint"] == (
        f"Set from your test bar: 12%. Up the layers it shrank 13%, so each tile comes out "
        f"about {smaller / 25.4:.2f} in smaller across its layers, and the joints that much wider."
    )
    assert out["kept"]["fired"] == pytest.approx([4.157 * 25.4, 1.713 * 25.4])
    back = out["back"]
    assert back["boxes"] == ["120", "50", f"{4.157 * 25.4:.2f}", f"{1.713 * 25.4:.2f}".rstrip("0")]
    assert back["units"] == ["mm", "mm"]
    assert back["job"] == 12


def test_save_test_bar_hands_its_print_file_to_the_save_panel_and_mesh_mode_keeps_its_weave() -> (
    None
):
    out = _bar_page(
        r"""
  const downloads = [];
  const make = document.createElement;
  document.createElement = (tag) => {
    const made = make(tag);
    if (tag === "a") {
      made.addEventListener("click", () => {
        downloads.push({ name: made.download, from: made.href.split("/")[0] });
      });
    }
    return made;
  };
  // Weave 1 on in Mesh Mode, as the potter left it.
  toggle("#weaveUseWeave", true);
  await settle(500);
  out.weaveBefore = $("#weaveUseWeave").checked;
  const before = JSON.stringify(page.patternObject());
  out.title = $("#tessTestBarButton").title;
  out.label = words("#tessTestBarButton");
  click("#tessTestBarButton");
  out.saying = words("#tessBarHint");
  await settle(3000);
  out.boxes = [$("#tessBarPrintedLength").value, $("#tessBarPrintedHeight").value];
  out.hint = words("#tessBarHint");
  // At another Clay shrinkage the bar is asked for the same way.
  type("#tessShrinkage", 12);
  await settle(1000);
  click("#tessTestBarButton");
  await settle(3000);
  out.downloads = downloads;
  out.asked = bodies("/api/tessellations/test-bar");
  out.after = { same: JSON.stringify(page.patternObject()) === before,
    weaveOn: $("#weaveUseWeave").checked };
  out.caution = $("#tessShrinkageCaution").textContent;
  out.reset = $("#tessResetButton").title;
"""
    )
    assert out["label"] == "Save test bar…"
    assert out["title"] == (
        "A bar to print and fire with your tiles' clay. Measure it before and after firing, "
        "and Clay shrinkage is set from it."
    )
    assert out["saying"] == "Saving the test bar…"
    assert out["downloads"] == [{"name": "shrinkage-test-bar.gcode", "from": "blob:clayline"}] * 2
    asked, again = out["asked"]
    assert again == asked
    assert sorted(asked) == ["print_files", "printer"]
    assert asked["print_files"]["path"]["pattern"]["settings"]["wave_on"] is False
    assert out["weaveBefore"] is True
    assert out["after"] == {"same": True, "weaveOn": True}
    # The boxes start at the bar as built: a whole number of layers tall.
    assert out["boxes"] == ["120", "49.5"]
    assert out["hint"] == MEASURE
    assert out["caution"] == (
        "With shrinkage at 0 the hook on the back fires too small for the rail. Save a test "
        "bar beside Clay shrinkage under Wall, or type your clay's shrinkage."
    )
    assert out["reset"].endswith(
        "Clay shrinkage set from a test bar stays too: it belongs to your clay."
    )
