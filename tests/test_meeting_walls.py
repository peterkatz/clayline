"""Walls that meet, laid as one line per layer (Pete's wheel, 2026-12-06).

His wheel is a rim, a hub and a flower, each pulled straight up in CAD as its
own wall.  The flower runs along the rim at each petal's tip and touches the
hub at each petal's waist.  Draw lays the same drawing as one unbroken line;
Mesh Mode laid three walls a layer with a hop between each and the stretches
along the rim twice at full clay.  Now each layer is one closed line, a
stretch the line goes back over is laid at half clay and twice the speed, and
each layer climbs straight on from where the layer below closed.

His second wheel is one closed ribbon 0.7 mm thick tracing the whole wheel:
an outline with its inner outline 0.7 mm inside it all the way round, which
printed as two coils on top of each other.  The two outlines become one line
along the middle of the ribbon, laid once.
"""

from __future__ import annotations

import dataclasses
import math
from itertools import pairwise
from pathlib import Path

import numpy as np

import clayline as cl
from clayline.form_stack import build_form_move_stream
from clayline.lead_in import LEAD_IN_ROLE, LeadInRing
from clayline.lint import lint_gcode
from clayline.meeting_walls import join_meeting_walls
from clayline.mesh import load_mesh_form
from clayline.models import MoveKind, deposition_run_key
from clayline.profiles import load_profile
from clayline.slice_form import slice_mesh_form

BEAD = 5.0
LAYER = 2.0
HEIGHT = 8.0
PROFILE = load_profile("potterbot-xl")


def _arc(radius: float, start: float, end: float, count: int) -> np.ndarray:
    angles = np.linspace(start, end, count)
    return np.column_stack([radius * np.cos(angles), radius * np.sin(angles)])


def _circle(radius: float, count: int = 96, centre: tuple[float, float] = (0.0, 0.0)) -> np.ndarray:
    return _arc(radius, 0.0, 2.0 * math.pi, count + 1)[:-1] + np.asarray(centre)


def _petal() -> np.ndarray:
    """A wedge whose outer side runs a coil's width inside the rim and whose tip is on the hub."""

    outer = _arc(58.5, math.radians(-30.0), math.radians(30.0), 61)
    return np.vstack([outer, [[15.0, 0.0]]])


def _write_upright(path: Path, curves: list[tuple[str, np.ndarray]]) -> Path:
    """Each closed curve pulled straight up as its own object: sides only, no caps."""

    lines: list[str] = []
    offset = 0
    for name, points in curves:
        count = len(points)
        lines.append(f"o {name}")
        for z in (0.0, HEIGHT):
            lines.extend(f"v {x:.9f} {y:.9f} {z:.9f}" for x, y in points)
        for index in range(count):
            a = offset + index + 1
            b = offset + (index + 1) % count + 1
            lines.append(f"f {a} {b} {b + count}")
            lines.append(f"f {a} {b + count} {a + count}")
        offset += 2 * count
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _wheel(path: Path) -> Path:
    return _write_upright(
        path, [("rim", _circle(60.0)), ("hub", _circle(15.0)), ("petal", _petal())]
    )


def _flat() -> cl.Pattern:
    pattern = cl.preset_pattern("flat")
    return dataclasses.replace(
        pattern, settings=dataclasses.replace(pattern.settings, bottom_layers=0, z_blend=False)
    )


def _sliced(path: Path):
    form = load_mesh_form(path, scale=1.0)
    return slice_mesh_form(form, layer_height=LAYER, bead_width=BEAD, sample_spacing=1.0)


def _prints(stream) -> list:
    return [move for move in stream.moves if move.kind is MoveKind.PRINT]


def test_the_wheel_is_one_line_from_its_first_layer_to_its_last(tmp_path: Path) -> None:
    sliced = _sliced(_wheel(tmp_path / "wheel.obj"))
    assert all(len(layer.rings) == 3 for layer in sliced.layers)
    stream = build_form_move_stream(sliced, _flat(), PROFILE)
    prints = _prints(stream)
    assert len({deposition_run_key(move) for move in prints}) == 1
    first = stream.moves.index(prints[0])
    assert all(move.kind is MoveKind.PRINT for move in stream.moves[first:])
    # Every wall is laid on every layer: the line passes over each wall's
    # every sample.
    for layer in sliced.layers:
        laid = np.array([(m.x, m.y) for m in prints if m.layer_index == layer.index])
        for ring in layer.rings:
            for x, y in ring.points[:, :2]:
                assert float(np.min(np.hypot(laid[:, 0] - x, laid[:, 1] - y))) < BEAD / 2.0


def test_a_stretch_laid_twice_gets_half_the_clay_at_twice_the_speed(tmp_path: Path) -> None:
    sliced = _sliced(_wheel(tmp_path / "wheel.obj"))
    stream = build_form_move_stream(sliced, _flat(), PROFILE)
    prints = _prints(stream)
    twice = [move for move in prints if ("times_laid", 2) in move.metadata]
    assert twice
    assert not [m for m in prints if any(k == "times_laid" and v != 2 for k, v in m.metadata)]
    for move in twice:
        if move.layer_index == 0:
            assert move.feed_mm_s == PROFILE.first_layer_speed() * 2.0
        else:
            assert move.feed_mm_s == PROFILE.speed_default * 2.0
    once = [m for m in prints if not any(k == "times_laid" for k, _v in m.metadata)]
    for layer_index in (0, 2):
        full = {m.flow_multiplier for m in once if m.layer_index == layer_index}
        half = {m.flow_multiplier for m in twice if m.layer_index == layer_index}
        assert len(full) == 1 and len(half) == 1
        assert math.isclose(half.pop(), full.pop() / 2.0)


def test_the_wheel_lints_clean_and_keeps_its_start_ring(tmp_path: Path) -> None:
    sliced = cl.load_mesh(_wheel(tmp_path / "wheel.obj"), scale=1.0).slice(
        layer_height=LAYER, first_layer_height=LAYER, bead_width=BEAD, sample_spacing=1.0
    )
    result = sliced.modulate(
        _flat(), reproducible=True, profile=PROFILE, lead_in=LeadInRing(laps=2, clearance_mm=15.0)
    )
    gcode = result.emission.gcode
    assert "; shared_line_speed=2" in gcode
    assert "; lead_in=ring" in gcode
    assert "; stats.stroke_count=1" in gcode
    assert lint_gcode(gcode, PROFILE).ok


def test_with_supports_the_walls_print_one_at_a_time(tmp_path: Path) -> None:
    sliced = _sliced(_wheel(tmp_path / "wheel.obj"))
    stream = build_form_move_stream(sliced, _flat(), PROFILE, join_meeting_walls=False)
    assert len({deposition_run_key(move) for move in _prints(stream)}) == 3 * len(sliced.layers)


def test_walls_that_do_not_meet_print_exactly_as_before(tmp_path: Path) -> None:
    path = _write_upright(
        tmp_path / "apart.obj",
        [
            ("rim", _circle(60.0)),
            ("hub", _circle(15.0)),
            ("ring", _circle(35.0)),
            ("beside", _circle(10.0, centre=(100.0, 0.0))),
        ],
    )
    sliced = _sliced(path)
    joined = build_form_move_stream(sliced, _flat(), PROFILE)
    apart = build_form_move_stream(sliced, _flat(), PROFILE, join_meeting_walls=False)
    assert joined.moves == apart.moves


def test_a_piece_whose_outer_wall_meets_nothing_still_starts_on_it(tmp_path: Path) -> None:
    path = _write_upright(
        tmp_path / "inside.obj",
        [
            ("rim", _circle(60.0)),
            ("left", _circle(15.0, centre=(-10.0, 0.0))),
            ("right", _circle(15.0, centre=(10.0, 0.0))),
        ],
    )
    sliced = cl.load_mesh(path, scale=1.0).slice(
        layer_height=LAYER, first_layer_height=LAYER, bead_width=BEAD, sample_spacing=1.0
    )
    result = sliced.modulate(
        _flat(), reproducible=True, profile=PROFILE, lead_in=LeadInRing(laps=2, clearance_mm=15.0)
    )
    gcode = result.emission.gcode
    prints = _prints(result.emission.stream)
    assert any(move.role == LEAD_IN_ROLE for move in prints)
    assert not [w for w in result.warnings if "lead-in ring is left out" in w.message]
    # The two inner walls cross, so each layer lays them as one line.
    labels = {move.stroke_id for move in prints}
    assert any("joined" in label for label in labels)
    assert lint_gcode(gcode, PROFILE).ok


def test_a_wall_thinner_than_a_coil_is_one_line_along_its_middle(tmp_path: Path) -> None:
    path = _write_upright(
        tmp_path / "ribbon.obj", [("outside", _circle(40.4)), ("inside", _circle(39.6))]
    )
    sliced = _sliced(path)
    assert all(len(layer.rings) == 2 for layer in sliced.layers)
    stream = build_form_move_stream(sliced, _flat(), PROFILE)
    prints = _prints(stream)
    assert len({deposition_run_key(move) for move in prints}) == 1
    assert not [m for m in prints if any(k == "times_laid" for k, _v in m.metadata)]
    xs = np.array([m.x for m in prints])
    ys = np.array([m.y for m in prints])
    # The piece is placed on the bed, so measure from its own centre.
    radii = np.hypot(xs - 0.5 * (xs.min() + xs.max()), ys - 0.5 * (ys.min() + ys.max()))
    assert float(np.max(np.abs(radii - 40.0))) < 0.5
    walls = sum(
        float(np.linalg.norm(np.diff(ring.points[:, :2], axis=0), axis=1).sum()) / 2.0
        for layer in sliced.layers
        for ring in layer.rings
    )
    laid = sum(math.dist((a.x, a.y), (b.x, b.y)) for a, b in pairwise(prints) if a.z == b.z)
    assert abs(laid - walls) < 0.02 * walls


def test_a_woven_ribbon_is_one_line_carrying_the_weave(tmp_path: Path) -> None:
    path = _write_upright(
        tmp_path / "ribbon.obj", [("outside", _circle(40.4)), ("inside", _circle(39.6))]
    )
    sliced = cl.load_mesh(path, scale=1.0).slice(
        layer_height=LAYER, first_layer_height=LAYER, bead_width=BEAD, sample_spacing=1.0
    )
    sine = cl.preset_pattern("sine")
    pattern = dataclasses.replace(
        sine,
        settings=dataclasses.replace(
            sine.settings, bottom_layers=0, z_blend=False, amplitude=1.5, wavelength=12.0
        ),
    )
    result = sliced.modulate(pattern, reproducible=True, profile=PROFILE)
    prints = _prints(result.emission.stream)
    assert len({deposition_run_key(move) for move in prints}) == 1
    xs = np.array([m.x for m in prints])
    ys = np.array([m.y for m in prints])
    radii = np.hypot(xs - 0.5 * (xs.min() + xs.max()), ys - 0.5 * (ys.min() + ys.max()))
    # The weave still moves the line in and out, and nothing strays a coil.
    assert float(np.ptp(radii)) > 1.5
    assert float(np.max(np.abs(radii - 40.0))) < BEAD
    assert lint_gcode(result.emission.gcode, PROFILE).ok


def test_two_walls_crossing_become_one_line_laid_once() -> None:
    left = _circle(20.0, count=120)
    right = _circle(20.0, count=120, centre=(25.0, 0.0))
    join = join_meeting_walls([left, right], BEAD)
    assert join is not None
    assert join.alone == ()
    (line,) = join.lines
    assert line.walls == (0, 1)
    assert set(line.times_laid) == {1}
    assert np.array_equal(line.points[0], line.points[-1])
    length = float(np.linalg.norm(np.diff(line.points, axis=0), axis=1).sum())
    walls = sum(
        float(np.linalg.norm(np.diff(np.vstack([w, w[:1]]), axis=0), axis=1).sum())
        for w in (left, right)
    )
    assert abs(length - walls) < 1.0


def test_walls_apart_are_not_joined() -> None:
    assert join_meeting_walls([_circle(20.0), _circle(20.0, centre=(50.0, 0.0))], BEAD) is None
