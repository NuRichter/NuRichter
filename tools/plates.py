"""Prepare the two illustrations as film plates. Runs locally, never in CI.

    python tools/plates.py 01.png 02.png depth-anything-v2-small.onnx

For each plate it writes into tools/plates:
    NAME.jpg        the picture at 2.39:1 (2x), with a light film halation
    NAME-bg.jpg     the background plane: the subject taken out and filled in (1x)
    NAME-mask.jpg   the subject plane's matte, cut from a monocular depth estimate (1x)

Depth comes from Depth Anything V2 Small (Apache-2.0), run with onnxruntime.
Needs numpy, scipy, Pillow and onnxruntime; the frames only embed the results.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

PLATES = Path(__file__).resolve().parent / "plates"
FULL = (1760, 738)
HALF = (880, 369)

# vertical crop bias, and the depth band that separates subject from background
SPECS = {
    "frontispiece": dict(bias=.5, band=(.50, .62)),
    "endpiece": dict(bias=.3, band=(.30, .42)),
}


def crop(src, size, bias):
    im = Image.open(src).convert("RGB")
    w, h = size
    r = max(w / im.width, h / im.height)
    im = im.resize((round(im.width * r), round(im.height * r)), Image.LANCZOS)
    left, top = (im.width - w) // 2, round((im.height - h) * bias)
    return im.crop((left, top, left + w, top + h))


def halation(im, threshold=.72, radius=16, strength=.2):
    """Red-orange bloom from the strongest highlights only, screened back in:
    the light that bounces off the film base and re-exposes the red layer."""
    a = np.asarray(im, np.float32) / 255
    lum = a @ np.array([.2126, .7152, .0722], np.float32)
    key = np.clip((lum - threshold) / (1 - threshold), 0, 1) ** 1.5
    glow = ndimage.gaussian_filter(key, radius)
    halo = glow[..., None] * np.array([1.0, .36, .14], np.float32) * strength
    out = 1 - (1 - a) * (1 - halo)
    return Image.fromarray((np.clip(out, 0, 1) * 255 + .5).astype(np.uint8))


def depth(im, model):
    import onnxruntime as ort

    sess = ort.InferenceSession(str(model))
    x = np.asarray(im.resize((1022, 434), Image.BICUBIC), np.float32) / 255
    x = (x - [.485, .456, .406]) / [.229, .224, .225]
    d = sess.run(None, {"pixel_values": x.transpose(2, 0, 1)[None].astype(np.float32)})[0][0]
    d = (d - d.min()) / (d.max() - d.min())
    return np.asarray(Image.fromarray((d * 255).astype(np.uint8)).resize(HALF, Image.BICUBIC), np.float32) / 255


def matte(d, lo, hi):
    t = np.clip((d - lo) / (hi - lo), 0, 1)
    m = t * t * (3 - 2 * t)
    m = ndimage.grey_erosion(m, size=3)
    return ndimage.gaussian_filter(m, 1.2)


def fill(img, hole):
    """Fill the hole from its surroundings with normalized convolution, coarse to fine."""
    known = (~hole).astype(np.float32)
    out = img * known[..., None]
    have = known.copy()
    for sigma in (8, 20, 48, 120):
        num = ndimage.gaussian_filter(out * have[..., None], (sigma, sigma, 0))
        den = ndimage.gaussian_filter(have, sigma)
        ok = (den > 1e-3) & (have < 1)
        out[ok] = num[ok] / den[ok, None]
        have[ok] = 1
    return out


def main(first, second, model):
    PLATES.mkdir(exist_ok=True)
    for name, src in (("frontispiece", first), ("endpiece", second)):
        spec = SPECS[name]
        im = halation(crop(src, FULL, spec["bias"]))
        im.save(PLATES / f"{name}.jpg", "JPEG", quality=84, optimize=True, progressive=True)
        small = im.resize(HALF, Image.LANCZOS)
        m = matte(depth(small, model), *spec["band"])
        Image.fromarray((m * 255 + .5).astype(np.uint8)).save(PLATES / f"{name}-mask.jpg", "JPEG", quality=90)
        hole = ndimage.binary_dilation(m > .15, iterations=6)
        a = np.asarray(small, np.float32) / 255
        filled = fill(a, hole)
        soft = ndimage.gaussian_filter(hole.astype(np.float32), 2)[..., None]
        bg = a * (1 - soft) + filled * soft
        Image.fromarray((np.clip(bg, 0, 1) * 255 + .5).astype(np.uint8)).save(
            PLATES / f"{name}-bg.jpg", "JPEG", quality=80, optimize=True, progressive=True)
        print(name, f"subject {m.mean():.0%} of frame")


if __name__ == "__main__":
    main(*sys.argv[1:4])
