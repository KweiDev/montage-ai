"""Keep report visibility separate from the product ledger and track image review."""
from alembic import op

revision = "0009_collection_inbox_review"
down_revision = "0008_collection_retry"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE source_product ADD COLUMN report_visible_at TEXT")
    op.execute("ALTER TABLE source_product ADD COLUMN report_dismissed_at TEXT")
    op.execute("ALTER TABLE source_image ADD COLUMN reviewed_at TEXT")
    op.execute("ALTER TABLE source_image ADD COLUMN archived_at TEXT")
    op.execute("""UPDATE source_product SET report_visible_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
        WHERE ledger_state IN ('partial','retryable_failed','permanent_failed')
           OR warning_code IS NOT NULL""")
    op.execute("""UPDATE source_image SET reviewed_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
        WHERE EXISTS(SELECT 1 FROM region_asset r WHERE r.image_id=source_image.image_id
                     AND r.deleted_at IS NULL)""")
    op.execute("""UPDATE source_image SET archived_at=reviewed_at
        WHERE product_id IS NULL AND reviewed_at IS NOT NULL""")
    op.execute("""UPDATE source_image SET archived_at=reviewed_at
        WHERE product_id IS NOT NULL AND reviewed_at IS NOT NULL
        AND NOT EXISTS(SELECT 1 FROM source_image other
            WHERE other.product_id=source_image.product_id AND other.deleted_at IS NULL
              AND other.reviewed_at IS NULL)""")
    op.execute("CREATE INDEX ix_product_report_visible ON source_product(report_visible_at,report_dismissed_at)")


def downgrade():
    op.execute("DROP INDEX ix_product_report_visible")
    with op.batch_alter_table("source_image") as batch:
        batch.drop_column("reviewed_at")
        batch.drop_column("archived_at")
    with op.batch_alter_table("source_product") as batch:
        batch.drop_column("report_visible_at")
        batch.drop_column("report_dismissed_at")
