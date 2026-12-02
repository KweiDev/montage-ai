"""Constrained content-address-independent file storage."""
import os
from pathlib import Path
from uuid import uuid4


class FileStore:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.assets = self.root / "assets"
        self.staging = self.root / "staging"
        self.assets.mkdir(parents=True, exist_ok=True)
        self.staging.mkdir(parents=True, exist_ok=True)

    def write(self, data: bytes, extension: str) -> str:
        name = uuid4().hex + extension
        relative = "assets/" + name
        destination = self.root / relative
        temp = self.staging / (name + ".partial")
        try:
            with temp.open("xb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(str(temp), str(destination))
            return relative
        finally:
            temp.unlink(missing_ok=True)

    def resolve(self, relative: str) -> Path:
        if not relative.startswith("assets/") or "\\" in relative or ".." in relative.split("/"):
            raise ValueError("invalid_asset_path")
        path = (self.root / relative).resolve()
        if path.parent != self.assets:
            raise ValueError("invalid_asset_path")
        return path

    def remove(self, relative: str) -> None:
        self.resolve(relative).unlink(missing_ok=True)
