"""Track bounded product retries and individual image download failures."""
from alembic import op

revision = "0008_collection_retry"
down_revision = "0007_workbench_categories"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE source_product ADD COLUMN attempt_count INTEGER NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE source_product ADD COLUMN next_retry_at TEXT")
    op.execute("ALTER TABLE source_product ADD COLUMN last_attempt_at TEXT")
    op.execute("ALTER TABLE source_product ADD COLUMN failure_code TEXT")
    op.execute("ALTER TABLE source_product ADD COLUMN warning_code TEXT")
    op.execute("ALTER TABLE source_product ADD COLUMN expected_image_count INTEGER")
    op.execute("""CREATE TABLE source_image_failure (
        product_id TEXT NOT NULL REFERENCES source_product(product_id) ON DELETE RESTRICT,
        image_role TEXT NOT NULL CHECK(image_role IN ('main','detail')),
        image_index INTEGER NOT NULL CHECK(image_index>=0),
        source_url TEXT,
        reason_code TEXT NOT NULL,
        last_failed_at TEXT NOT NULL,
        PRIMARY KEY(product_id,image_role,image_index)
    )""")
    op.execute("CREATE INDEX ix_product_retry ON source_product(next_retry_at,ledger_state)")
    # Existing partially collected products with at least three valid images are
    # terminal under the new rule. Their historical failure URLs were not logged.
    op.execute("""UPDATE source_product SET ledger_state='complete',warning_code='MISSING_IMAGES',
        attempt_count=1 WHERE ledger_state='partial' AND
        (SELECT COUNT(*) FROM source_image i WHERE i.product_id=source_product.product_id
         AND i.deleted_at IS NULL)>=3""")
    op.execute("""UPDATE source_product SET attempt_count=1,
        next_retry_at=strftime('%Y-%m-%dT%H:%M:%fZ','now','+30 minutes')
        WHERE ledger_state IN ('partial','retryable_failed') AND attempt_count=0""")


def downgrade():
    raise RuntimeError("Collection retry migration preserves user scan history and cannot be downgraded safely")
