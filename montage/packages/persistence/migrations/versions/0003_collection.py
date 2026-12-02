"""Store platform sessions, import candidates, and source revisions.

Revision ID: 0003_collection
Revises: 0002_categories_symmetry
"""
from alembic import op

revision = "0003_collection"
down_revision = "0002_categories_symmetry"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE collection_source ADD COLUMN revision INTEGER NOT NULL DEFAULT 1")
    op.execute("ALTER TABLE crawl_schedule ADD COLUMN revision INTEGER NOT NULL DEFAULT 1")
    op.execute("CREATE UNIQUE INDEX ux_crawl_schedule_platform ON crawl_schedule(platform_id)")
    op.execute("""CREATE TABLE platform_session (
        platform_id TEXT PRIMARY KEY,
        login_state TEXT NOT NULL CHECK(login_state IN
            ('unknown','logged_out','logging_in','logged_in','expired','verification_required','profile_locked','error')),
        checked_at TEXT,
        reason_code TEXT
    )""")
    op.execute("""CREATE TABLE collection_import_candidate (
        candidate_id TEXT PRIMARY KEY,
        job_id TEXT NOT NULL REFERENCES collection_job(job_id) ON DELETE RESTRICT,
        platform_id TEXT NOT NULL,
        platform_source_key TEXT NOT NULL,
        display_name TEXT NOT NULL,
        source_url TEXT,
        source_list TEXT NOT NULL CHECK(source_list IN ('followed','favorited','manual')),
        created_at TEXT NOT NULL,
        UNIQUE(job_id,platform_id,platform_source_key)
    )""")
    op.execute("CREATE INDEX ix_candidate_job ON collection_import_candidate(job_id)")


def downgrade():
    op.execute("DROP TABLE collection_import_candidate")
    op.execute("DROP TABLE platform_session")
    op.execute("DROP INDEX ux_crawl_schedule_platform")
    with op.batch_alter_table("collection_source") as batch:
        batch.drop_column("revision")
    with op.batch_alter_table("crawl_schedule") as batch:
        batch.drop_column("revision")
