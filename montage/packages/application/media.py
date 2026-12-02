"""Stage 1 upload and asset retrieval use cases."""
import hashlib
import io
from datetime import datetime, timezone
from uuid import UUID, uuid4

from PIL import Image, ImageOps, UnidentifiedImageError

from montage.packages.domain.media import (ALLOWED_FORMATS, ImageMetadata,
                                           validate_dimensions, validate_upload_size)


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class MediaService:
    def __init__(self, database, files):
        self.database = database
        self.files = files

    def _inspect(self, content: bytes):
        validate_upload_size(len(content))
        try:
            with Image.open(io.BytesIO(content)) as image:
                if image.format not in ALLOWED_FORMATS:
                    raise ValueError("unsupported_image_format")
                validate_dimensions(image.width, image.height)
                original_format = image.format
                orientation = int(image.getexif().get(274, 1))
                corrected = ImageOps.exif_transpose(image)
                validate_dimensions(corrected.width, corrected.height)
                if corrected.mode not in ("RGB", "RGBA"):
                    corrected = corrected.convert("RGB")
                out = io.BytesIO()
                corrected.save(out, format="PNG")
                mime, extension = ALLOWED_FORMATS[original_format]
                return ImageMetadata(mime, extension, corrected.width, corrected.height, orientation), out.getvalue(), (image.width, image.height)
        except (UnidentifiedImageError, OSError, SyntaxError) as exc:
            raise ValueError("invalid_image_bytes") from exc

    def upload(self, content: bytes):
        meta, display_content, original_size = self._inspect(content)
        image_id, original_id, display_id = (str(uuid4()) for _ in range(3))
        created_at = utc_now()
        original_rel = self.files.write(content, meta.extension)
        try:
            display_rel = self.files.write(display_content, ".png")
        except Exception:
            self.files.remove(original_rel)
            raise
        original = {"asset_id": original_id, "role": "original", "relative_path": original_rel,
                    "sha256": hashlib.sha256(content).hexdigest(), "mime_type": meta.mime_type,
                    "byte_size": len(content), "width": original_size[0], "height": original_size[1],
                    "created_at": created_at}
        display = {"asset_id": display_id, "role": "display", "relative_path": display_rel,
                   "sha256": hashlib.sha256(display_content).hexdigest(), "mime_type": "image/png",
                   "byte_size": len(display_content), "width": meta.width, "height": meta.height,
                   "created_at": created_at}
        image = {"image_id": image_id, "original_asset_id": original_id, "display_asset_id": display_id,
                 "exif_orientation": meta.orientation, "display_width": meta.width,
                 "display_height": meta.height, "created_at": created_at}
        try:
            self.database.insert_image(original, display, image)
        except Exception:
            self.files.remove(original_rel)
            self.files.remove(display_rel)
            raise
        return self._dto(image_id, meta.width, meta.height, created_at)

    @staticmethod
    def _dto(image_id, width, height, created_at):
        return {"image_id": image_id, "origin": "local_upload", "image_index": 0,
                "image_role": "upload", "width": width, "height": height,
                "asset_url": f"/api/v1/images/{image_id}/asset", "created_at": created_at}

    def list_images(self, origin=None):
        if origin not in (None, "local_upload", "crawler"):
            raise ValueError("invalid_origin")
        return [self._dto(r["image_id"], r["width"], r["height"], r["created_at"]) |
                {"origin": r["origin"], "image_role": r["image_role"], "image_index": r["image_index"],
                 "annotated":bool(r["annotated"]),"reviewed":bool(r["reviewed_at"]),
                 "archived":bool(r["archived_at"]),
                 **({"product_id":r["product_id"],"product_title":r["product_title"],
                     "product_url":r["product_url"],"store_name":r["store_name"],
                     "ledger_state":r["ledger_state"],"warning_code":r["warning_code"],
                     "product_image_count":r["product_image_count"]} if r["product_id"] else {})}
                for r in self.database.list_images(origin)]

    def get_asset(self, image_id, role):
        try:
            UUID(image_id)
        except (ValueError, TypeError, AttributeError):
            return None
        item = self.database.image_asset(image_id, role)
        if item is None:
            return None
        path = self.files.resolve(item["relative_path"])
        if not path.is_file():
            return None
        return path, item["mime_type"], item["sha256"]
