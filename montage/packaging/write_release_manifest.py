"""Hash every release payload file before NSIS receives the directory."""
import hashlib
import json
import sys
from pathlib import Path


def write(root: Path, version: str):
    root = root.resolve()
    required = (
        "MontageLauncher.exe",
        "_internal/montage/alembic.ini",
        "_internal/montage/apps/web/stage2.html",
        "_internal/montage/apps/web/home.css",
        "_internal/montage/apps/web/home.js",
        "_internal/montage/apps/web/assets/icon-192.png",
        "_internal/montage/apps/web/assets/icon-512.png",
        "_internal/montage/apps/web/site.webmanifest",
        "_internal/montage/packaging/montage.ico",
        "_internal/montage/packaging/montage-transparent.ico",
        "_internal/montage/packages/persistence/migrations/env.py",
        "_internal/montage/packages/domain/template_assets/skirt_1.png",
    )
    for relative in required:
        if not (root / relative).is_file():
            raise SystemExit(f"Missing release component: {relative}")
    files = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name == "release-manifest.json":
            continue
        relative = path.relative_to(root).as_posix()
        forbidden = ("/crawler_host/", "/crawler_protocol/", "/crawler_adapters/",
                     "/node_modules/", "/node/node.exe")
        if (any(fragment in "/" + relative for fragment in forbidden)
                or relative.endswith(("/stage3_collection.js", "/crawler.schema.json"))):
            raise SystemExit(f"Obsolete collection component in release: {relative}")
        files.append({"path": relative,
                      "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                      "size": path.stat().st_size})
    result = {"app_version": version, "db_schema_version": "0012_template_back_assets",
              "backup_format_version": 2,
              "provider_registry_version": "1", "files": files}
    (root / "release-manifest.json").write_text(json.dumps(result, ensure_ascii=False,
        sort_keys=True, indent=2), encoding="utf-8")
    return len(files)


if __name__ == "__main__":
    print(write(Path(sys.argv[1]), sys.argv[2]))
