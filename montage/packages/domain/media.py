"""Pure Stage 1 media rules. No HTTP, Pillow or filesystem access here."""
from dataclasses import dataclass

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
ALLOWED_FORMATS = {"JPEG": ("image/jpeg", ".jpg"),
                   "PNG": ("image/png", ".png"),
                   "WEBP": ("image/webp", ".webp")}


@dataclass(frozen=True)
class ImageMetadata:
    mime_type: str
    extension: str
    width: int
    height: int
    orientation: int


def validate_dimensions(width: int, height: int) -> None:
    if width < 1 or height < 1 or width * height > MAX_IMAGE_PIXELS:
        raise ValueError("image_dimensions_out_of_range")


def validate_upload_size(size: int) -> None:
    if size < 1 or size > MAX_UPLOAD_BYTES:
        raise ValueError("upload_size_out_of_range")
