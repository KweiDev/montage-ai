import io
import asyncio
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from montage.apps.api.main import create_app
from montage.apps.launcher.main import bound_loopback_socket
from montage.packages.persistence.backup import export_data_snapshot

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

ROOT = Path(__file__).resolve().parents[2]
HOST = "http://127.0.0.1:8765"


def png(width=80, height=240):
    image = Image.new("RGB", (width, height), "#ad9aba")
    out = io.BytesIO(); image.save(out, format="PNG")
    return out.getvalue()


def rotated_jpeg():
    image = Image.new("RGB", (60, 120), "#9291a7")
    exif = Image.Exif(); exif[274] = 6
    out = io.BytesIO(); image.save(out, format="JPEG", exif=exif)
    return out.getvalue()


def client(root, nonce="test-bootstrap"):
    app = create_app(root, 8765, nonce)
    test = TestClient(app, base_url=HOST)
    response = test.post("/api/v1/session", json={"bootstrap_nonce":nonce}, headers={"Origin":HOST})
    assert response.status_code == 201
    token = response.json()["token"]
    return test, {"Authorization":f"Bearer {token}", "Origin":HOST}


def validate_response(name, payload):
    api = json.loads((ROOT / "packages" / "contracts" / "openapi.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator({"components":api["components"], "$ref":"#/components/schemas/"+name}).validate(payload)


def test_bootstrap_host_origin_and_authentication(tmp_path):
    app = create_app(tmp_path, 8765, "secret")
    test = TestClient(app, base_url=HOST)
    assert test.get("/api/v1/dashboard").status_code == 401
    assert test.post("/api/v1/session", json={"bootstrap_nonce":"wrong"}, headers={"Origin":HOST}).status_code == 401
    assert test.post("/api/v1/session", json={"bootstrap_nonce":"secret"}, headers={"Origin":"https://foreign.example"}).status_code == 403
    assert test.get("/health", headers={"Host":"foreign.example"}).status_code == 403
    assert test.get("/health").json() == {"status":"ok"}
    session = test.post("/api/v1/session", json={"bootstrap_nonce":"secret"}, headers={"Origin":HOST}).json()
    validate_response("Session", session)
    assert test.get("/api/v1/dashboard", headers={"Authorization":"Bearer "+session["token"]}).status_code == 200


def test_app_icon_is_used_by_sidebar_browser_and_install_manifest(tmp_path):
    test, _headers = client(tmp_path)
    home = test.get("/").text
    assert '<img class="brand-icon" src="/app-icon-192.png"' in home
    assert 'href="/favicon.ico"' in home
    assert 'href="/site.webmanifest"' in home
    manifest = test.get("/site.webmanifest")
    assert manifest.status_code == 200
    assert manifest.json()["display"] == "standalone"
    assert {icon["sizes"] for icon in manifest.json()["icons"]} == {"192x192", "512x512"}
    for size in (192, 512):
        response = test.get(f"/app-icon-{size}.png")
        assert response.status_code == 200
        with Image.open(io.BytesIO(response.content)) as image:
            assert image.size == (size, size)
    favicon = test.get("/favicon.ico")
    assert favicon.status_code == 200
    with Image.open(io.BytesIO(favicon.content)) as image:
        assert image.format == "ICO"
    test.close()


def test_upload_persistence_portrait_and_original_download(tmp_path):
    original = png()
    test, headers = client(tmp_path)
    first = test.post("/api/v1/uploads", files={"file":("portrait.png", original, "image/png")}, headers=headers)
    assert first.status_code == 201
    item = first.json(); validate_response("SourceImage", item)
    assert (item["width"], item["height"]) == (80, 240)
    image_id = item["image_id"]
    view = test.get(item["asset_url"], headers=headers)
    assert view.status_code == 200 and view.headers["content-type"].startswith("image/png")
    with Image.open(io.BytesIO(view.content)) as image:
        assert image.size == (80, 240)
    download = test.get(f"/api/v1/images/{image_id}/download", headers=headers)
    assert download.content == original
    assert test.get("/api/v1/dashboard", headers=headers).json()["inbox_images"] == 1
    test.close()
    reopened, reopened_headers = client(tmp_path, "new-bootstrap")
    images = reopened.get("/api/v1/inbox/images", headers=reopened_headers).json()
    assert len(images) == 1 and images[0]["image_id"] == image_id
    assert reopened.get(f"/api/v1/images/{image_id}/download", headers=reopened_headers).content == original
    reopened.close()


def test_collection_routes_are_absent_and_legacy_images_remain_usable(tmp_path):
    test, headers = client(tmp_path)
    assert not any(path.path.startswith(("/api/v1/platforms", "/api/v1/collection-"))
                   for path in test.app.routes)
    assert test.get("/stage3_collection.js").status_code == 404
    upload = test.post("/api/v1/uploads", files={"file":("old.png", png(), "image/png")},
                       headers=headers)
    assert upload.status_code == 201
    image_id = upload.json()["image_id"]
    with sqlite3.connect(str(tmp_path / "montage.sqlite3")) as conn:
        conn.execute("""INSERT INTO source_product
            (product_id,platform_id,platform_source_key,platform_item_key,title,
             first_seen_at,last_seen_at,ledger_state)
            VALUES ('legacy-product','taobao','legacy-shop','legacy-item','历史图片',
                    '2026-01-01T00:00:00Z','2026-01-01T00:00:00Z','complete')""")
        conn.execute("""UPDATE source_image SET product_id='legacy-product',
            origin='crawler',image_role='main' WHERE image_id=?""", (image_id,))
    images = test.get("/api/v1/inbox/images", headers=headers).json()
    assert len(images) == 1 and images[0]["image_id"] == image_id
    assert images[0]["product_title"] == "历史图片"
    assert test.get(f"/api/v1/images/{image_id}/download", headers=headers).status_code == 200
    assert test.post(f"/api/v1/images/{image_id}/archive-group", headers=headers).status_code == 200
    archived = test.get("/api/v1/inbox/images", headers=headers).json()
    assert archived[0]["archived"] is True
    test.close()


def test_exif_orientation_and_separate_local_uploads(tmp_path):
    original = rotated_jpeg()
    test, headers = client(tmp_path)
    ids = []
    for _ in range(2):
        response = test.post("/api/v1/uploads", files={"file":("same-name.jpg", original, "image/jpeg")}, headers=headers)
        assert response.status_code == 201
        assert (response.json()["width"], response.json()["height"]) == (120, 60)
        ids.append(response.json()["image_id"])
    assert ids[0] != ids[1]
    assert len(test.get("/api/v1/inbox/images?origin=local_upload", headers=headers).json()) == 2
    assert test.get(f"/api/v1/images/{ids[0]}/download", headers=headers).content == original
    test.close()


def test_bad_image_large_upload_and_asset_id_boundary(tmp_path):
    test, headers = client(tmp_path)
    assert test.post("/api/v1/uploads", files={"file":("bad.jpg", b"not an image", "image/jpeg")}, headers=headers).status_code == 422
    assert test.post("/api/v1/uploads", files={"file":("huge.png", b"a"*(20*1024*1024+1), "image/png")}, headers=headers).status_code == 413
    assert test.get("/api/v1/images/not-a-uuid/asset", headers=headers).status_code == 404
    assert test.get("/api/v1/images/00000000-0000-4000-8000-000000000000/download", headers=headers).status_code == 404
    assert test.get("/api/v1/images/00000000-0000-4000-8000-000000000000/download").status_code == 401
    assert test.get("/api/v1/dashboard", headers=headers).json()["inbox_images"] == 0
    test.close()


def test_backup_foundation_excludes_browser_and_credentials(tmp_path):
    data = tmp_path / "data"; data.mkdir()
    test, headers = client(data)
    upload = test.post("/api/v1/uploads", files={"file":("p.png",png(),"image/png")},headers=headers)
    assert upload.status_code == 201
    (data / "browser-profile").mkdir(); (data / "browser-profile" / "cookie.txt").write_text("secret")
    (data / "credentials.txt").write_text("secret")
    destination = tmp_path / "safe-backup.zip"
    manifest = export_data_snapshot(data, destination)
    with zipfile.ZipFile(destination) as archive:
        names = set(archive.namelist())
        assert "montage.sqlite3" in names and "manifest.json" in names
        assert all(name == "manifest.json" or name == "montage.sqlite3" or name.startswith("assets/") for name in names)
        assert not any("cookie" in name or "credential" in name for name in names)
        assert len(manifest["files"]) == 41  # database, uploaded original/display, nineteen front/back templates
    test.close()


def test_launcher_uses_loopback_without_admin():
    sock, port = bound_loopback_socket()
    try:
        assert sock.getsockname()[0] == "127.0.0.1" and port > 0
    finally:
        sock.close()


def test_launcher_process_serves_health_on_loopback(tmp_path):
    process = subprocess.Popen([sys.executable, "-m", "montage.apps.launcher.main",
                                "--data-dir", str(tmp_path / "portable-data"), "--no-browser"],
                               cwd=str(ROOT.parent), env=os.environ.copy(),
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        line = process.stdout.readline().strip()
        match = re.fullmatch(r"Montage is running at (http://127\.0\.0\.1:\d+/)", line)
        assert match, line
        url = match.group(1)
        for _ in range(40):
            try:
                with urllib.request.urlopen(url + "health", timeout=1) as response:
                    assert json.load(response) == {"status":"ok"}
                break
            except OSError:
                time.sleep(.1)
        else:
            pytest.fail("launcher did not start its loopback server")
        assert (tmp_path / "portable-data" / "montage.sqlite3").exists()
    finally:
        process.terminate()
        process.wait(timeout=10)


def test_stage1_assets_remain_available_after_stage2_ui_upgrade(tmp_path):
    test, _ = client(tmp_path)
    assert "object-fit:contain" in test.get("/stage1.css").text
    assert "灵感收件箱" in test.get("/").text
    assert "download" in test.get("/stage1.js").text
    test.close()
