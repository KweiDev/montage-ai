"""Stage 2 acceptance: persisted garment bases, independent placements, and fabric scope."""
import io
import hashlib
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image

from montage.apps.api.main import create_app

HOST="http://127.0.0.1:8765"


def client(root):
    test=TestClient(create_app(root,8765,"stage2-nonce"),base_url=HOST)
    session=test.post("/api/v1/session",json={"bootstrap_nonce":"stage2-nonce"}).json()
    return test,{"Authorization":"Bearer "+session["token"],"Origin":HOST}


def upload(test,headers):
    image=Image.new("RGB",(400,300),"#ccac91")
    buffer=io.BytesIO();image.save(buffer,format="PNG")
    response=test.post("/api/v1/uploads",files={"file":("source.png",buffer.getvalue(),"image/png")},headers=headers)
    assert response.status_code==201,response.text
    return response.json()["image_id"]


def region(test,headers,image_id,category,rect=None):
    response=test.post(f"/api/v1/images/{image_id}/regions",headers=headers,json={
        "category":category,"label":category,"rect":rect or {"x":.1,"y":.1,"w":.4,"h":.6}})
    assert response.status_code==201,response.text
    return response.json()


def task(test,headers,base_id):
    response=test.post("/api/v1/style-tasks",headers=headers,json={
        "name":"双袖口卫衣","category":"coat","gender":"unisex","age_band":"small",
        "launch_season":"spring_autumn","view_mode":"front_back","base_asset_id":base_id,
        "garment_instruction":"保持基本轮廓"})
    assert response.status_code==201,response.text
    return response.json()


def placement(test,headers,task_id,region_id,x,mode="detail",scope="region",view="front"):
    response=test.post(f"/api/v1/style-tasks/{task_id}/placements",headers=headers,json={
        "region_id":region_id,"target_view":view,"rect":{"x":x,"y":.5,"w":.14,"h":.1},
        "mode":mode,"scope":scope,"instruction":"保留原花纹"})
    assert response.status_code==201,response.text
    return response.json()


def test_delete_style_task_permanently_removes_history_but_preserves_materials(tmp_path):
    from montage.packages.persistence.database import Database
    from montage.packages.persistence.files import FileStore
    from montage.packages.application.media import utc_now

    test,headers=client(tmp_path)
    bases=test.get("/api/v1/library/bases",headers=headers).json()
    base=next(item for item in bases if item["kind"]=="template" and item["category"]=="coat")
    image_id=upload(test,headers)
    marked=region(test,headers,image_id,"cuff")
    design=task(test,headers,base["base_asset_id"])
    first=placement(test,headers,design["task_id"],marked["region_id"],.08)
    second=placement(test,headers,design["task_id"],marked["region_id"],.77)
    db=Database(tmp_path/"montage.sqlite3")
    files=FileStore(tmp_path)
    now=utc_now()
    assets=[]
    with db.connect() as conn,conn:
        conn.execute("INSERT INTO placement_symmetry(pair_id,task_id,left_placement_id,right_placement_id,created_at) VALUES(?,?,?,?,?)",
                     (str(uuid4()),design["task_id"],first["placement_id"],second["placement_id"],now))
        for role in ("guide","source","base","result","prepared"):
            content=("test-"+role).encode()
            asset_id=str(uuid4())
            path=files.write(content,".png")
            conn.execute("""INSERT INTO file_asset(asset_id,role,relative_path,sha256,mime_type,byte_size,width,height,created_at)
                VALUES(?,?,?,?,?,?,?,?,?)""",(asset_id,"result" if role.startswith("result") else "preview",path,
                                      hashlib.sha256(content).hexdigest(),"image/png",len(content),1,1,now))
            assets.append((asset_id,path))
        preview_id,job_id,version_id=str(uuid4()),str(uuid4()),str(uuid4())
        conn.execute("""INSERT INTO generation_preview(preview_id,task_id,operation,parent_version_id,
            task_revision,input_hash,snapshot_json,prompt_version,prompt_text,guide_asset_id,
            source_board_asset_id,base_preview_asset_id,created_at,expires_at)
            VALUES(?,?,'generate',NULL,1,?,'{}','v1','test',?,?,?,?,?)""",
            (preview_id,design["task_id"],"a"*64,assets[0][0],assets[1][0],assets[2][0],now,now))
        conn.execute("INSERT INTO refine_region(refine_region_id,preview_id,label,x,y,w,h) VALUES(?,?,?,.1,.1,.2,.2)",
                     (str(uuid4()),preview_id,"A"))
        conn.execute("""INSERT INTO generation_job(job_id,task_id,preview_id,operation,provider_id,model_id,
            input_hash,status,created_at,updated_at) VALUES(?,?,?,'generate','test','test',?,'running',?,?)""",
            (job_id,design["task_id"],preview_id,"a"*64,now,now))
    current=test.get(f"/api/v1/style-tasks/{design['task_id']}",headers=headers).json()
    blocked=test.delete(f"/api/v1/style-tasks/{design['task_id']}",headers={**headers,"If-Match":str(current["revision"])})
    assert blocked.status_code==409
    with db.connect() as conn,conn:
        conn.execute("UPDATE generation_job SET status='succeeded' WHERE job_id=?",(job_id,))
        conn.execute("""INSERT INTO design_version(version_id,task_id,version_number,image_asset_id,
            generation_job_id,created_at) VALUES(?,?,1,?,?,?)""",
            (version_id,design["task_id"],assets[3][0],job_id,now))
        conn.execute("""INSERT INTO base_preparation(preparation_id,task_id,provider_id,model_id,source_hash,
            prompt_text,status,result_asset_id,created_at,updated_at) VALUES(?,?, 'test','test',?,'test',
            'succeeded',?,?,?)""",(str(uuid4()),design["task_id"],"b"*64,assets[4][0],now,now))
        conn.execute("UPDATE design_task SET prepared_asset_id=? WHERE task_id=?",
                     (assets[4][0],design["task_id"]))
    response=test.delete(f"/api/v1/style-tasks/{design['task_id']}",headers={**headers,"If-Match":str(current["revision"])})
    assert response.status_code==200,response.text
    assert response.json()=={"task_id":design["task_id"],"deleted":True,"files_failed_to_remove":0}
    assert test.get(f"/api/v1/style-tasks/{design['task_id']}",headers=headers).status_code==404
    assert test.get("/api/v1/inbox/images",headers=headers).json()[0]["image_id"]==image_id
    assert any(item["region_id"]==marked["region_id"] for item in test.get("/api/v1/library/details",headers=headers).json())
    with db.connect() as conn:
        for table in ("design_task","placement","placement_symmetry","generation_preview",
                      "generation_job","design_version","base_preparation"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table} WHERE task_id=?",(design["task_id"],)).fetchone()[0]==0
        assert conn.execute("SELECT COUNT(*) FROM refine_region WHERE preview_id=?",(preview_id,)).fetchone()[0]==0
        assert all(conn.execute("SELECT 1 FROM file_asset WHERE asset_id=?",(asset_id,)).fetchone() is None
                   for asset_id,_ in assets)
    assert all(not files.resolve(path).exists() for _,path in assets)


def test_bulk_inbox_and_library_actions_preserve_in_use_assets(tmp_path):
    from uuid import uuid4
    from montage.packages.persistence.database import Database
    from montage.packages.persistence.design import DesignRepository
    from montage.packages.persistence.files import FileStore
    from montage.packages.application.media import MediaService,utc_now
    from montage.packages.application.design import DesignService

    db=Database(tmp_path/"bulk.sqlite3")
    repo=DesignRepository(db,FileStore(tmp_path))
    service=DesignService(repo,MediaService(db,repo.files))
    plain,in_use,unused=(str(uuid4()) for _ in range(3))
    base_id,extra_id,unused_id=(str(uuid4()) for _ in range(3))
    template_id,template_asset_id=(str(uuid4()) for _ in range(2))
    image_paths={}
    now=utc_now()
    with db.connect() as conn,conn:
        conn.execute("""INSERT INTO file_asset
            (asset_id,role,relative_path,sha256,mime_type,byte_size,width,height,created_at)
            VALUES(?,'template',?,?,'image/svg+xml',1,440,420,?)""",
            (template_asset_id,"assets/"+template_asset_id+".svg","b"*64,now))
        conn.execute("""INSERT INTO base_asset
            (base_asset_id,kind,category,hooded,label,template_asset_id,created_at)
            VALUES(?,'template','coat',NULL,'素版',?,?)""",
            (template_id,template_asset_id,now))
        for image_id in (plain,in_use,unused):
            asset_id=str(uuid4())
            relative="assets/"+asset_id+".png"
            Image.new("RGB",(400,300),"#cab2ad").save(repo.files.resolve(relative),format="PNG")
            image_paths[image_id]=repo.files.resolve(relative)
            conn.execute("""INSERT INTO file_asset
                (asset_id,role,relative_path,sha256,mime_type,byte_size,width,height,created_at)
                VALUES(?,'display',? ,?,'image/png',1,400,300,?)""",
                (asset_id,relative,"a"*64,now))
            conn.execute("""INSERT INTO source_image
                (image_id,product_id,origin,image_role,image_index,original_asset_id,
                 display_asset_id,display_width,display_height,created_at)
                VALUES(?,NULL,'local_upload','upload',0,?,?,400,300,?)""",
                (image_id,asset_id,asset_id,now))
    for region_id,image_id,category in ((base_id,in_use,"garment"),(extra_id,in_use,"pattern"),
                                        (unused_id,unused,"pattern")):
        repo.insert_region({"region_id":region_id,"image_id":image_id,"x":.1,"y":.1,"w":.4,
                            "h":.4,"category":category,"label":category,
                            "created_at":now,"updated_at":now},category=="garment")
    with db.connect() as conn,conn:
        conn.execute("""INSERT INTO design_task
            (task_id,name,category,gender,age_band,launch_season,view_mode,
             base_asset_id,created_at,updated_at)
            VALUES(?,'测试款','coat','unisex','small','winter','front',?, ?,?)""",
            (str(uuid4()),base_id,now,now))
    assert repo.archive_all_pending()=={"images":3,"cards":3}
    assert service.delete_all_archived()=={"deleted_cards":3,"deleted_images":3,
                                        "skipped_cards":0,"skipped_images":0,
                                        "files_failed_to_remove":0}
    assert all(not repo.image_exists(image_id) for image_id in (plain,in_use,unused))
    assert all(not path.exists() for path in image_paths.values())
    assert repo.get_region(unused_id) is not None
    assert service.base_asset(base_id)[0]
    library_image,library_garment,library_asset=(str(uuid4()) for _ in range(3))
    with db.connect() as conn,conn:
        conn.execute("""INSERT INTO file_asset
            (asset_id,role,relative_path,sha256,mime_type,byte_size,width,height,created_at)
            VALUES(?,'display',?,?,'image/png',1,400,300,?)""",
            (library_asset,"assets/"+library_asset+".png","c"*64,now))
        conn.execute("""INSERT INTO source_image
            (image_id,product_id,origin,image_role,image_index,original_asset_id,
             display_asset_id,display_width,display_height,created_at)
            VALUES(?,NULL,'local_upload','upload',0,?,?,400,300,?)""",
            (library_image,library_asset,library_asset,now))
    repo.insert_region({"region_id":library_garment,"image_id":library_image,
                        "x":.1,"y":.1,"w":.4,"h":.4,"category":"garment","label":"成衣",
                        "created_at":now,"updated_at":now},True)
    cleared=repo.delete_marked_library_assets()
    assert cleared=={"deleted":3,"garments":1,"skipped_in_use":1,"skipped_permanent":0}
    assert repo.get_region(extra_id) is None
    assert repo.get_region(base_id) is not None
    assert repo.get_base(library_garment) is None
    assert repo.get_base(template_id) is not None


def test_templates_garment_routing_and_inbox_handoff(tmp_path):
    test,headers=client(tmp_path)
    bases=test.get("/api/v1/library/bases",headers=headers).json()
    assert len(bases)==19
    assert {x["category"] for x in bases}=={"vest","short_sleeve_tee","long_sleeve_tee","sweatshirt","sweater","coat","shirt","skirt","pants","dress"}
    assert sum(bool(x.get("hooded")) for x in bases)==3
    template=test.get(bases[0]["asset_url"],headers=headers)
    assert template.status_code==200 and "image/png" in template.headers["content-type"]
    back=test.get(bases[0]["back_asset_url"],headers=headers)
    assert back.status_code==200 and "image/png" in back.headers["content-type"]
    assert back.content != template.content
    image_id=upload(test,headers)
    assert len(test.get("/api/v1/inbox/images",headers=headers).json())==1
    garment=region(test,headers,image_id,"garment")
    assert test.get("/api/v1/inbox/images",headers=headers).json()[0]["annotated"] is True
    assert test.post(f"/api/v1/images/{image_id}/review",headers=headers).status_code==200
    assert test.get("/api/v1/inbox/images",headers=headers).json()[0]["archived"] is True
    assert test.get(f"/api/v1/images/{image_id}/asset",headers=headers).status_code==200
    assert test.get(f"/api/v1/images/{image_id}/download",headers=headers).status_code==200
    garment_base=test.get("/api/v1/library/bases",headers=headers).json()[0]
    assert garment_base["kind"]=="garment" and garment_base["base_asset_id"]==garment["region_id"]
    assert test.get(garment_base["asset_url"],headers=headers).status_code==200
    assert garment["region_id"] not in [x["region_id"] for x in test.get("/api/v1/library/details",headers=headers).json()]
    assert test.delete(f"/api/v1/images/{image_id}",headers=headers).status_code==200
    assert any(item["base_asset_id"]==garment["region_id"] for item in
               test.get("/api/v1/library/bases",headers=headers).json())
    test.close()


def test_distinct_saved_regions_return_distinct_selected_pixels(tmp_path):
    test,headers=client(tmp_path)
    image=Image.new("RGB",(400,300),"#d53131")
    for x in range(200,400):
        for y in range(300):image.putpixel((x,y),(25,70,220))
    stream=io.BytesIO();image.save(stream,format="PNG")
    upload_result=test.post("/api/v1/uploads",headers=headers,
        files={"file":("two-panels.png",stream.getvalue(),"image/png")})
    image_id=upload_result.json()["image_id"]
    left_rect={"x":.05,"y":.1,"w":.35,"h":.7}
    verified=test.post(f"/api/v1/images/{image_id}/region-preview",headers=headers,json=left_rect)
    assert verified.status_code==200 and verified.headers["content-type"]=="image/png"
    left=region(test,headers,image_id,"pattern",left_rect)
    assert test.get(f"/api/v1/regions/{left['region_id']}/preview",headers=headers).content==verified.content
    right=region(test,headers,image_id,"fabric",{"x":.6,"y":.1,"w":.35,"h":.7})
    crops=[]
    for selected in (left,right):
        response=test.get(f"/api/v1/regions/{selected['region_id']}/preview",headers=headers)
        assert response.status_code==200
        with Image.open(io.BytesIO(response.content)) as crop:
            crops.append(crop.convert("RGB").getpixel((crop.width//2,crop.height//2)))
    assert crops==[(213,49,49),(25,70,220)]
    assert left["rect"]!=right["rect"]
    moved=test.patch(f"/api/v1/regions/{left['region_id']}",headers=headers|{"If-Match":"1"},
        json={"category":"pattern","label":"蓝色调整后选区",
              "rect":{"x":.6,"y":.1,"w":.35,"h":.7}})
    assert moved.status_code==200,moved.text
    assert moved.json()["revision"]==2
    updated_preview=test.get(f"/api/v1/regions/{left['region_id']}/preview",headers=headers)
    with Image.open(io.BytesIO(updated_preview.content)) as updated:
        assert updated.convert("RGB").getpixel((updated.width//2,updated.height//2))==(25,70,220)
    test.close()


def test_independent_cuffs_whole_fabric_and_restart(tmp_path):
    test,headers=client(tmp_path)
    base=test.get("/api/v1/library/bases",headers=headers).json()[0]
    image_id=upload(test,headers)
    cuff=region(test,headers,image_id,"cuff")
    fabric=region(test,headers,image_id,"fabric",{"x":.6,"y":.1,"w":.3,"h":.3})
    design=task(test,headers,base["base_asset_id"])
    left=placement(test,headers,design["task_id"],cuff["region_id"],.08)
    right=placement(test,headers,design["task_id"],cuff["region_id"],.77)
    whole=placement(test,headers,design["task_id"],fabric["region_id"],.3,"fabric","whole")
    assert len({left["placement_id"],right["placement_id"],whole["placement_id"]})==3
    assert whole["scope"]=="whole" and whole["rect"]["w"]==.14
    changed=test.patch(f"/api/v1/style-tasks/{design['task_id']}/placements/{left['placement_id']}",
        headers=headers|{"If-Match":"1"},json={"region_id":cuff["region_id"],"target_view":"front",
        "rect":{"x":.12,"y":.5,"w":.14,"h":.1},"mode":"detail","scope":"region","instruction":"换蓝色"})
    assert changed.status_code==200,changed.text
    assert changed.json()["revision"]==2
    assert test.patch(f"/api/v1/style-tasks/{design['task_id']}/placements/{left['placement_id']}",
        headers=headers|{"If-Match":"1"},json={"region_id":cuff["region_id"],"target_view":"front",
        "rect":{"x":.2,"y":.5,"w":.14,"h":.1},"mode":"detail","scope":"region"}).status_code==409
    test.close()
    reopened,head=client(tmp_path)
    saved=reopened.get(f"/api/v1/style-tasks/{design['task_id']}",headers=head).json()
    assert saved["base_asset_id"]==base["base_asset_id"] and saved["revision"]==5
    places={x["placement_id"]:x for x in saved["placements"]}
    assert places[left["placement_id"]]["rect"]["x"]==.12
    assert places[right["placement_id"]]["rect"]["x"]==.77
    assert places[whole["placement_id"]]["scope"]=="whole"
    reopened.close()


def test_invalid_rect_asset_mode_and_other_category_garment_base(tmp_path):
    test,headers=client(tmp_path)
    image_id=upload(test,headers)
    bad=test.post(f"/api/v1/images/{image_id}/regions",headers=headers,json={
        "category":"cuff","rect":{"x":.9,"y":.1,"w":.2,"h":.1}})
    assert bad.status_code==422
    tiny=test.post(f"/api/v1/images/{image_id}/regions",headers=headers,json={
        "category":"cuff","rect":{"x":.1,"y":.1,"w":.01,"h":.1}})
    assert tiny.status_code==422 and "REGION_TOO_SMALL" in tiny.text
    garment=region(test,headers,image_id,"garment")
    other=test.post("/api/v1/style-tasks",headers=headers,json={"name":"其他成衣","category":"other",
        "gender":"girl","age_band":"medium","launch_season":"winter","view_mode":"front",
        "base_asset_id":garment["region_id"],"garment_instruction":"连体款"})
    assert other.status_code==201,other.text
    wrong=test.post(f"/api/v1/style-tasks/{other.json()['task_id']}/placements",headers=headers,json={
        "region_id":garment["region_id"],"target_view":"front","rect":{"x":.1,"y":.1,"w":.2,"h":.2},
        "mode":"detail","scope":"region"})
    assert wrong.status_code==422
    test.close()


def test_stage2_page_and_modules_are_served(tmp_path):
    test,headers=client(tmp_path)
    page=test.get("/")
    assert page.status_code==200 and "灵感收件箱" in page.text and "/stage2.js" in page.text
    for route in ("/stage2.js","/stage2_api.js","/stage2_geometry.js","/stage2.css"):
        assert test.get(route).status_code==200
    workspace_js=test.get("/stage2.js").content.decode("utf-8")
    assert "确认裁图并保存区域" in workspace_js
    assert workspace_js.index('<span>01</span>')<workspace_js.index('<span>02</span>')<workspace_js.index('<span>03</span>')
    assert 'id="selection-crop"' in workspace_js
    assert 'id="verified-crop"' in workspace_js
    assert 'data-action="edit-region"' in workspace_js
    assert 'data-action="place-detail"' in workspace_js
    assert 'data-action="save-region"' in workspace_js
    assert 'generationResultPanel()' in workspace_js
    assert 'id="generation-instruction"' in test.get("/stage4_generation.js").content.decode("utf-8")
    assert test.get("/api/v1/library/bases").status_code==401
    assert len(test.get("/api/v1/library/bases",headers=headers).json())==19
    test.close()


def test_eight_task_categories_are_persisted(tmp_path):
    test,headers=client(tmp_path)
    categories=("short_sleeve_tee","long_sleeve_tee","sweatshirt","coat",
                "skirt","dress","pants","other")
    for category in categories:
        response=test.post("/api/v1/style-tasks",headers=headers,json={
            "name":category,"category":category,"gender":"unisex","age_band":"small",
            "launch_season":"summer","view_mode":"front"})
        assert response.status_code==201,response.text
        assert response.json()["category"]==category
    old=test.post("/api/v1/style-tasks",headers=headers,json={
        "name":"旧品类","category":"long_sleeve_base","gender":"unisex",
        "age_band":"small","launch_season":"summer","view_mode":"front"})
    assert old.status_code==422
    assert len(test.get("/api/v1/style-tasks",headers=headers).json())==8
    test.close()


def test_symmetric_cuffs_resize_move_unlink_and_delete(tmp_path):
    test,headers=client(tmp_path)
    base=test.get("/api/v1/library/bases",headers=headers).json()[0]
    image_id=upload(test,headers)
    cuff=region(test,headers,image_id,"cuff")
    design=task(test,headers,base["base_asset_id"])
    url=f"/api/v1/style-tasks/{design['task_id']}/placements"
    body={"region_id":cuff["region_id"],"target_view":"front",
          "rect":{"x":.08,"y":.5,"w":.14,"h":.1},"mode":"detail",
          "scope":"region","instruction":"保持原花纹"}
    created=test.post(url+"/symmetric",headers=headers,json=body)
    assert created.status_code==201,created.text
    pair=created.json()["placements"]
    left,right=pair
    assert left["symmetry_pair_id"]==right["symmetry_pair_id"]==created.json()["pair_id"]
    assert right["rect"]=={"x":.78,"y":.5,"w":.14,"h":.1}
    changed=test.patch(url+f"/{left['placement_id']}",headers=headers|{"If-Match":"1"},
                       json=body|{"rect":{"x":.12,"y":.45,"w":.18,"h":.13},
                                  "instruction":"两边改蓝色"})
    assert changed.status_code==200,changed.text
    saved=test.get(f"/api/v1/style-tasks/{design['task_id']}",headers=headers).json()
    placements={p["placement_id"]:p for p in saved["placements"]}
    assert placements[right["placement_id"]]["rect"]=={"x":.7,"y":.45,"w":.18,"h":.13}
    assert placements[right["placement_id"]]["instruction"]=="两边改蓝色"
    assert placements[right["placement_id"]]["revision"]==2
    stale=test.patch(url+f"/{right['placement_id']}",headers=headers|{"If-Match":"1"},json=body)
    assert stale.status_code==409
    unlink=test.post(url+f"/{left['placement_id']}/unlink",headers=headers|{"If-Match":"2"})
    assert unlink.status_code==201,unlink.text
    assert "symmetry_pair_id" not in unlink.json()
    independent=test.patch(url+f"/{left['placement_id']}",headers=headers|{"If-Match":"3"},
                           json=body|{"rect":{"x":.1,"y":.45,"w":.2,"h":.13}})
    assert independent.status_code==200,independent.text
    saved=test.get(f"/api/v1/style-tasks/{design['task_id']}",headers=headers).json()
    places={p["placement_id"]:p for p in saved["placements"]}
    assert places[right["placement_id"]]["rect"]=={"x":.7,"y":.45,"w":.18,"h":.13}
    assert places[left["placement_id"]]["rect"]["w"]==.2
    invalid=test.post(url+"/symmetric",headers=headers,
                      json=body|{"rect":{"x":.46,"y":.5,"w":.14,"h":.1}})
    assert invalid.status_code==422
    second_pair=test.post(url+"/symmetric",headers=headers,json=body).json()["placements"]
    removed=test.delete(url+f"/{second_pair[0]['placement_id']}",
                        headers=headers|{"If-Match":"1"})
    assert removed.status_code==200,removed.text
    surviving=test.get(f"/api/v1/style-tasks/{design['task_id']}",headers=headers).json()
    remaining=next(p for p in surviving["placements"] if p["placement_id"]==second_pair[1]["placement_id"])
    assert "symmetry_pair_id" not in remaining and remaining["revision"]==2
    test.close()
