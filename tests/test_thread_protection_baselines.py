from __future__ import annotations

import hashlib
import json

import pytest
from golden_support import historical_release_text

import clayline.plan as plan_module
from scripts.freeze_thread_protection_baselines import OUTPUT, _body_bytes, _cases

# The one archived case whose drawing has a line lying 2 mm beside another for
# 20 mm.  Since 0.17.0 such lines are one line (Pete, 2026-12-03), so today's
# planner lays it differently from the engine the archive was frozen from.
MERGED_SINCE_0_17 = "calibrated-versionless-positive"


def _report_bytes(report: dict[str, object]) -> bytes:
    return (json.dumps(report, allow_nan=False, indent=2, sort_keys=True) + "\n").encode()


def test_pre_tranche_positive_outputs_are_frozen_byte_for_byte(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Step 1 guard: capture positive flow-only behavior before model plumbing.

    The archive is never regenerated.  Its cases are rebuilt here with the
    0.17.0 step that makes lines on top of each other one line left out, so
    every byte of the protection behaviour it freezes is still checked; the
    test below holds that this step is the only thing that moved.
    """

    manifest = json.loads((OUTPUT / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["engine_commit"] == "bab888c"
    monkeypatch.setattr(
        plan_module, "_merge_shared_lines", lambda polylines, bead_width: (polylines, frozenset())
    )
    actual = _cases()
    assert set(actual) == set(manifest["cases"])

    for name, (gcode, report, _purpose) in actual.items():
        # The explicit v1.2 profile is already frozen by the generator. The
        # release stamp is verified separately; every machine/body byte stays
        # bound to the original archived oracle and its hashes.
        gcode_bytes = historical_release_text(gcode).encode()
        report_bytes = _report_bytes(report)
        assert gcode_bytes == (OUTPUT / f"{name}.gcode").read_bytes()
        assert report_bytes == (OUTPUT / f"{name}.report.json").read_bytes()
        assert hashlib.sha256(gcode_bytes).hexdigest() == manifest["cases"][name]["gcode_sha256"]
        body_digest = hashlib.sha256(_body_bytes(gcode)).hexdigest()
        assert body_digest == manifest["cases"][name]["body_sha256"]
        assert f"; body_sha256={body_digest}" in gcode
        assert hashlib.sha256(report_bytes).hexdigest() == manifest["cases"][name]["report_sha256"]


def test_only_the_case_with_lines_on_top_of_each_other_moved_since_0_17() -> None:
    """Every other archived case prints byte for byte as archived, merge step and all."""

    actual = _cases()
    for name, (gcode, _report, _purpose) in actual.items():
        archived = (OUTPUT / f"{name}.gcode").read_bytes()
        rebuilt = historical_release_text(gcode).encode()
        if name == MERGED_SINCE_0_17:
            assert rebuilt != archived
            assert "; shared_line_speed=2\n" in gcode
        else:
            assert rebuilt == archived, name


def test_pre_tranche_manifest_describes_every_archived_artifact() -> None:
    manifest = json.loads((OUTPUT / "manifest.json").read_text(encoding="utf-8"))
    expected = {"manifest.json"}
    for name in manifest["cases"]:
        expected.update({f"{name}.gcode", f"{name}.report.json"})
    assert expected == {path.name for path in OUTPUT.iterdir() if path.is_file()}
