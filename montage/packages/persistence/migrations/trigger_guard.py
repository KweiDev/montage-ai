"""Temporarily detach SQLite triggers while Alembic rebuilds referenced tables."""
from contextlib import contextmanager

from alembic import op


@contextmanager
def without_triggers():
    conn = op.get_bind()
    triggers = conn.exec_driver_sql(
        "SELECT name,sql FROM sqlite_master WHERE type='trigger' AND sql IS NOT NULL").fetchall()
    for name, _ in triggers:
        op.execute('DROP TRIGGER "' + name.replace('"', '""') + '"')
    try:
        yield
    finally:
        for _, statement in triggers:
            op.execute(statement)
