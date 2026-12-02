"""Expand garment taxonomy and store mirrored placement links.

Revision ID: 0002_categories_symmetry
Revises: 0001_contract
"""
import re
from pathlib import Path

from alembic import op

revision = "0002_categories_symmetry"
down_revision = "0001_contract"
branch_labels = None
depends_on = None

_OLD = "'short_sleeve_tee','long_sleeve_base','dress','coat','pants','other'"
_NEW = "'short_sleeve_tee','long_sleeve_tee','sweatshirt','coat','skirt','dress','pants','other'"


def _ddl(table, new_name, categories):
    source = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    match = re.search(r"CREATE TABLE " + table + r" \(.*?\n\);", source, re.S)
    if not match:
        raise RuntimeError("missing historical table: " + table)
    return match.group(0).replace("CREATE TABLE " + table, "CREATE TABLE " + new_name, 1).replace(_OLD, categories)


def _trigger(name):
    source = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
    match = re.search(r"CREATE TRIGGER " + name + r" .*?END;", source, re.S)
    if not match: raise RuntimeError("missing historical trigger: " + name)
    return match.group(0)


_DEPENDENT_TRIGGERS = ("trg_region_category_guard", "trg_placement_insert", "trg_placement_update")


def _drop_dependent_triggers():
    for name in _DEPENDENT_TRIGGERS: op.execute("DROP TRIGGER " + name)


def _restore_dependent_triggers():
    for name in _DEPENDENT_TRIGGERS: op.execute(_trigger(name))


def _rebuild(table, categories, category_expr, label_expr="label"):
    temp = table + "_taxonomy_new"
    op.execute(_ddl(table, temp, categories))
    if table == "base_asset":
        columns = "base_asset_id,kind,category,hooded,label,template_asset_id,region_id,revision,created_at,deleted_at"
        selection = f"base_asset_id,kind,{category_expr},hooded,{label_expr},template_asset_id,region_id,revision,created_at,deleted_at"
    else:
        columns = "task_id,name,category,gender,age_band,launch_season,view_mode,base_asset_id,garment_instruction,state,revision,created_at,updated_at,archived_at"
        selection = f"task_id,name,{category_expr},gender,age_band,launch_season,view_mode,base_asset_id,garment_instruction,state,revision,created_at,updated_at,archived_at"
    op.execute(f"INSERT INTO {temp}({columns}) SELECT {selection} FROM {table}")
    op.execute(f"DROP TABLE {table}")
    op.execute(f"ALTER TABLE {temp} RENAME TO {table}")
    if table == "base_asset":
        op.execute("CREATE INDEX ix_base_order ON base_asset(deleted_at,created_at)")
        op.execute("""CREATE TRIGGER trg_base_region_insert BEFORE INSERT ON base_asset
            WHEN NEW.kind='garment' AND (SELECT category FROM region_asset WHERE region_id=NEW.region_id)<>'garment'
            BEGIN SELECT RAISE(ABORT,'base_requires_garment_region'); END""")
        op.execute("""CREATE TRIGGER trg_base_region_update BEFORE UPDATE OF region_id,kind ON base_asset
            WHEN NEW.kind='garment' AND (SELECT category FROM region_asset WHERE region_id=NEW.region_id)<>'garment'
            BEGIN SELECT RAISE(ABORT,'base_requires_garment_region'); END""")
    else:
        op.execute("CREATE INDEX ix_task_recent ON design_task(archived_at,updated_at)")


def upgrade():
    op.execute("PRAGMA foreign_keys=OFF")
    _drop_dependent_triggers()
    _rebuild("base_asset", _NEW,
             "CASE category WHEN 'long_sleeve_base' THEN 'long_sleeve_tee' ELSE category END",
             "CASE WHEN kind='template' AND category='long_sleeve_base' THEN REPLACE(label,'长袖打底衫','长袖 T 恤') "
             "WHEN kind='template' AND category='dress' THEN '连衣裙' ELSE label END")
    _rebuild("design_task", _NEW,
             "CASE category WHEN 'long_sleeve_base' THEN 'long_sleeve_tee' ELSE category END")
    op.execute("""CREATE TABLE placement_symmetry (
        pair_id TEXT PRIMARY KEY,
        task_id TEXT NOT NULL REFERENCES design_task(task_id) ON DELETE RESTRICT,
        left_placement_id TEXT NOT NULL UNIQUE REFERENCES placement(placement_id) ON DELETE RESTRICT,
        right_placement_id TEXT NOT NULL UNIQUE REFERENCES placement(placement_id) ON DELETE RESTRICT,
        created_at TEXT NOT NULL,
        CHECK(left_placement_id<>right_placement_id)
    )""")
    op.execute("CREATE INDEX ix_symmetry_task ON placement_symmetry(task_id)")
    _restore_dependent_triggers()
    bad = op.get_bind().exec_driver_sql("PRAGMA foreign_key_check").fetchone()
    if bad: raise RuntimeError("foreign key violation after taxonomy migration: " + str(bad))
    op.execute("PRAGMA foreign_keys=ON")


def downgrade():
    op.execute("PRAGMA foreign_keys=OFF")
    _drop_dependent_triggers()
    op.execute("DROP TABLE placement_symmetry")
    old_category = ("CASE category WHEN 'long_sleeve_tee' THEN 'long_sleeve_base' "
                    "WHEN 'sweatshirt' THEN 'long_sleeve_base' WHEN 'skirt' THEN 'dress' ELSE category END")
    _rebuild("design_task", _OLD, old_category)
    _rebuild("base_asset", _OLD, old_category)
    _restore_dependent_triggers()
    bad = op.get_bind().exec_driver_sql("PRAGMA foreign_key_check").fetchone()
    if bad: raise RuntimeError("foreign key violation after downgrade: " + str(bad))
    op.execute("PRAGMA foreign_keys=ON")
