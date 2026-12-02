"""Allow individual marked materials to survive library bulk deletion."""
from alembic import op
from montage.packages.persistence.migrations.trigger_guard import without_triggers

revision = "0011_permanent_material"
down_revision = "0010_material_preview"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE region_asset ADD COLUMN is_permanent INTEGER NOT NULL DEFAULT 0 CHECK(is_permanent IN (0,1))")


def downgrade():
    with without_triggers():
        with op.batch_alter_table("region_asset") as batch:
            batch.drop_column("is_permanent")
