"""Build app icons from the approved generated artwork.

The generation has a few disconnected pixels outside the rounded square.
Keep the connected icon and remove those pixels before producing app assets.
"""

from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter


ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(__file__).with_name("source-icon-generated.png")
CROP = (6, 17, 1241, 1241)
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)


def build() -> None:
    source = Image.open(SOURCE).convert("RGBA")
    if source.size != (1254, 1254):
        raise ValueError(f"Unexpected source icon size: {source.size}")
    alpha = source.getchannel("A")
    connected = alpha.point(lambda value: 255 if value >= 128 else 0)
    ImageDraw.floodfill(connected, (627, 627), 128)
    main_shape = connected.point(lambda value: 255 if value == 128 else 0)
    mask = main_shape.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(0.5))
    source.putalpha(ImageChops.multiply(alpha, mask))
    artwork = source.crop(CROP).resize((1024, 1024), Image.Resampling.LANCZOS)

    artwork.save(SOURCE.with_name("app-icon.png"), optimize=True)
    web_assets = ROOT / "apps" / "web" / "assets"
    for size in (192, 512):
        artwork.resize((size, size), Image.Resampling.LANCZOS).save(
            web_assets / f"icon-{size}.png", optimize=True
        )
    artwork.save(ROOT / "packaging" / "montage.ico", sizes=[(s, s) for s in ICON_SIZES])


if __name__ == "__main__":
    build()
