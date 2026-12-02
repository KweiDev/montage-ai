"""Permanent task deletion keeps shared source materials intact."""
import hashlib
from uuid import uuid4

import pytest

from montage.packages.application.media import utc_now
from montage.packages.persistence.database import Database
from montage.packages.persistence.design import DesignRepository
from montage.packages.persistence.files import FileStore


def test_permanent_task_deletion_cleans_history_and_owned_files(tmp_path):
    db=Database(tmp_path/"montage.sqlite3")
    files=FileStore(tmp_path)
    repo=DesignRepository(db,files)
    repo.seed_templates()
    base=next(b for b in repo.list_bases() if b["kind"]=="template" and b["category"]=="coat")
    task_id,image_id,region_id=str(uuid4()),str(uuid4()),str(uuid4())
    now=utc_now()
    owned=[]

    def add_asset(conn,role):
        content=("task asset "+role+" "+str(uuid4())).encode()
        asset_id=str(uuid4())
        path=files.write(content,".png")
        conn.execute("""INSERT INTO file_asset(asset_id,role,relative_path,sha256,mime_type,
            byte_size,width,height,created_at) VALUES(?,?,?,?,?,?,?,?,?)""",
            (asset_id,role,path,hashlib.sha256(content).hexdigest(),"image/png",len(content),1,1,now))
        return asset_id,path

    with db.connect() as conn,conn:
        source_id,_=add_asset(conn,"display")
        conn.execute("""INSERT INTO source_image(image_id,origin,image_role,image_index,original_asset_id,
            display_asset_id,display_width,display_height,created_at)
            VALUES(?,'local_upload','upload',0,?,?,1,1,?)""",(image_id,source_id,source_id,now))
        conn.execute("""INSERT INTO region_asset(region_id,image_id,x,y,w,h,category,label,created_at,updated_at)
            VALUES(?,?,.1,.1,.2,.2,'cuff','袖口',?,?)""",(region_id,image_id,now,now))
        conn.execute("""INSERT INTO design_task(task_id,name,category,gender,age_band,launch_season,
            view_mode,base_asset_id,created_at,updated_at)
            VALUES(?,'测试款式','coat','unisex','small','winter','front',?,?,?)""",
            (task_id,base["base_asset_id"],now,now))
        placements=[str(uuid4()),str(uuid4())]
        for placement_id,x in zip(placements,(.1,.6)):
            conn.execute("""INSERT INTO placement(placement_id,task_id,region_id,target_view,x,y,w,h,
                mode,scope,created_at,updated_at) VALUES(?,?,?,'front',?,.2,.1,.1,'detail','region',?,?)""",
                (placement_id,task_id,region_id,x,now,now))
        conn.execute("""INSERT INTO placement_symmetry(pair_id,task_id,left_placement_id,right_placement_id,
            created_at) VALUES(?,?,?,?,?)""",(str(uuid4()),task_id,*placements,now))
        preview_ids,job_ids,version_ids=[],[],[]
        parent=None
        for number in (1,2):
            preview_id,job_id,version_id=str(uuid4()),str(uuid4()),str(uuid4())
            preview_ids.append(preview_id);job_ids.append(job_id);version_ids.append(version_id)
            guide_id,guide_path=add_asset(conn,"preview")
            result_id,result_path=add_asset(conn,"result")
            owned.extend(((guide_id,guide_path),(result_id,result_path)))
            conn.execute("""INSERT INTO generation_preview(preview_id,task_id,operation,parent_version_id,
                task_revision,input_hash,snapshot_json,prompt_version,prompt_text,guide_asset_id,
                created_at,expires_at) VALUES(?,?,?,?,1,?,'{}','v1','test',?,?,?)""",
                (preview_id,task_id,"generate" if number==1 else "refine",parent,"a"*64,guide_id,now,now))
            conn.execute("""INSERT INTO generation_job(job_id,task_id,preview_id,operation,provider_id,
                model_id,input_hash,status,created_at,updated_at) VALUES(?,?,?,?, 'test','test',?,'succeeded',?,?)""",
                (job_id,task_id,preview_id,"generate" if number==1 else "refine","a"*64,now,now))
            conn.execute("""INSERT INTO design_version(version_id,task_id,parent_version_id,version_number,
                image_asset_id,generation_job_id,created_at) VALUES(?,?,?,?,?,?,?)""",
                (version_id,task_id,parent,number,result_id,job_id,now))
            parent=version_id
        conn.execute("""INSERT INTO refine_region(refine_region_id,preview_id,label,x,y,w,h)
            VALUES(?,?, 'A',.1,.1,.2,.2)""",(str(uuid4()),preview_ids[1]))
        prepared_id,prepared_path=add_asset(conn,"preview")
        owned.append((prepared_id,prepared_path))
        conn.execute("""INSERT INTO base_preparation(preparation_id,task_id,provider_id,model_id,
            source_hash,prompt_text,status,result_asset_id,created_at,updated_at)
            VALUES(?,?,'test','test',?,'test','succeeded',?,?,?)""",
            (str(uuid4()),task_id,"b"*64,prepared_id,now,now))
        conn.execute("UPDATE design_task SET prepared_asset_id=? WHERE task_id=?",(prepared_id,task_id))
        conn.execute("UPDATE generation_job SET status='running' WHERE job_id=?",(job_ids[1],))

    with pytest.raises(ValueError,match="TASK_JOB_RUNNING"):
        repo.delete_task(task_id,1)
    assert repo.get_task(task_id)
    with db.connect() as conn,conn:
        conn.execute("UPDATE generation_job SET status='succeeded' WHERE job_id=?",(job_ids[1],))
    assert repo.delete_task(task_id,1)=={"files_failed_to_remove":0}
    assert repo.get_task(task_id) is None
    assert repo.image_exists(image_id) and repo.get_region(region_id)
    with db.connect() as conn:
        for table in ("design_task","placement","placement_symmetry","generation_preview",
                      "generation_job","design_version","base_preparation"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table} WHERE task_id=?",(task_id,)).fetchone()[0]==0
        assert conn.execute("SELECT COUNT(*) FROM refine_region WHERE preview_id=?",(preview_ids[1],)).fetchone()[0]==0
        assert conn.execute("PRAGMA foreign_key_check").fetchall()==[]
        assert all(conn.execute("SELECT 1 FROM file_asset WHERE asset_id=?",(asset_id,)).fetchone() is None
                   for asset_id,_ in owned)
    assert all(not files.resolve(path).exists() for _,path in owned)
    assert repo.delete_marked_library_assets()["deleted"]==1
    assert repo.get_region(region_id) is None


def test_old_hidden_task_does_not_keep_material_or_inbox_image(tmp_path):
    db=Database(tmp_path/"montage.sqlite3")
    files=FileStore(tmp_path)
    repo=DesignRepository(db,files)
    repo.seed_templates()
    base=next(b for b in repo.list_bases() if b["kind"]=="template" and b["category"]=="coat")
    image_id,region_id,task_id=str(uuid4()),str(uuid4()),str(uuid4())
    now=utc_now()
    with db.connect() as conn,conn:
        content=b"old image"
        asset_id=str(uuid4())
        path=files.write(content,".png")
        conn.execute("""INSERT INTO file_asset(asset_id,role,relative_path,sha256,mime_type,
            byte_size,width,height,created_at) VALUES(?,'display',?,?,'image/png',?,1,1,?)""",
            (asset_id,path,hashlib.sha256(content).hexdigest(),len(content),now))
        conn.execute("""INSERT INTO source_image(image_id,origin,image_role,image_index,original_asset_id,
            display_asset_id,display_width,display_height,created_at)
            VALUES(?,'local_upload','upload',0,?,?,1,1,?)""",(image_id,asset_id,asset_id,now))
        conn.execute("""INSERT INTO region_asset(region_id,image_id,x,y,w,h,category,label,created_at,updated_at)
            VALUES(?,?,.1,.1,.2,.2,'cuff','袖口',?,?)""",(region_id,image_id,now,now))
        conn.execute("""INSERT INTO design_task(task_id,name,category,gender,age_band,launch_season,
            view_mode,base_asset_id,state,archived_at,created_at,updated_at)
            VALUES(?,'旧删除任务','coat','unisex','small','winter','front',?,'archived',?,?,?)""",
            (task_id,base["base_asset_id"],now,now,now))
        conn.execute("""INSERT INTO placement(placement_id,task_id,region_id,target_view,x,y,w,h,
            mode,scope,created_at,updated_at) VALUES(?,?,?,'front',.1,.2,.1,.1,'detail','region',?,?)""",
            (str(uuid4()),task_id,region_id,now,now))
    assert repo.delete_marked_library_assets()["deleted"]==1
    assert repo.get_region(region_id) is None
    repo.archive_all_pending()
    assert repo.delete_all_archived()["deleted_images"]==1
    assert not repo.image_exists(image_id)
