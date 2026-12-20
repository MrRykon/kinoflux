"""Generate crisp Kinoflux brand icons and Windows installer bitmaps from the source artwork."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
ICONS_DIR = ROOT / "packaging" / "icons"
WIN_DIR = ROOT / "packaging" / "windows"
WEB_ASSETS = ROOT / "web" / "assets"
DOCS_ASSETS = ROOT / "docs" / "assets"

SOURCE_ICON = ICONS_DIR / "kinoflux-source.png"
UPLOAD_FALLBACK = Path(
    "/home/antigravity/upload/d7817d9c-a6cb-47d7-9156-3fbceb856d7a/1797726516552.png"
)

BG_DARK = (13, 15, 18)       # #0d0f12
SURFACE = (21, 24, 30)       # #15181e
CYAN = (92, 200, 230)        # #5cc8e6
AMBER = (229, 164, 107)      # #e5a46b


def load_source() -> Image.Image:
    src_path = SOURCE_ICON if SOURCE_ICON.exists() else UPLOAD_FALLBACK
    if not src_path.exists():
        raise FileNotFoundError(f"Source icon not found at {SOURCE_ICON}")
    img = Image.open(src_path).convert("RGBA")
    # Crop outer pure-black margin slightly if square image has generous border
    bbox = img.convert("RGB").point(lambda p: 255 if p > 8 else 0).getbbox()
    if bbox:
        left, top, right, bottom = bbox
        w = right - left
        h = bottom - top
        side = max(w, h)
        cx = (left + right) / 2
        cy = (top + bottom) / 2
        pad = int(side * 0.04)
        crop_box = (
            max(0, int(cx - side / 2 - pad)),
            max(0, int(cy - side / 2 - pad)),
            min(img.width, int(cx + side / 2 + pad)),
            min(img.height, int(cy + side / 2 + pad)),
        )
        img = img.crop(crop_box)
    return img


def make_square(img: Image.Image, size: int) -> Image.Image:
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    resized = img.resize((size, size), Image.Resampling.LANCZOS)
    # Apply smooth rounded-squircle alpha mask matching the icon shape
    scale = 4
    mask_lg = Image.new("L", (size * scale, size * scale), 0)
    md = ImageDraw.Draw(mask_lg)
    radius = int(size * scale * 0.22)
    md.rounded_rectangle([0, 0, size * scale - 1, size * scale - 1], radius=radius, fill=255)
    mask = mask_lg.resize((size, size), Image.Resampling.LANCZOS)
    canvas.paste(resized, (0, 0), mask)
    return canvas


def build_wizard_sidebar(icon: Image.Image) -> Image.Image:
    """Inno Setup modern sidebar image: 164x314 RGB BMP."""
    w, h = 164, 314
    img = Image.new("RGB", (w, h), BG_DARK)
    draw = ImageDraw.Draw(img)

    # Subtle vertical gradient
    for y in range(h):
        t = y / (h - 1)
        r = int(BG_DARK[0] + (SURFACE[0] - BG_DARK[0]) * t)
        g = int(BG_DARK[1] + (SURFACE[1] - BG_DARK[1]) * t)
        b = int(BG_DARK[2] + (SURFACE[2] - BG_DARK[2]) * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    # Crisp optical cyan -> tungsten amber top accent bar
    for x in range(w):
        t = x / (w - 1)
        col = (
            int(CYAN[0] * (1 - t) + AMBER[0] * t),
            int(CYAN[1] * (1 - t) + AMBER[1] * t),
            int(CYAN[2] * (1 - t) + AMBER[2] * t),
        )
        draw.line([(x, 0), (x, 3)], fill=col)

    # Subtle hairline border on right edge
    draw.line([(w - 1, 0), (w - 1, h)], fill=(38, 44, 54))

    # Centered Kinoflux emblem
    emblem = make_square(icon, 108)
    ex = (w - emblem.width) // 2
    ey = 78
    img.paste(emblem, (ex, ey), emblem)

    # Subtle horizontal accent divider beneath emblem
    draw.line([(46, 208), (w - 46, 208)], fill=(48, 56, 70), width=1)
    draw.line([(62, 208), (w - 62, 208)], fill=CYAN, width=1)

    return img


def build_wizard_small(icon: Image.Image) -> Image.Image:
    """Inno Setup small header bitmap: 55x58 RGB BMP."""
    w, h = 55, 58
    img = Image.new("RGB", (w, h), BG_DARK)
    emblem = make_square(icon, 50)
    img.paste(emblem, ((w - 50) // 2, (h - 50) // 2), emblem)
    return img


def main() -> None:
    for d in (ICONS_DIR, WIN_DIR, WEB_ASSETS, DOCS_ASSETS):
        d.mkdir(parents=True, exist_ok=True)

    src = load_source()

    icon_512 = make_square(src, 512)
    icon_512.save(ICONS_DIR / "kinoflux.png", format="PNG")
    icon_512.save(DOCS_ASSETS / "kinoflux-icon.png", format="PNG")

    icon_256 = make_square(src, 256)
    icon_256.save(WEB_ASSETS / "kinoflux-icon.png", format="PNG")

    # Multi-size ICO for Windows EXE & shortcuts
    ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    icon_256.save(ICONS_DIR / "kinoflux.ico", format="ICO", sizes=ico_sizes)

    # Inno Setup bitmaps
    build_wizard_sidebar(src).save(WIN_DIR / "wizard-sidebar.bmp", format="BMP")
    build_wizard_small(src).save(WIN_DIR / "wizard-small.bmp", format="BMP")

    print("Generated Kinoflux brand assets:")
    for p in (
        ICONS_DIR / "kinoflux.png",
        ICONS_DIR / "kinoflux.ico",
        WEB_ASSETS / "kinoflux-icon.png",
        DOCS_ASSETS / "kinoflux-icon.png",
        WIN_DIR / "wizard-sidebar.bmp",
        WIN_DIR / "wizard-small.bmp",
    ):
        print(f"  - {p.relative_to(ROOT)} ({p.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
