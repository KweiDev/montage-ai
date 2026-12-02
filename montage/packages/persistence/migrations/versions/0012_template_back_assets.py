"""Store the supplied front and back template images independently."""
from alembic import op
from montage.packages.persistence.migrations.trigger_guard import without_triggers

revision = "0012_template_back_assets"
down_revision = "0011_permanent_material"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE base_asset ADD COLUMN back_template_asset_id TEXT REFERENCES file_asset(asset_id)")


def downgrade():
    with without_triggers():
        with op.batch_alter_table("base_asset") as batch:
            batch.drop_column("back_template_asset_id")
