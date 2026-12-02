from alembic import command
from alembic.config import Config
from pathlib import Path
import sqlite3
from contextlib import closing

from montage.packages.persistence.database import Database


def test_stage4_upgrade_preserves_stage3_data(tmp_path):
    root=tmp_path/"migration"
    root.mkdir()
    project=Path(__file__).resolve().parents[2]
    cfg=Config(str(project/"alembic.ini"))
    cfg.set_main_option("script_location",str(project/"packages"/"persistence"/"migrations"))
    cfg.set_main_option("sqlalchemy.url","sqlite:///"+(root/"montage.sqlite3").resolve().as_posix())
    command.upgrade(cfg,"0003_collection")
    with closing(sqlite3.connect(str(root/"montage.sqlite3"))) as conn, conn:
        conn.execute("INSERT INTO platform_session(platform_id,login_state) VALUES('taobao','unknown')")
    command.upgrade(cfg,"head")
    db=Database(root/"montage.sqlite3")
    with db.connect() as conn:
        assert conn.execute("PRAGMA foreign_key_check").fetchall()==[]
        assert conn.execute("SELECT login_state FROM platform_session WHERE platform_id='taobao'").fetchone()[0]=="unknown"
        assert conn.execute("SELECT COUNT(*) FROM provider_config").fetchone()[0]==0
