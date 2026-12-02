"""Stage 4 generation snapshots and provider configuration.

Revision ID: 0004_generation
Revises: 0003_collection
"""
from alembic import op

revision="0004_generation"
down_revision="0003_collection"
branch_labels=None
depends_on=None


def upgrade():
    op.execute("ALTER TABLE provider_config ADD COLUMN endpoint_profile TEXT")
    op.execute("ALTER TABLE provider_config ADD COLUMN base_url TEXT")
    op.execute("ALTER TABLE provider_config ADD COLUMN revision INTEGER NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE generation_preview ADD COLUMN base_preview_asset_id TEXT REFERENCES file_asset(asset_id)")
    op.execute("ALTER TABLE generation_preview ADD COLUMN provider_id TEXT")
    op.execute("ALTER TABLE generation_preview ADD COLUMN model_id TEXT")
    op.execute("ALTER TABLE generation_job ADD COLUMN idempotency_key TEXT")
    op.execute("ALTER TABLE generation_job ADD COLUMN submitted_at TEXT")
    op.execute("ALTER TABLE generation_job ADD COLUMN request_snapshot_json TEXT")
    op.execute("CREATE UNIQUE INDEX ux_generation_job_idempotency ON generation_job(idempotency_key)")
    op.execute("ALTER TABLE design_version ADD COLUMN usable INTEGER NOT NULL DEFAULT 0 CHECK(usable IN (0,1))")


def downgrade():
    op.execute("DROP INDEX ux_generation_job_idempotency")
    with op.batch_alter_table("provider_config") as batch:
        batch.drop_column("endpoint_profile")
        batch.drop_column("base_url")
        batch.drop_column("revision")
    with op.batch_alter_table("generation_preview") as batch:
        batch.drop_column("base_preview_asset_id")
        batch.drop_column("provider_id")
        batch.drop_column("model_id")
    with op.batch_alter_table("generation_job") as batch:
        batch.drop_column("idempotency_key")
        batch.drop_column("submitted_at")
        batch.drop_column("request_snapshot_json")
    with op.batch_alter_table("design_version") as batch:
        batch.drop_column("usable")
