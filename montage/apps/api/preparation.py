"""HTTP endpoints for deliberate garment-photo normalization and approval."""
from fastapi import APIRouter,HTTPException
from fastapi.responses import Response
from pydantic import BaseModel,ConfigDict

from montage.packages.application.preparation import PreparationError


class StartBody(BaseModel):
    model_config=ConfigDict(extra='forbid')
    provider_id:str
    model_id:str


def make_router(service):
    router=APIRouter(prefix='/api/v1')

    def call(fn,*args):
        try:return fn(*args)
        except PreparationError as exc:
            raise HTTPException(status_code=exc.status,detail={'code':exc.code,'message':exc.code}) from exc

    @router.get('/style-tasks/{task_id}/base-preparation')
    def status(task_id:str):return call(service.status,task_id)

    @router.post('/style-tasks/{task_id}/base-preparation',status_code=201)
    def start(task_id:str,body:StartBody):
        return call(service.start,task_id,body.provider_id,body.model_id)

    @router.get('/base-preparations/{preparation_id}/result')
    def result(preparation_id:str):
        return Response(call(service.result,preparation_id),media_type='image/png')

    @router.get('/base-preparations/{preparation_id}/views/{view}')
    def view(preparation_id:str,view:str):
        return Response(call(service.result,preparation_id,view),media_type='image/png')

    @router.post('/style-tasks/{task_id}/base-preparation/{preparation_id}/accept')
    def accept(task_id:str,preparation_id:str):return call(service.accept,task_id,preparation_id)

    @router.get('/style-tasks/{task_id}/prepared-views/{view}')
    def accepted_view(task_id:str,view:str):
        return Response(call(service.accepted_view,task_id,view),media_type='image/png')

    return router
