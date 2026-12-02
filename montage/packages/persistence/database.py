"""SQLite connection and repository adapter. Schema changes run through Alembic."""
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Optional


def migrate(db_path: Path) -> None:
    from alembic import command
    from alembic.config import Config

    db_path.parent.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).resolve().parents[2]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "packages" / "persistence" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", "sqlite:///" + db_path.resolve().as_posix())
    command.upgrade(cfg, "head")


class Database:
    def __init__(self, db_path: Path):
        self.path = db_path
        migrate(db_path)

    def connect(self):
        conn = sqlite3.connect(str(self.path), timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=10000")
        return conn

    def insert_image(self, original: dict, display: dict, image: dict) -> None:
        with closing(self.connect()) as conn:
            with conn:
                for asset in (original, display):
                    conn.execute("""INSERT INTO file_asset(asset_id,role,relative_path,sha256,mime_type,byte_size,width,height,created_at)
                                    VALUES(:asset_id,:role,:relative_path,:sha256,:mime_type,:byte_size,:width,:height,:created_at)""", asset)
                conn.execute("""INSERT INTO source_image(image_id,product_id,origin,image_role,image_index,source_url,
                                original_asset_id,display_asset_id,exif_orientation,display_width,display_height,created_at)
                                VALUES(:image_id,NULL,'local_upload','upload',0,NULL,:original_asset_id,:display_asset_id,
                                :exif_orientation,:display_width,:display_height,:created_at)""", image)

    def list_images(self, origin: Optional[str] = None):
        sql = """SELECT i.image_id,i.product_id,i.origin,i.image_role,i.image_index,i.display_width AS width,
                 i.display_height AS height,i.created_at,i.reviewed_at,i.archived_at,p.title AS product_title,
                 p.source_url AS product_url,p.ledger_state,
                 CASE WHEN p.ledger_state='complete' THEN NULL ELSE p.warning_code END AS warning_code,
                 s.display_name AS store_name,
                 EXISTS(SELECT 1 FROM region_asset marked WHERE marked.image_id=i.image_id
                  AND marked.deleted_at IS NULL) AS annotated,
                 (SELECT COUNT(*) FROM source_image all_images WHERE all_images.product_id=i.product_id
                  AND all_images.deleted_at IS NULL) AS product_image_count
                 FROM source_image i LEFT JOIN source_product p ON p.product_id=i.product_id
                 LEFT JOIN collection_source s ON s.platform_id=p.platform_id
                   AND s.platform_source_key=p.platform_source_key AND s.source_kind='shop'
                   AND s.deleted_at IS NULL WHERE i.deleted_at IS NULL"""
        args = ()
        if origin:
            sql += " AND i.origin=?"
            args = (origin,)
        sql += " ORDER BY i.created_at DESC,i.image_id DESC"
        with closing(self.connect()) as conn:
            return [dict(row) for row in conn.execute(sql, args)]

    def image_asset(self, image_id: str, role: str):
        col = "display_asset_id" if role == "display" else "original_asset_id"
        with closing(self.connect()) as conn:
            row = conn.execute("""SELECT i.image_id,a.relative_path,a.mime_type,a.sha256,a.byte_size
                FROM source_image i JOIN file_asset a ON a.asset_id=i.""" + col + " WHERE i.image_id=? AND i.deleted_at IS NULL AND a.missing_at IS NULL", (image_id,)).fetchone()
            return dict(row) if row else None

    def dashboard(self):
        with closing(self.connect()) as conn:
            inbox = conn.execute("""SELECT COUNT(*) FROM source_image i WHERE i.deleted_at IS NULL
                AND i.archived_at IS NULL AND i.reviewed_at IS NULL""").fetchone()[0]
            library = conn.execute("""SELECT (SELECT COUNT(*) FROM region_asset WHERE deleted_at IS NULL)
                + (SELECT COUNT(*) FROM base_asset WHERE kind='template' AND deleted_at IS NULL)""").fetchone()[0]
            tasks = conn.execute("SELECT COUNT(*) FROM design_task WHERE archived_at IS NULL").fetchone()[0]
        return {"inbox_images": inbox, "library_assets": library, "active_tasks": tasks}
