"""A hairline crack in a model's wall is joined, so the form slices whole.

Pete's DripperWarp3.obj (2026-11-17) has two cracks 0.1 to 0.6 mm wide up its
wall.  It sliced in Cura, but Clayline stopped after the first layer and
refused Vase mode, because every layer above the crack came apart in open
pieces.
"""

from __future__ import annotations

import math

import numpy as np

from clayline.slice_form import _join_loose_ends
from clayline.weave_api import load_mesh
from clayline.weave_emergence import find_island_emergence

BEAD = 5.0


def _cracked_tube_obj(path, *, gaps: tuple[float, ...], radius: float = 40.0) -> None:
    """An open tube wall cut through from bottom to top at each gap (mm wide)."""

    turns = 180
    height = 30.0
    cuts = [index * turns // len(gaps) for index in range(len(gaps))]
    vertices: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int]] = []
    for cut_index, start in enumerate(cuts):
        stop = cuts[cut_index + 1] if cut_index + 1 < len(cuts) else turns
        gap_angle = gaps[cut_index] / radius
        angles = np.linspace(
            2 * math.pi * start / turns + gap_angle / 2,
            2 * math.pi * stop / turns - gap_angle / 2,
            stop - start + 1,
        )
        base = len(vertices)
        for angle in angles:
            vertices.append((radius * math.cos(angle), radius * math.sin(angle), 0.0))
            vertices.append((radius * math.cos(angle), radius * math.sin(angle), height))
        for step in range(len(angles) - 1):
            low, high = base + 2 * step, base + 2 * step + 1
            faces.append((low, low + 2, high))
            faces.append((high, low + 2, high + 2))
    lines = [f"v {x:.6f} {y:.6f} {z:.6f}" for x, y, z in vertices]
    lines += [f"f {a + 1} {b + 1} {c + 1}" for a, b, c in faces]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _slice(path):
    mesh = load_mesh(path, up="z", scale=1.0, fit_height=None)
    return mesh.slice(layer_height=2.0, first_layer_height=2.0, sample_spacing=1.0, bead_width=BEAD)


def test_a_wall_cracked_in_two_places_slices_as_one_closed_ring(tmp_path) -> None:
    path = tmp_path / "cracked.obj"
    _cracked_tube_obj(path, gaps=(0.6, 0.1))

    sliced = _slice(path)

    assert len(sliced.layers) >= 10
    for layer in sliced.layers:
        assert [ring.closed for ring in layer.rings] == [True]
    assert find_island_emergence(sliced, transient_layers=0) is None


def test_a_gap_wider_than_half_a_bead_stays_open(tmp_path) -> None:
    path = tmp_path / "slot.obj"
    _cracked_tube_obj(path, gaps=(BEAD * 0.6,))

    sliced = _slice(path)

    for layer in sliced.layers:
        assert [ring.closed for ring in layer.rings] == [False]


def test_nothing_to_join_comes_back_unchanged() -> None:
    ring = np.array([[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 0.0]])
    far = np.array([[50.0, 0.0], [60.0, 0.0]])
    # A scrap shorter than a bead is a tip the form ends in, not a cracked wall.
    scrap = np.array([[80.0, 0.0], [80.5, 0.0]])
    paths = [(ring, True), (far, False), (scrap, False)]

    assert _join_loose_ends(paths, max_gap=2.5, min_length=BEAD, tolerance=1e-9) is paths


def test_the_closest_ends_join_first_whatever_order_the_pieces_came_in() -> None:
    top = np.array([[0.0, 0.0], [20.0, 0.0]])
    right = np.array([[20.3, 0.1], [20.3, 20.0]])
    rest = np.array([[20.0, 20.4], [0.0, 20.0], [0.0, 0.2]])
    for paths in (
        [(top, False), (right, False), (rest, False)],
        [(rest, False), (right, False), (top, False)],
    ):
        joined = _join_loose_ends(paths, max_gap=2.5, min_length=BEAD, tolerance=1e-9)
        assert len(joined) == 1
        points, closed = joined[0]
        assert closed
        assert np.array_equal(points[0], points[-1])
        assert len(points) == 2 + 2 + 3 + 1
