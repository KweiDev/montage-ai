"""HTTP boundary for local generation previews and their registered assets."""
from typing import Optional,List,Literal
import io

from PIL import Image

from fastapi import APIRouter,HTTPException,Header
from fastapi.responses import FileResponse,Response
from pydantic import BaseModel,ConfigDict

from montage.packages.application.generation import GenerationError


class PreviewBody(BaseModel):
    model_config=ConfigDict(extra="forbid")
    provider_id:str
    model_id:str


class ProviderBody(BaseModel):
    model_config=ConfigDict(extra="forbid")
    model_id:str
    api_key:Optional[str]=None
    base_url:Optional[str]=None
    endpoint_profile:Optional[str]=None


class AIConfigBody(ProviderBody):
    service_id:str
    display_name:str
    roles:List[str]
    enabled:bool=True


class EnabledBody(BaseModel):
    enabled:bool


class RectBody(BaseModel):
    model_config=ConfigDict(extra="forbid")
    x:float
    y:float
    w:float
    h:float


class RefineRegion(BaseModel):
    model_config=ConfigDict(extra="forbid")
    rect:RectBody
    instruction:str


class RefineBody(PreviewBody):
    parent_version_id:str
    overall_instruction:str=""
    regions:List[RefineRegion]=[]


class SubmitBody(BaseModel):
    model_config=ConfigDict(extra="forbid")
    preview_id:str
    input_hash:str


def make_router(service):
    router=APIRouter(prefix="/api/v1")

    def call(fn,*args):
        try:return fn(*args)
        except GenerationError as exc:
            raise HTTPException(status_code=exc.status,detail={"code":exc.code,"message":exc.code}) from exc

    def revision(value):
        try:return int(value.strip('"'))
        except ValueError as exc:
            raise HTTPException(status_code=422,detail={"code":"INVALID_REVISION"}) from exc

    @router.post("/style-tasks/{task_id}/generation-previews",status_code=201)
    def create_preview(task_id:str,body:PreviewBody):
        return call(service.create_preview,task_id,body.provider_id,body.model_id)

    @router.post("/style-tasks/{task_id}/refine-previews",status_code=201)
    def refine_preview(task_id:str,body:RefineBody):
        return call(service.create_refine_preview,task_id,body.parent_version_id,
                    body.overall_instruction,[r.model_dump() for r in body.regions],
                    body.provider_id,body.model_id)

    @router.get("/providers")
    def providers():return call(service.providers)

    @router.put("/providers/{provider_id}")
    def configure_provider(provider_id:str,body:ProviderBody):
        return call(service.configure_provider,provider_id,body.model_id,body.api_key,
                    body.base_url,body.endpoint_profile)

    @router.get('/ai-configs')
    def ai_configs():return call(service.providers)

    @router.post('/ai-configs',status_code=201)
    def create_ai_config(body:AIConfigBody):return call(service.save_config,None,body.model_dump())

    @router.put('/ai-configs/{config_id}')
    def update_ai_config(config_id:str,body:AIConfigBody,if_match:str=Header(...)):
        return call(service.save_config,config_id,body.model_dump(),revision(if_match))

    @router.patch('/ai-configs/{config_id}/enabled')
    def set_ai_config_enabled(config_id:str,body:EnabledBody,if_match:str=Header(...)):
        return call(service.set_config_enabled,config_id,revision(if_match),body.enabled)

    @router.put('/ai-defaults/{role}/{config_id}')
    def set_ai_default(role:str,config_id:str):return call(service.set_default,role,config_id)

    @router.delete('/ai-configs/{config_id}')
    def delete_ai_config(config_id:str,if_match:str=Header(...)):
        return call(service.delete_config,config_id,revision(if_match))

    @router.post("/generation-jobs",status_code=201)
    def submit(body:SubmitBody,idempotency_key:str=Header(...,alias="Idempotency-Key")):
        return call(service.submit,body.preview_id,body.input_hash,idempotency_key)

    @router.get("/generation-jobs/{job_id}")
    def job(job_id:str):return call(service.job,job_id)

    @router.get("/style-tasks/{task_id}/results")
    def versions(task_id:str):return call(service.versions,task_id)

    @router.get("/result-versions/{version_id}/asset")
    def result_asset(version_id:str):
        path,digest=call(service.result_asset,version_id)
        return FileResponse(path,media_type="image/png",headers={"ETag":digest})

    @router.get("/result-versions/{version_id}/download")
    def download_result(version_id:str,format:Literal['png','jpg']='png'):
        path,digest=call(service.result_asset,version_id)
        if format=='jpg':
            with Image.open(path) as source:
                output=io.BytesIO()
                source.convert('RGB').save(output,format='JPEG',quality=95,subsampling=0)
            return Response(output.getvalue(),media_type='image/jpeg',
                headers={'Content-Disposition':f'attachment; filename="montage-{version_id}.jpg"'})
        return FileResponse(path,media_type="application/octet-stream",filename=f"montage-{version_id}.png",
                            headers={"ETag":digest})

    @router.get("/generation-previews/{preview_id}/assets/{asset_id}")
    def preview_asset(preview_id:str,asset_id:str):
        path,digest=call(service.preview_asset,preview_id,asset_id)
        return FileResponse(path,media_type="image/png",headers={"ETag":digest})

    return router
