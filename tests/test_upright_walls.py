"""Upright walls drawn as separate objects (Pete's wheel, 2026-12-06).

Outlines pulled straight up in CAD with no top and no bottom, each its own
object: a rim, a hub, and a flower whose petals are separate open curves
meeting end to end.  Read as solids, the rim's disc swallowed the other
objects and the wheel sliced as a plain circle.
"""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path

import numpy as np

from clayline.mesh import load_mesh_form
from clayline.slice_form import slice_mesh_form

BEAD = 5.0
LAYER = 2.0
HEIGHT = 8.0


def _arc(radius: float, start: float, end: float, count: int) -> np.ndarray:
    angles = np.linspace(start, end, count)
    return np.column_stack([radius * np.cos(angles), radius * np.sin(angles)])


def _circle(radius: float, count: int = 96) -> np.ndarray:
    return _arc(radius, 0.0, 2.0 * math.pi, count + 1)[:-1]


def _write_upright(path: Path, curves: list[tuple[str, np.ndarray, bool]]) -> Path:
    """Each curve pulled straight up as its own object: sides only, no caps."""

    lines: list[str] = []
    offset = 0
    for name, points, closed in curves:
        count = len(points)
        lines.append(f"o {name}")
        for z in (0.0, HEIGHT):
            lines.extend(f"v {x:.9f} {y:.9f} {z:.9f}" for x, y in points)
        for index in range(count if closed else count - 1):
            a = offset + index + 1
            b = offset + (index + 1) % count + 1
            lines.append(f"f {a} {b} {b + count}")
            lines.append(f"f {a} {b + count} {a + count}")
        offset += 2 * count
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _wheel(path: Path) -> Path:
    return _write_upright(
        path,
        [
            ("rim", _circle(60.0), True),
            ("hub", _circle(15.0), True),
            ("petal_a", _arc(35.0, 0.0, math.pi, 49), False),
            ("petal_b", _arc(35.0, math.pi, 2.0 * math.pi, 49), False),
        ],
    )


def _slice(form):
    return slice_mesh_form(form, layer_height=LAYER, bead_width=BEAD, sample_spacing=1.0)


def test_upright_walls_inside_a_rim_each_print(tmp_path: Path) -> None:
    form = load_mesh_form(_wheel(tmp_path / "wheel.obj"), scale=1.0)
    assert form.face_bodies is not None
    sliced = _slice(form)
    for layer in sliced.layers:
        assert all(ring.closed for ring in layer.rings)
        lengths = sorted(
            float(np.linalg.norm(np.diff(ring.points[:, :2], axis=0), axis=1).sum())
            for ring in layer.rings
        )
        # The hub, the two petals joined end to end into one outline, the rim.
        expected = [2.0 * math.pi * radius for radius in (15.0, 35.0, 60.0)]
        assert len(lengths) == 3
        for found, wanted in zip(lengths, expected, strict=True):
            assert abs(found - wanted) < 0.01 * wanted
    assert not sliced.warnings


def test_upright_walls_cut_as_the_whole_layer_cuts_them(tmp_path: Path) -> None:
    form = load_mesh_form(_wheel(tmp_path / "wheel.obj"), scale=1.0)
    whole = _slice(dataclasses.replace(form, face_bodies=None))
    sliced = _slice(form)
    for new_layer, old_layer in zip(sliced.layers, whole.layers, strict=True):
        assert len(new_layer.rings) == len(old_layer.rings) == 3
