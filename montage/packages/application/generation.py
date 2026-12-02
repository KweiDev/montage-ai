"""Generation preview orchestration; provider calls run only after confirmation."""
import hashlib
import json
from datetime import datetime,timedelta,timezone
from uuid import UUID,uuid4
from threading import Thread
import io
import re

from PIL import Image,ImageDraw
import keyring
from keyring.errors import KeyringError
from montage.packages.ai_gateway.credential_vault import CredentialVaultError

from montage.packages.ai_gateway.prompt import PROMPT_VERSION,generate_prompt,refine_prompt
from montage.packages.ai_gateway.transport import ENDPOINTS,GatewayError,ImageGateway
from montage.packages.image_pipeline.composition import (style_reference_path,
    append_style_reference,combine_bases,compose,png_bytes,raster_base)


class GenerationError(ValueError):
    def __init__(self,code,status=422):
        self.code,self.status=code,status
        super().__init__(code)


class GenerationService:
    def __init__(self,design,media,repository,gateway=None,vault=None):
        self.design,self.media,self.repo=design,media,repository
        self.gateway=gateway or ImageGateway()
        self.vault=vault or keyring

    def providers(self):
        try:
            defaults=self.repo.defaults()
            return [{"provider_id":r["config_id"],"config_id":r["config_id"],
                     "service_id":r["provider_id"],"display_name":r["display_name"],
                     "roles":json.loads(r["roles_json"]),"enabled":bool(r["enabled"]),
                     "defaults":[role for role,config_id in defaults.items() if config_id==r["config_id"]],
                     "model_id":r["model_id"],
                     "endpoint_profile":r["endpoint_profile"],"base_url":r["base_url"],
                     "configured":bool(self.vault.get_password("Montage AI",r["config_id"])),
                     "revision":r["revision"]} for r in self.repo.providers()]
        except (KeyringError,CredentialVaultError) as exc:
            raise GenerationError("WINDOWS_CREDENTIAL_STORE_UNAVAILABLE",503) from exc

    def configure_provider(self,provider_id,model_id,api_key=None,base_url=None,endpoint_profile=None):
        if provider_id not in (*ENDPOINTS,"qwen","custom"):
            raise GenerationError("PROVIDER_UNSUPPORTED")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,149}",model_id):
            raise GenerationError("INVALID_MODEL_ID")
        if provider_id in ("qwen","custom"):
            from urllib.parse import urlparse
            parsed=urlparse(base_url or "")
            if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password:
                raise GenerationError("PROVIDER_URL_REQUIRED")
            if provider_id=="qwen" and not parsed.hostname.endswith(".maas.aliyuncs.com"):
                raise GenerationError("QWEN_WORKSPACE_URL_REQUIRED")
        else:base_url=None
        if provider_id=="custom" and endpoint_profile not in ("openai_multipart","qwen_json"):
            raise GenerationError("PROTOCOL_REQUIRED")
        profile=endpoint_profile if provider_id=="custom" else provider_id
        try:
            if api_key:
                if len(api_key)>4096 or any(c.isspace() for c in api_key):
                    raise GenerationError("INVALID_API_KEY")
                self.vault.set_password("Montage AI",provider_id,api_key)
            if not self.vault.get_password("Montage AI",provider_id):
                raise GenerationError("API_KEY_REQUIRED")
        except (KeyringError,CredentialVaultError) as exc:
            raise GenerationError("WINDOWS_CREDENTIAL_STORE_UNAVAILABLE",503) from exc
        self.repo.set_provider(provider_id,model_id,profile,base_url)
        return next(r for r in self.providers() if r["provider_id"]==provider_id)

    def save_config(self,config_id,data,revision=None):
        from uuid import uuid4
        provider=data['service_id'];model=data['model_id'];key=data.get('api_key')
        roles=data.get('roles',[])
        if provider not in (*ENDPOINTS,'qwen','custom'):raise GenerationError('PROVIDER_UNSUPPORTED')
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:/-]{0,149}',model):
            raise GenerationError('INVALID_MODEL_ID')
        if not isinstance(roles,list) or not roles or any(r not in ('prepare','generate','refine') for r in roles):
            raise GenerationError('CONFIG_ROLES_REQUIRED')
        name=(data.get('display_name') or '').strip()
        if not name or len(name)>80:raise GenerationError('CONFIG_NAME_REQUIRED')
        url=data.get('base_url')
        if provider in ('qwen','custom'):
            from urllib.parse import urlparse
            parsed=urlparse(url or '')
            if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password:
                raise GenerationError('PROVIDER_URL_REQUIRED')
            if provider=='qwen' and not parsed.hostname.endswith('.maas.aliyuncs.com'):
                raise GenerationError('QWEN_WORKSPACE_URL_REQUIRED')
        else:url=None
        profile=data.get('endpoint_profile') if provider=='custom' else provider
        if provider=='custom' and profile not in ('openai_multipart','qwen_json'):
            raise GenerationError('PROTOCOL_REQUIRED')
        old=self.repo.provider(config_id) if config_id else None
        if revision is not None and (not old or old['revision']!=revision):
            raise GenerationError('REVISION_CONFLICT',409)
        config_id=config_id or str(uuid4())
        if key:
            if len(key)>4096 or any(c.isspace() for c in key):raise GenerationError('INVALID_API_KEY')
            try:self.vault.set_password('Montage AI',config_id,key)
            except (KeyringError,CredentialVaultError) as exc:
                raise GenerationError('WINDOWS_CREDENTIAL_STORE_UNAVAILABLE',503) from exc
        try:stored=self.vault.get_password('Montage AI',config_id)
        except (KeyringError,CredentialVaultError) as exc:
            raise GenerationError('WINDOWS_CREDENTIAL_STORE_UNAVAILABLE',503) from exc
        if not stored:raise GenerationError('API_KEY_REQUIRED',409)
        from montage.packages.application.media import utc_now
        row={'config_id':config_id,'provider_id':provider,'display_name':name,'model_id':model,
             'credential_ref':'montage:'+config_id,'enabled':int(data.get('enabled',True)),
             'roles_json':json.dumps(sorted(set(roles))),'endpoint_profile':profile,
             'base_url':url,'created_at':utc_now(),'updated_at':utc_now()}
        try:self.repo.save_config(row,revision)
        except ValueError as exc:raise GenerationError(str(exc),409) from exc
        if row['enabled']:
            assigned=self.repo.defaults()
            for role in roles:
                if role not in assigned:self.repo.set_default(role,config_id)
        return next(p for p in self.providers() if p['config_id']==config_id)

    def set_config_enabled(self,config_id,revision,enabled):
        if not self.repo.provider(config_id):raise GenerationError('CONFIG_NOT_FOUND',404)
        try:self.repo.set_config_enabled(config_id,revision,enabled)
        except ValueError as exc:raise GenerationError(str(exc),409) from exc
        return next(p for p in self.providers() if p['config_id']==config_id)

    def set_default(self,role,config_id):
        if role not in ('prepare','generate','refine'):raise GenerationError('INVALID_CONFIG_ROLE')
        config=self.repo.provider(config_id)
        if not config or not config['enabled'] or role not in json.loads(config['roles_json']):
            raise GenerationError('CONFIG_NOT_AVAILABLE',409)
        if not self.vault.get_password('Montage AI',config_id):raise GenerationError('API_KEY_REQUIRED',409)
        self.repo.set_default(role,config_id)
        return next(p for p in self.providers() if p['config_id']==config_id)

    def delete_config(self,config_id,revision):
        config=self.repo.provider(config_id)
        if not config:raise GenerationError('CONFIG_NOT_FOUND',404)
        if self.repo.config_busy(config_id):raise GenerationError('CONFIG_BUSY',409)
        if config['revision']!=revision:raise GenerationError('REVISION_CONFLICT',409)
        try:
            secret=self.vault.get_password('Montage AI',config_id)
            self.vault.delete_password('Montage AI',config_id)
        except (KeyringError,CredentialVaultError) as exc:
            raise GenerationError('WINDOWS_CREDENTIAL_STORE_UNAVAILABLE',503) from exc
        try:self.repo.delete_config(config_id,revision)
        except ValueError as exc:
            if secret:self.vault.set_password('Montage AI',config_id,secret)
            raise GenerationError(str(exc),409) from exc
        return {'config_id':config_id,'deleted':True}

    def require_config_role(self,config_id,model_id,role):
        config=self.repo.provider(config_id)
        if not config or not config['enabled'] or config['model_id']!=model_id or role not in json.loads(config['roles_json']):
            raise GenerationError('CONFIG_NOT_AVAILABLE',409)
        if not self.vault.get_password('Montage AI',config_id):raise GenerationError('API_KEY_REQUIRED',409)
        return config

    def _inputs(self,task_id,provider_id,model_id):
        task=self.design.get_task(task_id)
        if not task.get("base_asset_id"):
            raise GenerationError("BASE_GARMENT_REQUIRED")
        if not provider_id or not model_id or len(model_id)>150:
            raise GenerationError("IMAGE_MODEL_REQUIRED")
        if task["category"]=="other" and len(task.get("garment_instruction","").strip())<3:
            raise GenerationError("OTHER_STYLE_DESCRIPTION_REQUIRED")
        front_base=self.design._base(task["base_asset_id"])
        back_id=task.get('back_base_asset_id')
        back_base=self.design._base(back_id) if back_id else None
        needs_preparation=front_base['kind']=='garment' or (back_base and back_base['kind']=='garment')
        if needs_preparation:
            accepted=self.design.repo.prepared_asset_file(task_id)
            if not accepted:raise GenerationError('GARMENT_PREPARATION_REQUIRED',409)
            with Image.open(self.design.repo.files.resolve(accepted['relative_path'])) as source:
                if task['view_mode']=='front_back' and source.width<2048:
                    raise GenerationError('TWO_VIEW_PREPARATION_REQUIRED',409)
                base_png=png_bytes(source)
        else:
            front_content,front_mime=self.design.base_asset(task['base_asset_id'])
            front_png=raster_base(front_content,front_mime)
            if task['view_mode']=='front_back':
                back_content,back_mime=self.design.template_back_asset(back_id or task['base_asset_id'])
                base_png=combine_bases(front_png,raster_base(back_content,back_mime))
            else:base_png=front_png
        placements=sorted(task["placements"],key=lambda p:(p["target_view"],p["z_index"],p["placement_id"]))
        source_bytes={}
        details=[]
        for p in placements:
            region=self.design._region(p["region_id"])
            asset=self.design.material_source(region["image_id"])
            if not asset:raise GenerationError("SOURCE_IMAGE_MISSING",409)
            source_bytes[region["region_id"]]=asset[0].read_bytes()
            details.append({**p,"source_rect":{k:region[k] for k in ("x","y","w","h")},
                "source_revision":region["revision"],"source_sha256":asset[2],
                "source_size":[asset[3],asset[4]],"category":region["category"]})
        prompt=generate_prompt(task,details)
        snapshot={"task":task,"base_sha256":hashlib.sha256(base_png).hexdigest(),
                  "provider_id":provider_id,"model_id":model_id,"prompt_version":PROMPT_VERSION,
                  "style_reference_sha256":hashlib.sha256(style_reference_path(task["category"]).read_bytes()).hexdigest(),
                  "placements":details,"prompt_sha256":hashlib.sha256(prompt.encode()).hexdigest()}
        digest=hashlib.sha256(json.dumps(snapshot,ensure_ascii=False,sort_keys=True,
            separators=(",",":")).encode()).hexdigest()
        return task,base_png,details,source_bytes,prompt,snapshot,digest

    def create_preview(self,task_id,provider_id,model_id):
        try:
            task,base_png,details,source_bytes,prompt,snapshot,digest=self._inputs(
                task_id,provider_id,model_id)
            guide,board,warnings=compose(base_png,task["view_mode"],details,source_bytes)
            board=append_style_reference(board,task["category"])
        except GenerationError:raise
        except ValueError as exc:raise GenerationError(str(exc)) from exc
        now=datetime.now(timezone.utc)
        meta={"preview_id":str(uuid4()),"task_id":task_id,"operation":"generate",
            "task_revision":task["revision"],"input_hash":digest,"snapshot":snapshot,
            "prompt_version":PROMPT_VERSION,"prompt_text":prompt,"provider_id":provider_id,
            "model_id":model_id,"created_at":now.isoformat().replace("+00:00","Z"),
            "expires_at":(now+timedelta(minutes=10)).isoformat().replace("+00:00","Z")}
        ids=self.repo.save_preview(meta,{"base":base_png,"guide":guide,"source_board":board})
        return {"preview_id":meta["preview_id"],"task_id":task_id,"operation":"generate",
            "input_hash":digest,"prompt_version":PROMPT_VERSION,"prompt_text":prompt,
            "provider_id":provider_id,"model_id":model_id,"warnings":warnings,
            "assets":{role:{"asset_id":asset_id,"url":f"/api/v1/generation-previews/{meta['preview_id']}/assets/{asset_id}"}
                      for role,asset_id in ids.items()},"expires_at":meta["expires_at"]}

    def create_refine_preview(self,task_id,parent_version_id,overall,regions,provider_id,model_id):
        parent=self.repo.version(parent_version_id)
        if not parent or parent["task_id"]!=task_id:
            raise GenerationError("PARENT_VERSION_NOT_FOUND",404)
        task=self.design.get_task(task_id)
        if len(regions)>26:raise GenerationError("TOO_MANY_REFINE_REGIONS")
        try:
            from montage.packages.image_pipeline.reference import Rect,pixel_box
            image_bytes=self.repo.files.resolve(parent["relative_path"]).read_bytes()
            with Image.open(io.BytesIO(image_bytes)) as raw:image=raw.convert("RGB")
            config=self.repo.provider(provider_id)
            spatial_mode=("seedream_bbox" if config and config["provider_id"]=="volcengine"
                          and model_id.startswith("doubao-seedream-5-5-") else "guide")
            marked=image.copy();draw=ImageDraw.Draw(marked)
            for index,region in enumerate(regions):
                box=pixel_box(Rect(**region["rect"]),*image.size)
                draw.rectangle((box[0],box[1],box[2]-1,box[3]-1),outline="#db2946",width=4)
                draw.text((box[0]+3,box[1]+3),chr(65+index),fill="#db2946",stroke_width=2,stroke_fill="white")
            prompt=refine_prompt(overall,regions,spatial_mode=spatial_mode,image_size=image.size)
            stream=io.BytesIO();marked.save(stream,format="PNG")
        except (ValueError,KeyError,OSError) as exc:
            raise GenerationError(str(exc)) from exc
        snapshot={"task_id":task_id,"task_revision":task["revision"],
                  "parent_version_id":parent_version_id,"parent_sha256":parent["sha256"],
                  "overall":overall,"regions":regions,"provider_id":provider_id,
                  "model_id":model_id,"prompt_version":PROMPT_VERSION,
                  "spatial_mode":spatial_mode,"image_size":list(image.size),
                  "prompt_sha256":hashlib.sha256(prompt.encode()).hexdigest()}
        digest=hashlib.sha256(json.dumps(snapshot,sort_keys=True,ensure_ascii=False,
            separators=(",",":")).encode()).hexdigest()
        now=datetime.now(timezone.utc)
        meta={"preview_id":str(uuid4()),"task_id":task_id,"operation":"refine",
            "parent_version_id":parent_version_id,"task_revision":task["revision"],
            "input_hash":digest,"snapshot":snapshot,"prompt_version":PROMPT_VERSION,
            "prompt_text":prompt,"provider_id":provider_id,"model_id":model_id,
            "created_at":now.isoformat().replace("+00:00","Z"),
            "expires_at":(now+timedelta(minutes=10)).isoformat().replace("+00:00","Z")}
        ids=self.repo.save_preview(meta,{"base":image_bytes,"guide":stream.getvalue()})
        return {"preview_id":meta["preview_id"],"task_id":task_id,"operation":"refine",
            "input_hash":digest,"prompt_version":PROMPT_VERSION,"prompt_text":prompt,
            "provider_id":provider_id,"model_id":model_id,"warnings":[],
            "reference_mode":spatial_mode,
            "assets":{role:{"asset_id":asset_id,"url":f"/api/v1/generation-previews/{meta['preview_id']}/assets/{asset_id}"}
                      for role,asset_id in ids.items()},"expires_at":meta["expires_at"]}

    def preview_asset(self,preview_id,asset_id):
        row=self.repo.asset(preview_id,asset_id)
        if not row:raise GenerationError("PREVIEW_ASSET_NOT_FOUND",404)
        path=self.repo.files.resolve(row["relative_path"])
        if not path.is_file():raise GenerationError("PREVIEW_ASSET_MISSING",410)
        return path,row["sha256"]

    def verify_preview(self,preview_id,input_hash):
        row=self.repo.preview(preview_id)
        if not row:raise GenerationError("PREVIEW_NOT_FOUND",404)
        if datetime.fromisoformat(row["expires_at"].replace("Z","+00:00"))<datetime.now(timezone.utc):
            raise GenerationError("PREVIEW_EXPIRED",409)
        if row["input_hash"]!=input_hash:raise GenerationError("PREVIEW_STALE",409)
        try:
            if row["operation"]=="generate":
                current=self._inputs(row["task_id"],row["provider_id"],row["model_id"])[-1]
            else:
                snapshot=json.loads(row["snapshot_json"])
                task=self.design.get_task(row["task_id"])
                parent=self.repo.version(row["parent_version_id"])
                if not parent:raise GenerationError("PREVIEW_STALE",409)
                snapshot["task_revision"]=task["revision"]
                snapshot["parent_sha256"]=parent["sha256"]
                current=hashlib.sha256(json.dumps(snapshot,sort_keys=True,ensure_ascii=False,
                    separators=(",",":")).encode()).hexdigest()
        except (GenerationError,ValueError):raise GenerationError("PREVIEW_STALE",409)
        if current!=input_hash:raise GenerationError("PREVIEW_STALE",409)
        return row

    def submit(self,preview_id,input_hash,idempotency_key):
        try:UUID(idempotency_key)
        except (ValueError,TypeError):raise GenerationError("INVALID_IDEMPOTENCY_KEY")
        existing=self.repo.job_by_key(idempotency_key)
        if existing:
            if existing["preview_id"]!=preview_id or existing["input_hash"]!=input_hash:
                raise GenerationError("IDEMPOTENCY_CONFLICT",409)
            return self.job(existing["job_id"])
        preview=self.verify_preview(preview_id,input_hash)
        config=self.repo.provider(preview["provider_id"])
        role='generate' if preview['operation']=='generate' else 'refine'
        if (not config or not config["enabled"] or config["model_id"]!=preview["model_id"]
                or role not in json.loads(config['roles_json'])):
            raise GenerationError("PROVIDER_CONFIG_CHANGED",409)
        try:
            if not self.vault.get_password("Montage AI",preview["provider_id"]):
                raise GenerationError("API_KEY_REQUIRED",409)
        except KeyringError as exc:
            raise GenerationError("WINDOWS_CREDENTIAL_STORE_UNAVAILABLE",503) from exc
        try:job,created=self.repo.create_job(preview,idempotency_key)
        except ValueError as exc:raise GenerationError(str(exc),409) from exc
        if created:Thread(target=self._run_job,args=(job["job_id"],),daemon=True).start()
        return self.job(job["job_id"])

    def _run_job(self,job_id):
        job=self.repo.job(job_id)
        preview=self.repo.preview(job["preview_id"])
        config=self.repo.provider(job["provider_id"])
        try:key=self.vault.get_password("Montage AI",job["provider_id"])
        except KeyringError:
            self.repo.finish_job(job_id,"failed","WINDOWS_CREDENTIAL_STORE_UNAVAILABLE")
            return
        if not key:
            self.repo.finish_job(job_id,"failed","API_KEY_MISSING")
            return
        snapshot=json.loads(preview["snapshot_json"])
        seedream_refine=(preview["operation"]=="refine" and
                        snapshot.get("spatial_mode")=="seedream_bbox")
        asset_ids=[preview["base_preview_asset_id"]]
        if not seedream_refine:
            asset_ids.extend((preview["guide_asset_id"],preview["source_board_asset_id"]))
        try:
            images=[self.preview_asset(preview["preview_id"],asset_id)[0].read_bytes()
                    for asset_id in asset_ids if asset_id]
            request_summary={"preview_id":preview["preview_id"],"input_hash":preview["input_hash"],
                "provider_id":job["provider_id"],"model_id":job["model_id"],
                "image_sha256":[hashlib.sha256(x).hexdigest() for x in images],
                "prompt_version":preview["prompt_version"]}
            self.repo.mark_submitted(job_id,request_summary)
            effective=(config["endpoint_profile"] if config["provider_id"]=="custom" else config["provider_id"])
            if seedream_refine:
                width,height=snapshot["image_size"]
                valid_size=(921600<=width*height<=4624220 and 1/16<=width/height<=16)
                options={"size":f"{width}x{height}" if valid_size else "2K",
                         "output_format":"png","background":"opaque","watermark":False}
                result=self.gateway.generate(effective,job["model_id"],preview["prompt_text"],
                                             images,key,config["base_url"],options)
            else:
                result=self.gateway.generate(effective,job["model_id"],preview["prompt_text"],
                                             images,key,config["base_url"])
            self.repo.save_result(job_id,result)
            self.repo.finish_job(job_id,"succeeded")
        except GatewayError as exc:
            self.repo.finish_job(job_id,"outcome_unknown" if exc.uncertain else "failed",
                                 exc.diagnostic_code)
        except Exception:
            state=self.repo.job(job_id)
            self.repo.finish_job(job_id,"outcome_unknown" if state["submitted_at"] else "failed",
                                 "GENERATION_INTERNAL_ERROR")

    def job(self,job_id):
        row=self.repo.job(job_id)
        if not row:raise GenerationError("JOB_NOT_FOUND",404)
        return {k:row[k] for k in ("job_id","task_id","preview_id","operation","provider_id",
                "model_id","status","created_at","updated_at","finished_at","error_code")}

    def versions(self,task_id):
        self.design.get_task(task_id)
        return [self._version_dto(r) for r in self.repo.versions(task_id)]

    @staticmethod
    def _version_dto(row):
        return {k:row[k] for k in ("version_id","task_id","parent_version_id","version_number",
                "generation_job_id","created_at","provider_id","model_id","operation","sha256",
                "width","height","usable")}

    def result_asset(self,version_id):
        row=self.repo.version(version_id)
        if not row:raise GenerationError("VERSION_NOT_FOUND",404)
        return self.repo.files.resolve(row["relative_path"]),row["sha256"]
