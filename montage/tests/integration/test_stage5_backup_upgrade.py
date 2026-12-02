"""Stage 5 backup integrity and migration rollback gates."""
import io
import json
import os
import sqlite3
import zipfile
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from montage.apps.api.main import create_app
from montage.apps.launcher.main import default_data_root
from montage.packages.application.media import MediaService
from montage.packages.persistence.backup import (
    export_data_snapshot, restore_to_directory, validate_backup)
from montage.packages.persistence.database import Database
from montage.packages.persistence.files import FileStore
from montage.packages.persistence.upgrade import upgrade_data


def _sample_data(root):
    db = Database(root / "montage.sqlite3")
    image = Image.new("RGB", (48, 48), "#cadaca")
    output = io.BytesIO()
    image.save(output, format="PNG")
    MediaService(db, FileStore(root)).upload(output.getvalue())
    (root / "credentials.txt").write_text("private")
    (root / "legacy_browser_profile").mkdir()
    (root / "legacy_browser_profile" / "cookie.txt").write_text("private")


def test_round_trip_and_excluded_secrets(tmp_path):
    root, destination = tmp_path / "data", tmp_path / "portable.montage-backup"
    root.mkdir()
    _sample_data(root)
    manifest = export_data_snapshot(root, destination)
    checked = validate_backup(destination)
    assert manifest["format_version"] == 2
    assert checked["manifest"]["db_counts"]["source_image"] == 1
    with zipfile.ZipFile(destination) as archive:
        names = archive.namelist()
    assert not any("cookie" in name or "credential" in name for name in names)
    restored = tmp_path / "restored"
    restore_to_directory(destination, restored, checked["archive_sha256"])
    assert (restored / "montage.sqlite3").is_file()
    for item in manifest["files"]:
        if item["path"].startswith("assets/"):
            assert (restored / item["path"]).read_bytes() == (root / item["path"]).read_bytes()
    with pytest.raises(ValueError, match="RESTORE_DESTINATION_EXISTS"):
        restore_to_directory(destination, restored, checked["archive_sha256"])


def test_backup_keeps_soft_deleted_image_and_paired_templates(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    _sample_data(root)
    create_app(root, 8765, "backup-bootstrap")
    with closing(sqlite3.connect(str(root / "montage.sqlite3"))) as conn, conn:
        conn.execute("UPDATE source_image SET deleted_at='2026-12-01T00:00:00Z'")
        expected = {row[0] for row in conn.execute(
            "SELECT relative_path FROM file_asset WHERE asset_id IN "
            "(SELECT original_asset_id FROM source_image UNION SELECT display_asset_id FROM source_image "
            "UNION SELECT template_asset_id FROM base_asset WHERE kind='template' "
            "UNION SELECT back_template_asset_id FROM base_asset WHERE kind='template')")}
        assert conn.execute("SELECT COUNT(*) FROM base_asset WHERE kind='template' AND deleted_at IS NULL").fetchone()[0] == 19
    archive = tmp_path / "complete.montage-backup"
    manifest = export_data_snapshot(root, archive)
    included = {item["path"] for item in manifest["files"]}
    assert expected <= included
    assert validate_backup(archive)["manifest"]["db_counts"]["source_image"] == 1


def test_rejects_tampered_manifest_and_unsafe_paths(tmp_path):
    root, backup = tmp_path / "data", tmp_path / "good.montage-backup"
    root.mkdir()
    _sample_data(root)
    export_data_snapshot(root, backup)
    bad = tmp_path / "tampered.montage-backup"
    with zipfile.ZipFile(backup) as source, zipfile.ZipFile(bad, "w") as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "montage.sqlite3":
                data += b"tampered"
            target.writestr(item.filename, data)
    with pytest.raises(ValueError, match="BACKUP_MANIFEST_MISMATCH"):
        validate_backup(bad)
    unsafe = tmp_path / "unsafe.montage-backup"
    with zipfile.ZipFile(backup) as source, zipfile.ZipFile(unsafe, "w") as target:
        for item in source.infolist():
            target.writestr(item.filename, source.read(item.filename))
        target.writestr("../escape.txt", "bad")
    with pytest.raises(ValueError, match="BACKUP_UNSAFE_PATH"):
        validate_backup(unsafe)
    duplicate = tmp_path / "duplicate.montage-backup"
    with zipfile.ZipFile(backup) as source, zipfile.ZipFile(duplicate, "w") as target:
        for item in source.infolist():
            target.writestr(item.filename, source.read(item.filename))
        with pytest.warns(UserWarning, match="Duplicate name"):
            target.writestr("manifest.json", source.read("manifest.json"))
    with pytest.raises(ValueError, match="BACKUP_DUPLICATE_PATH"):
        validate_backup(duplicate)


def test_upgrade_snapshots_old_schema(tmp_path):
    from alembic import command
    from alembic.config import Config
    root = Path(__file__).resolve().parents[2]
    data = tmp_path / "old"
    data.mkdir()
    db = data / "montage.sqlite3"
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "packages" / "persistence" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", "sqlite:///" + db.resolve().as_posix())
    command.upgrade(cfg, "0011_permanent_material")
    result = upgrade_data(data)
    assert result["from"] == "0011_permanent_material"
    assert result["to"] == "0012_template_back_assets"
    assert Path(result["snapshot"]).is_file()
    with sqlite3.connect(str(db)) as conn:
        assert conn.execute("SELECT version_num FROM alembic_version").fetchone()[0] == result["to"]


def test_upgrade_failure_restores_original_database(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from montage.packages.persistence import upgrade
    root = Path(__file__).resolve().parents[2]
    data = tmp_path / "old"
    data.mkdir()
    db = data / "montage.sqlite3"
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "packages" / "persistence" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", "sqlite:///" + db.resolve().as_posix())
    command.upgrade(cfg, "0011_permanent_material")
    def broken_migration(_path):
        with closing(sqlite3.connect(str(db))) as conn, conn:
            conn.execute("CREATE TABLE unfinished_upgrade(marker TEXT)")
        raise RuntimeError("INJECTED_MIGRATION_FAILURE")
    monkeypatch.setattr(upgrade, "migrate", broken_migration)
    with pytest.raises(RuntimeError, match="INJECTED_MIGRATION_FAILURE"):
        upgrade_data(data)
    assert upgrade.current_schema(db) == "0011_permanent_material"
    with sqlite3.connect(str(db)) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not conn.execute("SELECT name FROM sqlite_master WHERE name='unfinished_upgrade'").fetchone()
    assert list((data / "db" / "pre-migration").glob("*.sqlite3"))


def test_upgrade_rejects_newer_schema_and_insufficient_space(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from montage.packages.persistence import upgrade
    root = Path(__file__).resolve().parents[2]
    data = tmp_path / "old"
    data.mkdir()
    db = data / "montage.sqlite3"
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "packages" / "persistence" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", "sqlite:///" + db.resolve().as_posix())
    command.upgrade(cfg, "0011_permanent_material")
    monkeypatch.setattr(upgrade.shutil, "disk_usage", lambda _path: SimpleNamespace(free=0))
    with pytest.raises(RuntimeError, match="MIGRATION_DISK_SPACE_LOW"):
        upgrade_data(data)
    assert upgrade.current_schema(db) == "0011_permanent_material"
    with closing(sqlite3.connect(str(db))) as conn, conn:
        conn.execute("UPDATE alembic_version SET version_num='future_unknown_revision'")
    with pytest.raises(RuntimeError, match="APPLICATION_UPGRADE_REQUIRED"):
        upgrade_data(data)


def test_interrupted_first_install_repairs_only_empty_database(tmp_path):
    data = tmp_path / "interrupted"
    data.mkdir()
    db = data / "montage.sqlite3"
    with closing(sqlite3.connect(str(db))) as conn, conn:
        conn.execute("CREATE TABLE alembic_version (version_num TEXT)")
        conn.execute("CREATE TABLE file_asset (asset_id TEXT PRIMARY KEY)")
    result = upgrade_data(data)
    assert result["from"] is None
    assert Path(result["snapshot"]).is_file()
    with closing(sqlite3.connect(str(db))) as conn:
        assert conn.execute("SELECT version_num FROM alembic_version").fetchone()[0] == result["to"]
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_interrupted_install_with_existing_rows_is_preserved(tmp_path):
    data = tmp_path / "interrupted"
    data.mkdir()
    db = data / "montage.sqlite3"
    with closing(sqlite3.connect(str(db))) as conn, conn:
        conn.execute("CREATE TABLE alembic_version (version_num TEXT)")
        conn.execute("CREATE TABLE file_asset (asset_id TEXT PRIMARY KEY)")
        conn.execute("INSERT INTO file_asset VALUES ('keep-me')")
    with pytest.raises(RuntimeError, match="DATABASE_SCHEMA_UNKNOWN"):
        upgrade_data(data)
    with closing(sqlite3.connect(str(db))) as conn:
        assert conn.execute("SELECT asset_id FROM file_asset").fetchone()[0] == "keep-me"


def test_backup_api_validates_and_switches_on_next_launch(tmp_path, monkeypatch):
    local = tmp_path / "Local"
    data = local / "Montage" / "Data"
    data.mkdir(parents=True)
    _sample_data(data)
    app = create_app(data, 8765, "backup-bootstrap")
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        auth = client.post("/api/v1/session", json={"bootstrap_nonce": "backup-bootstrap"}).json()["token"]
        headers = {"Authorization": "Bearer " + auth, "Origin": "http://127.0.0.1:8765"}
        exported = client.post("/api/v1/backups/export", headers=headers)
        assert exported.status_code == 200, exported.text
        archive = client.get(exported.json()["download_url"], headers=headers).content
        bad = client.post("/api/v1/backups/validate", headers=headers,
                          files={"file": ("bad.montage-backup", b"bad zip", "application/octet-stream")})
        assert bad.status_code == 422
        validated = client.post("/api/v1/backups/validate", headers=headers,
            files={"file": ("good.montage-backup", archive, "application/octet-stream")})
        assert validated.status_code == 200, validated.text
        details = validated.json()
        assert details["manifest"]["db_counts"]["source_image"] == 1
        restore = client.post("/api/v1/backups/restore", headers=headers, json={
            "validation_id": details["validation_id"], "archive_sha256": details["archive_sha256"],
            "mode": "new", "confirm": True})
        assert restore.status_code == 200, restore.text
        assert restore.json()["restart_required"] is True
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    if os.name == "nt":
        import winreg
        def no_global_montage_key(*_args, **_kwargs):
            raise FileNotFoundError("isolate test from the user's Montage registry setting")
        monkeypatch.setattr(winreg, "OpenKey", no_global_montage_key)
    selected = default_data_root()
    assert selected != data and selected.is_dir()
    with sqlite3.connect(str(selected / "montage.sqlite3")) as conn:
        assert conn.execute("SELECT COUNT(*) FROM source_image").fetchone()[0] == 1


