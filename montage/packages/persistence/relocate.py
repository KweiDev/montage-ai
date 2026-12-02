"""Prepare an installer-selected data root without changing the old data."""
import hashlib
import os
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from montage.apps.launcher.main import follow_active_root
from montage.packages.persistence.upgrade import check_database


def _inside(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _active_source(configured: Path) -> Path:
    configured = configured.resolve()
    if (configured / "montage-active-root.json").is_file():
        return follow_active_root(configured)
    legacy_pointer = configured.parent / "montage-active-root.json"
    if legacy_pointer.is_file():
        try:
            import json
            pointed = Path(json.loads(legacy_pointer.read_text(encoding="utf-8"))["path"]).resolve()
            if pointed.is_dir() and (pointed / "montage.sqlite3").is_file():
                return follow_active_root(pointed)
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return configured


def prepare_data_root(configured_source: Path, destination: Path, program_root: Path) -> str:
    """Copy a user's active data to a new root; switch registry only after success."""
    configured_source, destination, program_root = map(Path,
        (configured_source, destination, program_root))
    if not destination.is_absolute() or not program_root.is_absolute():
        raise ValueError("DATA_PATH_NOT_ABSOLUTE")
    destination, program_root = destination.resolve(), program_root.resolve()
    # A shared selected directory remains possible without mixing database
    # files with the installer's executable payload.
    while _inside(program_root, destination):
        destination = destination / "UserData"
    if _inside(destination, program_root / "_internal"):
        destination = program_root / "UserData"
    source = _active_source(configured_source)
    if destination == source:
        destination.mkdir(parents=True, exist_ok=True)
        return "reused"
    if destination.exists():
        if not destination.is_dir():
            raise ValueError("DATA_PATH_NOT_DIRECTORY")
        if (destination / "montage.sqlite3").is_file():
            check_database(destination / "montage.sqlite3")
            return "existing"
        if any(destination.iterdir()):
            raise ValueError("DATA_DESTINATION_NOT_EMPTY")
    source_db = source / "montage.sqlite3"
    if not source_db.is_file():
        destination.mkdir(parents=True, exist_ok=True)
        return "new"
    if source_db.is_file():
        check_database(source_db)
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = destination.with_name(destination.name + ".montage-install-" + uuid4().hex + ".partial")
    if staging.exists():
        raise ValueError("DATA_STAGING_EXISTS")
    source_files = []
    if source.is_dir():
        for path in source.rglob("*"):
            if _inside(program_root, source) and _inside(path, program_root):
                continue  # Program payload is not user data when the program is nested in the old root.
            relative = path.relative_to(source)
            if relative.parts[:1] == ("crawler_profiles",) or relative.parts[:2] == ("BrowserProfiles", "Taobao"):
                continue  # Legacy login profiles stay in the old directory and are not needed by this version.
            if path.is_symlink():
                raise ValueError("DATA_SYMLINK_UNSUPPORTED")
            if path.is_file() and path.name not in ("montage.sqlite3", "montage.sqlite3-wal",
                                                    "montage.sqlite3-shm", "montage-active-root.json"):
                source_files.append((path, relative))
    required_bytes = sum(path.stat().st_size for path, _ in source_files)
    if source_db.is_file():
        required_bytes += source_db.stat().st_size
    if shutil.disk_usage(destination.parent).free < required_bytes + 512 * 1024 * 1024:
        raise ValueError("DATA_DISK_SPACE_LOW")
    try:
        staging.mkdir()
        for path, relative in source_files:
            target = staging / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            before = _digest(path)
            shutil.copy2(path, target)
            if _digest(path) != before or _digest(target) != before:
                raise ValueError("DATA_COPY_CHANGED")
        if source_db.is_file():
            with closing(sqlite3.connect(str(source_db))) as original, closing(
                    sqlite3.connect(str(staging / "montage.sqlite3"))) as copied:
                original.backup(copied)
            check_database(staging / "montage.sqlite3")
        if destination.exists():
            destination.rmdir()  # Only an empty directory can reach this point.
        os.replace(staging, destination)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    return "copied"
