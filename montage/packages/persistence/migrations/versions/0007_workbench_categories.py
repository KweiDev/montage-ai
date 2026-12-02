"""Add the designer's vest, sweater and shirt task categories."""
import re
from alembic import op

revision="0007_workbench_categories"
down_revision="0006_ai_configs"
branch_labels=None
depends_on=None

OLD="'short_sleeve_tee','long_sleeve_tee','sweatshirt','coat','skirt','dress','pants','other'"
NEW="'vest','short_sleeve_tee','long_sleeve_tee','sweatshirt','sweater','coat','shirt','skirt','pants','dress','other'"


def _rebuild(table, before, after):
    conn=op.get_bind()
    sql=conn.exec_driver_sql("SELECT sql FROM sqlite_master WHERE type='table' AND name=?",(table,)).scalar()
    if not sql:
        raise RuntimeError("missing garment category table: " + table)
    objects=conn.exec_driver_sql("SELECT sql FROM sqlite_master WHERE tbl_name=? AND type='index' AND sql IS NOT NULL",(table,)).fetchall()
    columns=[row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")]
    joined=",".join('"'+name+'"' for name in columns)
    temp=table+"_new_categories"
    definition=re.sub(r'^CREATE TABLE\s+"?'+re.escape(table)+r'"?',"CREATE TABLE "+temp,sql,count=1)
    if before in definition:
        definition=definition.replace(before,after,1)
    elif "CHECK(category IN" not in definition:
        definition,count=re.subn(r'(category\s+TEXT\s+NOT\s+NULL)(\s*,)',
            lambda m:m.group(1)+" CHECK(category IN ("+after+"))"+m.group(2),definition,count=1)
        if count!=1:raise RuntimeError("unexpected garment category schema: "+table)
    else:
        raise RuntimeError("unexpected garment category schema: "+table)
    op.execute(definition)
    op.execute(f"INSERT INTO {temp} ({joined}) SELECT {joined} FROM {table}")
    op.execute(f"DROP TABLE {table}")
    op.execute(f"ALTER TABLE {temp} RENAME TO {table}")
    for (statement,) in objects:op.execute(statement)


def _change(before,after):
    op.execute("PRAGMA foreign_keys=OFF")
    triggers=op.get_bind().exec_driver_sql("SELECT name,sql FROM sqlite_master WHERE type='trigger' AND sql IS NOT NULL").fetchall()
    for name,_ in triggers:op.execute('DROP TRIGGER "'+name+'"')
    for table in ("base_asset","design_task"):
        _rebuild(table,before,after)
    for _,statement in triggers:op.execute(statement)
    bad=op.get_bind().exec_driver_sql("PRAGMA foreign_key_check").fetchone()
    if bad:
        raise RuntimeError("foreign key violation after category migration: "+str(bad))
    op.execute("PRAGMA foreign_keys=ON")


def upgrade():
    _change(OLD,NEW)


def downgrade():
    conn=op.get_bind()
    if conn.exec_driver_sql("SELECT 1 FROM design_task WHERE category IN ('vest','sweater','shirt') LIMIT 1").fetchone():
        raise RuntimeError("remove vest, sweater and shirt tasks before downgrade")
    if conn.exec_driver_sql("""SELECT 1 FROM design_task WHERE base_asset_id IN
        (SELECT base_asset_id FROM base_asset WHERE category IN ('vest','sweater','shirt'))
        OR back_base_asset_id IN
        (SELECT base_asset_id FROM base_asset WHERE category IN ('vest','sweater','shirt')) LIMIT 1""").fetchone():
        raise RuntimeError("new-category bases are still in use")
    if conn.exec_driver_sql("SELECT 1 FROM base_asset WHERE kind='garment' AND category IN ('vest','sweater','shirt') LIMIT 1").fetchone():
        raise RuntimeError("remove new-category garment bases before downgrade")
    op.execute("DELETE FROM base_asset WHERE kind='template' AND category IN ('vest','sweater','shirt')")
    _change(NEW,OLD)
