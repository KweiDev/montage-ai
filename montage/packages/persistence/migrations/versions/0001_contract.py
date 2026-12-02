"""Montage fresh-install contract baseline.

Revision ID: 0001_contract
Revises: None

The historical `阶段二_附件/0001_initial.sql` was a document attachment, not
a deployed Alembic revision. It must not be treated as a live parent migration.
"""

from pathlib import Path

from alembic import op

revision = "0001_contract"
down_revision = None
branch_labels = None
depends_on = None


def _statements(filename):
    source = Path(__file__).with_name(filename).read_text(encoding="utf-8")
    return [part.strip() for part in source.split(";\n") if part.strip()]


def upgrade():
    for statement in _statements("schema.sql"):
        op.execute(statement)


def downgrade():
    for statement in _statements("drop.sql"):
        op.execute(statement)
