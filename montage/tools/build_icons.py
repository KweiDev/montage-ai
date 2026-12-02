"""Build web and Windows icons from the supplied Montage artwork."""
from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "branding" / "source-icon.png"
WEB = ROOT / "apps" / "web" / "assets"
WINDOWS = ROOT / "packaging" / "montage.ico"


def build():
    with Image.open(SOURCE) as original:
        if original.size != (856, 767):
            raise ValueError("Unexpected source icon dimensions; review the crop before rebuilding")
        # Trim only the surrounding white margin; preserve the supplied artwork.
        square = original.convert("RGB").crop((70, 30, 750, 710))
    WEB.mkdir(parents=True, exist_ok=True)
    for size in (192, 512):
        square.resize((size, size), Image.Resampling.LANCZOS).save(
            WEB / f"icon-{size}.png", optimize=True)
    square.resize((512, 512), Image.Resampling.LANCZOS).save(
        WINDOWS, format="ICO", sizes=[(16, 16), (24, 24), (32, 32),
                                       (48, 48), (64, 64), (128, 128), (256, 256)])


if __name__ == "__main__":
    build()
