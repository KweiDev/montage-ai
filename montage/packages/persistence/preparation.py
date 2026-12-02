"""Persistent, task-scoped garment flattening jobs and accepted base assets."""
import hashlib
import io
from contextlib import closing
from uuid import uuid4

from PIL import Image
from montage.packages.application.media import utc_now


class PreparationRepository:
    def __init__(self,database,files):
        self.db,self.files=database,files

    def latest(self,task_id):
        with closing(self.db.connect()) as conn:
            row=conn.execute("""SELECT p.*,a.relative_path,a.sha256 FROM base_preparation p
                LEFT JOIN file_asset a ON a.asset_id=p.result_asset_id
                WHERE p.task_id=? ORDER BY p.created_at DESC,p.rowid DESC LIMIT 1""",(task_id,)).fetchone()
            return dict(row) if row else None

    def get(self,preparation_id):
        with closing(self.db.connect()) as conn:
            row=conn.execute("""SELECT p.*,a.relative_path,a.sha256 FROM base_preparation p
                LEFT JOIN file_asset a ON a.asset_id=p.result_asset_id WHERE p.preparation_id=?""",
                (preparation_id,)).fetchone()
            return dict(row) if row else None

    def create(self,task_id,provider_id,model_id,source_hash,prompt):
        preparation_id=str(uuid4());now=utc_now()
        with closing(self.db.connect()) as conn,conn:
            conn.execute("""INSERT INTO base_preparation(preparation_id,task_id,provider_id,model_id,
                source_hash,prompt_text,status,created_at,updated_at) VALUES(?,?,?,?,?,?,'queued',?,?)""",
                (preparation_id,task_id,provider_id,model_id,source_hash,prompt,now,now))
        return self.get(preparation_id)

    def running(self,task_id):
        with closing(self.db.connect()) as conn:
            return bool(conn.execute("""SELECT 1 FROM base_preparation WHERE task_id=? AND
                status IN ('queued','running') LIMIT 1""",(task_id,)).fetchone())

    def mark_running(self,preparation_id):
        with closing(self.db.connect()) as conn,conn:
            conn.execute("UPDATE base_preparation SET status='running',updated_at=? WHERE preparation_id=?",
                         (utc_now(),preparation_id))

    def finish(self,preparation_id,content=None,error_code=None):
        if content is None:
            with closing(self.db.connect()) as conn,conn:
                conn.execute("""UPDATE base_preparation SET status='failed',error_code=?,updated_at=?
                    WHERE preparation_id=?""",(error_code,utc_now(),preparation_id))
            return
        relative=self.files.write(content,'.png');asset_id=str(uuid4())
        try:
            with Image.open(io.BytesIO(content)) as image:size=image.size
            with closing(self.db.connect()) as conn,conn:
                conn.execute("""INSERT INTO file_asset(asset_id,role,relative_path,sha256,mime_type,
                    byte_size,width,height,created_at) VALUES(?,?,?,?,?,?,?,?,?)""",
                    (asset_id,'preview',relative,hashlib.sha256(content).hexdigest(),
                     'image/png',len(content),*size,utc_now()))
                conn.execute("""UPDATE base_preparation SET status='succeeded',result_asset_id=?,
                    updated_at=? WHERE preparation_id=?""",(asset_id,utc_now(),preparation_id))
        except Exception:
            self.files.remove(relative)
            raise

    def accept(self,preparation_id,source_hash):
        with closing(self.db.connect()) as conn,conn:
            conn.execute('BEGIN IMMEDIATE')
            row=conn.execute("""SELECT * FROM base_preparation WHERE preparation_id=? AND
                status='succeeded' AND source_hash=?""",(preparation_id,source_hash)).fetchone()
            if not row:return False
            task=conn.execute("SELECT task_id FROM design_task WHERE task_id=? AND archived_at IS NULL",
                              (row['task_id'],)).fetchone()
            if not task:return False
            conn.execute("""UPDATE design_task SET prepared_asset_id=?,revision=revision+1,updated_at=?
                WHERE task_id=?""",(row['result_asset_id'],utc_now(),row['task_id']))
            conn.execute("UPDATE base_preparation SET accepted_at=?,updated_at=? WHERE preparation_id=?",
                         (utc_now(),utc_now(),preparation_id))
            return True

    def accepted(self,task_id):
        with closing(self.db.connect()) as conn:
            row=conn.execute("""SELECT a.relative_path,a.sha256 FROM design_task t JOIN file_asset a
                ON a.asset_id=t.prepared_asset_id WHERE t.task_id=?""",(task_id,)).fetchone()
            return dict(row) if row else None

    def recover(self):
        with closing(self.db.connect()) as conn,conn:
            conn.execute("""UPDATE base_preparation SET status='failed',error_code='PROCESS_INTERRUPTED',
                updated_at=? WHERE status IN ('queued','running')""",(utc_now(),))
