"""Build subtle page backgrounds from the project's cached real book covers."""

from __future__ import annotations

from pathlib import Path
import random

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps


ROOT = Path(__file__).resolve().parents[1]
COVER_DIRS = (
    ROOT / "app" / "static" / "covers",
    ROOT / "app" / "static" / "covers" / "online",
)
OUTPUT_DIR = ROOT / "app" / "static" / "backgrounds"


def cover_paths() -> list[Path]:
    paths: list[Path] = []
    for directory in COVER_DIRS:
        paths.extend(
            path for path in sorted(directory.glob("*"))
            if path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
        )
    return paths


def load_cover(path: Path, size: tuple[int, int]) -> Image.Image:
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        return ImageOps.fit(image, size, method=Image.Resampling.LANCZOS)


def with_shadow(
    canvas: Image.Image,
    cover: Image.Image,
    position: tuple[int, int],
    shadow_offset: tuple[int, int] = (7, 9),
) -> None:
    x, y = position
    width, height = cover.size
    shadow = Image.new("RGBA", (width + 28, height + 30), (0, 0, 0, 0))
    draw = ImageDraw.Draw(shadow)
    draw.rectangle(
        (12, 12, 12 + width, 12 + height),
        fill=(7, 16, 14, 120),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(9))
    canvas.alpha_composite(
        shadow,
        (x - 12 + shadow_offset[0], y - 12 + shadow_offset[1]),
    )
    canvas.paste(cover, position)


def build_cover_wall(paths: list[Path]) -> None:
    width, height = 1920, 1160
    canvas = Image.new("RGBA", (width, height), "#dce7e1")
    chosen = paths[::max(1, len(paths) // 96)][:96]
    tile_w, tile_h = 116, 164
    columns = 15
    x_gap, y_gap = 14, 20
    start_y = -14
    index = 0
    for row in range(8):
        offset = -44 if row % 2 else 0
        for column in range(columns + 1):
            if index >= len(chosen):
                break
            x = offset + column * (tile_w + x_gap)
            y = start_y + row * (tile_h + y_gap)
            cover = load_cover(chosen[index], (tile_w, tile_h))
            with_shadow(canvas, cover, (x, y), (5, 7))
            index += 1
    image = canvas.convert("RGB")
    image = ImageEnhance.Color(image).enhance(0.82)
    image = ImageEnhance.Contrast(image).enhance(1.03)
    image.save(OUTPUT_DIR / "reading-room-wall.webp", quality=78, method=6)


def build_shelf(paths: list[Path]) -> None:
    width, height = 1800, 820
    canvas = Image.new("RGBA", (width, height), "#172622")
    chosen = paths[13::max(1, len(paths) // 32)][:32]
    rng = random.Random(20261229)
    baseline = 650
    cursor = -24
    index = 0
    while cursor < width + 40 and index < len(chosen):
        book_w = rng.randint(82, 128)
        book_h = rng.randint(250, 430)
        cover = load_cover(chosen[index], (book_w, book_h))
        cover = cover.rotate(rng.uniform(-1.4, 1.4), resample=Image.Resampling.BICUBIC, expand=True)
        x = cursor
        y = baseline - cover.height + rng.randint(-12, 12)
        with_shadow(canvas, cover, (x, y), (8, 10))
        cursor += max(45, book_w - rng.randint(16, 34))
        index += 1
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, baseline, width, baseline + 26), fill="#c6d4cd")
    draw.rectangle((0, baseline + 26, width, height), fill="#0d1715")
    draw.line((0, baseline + 26, width, baseline + 26), fill="#86a79c", width=3)
    # A few covers lying flat on the lower shelf.
    lying = [
        (70, 692, 200, 94, 5),
        (920, 698, 230, 102, -4),
        (1370, 694, 188, 88, 3),
    ]
    for offset, position in enumerate(lying):
        x, y, cover_w, cover_h, angle = position
        source = chosen[(offset * 7 + 3) % len(chosen)]
        cover = load_cover(source, (cover_w, cover_h)).rotate(
            angle,
            resample=Image.Resampling.BICUBIC,
            expand=True,
        )
        with_shadow(canvas, cover, (x, y), (6, 8))
    image = canvas.convert("RGB")
    image = ImageEnhance.Color(image).enhance(0.74)
    image = ImageEnhance.Brightness(image).enhance(0.86)
    image = image.filter(ImageFilter.GaussianBlur(0.35))
    image.save(OUTPUT_DIR / "reading-shelf.webp", quality=78, method=6)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    paths = cover_paths()
    if len(paths) < 40:
        raise SystemExit("Not enough local cover images to build backgrounds")
    build_cover_wall(paths)
    build_shelf(paths)
    print(f"Wrote backgrounds to {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
