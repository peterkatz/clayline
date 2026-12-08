"""Source fidelity and closed-surface placement contracts for Mesh Images."""

from __future__ import annotations

import base64
import hashlib
import io
import re
from dataclasses import replace

import numpy as np
import pytest
from PIL import Image

from clayline.image_relief import (
    ImageEffect,
    _catalogue_order,
    evaluate_image,
    fit_repeat,
    image_bytes,
    image_catalogue,
    image_from_payload,
    image_info,
    image_preview_png,
    image_to_payload,
    single_image_height_mm,
)


def uploaded(values: np.ndarray, **kwargs: object) -> ImageEffect:
    stream = io.BytesIO()
    Image.fromarray(values).save(stream, format="PNG")
    return ImageEffect(data_base64=base64.b64encode(stream.getvalue()).decode("ascii"), **kwargs)


def catalogue_number(source_id: str) -> int:
    """The number a catalogue id starts with: 45 for 45b-button-tuft, 100 for 100-moon-phases."""
    return int(re.match(r"\d+", source_id).group())


ADDED_IN_0_18_0 = [
    "81-koi-scales",
    "82-hammered-copper",
    "83-dune-ripples",
    "84-cobbled-fans",
    "85-stockinette",
    "86-cane-webbing",
    "87-smocked-honeycomb",
    "88-tumbling-blocks",
    "89-feathered-slip",
    "90-brood-comb",
    "91-lily-pads",
    "92-monstera-shade",
    "93-sakura-drift",
    "94-wheat-ears",
    "95-sunflower-heads",
    "96-moon-jellies",
    "97-swallow-flight",
    "98-cintamani",
    "99-egg-and-dart",
    "100-moon-phases",
]


def test_catalogue_contains_ordered_16bit_masters() -> None:
    catalogue = image_catalogue()
    assert len(catalogue) == 189
    assert catalogue[44]["id"] == "45-button-tuft"
    assert catalogue[45]["id"] == "45b-button-tuft"
    assert catalogue[45]["name"] == "45B Button Tuft"
    assert catalogue[46]["id"] == "46-lotus-pods"
    assert catalogue[48]["name"] == "48 Night Moths"
    assert catalogue[51]["id"] == "51-hex-truchet"
    assert catalogue[61]["id"] == "61-peacock-foulard"
    assert catalogue[64]["name"] == "64 Marigold Vine"
    assert catalogue[80]["id"] == "80-flower-power-hour"
    # The twenty added in 0.18.0 follow the paisleys in number order. As plain
    # text "100-moon-phases" sorts between 10 and 11; the catalogue puts it after 99.
    assert [entry["id"] for entry in catalogue[81:101]] == ADDED_IN_0_18_0
    assert [entry["id"] for entry in catalogue[9:12]] == [
        "10-cloud-banks",
        "11-corded-truchet",
        "12-switchyard",
    ]
    assert catalogue[99]["name"] == "99 Egg And Dart"
    assert catalogue[100]["name"] == "100 Moon Phases"
    for metadata in catalogue:
        effect = ImageEffect(source_id=metadata["id"])
        data = image_bytes(effect)
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        assert data[24:26] == bytes((16, 0))
        with Image.open(io.BytesIO(data)) as image:
            assert image.size == (1024, 1024)


def test_new_reliefs_match_height_and_slope_at_both_seams() -> None:
    entries = image_catalogue()[101:161]
    assert [catalogue_number(entry["id"]) for entry in entries] == list(range(101, 161))
    for entry in entries:
        with Image.open(io.BytesIO(image_bytes(ImageEffect(source_id=entry["id"])))) as image:
            values = np.asarray(image, dtype=np.int64)
        for axis in (values, values.T):
            assert np.array_equal(axis[0], axis[-1])
            assert np.array_equal(axis[1] - axis[0], axis[-1] - axis[-2])


def test_nature_reliefs_are_distinct_and_wrap_in_both_directions() -> None:
    entries = image_catalogue()[161:]
    assert [catalogue_number(e["id"]) for e in entries] == list(range(161, 189))
    seen = set()
    for entry in entries:
        data = image_bytes(ImageEffect(source_id=entry["id"]))
        digest = hashlib.sha256(data).digest()
        assert digest not in seen
        seen.add(digest)
        effect = ImageEffect(source_id=entry["id"], rotation_deg=37, repeats=5)
        assert image_from_payload(image_to_payload(effect)) == effect
        with Image.open(io.BytesIO(data)) as image:
            values = np.asarray(image, dtype=np.int32)
        # These tiles sample pixel centres. The wrap is one normal pixel step.
        for axis in (values, values.T):
            seam = np.abs(axis[0] - axis[-1])
            interior = np.abs(np.diff(axis, axis=0))
            assert seam.max() <= 1.25 * interior.max()
            assert seam.mean() <= 4 * interior.mean()


def test_catalogue_order_is_by_number_then_letter_then_name() -> None:
    names = ["100-z.png", "45b-x.png", "9-a.png", "notes.png", "45-x.png", "10-b.png", "extra.png"]
    expected = [
        "9-a.png",
        "10-b.png",
        "45-x.png",
        "45b-x.png",
        "100-z.png",
        "extra.png",
        "notes.png",
    ]
    assert sorted(names, key=_catalogue_order) == expected
    assert sorted(reversed(names), key=_catalogue_order) == expected
    # The same number written two ways still has one fixed order.
    assert sorted(["7-x.png", "07-x.png"], key=_catalogue_order) == ["07-x.png", "7-x.png"]
    assert sorted(["07-x.png", "7-x.png"], key=_catalogue_order) == ["07-x.png", "7-x.png"]


def test_tiles_81_to_100_are_whole_periods_that_clayline_calls_seamless() -> None:
    added = [e for e in image_catalogue() if 81 <= catalogue_number(e["id"]) <= 100]
    assert [entry["id"] for entry in added] == ADDED_IN_0_18_0
    for entry in added:
        data = image_bytes(ImageEffect(source_id=entry["id"]))
        with Image.open(io.BytesIO(data)) as image:
            info = dict(image.info)
            values = np.asarray(image, dtype=np.int64)
        assert entry["name"] == f"{catalogue_number(entry['id'])} {info['Title'].title()}"
        assert info["Description"]
        assert info["Neutral"] == "32768 / 65535"
        assert info["Tiling"] == "Both axes; one full period sampled at pixel centers"
        assert "Revision" not in info
        # Each one really carries relief: the wall (32768) lies inside what it
        # uses, it spans a good part of the depth, and nothing is pinned at full
        # black or full white. A blank or clipped file would fail here.
        assert values.min() <= 32768 <= values.max(), entry["id"]
        assert values.max() - values.min() >= 20000, entry["id"]
        assert values.std() >= 3000, entry["id"]
        assert values.min() > 0 and values.max() < 65535, entry["id"]
        # Unlike the paisleys these hold one whole period: the last pixel and the
        # first are neighbours, so no step across an edge may be larger than the
        # largest step inside the tile.
        for axis in (0, 1):
            inside = np.abs(np.diff(values, axis=axis)).max()
            across = np.abs(np.take(values, 0, axis) - np.take(values, -1, axis)).max()
            assert across <= inside, (entry["id"], axis)
        # The same file brought in through Upload image… passes Clayline's own
        # measure of whether a picture's edges meet.
        as_upload = ImageEffect(data_base64=base64.b64encode(data).decode("ascii"))
        assert image_info(as_upload)["seamless"] is True, entry["id"]


def test_corrected_paisleys_match_wrap_values_and_slopes() -> None:
    paisleys = [e for e in image_catalogue() if 61 <= catalogue_number(e["id"]) <= 80]
    assert len(paisleys) == 20
    for entry in paisleys:
        with Image.open(io.BytesIO(image_bytes(ImageEffect(source_id=entry["id"])))) as image:
            assert image.info["Revision"] == "Matched-edge 1970s neckwear edition"
            values = np.asarray(image, dtype=np.int64)
        assert np.array_equal(values[:, 0], values[:, -1])
        assert np.array_equal(values[0, :], values[-1, :])
        for axis in (0, 1):
            slopes = np.diff(values, axis=axis)
            assert np.max(np.abs(np.take(slopes, 0, axis) - np.take(slopes, -1, axis))) <= 1


def test_scalar_16bit_is_preserved_and_middle_gray_is_exactly_neutral() -> None:
    values = np.array([[32768, 32769], [0, 65535]], dtype=np.uint16)
    effect = uploaded(values, repeats=1, height_mm=1)
    around = np.array([0.25, 0.75, 0.25, 0.75])
    height = np.array([0.75, 0.75, 0.25, 0.25])
    relief, footprint = evaluate_image(effect, around, height, 100, 100)
    assert relief == pytest.approx([0, 1 / 32767, -1, 1], abs=1e-10)
    assert np.array_equal(footprint, np.ones(4))


@pytest.mark.parametrize("angle", [-179, -97, -46, -17, 0, 17, 46, 89, 170, 720])
@pytest.mark.parametrize("circumference", [45, 140, 370])
def test_rotated_field_closes_at_every_tapered_contour(angle: float, circumference: float) -> None:
    effect = ImageEffect(
        source_id="51-hex-truchet",
        repeats=7,
        height_mm=28,
        rotation_deg=angle,
        offset_around_deg=29.17,
        offset_height_mm=15.2,
    )
    around = np.linspace(-0.1, 0.1, 41)
    heights = np.linspace(7, 51, 41)
    a, _ = evaluate_image(effect, around, heights, circumference, 370)
    b, _ = evaluate_image(effect, around + 1, heights, circumference, 370)
    assert a == pytest.approx(b, abs=1e-10)
    fit = fit_repeat(effect, 370)
    assert isinstance(fit.m, int) and isinstance(fit.n, int)
    assert fit.m or fit.n
    assert np.isfinite([fit.rotation_deg, fit.width_mm, fit.height_mm]).all()
    assert fit.width_mm > 0 and fit.height_mm > 0


def test_rotation_is_one_field_rather_than_each_tile_rotated_separately() -> None:
    values = np.tile(np.array([0, 128, 255, 128], dtype=np.uint8), (4, 1))
    effect = uploaded(values, repeats=4, height_mm=25, rotation_deg=45)
    fit = fit_repeat(effect, 100)
    # Moving along one column of the fitted lattice gives the same artwork.
    delta_height = fit.width_mm * np.sin(np.deg2rad(fit.rotation_deg))
    delta_around = fit.width_mm * np.cos(np.deg2rad(fit.rotation_deg)) / 100
    a, _ = evaluate_image(effect, 0.127, 18.3, 100, 100)
    b, _ = evaluate_image(effect, 0.127 + delta_around, 18.3 + delta_height, 100, 100)
    assert a == pytest.approx(b, abs=1e-10)


def test_single_stamp_crosses_wrap_as_one_surface_mm_stencil() -> None:
    effect = uploaded(
        np.full((4, 4), 255, dtype=np.uint8),
        placement="once",
        width_mm=20,
        height_mm=30,
        offset_height_mm=40,
    )
    around = np.array([0.95, 0.99, 0.01, 0.05, 0.3])
    relief, footprint = evaluate_image(effect, around, 40, 100, 100)
    assert relief == pytest.approx([1, 1, 1, 1, 0])
    assert footprint == pytest.approx([1, 1, 1, 1, 0])
    # A narrower neck consumes more of the lap for the same physical width.
    _, neck = evaluate_image(effect, [0.84, 0.16], 40, 50, 100)
    assert neck == pytest.approx([1, 1])
    # The center can move from either side of the parameter join continuously.
    left = replace(effect, offset_around_deg=-0.01)
    right = replace(effect, offset_around_deg=359.99)
    assert evaluate_image(left, around, 40, 100, 100)[0] == pytest.approx(
        evaluate_image(right, around, 40, 100, 100)[0]
    )


def test_skew_leans_a_single_stamp_so_its_top_slides_toward_decreasing_around() -> None:
    """Skew for an Image placed once (requested 2026-12-06)."""
    white = np.full((4, 4), 255, dtype=np.uint8)
    upright = uploaded(white, placement="once", width_mm=20, height_mm=20)
    leaning = replace(upright, skew_deg=45)
    # 5 mm up from the stamp's middle, a 45° lean moves its box 5 mm back.
    around = np.array([-0.12, 0.08])
    _, straight = evaluate_image(upright, around, 5, 100, 100, joins_round=False)
    _, leaned = evaluate_image(leaning, around, 5, 100, 100, joins_round=False)
    assert straight == pytest.approx([0, 1])
    assert leaned == pytest.approx([1, 0])
    # Below the middle it leans the other way, and the middle row stays put.
    _, below = evaluate_image(leaning, np.array([0.12, -0.08]), -5, 100, 100, joins_round=False)
    assert below == pytest.approx([1, 0])
    _, middle = evaluate_image(leaning, np.array([-0.09, 0.09]), 0, 100, 100, joins_round=False)
    assert middle == pytest.approx([1, 1])


def test_skew_shears_the_stamp_its_coverage_and_its_feather_about_its_middle() -> None:
    values = ((np.arange(16)[:, None] * 7 + np.arange(16)[None, :] * 13) % 256).astype(np.uint8)
    upright = uploaded(
        values,
        placement="once",
        width_mm=30,
        height_mm=24,
        rotation_deg=20,
        offset_height_mm=10,
        feather_mm=3,
    )
    skew = 25.0
    leaning = replace(upright, skew_deg=skew)
    around = np.linspace(-0.3, 0.3, 61)
    heights = np.linspace(-8, 28, 61)
    relief, alpha = evaluate_image(leaning, around, heights, 100, 100, joins_round=False)
    # The same as the upright stamp read that much further along: the lean
    # grows with the height above the stamp's middle (10 mm up here).
    moved = around + np.tan(np.deg2rad(skew)) * (heights - 10) / 100
    expected_relief, expected_alpha = evaluate_image(
        upright, moved, heights, 100, 100, joins_round=False
    )
    assert alpha.any() and not alpha.all()
    assert relief == pytest.approx(expected_relief, abs=1e-9)
    assert alpha == pytest.approx(expected_alpha, abs=1e-9)


def test_repeat_ignores_skew() -> None:
    effect = ImageEffect(source_id="51-hex-truchet", repeats=7, height_mm=28, rotation_deg=17)
    around = np.linspace(-0.2, 1.2, 57)
    heights = np.linspace(3, 61, 57)
    plain = evaluate_image(effect, around, heights, 140, 370)
    leaning = evaluate_image(replace(effect, skew_deg=30), around, heights, 140, 370)
    assert np.array_equal(plain[0], leaning[0]) and np.array_equal(plain[1], leaning[1])


def test_skew_is_left_out_of_saved_images_while_upright() -> None:
    upright = ImageEffect(source_id="51-hex-truchet", placement="once")
    assert "skew_deg" not in image_to_payload(upright)
    assert image_from_payload(image_to_payload(upright)) == upright
    leaning = replace(upright, skew_deg=-12.5)
    payload = image_to_payload(leaning)
    assert payload["skew_deg"] == -12.5
    assert image_from_payload(payload) == leaning
    # The whole range the Skew slider reaches is accepted.
    assert ImageEffect(skew_deg=60).skew_deg == 60.0
    assert ImageEffect(skew_deg=-60).skew_deg == -60.0


def test_keep_proportions_lays_a_single_image_at_its_pictures_own_shape() -> None:
    """A single Image keeps its picture's proportions (requested 2026-12-06)."""
    # Twice as wide as it is tall: 4 rows of 8 columns.
    values = ((np.arange(4)[:, None] * 60 + np.arange(8)[None, :] * 30) % 256).astype(np.uint8)
    # The Height saved with it is deliberately wrong: keeping proportions ignores it.
    kept = uploaded(values, placement="once", width_mm=40, height_mm=90, keep_proportions=True)
    assert single_image_height_mm(kept) == 20
    # 20 mm tall about its middle: 9 mm up or down is on it, 11 mm is not.
    _, up_and_down = evaluate_image(kept, 0, np.array([9.0, 11.0, -9.0, -11.0]), 100, 100)
    assert up_and_down == pytest.approx([1, 0, 1, 0])
    # Still 40 mm wide along a 100 mm ring.
    _, across = evaluate_image(kept, np.array([0.19, 0.21, -0.19, -0.21]), 0, 100, 100)
    assert across == pytest.approx([1, 0, 1, 0])
    # Exactly the stamp a Height of 20 mm lays, its feather, turn and lean too.
    stretched = replace(kept, keep_proportions=False, height_mm=20)
    assert single_image_height_mm(stretched) == 20
    around = np.linspace(-0.3, 0.3, 61)
    heights = np.linspace(-14, 14, 61)
    for extra in ({}, {"feather_mm": 3.0, "rotation_deg": 25.0, "skew_deg": 15.0}):
        relief, alpha = evaluate_image(replace(kept, **extra), around, heights, 100, 100)
        same_relief, same_alpha = evaluate_image(
            replace(stretched, **extra), around, heights, 100, 100
        )
        assert alpha.any() and not alpha.all()
        assert np.array_equal(relief, same_relief) and np.array_equal(alpha, same_alpha)
    # Without the box the saved Height is what it is laid at, as before.
    assert single_image_height_mm(replace(kept, keep_proportions=False)) == 90


def test_repeat_ignores_keep_proportions() -> None:
    effect = ImageEffect(source_id="51-hex-truchet", repeats=7, height_mm=28, rotation_deg=17)
    around = np.linspace(-0.2, 1.2, 57)
    heights = np.linspace(3, 61, 57)
    plain = evaluate_image(effect, around, heights, 140, 370)
    kept = evaluate_image(replace(effect, keep_proportions=True), around, heights, 140, 370)
    assert np.array_equal(plain[0], kept[0]) and np.array_equal(plain[1], kept[1])


def test_keep_proportions_is_left_out_of_saved_images_while_off() -> None:
    """Every Image saved before Keep proportions reads back unchanged."""
    saved = ImageEffect(source_id="51-hex-truchet", placement="once", width_mm=36, height_mm=52)
    payload = image_to_payload(saved)
    assert "keep_proportions" not in payload
    restored = image_from_payload(payload)
    assert restored.keep_proportions is False
    assert (restored.width_mm, restored.height_mm) == (36, 52)
    assert image_to_payload(restored) == payload
    kept = replace(saved, keep_proportions=True)
    kept_payload = image_to_payload(kept)
    assert kept_payload["keep_proportions"] is True
    assert image_from_payload(kept_payload) == kept
    assert image_from_payload({**payload, "keep_proportions": False}) == saved


def test_color_alpha_and_inversion_do_not_displace_transparent_pixels() -> None:
    rgba = np.array([[[255, 255, 255, 255], [0, 0, 0, 0]]], dtype=np.uint8)
    effect = uploaded(rgba, placement="once", width_mm=100, height_mm=100)
    relief, footprint = evaluate_image(effect, [0, 0.25], 0, 100, 100)
    # At the antialiased boundary, transparent black cannot darken white.
    assert relief[0] == pytest.approx(1)
    assert footprint[0] == pytest.approx(0.5)
    assert relief[1] == 0 and footprint[1] == 0
    inverse, inverse_alpha = evaluate_image(replace(effect, invert=True), [0, 0.25], 0, 100, 100)
    assert inverse == pytest.approx(-relief)
    assert inverse_alpha == pytest.approx(footprint)


def test_rgb_luminance_and_neutral_gray() -> None:
    effect = uploaded(np.array([[[128, 128, 128], [255, 0, 0]]], dtype=np.uint8), repeats=1)
    relief, _ = evaluate_image(effect, [0.25, 0.75], 0, 100, 100)
    assert relief == pytest.approx([0, (255 * 0.2126 - 128) / 128], abs=1e-7)


def test_upload_portable_roundtrip_and_edge_blend_is_reversible() -> None:
    a = np.tile(np.linspace(0, 255, 20, dtype=np.uint8), (20, 1))
    original = uploaded(a, name="Gradient", placement="once")
    restored = image_from_payload(image_to_payload(original))
    assert restored == original
    assert image_bytes(restored) == image_bytes(original)
    assert image_info(original)["seamless"] is False
    before = image_preview_png(original, repeat=2)
    blended = image_preview_png(replace(original, blend_edges=True, placement="repeat"), repeat=2)
    assert blended != before
    assert image_preview_png(original, repeat=2) == before
    assert image_preview_png(replace(original, blend_edges=True), repeat=2) == before
    assert image_bytes(original) == image_bytes(restored)


def test_preview_applies_flip_and_invert_without_changing_source() -> None:
    effect = uploaded(np.array([[0, 255], [128, 128]], dtype=np.uint8))

    def view(e: ImageEffect) -> np.ndarray:
        return np.asarray(Image.open(io.BytesIO(image_preview_png(e, repeat=1, size=2))))

    original = view(effect)
    assert np.array_equal(view(replace(effect, flip_x=True)), original[:, ::-1])
    assert np.array_equal(view(replace(effect, flip_y=True)), original[::-1])
    assert view(replace(effect, invert=True))[0, 0, 0] == 255


def test_empty_or_disabled_image_has_no_coverage() -> None:
    for effect in (ImageEffect(), ImageEffect(source_id="51-hex-truchet", enabled=False)):
        relief, footprint = evaluate_image(effect, [0, 0.5, 1], 12, 100, 100)
        assert not relief.any() and not footprint.any()


@pytest.mark.parametrize(
    "payload",
    [
        {"repeats": True},
        {"rotation_deg": float("nan")},
        {"skew_deg": 61},
        {"skew_deg": -60.5},
        {"skew_deg": float("inf")},
        {"skew_deg": float("nan")},
        {"skew_deg": True},
        {"enabled": 1},
        {"keep_proportions": 1},
        {"keep_proportions": "yes"},
        {"keep_proportions": None},
        {"width_mm": 0},
        {"height_mm": -1},
        {"data_base64": "not base64"},
        {"fade_in_layers": -1},
        {"source_id": "unknown"},
        {"extrusion": []},
        {"extrusion": [{"u": False, "value": 1}]},
        {"unexpected": True},
    ],
)
def test_invalid_image_payload_is_rejected(payload: dict) -> None:
    with pytest.raises(ValueError):
        image_from_payload(payload)


def test_raised_button_tuft_keeps_the_original_away_from_its_buttons() -> None:
    """45b is the potter's edit of 45: only the buttons change, raised instead of pinched."""

    def values(source_id: str) -> np.ndarray:
        with Image.open(io.BytesIO(image_bytes(ImageEffect(source_id=source_id)))) as image:
            return np.asarray(image, dtype=np.float64) / 65535

    original, raised = values("45-button-tuft"), values("45b-button-tuft")
    changed = np.abs(raised - original) > 0.01
    assert 0.02 < changed.mean() < 0.06
    # Every button (pinched low in the original) now stands above the middle gray.
    for x, y in ((176, 212), (688, 212), (432, 468), (944, 468)):
        assert original[y, x] < 0.15 < 0.7 < raised[y, x]
    # Both repeat edges still match the original, so the tile stays seamless.
    assert np.abs(raised[:, [0, -1]] - original[:, [0, -1]]).max() < 0.005
    assert np.abs(raised[[0, -1], :] - original[[0, -1], :]).max() < 0.005
