"""Build app icons directly from the approved transparent artwork."""

from pathlib import Path
from shutil import copyfile

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(__file__).with_name("source-icon-generated.png")
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)


def build() -> None:
    source = Image.open(SOURCE).convert("RGBA")
    if source.size != (1254, 1254):
        raise ValueError(f"Unexpected source icon size: {source.size}")
    copyfile(SOURCE, SOURCE.with_name("app-icon.png"))
    web_assets = ROOT / "apps" / "web" / "assets"
    for size in (192, 512):
        source.resize((size, size), Image.Resampling.LANCZOS).save(
            web_assets / f"icon-{size}.png", optimize=True
        )
    for name in ("montage.ico", "montage-transparent.ico"):
        source.save(ROOT / "packaging" / name, sizes=[(s, s) for s in ICON_SIZES])


if __name__ == "__main__":
    build()
