"""HTTP binding for the Stage 2 design workflow."""
from typing import Optional

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, StrictBool

from montage.packages.application.design import DesignError


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RectBody(StrictModel):
    x: float
    y: float
    w: float
    h: float


class RegionBody(StrictModel):
    rect: RectBody
    category: str
    label: str = ""
    is_permanent: Optional[StrictBool] = None


class TaskBody(StrictModel):
    name: str
    category: str
    gender: str
    age_band: str
    launch_season: str
    view_mode: str
    base_asset_id: Optional[str] = None
    back_base_asset_id: Optional[str] = None
    garment_instruction: str = ""


class PlacementBody(StrictModel):
    region_id: str
    target_view: str
    rect: RectBody
    mode: str
    scope: str
    instruction: str = ""
    z_index: int = 0
    rotation_deg: float = 0
    body_side: Optional[str] = None


class PlacementGroupBody(PlacementBody):
    paired: bool = False
    other_view: bool = False


def make_router(service):
    router = APIRouter(prefix="/api/v1")

    def call(fn, *args):
        try:return fn(*args)
        except DesignError as exc:
            raise HTTPException(status_code=exc.status, detail={"code":exc.code,"message":exc.code}) from exc

    def revision(value):
        try:
            if value is None:return None
            return int(value.strip('"'))
        except ValueError as exc:
            raise HTTPException(status_code=422,detail={"code":"INVALID_REVISION","message":"If-Match must be a revision number."}) from exc

    @router.get("/images/{image_id}/regions")
    def list_regions(image_id: str):return call(service.list_regions,image_id)

    @router.post("/images/{image_id}/regions",status_code=201)
    def create_region(image_id: str, body: RegionBody):return call(service.create_region,image_id,body.model_dump())

    @router.post("/images/{image_id}/region-preview")
    def preview_region(image_id: str, body: RectBody):
        content,mime=call(service.preview_region,image_id,body.model_dump())
        return Response(content,media_type=mime)

    @router.patch("/regions/{region_id}")
    def update_region(region_id: str, body: RegionBody, if_match: str = Header(...)):
        return call(service.update_region,region_id,revision(if_match),body.model_dump())

    @router.delete("/regions/{region_id}")
    def delete_region(region_id: str, if_match: str = Header(...)):
        before=call(service._region,region_id)
        call(service.delete_region,region_id,revision(if_match))
        from montage.packages.application.design import region_dto
        return region_dto(before)

    @router.get("/regions/{region_id}/preview")
    def region_preview(region_id: str):
        content,mime=call(service.region_preview,region_id)
        return Response(content,media_type=mime)

    @router.delete("/images/{image_id}")
    def delete_image(image_id: str):return call(service.delete_image,image_id)

    @router.post("/images/{image_id}/review")
    def review_image(image_id:str):return call(service.review_image,image_id)

    @router.post("/images/{image_id}/archive-group")
    def archive_inbox_group(image_id:str):return call(service.archive_inbox_group,image_id)

    @router.post("/inbox/archive-all-pending")
    def archive_all_pending():return call(service.archive_all_pending)

    @router.delete("/inbox/archived")
    def delete_all_archived():return call(service.delete_all_archived)

    @router.delete("/library/marked-assets")
    def delete_marked_library_assets():return call(service.delete_marked_library_assets)

    @router.get("/library/bases")
    def list_bases():return call(service.list_bases)

    @router.get("/library/bases/{base_id}/asset")
    def base_asset(base_id: str):
        content,mime=call(service.base_asset,base_id)
        return Response(content,media_type=mime)

    @router.get("/library/bases/{base_id}/back-asset")
    def template_back_asset(base_id: str):
        content,mime=call(service.template_back_asset,base_id)
        return Response(content,media_type=mime)

    @router.get("/library/details")
    def list_details():return call(service.list_details)

    @router.get("/style-tasks")
    def list_tasks():return call(service.list_tasks)

    @router.post("/style-tasks",status_code=201)
    def create_task(body: TaskBody):return call(service.create_task,body.model_dump())

    @router.get("/style-tasks/{task_id}")
    def get_task(task_id: str):return call(service.get_task,task_id)

    @router.patch("/style-tasks/{task_id}")
    def update_task(task_id: str,body: TaskBody,if_match: str=Header(...)):
        return call(service.update_task,task_id,revision(if_match),body.model_dump())

    @router.delete("/style-tasks/{task_id}")
    def delete_task(task_id: str,if_match: str=Header(...)):
        result=call(service.delete_task,task_id,revision(if_match))
        return {"task_id":task_id,"deleted":True,**result}

    @router.post("/style-tasks/{task_id}/placements",status_code=201)
    def create_placement(task_id: str,body: PlacementBody):
        return call(service.create_placement,task_id,body.model_dump())

    @router.post("/style-tasks/{task_id}/placements/symmetric",status_code=201)
    def create_symmetric_placements(task_id: str,body: PlacementBody):
        return call(service.create_symmetric_placements,task_id,body.model_dump())

    @router.post("/style-tasks/{task_id}/placement-groups",status_code=201)
    def create_placement_group(task_id: str,body: PlacementGroupBody):
        data=body.model_dump(exclude={"paired","other_view"})
        return call(service.create_placement_group,task_id,data,body.paired,body.other_view)

    @router.patch("/style-tasks/{task_id}/placements/{placement_id}")
    def update_placement(task_id: str,placement_id: str,body: PlacementBody,if_match: str=Header(...)):
        return call(service.update_placement,task_id,placement_id,revision(if_match),body.model_dump())

    @router.delete("/style-tasks/{task_id}/placements/{placement_id}")
    def delete_placement(task_id: str,placement_id: str,if_match: str=Header(...)):
        row=call(service.repo.get_placement,task_id,placement_id)
        if not row:raise HTTPException(status_code=404,detail={"code":"PLACEMENT_NOT_FOUND","message":"Placement not found."})
        call(service.delete_placement,task_id,placement_id,revision(if_match))
        from montage.packages.application.design import placement_dto
        return placement_dto(row)

    @router.post("/style-tasks/{task_id}/placements/{placement_id}/unlink",status_code=201)
    def unlink_symmetric_placements(task_id: str,placement_id: str,if_match: str=Header(...)):
        return call(service.unlink_symmetric_placements,task_id,placement_id,revision(if_match))

    return router
