"""Home numbers are backed by persisted events, with local calendar bounds."""
import asyncio
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jsonschema
from fastapi.testclient import TestClient
from PIL import Image

from montage.apps.api.main import create_app
from montage.packages.persistence.home import HomeRepository

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


def _seed(path):
    assets = path.parent / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    for key, color in (("a1", "#dfe5f1"), ("a2", "#a8badb"),
                       ("a3", "#b7c8e1"), ("b1", "#e4dcd7")):
        Image.new("RGB", (24, 24), color).save(assets / f"{key}.png")
    with sqlite3.connect(path) as conn:
        def asset(key):
            role = "result" if key in {"a1", "a2", "a3", "b1"} else (
                "display" if key == "display" else "original")
            conn.execute("""INSERT INTO file_asset
                (asset_id,role,relative_path,sha256,mime_type,byte_size,width,height,created_at)
                VALUES (?,?,?,?,?,?,?,?,?)""",
                (key, role, f"assets/{key}.png", "a" * 64, "image/png", 10, 1, 1,
                 "2026-11-29T00:00:00Z"))

        for key in ("a1", "a2", "a3", "b1", "original", "display", "material-copy"):
            asset(key)
        for task_id, name in (("task-a", "款式 A"), ("task-b", "款式 B"),
                              ("task-c", "未生成款式")):
            conn.execute("""INSERT INTO design_task
                (task_id,name,category,gender,age_band,launch_season,view_mode,
                 created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)""",
                (task_id, name, "coat", "unisex", "small", "spring_autumn",
                 "front_back", "2026-11-20T00:00:00Z",
                 "2026-11-30T16:20:00Z" if task_id == "task-c" else "2026-11-29T00:00:00Z"))
        for version_id, task_id, number, asset_id, when in (
            ("v-a1", "task-a", 1, "a1", "2026-11-30T15:50:00Z"),
            ("v-a2", "task-a", 2, "a2", "2026-11-30T16:10:00Z"),
            ("v-a3", "task-a", 3, "a3", "2026-12-01T00:45:00Z"),
            ("v-b1", "task-b", 1, "b1", "2026-11-29T15:00:00Z"),
        ):
            preview_id = "preview-" + version_id
            job_id = "job-" + version_id
            conn.execute("""INSERT INTO generation_preview
                (preview_id,task_id,operation,task_revision,input_hash,snapshot_json,
                 prompt_version,prompt_text,created_at,expires_at)
                VALUES (?,?,'generate',1,?,'{}','test','',?,?)""",
                (preview_id, task_id, "b" * 64, when, "2027-01-01T00:00:00Z"))
            conn.execute("""INSERT INTO generation_job
                (job_id,task_id,preview_id,operation,provider_id,model_id,input_hash,
                 status,created_at,updated_at,finished_at)
                VALUES (?,?,?,'generate','test','test',?,'succeeded',?,?,?)""",
                (job_id, task_id, preview_id, "b" * 64, when, when, when))
            conn.execute("""INSERT INTO design_version
                (version_id,task_id,version_number,image_asset_id,generation_job_id,created_at)
                VALUES (?,?,?,?,?,?)""",
                (version_id, task_id, number, asset_id, job_id, when))
        for image_id, archived, reviewed, deleted, material in (
            ("image-new", "2026-11-30T16:05:00Z", None, None, None),
            ("image-old", "2026-11-30T15:50:00Z", None, None, None),
            ("image-reviewed", None, "2026-11-30T16:00:00Z", None, None),
            ("image-pending", None, None, None, None),
            ("image-deleted", "2026-11-30T16:06:00Z", None, "2026-11-30T16:10:00Z", "material-copy"),
        ):
            conn.execute("""INSERT INTO source_image
                (image_id,origin,image_role,image_index,original_asset_id,display_asset_id,
                 display_width,display_height,created_at,archived_at,reviewed_at,deleted_at,
                 material_asset_id) VALUES (?,'local_upload','upload',0,'original','display',
                 1,1,'2026-11-29T00:00:00Z',?,?,?,?)""",
                (image_id, archived, reviewed, deleted, material))
        for region_id, image_id, category, when, deleted in (
            ("detail-new", "image-new", "cuff", "2026-11-30T16:12:00Z", None),
            ("detail-preserved", "image-deleted", "fabric", "2026-11-30T16:15:00Z", None),
            ("garment", "image-new", "garment", "2026-11-30T16:13:00Z", None),
            ("detail-deleted", "image-new", "cuff", "2026-11-30T16:14:00Z", "2026-11-30T16:16:00Z"),
        ):
            conn.execute("""INSERT INTO region_asset
                (region_id,image_id,x,y,w,h,category,label,created_at,updated_at,deleted_at)
                VALUES (?,?,0,0,.5,.5,?, ?, ?, ?, ?)""",
                (region_id, image_id, category, region_id, when, when, deleted))
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_home_summary_uses_local_month_and_active_records(tmp_path):
    app = create_app(tmp_path, 8765, "home")
    _seed(tmp_path / "montage.sqlite3")
    now = datetime(2026, 12, 1, 8, 30, tzinfo=timezone(timedelta(hours=8)))
    home = HomeRepository(app.state.design.repo.db).summary(now)
    assert home["month"] == "2026-12"
    assert home["week_start"] == "2026-11-30"
    assert home["metrics"] == {
        "result_tasks": {"month": 1, "week": 1},
        "archived_images": {"month": 1, "week": 2},
        "detail_materials": {"month": 2, "week": 2},
    }
    assert home["recent_results"][0]["version_id"] == "v-a2"
    assert [item["task_id"] for item in home["recent_results"]] == ["task-a", "task-b"]
    assert home["continue_task"]["task_id"] == "task-c"
    assert home["pending_images"] == 1
    assert home["active_days"] == 2
    assert home["week_activity"][0] == {"date": "2026-11-30", "events": 2}
    assert home["week_activity"][1] == {"date": "2026-12-01", "events": 4}
    assert len(home["recent_events"]) == 3
    contract = json.loads((Path(__file__).resolve().parents[2] /
                           "packages/contracts/openapi.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator({
        "components": contract["components"],
        "$ref": "#/components/schemas/HomeSummary",
    }).validate(home)


def test_home_endpoint_requires_session_and_starts_empty(tmp_path):
    app = create_app(tmp_path, 8765, "home")
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        assert 'data-page="home" class="active"' in client.get("/").text
        assert 'href="/home.css"' in client.get("/").text
        assert client.get("/home.js").status_code == 200
        assert client.get("/home.css").status_code == 200
        assert client.get("/api/v1/home").status_code == 401
        session = client.post("/api/v1/session", json={"bootstrap_nonce": "home"}).json()
        response = client.get("/api/v1/home",
                              headers={"Authorization": f"Bearer {session['token']}"})
        assert response.status_code == 200
        home = response.json()
        assert home["metrics"]["result_tasks"]["month"] == 0
        assert home["recent_results"] == []
        assert home["active_days"] == 0


def test_home_result_card_url_serves_saved_asset(tmp_path):
    app = create_app(tmp_path, 8765, "home")
    _seed(tmp_path / "montage.sqlite3")
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        session = client.post("/api/v1/session", json={"bootstrap_nonce": "home"}).json()
        headers = {"Authorization": f"Bearer {session['token']}"}
        result = client.get("/api/v1/home", headers=headers).json()["recent_results"][0]
        response = client.get(result["asset_url"], headers=headers)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("image/png")
