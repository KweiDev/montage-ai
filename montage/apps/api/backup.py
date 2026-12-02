"""Local backup endpoints; archives never contain browser profiles or API keys."""
import hashlib
import json
import os
import sqlite3
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from montage.packages.persistence.backup import (
    export_data_snapshot, restore_to_directory, validate_backup)


class RestoreRequest(BaseModel):
    validation_id: str
    archive_sha256: str
    mode: str
    confirm: bool


class BackupSession:
    def __init__(self, data_root: Path):
        self.data_root = data_root
        self.temp = tempfile.TemporaryDirectory(prefix="montage-backup-api-")
        self.root = Path(self.temp.name)
        self.exports = {}
        self.validations = {}
        self._lock = threading.Lock()
        self.operation = None
        self.restart_required = False

    def begin(self, operation):
        with self._lock:
            if self.operation or self.restart_required:
                raise ValueError("BACKUP_BUSY_OR_RESTART_REQUIRED")
            with sqlite3.connect(str(self.data_root / "montage.sqlite3")) as conn:
                for table in ("generation_job", "base_preparation"):
                    if conn.execute(f"SELECT 1 FROM {table} WHERE status IN ('queued','running') LIMIT 1").fetchone():
                        raise ValueError("BACKUP_ACTIVE_JOB")
            self.operation = operation

    def finish(self):
        with self._lock:
            self.operation = None

    def close(self):
        self.temp.cleanup()


def make_router(data_root: Path, session: BackupSession):
    router = APIRouter(prefix="/api/v1/backups", tags=["backups"])

    @router.post("/export")
    def export():
        backup_id = uuid4().hex
        target = session.root / f"{backup_id}.montage-backup"
        begun = False
        try:
            session.begin("export")
            begun = True
            manifest = export_data_snapshot(data_root, target)
        except (ValueError, OSError, sqlite3.DatabaseError) as exc:
            raise HTTPException(409, {"code": str(exc), "message": "备份未完成，请检查本地文件。"})
        finally:
            if begun:
                session.finish()
        session.exports[backup_id] = target
        return {"backup_id": backup_id, "manifest": manifest,
                "download_url": f"/api/v1/backups/{backup_id}/download"}

    @router.get("/{backup_id}/download")
    def download(backup_id: str):
        path = session.exports.get(backup_id)
        if not path or not path.is_file():
            raise HTTPException(404, {"code": "BACKUP_NOT_FOUND"})
        return FileResponse(path, media_type="application/octet-stream",
                            filename="Montage.montage-backup")

    @router.post("/validate")
    async def validate(file: UploadFile = File(...)):
        validation_id = uuid4().hex
        path = session.root / f"validate-{validation_id}.montage-backup"
        total = 0
        try:
            with path.open("xb") as target:
                while chunk := await file.read(1024 * 1024):
                    total += len(chunk)
                    if total > 32 * 1024 ** 3:
                        raise ValueError("BACKUP_TOO_LARGE")
                    target.write(chunk)
            result = validate_backup(path)
        except (ValueError, OSError, KeyError, TypeError, sqlite3.DatabaseError,
                zipfile.BadZipFile, json.JSONDecodeError) as exc:
            path.unlink(missing_ok=True)
            raise HTTPException(422, {"code": str(exc), "message": "备份校验失败，未更改当前数据。"})
        finally:
            await file.close()
        session.validations[validation_id] = (path, result, time.time() + 1800)
        return {"validation_id": validation_id, **result,
                "options": ["new", "replace"]}

    @router.post("/restore")
    def restore(body: RestoreRequest):
        if body.mode not in ("new", "replace") or not body.confirm:
            raise HTTPException(422, {"code": "RESTORE_CONFIRM_REQUIRED"})
        entry = session.validations.get(body.validation_id)
        if not entry or time.time() > entry[2]:
            raise HTTPException(409, {"code": "BACKUP_VALIDATION_EXPIRED"})
        path, checked, _ = entry
        if body.archive_sha256 != checked["archive_sha256"]:
            raise HTTPException(409, {"code": "BACKUP_CHANGED_SINCE_VALIDATION"})
        restore_id = uuid4().hex
        destination = data_root.parent / f"Montage-Restored-{restore_id}"
        rollback = None
        begun = False
        try:
            session.begin("restore")
            begun = True
            if body.mode == "replace":
                rollback = data_root.parent / f"Montage-before-restore-{restore_id}.montage-backup"
                export_data_snapshot(data_root, rollback)
            manifest = restore_to_directory(path, destination, body.archive_sha256)
            pointer = data_root / "montage-active-root.json"
            pending = pointer.with_suffix(".partial")
            pending.write_text(json.dumps({"path": str(destination)}, ensure_ascii=False), encoding="utf-8")
            os.replace(pending, pointer)
            session.restart_required = True
        except (ValueError, OSError, sqlite3.DatabaseError) as exc:
            raise HTTPException(409, {"code": str(exc), "message": "恢复失败，当前数据未切换。"})
        finally:
            if begun:
                session.finish()
        del session.validations[body.validation_id]
        return {"restored": True, "restart_required": True,
                "mode": body.mode, "db_counts": manifest["db_counts"],
                "rollback_available": bool(rollback),
                "relogin_required": False, "provider_key_required": True}

    return router
