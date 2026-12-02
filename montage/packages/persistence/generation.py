"""SQL storage for immutable previews and generated bitmap versions."""
import hashlib
import json
from contextlib import closing
from uuid import uuid4

from montage.packages.application.media import utc_now


class GenerationRepository:
    def __init__(self,database,files):
        self.db,self.files=database,files

    def save_preview(self,meta,assets):
        stored=[]
        try:
            for role,content in assets.items():
                if content is None:continue
                relative=self.files.write(content,".png")
                stored.append((role,str(uuid4()),relative,content))
            ids={role:asset_id for role,asset_id,_,_ in stored}
            with closing(self.db.connect()) as conn,conn:
                for role,asset_id,relative,content in stored:
                    from PIL import Image
                    import io
                    with Image.open(io.BytesIO(content)) as image:size=image.size
                    conn.execute("""INSERT INTO file_asset(asset_id,role,relative_path,sha256,mime_type,
                        byte_size,width,height,created_at) VALUES(?,?,?,?,?,?,?,?,?)""",
                        (asset_id,"preview",relative,hashlib.sha256(content).hexdigest(),
                         "image/png",len(content),*size,meta["created_at"]))
                conn.execute("""INSERT INTO generation_preview(preview_id,task_id,operation,parent_version_id,
                    task_revision,input_hash,snapshot_json,prompt_version,prompt_text,guide_asset_id,
                    source_board_asset_id,base_preview_asset_id,provider_id,model_id,created_at,expires_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (meta["preview_id"],meta["task_id"],meta["operation"],meta.get("parent_version_id"),
                     meta["task_revision"],meta["input_hash"],json.dumps(meta["snapshot"],ensure_ascii=False,
                     sort_keys=True,separators=(",",":")),meta["prompt_version"],meta["prompt_text"],
                     ids.get("guide"),ids.get("source_board"),ids.get("base"),meta["provider_id"],
                     meta["model_id"],meta["created_at"],meta["expires_at"]))
            return ids
        except Exception:
            for _,_,relative,_ in stored:self.files.remove(relative)
            raise

    def preview(self,preview_id):
        with closing(self.db.connect()) as conn:
            row=conn.execute("SELECT * FROM generation_preview WHERE preview_id=?",(preview_id,)).fetchone()
            return dict(row) if row else None

    def asset(self,preview_id,asset_id):
        with closing(self.db.connect()) as conn:
            row=conn.execute("""SELECT a.relative_path,a.sha256,a.mime_type FROM generation_preview p
                JOIN file_asset a ON a.asset_id=? WHERE p.preview_id=? AND a.asset_id IN
                (p.guide_asset_id,p.source_board_asset_id,p.base_preview_asset_id)""",
                (asset_id,preview_id)).fetchone()
            return dict(row) if row else None

    def provider(self,provider_id):
        with closing(self.db.connect()) as conn:
            row=conn.execute("SELECT * FROM ai_config WHERE config_id=? AND deleted_at IS NULL",(provider_id,)).fetchone()
            return dict(row) if row else None

    def providers(self):
        with closing(self.db.connect()) as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM ai_config WHERE deleted_at IS NULL ORDER BY created_at DESC,config_id")]

    def defaults(self):
        with closing(self.db.connect()) as conn:
            return {r['role']:r['config_id'] for r in conn.execute('SELECT role,config_id FROM ai_role_default')}

    def save_config(self,data,revision=None):
        with closing(self.db.connect()) as conn,conn:
            old=conn.execute('SELECT revision FROM ai_config WHERE config_id=? AND deleted_at IS NULL',
                             (data['config_id'],)).fetchone()
            if old:
                if revision is None or old['revision']!=revision:raise ValueError('REVISION_CONFLICT')
                conn.execute('''UPDATE ai_config SET provider_id=:provider_id,display_name=:display_name,
                    model_id=:model_id,enabled=:enabled,roles_json=:roles_json,
                    endpoint_profile=:endpoint_profile,base_url=:base_url,
                    revision=revision+1,updated_at=:updated_at WHERE config_id=:config_id''',data)
            else:
                if revision is not None:raise ValueError('CONFIG_NOT_FOUND')
                conn.execute('''INSERT INTO ai_config(config_id,provider_id,display_name,model_id,
                    credential_ref,enabled,roles_json,endpoint_profile,base_url,created_at,updated_at)
                    VALUES(:config_id,:provider_id,:display_name,:model_id,:credential_ref,
                    :enabled,:roles_json,:endpoint_profile,:base_url,:created_at,:updated_at)''',data)
            allowed=set(json.loads(data['roles_json'])) if data['enabled'] else set()
            for assigned in conn.execute('SELECT role FROM ai_role_default WHERE config_id=?',
                                         (data['config_id'],)).fetchall():
                if assigned['role'] not in allowed:
                    conn.execute('DELETE FROM ai_role_default WHERE role=?',(assigned['role'],))
        return self.provider(data['config_id'])

    def set_config_enabled(self,config_id,revision,enabled):
        with closing(self.db.connect()) as conn,conn:
            count=conn.execute('''UPDATE ai_config SET enabled=?,revision=revision+1,
                updated_at=? WHERE config_id=? AND revision=? AND deleted_at IS NULL''',
                (int(enabled),utc_now(),config_id,revision)).rowcount
            if not count:raise ValueError('REVISION_CONFLICT')
            if not enabled:conn.execute('DELETE FROM ai_role_default WHERE config_id=?',(config_id,))
        return self.provider(config_id)

    def set_default(self,role,config_id):
        with closing(self.db.connect()) as conn,conn:
            conn.execute('''INSERT INTO ai_role_default(role,config_id) VALUES(?,?)
                ON CONFLICT(role) DO UPDATE SET config_id=excluded.config_id''',(role,config_id))

    def delete_config(self,config_id,revision):
        with closing(self.db.connect()) as conn,conn:
            count=conn.execute('''UPDATE ai_config SET deleted_at=?,revision=revision+1
                WHERE config_id=? AND revision=? AND deleted_at IS NULL''',
                (utc_now(),config_id,revision)).rowcount
            if not count:raise ValueError('REVISION_CONFLICT')
            conn.execute('DELETE FROM ai_role_default WHERE config_id=?',(config_id,))

    def config_busy(self,config_id):
        with closing(self.db.connect()) as conn:
            return bool(conn.execute('''SELECT 1 FROM generation_job WHERE provider_id=?
                AND status IN ('queued','running') LIMIT 1''',(config_id,)).fetchone() or
                conn.execute('''SELECT 1 FROM base_preparation WHERE provider_id=?
                AND status IN ('queued','running') LIMIT 1''',(config_id,)).fetchone())

    def set_provider(self,provider_id,model_id,profile,base_url):
        with closing(self.db.connect()) as conn,conn:
            conn.execute("""INSERT INTO provider_config(provider_id,model_id,credential_ref,enabled,
                endpoint_profile,base_url,updated_at) VALUES(?,?,?,1,?,?,?)
                ON CONFLICT(provider_id) DO UPDATE SET model_id=excluded.model_id,
                endpoint_profile=excluded.endpoint_profile,base_url=excluded.base_url,
                enabled=1,revision=revision+1,updated_at=excluded.updated_at""",
                (provider_id,model_id,"montage:"+provider_id,profile,base_url,utc_now()))
        with closing(self.db.connect()) as conn,conn:
            conn.execute('''INSERT INTO ai_config(config_id,provider_id,display_name,model_id,
                credential_ref,enabled,roles_json,endpoint_profile,base_url,created_at,updated_at)
                VALUES(?,?,?,?,?,1,'["prepare","generate","refine"]',?,?,?,?)
                ON CONFLICT(config_id) DO UPDATE SET model_id=excluded.model_id,
                endpoint_profile=excluded.endpoint_profile,base_url=excluded.base_url,
                enabled=1,deleted_at=NULL,revision=revision+1,updated_at=excluded.updated_at''',
                (provider_id,provider_id,provider_id+' · '+model_id,model_id,
                 'montage:'+provider_id,profile,base_url,utc_now(),utc_now()))
        return self.provider(provider_id)

    def create_job(self,preview,idempotency_key):
        now=utc_now();job_id=str(uuid4())
        with closing(self.db.connect()) as conn,conn:
            conn.execute("BEGIN IMMEDIATE")
            existing=conn.execute("SELECT * FROM generation_job WHERE idempotency_key=?",
                                  (idempotency_key,)).fetchone()
            if existing:
                if existing["preview_id"]!=preview["preview_id"]:
                    raise ValueError("IDEMPOTENCY_CONFLICT")
                return dict(existing),False
            active=conn.execute("SELECT 1 FROM generation_job WHERE status IN ('queued','running') LIMIT 1").fetchone()
            if active:raise ValueError("GENERATION_BUSY")
            conn.execute("""INSERT INTO generation_job(job_id,task_id,preview_id,operation,provider_id,
                model_id,input_hash,status,idempotency_key,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,'queued',?,?,?)""",
                (job_id,preview["task_id"],preview["preview_id"],preview["operation"],
                 preview["provider_id"],preview["model_id"],preview["input_hash"],
                 idempotency_key,now,now))
        return self.job(job_id),True

    def job(self,job_id):
        with closing(self.db.connect()) as conn:
            row=conn.execute("SELECT * FROM generation_job WHERE job_id=?",(job_id,)).fetchone()
            return dict(row) if row else None

    def job_by_key(self,idempotency_key):
        with closing(self.db.connect()) as conn:
            row=conn.execute("SELECT * FROM generation_job WHERE idempotency_key=?",
                             (idempotency_key,)).fetchone()
            return dict(row) if row else None

    def mark_submitted(self,job_id,snapshot):
        with closing(self.db.connect()) as conn,conn:
            conn.execute("""UPDATE generation_job SET status='running',submitted_at=?,
                request_snapshot_json=?,updated_at=? WHERE job_id=? AND status='queued'""",
                (utc_now(),json.dumps(snapshot,sort_keys=True,separators=(",",":")),utc_now(),job_id))

    def finish_job(self,job_id,status,code=None):
        with closing(self.db.connect()) as conn,conn:
            conn.execute("""UPDATE generation_job SET status=?,error_code=?,finished_at=?,updated_at=?
                WHERE job_id=?""",(status,code,utc_now(),utc_now(),job_id))

    def recover_unknown(self):
        with closing(self.db.connect()) as conn,conn:
            conn.execute("""UPDATE generation_job SET status='outcome_unknown',
                error_code='PROCESS_INTERRUPTED',updated_at=? WHERE status='running'""",(utc_now(),))
            conn.execute("""UPDATE generation_job SET status='failed',
                error_code='NOT_SUBMITTED',updated_at=? WHERE status='queued'""",(utc_now(),))

    def save_result(self,job_id,content):
        relative=self.files.write(content,".png")
        asset_id,version_id=str(uuid4()),str(uuid4())
        try:
            from PIL import Image
            import io
            with Image.open(io.BytesIO(content)) as img:size=img.size
            with closing(self.db.connect()) as conn,conn:
                job=conn.execute("SELECT * FROM generation_job WHERE job_id=?",(job_id,)).fetchone()
                number=conn.execute("SELECT COALESCE(MAX(version_number),0)+1 FROM design_version WHERE task_id=?",
                                    (job["task_id"],)).fetchone()[0]
                preview=conn.execute("SELECT parent_version_id FROM generation_preview WHERE preview_id=?",
                                     (job["preview_id"],)).fetchone()
                now=utc_now()
                conn.execute("""INSERT INTO file_asset(asset_id,role,relative_path,sha256,mime_type,byte_size,
                    width,height,created_at) VALUES(?,?,?,?,?,?,?,?,?)""",
                    (asset_id,"result",relative,hashlib.sha256(content).hexdigest(),"image/png",len(content),*size,now))
                conn.execute("""INSERT INTO design_version(version_id,task_id,parent_version_id,
                    version_number,image_asset_id,generation_job_id,created_at)
                    VALUES(?,?,?,?,?,?,?)""",
                    (version_id,job["task_id"],preview["parent_version_id"],number,asset_id,job_id,now))
            return self.version(version_id)
        except Exception:
            self.files.remove(relative)
            raise

    def version(self,version_id):
        with closing(self.db.connect()) as conn:
            row=conn.execute("""SELECT v.*,a.relative_path,a.sha256,a.width,a.height,
                j.provider_id,j.model_id,j.operation FROM design_version v
                JOIN file_asset a ON a.asset_id=v.image_asset_id
                JOIN generation_job j ON j.job_id=v.generation_job_id WHERE v.version_id=?""",
                (version_id,)).fetchone()
            return dict(row) if row else None

    def versions(self,task_id):
        with closing(self.db.connect()) as conn:
            ids=[r[0] for r in conn.execute("""SELECT version_id FROM design_version
                WHERE task_id=? ORDER BY version_number DESC""",(task_id,))]
        return [self.version(x) for x in ids]

