"""One-line tiles, their wire-off brackets, and tiles that print on any edge.

Requested 2026-12-07.  A one-line tile is one open line of clay on every
layer, laid back and forth as a single unbroken line; its brackets turn the
line back at both ends to a plane behind the tile, to be wired off once the
clay is firm.  Any tile may print standing on its left, bottom, right or top
edge, and a Weave or an Image is still one pattern over the whole wall.

Every relief here is made in the test, and every wall is a handful of tiles.
"""

from __future__ import annotations

import copy
import itertools
import json
import math
import re
import threading
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import trimesh
from fastapi.testclient import TestClient
from test_tessellations_api import EXPORT, MESH_MODE_ASKS, PLAN, RAW, TILE, follow, loaded
from test_tessellations_patterns import ONE_TILE
from test_tessellations_patterns import weave as asked_weave
from test_wall_pattern import COIL, LAYER, moved, placed_once, sliced_tile, tile_file, wall, weave

from clayline import relief_tiles
from clayline.form_stack import _ring_path
from clayline.wall_pattern import WallTileFrame, face_room, frame_note, read_frame
from clayline.wave import evaluate_curve, extrusion_preset, modulate_ring, preset_pattern
from clayline.weave_models import CurvePoint, ExtraWeave
from clayline.webui.app import WALL_TILE_NO_ROOM, create_app


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


@pytest.fixture(autouse=True)
def every_save_is_over() -> Iterator[None]:
    """No test leaves tiles still being written behind it."""

    yield
    for thread in threading.enumerate():
        if thread.name == "clayline-tessellations-save":
            thread.join(30.0)
            assert not thread.is_alive()


def on_the_wall(ring: Any) -> tuple[np.ndarray, np.ndarray]:
    """Where on the wall each sample of a seated ring sits: across it and up it."""

    face = ring.wall
    across = (
        np.full(len(ring.points), face.across_mm)
        if face.across_each_mm is None
        else np.asarray(face.across_each_mm)
    )
    return across, np.asarray(face.along_mm)


# ------------------------------------------------------------ a one-line tile


@pytest.mark.parametrize("brackets", [False, True])
def test_a_one_line_tile_is_an_open_sheet_at_the_middle_of_its_coil(brackets: bool) -> None:
    plan = wall(columns=2, rows=1, design="line", brackets=brackets)
    assert plan.ok and plan.one_line
    tile = relief_tiles.build_tile(plan, 0, 1)

    # No back, no ends and no top or bottom: a sheet open all round.
    mesh = trimesh.Trimesh(tile.vertices, tile.faces, process=False)
    assert not mesh.is_watertight
    edges = np.sort(mesh.edges, axis=1)
    _, uses = np.unique(edges, axis=0, return_counts=True)
    assert (uses == 1).any() and uses.max() == 2
    # The middle of the coil, half a coil out from the wall on a blank tile,
    # and as deep as one coil.
    face = tile.vertices[:, 1] > tile.vertices[:, 1].min() + 1e-6 if brackets else slice(None)
    assert np.allclose(tile.vertices[face, 1], plan.floor)
    assert plan.floor == pytest.approx(COIL / 2.0)
    assert tile.facts["size_printed"] == pytest.approx([plan.tile_h, COIL, plan.tile_w])

    # Its file says it is a one-line tile, and where it sits on its wall.
    frame = read_frame(tile_file(plan, 0, 1), "blank-r01c02.obj")
    assert frame is not None and frame.one_line
    assert frame.kind == ("uline" if brackets else "line") and frame.edge == "left"
    assert frame.left == pytest.approx(plan.tile_left(1), abs=1e-3)
    assert frame.floor == pytest.approx(plan.floor, abs=1e-3)
    assert tile.note.startswith("clayline-wall-tile/2 l ") and len(tile.note) <= 80

    # Mesh Mode slices it into one open line on every layer.
    sliced = sliced_tile(plan, 0, 1)
    assert len(sliced.layers) == round(plan.tile_w / LAYER)
    for layer in sliced.layers:
        (ring,) = layer.rings
        assert not ring.closed and ring.wall is not None and ring.wall.one_line
    # A pattern can press its line in as far as it likes: there is no back.
    assert face_room(sliced) == math.inf


def test_with_brackets_each_layer_is_a_u_whose_legs_end_on_one_plane_and_carry_no_pattern() -> None:
    plan = wall(columns=2, rows=1, design="line")
    assert plan.job.brackets and plan.bracket_printed == pytest.approx(30.0)
    sliced = sliced_tile(plan, 0, 1)
    pattern = extrusion_preset("ridge-boost", base=weave(amplitude=2.0, twist=0.3))

    backs = []
    most = 0.0
    for layer in sliced.layers:
        (ring,) = layer.rings
        assert not ring.closed
        x, y = ring.points[:, 0], ring.points[:, 1]
        legs = (np.abs(x - x.min()) <= 1e-6) | (np.abs(x - x.max()) <= 1e-6)
        # The line starts up one leg, runs along the face and comes down the other.
        first = int(np.argmin(legs))
        last = len(legs) - int(np.argmin(legs[::-1]))
        assert first >= 2 and len(legs) - last >= 2
        assert not legs[first:last].any()
        # Both legs end on one plane behind the tile, the line's nearest point
        # to the wall, a bracket's length behind the face.
        assert y[0] == pytest.approx(y[-1], abs=1e-6) and y[0] == pytest.approx(y.min(), abs=1e-6)
        assert y[first:last].min() - y[0] == pytest.approx(plan.bracket_printed, abs=1e-6)
        backs.append(y[0])

        # The pattern lays no clay on a leg and moves none of it off its line:
        # each leg slides along itself as the end of the face moves, and its
        # back edge stays where it was.
        after = modulate_ring(ring, pattern, layer_coordinate=float(layer.index))
        shift = after.points - ring.points
        assert np.array_equal(ring.wall.weight[legs], np.zeros(int(legs.sum())))
        assert np.array_equal(after.extrusion_multiplier[legs], np.ones(int(legs.sum())))
        assert np.array_equal(shift[:, 0], np.zeros(len(shift)))
        assert np.abs(shift[[0, -1]]).max() == 0.0
        for leg, corner in ((slice(0, first), first - 1), (slice(last, None), last)):
            share = (y[leg] - y[0]) / (y[corner] - y[0])
            assert np.allclose(shift[leg, 1], share * shift[corner, 1], atol=1e-9)
        most = max(most, float(np.abs(shift[first:last, 1]).max()))
    # One plane for every layer, and the face carries the whole pattern.
    assert np.ptp(backs) <= 1e-6
    assert most > 1.9

    # The saved file holds the brackets; the tile as it hangs does not.
    tile = relief_tiles.build_tile(plan, 0, 1)
    assert np.ptp(tile.vertices[:, 1]) == pytest.approx(plan.bracket_printed)
    assert tile.facts["size_printed"][1] == pytest.approx(COIL)


def test_a_bracket_leg_is_laid_with_plain_clay_under_every_weave_and_image() -> None:
    # Requested 2026-12-07: the brackets are plain, in their clay as in their
    # shape.  Weave 1 and a second weave with clay tracks of their own, and an
    # Image that swells the clay, all lay it on the face and none on a leg.
    plan = wall(columns=2, rows=1, design="line")
    sliced = sliced_tile(plan, 0, 1)
    swell = (CurvePoint(0.0, 1.3), CurvePoint(0.5, 1.3))
    pattern = replace(
        extrusion_preset("ridge-boost", base=weave(amplitude=2.0, twist=0.3)),
        extra_weaves=(ExtraWeave(amplitude=1.0, wavelength=12.0, twist=0.1, extrusion=swell),),
        images=placed_once(plan, amplitude=1.5, extrusion=swell).images,
    )
    flat = preset_pattern("flat")
    legs_seen = 0
    most_on_face = 0.0
    for layer in sliced.layers:
        (ring,) = layer.rings
        laid = modulate_ring(ring, pattern, layer_coordinate=float(layer.index))
        plain = modulate_ring(ring, flat, layer_coordinate=float(layer.index))
        for reverse in (False, True):
            path = _ring_path(ring, laid, pattern, 0, reverse_open=reverse)
            bare = _ring_path(ring, plain, flat, 0, reverse_open=reverse)
            order = np.arange(len(ring.points))[::-1] if reverse else np.arange(len(ring.points))
            weight = ring.wall.weight[order]
            flows = np.array([point.flow for point in path.points])
            # Each point's clay is the stretch that arrives at it: a stretch
            # with both ends on a leg is a leg's, and is laid exactly plain.
            on_leg = weight == 0.0
            on_leg[1:] &= weight[:-1] == 0.0
            on_face = weight == 1.0
            on_face[1:] &= weight[:-1] == 1.0
            assert on_leg.sum() >= 4 and on_face.any()
            plain_flows = np.array([point.flow for point in bare.points])
            assert np.array_equal(flows[on_leg], plain_flows[on_leg])
            assert np.array_equal(flows[on_leg], np.ones(int(on_leg.sum())))
            legs_seen += int(on_leg.sum())
            most_on_face = max(most_on_face, float(flows[on_face].max()))
    assert legs_seen > 0
    # And the face carries the swell.
    assert most_on_face > 1.5


@pytest.mark.parametrize("edge", ["left", "bottom", "right", "top"])
def test_the_brackets_stand_on_the_bed_whichever_edge_the_tile_stands_on(edge: str) -> None:
    # The brackets only hold the tile up while it prints, so they belong to
    # the bed, not to the wall: on every edge each layer's line starts and
    # ends on a leg that runs straight back across the bed, and every layer's
    # legs end on the same plane, so both brackets are upright walls standing
    # on the bed (requested 2026-12-07).
    plan = wall(columns=2, rows=1, design="line", stand_on=edge)
    assert plan.bracket_printed == pytest.approx(30.0)
    sliced = sliced_tile(plan, 0, 1)
    assert len(sliced.layers) > 2
    backs = []
    for layer in sliced.layers:
        (ring,) = layer.rings
        x, y = ring.points[:, 0], ring.points[:, 1]
        legs = (np.abs(x - x.min()) <= 1e-6) | (np.abs(x - x.max()) <= 1e-6)
        assert legs[0] and legs[1] and legs[-1] and legs[-2]
        assert y[0] == pytest.approx(y[-1], abs=1e-6) and y[0] == pytest.approx(y.min(), abs=1e-6)
        backs.append(y[0])
    assert np.ptp(backs) <= 1e-6


def test_a_pattern_that_presses_the_line_in_is_never_refused_by_mesh_mode(
    client: TestClient,
) -> None:
    def laid_on(design: str) -> Any:
        """Mesh Mode asked to lay a deep Weave on a tile drawn with none, typed
        as shallow as a flat tile may be.  A one-line tile has no depth to type."""

        job = {**ONE_TILE["job"], "design": design, "body_depth_mm": 10}
        tile = client.post(TILE, json={**ONE_TILE, "job": job, "row": 0, "column": 0})
        assert tile.status_code == 200, tile.text
        mesh = client.post(
            "/api/weave/mesh",
            params={"filename": "wall-r01c01.obj", "profile": "potterbot-xl", "up": "z"},
            content=tile.content,
            headers=RAW,
        )
        assert mesh.status_code == 200, mesh.text
        asked = copy.deepcopy(MESH_MODE_ASKS)
        asked["path"]["pattern"] = asked_weave(6.0)
        sliced = client.post(
            "/api/weave/slice", json={**asked["slice"], "mesh_id": mesh.json()["mesh_id"]}
        )
        assert sliced.status_code == 200, sliced.text
        return client.post(
            "/api/weave/modulate", json={**asked["path"], "slice_id": sliced.json()["slice_id"]}
        )

    # That flat tile has no room for its face to go in.
    flat = laid_on("flat")
    assert flat.status_code == 422 and flat.json()["detail"] == WALL_TILE_NO_ROOM
    # A one-line tile has no back for its line to press into.
    line = laid_on("line")
    assert line.status_code == 200, line.text


# ---------------------------------------------------------- its print file


def stroke(print_file: Path) -> list[dict[str, Any]]:
    """Every move of a print file's body, with what its note says about it."""

    moves = []
    inside = False
    for line in print_file.read_text(encoding="utf-8").splitlines():
        if line.startswith("; CLAYLINE_BODY_BEGIN"):
            inside = True
            continue
        if line.startswith("; CLAYLINE_BODY_END"):
            break
        if not inside or not line.startswith(("G0 ", "G1 ")):
            continue
        command, _, said = line.partition(";")
        words = {word[0]: float(word[1:]) for word in command.split()[1:]}
        moves.append(
            {
                "code": command.split()[0],
                **words,
                "layer": int(re.search(r"layer=(\d+)", said).group(1)),
                "note": said.partition("note=")[2].strip(),
            }
        )
    return moves


@pytest.mark.parametrize(
    ("edge", "brackets"),
    [
        pytest.param("left", True, id="left-edge-with-brackets"),
        pytest.param("bottom", False, id="bottom-edge"),
    ],
)
def test_a_one_line_tiles_print_file_lays_every_layer_as_one_line_back_and_forth(
    client: TestClient, tmp_path: Path, edge: str, brackets: bool
) -> None:
    relief = loaded(client)
    job = {
        "wall_width_mm": 60,
        "columns": 1,
        "rows": 1,
        "design": "line",
        "stand_on": edge,
        "brackets": brackets,
    }
    pattern = asked_weave(3.0, twist=0.2)
    # Mesh Mode as a potter might have left it: Bottom and Vase mode on.  A
    # one-line tile turns both off for itself rather than stopping the save.
    asked = copy.deepcopy(MESH_MODE_ASKS)
    asked["path"]["pattern"] = {
        **pattern,
        "settings": {**pattern["settings"], "bottom_layers": 3, "z_blend": True},
    }
    started = client.post(
        EXPORT,
        json={
            "relief_id": relief["relief_id"],
            "job": job,
            "pattern": pattern,
            "folder": str(tmp_path),
            "print_files": asked,
        },
    )
    assert started.status_code == 200, started.text
    status = follow(client, started.json()["export_id"])
    assert status["state"] == "finished", status
    made = {key: status["print_files"][key] for key in ("made", "without", "warned")}
    assert made == {"made": 1, "without": [], "warned": []}
    # Since 2026-12-07 a save also adds up the clay its print files name.
    assert status["print_files"]["clay"]["tiles"] == 1
    print_file = Path(started.json()["folder"]) / "bump-r01c01.gcode"
    text = print_file.read_text(encoding="utf-8")
    assert "; parameter.bottom_layers=0\n" in text and "; parameter.z_blend=false\n" in text

    moves = stroke(print_file)
    # One stroke: the only move without clay is the one to its start.
    assert text.count("; CLAYLINE_STROKE_BEGIN") == 1
    assert [move["code"] for move in moves].count("G0") == 1 and moves[0]["code"] == "G0"
    laying = moves[1:]
    # The clay never stops and is never drawn back, and the nozzle never lifts.
    assert all("E" in move for move in laying)
    assert np.all(np.diff([move["E"] for move in laying]) >= 0.0)
    assert np.all(np.diff([move["Z"] for move in laying]) >= 0.0)

    by_layer: dict[int, list[dict[str, Any]]] = {}
    for move in laying:
        by_layer.setdefault(move["layer"], []).append(move)
    layers = sorted(by_layer)
    assert layers == list(range(len(layers))) and len(layers) > 20
    runs = []
    for index in layers[1:]:
        here, below = by_layer[index], by_layer[index - 1]
        # Each layer is one level, a layer above the last, and nothing but the
        # wall itself: no prime, no restart, no lead-in.
        assert all(move["Z"] == pytest.approx(below[-1]["Z"] + 1.5) for move in here)
        assert {move["note"] for move in here} == {"weave wall"}
        # It starts where the layer below ended, off it only by as far as the
        # Weave moves the end of the line from one layer to the next.  A
        # bracket's back edge never moves, so there it is straight above.
        step = math.dist((here[0]["X"], here[0]["Y"]), (below[-1]["X"], below[-1]["Y"]))
        assert step == 0.0 if brackets else step <= COIL
        runs.append(np.array((here[-1]["X"] - here[0]["X"], here[-1]["Y"] - here[0]["Y"])))
    # And it runs back the way the layer below came.
    turns = [float(np.dot(one, two)) for one, two in itertools.pairwise(runs)]
    assert all(turn < 0.0 for turn in turns)


@pytest.mark.parametrize("brackets", [False, True])
def test_a_line_broken_between_layers_is_counted_in_one_warning(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, brackets: bool
) -> None:
    """Requested 2026-12-07: say so when a one-line tile is not one line.

    A deep, twisted Weave moves the end of the line on the tile's left edge
    farther from one layer to the next than a coil, so there the layer starts
    where it is rather than carrying on.  The print file says on how many
    layers, once, and the plan warns before the save.  Brackets hold the
    line's ends still, so with them there is nothing to say.
    """

    from clayline.webui import app as webapp

    finals: list[list[dict[str, Any]]] = []
    finalize = webapp._finalize_weave_payload

    def kept(*args: Any, **kwargs: Any) -> Any:
        result, final = finalize(*args, **kwargs)
        finals.append(list(final["warnings"]))
        return result, final

    monkeypatch.setattr(webapp, "_finalize_weave_payload", kept)
    relief = loaded(client)
    job = {
        "wall_width_mm": 60,
        "columns": 1,
        "rows": 1,
        "design": "line",
        "stand_on": "left",
        "brackets": brackets,
    }
    pattern = asked_weave(6.0, twist=0.45)
    plan = client.post(
        PLAN, json={"relief_id": relief["relief_id"], "job": job, "pattern": pattern}
    ).json()
    assert plan["ok"] is True, plan["problems"]
    assert len(plan["warning_kinds"]) == len(plan["warnings"])
    said = dict(zip(plan["warning_kinds"], plan["warnings"], strict=True))

    asked = copy.deepcopy(MESH_MODE_ASKS)
    asked["path"]["pattern"] = copy.deepcopy(pattern)
    started = client.post(
        EXPORT,
        json={
            "relief_id": relief["relief_id"],
            "job": job,
            "pattern": pattern,
            "folder": str(tmp_path),
            "print_files": asked,
        },
    )
    assert started.status_code == 200, started.text
    status = follow(client, started.json()["export_id"])
    assert status["state"] == "finished", status
    assert len(finals) == 1
    broken = [
        warning["message"] for warning in finals[0] if warning["code"] == "interior_thread_broken"
    ]
    if brackets:
        assert "breaks" not in said
        assert broken == []
        return
    assert said["breaks"] == (
        "In places the line's end moves too far from one layer to the next to carry on, so "
        "the tile prints as separate lines there. Turn Brackets to wire off on, or choose a "
        "gentler Weave or Image, to keep it one line."
    )
    assert status["print_files"]["warned"] == ["r01c01"]
    # One warning for all of them, followed by where it starts.
    assert len(broken) == 1 and broken[0].startswith(
        "On 31 layers the line's end moves too far to carry on, so the tile prints as "
        "separate lines there. In Tessellations, turn Brackets to wire off on, or choose "
        "a gentler Weave or Image, to keep it one line."
    )


# ------------------------------------------------------- the note in the file


def test_a_note_written_before_tiles_stood_on_other_edges_still_reads() -> None:
    old = b"# Clayline wall tile r01c02 of wall\n# clayline-wall-tile/1 118.5 0 240 160 7.5 5\n"
    frame = read_frame(old, "wall-r01c02.obj")
    assert frame == WallTileFrame(
        left=118.5, bottom=0.0, wall_w=240.0, wall_h=160.0, floor=7.5, coil=5.0
    )
    assert frame.edge == "left" and frame.kind == "loop" and not frame.one_line
    # And a tile on its left edge with a back is still written the old way.
    assert frame_note(frame) == "clayline-wall-tile/1 118.5 0 240 160 7.5 5"
    assert frame_note(replace(frame, edge="top")).startswith("clayline-wall-tile/2 t loop ")


@pytest.mark.parametrize("edge", ["left", "bottom", "right", "top"])
@pytest.mark.parametrize("kind", ["loop", "line", "uline"])
def test_the_new_note_says_the_edge_and_the_kind_in_80_characters(edge: str, kind: str) -> None:
    for frame in (
        WallTileFrame(118.5, 40.25, 240.0, 160.0, 2.5 if kind != "loop" else 7.5, 5.0, edge, kind),
        # The largest wall a note may describe, with every number at its longest.
        WallTileFrame(
            99_999.123, 99_999.456, 99_999.789, 99_999.987, 99_999.654, 99.321, edge, kind
        ),
    ):
        note = frame_note(frame)
        assert len(note) <= 80
        for name in ("obj", "stl"):
            body = (f"# {note}\n" if name == "obj" else note.ljust(84)).encode("ascii")
            back = read_frame(body, f"tile.{name}")
            assert back is not None and (back.edge, back.kind) == (edge, kind)
            assert back.left == pytest.approx(frame.left, abs=0.5)
            assert back.wall_w == pytest.approx(frame.wall_w, abs=0.5)


# ------------------------------------------------------- a tile on any edge


def tall_wall(stand_on: str, rows: int) -> relief_tiles.WallPlan:
    """A blank wall 300 mm wide and 750 mm tall, one tile across."""

    return relief_tiles.plan_wall(
        relief_tiles.blank_relief(750.0 / 300.0),
        relief_tiles.TileJob(
            wall_width_mm=300.0, columns=1, rows=rows, design="flat", stand_on=stand_on
        ),
    )


@pytest.mark.parametrize("edge", ["bottom", "top"])
def test_a_tile_on_its_bottom_or_top_edge_prints_as_tall_as_the_tile(edge: str) -> None:
    # On its left edge the tile is as tall as it is wide, and lies along the
    # bed as long as it is tall: the printer's height is never in the way.
    left = tall_wall("left", rows=1)
    assert not any("prints standing" in problem for problem in left.problems)
    assert any("mm long on the bed" in problem for problem in left.problems)

    # On its bottom or top edge it stands 750 mm tall on a printer 710 mm tall.
    standing = tall_wall(edge, rows=1)
    assert standing.problems == (
        "A tile prints standing 750 mm tall, more than this printer's 710 mm. Use more rows.",
    )
    halved = tall_wall(edge, rows=2)
    assert halved.ok, halved.problems
    facts = relief_tiles.wall_facts(halved)
    assert facts["stand_on"] == edge
    assert facts["layers"] == round(halved.tile_h / 1.5)
    assert halved.print_size == (halved.tile_w, halved.tile_h)
    assert tall_wall("left", rows=2).print_size == (halved.tile_h, halved.tile_w)


@pytest.mark.parametrize("edge", ["bottom", "right", "top"])
def test_a_weave_is_one_pattern_over_the_wall_whichever_edge_the_tiles_stand_on(
    edge: str,
) -> None:
    pattern = weave(amplitude=2.0, wavelength=23.0, twist=0.13)
    # How each edge turns the tile: which way a layer runs across the wall and
    # which way the layers climb it.  Every one is a turn, never a mirror.
    along_layer = {"left": (0, 1), "bottom": (-1, 0), "right": (0, -1), "top": (1, 0)}
    up_print = {"left": (1, 0), "bottom": (0, 1), "right": (-1, 0), "top": (0, -1)}

    # Where the first layer starts up the print, for every tile on either wall:
    # one place, so the two walls count their layers alike.
    every_start = set()
    for stand_on in ("left", edge):
        plan = wall(columns=2, rows=1, stand_on=stand_on)
        assert plan.ok, plan.problems
        for column in (0, 1):
            sliced = sliced_tile(plan, 0, column)
            starts = {round(layer.rings[0].z - layer.index * LAYER, 6) for layer in sliced.layers}
            assert len(starts) == 1
            (start,) = starts
            every_start.add(start)
            low, high = plan.tile_left(column), plan.tile_left(column) + plan.tile_w
            for layer in sliced.layers[::4]:
                (ring,) = layer.rings
                across, up = on_the_wall(ring)
                # Every sample sits on its own tile, as the tile stands on its edge.
                assert across.min() >= low - 1e-6 and across.max() <= high + 1e-6
                assert up.min() >= -1e-6 and up.max() <= plan.tile_h + 1e-6
                printed_x = ring.points[:, 0]
                (au, av), (zu, zv) = along_layer[stand_on], up_print[stand_on]
                assert np.ptp(across - au * printed_x - zu * ring.z) <= 1e-6
                assert np.ptp(up - av * printed_x - zv * ring.z) <= 1e-6
                # One wave, read so far up the wall and so many layers across
                # it, each layer at its coil's middle, half a layer below
                # where it is laid (found 2026-12-10).
                face = ring.wall.weight == 1.0
                phase = up / 23.0 + (across - (start - LAYER / 2.0)) / LAYER * 0.13
                wanted = 2.0 * np.asarray(evaluate_curve(pattern.wave, phase))
                got = moved(ring, pattern, layer_coordinate=float(layer.index))[:, 1]
                assert face.any()
                assert np.allclose(got[face], wanted[face], atol=1e-9)
    assert len(every_start) == 1


def quarters(surface: np.ndarray) -> np.ndarray:
    """The mean of the middle of each quarter of a picture of the wall, its
    bottom row first: bottom left, bottom right, top left, top right."""

    rows, columns = surface.shape
    low, high = slice(rows // 8, 3 * rows // 8), slice(5 * rows // 8, 7 * rows // 8)
    left, right = slice(columns // 8, 3 * columns // 8), slice(5 * columns // 8, 7 * columns // 8)
    return np.array([surface[band, side].mean() for band in (low, high) for side in (left, right)])


@pytest.mark.parametrize("edge", ["bottom", "right", "top"])
def test_an_image_hangs_upright_and_the_right_way_round_whichever_edge_the_tiles_stand_on(
    edge: str,
) -> None:
    plan = wall(columns=2, rows=2, stand_on=edge)
    pattern = placed_once(plan, amplitude=2.0)

    def push(row: int, column: int) -> float:
        middle_u = plan.tile_left(column) + plan.tile_w / 2.0
        middle_v = plan.tile_bottom(row) + plan.tile_h / 2.0
        shifts = []
        for layer in sliced_tile(plan, row, column).layers:
            (ring,) = layer.rings
            across, up = on_the_wall(ring)
            near = (np.abs(across - middle_u) < 10.0) & (np.abs(up - middle_v) < 10.0)
            near &= ring.wall.weight == 1.0
            shifts.extend(moved(ring, pattern)[near, 1])
        assert shifts
        return float(np.mean(shifts))

    # White stands out at the top left of the wall, black sinks at the bottom
    # right, and the other two quarters stay where they were.
    assert push(1, 0) == pytest.approx(2.0, abs=0.05)
    assert push(0, 1) == pytest.approx(-2.0, abs=0.05)
    assert push(1, 1) == pytest.approx(0.0, abs=0.05)
    assert push(0, 0) == pytest.approx(0.0, abs=0.05)

    # The picture of the wall shows the same, turned back to hang as the wall does.
    change = quarters(
        relief_tiles.wall_look(plan, pattern=pattern)["surface"]
        - relief_tiles.wall_look(plan)["surface"]
    )
    assert change == pytest.approx([0.0, -2.0, 2.0, 0.0], abs=0.1)


def tilted_wall(stand_on: str) -> relief_tiles.WallPlan:
    """A wall 240 mm wide and 160 mm tall whose relief climbs gently across it
    and steeply up it, so that no quarter of it is like another."""

    rows, columns = np.mgrid[0:41, 0:61]
    relief = relief_tiles.Relief(
        heights=columns / 60.0 + 3.0 * rows / 40.0,
        aspect=160.0 / 240.0,
        depth_per_width=0.05,
        source="test",
        name="tilt",
    )
    return relief_tiles.plan_wall(
        relief,
        relief_tiles.TileJob(
            wall_width_mm=240.0,
            columns=2,
            rows=2,
            coil_mm=COIL,
            layer_mm=LAYER,
            design="flat",
            joint_mm=3.0,
            stand_on=stand_on,
        ),
    )


def hung(plan: relief_tiles.WallPlan, row: int, column: int, along: Any, rise: Any) -> Any:
    """Where a point of a tile, so far along a layer and so far up the print,
    hangs on the wall: across it and up it."""

    left, bottom, width, height = (
        plan.tile_left(column),
        plan.tile_bottom(row),
        plan.tile_w,
        plan.tile_h,
    )
    return {
        "left": (left + rise, bottom + along),
        "bottom": (left + width - along, bottom + rise),
        "right": (left + width - rise, bottom + height - along),
        "top": (left + along, bottom + height - rise),
    }[plan.job.stand_on]


def face_slopes(plan: relief_tiles.WallPlan) -> tuple[np.ndarray, float]:
    """How the middle of every tile's face climbs across the wall and up it, as
    one flat plane through all of them, and how far any of it is off that plane."""

    length, rise = plan.print_size
    places = []
    for row in range(2):
        for column in range(2):
            x, y, z = relief_tiles.build_tile(plan, row, column).vertices.T
            # The face, a coil clear of the tile's edges.
            inside = (y > COIL / 2.0 + 1e-6) & (x > COIL) & (x < length - COIL)
            inside &= (z > COIL) & (z < rise - COIL)
            across, up = hung(plan, row, column, x[inside], z[inside])
            places.append(np.column_stack((np.ones(int(inside.sum())), across, up, y[inside])))
    points = np.vstack(places)
    plane, *_ = np.linalg.lstsq(points[:, :3], points[:, 3], rcond=None)
    return plane, float(np.abs(points[:, :3] @ plane - points[:, 3]).max())


@pytest.mark.parametrize("edge", ["bottom", "right", "top"])
def test_a_tile_on_any_edge_is_the_same_piece_of_the_relief_turned(edge: str) -> None:
    left, left_off = face_slopes(tilted_wall("left"))
    turned, turned_off = face_slopes(tilted_wall(edge))
    assert left_off < 1e-6 and turned_off < 1e-6
    # The relief climbs the same way across the wall and up it, whichever edge
    # the tiles print on: a tile turned the wrong way, or seen in a mirror,
    # would climb the other way or the steep way across.
    assert left[1] > 0.04 and left[2] > 0.2
    assert turned[1:] == pytest.approx(left[1:], abs=1e-6)
    # The middle of a coil sits a hair deeper in a face that slopes along its
    # layer, so a tile whose layers run the other way stands a hair off.
    assert turned[0] == pytest.approx(left[0], abs=0.1)

    # And the picture of the wall is the same wall.
    assert quarters(relief_tiles.wall_look(tilted_wall(edge))["surface"]) == pytest.approx(
        quarters(relief_tiles.wall_look(tilted_wall("left"))["surface"]), abs=0.1
    )


@pytest.mark.parametrize("design", ["cleat", "ledge"])
@pytest.mark.parametrize("edge", ["bottom", "top"])
def test_a_hanger_tile_on_its_bottom_or_top_edge_is_a_problem(design: str, edge: str) -> None:
    plan = wall(columns=1, rows=1, design=design, stand_on=edge)
    refused = (
        f"A {design} tile prints standing on its left or right edge, so its groove runs "
        "along the layers. Stand it on its left or right edge, or choose the flat tile.",
    )
    assert plan.problems == refused
    # The edge is checked first (requested 2026-12-07): a depth too shallow for
    # the hanger, which on its left edge makes the tiles flat with a warning,
    # changes nothing about a tile refused for its edge.
    shallow = {"columns": 1, "rows": 1, "design": design, "body_depth_mm": 15.0}
    on_left = wall(**shallow)
    assert on_left.ok and on_left.job.design == "flat" and len(on_left.warnings) == 1
    turned = wall(**shallow, stand_on=edge)
    assert turned.problems == refused and turned.warnings == ()
    assert turned.job.design == design and turned.design_asked == design
    # On its right edge it is made, the hanger still at the top of the tile.
    right = wall(columns=1, rows=1, design=design, stand_on="right")
    left = wall(columns=1, rows=1, design=design)
    assert right.ok and left.ok
    ours, theirs = (relief_tiles.build_tile(each, 0, 0).vertices for each in (right, left))
    level = ours[:, 2] == 0.0
    turned = np.column_stack((left.tile_h - ours[level, 0], ours[level, 1]))
    assert {tuple(point) for point in np.round(turned, 6)} == {
        tuple(point) for point in np.round(theirs[theirs[:, 2] == 0.0, :2], 6)
    }


# --------------------------------------------------------------- the routes


def test_a_plan_says_which_edge_the_tiles_stand_on_and_their_brackets(
    client: TestClient,
) -> None:
    relief = loaded(client)

    def facts(**job: Any) -> dict[str, Any]:
        sent = {"wall_width_mm": 135, "columns": 1, "rows": 1, **job}
        answer = client.post(PLAN, json={"relief_id": relief["relief_id"], "job": sent})
        assert answer.status_code == 200, answer.text
        return answer.json()

    line = facts(design="line", stand_on="bottom", bracket_mm=25)
    assert line["ok"] is True and line["problems"] == []
    assert line["facts"]["stand_on"] == "bottom"
    assert line["facts"]["brackets"] == {"on": True, "length_fired": 25.0}
    assert line["facts"]["hanger_needs"] is None
    assert facts(design="line", brackets=False)["facts"]["brackets"] == {
        "on": False,
        "length_fired": 30.0,
    }
    # Brackets belong to the one-line tile alone.
    cleat = facts(design="cleat", brackets=False, bracket_mm=200)
    assert cleat["ok"] is True and cleat["facts"]["brackets"] is None
    assert cleat["facts"]["stand_on"] == "left"
    assert cleat["facts"]["hanger_needs"]["rail_thickness"] == pytest.approx(12.5)
    # A bracket length its box does not take is a problem the page lists.
    long = facts(design="line", bracket_mm=200)
    assert long["ok"] is False
    assert long["problems"] == ["Bracket length must be between 5 and 150 mm."]
    # Without brackets their length is greyed out and means nothing, so what
    # was left in it is never a problem (requested 2026-12-07).
    bare = facts(design="line", brackets=False, bracket_mm=200)
    assert bare["ok"] is True and bare["problems"] == []
    assert bare["facts"]["brackets"] == {"on": False, "length_fired": 30.0}
    # The page puts Tile depth away for a one-line tile but still sends what
    # was typed in it before: that is never a problem for this tile.
    for typed in (-5, 25, 5000):
        hidden = facts(design="line", body_depth_mm=typed)
        assert hidden["ok"] is True and hidden["problems"] == []
        assert hidden["facts"]["tile_depth_fired"] == line["facts"]["tile_depth_fired"]
    # A cleat standing on its bottom edge is a problem too, not a refusal.
    turned = facts(design="cleat", stand_on="top")
    assert turned["ok"] is False and "left or right edge" in turned["problems"][0]


@pytest.mark.parametrize("design", ["line", "flat", "cleat"])
def test_a_plan_warns_the_same_with_its_picture_or_without_it(
    client: TestClient, design: str
) -> None:
    """Requested 2026-12-07: the 3D view's plans ask for no picture, and the
    potter reads the same warnings and the same eased edges there."""

    relief = loaded(client)
    job = {
        "wall_width_mm": 60,
        "columns": 1,
        "rows": 1,
        "design": design,
        "brackets": False,
        "relief_depth_mm": 40,
    }
    pattern = asked_weave(6.0, twist=0.45)

    def planned(picture: bool) -> dict[str, Any]:
        answer = client.post(
            PLAN,
            json={
                "relief_id": relief["relief_id"],
                "job": job,
                "pattern": pattern,
                "picture": picture,
            },
        )
        assert answer.status_code == 200, answer.text
        return answer.json()

    drawn, bare = planned(True), planned(False)
    assert drawn["picture"] and bare["picture"] is None
    assert drawn["eased"]["most_mm"] > 0.5
    assert bare["eased"] == drawn["eased"]
    # Only a one-line tile's line is moved by its pattern past the lean or
    # apart between layers; any other tile's are the tile maker's own.  This
    # Weave steps every tile's face further from one layer to the next than a
    # coil holds, so each wall also counts the tiles that may sag
    # (requested 2026-12-07), with its picture or without it.
    own = ["lean", "breaks"] if design == "line" else []
    made = ["wall"] * (len(drawn["warnings"]) - 1 - len(own))
    assert drawn["warning_kinds"] == [*made, "sag", *own]
    assert [tile["name"] for tile in drawn["sag"]] == ["r01c01"]
    assert bare["sag"] == drawn["sag"]
    assert (bare["warnings"], bare["warning_kinds"]) == (
        drawn["warnings"],
        drawn["warning_kinds"],
    )
    assert bare["facts"] == drawn["facts"]


def test_a_one_line_tiles_lean_is_watched_once_its_pattern_moves_the_line() -> None:
    plan = wall(columns=2, rows=1, design="line")
    gentle = weave(amplitude=0.2, wavelength=40.0)
    steep = weave(amplitude=6.0, wavelength=12.0, twist=0.45)
    assert relief_tiles.lean_overstep(plan, gentle) <= 0.05
    assert relief_tiles.lean_warning(plan, relief_tiles.lean_overstep(plan, gentle)) is None
    over = relief_tiles.lean_overstep(plan, steep)
    assert over > 0.05
    sentence = relief_tiles.lean_warning(plan, over)
    assert sentence is not None and sentence.startswith(
        "These Weaves and Images move each tile's line up to "
    )
    assert "Most a layer may lean" in sentence
    # A tile with a back is eased under its pattern as it always was.
    assert relief_tiles.lean_warning(wall(columns=2, rows=1), over) is None


def test_a_one_line_tile_asks_mesh_mode_for_nothing_that_needs_a_closed_loop() -> None:
    from clayline.webui.tessellations_work import _one_line_request

    asked = copy.deepcopy(MESH_MODE_ASKS)
    asked["slice"].update({"z_blend": True, "supports_enabled": True})
    asked["path"]["support_settings"] = {"enabled": True}
    asked["path"]["pattern"]["settings"].update(
        {"bottom_layers": 4, "interior": "infill", "z_blend": True}
    )
    kept = json.dumps(asked, sort_keys=True)
    sent = _one_line_request(asked)
    assert json.dumps(asked, sort_keys=True) == kept
    assert sent["slice"]["z_blend"] is False and sent["slice"]["supports_enabled"] is False
    assert sent["path"]["support_settings"] == {"enabled": False}
    settings = sent["path"]["pattern"]["settings"]
    assert (settings["bottom_layers"], settings["interior"], settings["z_blend"]) == (
        0,
        "hollow",
        False,
    )


# ------------------------------------------------- the sheet and the picture


def sheet(plan: relief_tiles.WallPlan) -> str:
    look = relief_tiles.wall_look(plan)
    picture = relief_tiles.png_bytes(relief_tiles.shaded(look["surface"], look["cell"]))
    return relief_tiles.tile_sheet_html(plan, look, picture)


def test_the_sheet_tells_how_a_one_line_tile_prints_and_comes_off_its_brackets() -> None:
    text = sheet(wall(columns=2, rows=1, design="line", stand_on="bottom"))
    assert "The tile prints standing on its bottom edge" in text
    assert "so the whole tile is one line with no break" in text
    assert "runs straight back into a bracket that holds the tile up while it prints" in text
    assert "Brackets, fired" in text
    assert "wire both brackets off close to the face" in text
    assert (
        "set Bottom layers to 0 and Interior to Hollow, and turn Supports and Vase mode off. "
        "Switch every Weave and Image off too." in text
    )
    # How to fix it to the wall, as the guide says it.
    assert "Fix it to the wall with adhesive along the back of the line." in text
    # No ribs to choose in one open line, and no bracket where there is none.
    assert "choose Infill, then Lines" not in text
    plain = sheet(wall(columns=2, rows=1, design="line", brackets=False))
    assert "bracket" not in plain.lower()
    # A tile with a back says which edge it stands on too.
    flat = sheet(wall(columns=2, rows=1, stand_on="top"))
    assert "The tile prints standing on its top edge" in flat and "one loop of clay" in flat


def test_brackets_count_in_the_depth_on_the_bed_and_never_show_in_the_picture() -> None:
    deep = {"design": "line", "relief_depth_mm": 300.0}
    # A coil, the relief and the brackets: 5 + 300 + 150 mm on a bed 381 mm deep.
    assert wall(columns=2, rows=1, bracket_mm=150.0, **deep).problems == (
        "A tile is 455 mm deep on the bed. Keep it at least an inch (25.4 mm) shorter than "
        "this printer's 381 mm. "
        "Make the relief shallower or the brackets shorter.",
    )
    assert wall(columns=2, rows=1, brackets=False, **deep).ok
    # The picture is the wall as it hangs, the brackets wired off.
    with_them = relief_tiles.wall_look(wall(columns=2, rows=1, design="line"))
    without = relief_tiles.wall_look(wall(columns=2, rows=1, design="line", brackets=False))
    assert np.array_equal(with_them["surface"], without["surface"])
