"""Cut the Precision Matrix brand assets out of the two kit sheets in docs/brand/.

The sheets are the source of truth for the logo artwork:
  precision-matrix-kit.jpg     (2D kit: lockup, micro badge)
  precision-matrix-3d-kit.jpg  (3D kit: main logo with extruded wordmark, bevelled brandmark icon)

Each asset is cropped from its sheet. Sheet annotations that overlap the artwork (guides, camera
glyphs, dimension labels) are removed, and the dark sheet background is keyed to transparency
(luminance key, colour un-premultiplied) so the artwork sits on any dark surface. Icons and the
badge keep their own containers and get a rounded / circular alpha mask.

Run (Pillow inside a container, so no native libraries are needed on the host):
    docker run --rm -v "$PWD:/w" -w /w python:3.12-slim sh -c \
      "pip -q install pillow && python docs/brand/extract_brand_assets.py"
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
BRAND = ROOT / "docs/brand"
OUT = ROOT / "frontend/public/brand"
APP = ROOT / "frontend/src/app"

BACKGROUND = (34, 35, 40)
BG_LUMA = 54
KNEE = 80

Box = tuple[int, int, int, int]


@dataclass
class Cleanup:
    """Crop-relative areas to clean. Bands only remove guide-coloured pixels; boxes clear fully."""

    rows: list[Box] = field(default_factory=list)  # (y0, y1, x0, x1)
    cols: list[Box] = field(default_factory=list)  # (x0, x1, y0, y1)
    boxes: list[Box] = field(default_factory=list)  # (left, top, right, bottom)


@dataclass
class Asset:
    name: str
    sheet: str
    box: Box  # sheet pixels: left, top, right, bottom
    mode: str  # "key" (transparent artwork), "rounded", "circle"
    cleanup: Cleanup | None = None
    radius: float = 0.22


ASSETS = [
    Asset(
        "logo-3d",
        "precision-matrix-3d-kit.jpg",
        (172, 319, 1012, 963),
        "key",
        Cleanup(
            rows=[(72, 81, 0, 840), (428, 436, 0, 840)],
            cols=[(60, 68, 60, 440), (762, 770, 60, 440)],
            boxes=[
                (0, 0, 200, 16),  # sheet label fragment
                (0, 36, 14, 60),  # "Camera Light" fragment
                (22, 80, 95, 140),  # camera glyph
                (768, 70, 840, 140),  # light glyph
                (756, 405, 840, 440),  # "5em" dimension label
                (786, 590, 840, 644),  # "Cr / L" readout
                (64, 128, 86, 150),  # guide tick
            ],
        ),
    ),
    Asset("icon-3d", "precision-matrix-3d-kit.jpg", (2104, 187, 2428, 511), "rounded", radius=0.17),
    Asset(
        "logo-profile",
        "precision-matrix-kit.jpg",
        (262, 392, 818, 830),
        "key",
        Cleanup(
            rows=[(64, 70, 0, 556), (378, 384, 0, 556)],
            cols=[(541, 548, 0, 438)],
            boxes=[(340, 0, 556, 52)],
        ),
    ),
    Asset("lockup-horizontal", "precision-matrix-kit.jpg", (1082, 1018, 1782, 1248), "key"),
    Asset("badge-micro", "precision-matrix-kit.jpg", (1638, 1304, 1774, 1440), "circle"),
]


def luma(pixel: tuple[int, int, int]) -> float:
    r, g, b = pixel
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def is_guide(pixel: tuple[int, int, int]) -> bool:
    return 60 < luma(pixel) < 185 and max(pixel) - min(pixel) < 20


def clean(img: Image.Image, spec: Cleanup) -> Image.Image:
    rgb = img.convert("RGB")
    px = rgb.load()
    w, h = rgb.size
    for left, top, right, bottom in spec.boxes:
        for y in range(max(0, top), min(bottom, h)):
            for x in range(max(0, left), min(right, w)):
                px[x, y] = BACKGROUND
    # Guide bands are filled by interpolating across the band, so threads and glow that the guide
    # crossed stay continuous instead of being cut by a background-coloured gap.
    for y0, y1, x0, x1 in spec.rows:
        top, bottom = max(0, y0 - 1), min(h - 1, y1)
        for x in range(x0, min(x1, w)):
            if not any(is_guide(px[x, y]) for y in range(y0, min(y1, h))):
                continue
            a, b = px[x, top], px[x, bottom]
            for y in range(y0, min(y1, h)):
                t = (y - top) / max(1, bottom - top)
                px[x, y] = lerp(a, b, t)
    for x0, x1, y0, y1 in spec.cols:
        left, right = max(0, x0 - 1), min(w - 1, x1)
        for y in range(y0, min(y1, h)):
            if not any(is_guide(px[x, y]) for x in range(x0, min(x1, w))):
                continue
            a, b = px[left, y], px[right, y]
            for x in range(x0, min(x1, w)):
                t = (x - left) / max(1, right - left)
                px[x, y] = lerp(a, b, t)
    return rgb


def lerp(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return (round(a[0] + (b[0] - a[0]) * t), round(a[1] + (b[1] - a[1]) * t), round(a[2] + (b[2] - a[2]) * t))


def luma_key(img: Image.Image) -> Image.Image:
    """Dark background → transparent; bright threads, glows and lettering keep their colour."""
    rgb = img.convert("RGB")
    out = Image.new("RGBA", rgb.size)
    src, dst = rgb.load(), out.load()
    for y in range(rgb.height):
        for x in range(rgb.width):
            pixel = src[x, y]
            alpha = max(0.0, min(1.0, (luma(pixel) - BG_LUMA) / KNEE))
            if alpha <= 0:
                dst[x, y] = (0, 0, 0, 0)
                continue
            r, g, b = (int(max(0, min(255, (c - BG_LUMA * (1 - alpha)) / alpha))) for c in pixel)
            dst[x, y] = (r, g, b, int(alpha * 255))
    return out


def mask(size: tuple[int, int], kind: str, radius: float) -> Image.Image:
    scale = 4  # supersample for smooth edges
    big = Image.new("L", (size[0] * scale, size[1] * scale), 0)
    draw = ImageDraw.Draw(big)
    rect = (0, 0, size[0] * scale - 1, size[1] * scale - 1)
    if kind == "circle":
        draw.ellipse(rect, fill=255)
    else:
        draw.rounded_rectangle(rect, radius=int(size[0] * scale * radius), fill=255)
    return big.resize(size, Image.LANCZOS).filter(ImageFilter.GaussianBlur(0.3))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    sheets: dict[str, Image.Image] = {}
    for asset in ASSETS:
        sheet = sheets.setdefault(asset.sheet, Image.open(BRAND / asset.sheet))
        crop = sheet.crop(asset.box)
        if asset.cleanup:
            crop = clean(crop, asset.cleanup)
        if asset.mode == "key":
            result = luma_key(crop)
        else:
            result = crop.convert("RGBA")
            result.putalpha(mask(result.size, asset.mode, asset.radius))
        result.save(OUT / f"{asset.name}.png", optimize=True)
        print(f"{asset.name}.png {result.size}")

    # App icons (Next.js file conventions) from the 3D brandmark.
    icon = Image.open(OUT / "icon-3d.png")
    icon.resize((64, 64), Image.LANCZOS).save(APP / "icon.png", optimize=True)
    apple = Image.new("RGBA", (180, 180), (15, 23, 42, 255))  # Deep Obsidian behind the squircle
    apple.alpha_composite(icon.resize((180, 180), Image.LANCZOS))
    apple.convert("RGB").save(APP / "apple-icon.png", optimize=True)

    # Previews on Charcoal Slate for review (git-ignored).
    for name in ("logo-3d", "logo-profile", "lockup-horizontal"):
        art = Image.open(OUT / f"{name}.png")
        bg = Image.new("RGBA", art.size, (30, 41, 59, 255))
        bg.alpha_composite(art)
        bg.convert("RGB").save(BRAND / f"_preview-{name}.png")


if __name__ == "__main__":
    main()
