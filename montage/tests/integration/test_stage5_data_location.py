"""Installer-selected program/data paths and safe data relocation."""
import io
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from PIL import Image

from montage.apps.launcher.main import default_data_root, follow_active_root
from montage.packages.application.media import MediaService
from montage.packages.persistence.database import Database
from montage.packages.persistence.files import FileStore
from montage.packages.persistence.relocate import prepare_data_root


def _source(root):
    root.mkdir(parents=True)
    db = Database(root / "montage.sqlite3")
    output = io.BytesIO()
    Image.new("RGB", (40, 40), "#748a93").save(output, format="PNG")
    MediaService(db, FileStore(root)).upload(output.getvalue())
    profile = root.parent / "BrowserProfiles" / "Taobao"
    profile.mkdir(parents=True)
    (profile / "profile.marker").write_text("local browser profile", encoding="utf-8")


def test_selected_data_copy_keeps_records_assets_and_old_root_without_login_profile(tmp_path):
    old = tmp_path / "old" / "Data"
    selected = tmp_path / "new" / "Data"
    program = tmp_path / "program" / "Montage"
    _source(old)
    (old / "crawler_profiles").mkdir()
    (old / "crawler_profiles" / "cookie.txt").write_text("legacy private data")
    result = prepare_data_root(old, selected, program)
    assert result == "copied"
    assert (old / "montage.sqlite3").is_file()
    assert not (selected / "BrowserProfiles" / "Taobao").exists()
    assert not (selected / "crawler_profiles").exists()
    assert (old / "crawler_profiles" / "cookie.txt").is_file()
    assert (old.parent / "BrowserProfiles" / "Taobao" / "profile.marker").is_file()
    with closing(sqlite3.connect(str(old / "montage.sqlite3"))) as before, closing(
            sqlite3.connect(str(selected / "montage.sqlite3"))) as after:
        assert before.execute("SELECT COUNT(*) FROM source_image").fetchone()[0] == 1
        assert after.execute("SELECT COUNT(*) FROM source_image").fetchone()[0] == 1
        assets = [row[0] for row in after.execute("SELECT relative_path FROM file_asset")]
    assert assets and all((old / item).read_bytes() == (selected / item).read_bytes() for item in assets)
    assert prepare_data_root(old, selected, program) == "existing"


def test_selected_data_accepts_same_or_nested_program_location(tmp_path):
    old = tmp_path / "old" / "Data"
    _source(old)
    program = tmp_path / "app"
    assert prepare_data_root(old, program, program) == "copied"
    assert (program / "UserData" / "montage.sqlite3").is_file()
    assert not (program / "UserData" / "BrowserProfiles" / "Taobao").exists()
    assert prepare_data_root(old, program, program) == "existing"
    nested = tmp_path / "other-app" / "Data"
    assert prepare_data_root(old, nested, nested.parent) == "copied"
    assert (nested / "montage.sqlite3").is_file()
    parent = tmp_path / "parent"
    assert prepare_data_root(old, parent, parent / "app") == "copied"
    assert (parent / "UserData" / "montage.sqlite3").is_file()
    nested_program = tmp_path / "nested-parent" / "UserData" / "Program"
    assert prepare_data_root(old, nested_program.parent.parent, nested_program) == "copied"
    assert (nested_program.parent.parent / "UserData" / "UserData" / "montage.sqlite3").is_file()
    internal_target = tmp_path / "internal-app" / "_internal" / "PrivateData"
    assert prepare_data_root(old, internal_target, internal_target.parent.parent) == "copied"
    assert (internal_target.parent.parent / "UserData" / "montage.sqlite3").is_file()


def test_moving_parent_data_root_does_not_copy_installed_program(tmp_path):
    old = tmp_path / "old-root"
    _source(old)
    program = old / "MontageProgram"
    (program / "_internal").mkdir(parents=True)
    (program / "MontageLauncher.exe").write_bytes(b"program")
    (program / "_internal" / "runtime.dll").write_bytes(b"runtime")
    assert prepare_data_root(old, old, program) == "copied"
    selected = old / "UserData"
    assert (selected / "montage.sqlite3").is_file()
    assert not (selected / "MontageProgram").exists()


def test_selected_data_rejects_nonempty_target(tmp_path):
    old = tmp_path / "old" / "Data"
    old.mkdir(parents=True)
    program = tmp_path / "app"
    occupied = tmp_path / "occupied"
    occupied.mkdir()
    (occupied / "unrelated.txt").write_text("keep", encoding="utf-8")
    with pytest.raises(ValueError, match="DATA_DESTINATION_NOT_EMPTY"):
        prepare_data_root(old, occupied, program)
    assert (occupied / "unrelated.txt").read_text() == "keep"


def test_configured_data_root_follows_restore_chain(tmp_path, monkeypatch):
    import winreg
    selected = tmp_path / "chosen" / "Data"
    first = tmp_path / "chosen" / "Restored-1"
    second = tmp_path / "chosen" / "Restored-2"
    for path in (selected, first, second):
        path.mkdir(parents=True)
        (path / "montage.sqlite3").write_bytes(b"test-db")
    (selected / "montage-active-root.json").write_text(json.dumps({"path": str(first)}), encoding="utf-8")
    (first / "montage-active-root.json").write_text(json.dumps({"path": str(second)}), encoding="utf-8")
    class Key:
        def __enter__(self): return self
        def __exit__(self, *_): return None
    monkeypatch.setattr(winreg, "OpenKey", lambda *_: Key())
    monkeypatch.setattr(winreg, "QueryValueEx", lambda *_: (str(selected), 1))
    assert default_data_root() == second.resolve()
    (second / "montage-active-root.json").write_text(json.dumps({"path": str(selected)}), encoding="utf-8")
    assert follow_active_root(selected) in (selected.resolve(), first.resolve(), second.resolve())
