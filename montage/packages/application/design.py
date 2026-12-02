"""Stage 2 design use cases; transport and SQL stay outside this module."""
import io
from uuid import uuid4

from PIL import Image

from montage.packages.application.media import utc_now
from montage.packages.domain.design import (mirror_rect, validate_placement, validate_rect,
                                            validate_region, validate_task)


class DesignError(Exception):
    def __init__(self, code, status=422):
        self.code, self.status = code, status
        super().__init__(code)


def region_dto(row):
    return {"region_id":row["region_id"],"image_id":row["image_id"],
            "rect":{key:row[key] for key in ("x","y","w","h")},"category":row["category"],
            "label":row["label"],"is_permanent":bool(row["is_permanent"]),"revision":row["revision"]}


def placement_dto(row):
    result={"placement_id":row["placement_id"],"region_id":row["region_id"],
            "target_view":row["target_view"],"rect":{key:row[key] for key in ("x","y","w","h")},
            "mode":row["mode"],"scope":row["scope"],"instruction":row["instruction"],
            "z_index":row["z_index"],"revision":row["revision"],
            "rotation_deg":row.get("rotation_deg",0),"feature_group_id":row.get("feature_group_id"),
            "display_no":row.get("display_no")}
    if row.get("body_side"):result["body_side"]=row["body_side"]
    if row.get("symmetry_pair_id"):result["symmetry_pair_id"]=row["symmetry_pair_id"]
    return result


def task_dto(row, placements=None):
    keys=("task_id","name","category","gender","age_band","launch_season","view_mode",
          "base_asset_id","back_base_asset_id","prepared_asset_id","garment_instruction","state","revision")
    result={key:row[key] for key in keys if row[key] is not None}
    if placements is not None:result["placements"]=[placement_dto(x) for x in placements]
    return result


class DesignService:
    def __init__(self, repository, media):
        self.repo, self.media = repository, media
        self.repo.seed_templates()
        for image_id in self.repo.legacy_material_images():
            try:self._ensure_material_image(image_id)
            except (DesignError,OSError):pass  # A previously removed source file cannot be reconstructed.

    def _region(self,region_id):
        row=self.repo.get_region(region_id)
        if not row:raise DesignError("REGION_NOT_FOUND",404)
        return row

    def _task(self,task_id):
        row=self.repo.get_task(task_id)
        if not row:raise DesignError("TASK_NOT_FOUND",404)
        return row

    def _base(self,base_id):
        row=self.repo.get_base(base_id)
        if not row:raise DesignError("BASE_NOT_FOUND",404)
        return row

    def _match(self,actual,expected):
        if actual!=expected:raise DesignError("REVISION_CONFLICT",409)

    def list_regions(self,image_id):
        if not self.repo.image_exists(image_id):raise DesignError("IMAGE_NOT_FOUND",404)
        return [region_dto(x) for x in self.repo.list_regions(image_id)]

    def _check_region_pixels(self,image_id,rect):
        from montage.packages.image_pipeline.reference import Rect,pixel_box
        asset=self.media.get_asset(image_id,"display")
        if not asset:raise DesignError("IMAGE_NOT_FOUND",404)
        with Image.open(asset[0]) as image:
            try:pixel_box(Rect(**rect),*image.size)
            except ValueError as exc:raise DesignError(str(exc)) from exc

    def create_region(self,image_id,payload):
        if not self.repo.image_exists(image_id):raise DesignError("IMAGE_NOT_FOUND",404)
        try:label,rect=validate_region(payload["category"],payload.get("label",""),payload["rect"])
        except ValueError as exc:raise DesignError(str(exc)) from exc
        self._check_region_pixels(image_id,rect)
        now=utc_now(); region_id=str(uuid4())
        row={"region_id":region_id,"image_id":image_id,"category":payload["category"],
             "label":label,"is_permanent":bool(payload.get("is_permanent",False)),
             **rect,"created_at":now,"updated_at":now}
        self.repo.insert_region(row,payload["category"]=="garment")
        return region_dto(self._region(region_id))

    def update_region(self,region_id,revision,payload):
        region=self._region(region_id)
        self._match(region["revision"],revision)
        try:label,rect=validate_region(payload["category"],payload.get("label",""),payload["rect"])
        except ValueError as exc:raise DesignError(str(exc)) from exc
        self._check_region_pixels(region["image_id"],rect)
        permanent=payload.get("is_permanent")
        if permanent is None:permanent=bool(region["is_permanent"])
        try:updated=self.repo.update_region(region_id,revision,{"category":payload["category"],
            "label":label,"is_permanent":permanent,**rect})
        except ValueError as exc:raise DesignError(str(exc),409) from exc
        if not updated:raise DesignError("REVISION_CONFLICT",409)
        return region_dto(self._region(region_id))

    def delete_region(self,region_id,revision):
        self._match(self._region(region_id)["revision"],revision)
        try:removed=self.repo.delete_region(region_id,revision)
        except ValueError as exc:raise DesignError(str(exc),409) from exc
        if not removed:raise DesignError("REVISION_CONFLICT",409)

    def delete_image(self,image_id):
        row=self.repo.get_image(image_id)
        if not row:raise DesignError("IMAGE_NOT_FOUND",404)
        self._ensure_material_image(image_id)
        try:removed=self.repo.delete_image(image_id)
        except ValueError as exc:raise DesignError(str(exc),409) from exc
        if not removed:raise DesignError("IMAGE_NOT_FOUND",404)
        return {"image_id":row["image_id"],"origin":row["origin"],"image_role":row["image_role"],
                "image_index":row["image_index"],"width":row["width"],"height":row["height"]}

    def review_image(self,image_id):
        if not self.repo.mark_image_reviewed(image_id):raise DesignError('IMAGE_NOT_FOUND',404)
        return {'image_id':image_id,'reviewed':True}

    def archive_inbox_group(self,image_id):
        if not self.repo.archive_inbox_group(image_id):raise DesignError('IMAGE_NOT_FOUND',404)
        return {'image_id':image_id,'archived':True}

    def archive_all_pending(self):
        return self.repo.archive_all_pending()

    def delete_all_archived(self):
        for image in self.media.list_images():
            if image["archived"]:
                try:self._ensure_material_image(image["image_id"])
                except (DesignError,OSError):pass  # The repository keeps this card if a material is not ready.
        return self.repo.delete_all_archived()

    def _ensure_material_image(self,image_id):
        if not self.repo.list_regions(image_id):return
        saved=self.repo.material_image_file(image_id)
        if saved and self.repo.files.resolve(saved["relative_path"]).is_file():return
        asset=self.media.get_asset(image_id,"display")
        source=asset[0] if asset else None
        if source is None:
            legacy=self.repo.legacy_display_file(image_id)
            if legacy:
                candidate=self.repo.files.resolve(legacy)
                if candidate.is_file():source=candidate
        if source is None:raise DesignError("SOURCE_IMAGE_MISSING",409)
        if not self.repo.save_material_image(image_id,source.read_bytes()):
            raise DesignError("MATERIAL_CHANGED",409)

    def material_source(self,image_id):
        asset=self.media.get_asset(image_id,"display")
        if asset:
            image=self.repo.get_image(image_id)
            return asset[0],asset[1],asset[2],image["width"],image["height"]
        saved=self.repo.material_image_file(image_id)
        if saved:
            path=self.repo.files.resolve(saved["relative_path"])
            if path.is_file():
                return path,saved["mime_type"],saved["sha256"],saved["width"],saved["height"]
        return None

    def delete_marked_library_assets(self):
        return self.repo.delete_marked_library_assets()

    def list_bases(self):
        result=[]
        for row in self.repo.list_bases():
            item={"base_asset_id":row["base_asset_id"],"kind":row["kind"],"category":row["category"],
                  "label":row["label"],"asset_url":f"/api/v1/library/bases/{row['base_asset_id']}/asset",
                  "revision":row["revision"]}
            if row["kind"]=="garment":item["is_permanent"]=bool(row["is_permanent"])
            if row["kind"]=="template":
                item["back_asset_url"]=f"/api/v1/library/bases/{row['base_asset_id']}/back-asset"
            if row["hooded"] is not None:item["hooded"]=bool(row["hooded"])
            result.append(item)
        return result

    def base_asset(self,base_id):
        base=self._base(base_id)
        if base["kind"]=="template":
            asset=self.repo.base_asset_file(base_id)
            if not asset:raise DesignError("BASE_ASSET_MISSING",404)
            path=self.repo.files.resolve(asset["relative_path"])
            return path.read_bytes(),asset["mime_type"]
        return self.region_preview(base["region_id"])

    def template_back_asset(self,base_id):
        base=self._base(base_id)
        if base["kind"]!="template":raise DesignError("BACK_TEMPLATE_UNAVAILABLE",409)
        asset=self.repo.back_template_asset_file(base_id)
        if asset:
            return self.repo.files.resolve(asset["relative_path"]).read_bytes(),asset["mime_type"]
        from montage.packages.domain.templates import template_svg
        return template_svg(base["category"],None if base["hooded"] is None else bool(base["hooded"]),"back"),"image/svg+xml"

    def region_preview(self,region_id):
        region=self._region(region_id)
        rect={key:region[key] for key in ("x","y","w","h")}
        if self.repo.image_exists(region["image_id"]):
            return self.preview_region(region["image_id"],rect)
        source=self.material_source(region["image_id"])
        if not source:raise DesignError("SOURCE_IMAGE_MISSING",409)
        from montage.packages.image_pipeline.reference import Rect,pixel_box
        with Image.open(source[0]) as image:
            box=pixel_box(Rect(**rect),*image.size)
            out=io.BytesIO();image.crop(box).save(out,format="PNG")
            return out.getvalue(),"image/png"

    def preview_region(self,image_id,rect):
        if not self.repo.image_exists(image_id):raise DesignError("IMAGE_NOT_FOUND",404)
        try:rect=validate_rect(rect)
        except ValueError as exc:raise DesignError(str(exc)) from exc
        asset=self.media.get_asset(image_id,"display")
        if not asset:raise DesignError("BASE_ASSET_MISSING",404)
        from montage.packages.image_pipeline.reference import Rect,pixel_box
        with Image.open(asset[0]) as image:
            try:box=pixel_box(Rect(**rect),*image.size)
            except ValueError as exc:raise DesignError(str(exc)) from exc
            crop=image.crop(box)
            out=io.BytesIO();crop.save(out,format="PNG")
            return out.getvalue(),"image/png"

    def list_details(self):
        return [region_dto(x) for x in self.repo.list_details()]

    def _task_data(self,payload):
        try:validate_task(payload)
        except ValueError as exc:raise DesignError(str(exc)) from exc
        base_id=payload.get("base_asset_id")
        if base_id:self._base(base_id)
        back_id=payload.get("back_base_asset_id")
        if back_id:
            if payload["view_mode"]!="front_back":raise DesignError("BACK_BASE_REQUIRES_TWO_VIEWS")
            self._base(back_id)
        return {key:payload[key] for key in ("name","category","gender","age_band","launch_season","view_mode")} | {
            "base_asset_id":base_id,"back_base_asset_id":back_id,
            "garment_instruction":payload.get("garment_instruction","")}

    def list_tasks(self):return [task_dto(x) for x in self.repo.list_tasks()]

    def get_task(self,task_id):return task_dto(self._task(task_id),self.repo.list_placements(task_id))

    def create_task(self,payload):
        data=self._task_data(payload);now=utc_now();task_id=str(uuid4())
        self.repo.insert_task(data | {"task_id":task_id,"created_at":now,"updated_at":now})
        return self.get_task(task_id)

    def update_task(self,task_id,revision,payload):
        self._match(self._task(task_id)["revision"],revision)
        data=self._task_data(payload)
        try:updated=self.repo.update_task(task_id,revision,data)
        except ValueError as exc:raise DesignError(str(exc),409) from exc
        if not updated:raise DesignError("REVISION_CONFLICT",409)
        return self.get_task(task_id)

    def delete_task(self,task_id,revision):
        self._match(self._task(task_id)["revision"],revision)
        try:deleted=self.repo.delete_task(task_id,revision)
        except ValueError as exc:raise DesignError(str(exc),409) from exc
        if not deleted:raise DesignError("REVISION_CONFLICT",409)
        return deleted

    def _placement_data(self,task_id,payload):
        task=self._task(task_id);region=self._region(payload["region_id"])
        try:validate_placement(payload,region["category"],task["view_mode"]);rect=validate_rect(payload["rect"])
        except ValueError as exc:raise DesignError(str(exc)) from exc
        if not task['base_asset_id']:raise DesignError('BASE_GARMENT_REQUIRED',409)
        base=self._base(task['base_asset_id'])
        back=self._base(task['back_base_asset_id']) if task.get('back_base_asset_id') else None
        if (base['kind']=='garment' or (back and back['kind']=='garment')) and not task.get('prepared_asset_id'):
            raise DesignError('GARMENT_PREPARATION_REQUIRED',409)
        return {"region_id":payload["region_id"],"target_view":payload["target_view"],**rect,
                "mode":payload["mode"],"scope":payload["scope"],"instruction":payload.get("instruction", ""),
                "z_index":payload.get("z_index",0),"rotation_deg":float(payload.get("rotation_deg",0)),
                "body_side":payload.get("body_side")}

    def create_placement(self,task_id,payload):
        data=self._placement_data(task_id,payload);placement_id=str(uuid4());now=utc_now()
        self.repo.insert_placement(data | {"placement_id":placement_id,"feature_group_id":placement_id,
            "task_id":task_id,"created_at":now,"updated_at":now})
        return placement_dto(self.repo.get_placement(task_id,placement_id))

    def create_placement_group(self,task_id,payload,paired=False,other_view=False):
        """One designer feature can have one/two instances in either or both views."""
        data=self._placement_data(task_id,payload)
        if paired and (data["mode"]!="detail" or data["scope"]!="region"):
            raise DesignError("LINKED_GROUP_REQUIRES_DETAIL")
        task=self._task(task_id)
        if other_view and task["view_mode"]!="front_back":raise DesignError("BACK_VIEW_NOT_ENABLED")
        if paired:
            try:mirror_rect(payload["rect"])
            except ValueError as exc:raise DesignError(str(exc)) from exc
        group_id=str(uuid4());now=utc_now();rows=[];pairs=[]
        for view in ([data["target_view"],"back" if data["target_view"]=="front" else "front"] if other_view else [data["target_view"]]):
            target=data if view==data["target_view"] else data|{
                "target_view":view,"x":round(1-data["x"]-data["w"],9),
                "rotation_deg":-data["rotation_deg"]}
            first=target|{"placement_id":group_id if not rows else str(uuid4()),"feature_group_id":group_id,
                          "task_id":task_id,"created_at":now,"updated_at":now}
            rows.append(first)
            if paired:
                second=first|{"placement_id":str(uuid4()),**mirror_rect({k:first[k] for k in ("x","y","w","h")}),
                              "rotation_deg":-first["rotation_deg"]}
                rows.append(second);pairs.append((str(uuid4()),first["placement_id"],second["placement_id"]))
        self.repo.insert_placement_group(rows,pairs)
        return {"feature_group_id":group_id,"placements":[placement_dto(self.repo.get_placement(task_id,r["placement_id"])) for r in rows]}

    def create_symmetric_placements(self,task_id,payload):
        data=self._placement_data(task_id,payload)
        if data["mode"]!="detail" or data["scope"]!="region":
            raise DesignError("SYMMETRY_REQUIRES_DETAIL")
        try:mirror=mirror_rect(payload["rect"])
        except ValueError as exc:raise DesignError(str(exc)) from exc
        pair_id,left_id,right_id=(str(uuid4()) for _ in range(3));now=utc_now()
        first=data|{"placement_id":left_id,"feature_group_id":left_id,"task_id":task_id,
                    "created_at":now,"updated_at":now}
        second=first|{"placement_id":right_id,"rotation_deg":-data["rotation_deg"],**mirror}
        self.repo.insert_symmetric_placements(pair_id,first,second)
        return {"pair_id":pair_id,"placements":[placement_dto(self.repo.get_placement(task_id,x)) for x in (left_id,right_id)]}

    def update_placement(self,task_id,placement_id,revision,payload):
        row=self.repo.get_placement(task_id,placement_id)
        if not row:raise DesignError("PLACEMENT_NOT_FOUND",404)
        self._match(row["revision"],revision)
        data=self._placement_data(task_id,payload)
        if row.get("symmetry_pair_id"):
            if data["mode"]!="detail" or data["scope"]!="region":raise DesignError("SYMMETRY_REQUIRES_DETAIL")
            try:mirror_rect(payload["rect"])
            except ValueError as exc:raise DesignError(str(exc)) from exc
        if not self.repo.update_placement(task_id,placement_id,revision,data):raise DesignError("REVISION_CONFLICT",409)
        return placement_dto(self.repo.get_placement(task_id,placement_id))

    def unlink_symmetric_placements(self,task_id,placement_id,revision):
        row=self.repo.get_placement(task_id,placement_id)
        if not row:raise DesignError("PLACEMENT_NOT_FOUND",404)
        self._match(row["revision"],revision)
        if not row.get("symmetry_pair_id"):raise DesignError("PLACEMENT_NOT_LINKED",409)
        if not self.repo.unlink_symmetric_placements(task_id,placement_id,revision):raise DesignError("REVISION_CONFLICT",409)
        return placement_dto(self.repo.get_placement(task_id,placement_id))

    def delete_placement(self,task_id,placement_id,revision):
        row=self.repo.get_placement(task_id,placement_id)
        if not row:raise DesignError("PLACEMENT_NOT_FOUND",404)
        self._match(row["revision"],revision)
        if not self.repo.delete_placement(task_id,placement_id,revision):raise DesignError("REVISION_CONFLICT",409)
