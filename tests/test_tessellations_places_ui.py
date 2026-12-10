"""Places made with the shape tools on the Wall view (requested 2026-12-08:
docs/plan-size-fields-and-outline-shapes.md, section 8's Wall view part with
section 11's changes, built as section 9's second wave, 2a item 1).

These tests run the Tessellations panel whole in the page rig
(tests/weave_page_rig.py) against the studio app in this process, and read
what the panel sends and draws: the Tiles panel split in two, the Wall view's
tool strip making, moving, resizing, turning and deleting places, the boxes
typed for a chosen shape, Undo and Redo of places, the words beside a place,
and today's one dot, which sends exactly what it always sent.

The wall's grid stands in a box 300 wide and 150 tall in the rig, whatever the
wall's own shape: x runs across it and y down it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest


@pytest.fixture(autouse=True)
def scratch_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The potter's home folder, a scratch one: the panel starts with a folder
    inside it, and nothing is saved into it here."""

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    return home


def _page(body: str, **options: Any) -> dict[str, Any]:
    from test_tessellations_page import _run

    return _run(_WALL + body, **options)


# The Wall view's grid, presses on it, keys sent to it, and the places as
# the page holds them.
_WALL = r"""
  const grid = () => $("#tessWallGrid");
  const size = () => wall.state().plan.facts.wall_fired;
  // A place on the wall in millimetres from its bottom left, as a spot in
  // the rig's 300 by 150 box.
  const px = ([x, y]) => {
    const [wide, tall] = size();
    return [(x / wide) * 300, (1 - y / tall) * 150];
  };
  const press = (kind, [x, y], more = {}) => grid().dispatchEvent(new PointerEvent(
    kind, { bubbles: true, clientX: x, clientY: y, pointerId: 1, button: 0, ...more },
  ));
  const clickAt = ([x, y], more = {}) => grid().dispatchEvent(
    new MouseEvent("click", { bubbles: true, clientX: x, clientY: y, ...more }),
  );
  const tap = async (at, more = {}) => {
    press("pointerdown", at, more);
    press("pointerup", at, more);
    clickAt(at, more);
    await settle(1000);
  };
  const drag = async (from, to, more = {}) => {
    press("pointerdown", from, more);
    press("pointermove", to, more);
    press("pointerup", to, more);
    clickAt(to, more);
    await settle(1000);
  };
  const key = async (name, more = {}) => {
    grid().dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, key: name, ...more }));
    await settle(1000);
  };
  // A key sent where the page's focus is, as a potter's key press goes.
  const keyHere = async (name, more = {}) => {
    document.activeElement.dispatchEvent(
      new KeyboardEvent("keydown", { bubbles: true, key: name, ...more }),
    );
    await settle(1000);
  };
  // A button clicked as a pointer clicks it: it takes the focus first.
  const button = (selector) => {
    $(selector).focus();
    click(selector);
  };
  const space = (down) => grid().dispatchEvent(
    new KeyboardEvent(down ? "keydown" : "keyup", { bubbles: true, key: " ", code: "Space" }),
  );
  const places = () => wall.places();
  const sentPlaces = () => jobs().at(-1).grow_fields ?? null;
  const section = (name) => $(`section[data-section="${name}"]`);
  // The tools above the wall, the tray's boxes, a spot given as shares of the
  // wall, and Space held over a spot for a drag.
  const kit = window.ClaylineTessShapes;
  const tool = (name) => click(`#tessWallShapes [data-tess-shape-tool="${name}"]`);
  const field = (name) => `#tessWallShapes [data-tess-shape-field="${name}"] input`;
  const share = (x, y) => px([x * size()[0], y * size()[1]]);
  const lift = () => 22 / (300 / size()[0]);
  const frame = (k) => kit.frameOf(places()[k], size(), lift());
  const grab = async (from, to) => {
    press("pointermove", from);
    space(true);
    await drag(from, to);
    space(false);
  };
  const said = () => wall.state().places;
  const steps = async () => {
    click('input[name="tessTileSizes"][value="steps"]');
    await settle(1000);
  };
"""


# ------------------------------------------------------------------ the split


def test_tiles_and_tile_sizes_are_two_panels_and_every_control_still_works() -> None:
    out = _page(
        r"""
  await smallWall(4, 2, 600);
  out.order = $$("section.tess-section").map((one) => [
    one.dataset.section, one.querySelector(".section-index").textContent,
  ]);
  const inside = (name, selectors) => selectors.every((one) => section(name).contains($(one)));
  out.tiles = inside("grid", [
    'input[name="tessShape"]', "#tessBricksGroup", "#tessDiamondsGroup", "#tessPointFlatGroup",
    "#tessColumns", "#tessRows", "#tessTileWidth", "#tessTileHeight", "#tessJoint",
    "#tessGridReadout",
  ]);
  out.sizes = inside("sizes", [
    'input[name="tessTileSizes"]', "#tessStepsGroup", "#tessPointAcross", "#tessPointUp",
    "#tessRing", "#tessSizes", "#tessSmallest", "#tessSizesSummary",
  ]);
  out.sizesInTiles = section("grid").contains($('input[name="tessTileSizes"]'));
  const line = () => $('section[data-section="sizes"] .palette-summary').textContent;
  out.lines = [line()];
  // Every control on both panels still changes the wall.
  type("#tessColumns", 6);
  type("#tessRows", 3);
  type("#tessJoint", 4);
  await settle(1000);
  out.grid = ["columns", "rows", "joint_mm"].map((name) => jobs().at(-1)[name]);
  click('input[name="tessTileSizes"][value="steps"]');
  await settle(1000);
  out.lines.push(line());
  out.steps = [jobs().at(-1).tile_sizes, shown("#tessStepsGroup"), shown("#tessSizesField")];
  await tap([150, 75]);
  out.lines.push(line());
  type("#tessSizes", 2);
  await settle(1000);
  out.sizesSent = jobs().at(-1).sizes;
  out.lines.push(line());
  type("#tessRing", 150);
  await settle(1000);
  out.reach = jobs().at(-1).grow_point;
  click('input[name="tessTileSizes"][value="smooth"]');
  await settle(1000);
  out.lines.push(line());
  type("#tessSmallest", 60);
  await settle(1000);
  out.smallest = [jobs().at(-1).tile_sizes, jobs().at(-1).smallest_mm, shown("#tessSmallestField")];
  click('input[name="tessTileSizes"][value="same"]');
  await settle(1000);
  out.lines.push(line());
  click('input[name="tessShape"][value="brick"]');
  await settle(1000);
  out.shape = [jobs().at(-1).shape, shown("#tessBricksGroup")];
""",
        studio_controls=True,
    )
    assert out["order"] == [
        ["relief", "02"],
        ["size", "03"],
        ["grid", "04"],
        ["sizes", "05"],
        ["hanging", "06"],
        ["inside", "07"],
        ["weaves", "08"],
        ["files", "09"],
    ]
    assert out["tiles"] is True and out["sizes"] is True and out["sizesInTiles"] is False
    assert out["grid"] == [6, 3, 4]
    assert out["steps"] == ["steps", True, True]
    assert out["sizesSent"] == 2
    assert out["reach"][2] == pytest.approx(150 / 600)
    assert out["smallest"] == ["smooth", 60, True]
    assert out["shape"] == ["brick", True]
    # The closed panel's line: the choice, the places, In steps the sizes.
    first, steps, placed, two, smooth, same = out["lines"]
    assert first == "All the same"
    assert steps == "In steps · no places yet"
    assert placed.startswith("In steps · 1 place · ") and placed.endswith(" sizes")
    assert two == "In steps · 1 place · 2 sizes"
    assert smooth == "Smoothly · 1 place"
    assert same == "All the same"


# ------------------------------------------------------------- one geometry


_ONE_LINE = (
    {"kind": "oval", "x": 0.4, "y": 0.5, "w": 0.3, "h": 0.2, "turn": 20},
    {"kind": "box", "x": 0.5, "y": 0.45, "w": 0.25, "h": 0.3, "turn": 15, "round": 0.4},
    {"kind": "polygon", "x": 0.5, "y": 0.5, "w": 0.3, "h": 0.45, "sides": 3, "round": 0, "turn": 0},
    {"kind": "polygon", "x": 0.6, "y": 0.4, "w": 0.2, "h": 0.3, "sides": 7, "round": 0.6}
    | {"turn": -35},
    {
        "kind": "shape",
        "x": 0.45,
        "y": 0.5,
        "turn": 25,
        "points": [[0.3, 0.3], [0.6, 0.35], [0.55, 0.7], [0.35, 0.65]],
        "smooth": True,
    },
)


def test_a_place_and_an_outline_shape_from_the_same_dict_lie_on_one_line() -> None:
    import numpy as np

    from clayline import size_fields as sf
    from clayline import wall_outlines as wo

    wall = (600.0, 400.0)
    cases = [{**shape, "reach": 0.2} for shape in _ONE_LINE]
    for case in cases:
        field = sf.read([case])[0]
        mine = sf.outline(field, *wall)
        theirs = wo.shape_points(case, *wall)
        assert np.array_equal(mine, theirs), case["kind"]
    # A triangle's first corner is to the right of its middle, as an outline's.
    triangle = sf.outline(sf.read([cases[2]])[0], *wall)
    assert triangle[0][1] == 0.5 * 400.0 and triangle[0][0] > 0.5 * 600.0
    # Grown to the printed size, the line is the fired one grown.
    grown = sf.outline(sf.read([cases[1]])[0], 660.0, 440.0, 1.1)
    assert np.allclose(grown, wo.shape_points(cases[1], *wall) * 1.1, atol=1e-9)
    out = _page(
        r"""
  out.page = CASES.map((one) => wall.placesOn({ grow_fields: [one] }, WALL).outlines[0]);
  out.module = CASES.map((one) => kit.shapePoints(one, WALL));
""",
        CASES=cases,
        WALL=list(wall),
    )
    for case, page, module in zip(cases, out["page"], out["module"], strict=True):
        theirs = wo.shape_points(case, *wall)
        assert np.allclose(np.asarray(page), theirs, rtol=0, atol=1e-9), case["kind"]
        assert np.allclose(np.asarray(module), theirs, rtol=0, atol=1e-9), case["kind"]


# --------------------------------------------------------- the tools on the wall


def test_every_tool_makes_moves_resizes_turns_and_deletes_a_place() -> None:
    out = _page(
        r"""
  await smallWall(4, 2, 600);
  out.before = [shown("#tessWallTools"), shown("#tessPlaceChips")];
  await steps();
  out.wall = size();
  out.strip = $$("#tessWallShapes [data-tess-shape-tool]")
    .map((button) => [button.textContent, button.getAttribute("aria-pressed")]);
  out.shown = [shown("#tessWallTools"), shown("#tessWallSays"), said().says];
  const kept = (name) => {
    out[name] = { places: places(), sent: sentPlaces(), chosen: said().chosen, says: said().says };
  };

  // Ring: dragged from the middle out, an oval place with its Reach.
  tool("ring");
  out.ringTool = [said().tool, said().says];
  await drag(share(0.5, 0.5), share(0.6, 0.7));
  kept("ring");
  out.drawn = $$("#tessWallGrid .tess-grow-place").length;
  out.reaches = $$("#tessWallGrid .tess-grow-reach").length;
  // Space over it: a frame and its grips; a drag inside moves it.
  press("pointermove", share(0.5, 0.5));
  space(true);
  out.frame = [
    $$("#tessWallGrid .tess-shape-frame").length,
    $$("#tessWallGrid .tess-shape-grip").length,
    $$("#tessWallGrid .tess-shape-turn").length,
  ];
  space(false);
  await grab(share(0.5, 0.5), share(0.4, 0.5));
  kept("moved");
  // A corner resizes it about the opposite corner; the turn grip turns it.
  const far = frame(0).corners[2];
  await grab(px(far), px([far[0] + 30, far[1] + 20]));
  kept("resized");
  const top = frame(0).turnGrip;
  const middle = [places()[0].x * size()[0], places()[0].y * size()[1]];
  await grab(px(top), px([middle[0] - (top[1] - middle[1]), middle[1]]));
  kept("turned");
  // Delete takes the chosen place away.
  await key("Delete");
  kept("deleted");

  // Box: corner to corner.
  tool("box");
  await drag(share(0.2, 0.3), share(0.35, 0.6));
  kept("box");
  // Polygon: from the middle out to a corner, as many sides as Sides says.
  tool("polygon");
  type(field("sides"), 5);
  await drag(share(0.7, 0.5), share(0.7, 0.65));
  kept("polygon");
  // Shape: a corner a click, closed by clicking the first corner again.
  tool("shape");
  await tap(share(0.45, 0.2));
  await tap(share(0.6, 0.25));
  out.laying = [said().says, $$("#tessWallGrid .tess-shape.is-laying").length];
  await tap(share(0.55, 0.45));
  await tap(share(0.45, 0.2));
  kept("shape");
  // Dot: a click puts another dot.
  tool("dot");
  await tap(share(0.9, 0.85));
  kept("dot");
  out.dots = $$("#tessWallGrid .tess-grow-dot").length;
  // The shape laid point by point moves with Space, its points with it.
  const laid = places().findIndex((place) => place.kind === "shape");
  const inside = [places()[laid].x * size()[0], places()[laid].y * size()[1]];
  tool("tiles");
  await grab(px(inside), px([inside[0] + 12, inside[1] - 6]));
  kept("shapeMoved");
  // Its corner resizes it, and its turn grip turns it.
  const shapeCorner = frame(laid).corners[2];
  await grab(px(shapeCorner), px([shapeCorner[0] + 24, shapeCorner[1] + 12]));
  kept("shapeResized");
  const shapeTop = frame(laid).turnGrip;
  const shapeMiddle = [places()[laid].x * size()[0], places()[laid].y * size()[1]];
  await grab(px(shapeTop), px([shapeMiddle[0] + (shapeTop[1] - shapeMiddle[1]), shapeMiddle[1]]));
  kept("shapeTurned");
  // Chosen by its chip, Delete takes it away; Delete never picks a tile.
  button(`#tessPlaceChips [data-place-chip="${laid}"]`);
  out.chipChosen = [said().chosen, document.activeElement === grid()];
  await keyHere("Delete");
  kept("shapeDeleted");
  out.selected = wall.state().selected;
"""
    )
    wide, tall = out["wall"]
    assert out["before"] == [False, False]
    assert out["strip"] == [
        ["Tiles", "true"],
        ["Dot", "false"],
        ["Ring", "false"],
        ["Box", "false"],
        ["Polygon", "false"],
        ["Shape", "false"],
    ]
    assert out["shown"][:2] == [True, True]
    assert out["shown"][2] == (
        "The first click puts a dot. Dot, Ring, Box, Polygon and Shape make more places."
    )
    assert out["ringTool"][0] == "ring" and out["ringTool"][1].startswith("Drag from the middle")

    ring = out["ring"]
    [made] = ring["places"]
    assert made["kind"] == "oval" and ring["sent"] == ring["places"]
    assert made["x"] == pytest.approx(0.5, abs=1e-3) and made["y"] == pytest.approx(0.5, abs=1e-3)
    assert made["w"] * wide == pytest.approx(0.2 * wide, abs=0.5)
    assert made["h"] * tall == pytest.approx(0.4 * tall, abs=0.5)
    assert made["reach"] == pytest.approx(1 / 3)
    assert ring["chosen"] == 0
    assert out["drawn"] == 1 and out["reaches"] >= 1
    assert out["frame"] == [1, 4, 1]

    moved = out["moved"]["places"][0]
    assert moved["x"] == pytest.approx(0.4, abs=1e-3) and moved["y"] == pytest.approx(made["y"])
    assert (moved["w"], moved["h"]) == (made["w"], made["h"])
    assert out["moved"]["sent"] == out["moved"]["places"]

    resized = out["resized"]["places"][0]
    assert resized["w"] * wide == pytest.approx(made["w"] * wide + 30, abs=0.5)
    assert resized["h"] * tall == pytest.approx(made["h"] * tall + 20, abs=0.5)

    turned = out["turned"]["places"][0]
    assert turned["turn"] == pytest.approx(90, abs=1)
    assert (turned["w"], turned["h"]) == (resized["w"], resized["h"])
    assert out["deleted"]["places"] == [] and out["deleted"]["sent"] is None

    [box] = out["box"]["places"]
    assert box["kind"] == "box" and box["round"] == 0 and box["turn"] == 0
    assert box["w"] == pytest.approx(0.15, abs=1e-3) and box["h"] == pytest.approx(0.3, abs=1e-3)
    polygon = out["polygon"]["places"][-1]
    assert polygon["kind"] == "polygon" and polygon["sides"] == 5
    assert polygon["w"] * wide == pytest.approx(2 * 0.15 * tall, abs=0.5)
    assert polygon["turn"] == pytest.approx(90, abs=1e-6)

    assert out["laying"][0].startswith("Click to lay each corner") and out["laying"][1] == 1
    shape = out["shape"]["places"][-1]
    assert shape["kind"] == "shape" and shape["smooth"] is False and shape["turn"] == 0
    assert shape["points"] == [
        [pytest.approx(0.45, abs=1e-3), pytest.approx(0.2, abs=1e-3)],
        [pytest.approx(0.6, abs=1e-3), pytest.approx(0.25, abs=1e-3)],
        [pytest.approx(0.55, abs=1e-3), pytest.approx(0.45, abs=1e-3)],
    ]
    assert shape["x"] == pytest.approx(0.525, abs=1e-3)
    assert shape["y"] == pytest.approx(0.325, abs=1e-3)
    assert out["shape"]["sent"] == out["shape"]["places"]

    dot = out["dot"]["places"][-1]
    assert dot["kind"] == "point" and len(out["dot"]["places"]) == 4
    assert dot["x"] == pytest.approx(0.9, abs=1e-3) and dot["y"] == pytest.approx(0.85, abs=1e-3)
    assert out["dots"] == 1

    laid = next(k for k, one in enumerate(out["shapeMoved"]["places"]) if one["kind"] == "shape")
    after = out["shapeMoved"]["places"][laid]
    dx, dy = 12 / wide, -6 / tall
    assert after["x"] == pytest.approx(shape["x"] + dx, abs=1e-3)
    assert after["y"] == pytest.approx(shape["y"] + dy, abs=1e-3)
    for (x0, y0), (x1, y1) in zip(shape["points"], after["points"], strict=True):
        assert x1 == pytest.approx(x0 + dx, abs=1e-3) and y1 == pytest.approx(y0 + dy, abs=1e-3)
    grown = out["shapeResized"]["places"][laid]
    span = max(p[0] for p in after["points"]) - min(p[0] for p in after["points"])
    spread = max(p[0] for p in grown["points"]) - min(p[0] for p in grown["points"])
    assert spread * wide == pytest.approx(span * wide + 24, abs=0.5)
    assert out["shapeTurned"]["places"][laid]["turn"] == pytest.approx(-90, abs=1)
    assert out["shapeTurned"]["places"][laid]["points"] == grown["points"]
    assert out["chipChosen"] == [laid, True]
    assert len(out["shapeDeleted"]["places"]) == 3
    assert all(one["kind"] != "shape" for one in out["shapeDeleted"]["places"])
    assert out["selected"] is None


def test_a_box_and_a_polygon_move_resize_turn_and_delete_as_the_ring_does() -> None:
    out = _page(
        r"""
  await smallWall(4, 2, 600);
  await steps();
  out.wall = size();
  tool("box");
  await drag(share(0.2, 0.3), share(0.35, 0.6));
  tool("polygon");
  type(field("sides"), 6);
  await drag(share(0.7, 0.5), share(0.7, 0.65));
  tool("tiles");
  const middle = (k) => [places()[k].x * size()[0], places()[k].y * size()[1]];
  // Space over each: a drag inside moves it, a corner resizes it, the turn
  // grip turns it, each one step.
  const handled = async (k) => {
    const seen = { made: places()[k] };
    const m = middle(k);
    await grab(px(m), px([m[0] - 20, m[1] + 10]));
    seen.moved = places()[k];
    // A corner carried out from the middle, a third again as far, whatever
    // way the shape is turned: the frame grows by a sixth about the far corner.
    const corner = frame(k).corners[2];
    const from = middle(k);
    const out3 = [0, 1].map((axis) => corner[axis] + (corner[axis] - from[axis]) / 3);
    await grab(px(corner), px(out3));
    seen.resized = places()[k];
    // The turn grip carried a quarter turn anticlockwise round the middle.
    const top = frame(k).turnGrip;
    const now = middle(k);
    await grab(px(top), px([now[0] - (top[1] - now[1]), now[1] + (top[0] - now[0])]));
    seen.turned = places()[k];
    seen.sent = sentPlaces()[k];
    return seen;
  };
  out.box = await handled(0);
  out.polygon = await handled(1);
  out.steps = said().steps;
  // The polygon chosen by its chip, Delete takes it away; then the box.
  button('#tessPlaceChips [data-place-chip="1"]');
  await keyHere("Delete");
  out.afterPolygon = places().map((one) => one.kind);
  button('#tessPlaceChips [data-place-chip="0"]');
  await keyHere("Delete");
  out.afterBox = [places(), sentPlaces()];
"""
    )
    wide, tall = out["wall"]
    box = out["box"]
    made, moved, resized, turned = box["made"], box["moved"], box["resized"], box["turned"]
    assert made["kind"] == "box"
    assert moved["x"] * wide == pytest.approx(made["x"] * wide - 20, abs=0.5)
    assert moved["y"] * tall == pytest.approx(made["y"] * tall + 10, abs=0.5)
    assert (moved["w"], moved["h"]) == (made["w"], made["h"])
    assert resized["w"] == pytest.approx(made["w"] * 7 / 6, rel=0.01)
    assert resized["h"] == pytest.approx(made["h"] * 7 / 6, rel=0.01)
    assert turned["turn"] == pytest.approx(90, abs=1)
    assert (turned["w"], turned["h"]) == (resized["w"], resized["h"])
    assert box["sent"] == turned

    polygon = out["polygon"]
    made, moved, resized, turned = (
        polygon["made"],
        polygon["moved"],
        polygon["resized"],
        polygon["turned"],
    )
    assert made["kind"] == "polygon" and made["sides"] == 6
    assert moved["x"] * wide == pytest.approx(made["x"] * wide - 20, abs=0.5)
    assert moved["y"] * tall == pytest.approx(made["y"] * tall + 10, abs=0.5)
    # Resized, it grows by a sixth and stays even-sided.
    assert resized["w"] == pytest.approx(made["w"] * 7 / 6, rel=0.01)
    assert resized["w"] * wide == pytest.approx(resized["h"] * tall, abs=0.5)
    assert (turned["turn"] - made["turn"]) % 360 == pytest.approx(90, abs=1)
    assert (turned["w"], turned["h"]) == (resized["w"], resized["h"])
    assert polygon["sent"] == turned
    # Two made, three moves each: eight steps to undo.
    assert out["steps"] == [8, 0]
    assert out["afterPolygon"] == ["box"]
    assert out["afterBox"] == [[], None]


def test_a_click_on_a_place_s_edge_chooses_it_and_inside_picks_the_tile() -> None:
    out = _page(
        r"""
  await smallWall(4, 2, 600);
  await steps();
  tool("box");
  await drag(share(0.3, 0.3), share(0.6, 0.7));
  tool("tiles");
  // A tile well away from the box and its Reach: the box is let go.
  await tap(share(0.8, 0.5));
  out.away = [said().chosen, Boolean(wall.state().selected)];
  out.hint = said().says;
  // Inside the box a click picks the tile there, as a click always did.
  await tap(share(0.45, 0.5));
  out.inside = [said().chosen, Boolean(wall.state().selected)];
  // On its edge, the click chooses the box and lets go of the tile.
  await tap(share(0.3, 0.5));
  out.edge = [
    said().chosen,
    wall.state().selected,
    said().says,
    $$('#tessPlaceChips button[aria-pressed="true"]').map((one) => one.textContent),
    shown("#tessRingField"),
    shown("#tessPointAcrossField"),
    document.activeElement === grid(),
    $$("#tessWallGrid .tess-grow-place.is-chosen").length,
  ];
  // A little outside its line still lands, and a drag from it moves nothing.
  await tap(share(0.8, 0.5));
  const [x, y] = share(0.6, 0.5);
  const before = JSON.stringify(places());
  await drag([x + 3, y], [x + 30, y]);
  out.outside = [said().chosen, JSON.stringify(places()) === before, said().steps];
  // The arrow keys move it, and Delete takes it away.
  const was = places()[0].x;
  await keyHere("ArrowRight");
  out.nudged = (places()[0].x - was) * size()[0];
  await keyHere("Delete");
  out.deleted = places().length;
  // With Dot, a click on a place's edge puts a dot there.
  tool("box");
  await drag(share(0.3, 0.3), share(0.6, 0.7));
  tool("dot");
  await tap(share(0.3, 0.5));
  out.dot = [places().map((one) => one.kind), said().chosen];
"""
    )
    assert out["hint"] == (
        "Click a tile, or a place's edge, to choose it. Drag a dot, or a dashed Reach, to move it."
    )
    assert out["away"] == [None, True]
    assert out["inside"] == [None, True]
    chosen, selected, says, pressed, reach, across, focused, marked = out["edge"]
    assert chosen == 0 and selected is None
    assert says.startswith("Delete takes the chosen place away")
    assert pressed == ["Place 1"]
    assert reach is True and across is False and focused is True and marked == 1
    assert out["outside"] == [0, True, [1, 0]]
    assert out["nudged"] == pytest.approx(5, abs=1e-6)
    assert out["deleted"] == 0
    # A dot put with Dot is chosen, as a shape made is.
    assert out["dot"] == [["box", "point"], 1]


# ------------------------------------------------------------- each Reach


def test_each_place_s_reach_is_its_own_handle_and_its_own_box() -> None:
    out = _page(
        r"""
  await smallWall(4, 2, 600);
  await steps();
  out.wall = size();
  const [wide, tall] = size();
  // An oval left of the middle and a box right of it, each with its Reach.
  tool("ring");
  await drag(share(0.4, 0.5), share(0.45, 0.6));
  tool("box");
  await drag(share(0.55, 0.4), share(0.65, 0.6));
  tool("tiles");
  out.made = places();
  // A spot on the oval's dashed Reach, left of it, and on the box's, right of it.
  const ovalReach = () => {
    const one = places()[0];
    return [(one.x - one.w / 2 - one.reach) * wide, one.y * tall];
  };
  const boxReach = () => {
    const one = places()[1];
    return [(one.x + one.w / 2 + one.reach) * wide, one.y * tall];
  };
  const left = ovalReach();
  await drag(px(left), px([left[0] - 20, left[1]]));
  out.oval = { places: places(), sent: sentPlaces(), selected: wall.state().selected };
  const right = boxReach();
  await drag(px(right), px([right[0] - 30, right[1]]));
  out.box = { places: places(), sent: sentPlaces(), selected: wall.state().selected };

  // Chosen by its chip, the oval shows only its Reach box, and the wall
  // takes the keys.
  button('#tessPlaceChips [data-place-chip="0"]');
  out.chip = [
    said().chosen,
    document.activeElement === grid(),
    shown("#tessPointAcrossField"),
    shown("#tessPointUpField"),
    shown("#tessRingField"),
    Number($("#tessRing").value),
  ];
  type("#tessRing", 150);
  await settle(1000);
  out.typed = places();

  // Add place puts a dot, chosen, and the wall takes the keys: Delete takes
  // it away again.
  button("#tessAddPlace");
  out.added = [places().length, said().chosen, document.activeElement === grid()];
  await keyHere("Delete");
  out.deleted = places().length;

  // Smoothly two places that touch join, and so do their Reaches: one line,
  // drawn at the longer one. With both the same, dragging the line in brings
  // both in with it. The box is typed over the oval's right side first.
  button('#tessPlaceChips [data-place-chip="1"]');
  type("#tessRing", 150);
  await settle(1000);
  type(field("left"), (places()[0].x + places()[0].w / 2) * wide - 10);
  await settle(1000);
  click('input[name="tessTileSizes"][value="smooth"]');
  await settle(1000);
  out.joinedBefore = [wall.state().plan.ok, places().map((one) => one.reach)];
  const boxNow = places()[1];
  const onLine = [(boxNow.x + boxNow.w / 2) * wide + 150, boxNow.y * tall];
  await drag(px(onLine), px([onLine[0] - 30, onLine[1]]));
  out.joinedIn = { places: places(), sent: sentPlaces() };
  // Dragged out again, the one it belongs to goes out and the other stays.
  const further = [(boxNow.x + boxNow.w / 2) * wide + 120, boxNow.y * tall];
  await drag(px(further), px([further[0] + 40, further[1]]));
  out.joinedOut = places();

  // Smoothly, the oval alone: its dashed Reach is its handle too.
  button('#tessPlaceChips [data-place-chip="1"]');
  await keyHere("Delete");
  const before = places()[0].reach;
  const smoothly = ovalReach();
  await drag(px(smoothly), px([smoothly[0] - 24, smoothly[1]]));
  out.smooth = { before, places: places(), sent: sentPlaces(), selected: wall.state().selected };
"""
    )
    wide, _tall = out["wall"]
    oval, box = out["made"]
    assert (oval["kind"], box["kind"]) == ("oval", "box")

    # Dragging the oval's Reach changes the oval's alone, and the plan gets it.
    dragged_oval, same_box = out["oval"]["places"]
    assert dragged_oval["reach"] * wide == pytest.approx(oval["reach"] * wide + 20, abs=0.5)
    assert same_box == box
    assert {k: v for k, v in dragged_oval.items() if k != "reach"} == {
        k: v for k, v in oval.items() if k != "reach"
    }
    assert out["oval"]["sent"] == out["oval"]["places"] and out["oval"]["selected"] is None

    # And the box's Reach the box's alone.
    same_oval, dragged_box = out["box"]["places"]
    assert same_oval == dragged_oval
    assert dragged_box["reach"] * wide == pytest.approx(box["reach"] * wide - 30, abs=0.5)
    assert out["box"]["sent"] == out["box"]["places"] and out["box"]["selected"] is None

    chosen, focused, across, up, reach_shown, reach_box = out["chip"]
    assert chosen == 0 and focused is True
    assert (across, up, reach_shown) == (False, False, True)
    assert reach_box == pytest.approx(dragged_oval["reach"] * wide, abs=1)
    typed_oval, typed_box = out["typed"]
    assert typed_oval["reach"] * wide == pytest.approx(150, abs=1e-6)
    assert typed_box == dragged_box

    assert out["added"] == [3, 2, True]
    assert out["deleted"] == 2

    ok, reaches = out["joinedBefore"]
    assert ok is True
    assert [reach * wide for reach in reaches] == [pytest.approx(150), pytest.approx(150)]
    joined_in = out["joinedIn"]
    assert [one["reach"] * wide for one in joined_in["places"]] == [
        pytest.approx(120, abs=0.5),
        pytest.approx(120, abs=0.5),
    ]
    assert joined_in["sent"] == joined_in["places"]
    longest = max(one["reach"] for one in out["joinedOut"]) * wide
    assert longest == pytest.approx(160, abs=0.5)
    assert min(one["reach"] for one in out["joinedOut"]) * wide == pytest.approx(120, abs=0.5)

    smooth = out["smooth"]
    [smooth_oval] = smooth["places"]
    assert smooth_oval["kind"] == "oval"
    assert smooth_oval["reach"] * wide == pytest.approx(smooth["before"] * wide + 24, abs=0.5)
    assert smooth["sent"] == smooth["places"] and smooth["selected"] is None


# ------------------------------------------------------------ the typed boxes


_FRAME = ("left", "bottom", "width", "height")


def test_the_typed_boxes_move_and_size_the_chosen_shape_in_the_wall_s_unit() -> None:
    out = _page(
        r"""
  await smallWall(4, 2, 600);
  await steps();
  const NAMES = ["left", "bottom", "width", "height"];
  const wrap = (name) => $(`#tessWallShapes [data-tess-shape-field="${name}"]`);
  const read = () => NAMES.map((name) => $(field(name)).value);
  out.wall = size();
  out.noneChosen = NAMES.map((name) => shown(`#tessWallShapes [data-tess-shape-field="${name}"]`));
  tool("box");
  await drag(share(0.2, 0.3), share(0.4, 0.6));
  out.shown = NAMES.map((name) => !wrap(name).hidden);
  out.labels = NAMES.map((name) => wrap(name).querySelector("span").textContent);
  out.titles = NAMES.map((name) => wrap(name).getAttribute("title"));
  out.first = read();
  type(field("left"), 100);
  await settle(1000);
  out.left = [places()[0], sentPlaces()[0], read()];
  type(field("bottom"), 50);
  await settle(1000);
  out.bottom = places()[0];
  type(field("width"), 150);
  await settle(1000);
  out.width = places()[0];
  type(field("height"), 90);
  await settle(1000);
  out.height = [places()[0], read()];
  type(field("width"), 0);
  await settle(1000);
  out.none = [places()[0], said().says, read()];
  // A polygon keeps its sides even: its height follows its width.
  tool("polygon");
  await drag(share(0.7, 0.5), share(0.75, 0.5));
  out.polygonBefore = read();
  type(field("width"), 80);
  await settle(1000);
  out.polygon = read();
  // A shape laid point by point.
  tool("shape");
  for (const [x, y] of [[0.1, 0.1], [0.3, 0.15], [0.2, 0.4]]) await tap(share(x, y));
  await key("Enter");
  out.shapeBefore = read();
  type(field("left"), 20);
  await settle(1000);
  type(field("height"), 60);
  await settle(1000);
  out.shape = [places().at(-1), read()];
  // In inches the boxes read and take inches.
  click('[data-unit-choice="in"]');
  await settle(1000);
  out.inches = [read(), NAMES.map((name) => wrap(name).querySelector("span").textContent)];
  type(field("left"), 2);
  await settle(1000);
  out.leftInches = [places().at(-1), read()];
  // Corner, beside them, reads and takes inches too.
  button('#tessPlaceChips [data-place-chip="0"]');
  const corner = '#tessWallShapes [data-tess-shape-field="corner"]';
  const cornerNow = () => [$(corner).querySelector("span").textContent, $(`${corner} input`).value];
  out.cornerInches = cornerNow();
  type(`${corner} input`, 0.5);
  await settle(1000);
  out.cornerTyped = [places()[0].round * kit.cornerMost(places()[0], size()), cornerNow()];
  click('[data-unit-choice="mm"]');
  await settle(1000);
  out.cornerMm = cornerNow();
  // The Outline view's tray has the same boxes, with the same words.
  click("#tessOutlineTab");
  await settle(1000);
  out.outline = NAMES.map((name) => {
    const one = $(`#tessOutlineShapes [data-tess-shape-field="${name}"]`);
    return one ? [one.querySelector("span").textContent, one.getAttribute("title")] : null;
  });
""",
        studio_controls=True,
    )
    wide, tall = out["wall"]
    assert out["noneChosen"] == [False, False, False, False]
    assert out["shown"] == [True, True, True, True]
    assert out["labels"] == ["Left (mm)", "Bottom (mm)", "Width (mm)", "Height (mm)"]
    assert all("after firing" in title for title in out["titles"])
    expected = [0.2 * wide, 0.3 * tall, 0.2 * wide, 0.3 * tall]
    assert [float(value) for value in out["first"]] == pytest.approx(expected, abs=0.06)

    box, sent, boxes = out["left"]
    assert box["x"] * wide - box["w"] * wide / 2 == pytest.approx(100)
    assert box["w"] * wide == pytest.approx(0.2 * wide) and sent == box
    assert float(boxes[0]) == 100
    bottom = out["bottom"]
    assert bottom["y"] * tall - bottom["h"] * tall / 2 == pytest.approx(50)
    width = out["width"]
    assert width["w"] * wide == pytest.approx(150)
    assert width["x"] * wide - 75 == pytest.approx(100)
    height, boxes = out["height"]
    assert height["h"] * tall == pytest.approx(90)
    assert height["y"] * tall - 45 == pytest.approx(50)
    assert [float(value) for value in boxes] == pytest.approx([100, 50, 150, 90])
    still, says, boxes = out["none"]
    assert still == height and says == "A shape needs some size: type a number more than 0."
    assert [float(value) for value in boxes] == pytest.approx([100, 50, 150, 90])

    left, bottom, across, up = (float(value) for value in out["polygonBefore"])
    assert across == pytest.approx(60, abs=0.06)
    grown = [float(value) for value in out["polygon"]]
    assert grown[0] == pytest.approx(left, abs=0.06)
    assert grown[2] == 80
    assert grown[3] == pytest.approx(up * 80 / across, abs=0.1)
    assert grown[1] == pytest.approx(bottom, abs=0.06)

    shape, boxes = out["shape"]
    assert shape["kind"] == "shape"
    assert min(x for x, _ in shape["points"]) * wide == pytest.approx(20)
    ys = [y * tall for _, y in shape["points"]]
    assert max(ys) - min(ys) == pytest.approx(60)
    assert min(ys) == pytest.approx(float(out["shapeBefore"][1]), abs=0.06)
    assert [float(value) for value in boxes][::3] == pytest.approx([20, 60])

    boxes, labels = out["inches"]
    assert labels == ["Left (in)", "Bottom (in)", "Width (in)", "Height (in)"]
    assert float(boxes[0]) == pytest.approx(20 / 25.4, abs=5e-4)
    assert float(boxes[3]) == pytest.approx(60 / 25.4, abs=5e-4)
    moved, boxes = out["leftInches"]
    assert min(x for x, _ in moved["points"]) * wide == pytest.approx(2 * 25.4)
    assert float(boxes[0]) == 2
    assert out["cornerInches"] == ["Corner (in)", "0"]
    radius, typed = out["cornerTyped"]
    assert radius == pytest.approx(0.5 * 25.4) and typed == ["Corner (in)", "0.5"]
    assert out["cornerMm"] == ["Corner (mm)", "12.7"]

    assert out["outline"] == [
        [label, title] for label, title in zip(out["labels"], out["titles"], strict=True)
    ]


# ------------------------------------------------------------------- undo


def test_undo_and_redo_step_through_the_places_in_the_wall_view() -> None:
    out = _page(
        r"""
  await smallWall(4, 2, 600);
  await steps();
  out.wall = size();
  out.start = [wall.historyState(), said().steps];
  tool("box");
  await drag(share(0.2, 0.3), share(0.4, 0.6));
  await key("ArrowRight");
  type(field("width"), 150);
  await settle(1000);
  grid().focus();
  out.made = places();
  out.able = [wall.historyState(), said().steps];
  const back = async () => {
    wall.undo();
    await settle(1000);
    return [places(), sentPlaces()];
  };
  out.undone = [await back(), await back(), await back()];
  out.none = [wall.historyState(), said().steps];
  wall.redo();
  await settle(1000);
  wall.redo();
  await settle(1000);
  out.redone = [places(), wall.historyState()];
  // A dot dragged and its Reach typed are steps too; a tap that only
  // chooses it is not.
  tool("dot");
  await tap(share(0.8, 0.5));
  const dot = places().length - 1;
  await drag(share(0.8, 0.5), share(0.85, 0.4));
  await tap(share(0.85, 0.4));
  out.dotChosen = said().chosen === dot;
  type("#tessRing", 120);
  await settle(1000);
  $("#tessRing").blur?.();
  grid().focus();
  out.dotSteps = said().steps;
  wall.undo();
  await settle(1000);
  out.reachBack = places()[dot].reach;
  // Everything on the wall is one history (requested 2026-12-09): the
  // places' steps are there while a box is typed in, where Undo commits the
  // box first, and in the Outline view.
  $("#tessRing").focus();
  out.typing = wall.historyState();
  grid().focus();
  click("#tessOutlineTab");
  await settle(1000);
  out.outlineView = [wall.historyState(), said().steps];
  click("#tessWallTab");
  await settle(1000);
  // All the same lets the places go, in a step of its own: Undo brings them back.
  const kept = places();
  click('input[name="tessTileSizes"][value="same"]');
  await settle(1000);
  out.same = [wall.historyState(), said().steps, sentPlaces()];
  wall.undo();
  await settle(1000);
  out.sameUndone = [JSON.stringify(places()) === JSON.stringify(kept), said().steps];
"""
    )
    wide, _tall = out["wall"]
    # The wall's own steps come before the places'.
    assert out["start"] == [{"canUndo": True, "canRedo": False}, [0, 0]]
    box = out["made"][0]
    assert out["able"] == [{"canUndo": True, "canRedo": False}, [3, 0]]
    (nudged, sent_nudged), (made, _), (nothing, sent_nothing) = out["undone"]
    assert nudged[0]["w"] != box["w"] and nudged[0]["x"] != made[0]["x"]
    assert sent_nudged == nudged
    assert nudged[0]["x"] * wide == pytest.approx(made[0]["x"] * wide + 5)
    assert nothing == [] and sent_nothing is None
    assert out["none"] == [{"canUndo": True, "canRedo": True}, [0, 3]]
    redone, state = out["redone"]
    assert redone == nudged and state == {"canUndo": True, "canRedo": True}
    assert out["dotChosen"] is True
    assert out["dotSteps"] == [5, 0]
    assert out["reachBack"] != pytest.approx(120 / 600)
    assert out["typing"] == {"canUndo": True, "canRedo": True}
    assert out["outlineView"] == [{"canUndo": True, "canRedo": True}, [4, 1]]
    assert out["same"] == [{"canUndo": True, "canRedo": False}, [5, 0], None]
    assert out["sameUndone"] == [True, [4, 1]]


# --------------------------------------------------------- words beside places


def test_the_words_beside_a_place_say_when_it_is_off_the_wall_or_too_small() -> None:
    out = _page(
        r"""
  await smallWall(4, 2, 600);
  await steps();
  click("#tessAddPlace");
  await settle(1000);
  out.added = [places(), said().chosen, $$("#tessPlaceChips button").map((one) => one.textContent)];
  // A box round the middle of a tile of the bottom row: nothing to say.
  tool("box");
  await drag(share(0.55, 0.15), share(0.7, 0.4));
  out.quiet = [shown("#tessPlaceNotes"), words("#tessPlaceNotes")];
  // Dragged off the wall, it says so beside it as it goes, and after.
  press("pointermove", share(0.625, 0.275));
  space(true);
  press("pointerdown", share(0.625, 0.275));
  press("pointermove", share(1.6, 0.45));
  out.moving = [shown("#tessPlaceNotes"), words("#tessPlaceNotes")];
  press("pointerup", share(1.6, 0.45));
  clickAt(share(1.6, 0.45));
  space(false);
  await settle(1000);
  out.off = [shown("#tessPlaceNotes"), words("#tessPlaceNotes"), wall.state().plan.ok];
  wall.undo();
  await settle(1000);
  out.back = shown("#tessPlaceNotes");
  // A ring too small to hold a tile: the plan says so beside it.
  tool("ring");
  await drag(share(0.9, 0.5), share(0.92, 0.52));
  out.small = [words("#tessPlaceNotes"), wall.state().plan.ok];
  // A shape whose line crosses itself is refused where it is laid.
  tool("shape");
  const count = places().length;
  for (const [x, y] of [[0.1, 0.1], [0.3, 0.3], [0.3, 0.1], [0.1, 0.3]]) await tap(share(x, y));
  await key("Enter");
  out.crosses = [said().says, places().length === count];
  await key("Escape");
  out.letGo = [said().says, $$("#tessWallGrid .tess-shape.is-laying").length];
"""
    )
    places, chosen, chips = out["added"]
    assert places == [{"kind": "point", "x": 0.5, "y": 0.5, "reach": pytest.approx(1 / 3)}]
    assert chosen == 0 and chips == ["Place 1", "Add place"]
    assert out["quiet"] == [False, ""]
    assert out["moving"] == [True, "This place is off the wall. Move it onto the wall."]
    assert out["off"] == [True, "This place is off the wall. Move it onto the wall.", True]
    assert out["back"] is False
    assert "Too small to hold a tile here. Make it bigger or the tiles smaller." in out["small"][0]
    assert out["small"][1] is True
    assert out["crosses"][0].startswith("This line crosses itself") and out["crosses"][1] is True
    assert out["letGo"][1] == 0
    assert not out["letGo"][0].startswith("This line crosses itself")


_HELD = (
    "This place keeps a part on the wall, since no other place is on it. Put another place on "
    "the wall to move this one off."
)


def test_the_only_place_on_the_wall_keeps_a_part_on_it() -> None:
    # A wall with no place on it is refused, and a refused wall hides the
    # wall and its tools, so the only place on the wall stops at its edge, as
    # a dot always has; with another place on the wall it may go wholly off.
    out = _page(
        r"""
  await smallWall(4, 2, 600);
  await steps();
  tool("box");
  await drag(share(0.4, 0.3), share(0.6, 0.6));
  tool("tiles");
  const [wide] = size();
  const left = () => (places()[0].x - places()[0].w / 2) * wide;
  const kept = () => [
    left(), wall.state().plan.ok, shown("#tessWallState"), said().says, said().steps,
  ];
  // Dragged far past the right edge with Space: it stops with a part on.
  press("pointermove", share(0.5, 0.45));
  space(true);
  press("pointerdown", share(0.5, 0.45));
  press("pointermove", share(1.9, 0.45));
  out.dragging = [left(), said().says];
  // Back towards the wall it follows the hand again.
  press("pointermove", share(0.8, 0.45));
  out.back = [places()[0].x, said().says];
  press("pointermove", share(1.9, 0.45));
  press("pointerup", share(1.9, 0.45));
  clickAt(share(1.9, 0.45));
  space(false);
  await settle(1000);
  out.dragged = kept();
  // The arrow keys stop there too, and a step that moves nothing is none.
  button('#tessPlaceChips [data-place-chip="0"]');
  for (let k = 0; k < 4; k += 1) await keyHere("ArrowRight", { shiftKey: true });
  out.nudged = kept();
  // Typed past the wall, Left stops at its edge too. Moved back freely,
  // the line no longer says it is kept on the wall.
  await keyHere("ArrowLeft", { shiftKey: true });
  out.freed = said().says;
  await keyHere("ArrowLeft", { shiftKey: true });
  type(field("left"), 900);
  await settle(1000);
  out.typed = [...kept(), Number($(field("left")).value)];
  // With a dot on the wall, the box may go wholly off, and says so.
  click("#tessAddPlace");
  await settle(1000);
  button('#tessPlaceChips [data-place-chip="0"]');
  for (let k = 0; k < 4; k += 1) await keyHere("ArrowRight", { shiftKey: true });
  out.free = [...kept(), words("#tessPlaceNotes")];
  // The dot, now the only place on the wall, is not taken away while the
  // box is off it; the box goes first, then the dot.
  button('#tessPlaceChips [data-place-chip="1"]');
  await keyHere("Delete");
  out.lastOn = [places().map((one) => one.kind), said().says, wall.state().plan.ok];
  button('#tessPlaceChips [data-place-chip="0"]');
  await keyHere("Delete");
  button('#tessPlaceChips [data-place-chip="0"]');
  await keyHere("Delete");
  out.cleared = [places().length, wall.state().plan.ok, shown("#tessWallState")];
  // A place a millimetre wide, wholly on the wall, is on it: nothing is held.
  tool("polygon");
  await drag(share(0.5, 0.5), share(0.5, 0.7));
  tool("tiles");
  type(field("width"), 1);
  type(field("height"), 1);
  await settle(1000);
  out.tiny = [places()[0].w * wide, places()[0].h * size()[1], said().says, wall.state().plan.ok];
"""
    )
    left, says = out["dragging"]
    assert 595 < left < 600 and says == _HELD
    x, says = out["back"]
    assert x == pytest.approx(0.8, abs=1e-3) and says != _HELD
    left, ok, showing, says, steps = out["dragged"]
    assert 595 < left < 600 and ok is True and showing is True and says == _HELD
    assert steps == [2, 0]
    left, ok, showing, says, steps = out["nudged"]
    assert 595 < left < 600 and ok is True and showing is True and says == _HELD
    assert steps == [2, 0]
    left, ok, showing, says, steps, boxed = out["typed"]
    assert 595 < left < 600 and ok is True and showing is True and says == _HELD
    assert boxed == pytest.approx(left, abs=0.06) and steps == [5, 0]
    left, ok, showing, says, steps, notes = out["free"]
    assert left > 600 and ok is True and showing is True
    assert notes == "This place is off the wall. Move it onto the wall."
    assert out["lastOn"] == [
        ["box", "point"],
        "This is the only place on the wall. Take away the places off the wall first, or put "
        "another place on it.",
        True,
    ]
    assert out["cleared"] == [0, True, True]
    assert out["freed"] != _HELD
    width, height, says, ok = out["tiny"]
    # Typed 1 by 1: under a square millimetre of clay, all of it on the wall.
    # (A polygon's frame is a little wider than the width typed.)
    assert width < 1.2 and height < 1.2
    assert says != _HELD and ok is True


def test_a_laid_shape_alone_on_the_wall_keeps_a_part_on_it_too() -> None:
    out = _page(
        r"""
  await smallWall(4, 2, 600);
  click('input[name="tessTileSizes"][value="smooth"]');
  await settle(1000);
  tool("shape");
  for (const [x, y] of [[0.2, 0.3], [0.35, 0.3], [0.27, 0.6]]) await tap(share(x, y));
  await key("Enter");
  tool("tiles");
  const [wide] = size();
  const was = places()[0];
  press("pointermove", share(0.27, 0.4));
  space(true);
  press("pointerdown", share(0.27, 0.4));
  press("pointermove", share(-0.8, 0.4));
  press("pointerup", share(-0.8, 0.4));
  clickAt(share(-0.8, 0.4));
  space(false);
  await settle(1000);
  const now = places()[0];
  out.held = {
    right: Math.max(...now.points.map(([x]) => x * wide)),
    shifts: now.points.map(([x, y], k) => [(x - was.points[k][0]) * wide, y - was.points[k][1]]),
    middle: (now.x - was.x) * wide,
    ok: wall.state().plan.ok,
    says: said().says,
  };
"""
    )
    held = out["held"]
    assert 0 < held["right"] < 5 and held["ok"] is True and held["says"] == _HELD
    # Every corner moved alike, and its middle with them.
    first = held["shifts"][0][0]
    assert first < -200
    for dx, dy in held["shifts"]:
        assert dx == pytest.approx(first, abs=1e-6) and dy == pytest.approx(0, abs=1e-9)
    assert held["middle"] == pytest.approx(first, abs=1e-6)


# ------------------------------------------------------------------ one dot


# What a wall of one dot sent at 55c3e88, request by request, for the session
# below: the choice, then the dot as the old point and as one place.
def _dot(x: float, y: float, reach: float) -> tuple[str, list[float], list[dict[str, Any]]]:
    return "steps", [x, y, reach], [{"kind": "point", "x": x, "y": y, "reach": reach}]


_ONE_DOT_SENT = [
    ("same", None, None),
    ("steps", None, None),
    _dot(0.5, 0.5, 1 / 3),
    _dot(0.4, 0.6, 1 / 3),
    _dot(0.4, 0.6, 0.4),
    _dot(250 / 600, 0.6, 0.4),
    _dot(250 / 600, 1 / 3, 0.4),
    _dot(250 / 600, 1 / 3, 0.3),
    _dot(0.42500000000000004, 1 / 3, 0.3),
    _dot(0.42500000000000004, 0.4027777777777778, 0.3),
    ("smooth", *_dot(0.42500000000000004, 0.4027777777777778, 0.3)[1:]),
    ("smooth", None, None),
    ("smooth", *_dot(1 / 3, 0.6666666666666667, 1 / 3)[1:]),
]


def test_a_wall_of_one_dot_sends_exactly_what_it_always_sent() -> None:
    out = _page(
        r"""
  await smallWall(4, 2, 600);
  await steps();
  out.tool = said().tool;
  const at = (x, y) => [x, y];
  await tap(at(150, 75));
  await drag(at(150, 75), at(120, 60));
  // The Reach: a third of 600 mm is 200 mm, 100 px at 0.5 px a mm.
  await drag(at(220, 60), at(240, 60));
  const typedIn = [["#tessPointAcross", 250], ["#tessPointUp", 120], ["#tessRing", 180]];
  for (const [box, number] of typedIn) {
    type(box, number);
    await settle(1000);
  }
  const dot = places()[0];
  await tap(at(dot.x * 300, (1 - dot.y) * 150));
  await key("ArrowRight");
  await key("ArrowUp", { shiftKey: true });
  click('input[name="tessTileSizes"][value="smooth"]');
  await settle(1000);
  await key("Delete");
  await tap(at(100, 50));
  out.sent = jobs().map((job) => [job.tile_sizes, job.grow_point ?? null, job.grow_fields ?? null]);
"""
    )
    assert out["tool"] == "tiles"
    sent = out["sent"]
    assert len(sent) == len(_ONE_DOT_SENT)
    for seen, then in zip(sent, _ONE_DOT_SENT, strict=True):
        assert seen == [then[0], then[1], then[2]]
