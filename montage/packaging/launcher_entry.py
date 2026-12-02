"""Packaged Windows entrypoint with a readable startup failure dialog."""
import ctypes
import os
import sys
import tempfile
from pathlib import Path

from montage.apps.launcher.main import main


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--prepare-data":
        error_file = Path(tempfile.gettempdir()) / "montage-install-data-error.txt"
        error_file.unlink(missing_ok=True)
        try:
            from montage.packages.persistence.relocate import prepare_data_root
            prepare_data_root(Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]))
        except Exception as exc:
            code = str(exc) if isinstance(exc, ValueError) else "DATA_PREPARATION_FAILED"
            error_file.write_text(code, encoding="utf-8")
            raise SystemExit(2)
        raise SystemExit(0)
    try:
        main()
    except Exception as exc:
        code = str(exc).split(":", 1)[0]
        messages = {
            "MONTAGE_ALREADY_RUNNING": "Montage 已在运行，请切换到原来的窗口。",
            "APPLICATION_UPGRADE_REQUIRED": "当前数据由更新版本创建，请升级 Montage。",
            "DATABASE_SCHEMA_UNKNOWN": "无法识别当前数据版本，请检查备份。",
            "MIGRATION_DISK_SPACE_LOW": "磁盘可用空间不足，无法安全升级数据。",
            "PACKAGE_MANIFEST_MISSING": "安装文件不完整，请重新安装。",
            "PACKAGE_INTEGRITY_FAILED": "安装文件校验失败，请重新安装。",
            "LOCAL_SERVICE_START_FAILED": "Montage 本地服务未能在 15 秒内启动，请重新打开应用。",
        }
        message = messages.get(code, f"Montage 启动失败：{code}")
        try:
            (Path(tempfile.gettempdir()) / "montage-startup-error.txt").write_text(code, encoding="utf-8")
        except OSError:
            pass
        if os.name == "nt":
            ctypes.windll.user32.MessageBoxW(None, message, "Montage", 0x10)
        else:
            print(message)
        raise SystemExit(1)
