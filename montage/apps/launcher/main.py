"""Single-user launcher with a migration gate and Windows instance lock."""
import argparse
import csv
import ctypes
import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

from montage.apps.api.main import create_app
from montage.packages.persistence.upgrade import upgrade_data


def default_data_root() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    base = (Path(local) if local else Path.home() / "AppData" / "Local") / "Montage"
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Montage") as key:
                selected = winreg.QueryValueEx(key, "DataRoot")[0]
            if isinstance(selected, str) and selected and Path(selected).is_absolute():
                return follow_active_root(Path(selected))
        except (OSError, ValueError):
            pass
    for pointer in (base / "montage-active-root.json", base.parent / "montage-active-root.json"):
        if pointer.is_file():
            try:
                path = Path(json.loads(pointer.read_text(encoding="utf-8"))["path"]).resolve()
                if path.is_dir() and (path / "montage.sqlite3").is_file():
                    return follow_active_root(path)
            except (ValueError, KeyError, OSError):
                pass
    return follow_active_root(base if (base / "montage.sqlite3").is_file() else base / "Data")


def follow_active_root(root: Path) -> Path:
    """Follow restore pointers kept with the configured data, without cycles."""
    current = Path(root).resolve()
    seen = set()
    for _ in range(16):
        if current in seen:
            break
        seen.add(current)
        pointer = current / "montage-active-root.json"
        try:
            next_root = Path(json.loads(pointer.read_text(encoding="utf-8"))["path"]).resolve()
            if not next_root.is_dir() or not (next_root / "montage.sqlite3").is_file():
                break
        except (OSError, ValueError, KeyError, TypeError):
            break
        current = next_root
    return current


def _user_sid():
    if os.name != "nt":
        return str(os.getuid())
    result = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"],
                            capture_output=True, text=True, check=True)
    return next(csv.reader(result.stdout.splitlines()))[1]


class InstanceLock:
    def __init__(self):
        self.handle = None
        self.installer_handle = None

    def __enter__(self):
        if os.name == "nt":
            kernel = ctypes.windll.kernel32
            kernel.CreateMutexW.restype = ctypes.c_void_p
            kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
            kernel.CloseHandle.argtypes = [ctypes.c_void_p]
            self.handle = kernel.CreateMutexW(None, False,
                f"Local\\Montage-{_user_sid()}")
            already_exists = kernel.GetLastError() == 183
            if not self.handle or already_exists:
                if self.handle:
                    kernel.CloseHandle(self.handle)
                raise RuntimeError("MONTAGE_ALREADY_RUNNING")
            self.installer_handle = kernel.CreateMutexW(None, False,
                "Local\\MontageInstallerLock")
            if not self.installer_handle:
                kernel.CloseHandle(self.handle)
                raise RuntimeError("MONTAGE_INSTANCE_LOCK_FAILED")
        return self

    def __exit__(self, *_):
        if self.handle:
            ctypes.windll.kernel32.CloseHandle(self.handle)
        if self.installer_handle:
            ctypes.windll.kernel32.CloseHandle(self.installer_handle)


def verify_release_manifest():
    if not getattr(sys, "frozen", False):
        return
    import hashlib
    root = Path(sys.executable).resolve().parent
    manifest = root / "release-manifest.json"
    if not manifest.is_file():
        raise RuntimeError("PACKAGE_MANIFEST_MISSING")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    for item in data["files"]:
        path = root / item["path"]
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
            raise RuntimeError("PACKAGE_INTEGRITY_FAILED")


def bound_loopback_socket():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    return sock, sock.getsockname()[1]


def run(data_root: Path, open_browser=True):
    with InstanceLock():
        return _run_locked(data_root, open_browser)


def _run_locked(data_root: Path, open_browser=True):
    verify_release_manifest()
    upgrade_data(data_root)
    sock, port = bound_loopback_socket()
    app = create_app(data_root, port)
    url = f"http://127.0.0.1:{port}/"
    if sys.stderr is None:
        log_dir = data_root / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(filename=str(log_dir / "service.log"), level=logging.WARNING,
                            format="%(asctime)s %(levelname)s %(name)s %(message)s")
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning",
                            access_log=False, log_config=None)
    server = uvicorn.Server(config)
    service_ready = threading.Event()
    startup_failed = threading.Event()

    def launch_when_ready():
        for _ in range(300):
            if server.started:
                try:
                    with urllib.request.urlopen(url + "health", timeout=.5) as response:
                        if response.status == 200:
                            service_ready.set()
                            if open_browser:
                                webbrowser.open(url + "#bootstrap=" + app.state.bootstrap_nonce)
                            return
                except OSError:
                    pass
            time.sleep(.05)
        startup_failed.set()
        server.should_exit = True
    threading.Thread(target=launch_when_ready, daemon=True).start()
    if sys.stdout is not None:
        print(f"Montage is running at {url}", flush=True)
        if open_browser:
            print(f"If the browser does not open, paste this local URL: {url}#bootstrap={app.state.bootstrap_nonce}", flush=True)
    try:
        server.run(sockets=[sock])
    finally:
        sock.close()
    if startup_failed.is_set() or not service_ready.is_set():
        raise RuntimeError("LOCAL_SERVICE_START_FAILED")


def main():
    parser = argparse.ArgumentParser(description="Start the local Montage development app")
    parser.add_argument("--data-dir", type=Path, default=default_data_root())
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    run(args.data_dir, open_browser=not args.no_browser)


if __name__ == "__main__":
    main()
