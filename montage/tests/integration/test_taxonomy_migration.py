"""Existing Stage 1/2 data survives the category and symmetry schema migration."""
import sqlite3
from pathlib import Path

from alembic import command
from alembic.config import Config

from montage.packages.persistence.database import migrate


def test_existing_task_and_base_survive_taxonomy_migration(tmp_path):
    path=tmp_path/"montage.sqlite3"
    root=Path(__file__).resolve().parents[2]
    cfg=Config(str(root/"alembic.ini"))
    cfg.set_main_option("script_location",str(root/"packages"/"persistence"/"migrations"))
    cfg.set_main_option("sqlalchemy.url","sqlite:///"+path.resolve().as_posix())
    command.upgrade(cfg,"0001_contract")
    with sqlite3.connect(path) as conn:
        conn.execute("""INSERT INTO design_task(task_id,name,category,gender,age_band,launch_season,
            view_mode,created_at,updated_at) VALUES('old-task','旧长袖款','long_sleeve_base',
            'unisex','small','spring_autumn','front','2026-01-01','2026-01-01')""")
    migrate(path)
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA foreign_keys=ON")
        assert conn.execute("PRAGMA foreign_key_check").fetchall()==[]
        assert conn.execute("SELECT category FROM design_task WHERE task_id='old-task'").fetchone()[0]=="long_sleeve_tee"
        assert conn.execute("SELECT name FROM sqlite_master WHERE name='placement_symmetry'").fetchone()
        conn.execute("""INSERT INTO design_task(task_id,name,category,gender,age_band,launch_season,
            view_mode,created_at,updated_at) VALUES('new-task','半身裙','skirt',
            'unisex','small','summer','front','2026-01-01','2026-01-01')""")
        assert conn.execute("PRAGMA foreign_key_check").fetchall()==[]
