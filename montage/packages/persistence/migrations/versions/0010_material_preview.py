"""Keep full material reference images independent from inbox images."""
from alembic import op
from montage.packages.persistence.migrations.trigger_guard import without_triggers

revision = "0010_material_preview"
down_revision = "0009_collection_inbox_review"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE source_image ADD COLUMN material_asset_id TEXT REFERENCES file_asset(asset_id)")


def downgrade():
    with without_triggers():
        with op.batch_alter_table("source_image") as batch:
            batch.drop_column("material_asset_id")
