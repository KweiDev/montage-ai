"""Inbox images and saved materials can be removed independently."""
import io
from uuid import uuid4

from PIL import Image
from pydantic import ValidationError

from montage.apps.api.design import RegionBody
from montage.packages.application.design import DesignService
from montage.packages.application.generation import GenerationService
from montage.packages.application.media import MediaService, utc_now
from montage.packages.persistence.database import Database
from montage.packages.persistence.design import DesignRepository
from montage.packages.persistence.generation import GenerationRepository
from montage.packages.persistence.files import FileStore


def setup_services(tmp_path):
    db=Database(tmp_path/"montage.sqlite3")
    files=FileStore(tmp_path)
    media=MediaService(db,files)
    repo=DesignRepository(db,files)
    return db,files,media,repo,DesignService(repo,media)


def upload(media):
    output=io.BytesIO()
    Image.new("RGB",(400,300),"#cad4df").save(output,format="PNG")
    return media.upload(output.getvalue())["image_id"]


def mark(service,image_id,category):
    return service.create_region(image_id,{"category":category,"label":"已保存素材",
                                           "rect":{"x":.1,"y":.1,"w":.5,"h":.6}})


def test_archived_image_deletion_keeps_material_and_active_task(tmp_path):
    db,files,media,repo,service=setup_services(tmp_path)
    image_id=upload(media)
    region=mark(service,image_id,"garment")
    before,_=service.region_preview(region["region_id"])
    now=utc_now();task_id=str(uuid4())
    with db.connect() as conn,conn:
        conn.execute("""INSERT INTO design_task(task_id,name,category,gender,age_band,launch_season,
            view_mode,base_asset_id,created_at,updated_at)
            VALUES(?,'保留的款式','coat','unisex','small','winter','front',?,?,?)""",
            (task_id,region["region_id"],now,now))
    service.review_image(image_id)
    result=service.delete_all_archived()
    assert result["deleted_images"]==1 and result["skipped_images"]==0
    assert not repo.image_exists(image_id)
    assert repo.get_region(region["region_id"])
    assert service.region_preview(region["region_id"])[0]==before
    assert service.base_asset(region["region_id"])[0]==before
    assert any(base["base_asset_id"]==region["region_id"] for base in service.list_bases())
    assert repo.get_task(task_id)
    assert repo.material_image_file(image_id)
    assert repo.delete_marked_library_assets()["skipped_in_use"]==1


def test_material_deletion_keeps_inbox_image_and_single_image_deletion_keeps_material(tmp_path):
    _,files,media,repo,service=setup_services(tmp_path)
    first=upload(media)
    deleted=mark(service,first,"pattern")
    service._ensure_material_image(first)
    material_path=files.resolve(repo.material_image_file(first)["relative_path"])
    assert material_path.is_file()
    assert service.delete_marked_library_assets()["deleted"]==1
    assert repo.get_region(deleted["region_id"]) is None
    assert repo.image_exists(first)
    assert not material_path.exists()
    second=upload(media)
    retained=mark(service,second,"pattern")
    before,_=service.region_preview(retained["region_id"])
    service.delete_image(second)
    assert not repo.image_exists(second)
    assert any(item["region_id"]==retained["region_id"] for item in service.list_details())
    assert service.region_preview(retained["region_id"])[0]==before


def test_changed_material_is_resaved_before_its_source_is_deleted(tmp_path):
    _,_,media,repo,service=setup_services(tmp_path)
    image_id=upload(media)
    region=mark(service,image_id,"pattern")
    service._ensure_material_image(image_id)
    changed=service.update_region(region["region_id"],region["revision"],{
        "category":"pattern","label":"新选区","rect":{"x":.3,"y":.2,"w":.4,"h":.5}})
    expected,_=service.region_preview(changed["region_id"])
    service.review_image(image_id)
    assert service.delete_all_archived()["deleted_images"]==1
    assert not repo.image_exists(image_id)
    assert service.region_preview(changed["region_id"])[0]==expected


def test_archived_image_waits_when_material_copy_cannot_be_saved(tmp_path,monkeypatch):
    _,_,media,repo,service=setup_services(tmp_path)
    image_id=upload(media)
    region=mark(service,image_id,"pattern")
    service.review_image(image_id)
    def fail(*_args):raise OSError("disk unavailable")
    monkeypatch.setattr(repo,"save_material_image",fail)
    result=service.delete_all_archived()
    assert result["deleted_images"]==0 and result["skipped_images"]==1
    assert repo.image_exists(image_id) and repo.get_region(region["region_id"])


def test_generation_keeps_full_source_and_selection_after_inbox_delete(tmp_path):
    _,files,media,repo,service=setup_services(tmp_path)
    image_id=upload(media)
    region=mark(service,image_id,"pattern")
    base=next(item for item in service.list_bases() if item["kind"]=="template"
              and item["category"]=="sweatshirt")
    task=service.create_task({"name":"来源图验证","category":"sweatshirt",
        "gender":"unisex","age_band":"small","launch_season":"winter",
        "view_mode":"front","base_asset_id":base["base_asset_id"]})
    service.create_placement(task["task_id"],{"region_id":region["region_id"],
        "target_view":"front","rect":{"x":.2,"y":.3,"w":.2,"h":.2},
        "mode":"detail","scope":"region","instruction":"保持选区"})
    generation=GenerationService(service,media,GenerationRepository(repo.db,files))
    before=generation._inputs(task["task_id"],"openai","local-test")
    service.review_image(image_id)
    assert service.delete_all_archived()["deleted_images"]==1
    after=generation._inputs(task["task_id"],"openai","local-test")
    assert after[2:]==before[2:]
    assert after[3][region["region_id"]]==before[3][region["region_id"]]


def test_old_deleted_inbox_image_is_recovered_when_display_file_remains(tmp_path):
    _,_,media,repo,service=setup_services(tmp_path)
    image_id=upload(media)
    region=mark(service,image_id,"pattern")
    before,_=service.region_preview(region["region_id"])
    with repo.db.connect() as conn,conn:
        conn.execute("UPDATE source_image SET deleted_at=? WHERE image_id=?",(utc_now(),image_id))
    assert not repo.material_image_file(image_id)
    restarted=DesignService(repo,media)
    assert repo.material_image_file(image_id)
    assert restarted.region_preview(region["region_id"])[0]==before
    assert any(item["region_id"]==region["region_id"] for item in restarted.list_details())


def test_permanent_regions_survive_bulk_clear_and_inbox_deletion(tmp_path):
    _,_,media,repo,service=setup_services(tmp_path)
    image_id=upload(media)
    permanent=service.create_region(image_id,{"category":"pattern","label":"长期保留",
        "rect":{"x":.1,"y":.1,"w":.4,"h":.4},"is_permanent":True})
    garment=service.create_region(image_id,{"category":"garment","label":"长期成衣",
        "rect":{"x":.5,"y":.1,"w":.4,"h":.6},"is_permanent":True})
    ordinary=service.create_region(image_id,{"category":"trim","label":"普通素材",
        "rect":{"x":.1,"y":.6,"w":.4,"h":.2}})
    assert permanent["is_permanent"] and garment["is_permanent"]
    assert ordinary["is_permanent"] is False
    changed=service.update_region(permanent["region_id"],permanent["revision"],{
        "category":"pattern","label":"改名后仍保留","rect":permanent["rect"]})
    assert changed["is_permanent"] is True
    cleared=service.delete_marked_library_assets()
    assert cleared=={"deleted":1,"garments":0,"skipped_in_use":0,"skipped_permanent":2}
    assert repo.get_region(ordinary["region_id"]) is None
    assert repo.image_exists(image_id)
    assert any(item["region_id"]==permanent["region_id"] for item in service.list_details())
    assert any(item["base_asset_id"]==garment["region_id"] and item["is_permanent"]
               for item in service.list_bases())
    before,_=service.region_preview(permanent["region_id"])
    service.review_image(image_id)
    assert service.delete_all_archived()["deleted_images"]==1
    assert service.region_preview(permanent["region_id"])[0]==before
    assert service.delete_marked_library_assets()["skipped_permanent"]==2
    restarted=DesignService(DesignRepository(repo.db,repo.files),media)
    assert any(item["region_id"]==permanent["region_id"] and item["is_permanent"]
               for item in restarted.list_details())
    assert restarted.delete_marked_library_assets()["skipped_permanent"]==2


def test_permanent_mark_can_be_removed_by_explicit_edit(tmp_path):
    _,_,media,repo,service=setup_services(tmp_path)
    image_id=upload(media)
    region=service.create_region(image_id,{"category":"pattern","label":"可更改",
        "rect":{"x":.1,"y":.1,"w":.4,"h":.4},"is_permanent":True})
    changed=service.update_region(region["region_id"],region["revision"],{
        "category":"pattern","label":"改为普通素材","rect":region["rect"],"is_permanent":False})
    assert changed["is_permanent"] is False
    assert service.delete_marked_library_assets()["deleted"]==1
    assert repo.image_exists(image_id)


def test_permanent_api_input_requires_boolean_and_accepts_older_payloads():
    payload={"category":"pattern","rect":{"x":.1,"y":.1,"w":.4,"h":.4}}
    assert RegionBody.model_validate(payload).is_permanent is None
    assert RegionBody.model_validate(payload|{"is_permanent":True}).is_permanent is True
    try:RegionBody.model_validate(payload|{"is_permanent":"true"})
    except ValidationError:pass
    else:raise AssertionError("A string must not enable permanent protection")
