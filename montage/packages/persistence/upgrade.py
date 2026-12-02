"""Migration gate: snapshot and check existing data before any schema upgrade."""
import os
import shutil
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from alembic.config import Config
from alembic.script import ScriptDirectory

from montage.packages.persistence.database import migrate


def schema_head():
    root = Path(__file__).resolve().parents[2]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "packages" / "persistence" / "migrations"))
    return ScriptDirectory.from_config(cfg).get_current_head()


def _sqlite_path(path):
    value = str(path)
    return "\\\\?\\" + value if os.name == "nt" and len(value) >= 240 else value


def current_schema(path):
    if not path.is_file():
        return None
    with closing(sqlite3.connect(_sqlite_path(path))) as conn:
        try:
            row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
        except sqlite3.OperationalError:
            return None
        return row[0] if row else None


def check_database(path):
    with closing(sqlite3.connect(_sqlite_path(path))) as conn:
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("DATABASE_INTEGRITY_FAILED")
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("DATABASE_FOREIGN_KEY_FAILED")


def _repair_empty_unversioned(db: Path, head: str):
    """Recover an interrupted first install only if it contains no user rows."""
    known_tables = {
        "ai_config", "ai_role_default", "alembic_version", "audit_event", "base_asset",
        "base_preparation", "collection_import_candidate", "collection_job",
        "collection_source", "crawl_schedule", "design_task", "design_version",
        "file_asset", "generation_job", "generation_preview", "idempotency_record",
        "job_event", "placement", "placement_symmetry", "platform_session",
        "provider_config", "refine_region", "region_asset", "source_image",
        "source_image_failure", "source_product",
    }
    with closing(sqlite3.connect(_sqlite_path(db))) as conn:
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        if tables and (not {"file_asset", "alembic_version"} <= tables or not tables <= known_tables):
            raise RuntimeError("DATABASE_SCHEMA_UNKNOWN")
        for table in tables:
            if conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]:
                raise RuntimeError("DATABASE_SCHEMA_UNKNOWN")
    check_database(db)
    required = db.stat().st_size * 2 + 512 * 1024 * 1024
    if shutil.disk_usage(db.parent).free < required:
        raise RuntimeError("MIGRATION_DISK_SPACE_LOW")
    snapshot_dir = db.parent / "db" / "pre-migration"
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    snapshot = snapshot_dir / f"unversioned-{uuid4().hex}.sqlite3"
    with closing(sqlite3.connect(_sqlite_path(db))) as source, closing(sqlite3.connect(_sqlite_path(snapshot))) as target:
        source.backup(target)
    check_database(snapshot)
    db.unlink()
    for suffix in ("-wal", "-shm"):
        Path(str(db) + suffix).unlink(missing_ok=True)
    try:
        migrate(db)
        check_database(db)
        if current_schema(db) != head:
            raise RuntimeError("MIGRATION_VERSION_MISMATCH")
    except Exception:
        shutil.copy2(snapshot, db)
        raise
    return {"from": None, "to": head, "snapshot": str(snapshot)}


def upgrade_data(data_root: Path):
    data_root = Path(data_root).resolve()
    db = data_root / "montage.sqlite3"
    head, old = schema_head(), current_schema(db)
    if not db.exists():
        migrate(db)
        check_database(db)
        return {"from": None, "to": head, "snapshot": None}
    if old == head:
        check_database(db)
        return {"from": old, "to": head, "snapshot": None}
    if old is None:
        return _repair_empty_unversioned(db, head)
    # Alembic's revision graph decides ancestry; a newer or unknown schema is
    # never opened by an older application.
    root = Path(__file__).resolve().parents[2]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "packages" / "persistence" / "migrations"))
    script = ScriptDirectory.from_config(cfg)
    try:
        ancestors = {item.revision for item in script.iterate_revisions(head, old)}
    except Exception as exc:
        raise RuntimeError("APPLICATION_UPGRADE_REQUIRED") from exc
    if old == head or not ancestors:
        raise RuntimeError("APPLICATION_UPGRADE_REQUIRED")
    required = db.stat().st_size * 2 + 512 * 1024 * 1024
    if shutil.disk_usage(data_root).free < required:
        raise RuntimeError("MIGRATION_DISK_SPACE_LOW")
    snapshot_dir = data_root / "db" / "pre-migration"
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    snapshot = snapshot_dir / f"{stamp}-{old[:4]}-to-{head[:4]}.sqlite3"
    with closing(sqlite3.connect(_sqlite_path(db))) as source, closing(sqlite3.connect(_sqlite_path(snapshot))) as target:
        source.backup(target)
    check_database(snapshot)
    try:
        migrate(db)
        check_database(db)
        if current_schema(db) != head:
            raise RuntimeError("MIGRATION_VERSION_MISMATCH")
    except Exception:
        # Copying the verified snapshot is safe here because the launcher has
        # not started the API or its writers yet.
        pending = db.with_suffix(".rollback")
        shutil.copy2(snapshot, pending)
        os.replace(pending, db)
        for suffix in ("-wal", "-shm"):
            (Path(str(db) + suffix)).unlink(missing_ok=True)
        raise
    return {"from": old, "to": head, "snapshot": str(snapshot)}
