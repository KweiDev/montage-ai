"""Stage 0 executable gates; these do not call Taobao or an image provider."""
import importlib.util
import json
import sqlite3
import subprocess
import sys
import types
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = ROOT / "packages" / "contracts"
MIGRATION = ROOT / "packages" / "persistence" / "migrations" / "versions"


def load(name):
    return json.loads((CONTRACTS / name).read_text(encoding="utf-8"))


def database():
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript((MIGRATION / "schema.sql").read_text(encoding="utf-8"))
    return db


def seed(db):
    t = "2026-11-21T00:00:00Z"
    for key in ("file1", "file2"):
        db.execute("INSERT INTO file_asset VALUES (?,?,?,?,?,?,?,?,?,?)", (key, "template" if key == "file2" else "original", key + ".jpg", "a" * 64, "image/jpeg", 100, 100, 100, t, None))
    db.execute("INSERT INTO source_product VALUES (?,?,?,?,?,?,?,?,?,?,?)", ("product1", "taobao", "store1", "iid1", "top", None, t, t, None, "complete", None))
    for idx, image_id in enumerate(("image1", "image2")):
        db.execute("INSERT INTO source_image VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (image_id, "product1", "crawler", "main", idx, None, "file1", "file1", 1, 100, 100, t, None))
    for rid, category in (("garment", "garment"), ("other", "other"), ("cuff", "cuff"), ("fabric", "fabric")):
        db.execute("INSERT INTO region_asset VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (rid, "image1", .1, .1, .2, .2, category, rid, 1, t, t, None))
    db.execute("INSERT INTO base_asset VALUES (?,?,?,?,?,?,?,?,?,?)", ("base1", "garment", "coat", 0, "coat", None, "garment", 1, t, None))
    db.execute("INSERT INTO base_asset VALUES (?,?,?,?,?,?,?,?,?,?)", ("template1", "template", "coat", 0, "coat template", "file2", None, 1, t, None))


def test_openapi_references_and_critical_routes():
    api = load("openapi.json")
    assert api["openapi"] == "3.1.0"
    names = set(api["components"]["schemas"])
    for schema in api["components"]["schemas"].values():
        jsonschema.Draft202012Validator.check_schema(schema)
    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                assert node["$ref"].split("/")[-1] in names
            for child in node.values(): walk(child)
        if isinstance(node, list):
            for child in node: walk(child)
    walk(api["paths"])
    for path in ("/api/v1/home", "/api/v1/uploads", "/api/v1/images/{image_id}/download", "/api/v1/images/{image_id}/regions",
                 "/api/v1/library/bases", "/api/v1/library/details", "/api/v1/style-tasks/{task_id}/placements",
                 "/api/v1/style-tasks/{task_id}/generation-previews", "/api/v1/generation-jobs",
                 "/api/v1/style-tasks/{task_id}/refine-previews",
                 "/api/v1/result-versions/{version_id}/download", "/api/v1/history", "/api/v1/backups/export", "/api/v1/backups/validate"):
        assert path in api["paths"]
    assert "target_role" not in json.dumps(api)
    assert "Idempotency-Key" in json.dumps(api["paths"]["/api/v1/generation-jobs"])


def test_prototype_cases_fit_wire_schemas():
    api = load("openapi.json")
    fixtures = json.loads((ROOT / "tests" / "fixtures" / "contract_cases.json").read_text(encoding="utf-8"))
    names = {"region_garment":"RegionInput", "region_other":"RegionInput", "other_style_task":"StyleTaskInput",
             "left_cuff":"PlacementInput", "right_cuff":"PlacementInput", "whole_fabric":"PlacementInput", "refine_A":"RefineRegion"}
    for case, schema_name in names.items():
        root_schema = {"components": api["components"], "$ref": "#/components/schemas/" + schema_name}
        jsonschema.Draft202012Validator(root_schema).validate(fixtures[case])
    assert fixtures["left_cuff"]["region_id"] == fixtures["right_cuff"]["region_id"]
    assert fixtures["left_cuff"]["rect"]["x"] != fixtures["right_cuff"]["rect"]["x"]
    assert fixtures["whole_fabric"]["scope"] == "whole"


def test_contract_generator_is_reproducible():
    files = [CONTRACTS / x for x in ("openapi.json", "types.ts")]
    before = [x.read_bytes() for x in files]
    subprocess.run([sys.executable, str(ROOT / "tools" / "build_contracts.py")], check=True, capture_output=True)
    assert before == [x.read_bytes() for x in files]


def test_removed_collection_is_absent_from_public_contract_and_release_payload():
    paths = load("openapi.json")["paths"]
    assert not any(path.startswith(("/api/v1/platforms", "/api/v1/collection-"))
                   for path in paths)
    release = (ROOT / "packaging" / "build_windows_release.ps1").read_text(encoding="utf-8")
    assert "crawler_host" not in release and "node.exe" not in release
    assert '--icon "$project\\packaging\\montage.ico"' in release
    installer = (ROOT / "packaging" / "montage-installer.nsi").read_text(encoding="utf-8")
    assert "!define MUI_ICON" in installer and "montage.ico" in installer
    install_section = installer.split('Section "Install"', 1)[1].split('Section "Uninstall"', 1)[0]
    assert 'RMDir /r "$INSTDIR\\_internal"' not in install_section
    assert 'RMDir /r "$INSTDIR\\_internal\\montage\\packages\\crawler_host"' in installer


def test_fresh_database_and_rollback():
    db = database()
    names = {x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"source_product", "source_image", "region_asset", "base_asset", "design_task", "placement", "generation_preview", "design_version", "generation_job"} <= names
    seed(db)
    assert db.execute("SELECT count(*) FROM source_image WHERE product_id='product1'").fetchone()[0] == 2
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO source_product VALUES (?,?,?,?,?,?,?,?,?,?,?)", ("duplicate", "taobao", "store1", "iid1", "", None, "t", "t", None, "complete", None))
    db.rollback()
    db.executescript((MIGRATION / "drop.sql").read_text(encoding="utf-8"))
    assert not db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='design_task'").fetchone()


def test_alembic_revision_upgrade_downgrade_entrypoints():
    """Exercise the revision itself with a minimal Alembic op shim offline."""
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys=ON")
    saved = sys.modules.get("alembic")
    sys.modules["alembic"] = types.SimpleNamespace(op=types.SimpleNamespace(execute=db.execute))
    try:
        spec = importlib.util.spec_from_file_location("stage0_migration", MIGRATION / "0001_contract.py")
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        migration.upgrade()
        assert db.execute("SELECT name FROM sqlite_master WHERE name='placement'").fetchone()
        seed(db); db.commit()
        migration.downgrade()
        assert not db.execute("SELECT name FROM sqlite_master WHERE name='placement'").fetchone()
    finally:
        if saved is None: sys.modules.pop("alembic", None)
        else: sys.modules["alembic"] = saved


def test_asset_types_and_duplicate_placements():
    db = database(); seed(db)
    t = "2026-11-21T00:00:00Z"
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO base_asset VALUES (?,?,?,?,?,?,?,?,?,?)", ("bad", "garment", "coat", 0, "bad", None, "other", 1, t, None))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("UPDATE region_asset SET category='other' WHERE region_id='garment'")
    db.execute("INSERT INTO design_task VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", ("task", "new coat", "coat", "girl", "small", "winter", "front_back", "base1", "", "ready", 1, t, t, None))
    for pid, x in (("left", .1), ("right", .7)):
        db.execute("INSERT INTO placement VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (pid, "task", "cuff", "front", x, .5, .1, .1, "detail", "region", "same cuff", 0, 1, t, t))
    assert db.execute("SELECT count(*) FROM placement WHERE region_id='cuff'").fetchone()[0] == 2
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("UPDATE region_asset SET category='fabric' WHERE region_id='cuff'")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO placement VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", ("bad", "task", "garment", "front", .1, .1, .1, .1, "detail", "region", "", 0, 1, t, t))
    db.execute("INSERT INTO placement VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", ("whole-fabric", "task", "fabric", "front", .4, .4, .1, .1, "fabric", "whole", "", 0, 1, t, t))


def test_other_task_requires_base_and_instruction():
    db = database(); seed(db)
    t = "2026-11-21T00:00:00Z"
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO design_task VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", ("no-base", "new style", "other", "girl", "small", "summer", "front", None, "specific garment", "ready", 1, t, t, None))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO design_task VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", ("bad", "dress", "other", "girl", "small", "summer", "front", "template1", "", "ready", 1, t, t, None))
    db.execute("INSERT INTO design_task VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", ("from-garment", "new style", "other", "girl", "small", "summer", "front", "base1", "specific garment", "ready", 1, t, t, None))
    db.execute("INSERT INTO design_task VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", ("from-template", "new style", "other", "girl", "small", "summer", "front", "template1", "specific garment", "ready", 1, t, t, None))


def test_state_machine_no_automatic_unknown_retry():
    model = json.loads((ROOT / "packages" / "domain" / "state_machines.json").read_text(encoding="utf-8"))
    transitions = model["job"]["transitions"]
    assert "running" not in transitions["outcome_unknown"]
    assert transitions["succeeded"] == []
    assert "ready" in model["design_task"]["transitions"]["draft"]


def test_module_dependencies_are_acyclic_and_adapters_isolated():
    graph = json.loads((ROOT / "module_boundaries.json").read_text(encoding="utf-8"))
    assert all(dep in graph for deps in graph.values() for dep in deps)
    visiting, visited = set(), set()
    def visit(node):
        assert node not in visiting, f"dependency cycle at {node}"
        if node in visited: return
        visiting.add(node)
        for dep in graph[node]: visit(dep)
        visiting.remove(node); visited.add(node)
    for node in graph: visit(node)
    assert not any("crawler" in name for name in graph)
    assert "packages/ai_gateway" not in graph["packages/domain"]
