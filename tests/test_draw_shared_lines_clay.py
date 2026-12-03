"""Half clay at twice the speed on a stretch the line lays twice (Pete, 2026-12-03).

Pete: lines drawn on top of each other become one line, and every stretch the
line goes back over gets half the clay per mm at twice the nozzle speed; the
ram's pace never changes and extrusion never stops.

These tests hand Stack strokes that already carry their per-segment
``times_laid``, so they hold with or without the planner that produces them.
"""

from __future__ import annotations

import hashlib
import re
from itertools import pairwise

import pytest
from golden_support import historical_release_text

from clayline.lint import lint_gcode
from clayline.models import (
    Bounds,
    Job,
    JobSettings,
    MoveKind,
    Page,
    Plan,
    Point,
    Provenance,
    Stroke,
    ThreadProtectionModel,
)
from clayline.profiles import load_profile
from clayline.stack import emit_job

PROFILE = load_profile("potterbot-xl")

# A loop on a stem: the stem's last stretch (x -20 to 0) is walked out and
# walked back, so it is laid twice; the rest is laid once.
STEM = (
    (-40, 0),
    (-20, 0),
    (0, 0),
    (30, 0),
    (30, 30),
    (0, 30),
    (0, 0),
    (-20, 0),
    (-20, -30),
)
STEM_LAID = (1, 2, 1, 1, 1, 1, 2, 1)
# The same idea starting on the repeat, so the repeat sits inside the lead-in.
LEAD = ((-40, 0), (0, 0), (30, 0), (30, 30), (0, 30), (0, 0), (-40, 0))
LEAD_LAID = (2, 1, 1, 1, 1, 2)

# Sha-256 of the G-code of ``_job(STEM, (), ...)`` written by 0.16.0, the code
# before this change (layers=1, no protection); strokes without a count must
# not move.  The version stamp is read back as 0.16.0 before hashing.
PINNED_PLAIN_SHA = "5c5836308a2fa8f3e8e0ee3e2a8c4ded5c49a6d5a531977003502d350d06f7e8"


def _plan(points: tuple[tuple[float, float], ...], laid: tuple[int, ...]) -> Plan:
    provenance = Provenance("shared.svg", "shared", 0)
    stroke = Stroke(
        "s0",
        tuple(Point(*p) for p in points),
        (provenance,),
        False,
        ("edge-0",),
        times_laid=laid,
    )
    return Plan("p", "p", (stroke,), (), (), Bounds(-50, 50, -50, 50), 5.0, 5.0)


def _job(
    points: tuple[tuple[float, float], ...],
    laid: tuple[int, ...],
    *,
    layers: int = 1,
    joint_boost: float = 0.0,
    z_modulation: float = 0.0,
    flow_modulation: float = 0.0,
    alternate: bool = False,
) -> Job:
    settings = JobSettings(
        layers=layers,
        layer_height=2.0,
        first_layer_height=2.0,
        joint_boost=joint_boost,
        z_modulation=z_modulation,
        flow_modulation=flow_modulation,
        alternate=alternate,
        thread_protection_model=(
            ThreadProtectionModel.EXTRA_CLAY_SLOWDOWN_V1 if joint_boost > 0.0 else None
        ),
    )
    return Job("shared", (Page("pg", "pg", 0, _plan(points, laid)),), settings=settings)


def _emit(job: Job):
    return emit_job(job, PROFILE, reproducible=True)


def _prints(emission):
    return [m for m in emission.stream.moves if m.kind is MoveKind.PRINT]


def _laid(move) -> int:
    return dict(move.metadata).get("times_laid", 1)


def _on_stem(move) -> bool:
    # Design (-20..0, 0) lands on the bed with the plan's own offset.
    return abs(move.y - _centre_y()) < 1e-6


def _centre_y() -> float:
    return PROFILE.center.y


def _motions(gcode: str):
    """(feed mm/s, E per mm, line) of every plain printed segment in the body."""

    rows = []
    x = y = e = None
    for line_number, line in enumerate(gcode.splitlines(), 1):
        if not line.startswith("G1"):
            continue
        words = dict(re.findall(r"\s([XYZEF])(-?[\d.]+)", line))
        nx = float(words["X"]) if "X" in words else x
        ny = float(words["Y"]) if "Y" in words else y
        ne = float(words["E"]) if "E" in words else e
        if (
            "kind=print" in line
            and "note=" not in line
            and "E" in words
            and x is not None
            and ne is not None
            and e is not None
        ):
            length = ((nx - x) ** 2 + (ny - y) ** 2) ** 0.5
            if length > 0.5:
                rows.append((float(words["F"]) / 60.0, (ne - e) / length, line_number))
        x, y, e = nx, ny, ne
    return rows


def test_repeat_segments_get_half_clay_at_twice_the_speed() -> None:
    plain = _prints(_emit(_job(STEM, ())))
    shared = _prints(_emit(_job(STEM, STEM_LAID)))
    assert len(plain) == len(shared)
    repeats = [m for m in shared if _laid(m) > 1]
    assert repeats
    for before, after in zip(plain, shared, strict=True):
        if _laid(after) > 1:
            assert after.flow_multiplier == pytest.approx(before.flow_multiplier / 2.0)
            assert after.feed_mm_s == pytest.approx(before.feed_mm_s * 2.0)
        else:
            assert after.flow_multiplier == before.flow_multiplier
            assert after.feed_mm_s == before.feed_mm_s
    assert all(_on_stem(m) for m in repeats)


@pytest.mark.parametrize("boost", [0.0, 0.5])
def test_clay_per_second_is_the_same_along_the_whole_line(boost: float) -> None:
    emission = _emit(_job(STEM, STEM_LAID, joint_boost=boost))
    rows = _motions(emission.gcode)
    assert len(rows) > 5
    rates = [feed * per_mm for feed, per_mm, _ in rows]
    assert max(rates) == pytest.approx(min(rates), rel=2e-3)
    # The thin stretch really is thin: a quarter of the rows run at double pace.
    assert any(feed == pytest.approx(2.0 * min(f for f, _, _ in rows)) for feed, _, _ in rows)


def test_a_repeat_is_neither_lifted_nor_a_crossing() -> None:
    flat = _prints(_emit(_job(STEM, STEM_LAID, joint_boost=0.5)))
    assert {round(m.z, 6) for m in flat} == {2.0}
    assert all(m.comment is None for m in flat)
    assert all("crossing" not in dict(m.metadata)["tp_kind"] for m in flat)

    # With a ripple in the height the line may rise to clear the ordinary lines
    # it meets at the two ends of the stretch, but never over its own first
    # time along: nothing in the middle of the stretch is lifted.
    rippled = _prints(_emit(_job(STEM, STEM_LAID, joint_boost=0.5, z_modulation=0.4)))
    middle = [m for m in rippled if _laid(m) > 1 and -12.0 <= m.x - PROFILE.center.x <= -2.0]
    assert middle
    assert all(m.comment is None for m in middle)


def test_protection_adds_on_top_of_the_half_clay() -> None:
    plain = _prints(_emit(_job(LEAD, (), joint_boost=0.5)))
    shared_emission = _emit(_job(LEAD, LEAD_LAID, joint_boost=0.5))
    shared = _prints(shared_emission)
    inside = [(b, a) for b, a in zip(plain, shared, strict=True) if _laid(a) > 1]
    assert any("lead-in" in dict(a.metadata)["tp_kind"] for _, a in inside)
    for before, after in inside:
        meta, before_meta = dict(after.metadata), dict(before.metadata)
        assert meta["tp_nominal_flow"] == pytest.approx(before_meta["tp_nominal_flow"] / 2.0)
        assert after.flow_multiplier == pytest.approx(before.flow_multiplier / 2.0)
        assert after.feed_mm_s == pytest.approx(before.feed_mm_s * 2.0)
    report = lint_gcode(shared_emission.gcode, PROFILE)
    assert report.ok, report.format()


@pytest.mark.parametrize("boost", [0.0, 0.5])
def test_lint_passes_with_protection_on_and_off(boost: float) -> None:
    emission = _emit(_job(STEM, STEM_LAID, joint_boost=boost))
    report = lint_gcode(emission.gcode, PROFILE)
    assert report.ok, report.format()
    assert "shared_line_speed" in report.header


def test_alternate_layers_keep_each_count_on_its_own_stretch() -> None:
    emission = _emit(_job(STEM, STEM_LAID, layers=3, alternate=True))
    for layer in range(3):
        moves = [m for m in _prints(emission) if m.layer_index == layer]
        repeats = [m for m in moves if _laid(m) > 1]
        assert repeats
        assert all(_on_stem(m) for m in repeats)
        # Only the stretch from -20 to 0 is thin, going out and coming back.
        xs = [m.x - PROFILE.center.x for m in repeats]
        assert all(-20.0 - 1e-6 <= x <= 1e-6 for x in xs)
        thin = [
            m for m in moves if m.flow_multiplier < 0.75 * max(n.flow_multiplier for n in moves)
        ]
        assert all(_laid(m) > 1 for m in thin if m.comment is None)
    assert lint_gcode(emission.gcode, PROFILE).ok


def test_header_names_the_speed_only_when_something_is_laid_twice() -> None:
    with_repeats = _emit(_job(STEM, STEM_LAID)).gcode
    without = _emit(_job(STEM, ())).gcode
    all_ones = _emit(_job(STEM, (1,) * len(STEM_LAID))).gcode
    assert "; shared_line_speed=2\n" in with_repeats
    assert "shared_line_speed" not in without
    assert without == all_ones


def test_lint_rejects_a_repeat_laid_at_full_clay_and_normal_speed() -> None:
    emission = _emit(_job(STEM, STEM_LAID))
    lines = emission.gcode.splitlines()
    rows = _motions(emission.gcode)
    thin = min(rows, key=lambda r: r[1])
    thick = max(rows, key=lambda r: r[1])
    index = thin[2] - 1
    words = dict(re.findall(r"\s([XYZEF])(-?[\d.]+)", lines[index]))
    forged = lines[index].replace(f"F{words['F']}", f"F{thick[0] * 60:g}")
    assert forged != lines[index]
    lines[index] = forged
    report = lint_gcode("\n".join(lines) + "\n", PROFILE)
    assert "shared_line_clay" in {issue.code for issue in report.issues}


def test_lint_rejects_a_repeat_with_the_clay_of_a_whole_bead() -> None:
    emission = _emit(_job(STEM, STEM_LAID))
    lines = emission.gcode.splitlines()
    thin = min(_motions(emission.gcode), key=lambda r: r[1])
    index = thin[2] - 1
    words = dict(re.findall(r"\s([XYZEF])(-?[\d.]+)", lines[index]))
    previous_e = None
    for earlier in reversed(lines[:index]):
        found = re.search(r"\sE(-?[\d.]+)", earlier)
        if found:
            previous_e = float(found.group(1))
            break
    assert previous_e is not None
    doubled = previous_e + 2.0 * (float(words["E"]) - previous_e)
    lines[index] = lines[index].replace(f"E{words['E']}", f"E{doubled:.6f}")
    lines[index] = lines[index].replace(f"F{words['F']}", f"F{float(words['F']) / 2.0:g}")
    report = lint_gcode("\n".join(lines) + "\n", PROFILE)
    assert "shared_line_clay" in {issue.code for issue in report.issues}


def test_jobs_without_a_repeat_keep_their_exact_bytes() -> None:
    plain = _emit(_job(STEM, ())).gcode
    as_released = historical_release_text(plain, frozen_version="0.16.0")
    assert hashlib.sha256(as_released.encode()).hexdigest() == PINNED_PLAIN_SHA
    assert _emit(_job(STEM, (1,) * len(STEM_LAID))).gcode == plain


def test_a_walk_along_the_bed_edge_is_laid_twice_only_where_two_walks_lie_on_it() -> None:
    # A walk along the bed edge once took the count of the line that left the
    # bed, so a walk laid once went down at half clay (found 2026-12-03).
    from clayline.plan import clip_path_to_bounds
    from clayline.stack import _clipped_times_laid

    path = (
        (10, 90), (20, 90), (20, 130), (30, 130), (30, 90),  # off the bed and back, once
        (50, 90), (50, 130), (70, 130), (70, 90),  # off the bed, first time over
        (90, 90), (90, 70), (70, 70), (70, 90),  # a loop on the bed
        (70, 130), (50, 130), (50, 90),  # off the bed, second time over
        (50, 50),
    )  # fmt: skip
    laid = (1, 1, 1, 1, 1, 2, 2, 2, 1, 1, 1, 1, 2, 2, 2, 1)
    points = tuple(Point(float(x), float(y)) for x, y in path)
    clipped, sources, _excursions = clip_path_to_bounds(points, False, Bounds(0, 100, 0, 100))
    counts = _clipped_times_laid(laid, points, clipped, sources)
    assert len(counts) == len(clipped) - 1
    walks = []
    for (a, b), count in zip(pairwise(clipped), counts, strict=True):
        if abs(a.y - 100) < 1e-9 and abs(b.y - 100) < 1e-9 and a.distance_to(b) > 1e-9:
            walks.append((min(a.x, b.x), max(a.x, b.x), count))
        elif a.x in (50.0, 70.0) and b.x == a.x and min(a.y, b.y) >= 90.0 - 1e-9:
            assert count == 2  # the part of each time over still on the bed
    assert sorted(walks) == [(20.0, 30.0, 1), (50.0, 70.0, 2), (50.0, 70.0, 2)]


def test_walks_along_the_bed_edge_that_only_partly_overlap_are_each_laid_once() -> None:
    # Two trips off the bed that come back at different places: their walks
    # along the edge share only part of their length, so neither may go down at
    # half clay (found 2026-12-03).
    from clayline.plan import clip_path_to_bounds
    from clayline.stack import _clipped_times_laid

    path = (
        (40, 90), (50, 90), (50, 130), (70, 130), (70, 90),  # off at 50, back at 70
        (90, 90), (90, 70), (60, 70), (60, 90),
        (60, 130), (80, 130), (80, 90),  # off at 60, back at 80
        (80, 50),
    )  # fmt: skip
    laid = (1, 2, 2, 2, 1, 1, 1, 1, 2, 2, 2, 1)
    points = tuple(Point(float(x), float(y)) for x, y in path)
    clipped, sources, _excursions = clip_path_to_bounds(points, False, Bounds(0, 100, 0, 100))
    counts = _clipped_times_laid(laid, points, clipped, sources)
    walks = sorted(
        (min(a.x, b.x), max(a.x, b.x), count)
        for (a, b), count in zip(pairwise(clipped), counts, strict=True)
        if abs(a.y - 100) < 1e-9 and abs(b.y - 100) < 1e-9 and a.distance_to(b) > 1e-9
    )
    assert walks == [(50.0, 70.0, 1), (60.0, 80.0, 1)]


@pytest.mark.parametrize("ripple", [0.1, 0.3])
def test_lint_passes_with_hand_ripple_on(ripple: float) -> None:
    emission = _emit(_job(STEM, STEM_LAID, flow_modulation=ripple))
    report = lint_gcode(emission.gcode, PROFILE)
    assert report.ok, report.format()
    assert "shared_line_speed" in report.header


def test_lint_rejects_a_stretch_marked_laid_twice_that_is_laid_once() -> None:
    emission = _emit(_job(STEM, STEM_LAID))
    lines = emission.gcode.splitlines()
    thick = max(_motions(emission.gcode), key=lambda r: r[1])
    index = thick[2] - 1
    assert "times_laid=" not in lines[index]
    lines[index] += " times_laid=2"
    report = lint_gcode("\n".join(lines) + "\n", PROFILE)
    issues = [issue for issue in report.issues if issue.code == "shared_line_clay"]
    assert issues and "laid only once" in issues[0].message


def _two_line_job() -> Job:
    # One line laid out and back from end to end, beside a line laid once.
    provenance = Provenance("shared.svg", "shared", 0)
    back_and_forth = Stroke(
        "s0",
        (Point(-40, 0), Point(0, 0), Point(-40, 0)),
        (provenance,),
        False,
        ("edge-0",),
        times_laid=(2, 2),
    )
    once = Stroke(
        "s1",
        (Point(-40, 20), Point(20, 20)),
        (provenance,),
        False,
        ("edge-1",),
    )
    plan = Plan("p", "p", (back_and_forth, once), (), (), Bounds(-50, 50, -50, 50), 5.0, 5.0)
    settings = JobSettings(layers=1, layer_height=2.0, first_layer_height=2.0)
    return Job("shared", (Page("pg", "pg", 0, plan),), settings=settings)


def test_lint_judges_a_line_laid_twice_from_end_to_end_against_its_layer() -> None:
    emission = _emit(_two_line_job())
    clean = lint_gcode(emission.gcode, PROFILE)
    assert "shared_line_clay" not in {issue.code for issue in clean.issues}, clean.format()
    lines = emission.gcode.splitlines()
    marked = [i for i, line in enumerate(lines) if "times_laid=2" in line]
    assert marked
    # Twice the clay at half the speed on the marked moves: a whole bead each
    # time over.  Later E values move up with them, so E keeps climbing.
    was = now = None
    for index, line in enumerate(lines):
        words = dict(re.findall(r"\s([EF])(-?[\d.]+)", line))
        if not line.startswith("G1") or "E" not in words:
            continue
        e = float(words["E"])
        if was is not None:
            step = e - was
            now += 2.0 * step if index in marked else step
            line = line.replace(f"E{words['E']}", f"E{now:.6f}")
            if index in marked:
                line = line.replace(f"F{words['F']}", f"F{float(words['F']) / 2.0:g}")
            lines[index] = line
        else:
            now = e
        was = e
    report = lint_gcode("\n".join(lines) + "\n", PROFILE)
    issues = [issue for issue in report.issues if issue.code == "shared_line_clay"]
    assert issues and "1/2 of the clay" in issues[0].message


def test_the_print_file_marks_every_move_on_a_stretch_laid_twice() -> None:
    emission = _emit(_job(STEM, STEM_LAID))
    marked = [move for move in _prints(emission) if _laid(move) > 1]
    lines = emission.gcode.splitlines()
    assert marked
    assert sum("times_laid=2" in line for line in lines) == len(marked)
