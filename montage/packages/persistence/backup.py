"""Portable, verified backup and new-directory restore for local records."""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

FORMAT_VERSION = 2
from montage.packages.domain.version import APP_VERSION
MAX_ENTRIES = 200_000
MAX_UNCOMPRESSED = 32 * 1024 ** 3
MAX_ENTRY = 4 * 1024 ** 3
MAX_RATIO = 1000
COUNT_TABLES = ("collection_source", "source_product", "source_image", "region_asset",
                "design_task", "design_version")


def _fs_path(path):
    """Keep restored asset paths usable inside long Windows user profiles."""
    path = Path(path)
    value = str(path)
    return Path("\\\\?\\" + value) if os.name == "nt" and len(value) >= 180 and not value.startswith("\\\\?\\") else path


def _digest(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_path(name):
    if not isinstance(name, str) or not name or "\\" in name or name.startswith("/") or ":" in name:
        raise ValueError("BACKUP_UNSAFE_PATH")
    parts = PurePosixPath(name).parts
    if any(part in ("", ".", "..") for part in parts) or name != "/".join(parts):
        raise ValueError("BACKUP_UNSAFE_PATH")
    if name not in ("manifest.json", "montage.sqlite3") and not (
            len(parts) == 2 and parts[0] == "assets" and
            re.fullmatch(r"[0-9a-f]{32}\.[A-Za-z0-9]{1,10}", parts[1])):
        raise ValueError("BACKUP_UNEXPECTED_PATH")
    return name


def _db_check(db_path):
    with closing(sqlite3.connect(str(db_path))) as conn:
        conn.execute("PRAGMA query_only=ON")
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("BACKUP_DB_CORRUPT")
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("BACKUP_DB_FOREIGN_KEY")
        counts = {}
        for table in COUNT_TABLES:
            try:
                counts[table] = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            except sqlite3.OperationalError:
                counts[table] = 0
        schema = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        return schema, counts


def _check_restorable_schema(schema):
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from montage.packages.persistence.upgrade import schema_head
    root = Path(__file__).resolve().parents[2]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "packages" / "persistence" / "migrations"))
    script = ScriptDirectory.from_config(cfg)
    if schema == schema_head():
        return
    try:
        list(script.iterate_revisions(schema_head(), schema))
    except Exception as exc:
        raise ValueError("BACKUP_SCHEMA_TOO_NEW_OR_UNKNOWN") from exc


def _required_assets(conn):
    queries = (
        "SELECT original_asset_id FROM source_image WHERE deleted_at IS NULL",
        "SELECT display_asset_id FROM source_image WHERE deleted_at IS NULL",
        "SELECT material_asset_id FROM source_image WHERE material_asset_id IS NOT NULL",
        "SELECT template_asset_id FROM base_asset WHERE kind='template' AND deleted_at IS NULL",
        "SELECT back_template_asset_id FROM base_asset WHERE kind='template' AND deleted_at IS NULL",
        """SELECT b.template_asset_id FROM base_asset b JOIN design_task t
            ON t.base_asset_id=b.base_asset_id OR t.back_base_asset_id=b.base_asset_id
            WHERE t.archived_at IS NULL AND b.kind='template'""",
        """SELECT b.back_template_asset_id FROM base_asset b JOIN design_task t
            ON t.base_asset_id=b.base_asset_id OR t.back_base_asset_id=b.base_asset_id
            WHERE t.archived_at IS NULL AND b.kind='template'""",
        "SELECT prepared_asset_id FROM design_task WHERE archived_at IS NULL AND prepared_asset_id IS NOT NULL",
        "SELECT image_asset_id FROM design_version",
    )
    ids = set()
    for query in queries:
        try:
            ids.update(row[0] for row in conn.execute(query) if row[0])
        except sqlite3.OperationalError:
            pass
    # Include every persisted foreign-key reference, including future result
    # layers and soft-deleted rows that must survive a round trip.
    for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'"):
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table):
            continue
        for foreign_key in conn.execute(f"PRAGMA foreign_key_list({table})"):
            if foreign_key[2] == "file_asset":
                column = foreign_key[3]
                if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", column):
                    ids.update(row[0] for row in conn.execute(
                        f"SELECT DISTINCT {column} FROM {table} WHERE {column} IS NOT NULL"))
    return ids


def export_data_snapshot(data_root: Path, destination: Path) -> dict:
    """Snapshot DB with SQLite's backup API and verify the finished archive."""
    data_root, destination = Path(data_root).resolve(), Path(destination).resolve()
    if destination.is_relative_to(data_root):
        raise ValueError("BACKUP_DESTINATION_INSIDE_DATA")
    source_db = data_root / "montage.sqlite3"
    if not source_db.is_file():
        raise FileNotFoundError(source_db)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="montage-backup-") as temp_name:
        snapshot = Path(temp_name) / "montage.sqlite3"
        with closing(sqlite3.connect(str(source_db))) as source, closing(sqlite3.connect(str(snapshot))) as target:
            source.backup(target)
        schema, counts = _db_check(snapshot)
        with closing(sqlite3.connect(str(snapshot))) as conn:
            required = _required_assets(conn)
            assets = {row[0]: (row[1], row[2]) for row in conn.execute(
                "SELECT asset_id,relative_path,role FROM file_asset")}
        files = [(snapshot, "montage.sqlite3", "database")]
        selected = set()
        for asset_id, (relative, role) in sorted(assets.items()):
            _safe_path(relative)
            path = data_root / relative
            if path.is_symlink():
                raise ValueError("BACKUP_SYMLINK_ASSET")
            if asset_id in required and not path.is_file():
                raise ValueError(f"BACKUP_REQUIRED_ASSET_MISSING:{asset_id}")
            if not path.is_file() or asset_id not in required:
                continue
            if relative not in selected:
                selected.add(relative)
                files.append((path, relative, role))
        files.sort(key=lambda item: item[1])
        manifest = {"format_version": FORMAT_VERSION,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "app_version": APP_VERSION, "schema_version": schema,
                    "db_counts": counts,
                    "files": [{"path": name, "size": path.stat().st_size,
                               "sha256": _digest(path), "role": role}
                              for path, name, role in files]}
        partial = destination.with_name(destination.name + ".partial")
        try:
            with zipfile.ZipFile(partial, "w", compression=zipfile.ZIP_DEFLATED,
                                 allowZip64=True) as archive:
                for path, name, _ in files:
                    expected = next(item["sha256"] for item in manifest["files"] if item["path"] == name)
                    if _digest(path) != expected:
                        raise ValueError("BACKUP_SOURCE_CHANGED")
                    archive.write(path, name)
                archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False,
                    sort_keys=True, separators=(",", ":")))
            validate_backup(partial)
            os.replace(partial, destination)
            return manifest
        finally:
            partial.unlink(missing_ok=True)


def validate_backup(archive_path: Path) -> dict:
    """Limit extraction, reject hostile paths, and check all hashes and DB keys."""
    archive_path = Path(archive_path).resolve()
    with tempfile.TemporaryDirectory(prefix="montage-validate-") as temp_name:
        temp = Path(temp_name)
        with zipfile.ZipFile(archive_path) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ENTRIES:
                raise ValueError("BACKUP_TOO_MANY_ENTRIES")
            seen, total = set(), 0
            for entry in entries:
                name = _safe_path(entry.filename)
                folded = name.casefold()
                if folded in seen:
                    raise ValueError("BACKUP_DUPLICATE_PATH")
                seen.add(folded)
                if entry.is_dir() or (entry.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ValueError("BACKUP_LINK_OR_DIRECTORY")
                total += entry.file_size
                if entry.file_size > MAX_ENTRY or total > MAX_UNCOMPRESSED:
                    raise ValueError("BACKUP_TOO_LARGE")
                if entry.file_size and entry.file_size / max(entry.compress_size, 1) > MAX_RATIO:
                    raise ValueError("BACKUP_COMPRESSION_RATIO")
            if "manifest.json" not in seen or "montage.sqlite3" not in seen:
                raise ValueError("BACKUP_MANIFEST_MISSING")
            if archive.getinfo("manifest.json").file_size > 10 * 1024 * 1024:
                raise ValueError("BACKUP_MANIFEST_TOO_LARGE")
            manifest = json.loads(archive.read("manifest.json"))
            if not isinstance(manifest, dict) or manifest.get("format_version") not in (1, FORMAT_VERSION):
                raise ValueError("BACKUP_FORMAT_UNSUPPORTED")
            expected = manifest.get("files")
            if not isinstance(expected, list) or len(expected) != len(entries) - 1:
                raise ValueError("BACKUP_MANIFEST_MISMATCH")
            by_name = {}
            for item in expected:
                name = _safe_path(item["path"])
                if name in by_name or name.casefold() not in seen:
                    raise ValueError("BACKUP_MANIFEST_MISMATCH")
                if manifest["format_version"] == 1:
                    item["size"] = item.pop("bytes")
                    item["role"] = "database" if name == "montage.sqlite3" else "asset"
                by_name[name] = item
            for entry in entries:
                if entry.filename == "manifest.json":
                    continue
                item = by_name.get(entry.filename)
                if not item or item["size"] != entry.file_size:
                    raise ValueError("BACKUP_MANIFEST_MISMATCH")
                target = temp / entry.filename
                target.parent.mkdir(parents=True, exist_ok=True)
                digest = hashlib.sha256()
                with archive.open(entry) as source, target.open("xb") as output:
                    for chunk in iter(lambda: source.read(1024 * 1024), b""):
                        output.write(chunk)
                        digest.update(chunk)
                if digest.hexdigest() != item["sha256"]:
                    raise ValueError("BACKUP_SHA_MISMATCH")
        schema, counts = _db_check(temp / "montage.sqlite3")
        _check_restorable_schema(schema)
        if manifest["format_version"] == 1:
            manifest["schema_version"] = schema
            manifest["db_counts"] = counts
            manifest["app_version"] = "legacy"
        elif schema != manifest.get("schema_version") or counts != manifest.get("db_counts"):
            raise ValueError("BACKUP_DATABASE_MISMATCH")
        with closing(sqlite3.connect(str(temp / "montage.sqlite3"))) as conn:
            required = _required_assets(conn)
            assets = {row[0]: row[1] for row in conn.execute(
                "SELECT asset_id,relative_path FROM file_asset")}
        if any(assets.get(asset_id) not in by_name for asset_id in required):
            raise ValueError("BACKUP_REQUIRED_ASSET_MISSING")
        return {"manifest": manifest, "archive_sha256": _digest(archive_path),
                "size_bytes": archive_path.stat().st_size}


def restore_to_directory(archive_path: Path, destination: Path, expected_sha256: str) -> dict:
    """Restore to an empty new root; active data remains untouched."""
    archive_path, destination = Path(archive_path).resolve(), _fs_path(Path(destination).resolve())
    checked = validate_backup(archive_path)
    if checked["archive_sha256"] != expected_sha256:
        raise ValueError("BACKUP_CHANGED_SINCE_VALIDATION")
    if destination.exists():
        raise ValueError("RESTORE_DESTINATION_EXISTS")
    staging = destination.with_name(destination.name + ".partial")
    if staging.exists():
        raise ValueError("RESTORE_STAGING_EXISTS")
    try:
        staging.mkdir(parents=True)
        with zipfile.ZipFile(archive_path) as archive:
            for item in checked["manifest"]["files"]:
                name = _safe_path(item["path"])
                path = staging / name
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(name) as source, path.open("xb") as target:
                    shutil.copyfileobj(source, target, 1024 * 1024)
                if _digest(path) != item["sha256"]:
                    raise ValueError("RESTORE_SHA_MISMATCH")
        _db_check(staging / "montage.sqlite3")
        os.replace(staging, destination)
        return checked["manifest"]
    finally:
        if staging.exists():
            shutil.rmtree(staging)
