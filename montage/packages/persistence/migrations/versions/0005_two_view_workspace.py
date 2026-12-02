"""Two-view bases, linked feature instances, and garment preparation jobs."""
from alembic import op

revision = "0005_two_view_workspace"
down_revision = "0004_generation"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE design_task ADD COLUMN back_base_asset_id TEXT REFERENCES base_asset(base_asset_id)")
    op.execute("ALTER TABLE design_task ADD COLUMN prepared_asset_id TEXT REFERENCES file_asset(asset_id)")
    op.execute("ALTER TABLE placement ADD COLUMN rotation_deg REAL NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE placement ADD COLUMN feature_group_id TEXT")
    op.execute("ALTER TABLE placement ADD COLUMN display_no INTEGER")
    op.execute("ALTER TABLE placement ADD COLUMN body_side TEXT")
    op.execute("UPDATE placement SET feature_group_id=placement_id")
    op.execute("""UPDATE placement SET display_no=(SELECT COUNT(*) FROM placement earlier
        WHERE earlier.task_id=placement.task_id AND
        (earlier.created_at<placement.created_at OR
        (earlier.created_at=placement.created_at AND earlier.placement_id<=placement.placement_id)))""")
    op.execute("""UPDATE placement SET feature_group_id=(SELECT s.left_placement_id FROM placement_symmetry s
        WHERE placement.placement_id=s.right_placement_id) WHERE placement_id IN
        (SELECT right_placement_id FROM placement_symmetry)""")
    op.execute("""UPDATE placement SET display_no=(SELECT p.display_no FROM placement p
        WHERE p.placement_id=placement.feature_group_id) WHERE placement.feature_group_id<>placement.placement_id""")
    op.execute("CREATE INDEX ix_placement_feature_group ON placement(task_id,feature_group_id)")
    op.execute("""CREATE TABLE base_preparation (
        preparation_id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES design_task(task_id),
        provider_id TEXT NOT NULL, model_id TEXT NOT NULL, source_hash TEXT NOT NULL,
        prompt_text TEXT NOT NULL, status TEXT NOT NULL, result_asset_id TEXT REFERENCES file_asset(asset_id),
        error_code TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
        accepted_at TEXT
    )""")
    op.execute("CREATE INDEX ix_base_preparation_task ON base_preparation(task_id,created_at)")


def downgrade():
    op.execute("PRAGMA foreign_keys=OFF")
    trigger_names=("trg_region_category_guard","trg_placement_insert","trg_placement_update")
    bind=op.get_bind()
    trigger_sql=[row[0] for row in bind.exec_driver_sql(
        "SELECT sql FROM sqlite_master WHERE type='trigger' AND name IN (?,?,?)",
        trigger_names).fetchall()]
    for name in trigger_names:op.execute("DROP TRIGGER IF EXISTS " + name)
    op.execute("DROP TABLE base_preparation")
    op.execute("DROP INDEX ix_placement_feature_group")
    with op.batch_alter_table("placement") as batch:
        batch.drop_column("rotation_deg")
        batch.drop_column("feature_group_id")
        batch.drop_column("display_no")
        batch.drop_column("body_side")
    with op.batch_alter_table("design_task") as batch:
        batch.drop_column("prepared_asset_id")
        batch.drop_column("back_base_asset_id")
    for statement in trigger_sql:op.execute(statement)
    bad=bind.exec_driver_sql("PRAGMA foreign_key_check").fetchone()
    if bad:raise RuntimeError("foreign key violation after two-view downgrade: " + str(bad))
    op.execute("PRAGMA foreign_keys=ON")
