"""Splice a hand edit of a catalogue preview back into its 16-bit master.

Potters edit the small 256-pixel picture that Image -> Download saves. Scaling
that picture up would blur the whole tile, so this keeps the 1024-pixel master
everywhere the edit left alone and takes the edit only where it changed.

    python tools/splice_catalogue_edit.py 45-button-tuft "edited.png" 45b-button-tuft \
        --title "Button Tuft, raised buttons" --description "..."

The unedited preview is rebuilt from the master, so only the edited file is
needed. The changed area is found by comparing the two, widened a little and
feathered, then the edit is scaled up with wrap-around so the tile stays
seamless.
"""

from __future__ import annotations

import argparse
import io
from pathlib import Path

import numpy as np
from PIL import Image, PngImagePlugin

from clayline.image_relief import ImageEffect, image_preview_png

CATALOGUE = Path(__file__).resolve().parents[1] / "src" / "clayline" / "image_catalogue"
SCALE = 4
PAD = 8


def _grey(data: bytes | Path) -> np.ndarray:
    source = io.BytesIO(data) if isinstance(data, bytes) else data
    with Image.open(source) as image:
        return np.asarray(image.convert("L"), dtype=np.float64) / 255.0


def _dilate_wrapped(mask: np.ndarray, steps: int) -> np.ndarray:
    for _ in range(steps):
        rolled = [np.roll(mask, shift, axis) for axis in (0, 1) for shift in (1, -1)]
        mask = np.logical_or.reduce([mask, *rolled])
    return mask


def _blur_wrapped(values: np.ndarray, sigma: float) -> np.ndarray:
    fy = np.fft.fftfreq(values.shape[0])[:, None]
    fx = np.fft.fftfreq(values.shape[1])[None, :]
    kernel = np.exp(-2.0 * (np.pi * sigma) ** 2 * (fx**2 + fy**2))
    return np.real(np.fft.ifft2(np.fft.fft2(values) * kernel))


def _upscale_wrapped(values: np.ndarray) -> np.ndarray:
    padded = np.pad(values, PAD, mode="wrap").astype(np.float32)
    size = padded.shape[1] * SCALE, padded.shape[0] * SCALE
    big = Image.fromarray(padded, mode="F").resize(size, Image.BICUBIC)
    big = np.asarray(big, dtype=np.float64)
    cut = PAD * SCALE
    return big[cut:-cut, cut:-cut]


def splice(master_id: str, edit_path: Path) -> tuple[np.ndarray, dict[str, str]]:
    master_path = CATALOGUE / f"{master_id}.png"
    with Image.open(master_path) as image:
        master = np.asarray(image, dtype=np.float64) / 65535.0
        info = {k: v for k, v in image.info.items() if isinstance(v, str)}
    preview = _grey(image_preview_png(ImageEffect(source_id=master_id), repeat=1))
    edit = _grey(edit_path)
    if edit.shape != preview.shape or master.shape != tuple(SCALE * n for n in preview.shape):
        raise SystemExit(f"edit is {edit.shape}, expected the {preview.shape} catalogue preview")

    # The preview is the master averaged over 4x4 blocks, give or take a tiny
    # tone offset; undo that offset so edited pixels land on the master's scale.
    blocks = master.reshape(preview.shape[0], SCALE, preview.shape[1], SCALE).mean(axis=(1, 3))
    gain, offset = np.polyfit(blocks.ravel(), preview.ravel(), 1)
    edit_on_master = (edit - offset) / gain

    changed = np.abs(edit - preview) > 2.5 / 255.0
    changed = _dilate_wrapped(changed, 2)
    mask = _upscale_wrapped(changed.astype(np.float64))
    mask = _blur_wrapped(mask, SCALE).clip(0.0, 1.0)

    result = (1.0 - mask) * master + mask * _upscale_wrapped(edit_on_master)
    return result.clip(0.0, 1.0), info


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("master_id")
    parser.add_argument("edit", type=Path)
    parser.add_argument("new_id")
    parser.add_argument("--title", required=True)
    parser.add_argument("--description", required=True)
    args = parser.parse_args()

    values, info = splice(args.master_id, args.edit)
    info.update(Title=args.title, Description=args.description)
    meta = PngImagePlugin.PngInfo()
    for key, value in info.items():
        meta.add_text(key, value)
    out = CATALOGUE / f"{args.new_id}.png"
    Image.fromarray(np.round(values * 65535.0).astype(np.uint16)).save(out, pnginfo=meta)
    print(out)


if __name__ == "__main__":
    main()
